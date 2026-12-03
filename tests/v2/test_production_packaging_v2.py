"""Unit and integration tests for Open-Meteo v2.0 Wave C production packaging."""

from __future__ import annotations

import ast
from datetime import datetime, timedelta
import importlib
import json
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.v2 import sync_turso_production  # noqa: E402
from src.v2.app import create_v2_app, resolve_cors_allow_origins  # noqa: E402
from src.v2.db_schema import connect_v2_db, init_ddl_v4, normalize_vi_search  # noqa: E402
from src.v2.store import V2WeatherStore, redact_v2_diagnostics  # noqa: E402


def _seed_v2_fixture_db(db_path: Path) -> None:
    conn = connect_v2_db(db_path, read_only=False)
    try:
        init_ddl_v4(conn)
        conn.executemany(
            "INSERT INTO admin_units VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            [
                (1, "79", "Thành phố Hồ Chí Minh", normalize_vi_search("Thành phố Hồ Chí Minh"), "province", None, 10.7769, 106.7009, 12.0, "land", 1),
                (2, "01", "Thành phố Hà Nội", normalize_vi_search("Thành phố Hà Nội"), "province", None, 21.0285, 105.8542, 19.0, "land", 1),
                (37, "26734", "Phường Sài Gòn", normalize_vi_search("Phường Sài Gòn Thành phố Hồ Chí Minh"), "ward", 1, 10.775, 106.701, 12.0, "land", 1),
            ],
        )
        conn.executemany(
            "INSERT INTO model_grid_cells VALUES (?,?,?,?,?)",
            [
                (1, "era5_seamless", 10.8, 106.7, "land"),
                (2, "ecmwf_ifs", 10.79, 106.71, "land"),
                (3, "gfs_seamless", 10.72, 106.76, "land"),
                (4, "ecmwf_ifs025", 10.75, 106.75, "land"),
                (5, "cams_global", 10.8, 106.8, "land"),
            ],
        )
        ugm = []
        for uid in (1, 2, 37):
            ugm.extend([(uid, "era5_seamless", 1), (uid, "ecmwf_ifs", 2), (uid, "gfs_seamless", 3), (uid, "ecmwf_ifs025", 4), (uid, "cams_global", 5)])
        conn.executemany("INSERT INTO unit_grid_map VALUES (?,?,?)", ugm)

        today_vn = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
        today_int = int(today_vn.strftime("%Y%m%d"))
        hist_date = int((today_vn - timedelta(days=9)).strftime("%Y%m%d"))
        conn.execute(
            "INSERT INTO weather_daily_history VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (1, hist_date, 61, 8.5, 8.5, 4.0, 32.0, 25.0, 36.0, 78.0, 14.0, 25.0, 135),
        )
        for off in range(-2, 7):
            d_i = int((today_vn + timedelta(days=off)).strftime("%Y%m%d"))
            conn.execute(
                "INSERT INTO forecasts_daily_latest VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                ("ecmwf_ifs", 2, d_i, 3, 10.0, 10.0, 2.0, 33.0, 25.0, 37.0, 74.0, 16.0, 27.0, 135),
            )
            conn.execute("INSERT INTO ensemble_daily_latest VALUES (?,?,?,?,?,?)", (4, d_i, 0.72, 6.4, 18.2, 26.0))
            conn.execute("INSERT INTO air_quality_daily VALUES (?,?,?,?,?,?,?,?)", (5, d_i, 66, 18.0, 26.0, 29.0, 8.0, "forecast"))

        wx_hr = [(2, hr, today_int, 2, 0.2, 0.2, 40, 27.5, 76.0, 11.0) for hr in range(24)]
        aq_hr = [(5, hr, today_int, 64, 18.2, 5.5) for hr in range(24)]
        conn.executemany("INSERT INTO weather_hourly_today VALUES (?,?,?,?,?,?,?,?,?,?)", wx_hr)
        conn.executemany("INSERT INTO air_quality_hourly_today VALUES (?,?,?,?,?,?)", aq_hr)
        conn.commit()
    finally:
        conn.close()
    conn_ro = connect_v2_db(db_path, read_only=False)
    try:
        conn_ro.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        conn_ro.execute("PRAGMA journal_mode = DELETE;")
    finally:
        conn_ro.close()


