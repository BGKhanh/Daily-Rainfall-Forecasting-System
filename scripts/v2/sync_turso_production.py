"""Production Open-Meteo -> Turso sync script for DS108 v2.0 (forecast & archive modes).

Isolated from v1.0 (`src/api/`, `src/data/`). Uses Open-Meteo public endpoints with a
sliding-window weighted-call pacer (< 420/min) and idempotent UPSERT transactions via
Turso Hrana HTTP v2 `/v2/pipeline` (or local SQLite when `--db-path` is given).
"""

from __future__ import annotations

import argparse
from collections import deque
from datetime import datetime, timedelta
import json
import logging
import os
from pathlib import Path
import random
import re
import sys
import time
from typing import Any, Callable, Deque, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import requests

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.v2.om_sync_common import (  # noqa: E402
    HOURLY_7_VARS,
    SQL_PRUNE_ENSEMBLE,
    SQL_PRUNE_FORECASTS,
    UPSERT_SPEC_TABLE,
    WEATHER_11_COLS,
    aggregate_aq_items,
    aggregate_ensemble_items,
    chunks,
    coord_params,
    group_by_selection,
    parse_daily_weather_items,
    parse_weather_hourly_items,
)
from src.v2.db_schema import connect_v2_db, init_ddl_v4  # noqa: E402

logger = logging.getLogger("sync_turso_v2")
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
DEFAULT_LOCAL_DB = REPO_ROOT / "data" / "v2_local" / "vn_rainfall_v2.db"

FORECAST_API_URL = "https://api.open-meteo.com/v1/forecast"
ENSEMBLE_API_URL = "https://ensemble-api.open-meteo.com/v1/ensemble"
AIR_QUALITY_API_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
ARCHIVE_API_URL = "https://archive-api.open-meteo.com/v1/archive"

_REDACT_URL_RE = re.compile(r"(?:libsql|https?)://[^\s\"']+", re.IGNORECASE)
_REDACT_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}\b")


def _normalize_turso_https_url(raw_url: str) -> str:
    url = raw_url.strip().rstrip("/")
    if url.startswith("libsql://"):
        url = "https://" + url[len("libsql://") :]
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Invalid Turso DB URL format.")
    return url


def _redact_msg(msg: str, secrets: Sequence[str] = ()) -> str:
    out = str(msg)
    for sec in secrets:
        s = (sec or "").strip()
        if len(s) >= 4 and s in out:
            out = out.replace(s, "[REDACTED]")
    out = _REDACT_URL_RE.sub("[REDACTED_URL]", out)
    return _REDACT_JWT_RE.sub("[REDACTED_TOKEN]", out)


def estimate_batch_weighted_calls(n_locations: int, n_vars: int, n_days: int) -> float:
    """Estimate Open-Meteo weighted API calls: locations * max(1, n_vars/10) * max(1, n_days/14)."""
    if n_locations <= 0:
        return 0.0
    var_factor = max(1.0, float(n_vars) / 10.0)
    day_factor = max(1.0, float(n_days) / 14.0)
    return round(float(n_locations) * var_factor * day_factor, 2)


