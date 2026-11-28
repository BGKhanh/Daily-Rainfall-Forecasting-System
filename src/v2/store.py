"""Read-only SQLite DDL v4 store and domain logic for DS108 Open-Meteo v2.0."""

from __future__ import annotations

from datetime import datetime, timedelta
import os
from pathlib import Path
import sqlite3
import threading
from typing import Any, Dict, List, Optional, Sequence
from zoneinfo import ZoneInfo

from src.v2.db_schema import connect_v2_db, normalize_vi_search
from src.v2.schemas import (
    AirQualityToday,
    ForecastDayItem,
    ForecastV2Response,
    HealthV2Response,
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
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

MAP_METRIC_CONFIG: Dict[str, Dict[str, Any]] = {
    "pop_prob": {
        "label_vi": "Xác suất mưa hôm nay",
        "unit": "%",
        "stops": [
            MapColorStop(threshold=0, color="#f1f5f9", label_vi="0% (Khô ráo)"),
            MapColorStop(threshold=25, color="#bae6fd", label_vi="25%"),
            MapColorStop(threshold=50, color="#38bdf8", label_vi="50%"),
            MapColorStop(threshold=75, color="#0284c7", label_vi="75%"),
            MapColorStop(threshold=90, color="#1e3a8a", label_vi="90–100%"),
        ],
    },
    "precipitation_sum": {
        "label_vi": "Lượng mưa dự kiến",
        "unit": "mm",
        "stops": [
            MapColorStop(threshold=0, color="#f8fafc", label_vi="0 mm"),
            MapColorStop(threshold=2, color="#bae6fd", label_vi="Mưa nhỏ (2 mm)"),
            MapColorStop(threshold=10, color="#38bdf8", label_vi="Mưa vừa (10 mm)"),
            MapColorStop(threshold=30, color="#2563eb", label_vi="Mưa to (30 mm)"),
            MapColorStop(threshold=60, color="#4c1d95", label_vi="Rất to (>= 60 mm)"),
        ],
    },
    "temperature_2m_max": {
        "label_vi": "Nhiệt độ cao nhất",
        "unit": "°C",
        "stops": [
            MapColorStop(threshold=15, color="#bfdbfe", label_vi="15°C"),
            MapColorStop(threshold=22, color="#93c5fd", label_vi="22°C"),
            MapColorStop(threshold=28, color="#fde68a", label_vi="28°C"),
            MapColorStop(threshold=33, color="#fb923c", label_vi="33°C"),
            MapColorStop(threshold=37, color="#dc2626", label_vi=">= 37°C"),
        ],
    },
    "us_aqi_max": {
        "label_vi": "Chỉ số chất lượng không khí (AQI)",
        "unit": "AQI",
        "stops": [
            MapColorStop(threshold=0, color="#16a34a", label_vi="0–50 (Tốt)"),
            MapColorStop(threshold=51, color="#eab308", label_vi="51–100 (Trung bình)"),
            MapColorStop(threshold=101, color="#f97316", label_vi="101–150 (Kém)"),
            MapColorStop(threshold=151, color="#dc2626", label_vi="151–200 (Xấu)"),
            MapColorStop(threshold=201, color="#7e22ce", label_vi=">= 201 (Rất xấu)"),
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


def resolve_v2_db_path(db_path: Optional[Path] = None) -> Path:
    if db_path is not None:
        return Path(db_path).resolve()
    env_p = os.environ.get("V2_SQLITE_DB_PATH", "").strip()
    if env_p:
        return Path(env_p).resolve()
    return DEFAULT_V2_DB_PATH.resolve()


class V2WeatherStore:
    """Thread-safe read-only store facade over local SQLite DDL v4."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = resolve_v2_db_path(db_path)
        self._local = threading.local()
        self._all_conns: List[sqlite3.Connection] = []
        self._lock = threading.RLock()
        self._health_cache: Optional[HealthV2Response] = None

    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            if not self.db_path.exists():
                raise FileNotFoundError("V2 weather database file is unavailable.")
            conn = connect_v2_db(self.db_path, read_only=True)
            self._local.conn = conn
            with self._lock:
                self._all_conns.append(conn)
        return conn

    def close(self) -> None:
        with self._lock:
            for c in self._all_conns:
                try:
                    c.close()
                except sqlite3.Error:
                    pass
            self._all_conns.clear()
        self._health_cache = None
        self._local = threading.local()

    def _unit_by_row(self, row: sqlite3.Row) -> LocationSearchItem:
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

    def _resolve_today_int(self, conn: sqlite3.Connection, model: str = "ecmwf_ifs") -> int:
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

    def get_health(self) -> HealthV2Response:
        if self._health_cache is not None:
            return self._health_cache
        conn = self._conn()
        with self._lock:
            integ = str(conn.execute("PRAGMA quick_check(1);").fetchone()[0])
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
            f_rng = conn.execute("SELECT MIN(date_int), MAX(date_int) FROM forecasts_daily_latest").fetchone()
            sample_aq_cell = conn.execute("SELECT MIN(cell_id) FROM air_quality_daily").fetchone()[0]
            aq_rng = (
                conn.execute(
                    "SELECT MIN(date_int), MAX(date_int) FROM air_quality_daily WHERE cell_id = ?",
                    (sample_aq_cell,),
                ).fetchone()
                if sample_aq_cell is not None
                else (None, None)
            )
            resp = HealthV2Response(
                status="healthy" if integ == "ok" else "degraded",
                integrity_check=integ,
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
    ) -> MapSnapshotResponse:
        if metric not in MAP_METRIC_CONFIG:
            raise ValueError(f"Unsupported metric: {metric}")
        conn = self._conn()
        today_int = self._resolve_today_int(conn, model=model)
        cfg = MAP_METRIC_CONFIG[metric]

        def _query_units(where_sql: str, params: Sequence[Any]) -> List[MapMetricValue]:
            if metric == "pop_prob":
                sql = f"""
                    SELECT a.unit_id, a.code, a.name_vi, a.unit_type, a.parent_province_id, a.lat, a.lon,
                           ROUND(e.pop_prob * 100.0, 1) AS metric_val
                    FROM admin_units a
                    LEFT JOIN unit_grid_map m ON a.unit_id = m.unit_id AND m.model_id = 'ecmwf_ifs025'
                    LEFT JOIN ensemble_daily_latest e ON m.cell_id = e.cell_id AND e.date_int = ?
                    WHERE {where_sql}
                    ORDER BY a.unit_id
                """
                qparams = (today_int, *params)
            elif metric in ("precipitation_sum", "temperature_2m_max"):
                col = metric
                sql = f"""
                    SELECT a.unit_id, a.code, a.name_vi, a.unit_type, a.parent_province_id, a.lat, a.lon,
                           f.{col} AS metric_val
                    FROM admin_units a
                    LEFT JOIN unit_grid_map m ON a.unit_id = m.unit_id AND m.model_id = ?
                    LEFT JOIN forecasts_daily_latest f ON m.cell_id = f.cell_id AND f.model_id = ? AND f.date_int = ?
                    WHERE {where_sql}
                    ORDER BY a.unit_id
                """
                qparams = (model, model, today_int, *params)
            else:
                # us_aqi_max
                sql = f"""
                    SELECT a.unit_id, a.code, a.name_vi, a.unit_type, a.parent_province_id, a.lat, a.lon,
                           aq.us_aqi_max AS metric_val
                    FROM admin_units a
                    LEFT JOIN unit_grid_map m ON a.unit_id = m.unit_id AND m.model_id = 'cams_global'
                    LEFT JOIN air_quality_daily aq ON m.cell_id = aq.cell_id AND aq.date_int = ?
                    WHERE {where_sql}
                    ORDER BY a.unit_id
                """
                qparams = (today_int, *params)

            rows = conn.execute(sql, qparams).fetchall()
            return [
                MapMetricValue(
                    unit_id=int(r["unit_id"]),
                    code=str(r["code"]),
                    name_vi=str(r["name_vi"]),
                    unit_type=str(r["unit_type"]),
                    parent_province_id=r["parent_province_id"],
                    is_island=str(r["unit_type"]) == "island",
                    value=float(r["metric_val"]) if r["metric_val"] is not None else None,
                    lat=float(r["lat"]),
                    lon=float(r["lon"]),
                )
                for r in rows
            ]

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
            date=_int_to_iso(today_int) or "",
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

        ens_by_date: Dict[int, sqlite3.Row] = {}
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
        fc_by_date: Dict[int, sqlite3.Row] = {}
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

        return ForecastV2Response(
            unit=unit_info,
            model=model,  # type: ignore[arg-type]
            yesterday=yesterday,
            daily_7d=daily_7d,
            air_quality_today=air_quality_today,
            today_highlights=today_highlights,
        )

    def get_observations(
        self,
        *,
        unit_ids: Sequence[int],
        start_date: str,
        end_date: str,
        metrics: Sequence[str],
    ) -> ObservationsV2Response:
        if not (1 <= len(unit_ids) <= 3):
            raise ValueError("Chỉ hỗ trợ truy vấn đồng thời từ 1 đến 3 địa điểm.")
        s_int = _iso_to_int(start_date)
        e_int = _iso_to_int(end_date)
        if s_int > e_int:
            raise ValueError("Ngày bắt đầu phải nhỏ hơn hoặc bằng ngày kết thúc.")

        conn = self._conn()
        series_list: List[ObservationPointSeries] = []
        for uid in unit_ids:
            u_row = conn.execute(
                """
                SELECT a.*, p.name_vi AS parent_province_name_vi
                FROM admin_units a
                LEFT JOIN admin_units p ON a.parent_province_id = p.unit_id
                WHERE a.unit_id = ? AND a.is_active = 1
                """,
                (int(uid),),
            ).fetchone()
            if u_row is None:
                raise KeyError(f"Unknown unit_id={uid}")
            unit_info = self._unit_by_row(u_row)

            era5_row = conn.execute(
                "SELECT cell_id FROM unit_grid_map WHERE unit_id = ? AND model_id = 'era5_seamless'",
                (int(uid),),
            ).fetchone()
            ecmwf_row = conn.execute(
                "SELECT cell_id FROM unit_grid_map WHERE unit_id = ? AND model_id = 'ecmwf_ifs'",
                (int(uid),),
            ).fetchone()
            aq_row = conn.execute(
                "SELECT cell_id FROM unit_grid_map WHERE unit_id = ? AND model_id = 'cams_global'",
                (int(uid),),
            ).fetchone()

            by_date: Dict[int, Dict[str, Any]] = {}
            if era5_row is not None:
                for hr in conn.execute(
                    "SELECT * FROM weather_daily_history WHERE cell_id = ? AND date_int BETWEEN ? AND ?",
                    (int(era5_row["cell_id"]), s_int, e_int),
                ).fetchall():
                    d_i = int(hr["date_int"])
                    by_date[d_i] = {**dict(hr), "data_stage": "archive"}

            # Fill recent unsettled days using forecasts_daily_latest (ecmwf_ifs) up to today
            today_int = int(datetime.now(VN_TZ).strftime("%Y%m%d"))
            nwp_end = min(e_int, today_int)
            if ecmwf_row is not None and s_int <= nwp_end:
                for fr in conn.execute(
                    "SELECT * FROM forecasts_daily_latest WHERE model_id = 'ecmwf_ifs' AND cell_id = ? AND date_int BETWEEN ? AND ?",
                    (int(ecmwf_row["cell_id"]), s_int, nwp_end),
                ).fetchall():
                    d_i = int(fr["date_int"])
                    if d_i not in by_date:
                        by_date[d_i] = {**dict(fr), "data_stage": "nwp_estimate"}

            aq_by_date: Dict[int, sqlite3.Row] = {}
            if aq_row is not None:
                for ar in conn.execute(
                    "SELECT * FROM air_quality_daily WHERE cell_id = ? AND date_int BETWEEN ? AND ?",
                    (int(aq_row["cell_id"]), s_int, e_int),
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
            max_aqi = None
            max_uv = None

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

                aqi_v = int(aq["us_aqi_max"]) if aq and aq["us_aqi_max"] is not None else None
                if aqi_v is not None:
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
                max_aqi=max_aqi,
                max_uv=round(max_uv, 2) if max_uv is not None else None,
            )
            series_list.append(ObservationPointSeries(location=unit_info, rows=rows, summary=summary))

        return ObservationsV2Response(
            start_date=start_date,
            end_date=end_date,
            metrics=list(metrics),
            series=series_list,
        )
