"""Unit and integration tests for `scripts/v2/seed_turso_from_local.py` (Wave C.1 WP-3)."""

from __future__ import annotations

import importlib
import json
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.v2 import seed_turso_from_local as seeder  # noqa: E402
from src.v2.db_schema import connect_v2_db, init_ddl_v4, normalize_vi_search  # noqa: E402


def _create_10_table_fixture_db(db_path: Path, *, history_days_per_cell: int = 8) -> None:
    conn = connect_v2_db(db_path, read_only=False)
    try:
        init_ddl_v4(conn)
        conn.executemany(
            "INSERT INTO admin_units VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            [
                (1, "79", "Thành phố Hồ Chí Minh", normalize_vi_search("Thành phố Hồ Chí Minh"), "province", None, 10.7769, 106.7009, 12.0, "land", 1),
                (37, "26734", "Phường Sài Gòn", normalize_vi_search("Phường Sài Gòn Thành phố Hồ Chí Minh"), "ward", 1, 10.775, 106.701, 12.0, "land", 1),
            ],
        )
        conn.executemany(
            "INSERT INTO location_aliases VALUES (?,?,?,?,?,?)",
            [
                (1, "Thành phố Hồ Chí Minh", "thanh pho ho chi minh", "province", 1, "merged unchanged"),
                (2, "Phường Bến Nghé", "phuong ben nghe", "ward", 37, "merged into Sài Gòn"),
            ],
        )
        conn.executemany(
            "INSERT INTO model_grid_cells VALUES (?,?,?,?,?)",
            [
                (10, "era5_seamless", 10.8, 106.7, "land"),
                (11, "era5_seamless", 10.9, 106.8, "land"),
                (20, "ecmwf_ifs", 10.79, 106.71, "land"),
                (30, "gfs_seamless", 10.72, 106.76, "land"),
                (40, "ecmwf_ifs025", 10.75, 106.75, "land"),
                (50, "cams_global", 10.8, 106.8, "land"),
            ],
        )
        conn.executemany(
            "INSERT INTO unit_grid_map VALUES (?,?,?)",
            [
                (1, "era5_seamless", 10),
                (1, "ecmwf_ifs", 20),
                (1, "gfs_seamless", 30),
                (1, "ecmwf_ifs025", 40),
                (1, "cams_global", 50),
                (37, "era5_seamless", 11),
            ],
        )
        conn.executemany(
            "INSERT INTO forecasts_daily_latest VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                ("ecmwf_ifs", 20, 20261130, 3, 12.0, 12.0, 4.0, 33.0, 25.0, 37.0, 76.0, 15.0, 24.0, 120),
                ("gfs_seamless", 30, 20261130, 2, 4.0, 4.0, 1.0, 32.5, 25.5, 36.0, 74.0, 12.0, 19.0, 110),
            ],
        )
        conn.execute(
            "INSERT INTO ensemble_daily_latest VALUES (?,?,?,?,?,?)",
            (40, 20261130, 0.72, 6.4, 18.2, 26.0),
        )
        conn.executemany(
            "INSERT INTO weather_hourly_today VALUES (?,?,?,?,?,?,?,?,?,?)",
            [(20, hr, 20261130, 2, 0.2, 0.2, 35, 28.0, 75.0, 10.5) for hr in range(4)],
        )
        conn.executemany(
            "INSERT INTO air_quality_hourly_today VALUES (?,?,?,?,?,?)",
            [(50, hr, 20261130, 62, 17.5, 4.5) for hr in range(4)],
        )

        aq_rows = [
            (50, 20261101 + d, 60 + d, 16.0, 24.0, 27.0, 7.0, "archive")
            for d in range(history_days_per_cell)
        ]
        conn.executemany("INSERT INTO air_quality_daily VALUES (?,?,?,?,?,?,?,?)", aq_rows)

        wx_rows = []
        for cid in (10, 11):
            for d in range(history_days_per_cell):
                wx_rows.append((cid, 20261001 + d, 61, 5.0 + d, 5.0 + d, 3.0, 32.0, 25.0, 36.0, 78.0, 13.0, 21.0, 135))
        conn.executemany("INSERT INTO weather_daily_history VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", wx_rows)
        conn.commit()
    finally:
        conn.close()


class _FakeRemoteLibsqlConn:
    """Fake libsql remote connection backed by a temporary SQLite database file."""

    def __init__(self, remote_db_path: Path, write_log: list[str]) -> None:
        self._conn = sqlite3.connect(str(remote_db_path))
        self._write_log = write_log

    def execute(self, sql: str, params=()):
        sql_up = sql.strip().upper()
        if sql_up.startswith(("INSERT", "REPLACE", "CREATE")):
            self._write_log.append(sql_up.split()[0])
        if params:
            return self._conn.execute(sql, tuple(params))
        return self._conn.execute(sql)

    def commit(self) -> None:
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()