class WeightedApiPacer:
    """Sliding 60-second window rate limiter keeping weighted Open-Meteo calls under ceiling."""

    def __init__(
        self,
        max_weighted_per_min: float = 420.0,
        *,
        window_seconds: float = 60.0,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.max_weighted_per_min = max(10.0, float(max_weighted_per_min))
        self.window_seconds = float(window_seconds)
        self._clock = clock_fn
        self._sleep = sleep_fn
        self._events: Deque[Tuple[float, float]] = deque()
        self.total_weighted_calls: float = 0.0

    def _evict_expired(self, now: float) -> float:
        cutoff = now - self.window_seconds
        while self._events and self._events[0][0] <= cutoff:
            self._events.popleft()
        return sum(w for _, w in self._events)

    def acquire(self, weight: float) -> None:
        """Reserve `weight` weighted calls in the current 60s sliding window, sleeping if needed."""
        eff_weight = max(1.0, float(weight))
        while True:
            now = self._clock()
            used = self._evict_expired(now)
            if used + eff_weight <= self.max_weighted_per_min or not self._events:
                self._events.append((now, eff_weight))
                self.total_weighted_calls = round(self.total_weighted_calls + eff_weight, 2)
                return
            oldest_ts = self._events[0][0]
            wait_s = max(0.05, (oldest_ts + self.window_seconds) - now + 0.05)
            self._sleep(wait_s)


def _request_json_with_backoff(
    session: requests.Session,
    url: str,
    params: Dict[str, Any],
    pacer: WeightedApiPacer,
    weight: float,
    *,
    max_retries: int = 5,
) -> Any:
    last_err: Optional[Exception] = None
    last_status: Optional[int] = None
    for attempt in range(max_retries):
        pacer.acquire(weight)
        try:
            resp = session.get(url, params=params, timeout=120)
            if resp.status_code == 429 or resp.status_code >= 500:
                last_status = resp.status_code
                retry_after = resp.headers.get("Retry-After", "")
                delay = float(retry_after) if retry_after.isdigit() else min(60.0, (2.0**attempt) + random.uniform(0.1, 0.8))
                logger.warning("HTTP %s from Open-Meteo endpoint; retrying in %.2fs", resp.status_code, delay)
                pacer._sleep(delay)
                continue
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            last_err = exc
            delay = min(60.0, (2.0**attempt) + random.uniform(0.1, 0.8))
            logger.warning("Transient HTTP error (%s); retrying in %.2fs", type(exc).__name__, delay)
            pacer._sleep(delay)
    if last_err is not None:
        raise last_err
    raise RuntimeError(f"Open-Meteo request failed with HTTP {last_status} after {max_retries} retries.")


def _encode_hrana_arg(val: Any) -> Dict[str, Any]:
    if val is None:
        return {"type": "null"}
    if isinstance(val, bool):
        return {"type": "integer", "value": "1" if val else "0"}
    if isinstance(val, int):
        return {"type": "integer", "value": str(val)}
    if isinstance(val, float):
        if val != val:  # NaN check without pulling numpy
            return {"type": "null"}
        return {"type": "float", "value": float(val)}
    return {"type": "text", "value": str(val)}


def _decode_hrana_cell(cell: Dict[str, Any]) -> Any:
    ctype = cell.get("type")
    if ctype == "null":
        return None
    val = cell.get("value")
    if ctype == "integer":
        return int(val)
    if ctype == "float":
        return float(val)
    return val


class TursoHranaClient:
    """Minimal Turso Hrana HTTP v2 `/v2/pipeline` client with retry and secret redaction."""

    def __init__(self, turso_url: str, auth_token: str, *, stmt_chunk_size: int = 120) -> None:
        self.https_url = _normalize_turso_https_url(turso_url)
        self.auth_token = auth_token.strip()
        if not self.auth_token:
            raise ValueError("Turso auth token must be non-empty.")
        self.stmt_chunk_size = max(10, int(stmt_chunk_size))
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {self.auth_token}",
                "Content-Type": "application/json",
            }
        )

    def _post_pipeline(self, requests_payload: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        body = {"requests": requests_payload + [{"type": "close"}]}
        endpoint = f"{self.https_url}/v2/pipeline"
        last_detail = "unknown error"
        for attempt in range(5):
            try:
                resp = self.session.post(endpoint, json=body, timeout=120)
                if resp.status_code == 429 or resp.status_code >= 500:
                    last_detail = f"HTTP {resp.status_code}"
                    time.sleep(min(30.0, (2.0**attempt) + 0.2))
                    continue
                resp.raise_for_status()
                results = resp.json().get("results", [])
                for res in results:
                    if res.get("type") == "error":
                        msg = _redact_msg(res.get("error", {}).get("message", "Hrana error"), (self.https_url, self.auth_token))
                        raise RuntimeError(f"Turso Hrana pipeline error: {msg}")
                return results
            except requests.RequestException as exc:
                last_detail = f"{type(exc).__name__}: {exc}"
                time.sleep(min(30.0, (2.0**attempt) + 0.2))
        raise RuntimeError(
            _redact_msg(f"Turso Hrana request failed after retries: {last_detail}", (self.https_url, self.auth_token))
        )

    def select_rows(self, sql: str, args: Sequence[Any] = ()) -> List[Dict[str, Any]]:
        """Execute a bound read query via Hrana `/v2/pipeline` and return row dicts."""
        stmt = {"sql": sql, "args": [_encode_hrana_arg(a) for a in args]}
        results = self._post_pipeline([{"type": "execute", "stmt": stmt}])
        inner = results[0].get("response", {}).get("result", {})
        cols = [c["name"] for c in inner.get("cols", [])]
        return [{cols[i]: _decode_hrana_cell(row[i]) for i in range(len(cols))} for row in inner.get("rows", [])]

    def execute_many_chunked(self, statements: List[Tuple[str, Tuple[Any, ...]]]) -> int:
        """Execute parameterized write statements in chunked atomic Hrana transactions."""
        if not statements:
            return 0
        executed = 0
        for chunk in chunks(statements, self.stmt_chunk_size):
            reqs: List[Dict[str, Any]] = [{"type": "execute", "stmt": {"sql": "BEGIN IMMEDIATE;", "args": []}}]
            for sql, params in chunk:
                reqs.append(
                    {"type": "execute", "stmt": {"sql": sql, "args": [_encode_hrana_arg(p) for p in params]}}
                )
            reqs.append({"type": "execute", "stmt": {"sql": "COMMIT;", "args": []}})
            self._post_pipeline(reqs)
            executed += len(chunk)
        return executed

    def close(self) -> None:
        """Close the underlying HTTP session."""
        self.session.close()


def _load_grid_cells_from_sqlite(db_path: Path) -> Dict[str, List[Dict[str, Any]]]:
    conn = connect_v2_db(db_path, read_only=True)
    try:
        rows = conn.execute(
            "SELECT cell_id, model_id, grid_lat, grid_lon, cell_selection FROM model_grid_cells ORDER BY model_id, cell_id"
        ).fetchall()
    finally:
        conn.close()
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        grouped.setdefault(str(r["model_id"]), []).append(dict(r))
    return grouped


def _fetch_forecasts_daily(
    session: requests.Session,
    model_id: str,
    cells: List[Dict[str, Any]],
    pacer: WeightedApiPacer,
    batch_size: int,
) -> List[Tuple[Any, ...]]:
    out_rows: List[Tuple[Any, ...]] = []
    for cs, sub in group_by_selection(cells):
        for batch in chunks(sub, batch_size):
            w = estimate_batch_weighted_calls(len(batch), len(WEATHER_11_COLS), 17)
            payload = _request_json_with_backoff(
                session,
                FORECAST_API_URL,
                {
                    **coord_params(batch, 5),
                    "models": model_id,
                    "cell_selection": cs,
                    "past_days": 10,
                    "forecast_days": 7,
                    "daily": ",".join(WEATHER_11_COLS),
                    "timezone": "Asia/Ho_Chi_Minh",
                },
                pacer,
                w,
            )
            items = payload if isinstance(payload, list) else [payload]
            out_rows.extend(parse_daily_weather_items(batch, items, model_id=model_id))
    return out_rows


def _fetch_weather_hourly_today(
    session: requests.Session,
    cells: List[Dict[str, Any]],
    pacer: WeightedApiPacer,
    batch_size: int,
) -> Tuple[List[Tuple[Any, ...]], Optional[int]]:
    out_rows: List[Tuple[Any, ...]] = []
    detected_date_int: Optional[int] = None
    for cs, sub in group_by_selection(cells):
        for batch in chunks(sub, batch_size):
            w = estimate_batch_weighted_calls(len(batch), 7, 1)
            payload = _request_json_with_backoff(
                session,
                FORECAST_API_URL,
                {
                    **coord_params(batch, 5),
                    "models": "ecmwf_ifs",
                    "cell_selection": cs,
                    "forecast_days": 1,
                    "hourly": HOURLY_7_VARS,
                    "timezone": "Asia/Ho_Chi_Minh",
                },
                pacer,
                w,
            )
            items = payload if isinstance(payload, list) else [payload]
            rows, d_int = parse_weather_hourly_items(batch, items)
            out_rows.extend(rows)
            if detected_date_int is None and d_int is not None:
                detected_date_int = d_int
    return out_rows, detected_date_int


def _fetch_ensemble(
    session: requests.Session,
    cells: List[Dict[str, Any]],
    pacer: WeightedApiPacer,
    batch_size: int,
) -> List[Tuple[Any, ...]]:
    out_rows: List[Tuple[Any, ...]] = []
    for cs, sub in group_by_selection(cells):
        for batch in chunks(sub, batch_size):
            w = estimate_batch_weighted_calls(len(batch), 51, 8)
            payload = _request_json_with_backoff(
                session,
                ENSEMBLE_API_URL,
                {
                    **coord_params(batch, 5),
                    "models": "ecmwf_ifs025",
                    "cell_selection": cs,
                    "past_days": 1,
                    "forecast_days": 7,
                    "hourly": "precipitation",
                    "timezone": "Asia/Ho_Chi_Minh",
                },
                pacer,
                w,
            )
            items = payload if isinstance(payload, list) else [payload]
            rows, fallback_batch = aggregate_ensemble_items(batch, items)
            out_rows.extend(rows)

            if fallback_batch:
                fw = estimate_batch_weighted_calls(len(fallback_batch), 1, 8)
                fpayload = _request_json_with_backoff(
                    session,
                    FORECAST_API_URL,
                    {
                        **coord_params(fallback_batch, 5),
                        "models": "ecmwf_ifs",
                        "cell_selection": cs,
                        "past_days": 1,
                        "forecast_days": 7,
                        "daily": "precipitation_probability_max",
                        "timezone": "Asia/Ho_Chi_Minh",
                    },
                    pacer,
                    fw,
                )
                fitems = fpayload if isinstance(fpayload, list) else [fpayload]
                for cell, fitem in zip(fallback_batch, fitems):
                    fd = fitem.get("daily") or {}
                    cid = int(cell["cell_id"])
                    for t_str, pval in zip(fd.get("time", []), fd.get("precipitation_probability_max", [])):
                        d_int = int(t_str.replace("-", ""))
                        pop_frac = round(float(pval) / 100.0, 4) if pval is not None else None
                        out_rows.append((cid, d_int, pop_frac, None, None, None))
    return out_rows


def _fetch_aq_forecast(
    session: requests.Session,
    cells: List[Dict[str, Any]],
    today_date_int: int,
    pacer: WeightedApiPacer,
    batch_size: int,
) -> Tuple[List[Tuple[Any, ...]], List[Tuple[Any, ...]]]:
    daily_rows: List[Tuple[Any, ...]] = []
    hourly_today_rows: List[Tuple[Any, ...]] = []
    for batch in chunks(cells, batch_size):
        w = estimate_batch_weighted_calls(len(batch), 4, 12)
        payload = _request_json_with_backoff(
            session,
            AIR_QUALITY_API_URL,
            {
                **coord_params(batch, 2),
                "past_days": 7,
                "forecast_days": 5,
                "hourly": "us_aqi,pm2_5,pm10,uv_index",
                "timezone": "Asia/Ho_Chi_Minh",
            },
            pacer,
            w,
        )
        items = payload if isinstance(payload, list) else [payload]
        d_rows, h_rows = aggregate_aq_items(batch, items, today_date_int)
        daily_rows.extend(d_rows)
        hourly_today_rows.extend(h_rows)
    return daily_rows, hourly_today_rows


def _fetch_era5_archive_window(
    session: requests.Session,
    cells: List[Dict[str, Any]],
    start_iso: str,
    end_iso: str,
    pacer: WeightedApiPacer,
    batch_size: int,
) -> List[Tuple[Any, ...]]:
    out_rows: List[Tuple[Any, ...]] = []
    for cs, sub in group_by_selection(cells):
        for batch in chunks(sub, batch_size):
            w = estimate_batch_weighted_calls(len(batch), len(WEATHER_11_COLS), 14)
            payload = _request_json_with_backoff(
                session,
                ARCHIVE_API_URL,
                {
                    **coord_params(batch, 5),
                    "models": "era5_seamless",
                    "cell_selection": cs,
                    "start_date": start_iso,
                    "end_date": end_iso,
                    "daily": ",".join(WEATHER_11_COLS),
                    "timezone": "Asia/Ho_Chi_Minh",
                },
                pacer,
                w,
            )
            items = payload if isinstance(payload, list) else [payload]
            out_rows.extend(parse_daily_weather_items(batch, items, model_id=None))
    return out_rows


def plan_dry_run(
    *,
    mode: str,
    cells_by_model: Dict[str, List[Dict[str, Any]]],
    batch_size: int,
    max_weighted_per_min: float,
) -> Dict[str, Any]:
    """Compute exact HTTP batch plan and estimated Open-Meteo weighted calls without external I/O."""
    today_vn = datetime.now(VN_TZ).date()
    endpoints: List[Dict[str, Any]] = []

    def _add_plan(name: str, url: str, model_id: str, n_vars: int, n_days: int) -> None:
        cells = cells_by_model.get(model_id, [])
        batches = (
            sum(len(list(chunks(sub, batch_size))) for _, sub in group_by_selection(cells))
            if model_id != "cams_global"
            else len(list(chunks(cells, batch_size)))
        )
        endpoints.append(
            {
                "step": name,
                "url": url,
                "model_id": model_id,
                "cells": len(cells),
                "http_batches": batches,
                "estimated_weighted_calls": estimate_batch_weighted_calls(len(cells), n_vars, n_days),
            }
        )

    if mode == "forecast":
        _add_plan("ecmwf_ifs_daily", FORECAST_API_URL, "ecmwf_ifs", len(WEATHER_11_COLS), 17)
        _add_plan("ecmwf_ifs_hourly_today", FORECAST_API_URL, "ecmwf_ifs", 7, 1)
        _add_plan("gfs_seamless_daily", FORECAST_API_URL, "gfs_seamless", len(WEATHER_11_COLS), 17)
        _add_plan("ecmwf_ifs025_ensemble", ENSEMBLE_API_URL, "ecmwf_ifs025", 51, 8)
        _add_plan("cams_global_aq_daily_and_hourly", AIR_QUALITY_API_URL, "cams_global", 4, 12)
    else:
        _add_plan("era5_seamless_archive_14d", ARCHIVE_API_URL, "era5_seamless", len(WEATHER_11_COLS), 14)

    return {
        "mode": mode,
        "dry_run": True,
        "date_vn": today_vn.strftime("%Y-%m-%d"),
        "archive_window": {
            "start_date": (today_vn - timedelta(days=20)).strftime("%Y-%m-%d"),
            "end_date": (today_vn - timedelta(days=7)).strftime("%Y-%m-%d"),
        }
        if mode == "archive"
        else None,
        "batch_size": batch_size,
        "max_weighted_per_min": max_weighted_per_min,
        "total_http_batches": sum(int(e["http_batches"]) for e in endpoints),
        "estimated_weighted_calls": round(sum(float(e["estimated_weighted_calls"]) for e in endpoints), 2),
        "endpoints": endpoints,
    }


def _apply_upserts_common(
    prune_cutoff_int: Optional[int],
    rows_by_kw: Dict[str, Sequence[Tuple[Any, ...]]],
    *,
    client: Optional[TursoHranaClient] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    if client is not None:
        stmts: List[Tuple[str, Tuple[Any, ...]]] = []
        if prune_cutoff_int is not None:
            stmts.append((SQL_PRUNE_FORECASTS, (prune_cutoff_int,)))
            stmts.append((SQL_PRUNE_ENSEMBLE, (prune_cutoff_int,)))
        for out_key, kw_name, sql in UPSERT_SPEC_TABLE:
            batch_rows = rows_by_kw.get(kw_name, ())
            counts[out_key] = len(batch_rows)
            for row in batch_rows:
                stmts.append((sql, tuple(row)))
        client.execute_many_chunked(stmts)
        return counts

    assert db_path is not None
    conn = connect_v2_db(db_path, read_only=False)
    try:
        init_ddl_v4(conn)
        conn.execute("BEGIN IMMEDIATE;")
        if prune_cutoff_int is not None:
            conn.execute(SQL_PRUNE_FORECASTS, (prune_cutoff_int,))
            conn.execute(SQL_PRUNE_ENSEMBLE, (prune_cutoff_int,))
        for out_key, kw_name, sql in UPSERT_SPEC_TABLE:
            batch_rows = rows_by_kw.get(kw_name, ())
            counts[out_key] = len(batch_rows)
            if batch_rows:
                conn.executemany(sql, batch_rows)
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        conn.execute("PRAGMA journal_mode = DELETE;")
    finally:
        conn.close()
    return counts


def apply_upserts_sqlite(
    db_path: Path,
    *,
    prune_cutoff_int: Optional[int] = None,
    **rows_by_kw: Sequence[Tuple[Any, ...]],
) -> Dict[str, int]:
    """Apply pure UPSERT batches cleanly to local SQLite DB (only pruning forecasts older than cutoff)."""
    return _apply_upserts_common(prune_cutoff_int, rows_by_kw, db_path=db_path)


def apply_upserts_turso(
    client: TursoHranaClient,
    *,
    prune_cutoff_int: Optional[int] = None,
    **rows_by_kw: Sequence[Tuple[Any, ...]],
) -> Dict[str, int]:
    """Execute idempotent UPSERT batches over Turso Hrana HTTP v2 `/v2/pipeline`."""
    return _apply_upserts_common(prune_cutoff_int, rows_by_kw, client=client)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point for forecast/archive Open-Meteo synchronization to Turso or local SQLite."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    parser = argparse.ArgumentParser(description="Sync Open-Meteo Public APIs into Turso v2.0 DB via UPSERT.")
    parser.add_argument("--mode", required=True, choices=["forecast", "archive"])
    parser.add_argument("--dry-run", action="store_true", help="Compute HTTP batch/weight plan without external writes.")
    parser.add_argument("--db-path", type=Path, default=None, help="Target local SQLite DB explicitly instead of remote Turso.")
    parser.add_argument("--batch-size", type=int, default=24, help="Grid cells per Open-Meteo HTTP batch (20-25 recommended).")
    parser.add_argument("--max-weighted-per-min", type=float, default=420.0, help="Weighted calls/minute rate ceiling (< 450).")
    args = parser.parse_args(list(argv) if argv is not None else None)

    t0 = time.perf_counter()
    turso_url = os.environ.get("TURSO_DB_URL", "").strip() or os.environ.get("TURSO_DATABASE_URL", "").strip()
    turso_token = os.environ.get("TURSO_AUTH_TOKEN", "").strip() or os.environ.get("TURSO_DB_TOKEN", "").strip()

    hrana_client: Optional[TursoHranaClient] = None
    try:
        # Strict source/target symmetry: explicit `--db-path` reads and writes ONLY that SQLite file.
        if args.db_path is not None:
            if not args.db_path.exists():
                raise SystemExit(f"Provided --db-path does not exist: {args.db_path}")
            cells_by_model = _load_grid_cells_from_sqlite(args.db_path)
        elif turso_url and turso_token:
            hrana_client = TursoHranaClient(turso_url, turso_token)
            rows = hrana_client.select_rows(
                "SELECT cell_id, model_id, grid_lat, grid_lon, cell_selection FROM model_grid_cells ORDER BY model_id, cell_id"
            )
            cells_by_model = {}
            for r in rows:
                cells_by_model.setdefault(str(r["model_id"]), []).append(r)
        elif DEFAULT_LOCAL_DB.exists() and args.dry_run:
            cells_by_model = _load_grid_cells_from_sqlite(DEFAULT_LOCAL_DB)
        else:
            raise SystemExit("Provide --db-path or set TURSO_DB_URL + TURSO_AUTH_TOKEN.")

        if args.dry_run:
            report = plan_dry_run(
                mode=args.mode,
                cells_by_model=cells_by_model,
                batch_size=args.batch_size,
                max_weighted_per_min=args.max_weighted_per_min,
            )
            report["elapsed_s"] = round(time.perf_counter() - t0, 3)
            print(json.dumps(report, indent=2, ensure_ascii=False))
            return 0

        pacer = WeightedApiPacer(max_weighted_per_min=args.max_weighted_per_min)
        today_vn = datetime.now(VN_TZ).date()
        today_int = int(today_vn.strftime("%Y%m%d"))
        prune_cutoff = int((today_vn - timedelta(days=14)).strftime("%Y%m%d"))

        fc_rows: List[Tuple[Any, ...]] = []
        ens_rows: List[Tuple[Any, ...]] = []
        wx_hr_rows: List[Tuple[Any, ...]] = []
        aq_daily_rows: List[Tuple[Any, ...]] = []
        aq_hr_rows: List[Tuple[Any, ...]] = []
        hist_rows: List[Tuple[Any, ...]] = []

        with requests.Session() as session:
            if args.mode == "forecast":
                ecmwf_cells = cells_by_model.get("ecmwf_ifs", [])
                gfs_cells = cells_by_model.get("gfs_seamless", [])
                ens_cells = cells_by_model.get("ecmwf_ifs025", [])
                aq_cells = cells_by_model.get("cams_global", [])

                fc_rows.extend(_fetch_forecasts_daily(session, "ecmwf_ifs", ecmwf_cells, pacer, args.batch_size))
                fc_rows.extend(_fetch_forecasts_daily(session, "gfs_seamless", gfs_cells, pacer, args.batch_size))
                wx_hr_rows, detected_int = _fetch_weather_hourly_today(session, ecmwf_cells, pacer, args.batch_size)
                if detected_int is not None:
                    today_int = detected_int
                ens_rows = _fetch_ensemble(session, ens_cells, pacer, args.batch_size)
                aq_daily_rows, aq_hr_rows = _fetch_aq_forecast(session, aq_cells, today_int, pacer, args.batch_size)
            else:
                start_iso = (today_vn - timedelta(days=20)).strftime("%Y-%m-%d")
                end_iso = (today_vn - timedelta(days=7)).strftime("%Y-%m-%d")
                hist_rows = _fetch_era5_archive_window(
                    session, cells_by_model.get("era5_seamless", []), start_iso, end_iso, pacer, args.batch_size
                )

        if args.db_path is not None:
            counts = apply_upserts_sqlite(
                args.db_path,
                prune_cutoff_int=prune_cutoff if args.mode == "forecast" else None,
                fc_rows=fc_rows,
                ens_rows=ens_rows,
                wx_hr_rows=wx_hr_rows,
                aq_daily_rows=aq_daily_rows,
                aq_hr_rows=aq_hr_rows,
                hist_rows=hist_rows,
            )
        else:
            assert hrana_client is not None
            counts = apply_upserts_turso(
                hrana_client,
                prune_cutoff_int=prune_cutoff if args.mode == "forecast" else None,
                fc_rows=fc_rows,
                ens_rows=ens_rows,
                wx_hr_rows=wx_hr_rows,
                aq_daily_rows=aq_daily_rows,
                aq_hr_rows=aq_hr_rows,
                hist_rows=hist_rows,
            )

        summary = {
            "mode": args.mode,
            "dry_run": False,
            "weighted_calls_used": pacer.total_weighted_calls,
            "elapsed_s": round(time.perf_counter() - t0, 2),
            **counts,
        }
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0
    finally:
        if hrana_client is not None:
            hrana_client.close()


if __name__ == "__main__":
    raise SystemExit(main())
