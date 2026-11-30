export type SearchMode = "post_merger" | "pre_merger";
export type ForecastModelId = "ecmwf_ifs" | "gfs_seamless";
export type MapOverlayMetric =
  | "pop_prob"
  | "precipitation_sum"
  | "temperature_2m_max"
  | "us_aqi_max"
  | "wind_speed_10m_max";

export interface HealthV2Response {
  status: string;
  integrity_check: string;
  admin_units_count: number;
  provinces_and_islands_count: number;
  wards_count: number;
  aliases_count: number;
  history_start_date: string | null;
  history_end_date: string | null;
  forecast_start_date: string | null;
  forecast_end_date: string | null;
  aq_start_date: string | null;
  aq_end_date: string | null;
}

export interface LocationSearchItem {
  unit_id: number;
  code: string;
  name_vi: string;
  unit_type: string;
  parent_province_id: number | null;
  parent_province_name_vi: string | null;
  lat: number;
  lon: number;
  elevation_m: number | null;
  is_island: boolean;
  legacy_name_vi: string | null;
  legacy_level: string | null;
  mapping_note: string | null;
}

export interface LocationSearchResponse {
  mode: SearchMode;
  query: string;
  total: number;
  results: LocationSearchItem[];
}

export interface MapMetricValue {
  unit_id: number;
  code: string;
  name_vi: string;
  unit_type: string;
  parent_province_id: number | null;
  is_island: boolean;
  value: number | null;
  lat: number;
  lon: number;
  weather_code: number | null;
  pop_prob: number | null;
  precipitation_sum: number | null;
  temperature_2m_min: number | null;
  temperature_2m_max: number | null;
  us_aqi_max: number | null;
  wind_speed_10m_max: number | null;
  wind_direction_10m_dominant: number | null;
}

export interface MapColorStop {
  threshold: number;
  color: string;
  label_vi: string;
}

export interface MapSnapshotResponse {
  metric: MapOverlayMetric;
  metric_label_vi: string;
  unit: string;
  model: string;
  date: string;
  date_offset: number;
  available_dates: string[];
  color_stops: MapColorStop[];
  provinces: MapMetricValue[];
  wards: MapMetricValue[];
}

export interface HourlyPointV2 {
  hour_of_day: number;
  hour_label: string;
  date: string;
  weather_code: number | null;
  precipitation_probability: number | null;
  precipitation_mm: number | null;
  rain_mm: number | null;
  temperature_c: number | null;
  relative_humidity_pct: number | null;
  wind_speed_kmh: number | null;
  us_aqi: number | null;
  pm2_5: number | null;
  uv_index: number | null;
}

export interface YesterdayWeatherItem {
  date: string;
  data_stage: "archive" | "nwp_estimate";
  weather_code: number | null;
  precipitation_sum: number | null;
  temperature_2m_min: number | null;
  temperature_2m_max: number | null;
  pop_prob: number | null;
}

export interface ForecastDayItem {
  date: string;
  weekday_vi: string;
  weather_code: number | null;
  pop_prob: number | null;
  precipitation_sum: number | null;
  rain_p50: number | null;
  rain_p90: number | null;
  rain_max: number | null;
  temperature_2m_min: number | null;
  temperature_2m_max: number | null;
}

export interface AirQualityToday {
  date: string | null;
  us_aqi_max: number | null;
  aqi_category_vi: string;
  aqi_color_hex: string;
  pm2_5_mean: number | null;
  pm2_5_max: number | null;
  pm10_mean: number | null;
  uv_index_max: number | null;
  uv_category_vi: string;
}

export interface TodayHighlights {
  uv_index_max: number | null;
  uv_category_vi: string;
  relative_humidity_2m_mean: number | null;
  humidity_label_vi: string;
  wind_speed_10m_max: number | null;
  wind_gusts_10m_max: number | null;
  wind_direction_10m_dominant: number | null;
  wind_direction_cardinal_vi: string;
  apparent_temperature_max: number | null;
  precipitation_hours: number | null;
}

export interface ForecastV2Response {
  unit: LocationSearchItem;
  model: ForecastModelId;
  yesterday: YesterdayWeatherItem | null;
  today_hourly: HourlyPointV2[];
  daily_7d: ForecastDayItem[];
  air_quality_today: AirQualityToday;
  today_highlights: TodayHighlights;
}

export interface ObservationDayItem {
  date: string;
  data_stage: "archive" | "nwp_estimate" | null;
  weather_code: number | null;
  precipitation_sum: number | null;
  rain_sum: number | null;
  precipitation_hours: number | null;
  temperature_2m_max: number | null;
  temperature_2m_min: number | null;
  apparent_temperature_max: number | null;
  relative_humidity_2m_mean: number | null;
  wind_speed_10m_max: number | null;
  wind_gusts_10m_max: number | null;
  wind_direction_10m_dominant: number | null;
  us_aqi_max: number | null;
  pm2_5_mean: number | null;
  pm10_mean: number | null;
  uv_index_max: number | null;
}

export interface ObservationPeriodSummary {
  days_count: number;
  total_precip_mm: number;
  rain_days_ge_1mm: number;
  max_daily_rain_mm: number | null;
  max_daily_rain_date: string | null;
  max_temp_c: number | null;
  min_temp_c: number | null;
  avg_aqi?: number | null;
  max_aqi: number | null;
  max_uv: number | null;
  max_wind_kmh?: number | null;
}

export interface ObservationPointSeries {
  location: LocationSearchItem;
  rows: ObservationDayItem[];
  summary: ObservationPeriodSummary;
}

export interface ObservationsV2Response {
  start_date: string;
  end_date: string;
  metrics: string[];
  series: ObservationPointSeries[];
}

export interface HourlyObservationSummary {
  hours_count: number;
  total_precip_mm: number;
  rain_hours_count: number;
  max_hourly_rain_mm: number | null;
  max_hourly_rain_label: string | null;
  max_pop_pct: number | null;
  min_temp_c: number | null;
  max_temp_c: number | null;
  avg_aqi: number | null;
  max_aqi: number | null;
  max_uv: number | null;
  max_wind_kmh: number | null;
}

export interface HourlyObservationPointSeries {
  location: LocationSearchItem;
  rows: HourlyPointV2[];
  summary: HourlyObservationSummary;
}

export interface HourlyObservationsV2Response {
  date: string;
  series: HourlyObservationPointSeries[];
}
