"""SQLite DDL v4 schema definitions and shared normalization helpers for v2.0 local store."""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from pathlib import Path
from typing import Union

DDL_V4_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS admin_units (
        unit_id INTEGER PRIMARY KEY,
        code TEXT UNIQUE,
        name_vi TEXT NOT NULL,
        name_search_norm TEXT NOT NULL,
        unit_type TEXT NOT NULL,
        parent_province_id INTEGER REFERENCES admin_units(unit_id),
        lat REAL NOT NULL,
        lon REAL NOT NULL,
        elevation_m REAL,
        cell_selection TEXT NOT NULL,
        is_active INTEGER NOT NULL DEFAULT 1
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_admin_units_norm ON admin_units(name_search_norm);",
    "CREATE INDEX IF NOT EXISTS idx_admin_units_parent ON admin_units(parent_province_id);",
    """
    CREATE TABLE IF NOT EXISTS location_aliases (
        alias_id INTEGER PRIMARY KEY,
        legacy_name_vi TEXT NOT NULL,
        legacy_name_norm TEXT NOT NULL,
        legacy_level TEXT NOT NULL,
        target_unit_id INTEGER NOT NULL REFERENCES admin_units(unit_id),
        mapping_note TEXT NOT NULL
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_location_aliases_norm ON location_aliases(legacy_name_norm);",
    "CREATE INDEX IF NOT EXISTS idx_location_aliases_norm_level ON location_aliases(legacy_name_norm, legacy_level);",
    """
    CREATE TABLE IF NOT EXISTS model_grid_cells (
        cell_id INTEGER PRIMARY KEY,
        model_id TEXT NOT NULL,
        grid_lat REAL NOT NULL,
        grid_lon REAL NOT NULL,
        cell_selection TEXT NOT NULL,
        UNIQUE(model_id, grid_lat, grid_lon, cell_selection)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS unit_grid_map (
        unit_id INTEGER NOT NULL REFERENCES admin_units(unit_id),
        model_id TEXT NOT NULL,
        cell_id INTEGER NOT NULL REFERENCES model_grid_cells(cell_id),
        PRIMARY KEY (unit_id, model_id)
    ) WITHOUT ROWID;
    """,
    """
    CREATE TABLE IF NOT EXISTS weather_daily_history (
        cell_id INTEGER NOT NULL REFERENCES model_grid_cells(cell_id),
        date_int INTEGER NOT NULL,
        weather_code INTEGER,
        precipitation_sum REAL,
        rain_sum REAL,
        precipitation_hours REAL,
        temperature_2m_max REAL,
        temperature_2m_min REAL,
        apparent_temperature_max REAL,
        relative_humidity_2m_mean REAL,
        wind_speed_10m_max REAL,
        wind_gusts_10m_max REAL,
        wind_direction_10m_dominant INTEGER,
        PRIMARY KEY (cell_id, date_int)
    ) WITHOUT ROWID;
    """,
    """
    CREATE TABLE IF NOT EXISTS air_quality_daily (
        cell_id INTEGER NOT NULL REFERENCES model_grid_cells(cell_id),
        date_int INTEGER NOT NULL,
        us_aqi_max INTEGER,
        pm2_5_mean REAL,
        pm2_5_max REAL,
        pm10_mean REAL,
        uv_index_max REAL,
        source_stage TEXT NOT NULL,
        PRIMARY KEY (cell_id, date_int)
    ) WITHOUT ROWID;
    """,
    """
    CREATE TABLE IF NOT EXISTS forecasts_daily_latest (
        model_id TEXT NOT NULL,
        cell_id INTEGER NOT NULL REFERENCES model_grid_cells(cell_id),
        date_int INTEGER NOT NULL,
        weather_code INTEGER,
        precipitation_sum REAL,
        rain_sum REAL,
        precipitation_hours REAL,
        temperature_2m_max REAL,
        temperature_2m_min REAL,
        apparent_temperature_max REAL,
        relative_humidity_2m_mean REAL,
        wind_speed_10m_max REAL,
        wind_gusts_10m_max REAL,
        wind_direction_10m_dominant INTEGER,
        PRIMARY KEY (model_id, cell_id, date_int)
    ) WITHOUT ROWID;
    """,
    """
    CREATE TABLE IF NOT EXISTS ensemble_daily_latest (
        cell_id INTEGER NOT NULL REFERENCES model_grid_cells(cell_id),
        date_int INTEGER NOT NULL,
        pop_prob REAL,
        rain_p50 REAL,
        rain_p90 REAL,
        rain_max REAL,
        PRIMARY KEY (cell_id, date_int)
    ) WITHOUT ROWID;
    """,
    """
    CREATE TABLE IF NOT EXISTS weather_hourly_today (
        cell_id INTEGER NOT NULL REFERENCES model_grid_cells(cell_id),
        hour_of_day INTEGER NOT NULL CHECK (hour_of_day BETWEEN 0 AND 23),
        date_int INTEGER NOT NULL,
        weather_code INTEGER,
        precipitation REAL,
        rain REAL,
        precipitation_probability INTEGER,
        temperature_2m REAL,
        relative_humidity_2m REAL,
        wind_speed_10m REAL,
        PRIMARY KEY (cell_id, hour_of_day)
    ) WITHOUT ROWID;
    """,
    """
    CREATE TABLE IF NOT EXISTS air_quality_hourly_today (
        cell_id INTEGER NOT NULL REFERENCES model_grid_cells(cell_id),
        hour_of_day INTEGER NOT NULL CHECK (hour_of_day BETWEEN 0 AND 23),
        date_int INTEGER NOT NULL,
        us_aqi INTEGER,
        pm2_5 REAL,
        uv_index REAL,
        PRIMARY KEY (cell_id, hour_of_day)
    ) WITHOUT ROWID;
    """,
    """
    CREATE TABLE IF NOT EXISTS build_checkpoints (
        stage TEXT NOT NULL,
        key TEXT NOT NULL,
        completed_at_utc TEXT NOT NULL,
        rows_written INTEGER NOT NULL,
        PRIMARY KEY (stage, key)
    ) WITHOUT ROWID;
    """,
)


def normalize_vi_search(text: str) -> str:
    """Normalize Vietnamese text for accent-insensitive location and alias lookup."""
    cleaned = (text or "").strip().replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", cleaned)
    stripped = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    lowered = stripped.lower()
    lowered = re.sub(r"[^\w\s]", " ", lowered, flags=re.UNICODE)
    return re.sub(r"\s+", " ", lowered).strip()


def connect_v2_db(db_path: Union[str, Path], *, read_only: bool = False) -> sqlite3.Connection:
    """Open local v2 SQLite database in RW (WAL) or strict RO URI mode."""
    p = Path(db_path).resolve()
    if read_only:
        conn = sqlite3.connect(f"{p.as_uri()}?mode=ro", uri=True, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only = ON;")
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(p), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA cache_size = -64000;")
    return conn


def init_ddl_v4(conn: sqlite3.Connection) -> None:
    """Create all DDL v4.1 domain tables, indexes, and build_checkpoints."""
    for stmt in DDL_V4_STATEMENTS:
        conn.execute(stmt)
    conn.commit()