class _TupleCursorWrapper:
    """Force plain tuple rows (mimicking real libsql Python SDK behavior)."""

    def __init__(self, inner: sqlite3.Cursor) -> None:
        self._inner = inner

    @property
    def description(self):
        return self._inner.description

    def fetchone(self):
        r = self._inner.fetchone()
        return tuple(r) if r is not None else None

    def fetchall(self):
        return [tuple(r) for r in self._inner.fetchall()]

    def fetchmany(self, size=None):
        rows = self._inner.fetchmany(size) if size is not None else self._inner.fetchmany()
        return [tuple(r) for r in rows]


class _FakeLibsqlConnection:
    def __init__(self, seed_db: Path, replica_path: Path, counters: dict) -> None:
        self._seed_db = seed_db
        self._replica_path = replica_path
        self._counters = counters
        self._conn: sqlite3.Connection | None = None

    def sync(self) -> None:
        self._counters["sync_calls"] += 1
        self._replica_path.parent.mkdir(parents=True, exist_ok=True)
        if not self._replica_path.exists():
            self._replica_path.write_bytes(self._seed_db.read_bytes())
        if self._conn is None:
            self._conn = sqlite3.connect(str(self._replica_path), check_same_thread=False)

    def execute(self, sql: str, params=()):
        if self._conn is None:
            self.sync()
        assert self._conn is not None
        if sql.strip().upper().startswith("PRAGMA"):
            raise AssertionError(f"Forbidden PRAGMA forwarded to libsql: {sql}")
        cur = self._conn.execute(sql, tuple(params)) if params else self._conn.execute(sql)
        return _TupleCursorWrapper(cur)

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None


