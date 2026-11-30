"""WP-2: Rebuild local 25-year v2.0 SQLite DB (DDL v4) from Open-Meteo S3 container with year checkpoints."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
import requests

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.v2.db_schema import connect_v2_db, init_ddl_v4  # noqa: E402

LOCAL_OM = "http://127.0.0.1:8080"
DEFAULT_DB_PATH = REPO_ROOT / "data" / "v2_local" / "vn_rainfall_v2.db"
MANIFEST_PATH = REPO_ROOT / "scratch" / "v2_build" / "geo_manifest.json"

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
WEATHER_ARCHIVE_11_COLS = WEATHER_11_COLS  # era5_seamless supports all 11 directly!


def _chunks(seq: Sequence[Any], size: int) -> Iterable[Sequence[Any]]:
    for i in range(0, len(seq), size):
        yield seq[i : i + size]


def _load_checkpoints(conn) -> set[tuple[str, str]]:
    return {
        (str(r[0]), str(r[1]))
        for r in conn.execute("SELECT stage, key FROM build_checkpoints").fetchall()
    }


def _mark_checkpoint(conn, stage: str, key: str, rows_written: int) -> None:
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    conn.execute(
        """
        INSERT INTO build_checkpoints (stage, key, completed_at_utc, rows_written)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(stage, key) DO UPDATE SET
            completed_at_utc = excluded.completed_at_utc,
            rows_written = excluded.rows_written
        """,
        (stage, key, now_iso, int(rows_written)),
    )


def _fetch_weather_batch(
    batch: Sequence[Dict[str, Any]],
    start_date: str,
    end_date: str,
    cell_selection: str,
) -> List[Tuple[Any, ...]]:
    params = {
        "latitude": ",".join(f"{c['grid_lat']:.5f}" for c in batch),
        "longitude": ",".join(f"{c['grid_lon']:.5f}" for c in batch),
        "start_date": start_date,
        "end_date": end_date,
        "models": "era5_seamless",
        "cell_selection": cell_selection,
        "daily": ",".join(WEATHER_ARCHIVE_11_COLS),
        "timezone": "Asia/Ho_Chi_Minh",
    }
    last_exc: Optional[Exception] = None
    for attempt in range(1, 4):
        try:
            r = requests.get(f"{LOCAL_OM}/v1/archive", params=params, timeout=180)
            r.raise_for_status()
            payload = r.json()
            items = payload if isinstance(payload, list) else [payload]
            rows: List[Tuple[Any, ...]] = []
            for cell, item in zip(batch, items):
                daily = item.get("daily") or {}
                times = daily.get("time", [])
                for i, t_str in enumerate(times):
                    d_int = int(t_str.replace("-", ""))
                    vals = [daily.get(col, [None] * len(times))[i] for col in WEATHER_ARCHIVE_11_COLS]
                    # Integer casts for weather_code and wind_direction_10m_dominant
                    if vals[0] is not None:
                        vals[0] = int(round(float(vals[0])))
                    if vals[10] is not None:
                        vals[10] = int(round(float(vals[10])))
                    rows.append((int(cell["cell_id"]), d_int, *vals))
            return rows
        except Exception as exc:
            last_exc = exc
            time.sleep(1.5 * attempt)
    raise RuntimeError(f"Failed weather batch {start_date}..{end_date} ({cell_selection}): {last_exc}")


def _fetch_aq_batch(
    batch: Sequence[Dict[str, Any]],
    start_date: str,
    end_date: str,
) -> List[Tuple[Any, ...]]:
    params = {
        "latitude": ",".join(f"{c['grid_lat']:.2f}" for c in batch),
        "longitude": ",".join(f"{c['grid_lon']:.2f}" for c in batch),
        "start_date": start_date,
        "end_date": end_date,
        "hourly": "us_aqi,pm2_5,pm10,uv_index",
        "timezone": "Asia/Ho_Chi_Minh",
    }
    last_exc: Optional[Exception] = None
    for attempt in range(1, 4):
        try:
            r = requests.get(f"{LOCAL_OM}/v1/air-quality", params=params, timeout=180)
            r.raise_for_status()
            payload = r.json()
            items = payload if isinstance(payload, list) else [payload]
            rows: List[Tuple[Any, ...]] = []
            for cell, item in zip(batch, items):
                h = item.get("hourly") or {}
                times = h.get("time", [])
                n_days = len(times) // 24
                if n_days == 0:
                    continue

                def _agg(col: str, reducer: str) -> np.ndarray:
                    raw = h.get(col, [None] * (n_days * 24))[: n_days * 24]
                    arr = np.array([np.nan if v is None else float(v) for v in raw], dtype=np.float64).reshape(
                        n_days, 24
                    )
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
                    rows.append((cid, d_int, v_aqi, v_p25m, v_p25x, v_p10m, v_uvm, "archive"))
            return rows
        except Exception as exc:
            last_exc = exc
            time.sleep(1.5 * attempt)
    raise RuntimeError(f"Failed AQ batch {start_date}..{end_date}: {last_exc}")


def seed_metadata(conn, manifest: Dict[str, Any]) -> None:
    conn.executemany(
        """
        INSERT OR REPLACE INTO admin_units (
            unit_id, code, name_vi, name_search_norm, unit_type,
            parent_province_id, lat, lon, elevation_m, cell_selection, is_active
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                u["unit_id"],
                u["code"],
                u["name_vi"],
                u["name_search_norm"],
                u["unit_type"],
                u["parent_province_id"],
                u["lat"],
                u["lon"],
                u["elevation_m"],
                u["cell_selection"],
                u["is_active"],
            )
            for u in manifest["admin_units"]
        ],
    )
    conn.execute("DELETE FROM location_aliases;")
    conn.executemany(
        """
        INSERT INTO location_aliases (
            alias_id, legacy_name_vi, legacy_name_norm, legacy_level, target_unit_id, mapping_note
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        [
            (
                a["alias_id"],
                a["legacy_name_vi"],
                a["legacy_name_norm"],
                a["legacy_level"],
                a["target_unit_id"],
                a["mapping_note"],
            )
            for a in manifest["location_aliases"]
        ],
    )
    conn.executemany(
        """
        INSERT OR IGNORE INTO model_grid_cells (cell_id, model_id, grid_lat, grid_lon, cell_selection)
        VALUES (?, ?, ?, ?, ?)
        """,
        [
            (c["cell_id"], c["model_id"], c["grid_lat"], c["grid_lon"], c["cell_selection"])
            for c in manifest["model_grid_cells"]
        ],
    )
    conn.executemany(
        """
        INSERT OR REPLACE INTO unit_grid_map (unit_id, model_id, cell_id)
        VALUES (?, ?, ?)
        """,
        [(m["unit_id"], m["model_id"], m["cell_id"]) for m in manifest["unit_grid_map"]],
    )
    conn.commit()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Rebuild local v2.0 25-year SQLite DB from local Open-Meteo S3.")
    parser.add_argument("--db-path", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--start-year", type=int, default=2001)
    parser.add_argument("--end-year", type=int, default=2026)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--resume", dest="resume", action="store_true", default=True)
    parser.add_argument("--no-resume", dest="resume", action="store_false")
    parser.add_argument("--skip-aq", action="store_true", default=False)
    args = parser.parse_args(list(argv) if argv is not None else None)

    t_global = time.perf_counter()
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    conn = connect_v2_db(args.db_path, read_only=False)
    try:
        init_ddl_v4(conn)
        seed_metadata(conn, manifest)
        done = _load_checkpoints(conn) if args.resume else set()

        era5_land_cells = [
            c for c in manifest["model_grid_cells"] if c["model_id"] == "era5_seamless" and c["cell_selection"] == "land"
        ]
        era5_sea_cells = [
            c for c in manifest["model_grid_cells"] if c["model_id"] == "era5_seamless" and c["cell_selection"] == "sea"
        ]
        max_era5_end = date.today() - timedelta(days=7)

        ins_weather_sql = (
            "INSERT OR REPLACE INTO weather_daily_history "
            f"(cell_id, date_int, {', '.join(WEATHER_ARCHIVE_11_COLS)}) "
            f"VALUES (?, ?, {', '.join(['?'] * len(WEATHER_ARCHIVE_11_COLS))})"
        )

        for yr in range(args.start_year, args.end_year + 1):
            yr_key = str(yr)
            if ("weather_history", yr_key) in done:
                print(f"[SKIP] weather_history year={yr}", flush=True)
                continue
            s_dt = date(yr, 1, 1)
            e_dt = min(max_era5_end, date(yr, 12, 31))
            if s_dt > e_dt:
                continue
            s_str, e_str = s_dt.strftime("%Y-%m-%d"), e_dt.strftime("%Y-%m-%d")
            t_y0 = time.perf_counter()

            tasks: List[Tuple[str, Sequence[Dict[str, Any]]]] = [
                ("land", b) for b in _chunks(era5_land_cells, 35)
            ]
            if era5_sea_cells:
                tasks.extend(("sea", b) for b in _chunks(era5_sea_cells, 10))

            year_rows: List[Tuple[Any, ...]] = []
            with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
                futs = [pool.submit(_fetch_weather_batch, batch, s_str, e_str, cs) for cs, batch in tasks]
                for fut in as_completed(futs):
                    year_rows.extend(fut.result())

            conn.execute("BEGIN IMMEDIATE;")
            conn.executemany(ins_weather_sql, year_rows)
            _mark_checkpoint(conn, "weather_history", yr_key, len(year_rows))
            conn.commit()
            print(
                f"[OK] weather_history year={yr} ({s_str}..{e_str}): {len(year_rows)} rows in {time.perf_counter() - t_y0:.1f}s",
                flush=True,
            )

        if not args.skip_aq:
            aq_cells = [c for c in manifest["model_grid_cells"] if c["model_id"] == "cams_global"]
            aq_start = date(2022, 8, 4)
            aq_max_end = date.today() - timedelta(days=1)
            aq_chunks: List[Tuple[str, str]] = []
            cur = aq_start
            while cur <= aq_max_end:
                c_end = min(aq_max_end, cur + timedelta(days=179))
                aq_chunks.append((cur.strftime("%Y-%m-%d"), c_end.strftime("%Y-%m-%d")))
                cur = c_end + timedelta(days=1)

            ins_aq_sql = (
                "INSERT OR REPLACE INTO air_quality_daily "
                "(cell_id, date_int, us_aqi_max, pm2_5_mean, pm2_5_max, pm10_mean, uv_index_max, source_stage) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
            )
            for cs, ce in aq_chunks:
                key = f"{cs}_{ce}"
                if ("air_quality_history", key) in done:
                    print(f"[SKIP] air_quality_history {key}", flush=True)
                    continue
                t_a0 = time.perf_counter()
                chunk_rows: List[Tuple[Any, ...]] = []
                with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
                    futs = [pool.submit(_fetch_aq_batch, b, cs, ce) for b in _chunks(aq_cells, 25)]
                    for fut in as_completed(futs):
                        chunk_rows.extend(fut.result())
                conn.execute("BEGIN IMMEDIATE;")
                conn.executemany(ins_aq_sql, chunk_rows)
                _mark_checkpoint(conn, "air_quality_history", key, len(chunk_rows))
                conn.commit()
                print(
                    f"[OK] air_quality_history {key}: {len(chunk_rows)} rows in {time.perf_counter() - t_a0:.1f}s",
                    flush=True,
                )

        # Final integrity check + DELETE + VACUUM
        integ = conn.execute("PRAGMA integrity_check;").fetchone()[0]
        assert integ == "ok", f"PRAGMA integrity_check failed: {integ}"
        conn.execute("PRAGMA journal_mode = DELETE;")
        conn.execute("VACUUM;")

        # Island null sanity verification
        island_stats = conn.execute(
            """
            SELECT a.code, COUNT(h.date_int) AS days_cnt,
                   SUM(CASE WHEN h.precipitation_sum IS NULL THEN 1 ELSE 0 END) AS null_precip
            FROM admin_units a
            JOIN unit_grid_map m ON a.unit_id = m.unit_id AND m.model_id = 'era5_seamless'
            LEFT JOIN weather_daily_history h ON m.cell_id = h.cell_id
            WHERE a.unit_type = 'island'
            GROUP BY a.code
            """
        ).fetchall()
        counts = {
            tbl: conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            for tbl in (
                "admin_units",
                "location_aliases",
                "model_grid_cells",
                "unit_grid_map",
                "weather_daily_history",
                "air_quality_daily",
            )
        }
    finally:
        conn.close()

    size_mb = args.db_path.stat().st_size / (1024 * 1024)
    summary = {
        "db_path": str(args.db_path),
        "db_size_mb": round(size_mb, 2),
        "integrity_check": integ,
        "elapsed_total_s": round(time.perf_counter() - t_global, 2),
        "table_counts": counts,
        "island_checks": [dict(r) for r in island_stats],
    }
    out_stat = REPO_ROOT / "scratch" / "v2_build" / "wp2_rebuild_summary.json"
    out_stat.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
