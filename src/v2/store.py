"""Read-only SQLite DDL v4 store and domain logic for DS108 Open-Meteo v2.0."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import importlib
import logging
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from src.v2.db_schema import connect_v2_db, normalize_vi_search
from src.v2.schemas import (
    AirQualityToday,
    ForecastDayItem,
    ForecastV2Response,
    HealthV2Response,
    HourlyObservationPointSeries,
    HourlyObservationSummary,
    HourlyObservationsV2Response,
    HourlyPointV2,
    LocationSearchItem,
    LocationSearchResponse,
    MapColorStop,
    MapMetricValue,
    MapSnapshotResponse,
    ObservationDayItem,
    ObservationPeriodSummary,
    ObservationPointSeries,
    ObservationsV2Response,
    TodayHighlights,
    YesterdayWeatherItem,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_V2_DB_PATH = REPO_ROOT / "data" / "v2_local" / "vn_rainfall_v2.db"
DEFAULT_SYNC_INTERVAL_SECONDS = 3600
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

MAP_METRIC_CONFIG: Dict[str, Dict[str, Any]] = {
    "pop_prob": {
        "label_vi": "Xác suất mưa",
        "unit": "%",
        "stops": [
            MapColorStop(threshold=0, color="#f1f5f9", label_vi="0% (Khô ráo)"),
            MapColorStop(threshold=25, color="#bae6fd", label_vi="25%"),
            MapColorStop(threshold=50, color="#38bdf8", label_vi="50%"),
            MapColorStop(threshold=75, color="#0284c7", label_vi="75%"),
            MapColorStop(threshold=90, color="#1d4ed8", label_vi="90–100%"),
        ],
    },
    "precipitation_sum": {
        "label_vi": "Lượng mưa dự kiến",
        "unit": "mm",
        "stops": [
            MapColorStop(threshold=0, color="#f8fafc", label_vi="0 mm"),
            MapColorStop(threshold=2, color="#bae6fd", label_vi="Mưa nhỏ (2 mm)"),
            MapColorStop(threshold=10, color="#38bdf8", label_vi="Mưa vừa (10 mm)"),
            MapColorStop(threshold=30, color="#0284c7", label_vi="Mưa to (30 mm)"),
            MapColorStop(threshold=60, color="#4f46e5", label_vi="Rất to (>= 60 mm)"),
        ],
    },
    "temperature_2m_max": {
        "label_vi": "Nhiệt độ cao nhất",
        "unit": "°C",
        "stops": [
            MapColorStop(threshold=15, color="#bfdbfe", label_vi="15°C"),
            MapColorStop(threshold=22, color="#7dd3fc", label_vi="22°C"),
            MapColorStop(threshold=28, color="#fde68a", label_vi="28°C"),
            MapColorStop(threshold=33, color="#fb923c", label_vi="33°C"),
            MapColorStop(threshold=37, color="#ef4444", label_vi=">= 37°C"),
        ],
    },
    "us_aqi_max": {
        "label_vi": "Chất lượng không khí (AQI)",
        "unit": "AQI",
        "stops": [
            MapColorStop(threshold=0, color="#22c55e", label_vi="0–50 (Tốt)"),
            MapColorStop(threshold=51, color="#eab308", label_vi="51–100 (Trung bình)"),
            MapColorStop(threshold=101, color="#f97316", label_vi="101–150 (Kém)"),
            MapColorStop(threshold=151, color="#ef4444", label_vi="151–200 (Xấu)"),
            MapColorStop(threshold=201, color="#9333ea", label_vi=">= 201 (Rất xấu)"),
        ],
    },
    "wind_speed_10m_max": {
        "label_vi": "Tốc độ gió cực đại",
        "unit": "km/h",
        "stops": [
            MapColorStop(threshold=0, color="#ecfeff", label_vi="Êm (< 10)"),
            MapColorStop(threshold=10, color="#99f6e4", label_vi="Nhẹ (10–20)"),
            MapColorStop(threshold=20, color="#2dd4bf", label_vi="Vừa (20–30)"),
            MapColorStop(threshold=30, color="#0ea5e9", label_vi="Mạnh (30–45)"),
            MapColorStop(threshold=45, color="#6366f1", label_vi="Rất mạnh (>= 45)"),
        ],
    },
}

WEEKDAY_MAP_VI = {
    0: "Thứ 2",
    1: "Thứ 3",
    2: "Thứ 4",
    3: "Thứ 5",
    4: "Thứ 6",
    5: "Thứ 7",
    6: "Chủ nhật",
}


def _int_to_iso(d_int: Optional[int]) -> Optional[str]:
    if not d_int:
        return None
    s = str(int(d_int))
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 else s


def _iso_to_int(d_iso: str) -> int:
    dt = datetime.strptime(d_iso.strip(), "%Y-%m-%d").date()
    return int(dt.strftime("%Y%m%d"))


def classify_aqi_vi(aqi: Optional[int]) -> tuple[str, str]:
    if aqi is None:
        return ("Chưa có dữ liệu", "#94a3b8")
    if aqi <= 50:
        return ("Tốt", "#16a34a")
    if aqi <= 100:
        return ("Trung bình", "#eab308")
    if aqi <= 150:
        return ("Kém", "#f97316")
    if aqi <= 200:
        return ("Xấu", "#dc2626")
    if aqi <= 300:
        return ("Rất xấu", "#7e22ce")
    return ("Nguy hại", "#7f1d1d")


def classify_uv_vi(uv: Optional[float]) -> str:
    if uv is None:
        return "Chưa có dữ liệu"
    if uv < 3.0:
        return "Thấp"
    if uv < 6.0:
        return "Trung bình"
    if uv < 8.0:
        return "Cao"
    if uv < 11.0:
        return "Rất cao"
    return "Cực tím nguy hại"


def classify_humidity_vi(rh: Optional[float]) -> str:
    if rh is None:
        return "Chưa có dữ liệu"
    if rh < 45.0:
        return "Khô"
    if rh <= 75.0:
        return "Dễ chịu"
    return "Ẩm cao"


def wind_deg_to_cardinal_vi(deg: Optional[int]) -> str:
    if deg is None:
        return "Không xác định"
    dirs = ("Bắc", "Đông Bắc", "Đông", "Đông Nam", "Nam", "Tây Nam", "Tây", "Tây Bắc")
    idx = int(((int(deg) % 360) + 22.5) // 45) % 8
    return dirs[idx]


logger = logging.getLogger(__name__)

_SECRET_URL_RE = re.compile(r"(?:libsql|https?)://[^\s\"']+", re.IGNORECASE)
_SECRET_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}\b")


def redact_v2_diagnostics(text: Optional[str], extra_secrets: Sequence[str] = ()) -> str:
    """Scrub Turso URLs, auth tokens, JWTs, and filesystem DB paths from diagnostic text."""
    if not text:
        return ""
    out = str(text)
    for env_key in (
        "TURSO_RO_TOKEN",
        "TURSO_RW_TOKEN",
        "TURSO_DB_URL",
        "REPLICA_PATH",
        "SQLITE_DB_PATH",
    ):
        val = os.environ.get(env_key, "").strip()
        if len(val) >= 4 and val in out:
            out = out.replace(val, "[REDACTED]")
    for sec in extra_secrets:
        cleaned = (sec or "").strip()
        if len(cleaned) >= 4 and cleaned in out:
            out = out.replace(cleaned, "[REDACTED]")
    out = _SECRET_URL_RE.sub("[REDACTED_URL]", out)
    out = _SECRET_JWT_RE.sub("[REDACTED_TOKEN]", out)
    out = out.replace("vn_rainfall_v2.db", "[REDACTED_DB]").replace("/app/replica_data", "[REDACTED_PATH]")
    return out


def resolve_store_mode(explicit_mode: Optional[str] = None) -> Literal["local", "turso_replica"]:
    """Resolve STORE_MODE ('local' or 'turso_replica')."""
    raw = (explicit_mode if explicit_mode is not None else os.environ.get("STORE_MODE", "")) or "local"
    mode = raw.strip().lower()
    if mode not in ("local", "turso_replica"):
        raise ValueError(f"Unsupported STORE_MODE={raw!r}; expected 'local' or 'turso_replica'.")
    return mode  # type: ignore[return-value]


def resolve_v2_db_path(db_path: Optional[Path] = None) -> Path:
    """Resolve the local SQLite v2 database path from explicit argument, SQLITE_DB_PATH, or default."""
    if db_path is not None:
        return Path(db_path).resolve()
    env_p = os.environ.get("SQLITE_DB_PATH", "").strip()
    if env_p:
        return Path(env_p).resolve()
    return DEFAULT_V2_DB_PATH.resolve()


def resolve_turso_replica_config(
    *,
    turso_url: Optional[str] = None,
    turso_token: Optional[str] = None,
    replica_path: Optional[Path] = None,
    sync_interval_seconds: Optional[int] = None,
) -> Tuple[str, str, Path, int]:
    """Resolve and validate Turso Embedded Replica settings without exposing secrets."""
    resolved_url = (turso_url if turso_url is not None else os.environ.get("TURSO_DB_URL", "")).strip()
    resolved_token = (turso_token if turso_token is not None else os.environ.get("TURSO_RO_TOKEN", "")).strip()
    if not resolved_url or not resolved_token:
        raise ValueError("STORE_MODE=turso_replica requires TURSO_DB_URL and TURSO_RO_TOKEN environment variables.")

    raw_path = (
        str(replica_path)
        if replica_path is not None
        else (os.environ.get("REPLICA_PATH", "").strip() or "/app/replica_data/vn_rainfall_v2.db")
    )
    if sync_interval_seconds is None:
        raw_interval = os.environ.get("SYNC_INTERVAL_SECONDS", "").strip() or str(DEFAULT_SYNC_INTERVAL_SECONDS)
        parsed_interval = int(raw_interval)
    else:
        parsed_interval = int(sync_interval_seconds)
    return resolved_url, resolved_token, Path(raw_path).resolve(), max(60, parsed_interval)


class _LibsqlRow:
    """Lightweight adapter giving plain libsql tuple rows sqlite3.Row indexing and dict() support."""

    def __init__(self, columns: Tuple[str, ...], values: Sequence[Any]) -> None:
        self._cols = columns
        self._values = tuple(values)
        self._col_map = {col: idx for idx, col in enumerate(columns)}

    def keys(self) -> Tuple[str, ...]:
        return self._cols

    def __len__(self) -> int:
        return len(self._values)

    def __iter__(self):
        return iter(self._values)

    def __getitem__(self, key: Any) -> Any:
        if isinstance(key, (int, slice)):
            return self._values[key]
        if isinstance(key, str):
            idx = self._col_map.get(key)
            if idx is None:
                raise KeyError(key)
            return self._values[idx]
        raise TypeError(f"Unsupported row index type: {type(key).__name__}")


class _LibsqlCursorAdapter:
    """Wrap a libsql cursor so fetchone()/fetchall() yield _LibsqlRow instances."""

    def __init__(self, cursor: Any) -> None:
        self._cursor = cursor

    @property
    def description(self) -> Any:
        return getattr(self._cursor, "description", None)

    def _columns(self) -> Tuple[str, ...]:
        desc = self.description or ()
        return tuple(str(col[0]) for col in desc)

    def _wrap_row(self, raw: Any) -> Any:
        if raw is None or isinstance(raw, (_LibsqlRow, sqlite3.Row)):
            return raw
        cols = self._columns()
        return _LibsqlRow(cols, raw) if cols else raw

    def _wrap_rows(self, rows: Optional[Sequence[Any]]) -> List[Any]:
        if not rows:
            return []
        cols = self._columns()
        if not cols:
            return list(rows)
        return [
            r if isinstance(r, (_LibsqlRow, sqlite3.Row)) else _LibsqlRow(cols, r)
            for r in rows
        ]

    def fetchone(self) -> Any:
        return self._wrap_row(self._cursor.fetchone())

    def fetchall(self) -> List[Any]:
        return self._wrap_rows(self._cursor.fetchall())

    def fetchmany(self, size: Optional[int] = None) -> List[Any]:
        rows = self._cursor.fetchmany(size) if size is not None else self._cursor.fetchmany()
        return self._wrap_rows(rows)


class _LibsqlConnectionAdapter:
    """Wrap a libsql connection so execute(), sync(), and close() serialize cleanly under a lock."""

    def __init__(self, conn: Any, lock: Optional[threading.RLock] = None) -> None:
        self._conn = conn
        self._lock = lock

    def execute(self, sql: str, parameters: Sequence[Any] = ()) -> _LibsqlCursorAdapter:
        if self._lock is not None:
            with self._lock:
                cur = self._conn.execute(sql, tuple(parameters)) if parameters else self._conn.execute(sql)
        else:
            cur = self._conn.execute(sql, tuple(parameters)) if parameters else self._conn.execute(sql)
        return _LibsqlCursorAdapter(cur)

    def sync(self) -> None:
        self._conn.sync()

    def close(self) -> None:
        self._conn.close()


class V2WeatherStore:
    """Thread-safe read-only store facade supporting local SQLite and Turso Embedded Replica."""

    def __init__(
        self,
        db_path: Optional[Path] = None,
        *,
        store_mode: Optional[str] = None,
        turso_url: Optional[str] = None,
        turso_token: Optional[str] = None,
        replica_path: Optional[Path] = None,
        sync_interval_seconds: Optional[int] = None,
    ) -> None:
        self.store_mode: Literal["local", "turso_replica"] = resolve_store_mode(store_mode)
        self._local = threading.local()
        self._all_conns: List[Any] = []
        self._lock = threading.RLock()
        self._health_cache: Optional[HealthV2Response] = None
        self._last_sync_at_utc: Optional[str] = None
        self._sync_stop_event = threading.Event()
        self._sync_thread: Optional[threading.Thread] = None
        self._turso_initialized = False

        if self.store_mode == "turso_replica":
            url, token, r_path, interval = resolve_turso_replica_config(
                turso_url=turso_url,
                turso_token=turso_token,
                replica_path=replica_path,
                sync_interval_seconds=sync_interval_seconds,
            )
            self._turso_url = url
            self._turso_token = token
            self.db_path = r_path
            self.sync_interval_seconds: Optional[int] = interval
            self._turso_conn: Optional[_LibsqlConnectionAdapter] = None
        else:
            self._turso_url = ""
            self._turso_token = ""
            self.db_path = resolve_v2_db_path(db_path)
            self.sync_interval_seconds = None
            self._turso_conn = None

    def _connect_libsql_replica(self) -> _LibsqlConnectionAdapter:
        """Lazy-import libsql only in turso_replica mode and open an embedded replica connection."""
        libsql = importlib.import_module("libsql")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        raw_conn = libsql.connect(
            str(self.db_path),
            sync_url=self._turso_url,
            auth_token=self._turso_token,
        )
        return _LibsqlConnectionAdapter(raw_conn, lock=self._lock)

    def sync_replica(self, *, raise_if_missing_disk: bool = False) -> bool:
        """Synchronize the local embedded replica from Turso; preserve on-disk data on transient errors."""
        if self.store_mode != "turso_replica":
            return False
        t0 = time.perf_counter()
        with self._lock:
            try:
                if self._turso_conn is None:
                    self._turso_conn = self._connect_libsql_replica()
                    self._all_conns.append(self._turso_conn)
                self._turso_conn.sync()
            except Exception as exc:
                msg = redact_v2_diagnostics(str(exc), extra_secrets=(self._turso_url, self._turso_token))
                logger.warning("Turso replica sync failed (serving existing local replica): %s", msg)
                has_disk = self.db_path.exists() and self.db_path.stat().st_size > 0
                if raise_if_missing_disk and not has_disk:
                    raise FileNotFoundError("V2 replica database could not be initialized from remote Turso.") from None
                return False

            self._last_sync_at_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            self._health_cache = None
            logger.info("Turso replica synced cleanly in %.2fs.", time.perf_counter() - t0)
            return True

    def _background_sync_loop(self) -> None:
        interval = float(self.sync_interval_seconds or DEFAULT_SYNC_INTERVAL_SECONDS)
        while not self._sync_stop_event.wait(interval):
            self.sync_replica(raise_if_missing_disk=False)

    def start(self) -> None:
        """Perform initial Turso embedded-replica sync and launch the background sync daemon thread."""
        if self.store_mode != "turso_replica":
            return
        with self._lock:
            if self._turso_initialized:
                return
            self._sync_stop_event.clear()
            self.sync_replica(raise_if_missing_disk=True)
            self._turso_initialized = True
            if self._sync_thread is None or not self._sync_thread.is_alive():
                self._sync_thread = threading.Thread(
                    target=self._background_sync_loop,
                    name="v2-turso-replica-sync",
                    daemon=True,
                )
                self._sync_thread.start()

    def _conn(self) -> Any:
        if self.store_mode == "turso_replica":
            with self._lock:
                if not self._turso_initialized or self._turso_conn is None:
                    self.start()
                assert self._turso_conn is not None
                return self._turso_conn

        conn = getattr(self._local, "conn", None)
        if conn is not None:
            return conn
        if not self.db_path.exists():
            raise FileNotFoundError("V2 weather database file is unavailable.")
        conn = connect_v2_db(self.db_path, read_only=True)
        self._local.conn = conn
        with self._lock:
            self._all_conns.append(conn)
        return conn

    def close(self) -> None:
        """Stop background Turso sync thread and close all tracked SQLite/libsql connections."""
        self._sync_stop_event.set()
        if self._sync_thread is not None and self._sync_thread.is_alive():
            self._sync_thread.join(timeout=2.0)
        self._sync_thread = None
        with self._lock:
            for c in self._all_conns:
                try:
                    c.close()
                except Exception:
                    pass
            self._all_conns.clear()
            self._turso_conn = None
            self._turso_initialized = False
        self._health_cache = None
        self._local = threading.local()

    def _unit_by_row(self, row: Any) -> LocationSearchItem:
        return LocationSearchItem(
            unit_id=int(row["unit_id"]),
            code=str(row["code"]),
            name_vi=str(row["name_vi"]),
            unit_type=str(row["unit_type"]),
            parent_province_id=row["parent_province_id"],
            parent_province_name_vi=row["parent_province_name_vi"],
            lat=float(row["lat"]),
            lon=float(row["lon"]),
            elevation_m=float(row["elevation_m"]) if row["elevation_m"] is not None else None,
            is_island=str(row["unit_type"]) == "island",
        )

    def _resolve_today_int(self, conn: Any, model: str = "ecmwf_ifs") -> int:
        today_vn = int(datetime.now(VN_TZ).strftime("%Y%m%d"))
        has_today = conn.execute(
            "SELECT 1 FROM forecasts_daily_latest WHERE model_id = ? AND date_int = ? LIMIT 1",
            (model, today_vn),
        ).fetchone()
        if has_today is not None:
            return today_vn
        row = conn.execute(
            "SELECT MIN(date_int) AS mn, MAX(date_int) AS mx FROM forecasts_daily_latest WHERE model_id = ?",
            (model,),
        ).fetchone()
        if row is None or row["mx"] is None:
            return today_vn
        # If offline fixture only contains past/future range, pick max(mx - 6d, mn) so 7 days fit cleanly
        mx_dt = datetime.strptime(str(row["mx"]), "%Y%m%d").date()
        mn_dt = datetime.strptime(str(row["mn"]), "%Y%m%d").date()
        cand = max(mn_dt, mx_dt - timedelta(days=6))
        return int(cand.strftime("%Y%m%d"))

    @staticmethod
    def _probe_local_health(conn: Any) -> Tuple[str, bool]:
        probe = conn.execute("SELECT 1").fetchone()
        db_ready = probe is not None and int(probe[0]) == 1
        return ("ok" if db_ready else "error"), db_ready

    def get_health(self) -> HealthV2Response:
        if self._health_cache is not None:
            return self._health_cache
        conn = self._conn()
        with self._lock:
            if self.store_mode == "turso_replica":
                integ, db_ready = self._probe_local_health(conn)
            else:
                try:
                    integ = str(conn.execute("PRAGMA quick_check(1);").fetchone()[0])
                    db_ready = True
                except (sqlite3.Error, RuntimeError):
                    integ, db_ready = self._probe_local_health(conn)
            u_tot = int(conn.execute("SELECT COUNT(*) FROM admin_units WHERE is_active = 1").fetchone()[0])
            u_prov = int(
                conn.execute(
                    "SELECT COUNT(*) FROM admin_units WHERE is_active = 1 AND unit_type IN ('province', 'island')"
                ).fetchone()[0]
            )
            u_ward = int(
                conn.execute("SELECT COUNT(*) FROM admin_units WHERE is_active = 1 AND unit_type = 'ward'").fetchone()[0]
            )
            a_cnt = int(conn.execute("SELECT COUNT(*) FROM location_aliases").fetchone()[0])
            sample_wx_cell = conn.execute("SELECT MIN(cell_id) FROM weather_daily_history").fetchone()[0]
            h_rng = (
                conn.execute(
                    "SELECT MIN(date_int), MAX(date_int) FROM weather_daily_history WHERE cell_id = ?",
                    (sample_wx_cell,),
                ).fetchone()
                if sample_wx_cell is not None
                else (None, None)
            )
            sample_fc_cell = conn.execute(
                "SELECT MIN(cell_id) FROM forecasts_daily_latest WHERE model_id = 'ecmwf_ifs'"
            ).fetchone()[0]
            f_rng = (
                conn.execute(
                    "SELECT MIN(date_int), MAX(date_int) FROM forecasts_daily_latest WHERE model_id = 'ecmwf_ifs' AND cell_id = ?",
                    (sample_fc_cell,),
                ).fetchone()
                if sample_fc_cell is not None
                else conn.execute("SELECT MIN(date_int), MAX(date_int) FROM forecasts_daily_latest").fetchone()
            )
            sample_aq_cell = conn.execute("SELECT MIN(cell_id) FROM air_quality_daily").fetchone()[0]
            aq_rng = (
                conn.execute(
                    "SELECT MIN(date_int), MAX(date_int) FROM air_quality_daily WHERE cell_id = ?",
                    (sample_aq_cell,),
                ).fetchone()
                if sample_aq_cell is not None
                else (None, None)
            )
            latest_candidates = [int(v) for v in (h_rng[1], f_rng[1], aq_rng[1]) if v is not None]
            latest_data_date = _int_to_iso(max(latest_candidates)) if latest_candidates else None
            resp = HealthV2Response(
                status="healthy" if integ == "ok" and db_ready else "degraded",
                integrity_check=integ,
                store_mode=self.store_mode,
                db_ready=db_ready,
                last_sync_at_utc=self._last_sync_at_utc,
                sync_interval_seconds=self.sync_interval_seconds,
                latest_data_date=latest_data_date,
                admin_units_count=u_tot,
                provinces_and_islands_count=u_prov,
                wards_count=u_ward,
                aliases_count=a_cnt,
                history_start_date=_int_to_iso(h_rng[0]),
                history_end_date=_int_to_iso(h_rng[1]),
                forecast_start_date=_int_to_iso(f_rng[0]),
                forecast_end_date=_int_to_iso(f_rng[1]),
                aq_start_date=_int_to_iso(aq_rng[0]),
                aq_end_date=_int_to_iso(aq_rng[1]),
            )
            self._health_cache = resp
            return resp

    def search_locations(
        self,
        *,
        query: str,
        mode: str = "post_merger",
        limit: int = 20,
    ) -> LocationSearchResponse:
        conn = self._conn()
        q_norm = normalize_vi_search(query)
        safe_limit = max(1, min(int(limit), 50))

        if mode == "post_merger":
            if not q_norm:
                rows = conn.execute(
                    """
                    SELECT a.*, p.name_vi AS parent_province_name_vi
                    FROM admin_units a
                    LEFT JOIN admin_units p ON a.parent_province_id = p.unit_id
                    WHERE a.is_active = 1 AND a.unit_type IN ('province', 'island')
                    ORDER BY CASE WHEN a.code = '79' THEN 0 WHEN a.code = '01' THEN 1 ELSE 2 END, a.unit_id
                    LIMIT ?
                    """,
                    (safe_limit,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT a.*, p.name_vi AS parent_province_name_vi
                    FROM admin_units a
                    LEFT JOIN admin_units p ON a.parent_province_id = p.unit_id
                    WHERE a.is_active = 1 AND a.name_search_norm LIKE ?
                    ORDER BY
                        CASE WHEN a.name_search_norm = ? THEN 0
                             WHEN a.unit_type IN ('province', 'island') AND a.name_search_norm LIKE ? THEN 1
                             WHEN a.unit_type IN ('province', 'island') THEN 2
                             WHEN a.name_search_norm LIKE ? THEN 3
                             ELSE 4 END,
                        LENGTH(a.name_vi),
                        a.unit_id
                    LIMIT ?
                    """,
                    (f"%{q_norm}%", q_norm, f"{q_norm}%", f"{q_norm}%", safe_limit),
                ).fetchall()
            return LocationSearchResponse(
                mode="post_merger",
                query=query,
                total=len(rows),
                results=[self._unit_by_row(r) for r in rows],
            )

        # pre_merger lookup in location_aliases
        if not q_norm:
            rows = conn.execute(
                """
                SELECT la.legacy_name_vi, la.legacy_level, la.mapping_note,
                       a.*, p.name_vi AS parent_province_name_vi
                FROM location_aliases la
                JOIN admin_units a ON la.target_unit_id = a.unit_id
                LEFT JOIN admin_units p ON a.parent_province_id = p.unit_id
                WHERE la.legacy_level = 'province'
                ORDER BY la.alias_id
                LIMIT ?
                """,
                (safe_limit,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT la.legacy_name_vi, la.legacy_level, la.mapping_note,
                       a.*, p.name_vi AS parent_province_name_vi
                FROM location_aliases la
                JOIN admin_units a ON la.target_unit_id = a.unit_id
                LEFT JOIN admin_units p ON a.parent_province_id = p.unit_id
                WHERE la.legacy_name_norm LIKE ?
                ORDER BY
                    CASE WHEN la.legacy_name_norm = ? THEN 0
                         WHEN la.legacy_level = 'province' AND la.legacy_name_norm LIKE ? THEN 1
                         WHEN la.legacy_level = 'district' AND la.legacy_name_norm LIKE ? THEN 2
                         WHEN la.legacy_name_norm LIKE ? THEN 3
                         ELSE 4 END,
                    CASE la.legacy_level WHEN 'province' THEN 0 WHEN 'district' THEN 1 ELSE 2 END,
                    LENGTH(la.legacy_name_vi),
                    la.alias_id
                LIMIT ?
                """,
                (f"%{q_norm}%", q_norm, f"{q_norm}%", f"{q_norm}%", f"{q_norm}%", safe_limit),
            ).fetchall()

        results = []
        for r in rows:
            item = self._unit_by_row(r)
            item.legacy_name_vi = str(r["legacy_name_vi"])
            item.legacy_level = str(r["legacy_level"])
            item.mapping_note = str(r["mapping_note"])
            results.append(item)

        return LocationSearchResponse(
            mode="pre_merger",
            query=query,
            total=len(results),
            results=results,
        )

    def get_map_snapshot(
        self,
        *,
        metric: str = "pop_prob",
        model: str = "ecmwf_ifs",
        province_id: Optional[int] = None,
        date_offset: int = 0,
    ) -> MapSnapshotResponse:
        if metric not in MAP_METRIC_CONFIG:
            raise ValueError(f"Unsupported metric: {metric}")
        if not (0 <= date_offset <= 6):
            raise ValueError("date_offset phải nằm trong khoảng 0..6.")
        conn = self._conn()
        base_today_int = self._resolve_today_int(conn, model=model)
        base_dt = datetime.strptime(str(base_today_int), "%Y%m%d").date()
        target_dt = base_dt + timedelta(days=int(date_offset))
        target_int = int(target_dt.strftime("%Y%m%d"))
        available_dates = [(base_dt + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(7)]
        cfg = MAP_METRIC_CONFIG[metric]

        metric_col_map = {
            "pop_prob": "pop_prob_pct",
            "precipitation_sum": "precipitation_sum",
            "temperature_2m_max": "temperature_2m_max",
            "us_aqi_max": "us_aqi_max",
            "wind_speed_10m_max": "wind_speed_10m_max",
        }
        val_key = metric_col_map[metric]

        def _query_units(where_sql: str, params: Sequence[Any]) -> List[MapMetricValue]:
            sql = f"""
                SELECT a.unit_id, a.code, a.name_vi, a.unit_type, a.parent_province_id, a.lat, a.lon,
                       f.weather_code,
                       ROUND(e.pop_prob * 100.0, 1) AS pop_prob_pct,
                       f.precipitation_sum,
                       f.temperature_2m_min,
                       f.temperature_2m_max,
                       aq.us_aqi_max,
                       f.wind_speed_10m_max,
                       f.wind_direction_10m_dominant
                FROM admin_units a
                LEFT JOIN unit_grid_map mf ON a.unit_id = mf.unit_id AND mf.model_id = ?
                LEFT JOIN forecasts_daily_latest f ON mf.cell_id = f.cell_id AND f.model_id = ? AND f.date_int = ?
                LEFT JOIN unit_grid_map me ON a.unit_id = me.unit_id AND me.model_id = 'ecmwf_ifs025'
                LEFT JOIN ensemble_daily_latest e ON me.cell_id = e.cell_id AND e.date_int = ?
                LEFT JOIN unit_grid_map ma ON a.unit_id = ma.unit_id AND ma.model_id = 'cams_global'
                LEFT JOIN air_quality_daily aq ON ma.cell_id = aq.cell_id AND aq.date_int = ?
                WHERE {where_sql}
                ORDER BY a.unit_id
            """
            rows = conn.execute(sql, (model, model, target_int, target_int, target_int, *params)).fetchall()
            out: List[MapMetricValue] = []
            for r in rows:
                raw_val = r[val_key]
                out.append(
                    MapMetricValue(
                        unit_id=int(r["unit_id"]),
                        code=str(r["code"]),
                        name_vi=str(r["name_vi"]),
                        unit_type=str(r["unit_type"]),
                        parent_province_id=r["parent_province_id"],
                        is_island=str(r["unit_type"]) == "island",
                        value=float(raw_val) if raw_val is not None else None,
                        lat=float(r["lat"]),
                        lon=float(r["lon"]),
                        weather_code=int(r["weather_code"]) if r["weather_code"] is not None else None,
                        pop_prob=float(r["pop_prob_pct"]) if r["pop_prob_pct"] is not None else None,
                        precipitation_sum=(
                            float(r["precipitation_sum"]) if r["precipitation_sum"] is not None else None
                        ),
                        temperature_2m_min=(
                            float(r["temperature_2m_min"]) if r["temperature_2m_min"] is not None else None
                        ),
                        temperature_2m_max=(
                            float(r["temperature_2m_max"]) if r["temperature_2m_max"] is not None else None
                        ),
                        us_aqi_max=int(r["us_aqi_max"]) if r["us_aqi_max"] is not None else None,
                        wind_speed_10m_max=(
                            float(r["wind_speed_10m_max"]) if r["wind_speed_10m_max"] is not None else None
                        ),
                        wind_direction_10m_dominant=(
                            int(r["wind_direction_10m_dominant"])
                            if r["wind_direction_10m_dominant"] is not None
                            else None
                        ),
                    )
                )
            return out

        provinces = _query_units("a.is_active = 1 AND a.unit_type IN ('province', 'island')", ())
        wards = (
            _query_units("a.is_active = 1 AND a.unit_type = 'ward' AND a.parent_province_id = ?", (int(province_id),))
            if province_id is not None
            else []
        )

        return MapSnapshotResponse(
            metric=metric,  # type: ignore[arg-type]
            metric_label_vi=cfg["label_vi"],
            unit=cfg["unit"],
            model=model,
            date=target_dt.strftime("%Y-%m-%d"),
            date_offset=int(date_offset),
            available_dates=available_dates,
            color_stops=cfg["stops"],
            provinces=provinces,
            wards=wards,
        )

    def get_forecast(self, *, unit_id: int, model: str = "ecmwf_ifs") -> ForecastV2Response:
        conn = self._conn()
        u_row = conn.execute(
            """
            SELECT a.*, p.name_vi AS parent_province_name_vi
            FROM admin_units a
            LEFT JOIN admin_units p ON a.parent_province_id = p.unit_id
            WHERE a.unit_id = ? AND a.is_active = 1
            """,
            (int(unit_id),),
        ).fetchone()
        if u_row is None:
            raise KeyError(f"Unknown unit_id={unit_id}")
        unit_info = self._unit_by_row(u_row)

        def _cell_for(m_id: str) -> Optional[int]:
            r = conn.execute(
                "SELECT cell_id FROM unit_grid_map WHERE unit_id = ? AND model_id = ?",
                (int(unit_id), m_id),
            ).fetchone()
            return int(r["cell_id"]) if r is not None else None

        fc_cid = _cell_for(model)
        ecmwf_cid = _cell_for("ecmwf_ifs")
        era5_cid = _cell_for("era5_seamless")
        ens_cid = _cell_for("ecmwf_ifs025")
        aq_cid = _cell_for("cams_global")

        today_int = self._resolve_today_int(conn, model=model)
        today_dt = datetime.strptime(str(today_int), "%Y%m%d").date()
        yest_int = int((today_dt - timedelta(days=1)).strftime("%Y%m%d"))
        end7_int = int((today_dt + timedelta(days=6)).strftime("%Y%m%d"))

        # Fetch yesterday from forecasts_daily_latest (NWP latest), fallback to weather_daily_history (ERA5 archive)
        y_row = None
        y_stage = "nwp_estimate"
        if fc_cid is not None:
            y_row = conn.execute(
                "SELECT * FROM forecasts_daily_latest WHERE model_id = ? AND cell_id = ? AND date_int = ?",
                (model, fc_cid, yest_int),
            ).fetchone()
        if y_row is None and era5_cid is not None:
            y_row = conn.execute(
                "SELECT * FROM weather_daily_history WHERE cell_id = ? AND date_int = ?",
                (era5_cid, yest_int),
            ).fetchone()
            y_stage = "archive"

        ens_by_date: Dict[int, Any] = {}
        if ens_cid is not None:
            for er in conn.execute(
                "SELECT * FROM ensemble_daily_latest WHERE cell_id = ? AND date_int BETWEEN ? AND ?",
                (ens_cid, yest_int, end7_int),
            ).fetchall():
                ens_by_date[int(er["date_int"])] = er

        yesterday = None
        if y_row is not None:
            ye = ens_by_date.get(yest_int)
            yesterday = YesterdayWeatherItem(
                date=_int_to_iso(yest_int) or "",
                data_stage=y_stage,  # type: ignore[arg-type]
                weather_code=y_row["weather_code"],
                precipitation_sum=y_row["precipitation_sum"],
                temperature_2m_min=y_row["temperature_2m_min"],
                temperature_2m_max=y_row["temperature_2m_max"],
                pop_prob=round(float(ye["pop_prob"]) * 100.0, 1) if ye and ye["pop_prob"] is not None else None,
            )

        # Fetch 7-day daily forecasts
        fc_by_date: Dict[int, Any] = {}
        if fc_cid is not None:
            for fr in conn.execute(
                "SELECT * FROM forecasts_daily_latest WHERE model_id = ? AND cell_id = ? AND date_int BETWEEN ? AND ? ORDER BY date_int",
                (model, fc_cid, today_int, end7_int),
            ).fetchall():
                fc_by_date[int(fr["date_int"])] = fr

        daily_7d: List[ForecastDayItem] = []
        for offset in range(7):
            cur_dt = today_dt + timedelta(days=offset)
            d_int = int(cur_dt.strftime("%Y%m%d"))
            fr = fc_by_date.get(d_int)
            er = ens_by_date.get(d_int)
            daily_7d.append(
                ForecastDayItem(
                    date=cur_dt.strftime("%Y-%m-%d"),
                    weekday_vi="Hôm nay" if offset == 0 else WEEKDAY_MAP_VI[cur_dt.weekday()],
                    weather_code=fr["weather_code"] if fr else None,
                    pop_prob=round(float(er["pop_prob"]) * 100.0, 1) if er and er["pop_prob"] is not None else None,
                    precipitation_sum=fr["precipitation_sum"] if fr else None,
                    rain_p50=er["rain_p50"] if er else None,
                    rain_p90=er["rain_p90"] if er else None,
                    rain_max=er["rain_max"] if er else None,
                    temperature_2m_min=fr["temperature_2m_min"] if fr else None,
                    temperature_2m_max=fr["temperature_2m_max"] if fr else None,
                )
            )

        # Air Quality today (fallback to nearest available AQ record <= today_int if needed)
        aq_row = None
        if aq_cid is not None:
            aq_row = conn.execute(
                "SELECT * FROM air_quality_daily WHERE cell_id = ? AND date_int = ?",
                (aq_cid, today_int),
            ).fetchone()
            if aq_row is None:
                aq_row = conn.execute(
                    "SELECT * FROM air_quality_daily WHERE cell_id = ? ORDER BY ABS(date_int - ?) LIMIT 1",
                    (aq_cid, today_int),
                ).fetchone()

        aqi_val = int(aq_row["us_aqi_max"]) if aq_row and aq_row["us_aqi_max"] is not None else None
        uv_val = float(aq_row["uv_index_max"]) if aq_row and aq_row["uv_index_max"] is not None else None
        aqi_cat, aqi_col = classify_aqi_vi(aqi_val)
        uv_cat = classify_uv_vi(uv_val)

        air_quality_today = AirQualityToday(
            date=_int_to_iso(int(aq_row["date_int"])) if aq_row else None,
            us_aqi_max=aqi_val,
            aqi_category_vi=aqi_cat,
            aqi_color_hex=aqi_col,
            pm2_5_mean=aq_row["pm2_5_mean"] if aq_row else None,
            pm2_5_max=aq_row["pm2_5_max"] if aq_row else None,
            pm10_mean=aq_row["pm10_mean"] if aq_row else None,
            uv_index_max=uv_val,
            uv_category_vi=uv_cat,
        )

        # Today highlights
        t_row = fc_by_date.get(today_int)
        rh_val = float(t_row["relative_humidity_2m_mean"]) if t_row and t_row["relative_humidity_2m_mean"] is not None else None
        wdir_val = int(t_row["wind_direction_10m_dominant"]) if t_row and t_row["wind_direction_10m_dominant"] is not None else None

        today_highlights = TodayHighlights(
            uv_index_max=uv_val,
            uv_category_vi=uv_cat,
            relative_humidity_2m_mean=rh_val,
            humidity_label_vi=classify_humidity_vi(rh_val),
            wind_speed_10m_max=t_row["wind_speed_10m_max"] if t_row else None,
            wind_gusts_10m_max=t_row["wind_gusts_10m_max"] if t_row else None,
            wind_direction_10m_dominant=wdir_val,
            wind_direction_cardinal_vi=wind_deg_to_cardinal_vi(wdir_val),
            apparent_temperature_max=t_row["apparent_temperature_max"] if t_row else None,
            precipitation_hours=t_row["precipitation_hours"] if t_row else None,
        )

        today_hourly = self._load_today_hourly_points(
            conn,
            ecmwf_cid=ecmwf_cid,
            aq_cid=aq_cid,
            fallback_iso=today_dt.strftime("%Y-%m-%d"),
        )

        return ForecastV2Response(
            unit=unit_info,
            model=model,  # type: ignore[arg-type]
            yesterday=yesterday,
            today_hourly=today_hourly,
            daily_7d=daily_7d,
            air_quality_today=air_quality_today,
            today_highlights=today_highlights,
        )

    def _load_today_hourly_points(
        self,
        conn: Any,
        ecmwf_cid: Optional[int],
        aq_cid: Optional[int],
        fallback_iso: str,
    ) -> List[HourlyPointV2]:
        """Load 24 today hourly points combining ecmwf_ifs weather and cams_global AQI/UV."""
        wx_hr_map: Dict[int, Any] = {}
        if ecmwf_cid is not None:
            for hrow in conn.execute(
                "SELECT * FROM weather_hourly_today WHERE cell_id = ? ORDER BY hour_of_day",
                (ecmwf_cid,),
            ).fetchall():
                wx_hr_map[int(hrow["hour_of_day"])] = hrow

        aq_hr_map: Dict[int, Any] = {}
        if aq_cid is not None:
            for arow in conn.execute(
                "SELECT * FROM air_quality_hourly_today WHERE cell_id = ? ORDER BY hour_of_day",
                (aq_cid,),
            ).fetchall():
                aq_hr_map[int(arow["hour_of_day"])] = arow

        today_hourly: List[HourlyPointV2] = []
        if not wx_hr_map and not aq_hr_map:
            return today_hourly

        sample_hr = next(iter(wx_hr_map.values()), next(iter(aq_hr_map.values()), None))
        hourly_iso = (
            _int_to_iso(int(sample_hr["date_int"]))
            if sample_hr is not None and sample_hr["date_int"]
            else fallback_iso
        )
        for hr in range(24):
            wxh = wx_hr_map.get(hr)
            aqh = aq_hr_map.get(hr)
            row_date = _int_to_iso(int(wxh["date_int"])) if wxh and wxh["date_int"] else (hourly_iso or "")
            today_hourly.append(
                HourlyPointV2(
                    hour_of_day=hr,
                    hour_label=f"{hr:02d}:00",
                    date=row_date,
                    weather_code=int(wxh["weather_code"]) if wxh and wxh["weather_code"] is not None else None,
                    precipitation_probability=(
                        int(wxh["precipitation_probability"])
                        if wxh and wxh["precipitation_probability"] is not None
                        else None
                    ),
                    precipitation_mm=(
                        float(wxh["precipitation"]) if wxh and wxh["precipitation"] is not None else None
                    ),
                    rain_mm=float(wxh["rain"]) if wxh and wxh["rain"] is not None else None,
                    temperature_c=float(wxh["temperature_2m"]) if wxh and wxh["temperature_2m"] is not None else None,
                    relative_humidity_pct=(
                        float(wxh["relative_humidity_2m"])
                        if wxh and wxh["relative_humidity_2m"] is not None
                        else None
                    ),
                    wind_speed_kmh=(
                        float(wxh["wind_speed_10m"]) if wxh and wxh["wind_speed_10m"] is not None else None
                    ),
                    us_aqi=int(aqh["us_aqi"]) if aqh and aqh["us_aqi"] is not None else None,
                    pm2_5=float(aqh["pm2_5"]) if aqh and aqh["pm2_5"] is not None else None,
                    uv_index=float(aqh["uv_index"]) if aqh and aqh["uv_index"] is not None else None,
                )
            )
        return today_hourly

    @staticmethod
    def _dedupe_unit_ids(unit_ids: Sequence[int]) -> List[int]:
        """Deduplicate identical unit_ids while preserving caller order (1..3 units)."""
        deduped: List[int] = []
        seen: set[int] = set()
        for raw_uid in unit_ids:
            uid = int(raw_uid)
            if uid not in seen:
                seen.add(uid)
                deduped.append(uid)
        if not (1 <= len(deduped) <= 3):
            raise ValueError("Chỉ hỗ trợ truy vấn đồng thời từ 1 đến 3 địa điểm.")
        return deduped

    def _get_unit_grid_cells(
        self, conn: Any, unit_id: int
    ) -> tuple[LocationSearchItem, Dict[str, int]]:
        """Resolve unit metadata and model->cell_id mapping strictly keyed by unit_id."""
        u_row = conn.execute(
            """
            SELECT a.*, p.name_vi AS parent_province_name_vi
            FROM admin_units a
            LEFT JOIN admin_units p ON a.parent_province_id = p.unit_id
            WHERE a.unit_id = ? AND a.is_active = 1
            """,
            (int(unit_id),),
        ).fetchone()
        if u_row is None:
            raise KeyError(f"Unknown unit_id={unit_id}")
        unit_info = self._unit_by_row(u_row)
        cell_map = {
            str(r["model_id"]): int(r["cell_id"])
            for r in conn.execute(
                "SELECT model_id, cell_id FROM unit_grid_map WHERE unit_id = ?",
                (int(unit_id),),
            ).fetchall()
        }
        return unit_info, cell_map

    def get_observations(
        self,
        *,
        unit_ids: Sequence[int],
        start_date: str,
        end_date: str,
        metrics: Sequence[str],
    ) -> ObservationsV2Response:
        deduped_ids = self._dedupe_unit_ids(unit_ids)
        s_int = _iso_to_int(start_date)
        e_int = _iso_to_int(end_date)
        if s_int > e_int:
            raise ValueError("Ngày bắt đầu phải nhỏ hơn hoặc bằng ngày kết thúc.")

        conn = self._conn()
        series_list: List[ObservationPointSeries] = []
        today_int = int(datetime.now(VN_TZ).strftime("%Y%m%d"))
        for uid in deduped_ids:
            unit_info, cell_map = self._get_unit_grid_cells(conn, uid)
            era5_cid = cell_map.get("era5_seamless")
            ecmwf_cid = cell_map.get("ecmwf_ifs")
            aq_cid = cell_map.get("cams_global")

            by_date: Dict[int, Dict[str, Any]] = {}
            if era5_cid is not None:
                for hr in conn.execute(
                    "SELECT * FROM weather_daily_history WHERE cell_id = ? AND date_int BETWEEN ? AND ?",
                    (era5_cid, s_int, e_int),
                ).fetchall():
                    d_i = int(hr["date_int"])
                    by_date[d_i] = {**dict(hr), "data_stage": "archive"}

            # Fill recent unsettled days using forecasts_daily_latest (ecmwf_ifs) up to today
            nwp_end = min(e_int, today_int)
            if ecmwf_cid is not None and s_int <= nwp_end:
                for fr in conn.execute(
                    "SELECT * FROM forecasts_daily_latest WHERE model_id = 'ecmwf_ifs' AND cell_id = ? AND date_int BETWEEN ? AND ?",
                    (ecmwf_cid, s_int, nwp_end),
                ).fetchall():
                    d_i = int(fr["date_int"])
                    if d_i not in by_date:
                        by_date[d_i] = {**dict(fr), "data_stage": "nwp_estimate"}

            aq_by_date: Dict[int, Any] = {}
            if aq_cid is not None:
                for ar in conn.execute(
                    "SELECT * FROM air_quality_daily WHERE cell_id = ? AND date_int BETWEEN ? AND ?",
                    (aq_cid, s_int, e_int),
                ).fetchall():
                    aq_by_date[int(ar["date_int"])] = ar

            all_dates = sorted(set(by_date.keys()) | set(aq_by_date.keys()))
            rows: List[ObservationDayItem] = []
            tot_precip = 0.0
            rain_days = 0
            max_rain = None
            max_rain_date = None
            max_temp = None
            min_temp = None
            aqi_vals: List[int] = []
            max_aqi = None
            max_uv = None
            max_wind = None

            for d_i in all_dates:
                w = by_date.get(d_i, {})
                aq = aq_by_date.get(d_i)
                d_iso = _int_to_iso(d_i) or ""
                precip = w.get("precipitation_sum")
                if precip is not None:
                    pf = float(precip)
                    tot_precip += pf
                    if pf >= 1.0:
                        rain_days += 1
                    if max_rain is None or pf > max_rain:
                        max_rain = pf
                        max_rain_date = d_iso

                tmax = w.get("temperature_2m_max")
                if tmax is not None:
                    tf = float(tmax)
                    max_temp = tf if max_temp is None else max(max_temp, tf)
                tmin = w.get("temperature_2m_min")
                if tmin is not None:
                    tnf = float(tmin)
                    min_temp = tnf if min_temp is None else min(min_temp, tnf)

                wind_v = w.get("wind_speed_10m_max")
                if wind_v is not None:
                    wf = float(wind_v)
                    max_wind = wf if max_wind is None else max(max_wind, wf)

                aqi_v = int(aq["us_aqi_max"]) if aq and aq["us_aqi_max"] is not None else None
                if aqi_v is not None:
                    aqi_vals.append(aqi_v)
                    max_aqi = aqi_v if max_aqi is None else max(max_aqi, aqi_v)
                uv_v = float(aq["uv_index_max"]) if aq and aq["uv_index_max"] is not None else None
                if uv_v is not None:
                    max_uv = uv_v if max_uv is None else max(max_uv, uv_v)

                rows.append(
                    ObservationDayItem(
                        date=d_iso,
                        data_stage=w.get("data_stage"),
                        weather_code=w.get("weather_code"),
                        precipitation_sum=w.get("precipitation_sum"),
                        rain_sum=w.get("rain_sum"),
                        precipitation_hours=w.get("precipitation_hours"),
                        temperature_2m_max=w.get("temperature_2m_max"),
                        temperature_2m_min=w.get("temperature_2m_min"),
                        apparent_temperature_max=w.get("apparent_temperature_max"),
                        relative_humidity_2m_mean=w.get("relative_humidity_2m_mean"),
                        wind_speed_10m_max=w.get("wind_speed_10m_max"),
                        wind_gusts_10m_max=w.get("wind_gusts_10m_max"),
                        wind_direction_10m_dominant=w.get("wind_direction_10m_dominant"),
                        us_aqi_max=aqi_v,
                        pm2_5_mean=float(aq["pm2_5_mean"]) if aq and aq["pm2_5_mean"] is not None else None,
                        pm10_mean=float(aq["pm10_mean"]) if aq and aq["pm10_mean"] is not None else None,
                        uv_index_max=uv_v,
                    )
                )

            summary = ObservationPeriodSummary(
                days_count=len(rows),
                total_precip_mm=round(tot_precip, 2),
                rain_days_ge_1mm=rain_days,
                max_daily_rain_mm=round(max_rain, 2) if max_rain is not None else None,
                max_daily_rain_date=max_rain_date,
                max_temp_c=round(max_temp, 2) if max_temp is not None else None,
                min_temp_c=round(min_temp, 2) if min_temp is not None else None,
                avg_aqi=round(sum(aqi_vals) / len(aqi_vals), 1) if aqi_vals else None,
                max_aqi=max_aqi,
                max_uv=round(max_uv, 2) if max_uv is not None else None,
                max_wind_kmh=round(max_wind, 2) if max_wind is not None else None,
            )
            series_list.append(ObservationPointSeries(location=unit_info, rows=rows, summary=summary))

        return ObservationsV2Response(
            start_date=start_date,
            end_date=end_date,
            metrics=list(metrics),
            series=series_list,
        )

    def get_observations_hourly(
        self,
        *,
        unit_ids: Sequence[int],
    ) -> HourlyObservationsV2Response:
        """Load today's 24-hour comparison series strictly keyed by unit_id (1..3 units)."""
        deduped_ids = self._dedupe_unit_ids(unit_ids)
        conn = self._conn()
        fallback_iso = datetime.now(VN_TZ).strftime("%Y-%m-%d")
        series_list: List[HourlyObservationPointSeries] = []
        resolved_date: Optional[str] = None

        for uid in deduped_ids:
            unit_info, cell_map = self._get_unit_grid_cells(conn, uid)
            rows = self._load_today_hourly_points(
                conn,
                ecmwf_cid=cell_map.get("ecmwf_ifs"),
                aq_cid=cell_map.get("cams_global"),
                fallback_iso=fallback_iso,
            )
            if resolved_date is None and rows and rows[0].date:
                resolved_date = rows[0].date

            tot_precip = 0.0
            rain_hours = 0
            max_rain: Optional[float] = None
            max_rain_label: Optional[str] = None
            max_pop: Optional[int] = None
            min_temp: Optional[float] = None
            max_temp: Optional[float] = None
            aqi_vals: List[int] = []
            max_aqi: Optional[int] = None
            max_uv: Optional[float] = None
            max_wind: Optional[float] = None

            for pt in rows:
                if pt.precipitation_mm is not None:
                    tot_precip += pt.precipitation_mm
                    if pt.precipitation_mm >= 0.1:
                        rain_hours += 1
                    if max_rain is None or pt.precipitation_mm > max_rain:
                        max_rain = pt.precipitation_mm
                        max_rain_label = pt.hour_label
                if pt.precipitation_probability is not None:
                    max_pop = pt.precipitation_probability if max_pop is None else max(max_pop, pt.precipitation_probability)
                if pt.temperature_c is not None:
                    min_temp = pt.temperature_c if min_temp is None else min(min_temp, pt.temperature_c)
                    max_temp = pt.temperature_c if max_temp is None else max(max_temp, pt.temperature_c)
                if pt.us_aqi is not None:
                    aqi_vals.append(pt.us_aqi)
                    max_aqi = pt.us_aqi if max_aqi is None else max(max_aqi, pt.us_aqi)
                if pt.uv_index is not None:
                    max_uv = pt.uv_index if max_uv is None else max(max_uv, pt.uv_index)
                if pt.wind_speed_kmh is not None:
                    max_wind = pt.wind_speed_kmh if max_wind is None else max(max_wind, pt.wind_speed_kmh)

            summary = HourlyObservationSummary(
                hours_count=len(rows),
                total_precip_mm=round(tot_precip, 2),
                rain_hours_count=rain_hours,
                max_hourly_rain_mm=round(max_rain, 2) if max_rain is not None else None,
                max_hourly_rain_label=max_rain_label,
                max_pop_pct=max_pop,
                min_temp_c=round(min_temp, 2) if min_temp is not None else None,
                max_temp_c=round(max_temp, 2) if max_temp is not None else None,
                avg_aqi=round(sum(aqi_vals) / len(aqi_vals), 1) if aqi_vals else None,
                max_aqi=max_aqi,
                max_uv=round(max_uv, 2) if max_uv is not None else None,
                max_wind_kmh=round(max_wind, 2) if max_wind is not None else None,
            )
            series_list.append(
                HourlyObservationPointSeries(location=unit_info, rows=rows, summary=summary)
            )

        return HourlyObservationsV2Response(date=resolved_date or fallback_iso, series=series_list)
