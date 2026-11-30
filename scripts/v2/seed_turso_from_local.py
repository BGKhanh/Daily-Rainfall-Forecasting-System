"""Direct resumable bulk seeder from local SQLite `vn_rainfall_v2.db` to Turso v2.0."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import importlib
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
import time
from typing import Any, Dict, List, Optional, Protocol, Sequence, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.v2.sync_turso_production import TursoHranaClient, _redact_msg  # noqa: E402
from src.v2.db_schema import DDL_V4_STATEMENTS, connect_v2_db  # noqa: E402

DEFAULT_LOCAL_DB = REPO_ROOT / "data" / "v2_local" / "vn_rainfall_v2.db"
MAX_SQL_BIND_PARAMS = 11999  # Strictly under 12,000 bind params per SQLite statement

# 8 small domain tables seeded first in FK-safe order
SMALL_TABLE_SPECS: Tuple[Tuple[str, str], ...] = (
    ("admin_units", "CASE WHEN parent_province_id IS NULL THEN 0 ELSE 1 END, unit_id"),
    ("location_aliases", "alias_id"),
    ("model_grid_cells", "cell_id"),
    ("unit_grid_map", "unit_id, model_id"),
    ("forecasts_daily_latest", "model_id, cell_id, date_int"),
    ("ensemble_daily_latest", "cell_id, date_int"),
    ("weather_hourly_today", "cell_id, hour_of_day"),
    ("air_quality_hourly_today", "cell_id, hour_of_day"),
)

# 2 large historical tables seeded cell-by-cell with exact resume support
LARGE_CELL_TABLE_SPECS: Tuple[Tuple[str, str], ...] = (
    ("air_quality_daily", "cell_id, date_int"),
    ("weather_daily_history", "cell_id, date_int"),
)

DOMAIN_TABLE_SPECS: Tuple[Tuple[str, str], ...] = SMALL_TABLE_SPECS + LARGE_CELL_TABLE_SPECS
DOMAIN_TABLE_NAMES: Set[str] = {name for name, _ in DOMAIN_TABLE_SPECS}
LARGE_CELL_TABLE_NAMES: Set[str] = {name for name, _ in LARGE_CELL_TABLE_SPECS}


@dataclass(frozen=True)
class TableSeedPlan:
    """Dry-run row and transaction-batch plan for a single domain table."""

    table: str
    partitioned_by_cell: bool
    rows: int
    cells: int
    batches: int


class _SeedTarget(Protocol):
    """Unified remote Turso transport contract shared by libsql and Hrana HTTP v2."""

    def apply_ddl(self, statements: Sequence[str]) -> None: ...

    def fetch_table_count(self, table: str) -> int: ...

    def fetch_cell_counts(self, table: str) -> Dict[int, int]: ...

    def upsert_batch(self, table: str, cols: Sequence[str], rows: Sequence[Sequence[Any]]) -> None: ...

    def close(self) -> None: ...


def _load_dotenv_map(env_path: Path) -> Dict[str, str]:
    """Parse key=value pairs from a `.env` file without mutating `os.environ`."""
    out: Dict[str, str] = {}
    if not env_path.exists():
        return out
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def _pick_first_nonempty(mapping: Dict[str, str], keys: Sequence[str]) -> str:
    for key in keys:
        val = (mapping.get(key) or "").strip()
        if val:
            return val
    return ""


def resolve_seed_credentials(env_file: Optional[Path] = None) -> Tuple[str, str]:
    """Resolve Turso v2 DB URL and RW token with `os.environ` precedence over `.env`."""
    url_keys = ("TURSO_V2_DB_URL", "TURSO_DB_URL")
    tok_keys = ("TURSO_V2_DB_TOKEN", "TURSO_V2_RW_TOKEN", "TURSO_AUTH_TOKEN")

    dotenv = _load_dotenv_map(env_file) if env_file is not None else {}
    env_dict = dict(os.environ)

    turso_url = _pick_first_nonempty(env_dict, url_keys) or _pick_first_nonempty(dotenv, url_keys)
    rw_token = _pick_first_nonempty(env_dict, tok_keys) or _pick_first_nonempty(dotenv, tok_keys)
    if not turso_url or not rw_token:
        raise ValueError(
            "Missing Turso v2.0 credentials (set TURSO_V2_DB_URL / TURSO_V2_DB_TOKEN in environment or .env)."
        )
    return turso_url, rw_token


def validate_table_selection(raw_tables: Optional[str]) -> Tuple[Tuple[str, str], ...]:
    """Validate optional comma-separated `--tables` filter against strict DDL domain whitelist."""
    if not raw_tables or not raw_tables.strip():
        return DOMAIN_TABLE_SPECS
    requested = [part.strip() for part in raw_tables.split(",") if part.strip()]
    if not requested:
        raise ValueError("Unsupported table filter: empty --tables list.")
    unknown = [name for name in requested if name not in DOMAIN_TABLE_NAMES]
    if unknown:
        raise ValueError(f"Unsupported table(s): {', '.join(unknown)}")
    wanted = set(requested)
    return tuple(spec for spec in DOMAIN_TABLE_SPECS if spec[0] in wanted)


def _assert_known_table(table: str) -> None:
    if table not in DOMAIN_TABLE_NAMES:
        raise ValueError(f"Unsupported table: {table}")


def _local_table_count(local_conn: sqlite3.Connection, table: str) -> int:
    _assert_known_table(table)
    return int(local_conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def _build_chunked_replace_stmts(
    table: str,
    cols: Sequence[str],
    rows: Sequence[Sequence[Any]],
) -> List[Tuple[str, List[Any]]]:
    """Split a transaction batch into multi-row `INSERT OR REPLACE` statements under 12,000 bind params."""
    _assert_known_table(table)
    ncols = len(cols)
    max_rows_per_stmt = max(1, MAX_SQL_BIND_PARAMS // max(1, ncols))
    col_csv = ", ".join(cols)
    row_ph = "(" + ",".join(["?"] * ncols) + ")"

    stmts: List[Tuple[str, List[Any]]] = []
    for start in range(0, len(rows), max_rows_per_stmt):
        sub = rows[start : start + max_rows_per_stmt]
        values_sql = ",".join([row_ph] * len(sub))
        sql = f"INSERT OR REPLACE INTO {table} ({col_csv}) VALUES {values_sql}"
        flat_args = [val for row in sub for val in row]
        stmts.append((sql, flat_args))
    return stmts


class _HranaTarget:
    """Pipelined Hrana HTTP v2 transport delegating HTTP, retry and redaction to `TursoHranaClient`."""

    def __init__(self, turso_url: str, rw_token: str) -> None:
        self._client = TursoHranaClient(turso_url, rw_token, stmt_chunk_size=120)

    def apply_ddl(self, statements: Sequence[str]) -> None:
        ddl_stmts = [(s.strip(), ()) for s in statements if s.strip()]
        self._client.execute_many_chunked(ddl_stmts)

    def fetch_table_count(self, table: str) -> int:
        _assert_known_table(table)
        rows = self._client.select_rows(f"SELECT COUNT(*) AS cnt FROM {table}")
        return int(rows[0]["cnt"]) if rows else 0

    def fetch_cell_counts(self, table: str) -> Dict[int, int]:
        _assert_known_table(table)
        rows = self._client.select_rows(f"SELECT cell_id, COUNT(*) AS cnt FROM {table} GROUP BY cell_id")
        return {int(r["cell_id"]): int(r["cnt"]) for r in rows}

    def upsert_batch(self, table: str, cols: Sequence[str], rows: Sequence[Sequence[Any]]) -> None:
        if not rows:
            return
        stmts = _build_chunked_replace_stmts(table, cols, rows)
        self._client.execute_many_chunked([(sql, tuple(args)) for sql, args in stmts])

    def close(self) -> None:
        self._client.close()


class _LibsqlTarget:
    """Direct libsql SDK transport with exponential backoff retry and secret redaction."""

    def __init__(self, turso_url: str, rw_token: str, libsql_mod: Any) -> None:
        self._secrets = (turso_url, rw_token)
        try:
            self._conn = libsql_mod.connect(turso_url, auth_token=rw_token)
        except Exception as exc:
            raise RuntimeError(_redact_msg(str(exc), self._secrets)) from None

    def _run_with_retry(self, fn) -> Any:
        last_exc: Optional[Exception] = None
        for attempt in range(5):
            try:
                return fn()
            except Exception as exc:
                last_exc = exc
                msg_low = str(exc).lower()
                if any(tok in msg_low for tok in ("429", "502", "503", "504", "timeout", "temporar", "reset", "busy")):
                    time.sleep(min(30.0, (2.0**attempt) + 0.25))
                    continue
                raise RuntimeError(_redact_msg(str(exc), self._secrets)) from None
        raise RuntimeError(
            _redact_msg(f"Turso libsql operation failed after retries: {type(last_exc).__name__}", self._secrets)
        )

    def apply_ddl(self, statements: Sequence[str]) -> None:
        def _op() -> None:
            for stmt in statements:
                clean = stmt.strip()
                if clean:
                    self._conn.execute(clean)
            self._conn.commit()

        self._run_with_retry(_op)

    def fetch_table_count(self, table: str) -> int:
        _assert_known_table(table)
        row = self._run_with_retry(lambda: self._conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone())
        return int(row[0]) if row is not None else 0

    def fetch_cell_counts(self, table: str) -> Dict[int, int]:
        _assert_known_table(table)
        rows = self._run_with_retry(
            lambda: self._conn.execute(f"SELECT cell_id, COUNT(*) FROM {table} GROUP BY cell_id").fetchall()
        )
        return {int(r[0]): int(r[1]) for r in rows}

    def upsert_batch(self, table: str, cols: Sequence[str], rows: Sequence[Sequence[Any]]) -> None:
        if not rows:
            return
        stmts = _build_chunked_replace_stmts(table, cols, rows)

        def _op() -> None:
            for sql, flat_args in stmts:
                self._conn.execute(sql, flat_args)
            self._conn.commit()

        self._run_with_retry(_op)

    def close(self) -> None:
        self._conn.close()


def create_seed_target(transport: str, turso_url: str, rw_token: str) -> Tuple[str, _SeedTarget]:
    """Instantiate either `libsql` or `hrana` target according to `--transport` policy."""
    mode = transport.strip().lower()
    if mode not in ("auto", "libsql", "hrana"):
        raise ValueError(f"Unsupported transport: {transport}")

    if mode in ("auto", "libsql"):
        try:
            libsql_mod = importlib.import_module("libsql")
            return "libsql", _LibsqlTarget(turso_url, rw_token, libsql_mod)
        except ImportError:
            if mode == "libsql":
                raise RuntimeError("`libsql` package is not installed; use `--transport auto` or `--transport hrana`.")
    return "hrana", _HranaTarget(turso_url, rw_token)


def build_dry_run_plan(
    local_conn: sqlite3.Connection,
    selected_specs: Sequence[Tuple[str, str]],
    *,
    batch_size: int,
) -> List[TableSeedPlan]:
    """Verify all 10 domain tables exist in local DB and calculate exact batch counts."""
    existing = {
        str(row[0])
        for row in local_conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    }
    missing = [tbl for tbl, _ in DOMAIN_TABLE_SPECS if tbl not in existing]
    if missing:
        raise RuntimeError(f"Local DB is missing required DDL v4.1 domain tables: {', '.join(missing)}")

    plans: List[TableSeedPlan] = []
    for table, _ in selected_specs:
        total_rows = _local_table_count(local_conn, table)
        if table in LARGE_CELL_TABLE_NAMES:
            cell_rows = local_conn.execute(f"SELECT cell_id, COUNT(*) FROM {table} GROUP BY cell_id").fetchall()
            cells = len(cell_rows)
            batches = sum(math.ceil(int(c[1]) / batch_size) for c in cell_rows)
            plans.append(TableSeedPlan(table=table, partitioned_by_cell=True, rows=total_rows, cells=cells, batches=batches))
        else:
            batches = math.ceil(total_rows / batch_size) if total_rows > 0 else 0
            plans.append(TableSeedPlan(table=table, partitioned_by_cell=False, rows=total_rows, cells=0, batches=batches))
    return plans


def _table_columns(local_conn: sqlite3.Connection, table: str) -> List[str]:
    _assert_known_table(table)
    return [str(col["name"]) for col in local_conn.execute(f"PRAGMA table_info({table})").fetchall()]


def _seed_small_table(
    local_conn: sqlite3.Connection,
    target: _SeedTarget,
    table: str,
    order_by: str,
    *,
    batch_size: int,
) -> None:
    t0 = time.perf_counter()
    local_total = _local_table_count(local_conn, table)
    remote_total = target.fetch_table_count(table)
    if remote_total == local_total:
        print(f"SKIP {table}: remote already matches local ({remote_total:,}/{local_total:,} rows).", flush=True)
        return

    cols = _table_columns(local_conn, table)
    col_csv = ", ".join(cols)
    cur = local_conn.execute(f"SELECT {col_csv} FROM {table} ORDER BY {order_by}")
    sent = 0
    while True:
        chunk = cur.fetchmany(batch_size)
        if not chunk:
            break
        target.upsert_batch(table, cols, [tuple(r) for r in chunk])
        sent += len(chunk)

    elapsed = max(0.01, time.perf_counter() - t0)
    print(f"DONE {table}: {sent:,} rows seeded ({sent / elapsed:,.0f} rows/s, {elapsed:.2f}s)", flush=True)


def _seed_large_cell_table(
    local_conn: sqlite3.Connection,
    target: _SeedTarget,
    table: str,
    *,
    batch_size: int,
) -> None:
    _assert_known_table(table)
    t0 = time.perf_counter()
    local_cells = [
        (int(row[0]), int(row[1]))
        for row in local_conn.execute(
            f"SELECT cell_id, COUNT(*) FROM {table} GROUP BY cell_id ORDER BY cell_id"
        ).fetchall()
    ]
    remote_cells = target.fetch_cell_counts(table)
    total_cells = len(local_cells)
    total_local_rows = sum(cnt for _, cnt in local_cells)

    pending_cells = [(cid, cnt) for cid, cnt in local_cells if remote_cells.get(cid, 0) != cnt]
    if not pending_cells:
        print(
            f"SKIP {table}: all {total_cells:,} cells ({total_local_rows:,} rows) already complete.",
            flush=True,
        )
        return

    cols = _table_columns(local_conn, table)
    col_csv = ", ".join(cols)
    rows_written = 0
    rows_completed = sum(cnt for cid, cnt in local_cells if remote_cells.get(cid, 0) == cnt)
    cells_done = total_cells - len(pending_cells)
    next_pct_log = 10

    for cid, cell_cnt in pending_cells:
        cur = local_conn.execute(f"SELECT {col_csv} FROM {table} WHERE cell_id = ? ORDER BY date_int", (cid,))
        while True:
            chunk = cur.fetchmany(batch_size)
            if not chunk:
                break
            target.upsert_batch(table, cols, [tuple(r) for r in chunk])
            rows_written += len(chunk)
        rows_completed += cell_cnt
        cells_done += 1

        pct = (100.0 * rows_completed / total_local_rows) if total_local_rows > 0 else 100.0
        if pct >= next_pct_log or cells_done == total_cells:
            elapsed = max(0.01, time.perf_counter() - t0)
            rate = rows_written / elapsed
            print(
                f"  {table}: {pct:5.1f}% | cells {cells_done}/{total_cells} | {rate:,.0f} rows/s | {elapsed:.1f}s",
                flush=True,
            )
            while next_pct_log <= pct:
                next_pct_log += 10

    elapsed = max(0.01, time.perf_counter() - t0)
    print(
        f"DONE {table}: wrote {rows_written:,} rows across {len(pending_cells)}/{total_cells} cells ({elapsed:.2f}s)",
        flush=True,
    )


def verify_parity(
    local_conn: sqlite3.Connection,
    target: _SeedTarget,
    selected_specs: Sequence[Tuple[str, str]],
) -> bool:
    """Compare local vs remote `COUNT(*)` for all selected tables and print summary table."""
    all_ok = True
    print("\nTable                     |       Local |      Remote | Status", flush=True)
    print("-" * 66, flush=True)
    for table, _ in selected_specs:
        loc = _local_table_count(local_conn, table)
        rem = target.fetch_table_count(table)
        ok = loc == rem
        if not ok:
            all_ok = False
        status = "OK" if ok else "MISMATCH"
        print(f"{table:<25} | {loc:>11,} | {rem:>11,} | {status}", flush=True)
    return all_ok


def _execute_live_seed(
    local_conn: sqlite3.Connection,
    selected_specs: Sequence[Tuple[str, str]],
    *,
    env_file: Path,
    transport: str,
    batch_size: int,
) -> int:
    turso_url, rw_token = resolve_seed_credentials(env_file)
    active_transport, target = create_seed_target(transport, turso_url, rw_token)
    t_all = time.perf_counter()
    try:
        print(f"Applying DDL v4.1 schema via transport={active_transport}...", flush=True)
        target.apply_ddl(DDL_V4_STATEMENTS)

        for table, order_by in selected_specs:
            if table in LARGE_CELL_TABLE_NAMES:
                _seed_large_cell_table(local_conn, target, table, batch_size=batch_size)
            else:
                _seed_small_table(local_conn, target, table, order_by, batch_size=batch_size)

        parity_ok = verify_parity(local_conn, target, selected_specs)
        elapsed_all = time.perf_counter() - t_all
        if not parity_ok:
            print(f"ERROR: Row-count parity mismatch detected after {elapsed_all:.1f}s.", flush=True)
            return 1
        print(
            f"SEED & PARITY VERIFIED ({len(selected_specs)}/{len(selected_specs)} tables) in {elapsed_all:.1f}s.",
            flush=True,
        )
        return 0
    finally:
        target.close()


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point for dry-run planning and resumable direct seeding into Turso v2.0."""
    parser = argparse.ArgumentParser(
        description="Seed Turso v2.0 database directly from local SQLite vn_rainfall_v2.db."
    )
    parser.add_argument("--db-path", type=Path, default=DEFAULT_LOCAL_DB)
    parser.add_argument("--env-file", type=Path, default=REPO_ROOT / ".env")
    parser.add_argument("--transport", choices=("auto", "libsql", "hrana"), default="auto")
    parser.add_argument("--tables", type=str, default=None, help="Comma-separated domain table whitelist.")
    parser.add_argument("--batch-size", type=int, default=5000, help="Rows per atomic transaction (default: 5000).")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate local DB tables and print batch plan without requiring Turso credentials.",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    batch_size = max(1, int(args.batch_size))
    selected_specs = validate_table_selection(args.tables)

    local_conn = connect_v2_db(args.db_path, read_only=True)
    try:
        plans = build_dry_run_plan(local_conn, selected_specs, batch_size=batch_size)
        if args.dry_run:
            out = {
                "dry_run": True,
                "db_path": str(args.db_path),
                "batch_size": batch_size,
                "total_rows": sum(p.rows for p in plans),
                "total_batches": sum(p.batches for p in plans),
                "tables": [
                    {
                        "table": p.table,
                        "partitioned_by_cell": p.partitioned_by_cell,
                        "rows": p.rows,
                        "cells": p.cells,
                        "batches": p.batches,
                    }
                    for p in plans
                ],
            }
            print(json.dumps(out, indent=2), flush=True)
            return 0

        return _execute_live_seed(
            local_conn,
            selected_specs,
            env_file=args.env_file,
            transport=args.transport,
            batch_size=batch_size,
        )
    finally:
        local_conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