def test_turso_replica_mode_with_tuple_libsql_adapter_and_secret_redaction(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_db = tmp_path / "remote_turso_seed.db"
    replica_db = tmp_path / "replica_dir" / "vn_rainfall_v2.db"
    _seed_v2_fixture_db(seed_db)

    counters = {"sync_calls": 0}
    fake_url = "libsql://secret-v2-db.turso.io"
    fake_token = "eyJhbGciOiJFZERTQSJ9.super_secret_payload_token"

    def fake_connect(database: str, *, sync_url: str, auth_token: str):
        assert sync_url == fake_url
        assert auth_token == fake_token
        return _FakeLibsqlConnection(seed_db, Path(database), counters)

    fake_libsql_mod = SimpleNamespace(connect=fake_connect)
    orig_import = importlib.import_module

    def patched_import(name: str, package=None):
        if name == "libsql":
            return fake_libsql_mod
        return orig_import(name, package)

    monkeypatch.setattr(importlib, "import_module", patched_import)
    monkeypatch.setenv("STORE_MODE", "turso_replica")
    monkeypatch.setenv("TURSO_DB_URL", fake_url)
    monkeypatch.setenv("TURSO_RO_TOKEN", fake_token)
    monkeypatch.setenv("REPLICA_PATH", str(replica_db))
    monkeypatch.delenv("SYNC_INTERVAL_SECONDS", raising=False)

    app = create_v2_app()
    with TestClient(app) as client:
        assert counters["sync_calls"] >= 1
        rh = client.get("/api/v2/health")
        assert rh.status_code == 200
        hj = rh.json()
        assert hj["status"] == "healthy"
        assert hj["integrity_check"] == "ok"
        assert hj["store_mode"] == "turso_replica"
        assert hj["db_ready"] is True
        assert hj["last_sync_at_utc"] is not None
        assert hj["sync_interval_seconds"] == 3600
        assert hj["latest_data_date"] is not None
        serialized = json.dumps(hj)
        assert fake_url not in serialized
        assert fake_token not in serialized
        assert "vn_rainfall_v2.db" not in serialized

        assert client.get("/api/v2/locations/search", params={"q": "ho chi minh"}).status_code == 200
        assert client.get("/api/v2/forecast/1").status_code == 200
        assert client.get("/api/v2/observations/hourly", params={"unit_ids": "1,37,2"}).status_code == 200

        today_vn = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
        r_obs = client.get(
            "/api/v2/observations",
            params={
                "unit_ids": "1,37,2",
                "start_date": (today_vn - timedelta(days=10)).strftime("%Y-%m-%d"),
                "end_date": today_vn.strftime("%Y-%m-%d"),
            },
        )
        assert r_obs.status_code == 200
        assert len(r_obs.json()["series"]) == 3

        assert app.state.v2_store.sync_replica() is True
        assert counters["sync_calls"] >= 2
        rh2 = client.get("/api/v2/health")
        assert rh2.status_code == 200
        assert rh2.json()["status"] == "healthy"
        assert rh2.json()["integrity_check"] == "ok"
        assert rh2.json()["db_ready"] is True

    redacted = redact_v2_diagnostics(f"Failed connecting {fake_url} bearer={fake_token} at /app/replica_data/vn_rainfall_v2.db")
    assert fake_url not in redacted and fake_token not in redacted and "vn_rainfall_v2.db" not in redacted


def test_turso_replica_missing_credentials_fails_fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TURSO_DB_URL", raising=False)
    monkeypatch.delenv("TURSO_RO_TOKEN", raising=False)
    with pytest.raises(ValueError, match="TURSO_RO_TOKEN"):
        V2WeatherStore(store_mode="turso_replica")


def test_cors_trailing_slash_normalization_and_production_docs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "cors_v2.db"
    _seed_v2_fixture_db(db_path)

    monkeypatch.setenv(
        "CORS_ALLOW_ORIGINS",
        "https://daily-rainfall-forecasting-system.22520630.workers.dev/, http://localhost:5173/ ",
    )
    assert resolve_cors_allow_origins() == [
        "https://daily-rainfall-forecasting-system.22520630.workers.dev",
        "http://localhost:5173",
    ]

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("ENABLE_API_DOCS", raising=False)
    app = create_v2_app(db_path=db_path, store_mode="local")
    with TestClient(app) as client:
        resp = client.get(
            "/api/v2/health",
            headers={"Origin": "https://daily-rainfall-forecasting-system.22520630.workers.dev"},
        )
        assert resp.status_code == 200
        assert (
            resp.headers.get("access-control-allow-origin")
            == "https://daily-rainfall-forecasting-system.22520630.workers.dev"
        )
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404


def test_sync_turso_production_pacer_dry_run_and_upsert(tmp_path: Path, capsys) -> None:
    # 1. Verify weighted pacer sleeps cleanly when 60s window ceiling would be exceeded
    fake_now = [100.0]
    sleeps = []

    def fake_clock() -> float:
        return fake_now[0]

    def fake_sleep(sec: float) -> None:
        sleeps.append(round(sec, 2))
        fake_now[0] += sec

    pacer = sync_turso_production.WeightedApiPacer(
        max_weighted_per_min=50.0,
        window_seconds=60.0,
        clock_fn=fake_clock,
        sleep_fn=fake_sleep,
    )
    pacer.acquire(30.0)
    pacer.acquire(30.0)
    assert len(sleeps) == 1 and sleeps[0] >= 60.0
    assert pacer.total_weighted_calls == 60.0

    # 2. Verify --dry-run on seeded SQLite DB (both forecast & archive) makes zero mutations
    db_path = tmp_path / "sync_test.db"
    _seed_v2_fixture_db(db_path)

    rc_f = sync_turso_production.main(["--mode", "forecast", "--dry-run", "--db-path", str(db_path)])
    assert rc_f == 0
    out_f = json.loads(capsys.readouterr().out)
    assert out_f["mode"] == "forecast" and out_f["dry_run"] is True and out_f["total_http_batches"] >= 1

    rc_a = sync_turso_production.main(["--mode", "archive", "--dry-run", "--db-path", str(db_path)])
    assert rc_a == 0
    out_a = json.loads(capsys.readouterr().out)
    assert out_a["mode"] == "archive" and out_a["dry_run"] is True and out_a["archive_window"] is not None

    # 3. Verify apply_upserts_sqlite preserves unexpired dates (no DELETE ALL!) & updates existing rows cleanly
    today_vn = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    today_int = int(today_vn.strftime("%Y%m%d"))
    stale_int = int((today_vn - timedelta(days=20)).strftime("%Y%m%d"))
    keep_int = int((today_vn + timedelta(days=5)).strftime("%Y%m%d"))

    conn = connect_v2_db(db_path, read_only=False)
    try:
        conn.execute(
            "INSERT INTO forecasts_daily_latest VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("gfs_seamless", 3, stale_int, 1, 0.0, 0.0, 0.0, 30.0, 24.0, 32.0, 70.0, 10.0, 15.0, 90),
        )
        conn.execute(
            "INSERT INTO forecasts_daily_latest VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("gfs_seamless", 3, keep_int, 1, 5.0, 5.0, 2.0, 30.0, 24.0, 32.0, 70.0, 10.0, 15.0, 90),
        )
        conn.commit()
    finally:
        conn.close()

    cutoff = int((today_vn - timedelta(days=14)).strftime("%Y%m%d"))
    sync_turso_production.apply_upserts_sqlite(
        db_path,
        prune_cutoff_int=cutoff,
        fc_rows=[("ecmwf_ifs", 2, today_int, 95, 22.5, 22.5, 6.0, 31.0, 24.5, 35.0, 82.0, 18.0, 30.0, 140)],
        ens_rows=[(4, today_int, 0.88, 12.0, 25.0, 31.0)],
        wx_hr_rows=[(2, 12, today_int, 80, 3.2, 3.2, 85, 29.0, 80.0, 14.5)],
        aq_daily_rows=[(5, today_int, 92, 24.5, 34.0, 41.0, 9.2, "forecast")],
        aq_hr_rows=[(5, 12, today_int, 92, 24.5, 9.2)],
        hist_rows=[(1, stale_int, 3, 4.2, 4.2, 1.0, 33.0, 25.0, 36.0, 75.0, 12.0, 20.0, 110)],
    )

    check_conn = connect_v2_db(db_path, read_only=True)
    try:
        assert check_conn.execute("SELECT COUNT(*) FROM forecasts_daily_latest WHERE date_int = ?", (stale_int,)).fetchone()[0] == 0
        assert check_conn.execute("SELECT precipitation_sum FROM forecasts_daily_latest WHERE model_id='gfs_seamless' AND date_int = ?", (keep_int,)).fetchone()[0] == 5.0
        assert check_conn.execute("SELECT precipitation_sum FROM forecasts_daily_latest WHERE model_id='ecmwf_ifs' AND date_int = ?", (today_int,)).fetchone()[0] == 22.5
        assert check_conn.execute("SELECT pop_prob FROM ensemble_daily_latest WHERE date_int = ?", (today_int,)).fetchone()[0] == 0.88
        assert check_conn.execute("SELECT weather_code FROM weather_hourly_today WHERE hour_of_day = 12").fetchone()[0] == 80
        assert check_conn.execute("SELECT us_aqi FROM air_quality_hourly_today WHERE hour_of_day = 12").fetchone()[0] == 92
        assert check_conn.execute("SELECT precipitation_sum FROM weather_daily_history WHERE date_int = ?", (stale_int,)).fetchone()[0] == 4.2
    finally:
        check_conn.close()

    # 4. Assert sync_turso_production.py has zero v1/ML imports
    sync_src = (REPO_ROOT / "scripts" / "v2" / "sync_turso_production.py").read_text(encoding="utf-8")
    tree = ast.parse(sync_src)
    for node in ast.walk(tree):
        mods = [a.name for a in node.names] if isinstance(node, ast.Import) else ([node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
        for mod in mods:
            assert not mod.startswith(("src.api", "src.data", "src.inference", "src.models")), f"Forbidden v1 import {mod}"


def test_ensemble_aggregator_ragged_and_fallback_guards() -> None:
    from scripts.v2.om_sync_common import aggregate_ensemble_items

    cells = [{"cell_id": 4}, {"cell_id": 99}]
    items = [
        # Cell 4: ragged second member (shorter length) + valid member -> aggregates cleanly without TypeError/ValueError
        {
            "hourly": {
                "time": [f"2026-11-30T{h:02d}:00" for h in range(24)],
                "precipitation_member01": [1.0] * 24,
                "precipitation_member02": [0.0, None],
            }
        },
        # Cell 99: all None members -> routed cleanly to fallback_batch
        {
            "hourly": {
                "time": [f"2026-11-30T{h:02d}:00" for h in range(24)],
                "precipitation": [None] * 24,
            }
        },
    ]
    rows, fallback = aggregate_ensemble_items(cells, items)
    assert len(rows) == 1 and rows[0][0] == 4 and rows[0][2] == 0.5
    assert [c["cell_id"] for c in fallback] == [99]
