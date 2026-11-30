"""Pydantic v2 response schemas for DS108 Open-Meteo v2.0 FastAPI backend."""

from __future__ import annotations

from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class HealthV2Response(BaseModel):
    status: str
    integrity_check: str
    store_mode: Literal["local", "turso_replica"] = "local"
    db_ready: bool = True
    last_sync_at_utc: Optional[str] = None
    sync_interval_seconds: Optional[int] = None
    latest_data_date: Optional[str] = None
    admin_units_count: int
    provinces_and_islands_count: int
    wards_count: int
    aliases_count: int
    history_start_date: Optional[str] = None
    history_end_date: Optional[str] = None
    forecast_start_date: Optional[str] = None
    forecast_end_date: Optional[str] = None
    aq_start_date: Optional[str] = None
    aq_end_date: Optional[str] = None


class LocationSearchItem(BaseModel):
    unit_id: int
    code: str
    name_vi: str
    unit_type: str
    parent_province_id: Optional[int] = None
    parent_province_name_vi: Optional[str] = None
    lat: float
    lon: float
    elevation_m: Optional[float] = None
    is_island: bool = False
    legacy_name_vi: Optional[str] = None
    legacy_level: Optional[str] = None
    mapping_note: Optional[str] = None


class LocationSearchResponse(BaseModel):
    mode: Literal["post_merger", "pre_merger"]
    query: str
    total: int
    results: List[LocationSearchItem]


class MapMetricValue(BaseModel):
    unit_id: int
    code: str
    name_vi: str
    unit_type: str
    parent_province_id: Optional[int] = None
    is_island: bool = False
    value: Optional[float] = None
    lat: float
    lon: float
    weather_code: Optional[int] = None
    pop_prob: Optional[float] = None
    precipitation_sum: Optional[float] = None
    temperature_2m_min: Optional[float] = None
    temperature_2m_max: Optional[float] = None
    us_aqi_max: Optional[int] = None
    wind_speed_10m_max: Optional[float] = None
    wind_direction_10m_dominant: Optional[int] = None


class MapColorStop(BaseModel):
    threshold: float
    color: str
    label_vi: str


class MapSnapshotResponse(BaseModel):
    metric: Literal[
        "pop_prob",
        "precipitation_sum",
        "temperature_2m_max",
        "us_aqi_max",
        "wind_speed_10m_max",
    ]
    metric_label_vi: str
    unit: str
    model: str
    date: str
    date_offset: int = 0
    available_dates: List[str] = Field(default_factory=list)
    color_stops: List[MapColorStop]
    provinces: List[MapMetricValue]
    wards: List[MapMetricValue] = Field(default_factory=list)


class HourlyPointV2(BaseModel):
    hour_of_day: int
    hour_label: str
    date: str
    weather_code: Optional[int] = None
    precipitation_probability: Optional[int] = None
    precipitation_mm: Optional[float] = None
    rain_mm: Optional[float] = None
    temperature_c: Optional[float] = None
    relative_humidity_pct: Optional[float] = None
    wind_speed_kmh: Optional[float] = None
    us_aqi: Optional[int] = None
    pm2_5: Optional[float] = None
    uv_index: Optional[float] = None


class YesterdayWeatherItem(BaseModel):
    date: str
    data_stage: Literal["archive", "nwp_estimate"]
    weather_code: Optional[int] = None
    precipitation_sum: Optional[float] = None
    temperature_2m_min: Optional[float] = None
    temperature_2m_max: Optional[float] = None
    pop_prob: Optional[float] = None


class ForecastDayItem(BaseModel):
    date: str
    weekday_vi: str
    weather_code: Optional[int] = None
    pop_prob: Optional[float] = None
    precipitation_sum: Optional[float] = None
    rain_p50: Optional[float] = None
    rain_p90: Optional[float] = None
    rain_max: Optional[float] = None
    temperature_2m_min: Optional[float] = None
    temperature_2m_max: Optional[float] = None


class AirQualityToday(BaseModel):
    date: Optional[str] = None
    us_aqi_max: Optional[int] = None
    aqi_category_vi: str
    aqi_color_hex: str
    pm2_5_mean: Optional[float] = None
    pm2_5_max: Optional[float] = None
    pm10_mean: Optional[float] = None
    uv_index_max: Optional[float] = None
    uv_category_vi: str


class TodayHighlights(BaseModel):
    uv_index_max: Optional[float] = None
    uv_category_vi: str
    relative_humidity_2m_mean: Optional[float] = None
    humidity_label_vi: str
    wind_speed_10m_max: Optional[float] = None
    wind_gusts_10m_max: Optional[float] = None
    wind_direction_10m_dominant: Optional[int] = None
    wind_direction_cardinal_vi: str
    apparent_temperature_max: Optional[float] = None
    precipitation_hours: Optional[float] = None


class ForecastV2Response(BaseModel):
    unit: LocationSearchItem
    model: Literal["ecmwf_ifs", "gfs_seamless"]
    yesterday: Optional[YesterdayWeatherItem] = None
    today_hourly: List[HourlyPointV2] = Field(default_factory=list)
    daily_7d: List[ForecastDayItem]
    air_quality_today: AirQualityToday
    today_highlights: TodayHighlights


class ObservationDayItem(BaseModel):
    date: str
    data_stage: Optional[Literal["archive", "nwp_estimate"]] = None
    weather_code: Optional[int] = None
    precipitation_sum: Optional[float] = None
    rain_sum: Optional[float] = None
    precipitation_hours: Optional[float] = None
    temperature_2m_max: Optional[float] = None
    temperature_2m_min: Optional[float] = None
    apparent_temperature_max: Optional[float] = None
    relative_humidity_2m_mean: Optional[float] = None
    wind_speed_10m_max: Optional[float] = None
    wind_gusts_10m_max: Optional[float] = None
    wind_direction_10m_dominant: Optional[int] = None
    us_aqi_max: Optional[int] = None
    pm2_5_mean: Optional[float] = None
    pm10_mean: Optional[float] = None
    uv_index_max: Optional[float] = None


class ObservationPeriodSummary(BaseModel):
    days_count: int
    total_precip_mm: float
    rain_days_ge_1mm: int
    max_daily_rain_mm: Optional[float] = None
    max_daily_rain_date: Optional[str] = None
    max_temp_c: Optional[float] = None
    min_temp_c: Optional[float] = None
    avg_aqi: Optional[float] = None
    max_aqi: Optional[int] = None
    max_uv: Optional[float] = None
    max_wind_kmh: Optional[float] = None


class ObservationPointSeries(BaseModel):
    location: LocationSearchItem
    rows: List[ObservationDayItem]
    summary: ObservationPeriodSummary


class ObservationsV2Response(BaseModel):
    start_date: str
    end_date: str
    metrics: List[str]
    series: List[ObservationPointSeries]


class HourlyObservationSummary(BaseModel):
    hours_count: int
    total_precip_mm: float
    rain_hours_count: int
    max_hourly_rain_mm: Optional[float] = None
    max_hourly_rain_label: Optional[str] = None
    max_pop_pct: Optional[int] = None
    min_temp_c: Optional[float] = None
    max_temp_c: Optional[float] = None
    avg_aqi: Optional[float] = None
    max_aqi: Optional[int] = None
    max_uv: Optional[float] = None
    max_wind_kmh: Optional[float] = None


class HourlyObservationPointSeries(BaseModel):
    location: LocationSearchItem
    rows: List[HourlyPointV2]
    summary: HourlyObservationSummary


class HourlyObservationsV2Response(BaseModel):
    date: str
    series: List[HourlyObservationPointSeries]
