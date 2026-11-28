"""WP-2: Update forecasts_daily_latest, ensemble_daily_latest, and 5-day AQ forecast on local v2.0 DB."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import requests

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.v2.db_schema import connect_v2_db, init_ddl_v4  # noqa: E402

LOCAL_OM = "http://127.0.0.1:8080"
DEFAULT_DB_PATH = REPO_ROOT / "data" / "v2_local" / "vn_rainfall_v2.db"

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


def _chunks(seq: Sequence[Any], size: int) -> Iterable[Sequence[Any]]:
    for i in range(0, len(seq), size):
        yield seq[i : i + size]


def _load_cells(conn, model_id: str) -> List[Dict[str, Any]]:
    rows = conn.execute(
        "SELECT cell_id, grid_lat, grid_lon, cell_selection FROM model_grid_cells WHERE model_id = ?",
        (model_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def _fetch_forecasts_for_model(session: requests.Session, model_id: str, cells: List[Dict[str, Any]]) -> List[Tuple[Any, ...]]:
    out_rows: List[Tuple[Any, ...]] = []
    # Both ecmwf_ifs and gfs_seamless support all 11 daily WEATHER_11_COLS directly
    for cs in ("land", "sea"):
        sub = [c for c in cells if c["cell_selection"] == cs]
        for batch in _chunks(sub, 50):
            r = session.get(
                f"{LOCAL_OM}/v1/forecast",
                params={
                    "latitude": ",".join(f"{c['grid_lat']:.5f}" for c in batch),
                    "longitude": ",".join(f"{c['grid_lon']:.5f}" for c in batch),
                    "models": model_id,
                    "cell_selection": cs,
                    "past_days": 10,
                    "forecast_days": 7,
                    "daily": ",".join(WEATHER_11_COLS),
                    "timezone": "Asia/Ho_Chi_Minh",
                },
                timeout=120,
            )
            r.raise_for_status()
            payload = r.json()
            items = payload if isinstance(payload, list) else [payload]
            for cell, item in zip(batch, items):
                daily = item.get("daily") or {}
                times = daily.get("time", [])
                for i, t_str in enumerate(times):
                    d_int = int(t_str.replace("-", ""))
                    vals = [daily.get(col, [None] * len(times))[i] for col in WEATHER_11_COLS]
                    if vals[0] is not None:
                        vals[0] = int(round(float(vals[0])))
                    if vals[10] is not None:
                        vals[10] = int(round(float(vals[10])))
                    out_rows.append((model_id, int(cell["cell_id"]), d_int, *vals))
    return out_rows


def _fetch_ensemble(session: requests.Session, cells: List[Dict[str, Any]]) -> List[Tuple[Any, ...]]:
    out_rows: List[Tuple[Any, ...]] = []
    for cs in ("land", "sea"):
        sub = [c for c in cells if c["cell_selection"] == cs]
        for batch in _chunks(sub, 35):
            r = session.get(
                f"{LOCAL_OM}/v1/ensemble",
                params={
                    "latitude": ",".join(f"{c['grid_lat']:.5f}" for c in batch),
                    "longitude": ",".join(f"{c['grid_lon']:.5f}" for c in batch),
                    "models": "ecmwf_ifs025",
                    "cell_selection": cs,
                    "past_days": 1,
                    "forecast_days": 7,
                    "hourly": "precipitation",
                    "timezone": "Asia/Ho_Chi_Minh",
                },
                timeout=120,
            )
            r.raise_for_status()
            payload = r.json()
            items = payload if isinstance(payload, list) else [payload]
            fallback_batch: List[Dict[str, Any]] = []
            for cell, item in zip(batch, items):
                hj = item.get("hourly") or {}
                times = hj.get("time", [])
                member_keys = [k for k in hj.keys() if k == "precipitation" or k.startswith("precipitation_member")]
                n_days = len(times) // 24
                has_valid_member = n_days > 0 and any(
                    v is not None for k in member_keys for v in hj[k][: n_days * 24]
                )
                if not has_valid_member:
                    fallback_batch.append(cell)
                    continue
                arr = np.array(
                    [[np.nan if v is None else float(v) for v in hj[k][: n_days * 24]] for k in member_keys],
                    dtype=np.float64,
                ).reshape(len(member_keys), n_days, 24)
                daily_sums = np.nansum(arr, axis=2)
                pop = (daily_sums >= 1.0).mean(axis=0)
                p50 = np.nanpercentile(daily_sums, 50, axis=0)
                p90 = np.nanpercentile(daily_sums, 90, axis=0)
                rmax = np.nanmax(daily_sums, axis=0)

                cid = int(cell["cell_id"])
                for idx in range(n_days):
                    d_int = int(times[idx * 24][:10].replace("-", ""))
                    out_rows.append(
                        (
                            cid,
                            d_int,
                            round(float(pop[idx]), 4),
                            round(float(p50[idx]), 3),
                            round(float(p90[idx]), 3),
                            round(float(rmax[idx]), 3),
                        )
                    )

            if fallback_batch:
                fr = session.get(
                    f"{LOCAL_OM}/v1/forecast",
                    params={
                        "latitude": ",".join(f"{c['grid_lat']:.5f}" for c in fallback_batch),
                        "longitude": ",".join(f"{c['grid_lon']:.5f}" for c in fallback_batch),
                        "models": "ecmwf_ifs",
                        "cell_selection": cs,
                        "past_days": 1,
                        "forecast_days": 7,
                        "daily": "precipitation_probability_max",
                        "timezone": "Asia/Ho_Chi_Minh",
                    },
                    timeout=120,
                )
                fr.raise_for_status()
                fpayload = fr.json()
                fitems = fpayload if isinstance(fpayload, list) else [fpayload]
                for cell, fitem in zip(fallback_batch, fitems):
                    fd = fitem.get("daily") or {}
                    ftimes = fd.get("time", [])
                    fpops = fd.get("precipitation_probability_max", [])
                    cid = int(cell["cell_id"])
                    for t_str, pval in zip(ftimes, fpops):
                        d_int = int(t_str.replace("-", ""))
                        pop_frac = round(float(pval) / 100.0, 4) if pval is not None else None
                        out_rows.append((cid, d_int, pop_frac, None, None, None))
    return out_rows


def _fetch_aq_forecast(session: requests.Session, cells: List[Dict[str, Any]]) -> List[Tuple[Any, ...]]:
    out_rows: List[Tuple[Any, ...]] = []
    for batch in _chunks(cells, 35):
        r = session.get(
            f"{LOCAL_OM}/v1/air-quality",
            params={
                "latitude": ",".join(f"{c['grid_lat']:.2f}" for c in batch),
                "longitude": ",".join(f"{c['grid_lon']:.2f}" for c in batch),
                "past_days": 1,
                "forecast_days": 5,
                "hourly": "us_aqi,pm2_5,pm10,uv_index",
                "timezone": "Asia/Ho_Chi_Minh",
            },
            timeout=120,
        )
        r.raise_for_status()
        payload = r.json()
        items = payload if isinstance(payload, list) else [payload]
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
                v_aqi = None if np.isnan(aqi_max[idx]) else int(round(float(aqi_max[idx])))
                v_p25m = None if np.isnan(pm25_mean[idx]) else round(float(pm25_mean[idx]), 3)
                v_p25x = None if np.isnan(pm25_max[idx]) else round(float(pm25_max[idx]), 3)
                v_p10m = None if np.isnan(pm10_mean[idx]) else round(float(pm10_mean[idx]), 3)
                v_uvm = None if np.isnan(uv_max[idx]) else round(float(uv_max[idx]), 2)
                out_rows.append((cid, d_int, v_aqi, v_p25m, v_p25x, v_p10m, v_uvm, "forecast"))
    return out_rows


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Update local v2.0 forecasts, ensemble probabilities, and AQ forecast.")
    parser.add_argument("--db-path", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--only-ensemble", action="store_true", help="Refresh ensemble/PoP rows only.")
    args = parser.parse_args(list(argv) if argv is not None else None)

    t0 = time.perf_counter()
    session = requests.Session()
    conn = connect_v2_db(args.db_path, read_only=False)
    try:
        init_ddl_v4(conn)
        fc_rows: List[Tuple[Any, ...]] = []
        aq_rows: List[Tuple[Any, ...]] = []
        if not args.only_ensemble:
            for m in ("ecmwf_ifs", "gfs_seamless"):
                cells = _load_cells(conn, m)
                fc_rows.extend(_fetch_forecasts_for_model(session, m, cells))

        ens_cells = _load_cells(conn, "ecmwf_ifs025")
        ens_rows = _fetch_ensemble(session, ens_cells)

        if not args.only_ensemble:
            aq_cells = _load_cells(conn, "cams_global")
            aq_rows = _fetch_aq_forecast(session, aq_cells)

        conn.execute("BEGIN IMMEDIATE;")
        if fc_rows:
            conn.execute("DELETE FROM forecasts_daily_latest;")
            conn.executemany(
                "INSERT INTO forecasts_daily_latest "
                f"(model_id, cell_id, date_int, {', '.join(WEATHER_11_COLS)}) "
                f"VALUES (?, ?, ?, {', '.join(['?'] * len(WEATHER_11_COLS))})",
                fc_rows,
            )
        if ens_rows:
            conn.execute("DELETE FROM ensemble_daily_latest;")
            conn.executemany(
                "INSERT INTO ensemble_daily_latest (cell_id, date_int, pop_prob, rain_p50, rain_p90, rain_max) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ens_rows,
            )
        if aq_rows:
            conn.executemany(
                """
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
                """,
                aq_rows,
            )
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        conn.execute("PRAGMA journal_mode = DELETE;")
    finally:
        conn.close()

    res = {
        "forecasts_rows": len(fc_rows),
        "ensemble_rows": len(ens_rows),
        "aq_forecast_upserts": len(aq_rows),
        "elapsed_s": round(time.perf_counter() - t0, 2),
    }
    print(json.dumps(res, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
