"""Shared Open-Meteo v2.0 sync constants, SQL UPSERT specs, and payload parsers."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
import numpy as np

WEATHER_11_COLS = [
    "weather_code",
    "precipitation_sum",
    "rain_sum",
    "precipitation_hours",
    "temperature_2m_max",
    "temperature_2m_min",
    "apparent_temperature_max",
    "relative_humidity_2m_mean",
    "wind_speed_10m_max",
    "wind_gusts_10m_max",
    "wind_direction_10m_dominant",
]

HOURLY_7_VARS = (
    "weather_code,precipitation,rain,precipitation_probability,"
    "temperature_2m,relative_humidity_2m,wind_speed_10m"
)

SQL_UPSERT_FORECASTS = (
    f"INSERT INTO forecasts_daily_latest (model_id, cell_id, date_int, {', '.join(WEATHER_11_COLS)}) "
    f"VALUES (?, ?, ?, {', '.join(['?'] * len(WEATHER_11_COLS))}) "
    "ON CONFLICT(model_id, cell_id, date_int) DO UPDATE SET "
    + ", ".join(f"{c} = excluded.{c}" for c in WEATHER_11_COLS)
)

SQL_UPSERT_ENSEMBLE = """
INSERT INTO ensemble_daily_latest (cell_id, date_int, pop_prob, rain_p50, rain_p90, rain_max)
VALUES (?, ?, ?, ?, ?, ?)
ON CONFLICT(cell_id, date_int) DO UPDATE SET
    pop_prob = excluded.pop_prob,
    rain_p50 = excluded.rain_p50,
    rain_p90 = excluded.rain_p90,
    rain_max = excluded.rain_max
""".strip()

SQL_UPSERT_WEATHER_HOURLY = """
INSERT INTO weather_hourly_today (
    cell_id, hour_of_day, date_int, weather_code, precipitation, rain,
    precipitation_probability, temperature_2m, relative_humidity_2m, wind_speed_10m
) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(cell_id, hour_of_day) DO UPDATE SET
    date_int = excluded.date_int,
    weather_code = excluded.weather_code,
    precipitation = excluded.precipitation,
    rain = excluded.rain,
    precipitation_probability = excluded.precipitation_probability,
    temperature_2m = excluded.temperature_2m,
    relative_humidity_2m = excluded.relative_humidity_2m,
    wind_speed_10m = excluded.wind_speed_10m
""".strip()

SQL_UPSERT_AQ_DAILY = """
INSERT INTO air_quality_daily (
    cell_id, date_int, us_aqi_max, pm2_5_mean, pm2_5_max, pm10_mean, uv_index_max, source_stage
) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(cell_id, date_int) DO UPDATE SET
    us_aqi_max = excluded.us_aqi_max,
    pm2_5_mean = excluded.pm2_5_mean,
    pm2_5_max = excluded.pm2_5_max,
    pm10_mean = excluded.pm10_mean,
    uv_index_max = excluded.uv_index_max,
    source_stage = excluded.source_stage
""".strip()

SQL_UPSERT_AQ_HOURLY = """
INSERT INTO air_quality_hourly_today (cell_id, hour_of_day, date_int, us_aqi, pm2_5, uv_index)
VALUES (?, ?, ?, ?, ?, ?)
ON CONFLICT(cell_id, hour_of_day) DO UPDATE SET
    date_int = excluded.date_int,
    us_aqi = excluded.us_aqi,
    pm2_5 = excluded.pm2_5,
    uv_index = excluded.uv_index