def _patch_fake_libsql(
    monkeypatch: pytest.MonkeyPatch,
    remote_db_path: Path,
    expected_url: str,
    expected_token: str,
) -> list[str]:
    write_log: list[str] = []

    def fake_connect(url: str, *, auth_token: str):
        assert url == expected_url
        assert auth_token == expected_token
        return _FakeRemoteLibsqlConn(remote_db_path, write_log)

    fake_mod = SimpleNamespace(connect=fake_connect)
    orig_import = importlib.import_module

    def patched_import(name: str, package=None):
        if name == "libsql":
            return fake_mod
        return orig_import(name, package)

    monkeypatch.setattr(importlib, "import_module", patched_import)
    return write_log


def test_dry_run_plan_without_credentials_and_optional_local_db_smoke(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    db_path = tmp_path / "fixture_v2.db"
    _create_10_table_fixture_db(db_path, history_days_per_cell=6)

    for key in ("TURSO_V2_DB_URL", "TURSO_DB_URL", "TURSO_V2_DB_TOKEN", "TURSO_V2_RW_TOKEN", "TURSO_AUTH_TOKEN"):
        monkeypatch.delenv(key, raising=False)

    rc = seeder.main(["--db-path", str(db_path), "--env-file", str(tmp_path / "missing.env"), "--dry-run", "--batch-size", "4"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert len(payload["tables"]) == 10
    by_name = {t["table"]: t for t in payload["tables"]}
    assert by_name["weather_daily_history"]["rows"] == 12
    # 2 cells * ceil(6 / 4) = 4 batches
    assert by_name["weather_daily_history"]["batches"] == 4

    real_local_db = REPO_ROOT / "data" / "v2_local" / "vn_rainfall_v2.db"
    if real_local_db.exists():
        rc_real = seeder.main(["--db-path", str(real_local_db), "--dry-run"])
        assert rc_real == 0
        real_payload = json.loads(capsys.readouterr().out)
        assert len(real_payload["tables"]) == 10


def test_seed_full_10_tables_via_fake_libsql_and_second_run_idempotent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    local_db = tmp_path / "local.db"
    remote_db = tmp_path / "remote.db"
    _create_10_table_fixture_db(local_db, history_days_per_cell=10)

    fake_url = "libsql://test-v2-seed.turso.io"
    fake_token = "eyJhbGciOiJFZERTQSJ9.test_rw_token_payload"
    monkeypatch.setenv("TURSO_V2_DB_URL", fake_url)
    monkeypatch.setenv("TURSO_V2_DB_TOKEN", fake_token)

    write_log = _patch_fake_libsql(monkeypatch, remote_db, fake_url, fake_token)

    rc1 = seeder.main(["--db-path", str(local_db), "--transport", "libsql", "--batch-size", "4"])
    assert rc1 == 0
    assert any(op == "INSERT" for op in write_log)

    with sqlite3.connect(str(local_db)) as lc, sqlite3.connect(str(remote_db)) as rc_conn:
        for tbl, _ in seeder.DOMAIN_TABLE_SPECS:
            assert lc.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0] == rc_conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]

    # Second run must skip all already-complete tables & cell_ids with zero INSERT writes
    write_log.clear()
    rc2 = seeder.main(["--db-path", str(local_db), "--transport", "libsql", "--batch-size", "4"])
    assert rc2 == 0
    assert "INSERT" not in write_log


def test_seed_tables_filter_and_cell_resume_from_partial_cell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    local_db = tmp_path / "local_resume.db"
    remote_db = tmp_path / "remote_resume.db"
    _create_10_table_fixture_db(local_db, history_days_per_cell=8)

    fake_url = "libsql://test-v2-resume.turso.io"
    fake_token = "eyJhbGciOiJFZERTQSJ9.test_resume_rw_token"
    monkeypatch.setenv("TURSO_V2_DB_URL", fake_url)
    monkeypatch.setenv("TURSO_V2_DB_TOKEN", fake_token)

    # Pre-seed remote with all parent tables, COMPLETE cell_id=10 (8 rows), and HALF cell_id=11 (4 rows)
    with sqlite3.connect(str(remote_db)) as rconn:
        init_ddl_v4(rconn)
        with sqlite3.connect(str(local_db)) as lconn:
            for tbl in ("admin_units", "location_aliases", "model_grid_cells", "unit_grid_map"):
                rows = lconn.execute(f"SELECT * FROM {tbl}").fetchall()
                ph = ",".join(["?"] * len(rows[0]))
                rconn.executemany(f"INSERT INTO {tbl} VALUES ({ph})", rows)
            wx10 = lconn.execute("SELECT * FROM weather_daily_history WHERE cell_id = 10").fetchall()
            wx11_half = lconn.execute("SELECT * FROM weather_daily_history WHERE cell_id = 11 ORDER BY date_int LIMIT 4").fetchall()
            rconn.executemany(f"INSERT INTO weather_daily_history VALUES ({','.join(['?'] * 13)})", wx10 + wx11_half)
            rconn.commit()

    write_log = _patch_fake_libsql(monkeypatch, remote_db, fake_url, fake_token)
    rc = seeder.main(
        [
            "--db-path",
            str(local_db),
            "--transport",
            "libsql",
            "--tables",
            "weather_daily_history,air_quality_daily",
            "--batch-size",
            "3",
        ]
    )
    assert rc == 0
    # cell 10 was skipped, cell 11 had 8 rows (batches of 3 => 3 batches) + air_quality_daily 8 rows (3 batches) = 6 INSERTs
    assert write_log.count("INSERT") == 6

    with sqlite3.connect(str(remote_db)) as rconn:
        assert rconn.execute("SELECT COUNT(*) FROM weather_daily_history WHERE cell_id = 10").fetchone()[0] == 8
        assert rconn.execute("SELECT COUNT(*) FROM weather_daily_history WHERE cell_id = 11").fetchone()[0] == 8
        assert rconn.execute("SELECT COUNT(*) FROM air_quality_daily").fetchone()[0] == 8


def test_seed_credentials_precedence_redaction_and_invalid_tables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "TURSO_V2_DB_URL=libsql://dotenv-url.turso.io\nTURSO_V2_RW_TOKEN=dotenv_rw_secret_1234\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("TURSO_V2_DB_URL", "libsql://env-override.turso.io")
    monkeypatch.setenv("TURSO_V2_DB_TOKEN", "env_override_secret_9999")
    url, tok = seeder.resolve_seed_credentials(env_file=env_file)
    assert url == "libsql://env-override.turso.io"
    assert tok == "env_override_secret_9999"

    db_path = tmp_path / "inv.db"
    _create_10_table_fixture_db(db_path, history_days_per_cell=2)
    with pytest.raises(ValueError, match="Unsupported table"):
        seeder.main(["--db-path", str(db_path), "--tables", "unknown_table", "--dry-run"])

    # Auto transport fallback to Hrana when libsql is missing + error redaction on libsql failures
    orig_import = importlib.import_module

    def missing_libsql(name: str, package=None):
        if name == "libsql":
            raise ImportError("No module named 'libsql'")
        return orig_import(name, package)

    monkeypatch.setattr(importlib, "import_module", missing_libsql)
    kind, target = seeder.create_seed_target("auto", "libsql://secret-db.turso.io", "secret_tok_987654")
    assert kind == "hrana"
    target.close()

    class _ExplodingConn:
        def execute(self, sql: str, params=()):
            raise RuntimeError("failed connecting to libsql://secret-db.turso.io with secret_tok_987654")

        def commit(self) -> None:
            pass

        def close(self) -> None:
            pass

    monkeypatch.setattr(
        importlib,
        "import_module",
        lambda name, package=None: SimpleNamespace(connect=lambda u, auth_token: _ExplodingConn())
        if name == "libsql"
        else orig_import(name, package),
    )
    _, lib_target = seeder.create_seed_target("libsql", "libsql://secret-db.turso.io", "secret_tok_987654")
    with pytest.raises(RuntimeError) as exc_info:
        lib_target.fetch_table_count("admin_units")
    assert "secret-db.turso.io" not in str(exc_info.value)
    assert "secret_tok_987654" not in str(exc_info.value)

    # Initial connect() failure must also be redacted
    def _exploding_connect(url: str, *, auth_token: str):
        raise ConnectionError(f"cannot reach {url} using {auth_token}")

    monkeypatch.setattr(
        importlib,
        "import_module",
        lambda name, package=None: SimpleNamespace(connect=_exploding_connect)
        if name == "libsql"
        else orig_import(name, package),
    )
    with pytest.raises(RuntimeError) as conn_exc:
        seeder.create_seed_target("libsql", "libsql://secret-db.turso.io", "secret_tok_987654")
    assert "secret-db.turso.io" not in str(conn_exc.value)
    assert "secret_tok_987654" not in str(conn_exc.value)

    # Multi-row statement builder stays strictly < 12,000 bind params
    big_rows = [(i, 20261101, 1, 0.0, 0.0, 0.0, 30.0, 24.0, 32.0, 70.0, 10.0, 15.0, 90) for i in range(1500)]
    cols_13 = [f"c{k}" for k in range(13)]
    chunked = seeder._build_chunked_replace_stmts("weather_daily_history", cols_13, big_rows)
    assert all(len(flat_args) < 12000 for _, flat_args in chunked)

    # Parity mismatch returns False
    local_conn = connect_v2_db(db_path, read_only=True)
    try:
        mismatch_target = SimpleNamespace(fetch_table_count=lambda tbl: 999999)
        assert seeder.verify_parity(local_conn, mismatch_target, (("admin_units", "unit_id"),)) is False
    finally:
        local_conn.close()