""".strip()

SQL_UPSERT_HISTORY = (
    f"INSERT INTO weather_daily_history (cell_id, date_int, {', '.join(WEATHER_11_COLS)}) "
    f"VALUES (?, ?, {', '.join(['?'] * len(WEATHER_11_COLS))}) "
    "ON CONFLICT(cell_id, date_int) DO UPDATE SET "
    + ", ".join(f"{c} = excluded.{c}" for c in WEATHER_11_COLS)
)

SQL_PRUNE_FORECASTS = "DELETE FROM forecasts_daily_latest WHERE date_int < ?"
SQL_PRUNE_ENSEMBLE = "DELETE FROM ensemble_daily_latest WHERE date_int < ?"

UPSERT_SPEC_TABLE: Tuple[Tuple[str, str, str], ...] = (
    ("forecasts_upserts", "fc_rows", SQL_UPSERT_FORECASTS),
    ("ensemble_upserts", "ens_rows", SQL_UPSERT_ENSEMBLE),
    ("weather_hourly_today_upserts", "wx_hr_rows", SQL_UPSERT_WEATHER_HOURLY),
    ("air_quality_daily_upserts", "aq_daily_rows", SQL_UPSERT_AQ_DAILY),
    ("air_quality_hourly_today_upserts", "aq_hr_rows", SQL_UPSERT_AQ_HOURLY),
    ("weather_daily_history_upserts", "hist_rows", SQL_UPSERT_HISTORY),
)


def chunks(seq: Sequence[Any], size: int) -> Iterable[Sequence[Any]]:
    """Yield contiguous slices of `seq` bounded to `size` items."""
    safe = max(1, int(size))
    for i in range(0, len(seq), safe):
        yield seq[i : i + safe]


def group_by_selection(cells: List[Dict[str, Any]]) -> Iterable[Tuple[str, List[Dict[str, Any]]]]:
    """Yield ('land', cells) and ('sea', cells) partitions when non-empty."""
    for cs in ("land", "sea"):
        sub = [c for c in cells if c["cell_selection"] == cs]
        if sub:
            yield cs, sub


def coord_params(batch: Sequence[Dict[str, Any]], decimals: int = 5) -> Dict[str, str]:
    """Format comma-joined latitude/longitude query strings for Open-Meteo batch requests."""
    fmt = f"{{:.{decimals}f}}"
    return {
        "latitude": ",".join(fmt.format(float(c["grid_lat"])) for c in batch),
        "longitude": ",".join(fmt.format(float(c["grid_lon"])) for c in batch),
    }


def parse_daily_weather_items(
    batch: Sequence[Dict[str, Any]],
    items: Sequence[Dict[str, Any]],
    *,
    model_id: Optional[str] = None,
) -> List[Tuple[Any, ...]]:
    """Parse 11-column Open-Meteo daily responses into forecast (with model_id) or archive tuples."""
    out: List[Tuple[Any, ...]] = []
    for cell, item in zip(batch, items):
        daily = item.get("daily") or {}
        times = daily.get("time", [])
        cid = int(cell["cell_id"])
        for i, t_str in enumerate(times):
            d_int = int(str(t_str).replace("-", ""))
            vals = [daily.get(col, [None] * len(times))[i] for col in WEATHER_11_COLS]
            if vals[0] is not None:
                vals[0] = int(round(float(vals[0])))
            if vals[10] is not None:
                vals[10] = int(round(float(vals[10])))
            out.append((model_id, cid, d_int, *vals) if model_id is not None else (cid, d_int, *vals))
    return out


def parse_weather_hourly_items(
    batch: Sequence[Dict[str, Any]],
    items: Sequence[Dict[str, Any]],
) -> Tuple[List[Tuple[Any, ...]], Optional[int]]:
    """Parse 24-hour today weather slices into `weather_hourly_today` tuples."""
    out: List[Tuple[Any, ...]] = []
    detected_date_int: Optional[int] = None
    for cell, item in zip(batch, items):
        h = item.get("hourly") or {}
        times = h.get("time", [])[:24]
        if len(times) < 24:
            continue
        d_int = int(times[0][:10].replace("-", ""))
        if detected_date_int is None:
            detected_date_int = d_int
        cid = int(cell["cell_id"])
        wcodes = h.get("weather_code") or []
        precips = h.get("precipitation") or []
        rains = h.get("rain") or []
        pops = h.get("precipitation_probability") or []
        temps = h.get("temperature_2m") or []
        rhs = h.get("relative_humidity_2m") or []
        winds = h.get("wind_speed_10m") or []
        for idx in range(24):
            hr = int(times[idx][11:13])
            v_wc = wcodes[idx] if idx < len(wcodes) else None
            v_pp = pops[idx] if idx < len(pops) else None
            v_pr = precips[idx] if idx < len(precips) else None
            v_rn = rains[idx] if idx < len(rains) else None
            v_tp = temps[idx] if idx < len(temps) else None
            v_rh = rhs[idx] if idx < len(rhs) else None
            v_wd = winds[idx] if idx < len(winds) else None
            out.append(
                (
                    cid,
                    hr,
                    d_int,
                    int(round(float(v_wc))) if v_wc is not None else None,
                    float(v_pr) if v_pr is not None else None,
                    float(v_rn) if v_rn is not None else None,
                    int(round(float(v_pp))) if v_pp is not None else None,
                    float(v_tp) if v_tp is not None else None,
                    float(v_rh) if v_rh is not None else None,
                    float(v_wd) if v_wd is not None else None,
                )
            )
    return out, detected_date_int


def aggregate_ensemble_items(
    batch: Sequence[Dict[str, Any]],
    items: Sequence[Dict[str, Any]],
) -> Tuple[List[Tuple[Any, ...]], List[Dict[str, Any]]]:
    """Aggregate 51-member hourly precipitation into daily PoP/p50/p90/max, tracking empty cells."""
    out_rows: List[Tuple[Any, ...]] = []
    fallback_batch: List[Dict[str, Any]] = []
    for cell, item in zip(batch, items):
        hj = item.get("hourly") or {}
        times = hj.get("time", [])
        member_keys = [k for k in hj.keys() if k == "precipitation" or k.startswith("precipitation_member")]
        n_days = len(times) // 24
        target_len = n_days * 24

        padded_members: List[List[float]] = []
        has_valid_member = False
        if target_len > 0:
            for k in member_keys:
                raw_series = hj.get(k)
                if not isinstance(raw_series, Sequence):
                    continue
                vals: List[float] = []
                for idx in range(target_len):
                    v = raw_series[idx] if idx < len(raw_series) else None
                    if v is None:
                        vals.append(np.nan)
                    else:
                        vals.append(float(v))
                        has_valid_member = True
                padded_members.append(vals)

        if not has_valid_member or not padded_members:
            fallback_batch.append(dict(cell))
            continue

        arr = np.array(padded_members, dtype=np.float64).reshape(len(padded_members), n_days, 24)
        valid_counts = np.sum(~np.isnan(arr), axis=2)
        with np.errstate(all="ignore"):
            daily_sums = np.where(valid_counts > 0, np.nansum(arr, axis=2), np.nan)
            valid_members = np.sum(~np.isnan(daily_sums), axis=0)
            pop = np.where(valid_members > 0, np.sum(daily_sums >= 1.0, axis=0) / np.maximum(1, valid_members), np.nan)
            p50 = np.nanpercentile(daily_sums, 50, axis=0)
            p90 = np.nanpercentile(daily_sums, 90, axis=0)
            rmax = np.nanmax(daily_sums, axis=0)

        cid = int(cell["cell_id"])
        for idx in range(n_days):
            d_int = int(times[idx * 24][:10].replace("-", ""))
            if valid_members[idx] == 0:
                continue
            out_rows.append(
                (
                    cid,
                    d_int,
                    None if np.isnan(pop[idx]) else round(float(pop[idx]), 4),
                    None if np.isnan(p50[idx]) else round(float(p50[idx]), 3),
                    None if np.isnan(p90[idx]) else round(float(p90[idx]), 3),
                    None if np.isnan(rmax[idx]) else round(float(rmax[idx]), 3),
                )
            )
    return out_rows, fallback_batch


def aggregate_aq_items(
    batch: Sequence[Dict[str, Any]],
    items: Sequence[Dict[str, Any]],
    today_date_int: int,
) -> Tuple[List[Tuple[Any, ...]], List[Tuple[Any, ...]]]:
    """Aggregate CAMS hourly responses simultaneously into daily AQ and 24h today AQ rows."""
    daily_rows: List[Tuple[Any, ...]] = []
    hourly_rows: List[Tuple[Any, ...]] = []
    for cell, item in zip(batch, items):
        h = item.get("hourly") or {}
        times = h.get("time", [])
        n_days = len(times) // 24
        if n_days == 0:
            continue

        def _agg(col: str, reducer: str) -> np.ndarray:
            raw = h.get(col, [None] * (n_days * 24))[: n_days * 24]
            arr = np.array([np.nan if v is None else float(v) for v in raw], dtype=np.float64).reshape(n_days, 24)
            with np.errstate(all="ignore"):
                return np.nanmax(arr, axis=1) if reducer == "max" else np.nanmean(arr, axis=1)

        aqi_max = _agg("us_aqi", "max")
        pm25_mean = _agg("pm2_5", "mean")
        pm25_max = _agg("pm2_5", "max")
        pm10_mean = _agg("pm10", "mean")
        uv_max = _agg("uv_index", "max")
        cid = int(cell["cell_id"])
        for idx in range(n_days):
            d_int = int(times[idx * 24][:10].replace("-", ""))
            stage = "archive" if d_int < today_date_int else "forecast"
            daily_rows.append(
                (
                    cid,
                    d_int,
                    None if np.isnan(aqi_max[idx]) else int(round(float(aqi_max[idx]))),
                    None if np.isnan(pm25_mean[idx]) else round(float(pm25_mean[idx]), 3),
                    None if np.isnan(pm25_max[idx]) else round(float(pm25_max[idx]), 3),
                    None if np.isnan(pm10_mean[idx]) else round(float(pm10_mean[idx]), 3),
                    None if np.isnan(uv_max[idx]) else round(float(uv_max[idx]), 2),
                    stage,
                )
            )

        aq_raw = h.get("us_aqi", [])
        pm_raw = h.get("pm2_5", [])
        uv_raw = h.get("uv_index", [])
        for idx, t_str in enumerate(times):
            if int(t_str[:10].replace("-", "")) != today_date_int:
                continue
            hr = int(t_str[11:13])
            v_aqi_h = int(round(float(aq_raw[idx]))) if idx < len(aq_raw) and aq_raw[idx] is not None else None
            v_pm_h = round(float(pm_raw[idx]), 3) if idx < len(pm_raw) and pm_raw[idx] is not None else None
            v_uv_h = round(float(uv_raw[idx]), 2) if idx < len(uv_raw) and uv_raw[idx] is not None else None
            hourly_rows.append((cid, hr, today_date_int, v_aqi_h, v_pm_h, v_uv_h))
    return daily_rows, hourly_rows
