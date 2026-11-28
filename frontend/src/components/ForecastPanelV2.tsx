import React from "react";
import { VI } from "../i18n/vi";
import type { ForecastModelId, ForecastV2Response } from "../types/v2";
import {
  describeWmoCode,
  formatFullDateVi,
  formatNum,
  formatShortDateVi,
  unitTypeLabelVi,
} from "../utils/wmoVi";
import { WeatherIconVi } from "./WeatherIconVi";

interface ForecastPanelV2Props {
  forecast: ForecastV2Response | null;
  model: ForecastModelId;
  onModelChange: (model: ForecastModelId) => void;
  loading: boolean;
  error: string | null;
}

export const ForecastPanelV2: React.FC<ForecastPanelV2Props> = ({
  forecast,
  model,
  onModelChange,
  loading,
  error,
}) => {
  if (error) {
    return (
      <section className="v2-card v2-forecast-panel">
        <div className="v2-error-banner">
          {VI.forecast.errorPrefix}: {error}
        </div>
      </section>
    );
  }

  if (loading && !forecast) {
    return (
      <section className="v2-card v2-forecast-panel">
        <p className="v2-muted">{VI.forecast.loading}</p>
      </section>
    );
  }

  if (!forecast) {
    return null;
  }

  const { unit, yesterday, daily_7d, air_quality_today, today_highlights } = forecast;
  const allTemps = daily_7d.flatMap((d) => [d.temperature_2m_min, d.temperature_2m_max]).filter(
    (v): v is number => v !== null && v !== undefined
  );
  const weekTempMin = allTemps.length > 0 ? Math.min(...allTemps) : 15;
  const weekTempMax = allTemps.length > 0 ? Math.max(...allTemps) : 38;
  const tempSpan = Math.max(1, weekTempMax - weekTempMin);

  const aqiVal = air_quality_today.us_aqi_max ?? 0;
  const aqiPercent = Math.max(0, Math.min(100, (aqiVal / 300) * 100));
  const windDeg = today_highlights.wind_direction_10m_dominant ?? 0;

  return (
    <section className="v2-card v2-forecast-panel" aria-label={VI.forecast.title}>
      <header className="v2-forecast-header">
        <div>
          <div className="v2-unit-title-row">
            <h2>{unit.name_vi}</h2>
            <span className={`v2-badge ${unit.is_island ? "v2-badge-island" : "v2-badge-unit"}`}>
              {unitTypeLabelVi(unit.unit_type)}
            </span>
          </div>
          <p className="v2-unit-meta">
            {unit.parent_province_name_vi ? `Thuộc ${unit.parent_province_name_vi} • ` : ""}
            Tọa độ {unit.lat.toFixed(2)}°B, {unit.lon.toFixed(2)}°Đ
            {unit.elevation_m !== null && unit.elevation_m !== undefined
              ? ` • ${VI.forecast.elevationLabel}: ${Math.round(unit.elevation_m)} m`
              : ""}
          </p>
          {unit.legacy_name_vi && (
            <p className="v2-legacy-note">
              Tra cứu từ địa chỉ cũ: <strong>{unit.legacy_name_vi}</strong>{" "}
              {unit.mapping_note ? `(${unit.mapping_note})` : ""}
            </p>
          )}
        </div>

        <div className="v2-model-toggle" role="group" aria-label="Chọn mô hình dự báo">
          <button
            type="button"
            className={`v2-model-btn ${model === "ecmwf_ifs" ? "is-active" : ""}`}
            onClick={() => onModelChange("ecmwf_ifs")}
          >
            {VI.forecast.modelEcmwf}
          </button>
          <button
            type="button"
            className={`v2-model-btn ${model === "gfs_seamless" ? "is-active" : ""}`}
            onClick={() => onModelChange("gfs_seamless")}
          >
            {VI.forecast.modelGfs}
          </button>
        </div>
      </header>

      {yesterday && (
        <div className="v2-yesterday-strip">
          <div className="v2-yesterday-left">
            <WeatherIconVi code={yesterday.weather_code} size={28} />
            <div>
              <div className="v2-yesterday-title">
                {VI.forecast.yesterday} ({formatFullDateVi(yesterday.date)})
              </div>
              <div className="v2-yesterday-sub">
                {describeWmoCode(yesterday.weather_code).labelVi} •{" "}
                {yesterday.data_stage === "archive"
                  ? VI.forecast.stageArchive
                  : VI.forecast.stageEstimate}
              </div>
            </div>
          </div>
          <div className="v2-yesterday-metrics">
            <span className="v2-pill-rain">
              Mưa {formatNum(yesterday.precipitation_sum, 1)} mm
            </span>
            <span className="v2-temp-pair">
              {formatNum(yesterday.temperature_2m_min, 0)}° –{" "}
              {formatNum(yesterday.temperature_2m_max, 0)}°C
            </span>
          </div>
        </div>
      )}

      <div className="v2-section-block">
        <div className="v2-block-head">
          <h3>{VI.forecast.next7Days}</h3>
          <span className="v2-muted-small">Xác suất mưa • Lượng mưa • Biên độ nhiệt</span>
        </div>
        <div className="v2-daily-list">
          {daily_7d.map((day, index) => {
            const low = day.temperature_2m_min ?? weekTempMin;
            const high = day.temperature_2m_max ?? weekTempMax;
            const leftPct = ((low - weekTempMin) / tempSpan) * 100;
            const widthPct = Math.max(8, ((high - low) / tempSpan) * 100);
            const popPct = Math.round(day.pop_prob ?? 0);
            const hasSpread =
              day.rain_p50 !== null &&
              day.rain_p50 !== undefined &&
              day.rain_p90 !== null &&
              day.rain_p90 !== undefined &&
              day.rain_p90 > 0;

            return (
              <div
                key={day.date}
                className={`v2-daily-row ${index === 0 ? "is-today" : ""}`}
              >
                <div className="v2-day-col-date">
                  <span className="v2-day-name">{index === 0 ? "Hôm nay" : day.weekday_vi}</span>
                  <span className="v2-day-sub">{formatShortDateVi(day.date)}</span>
                </div>

                <div className="v2-day-col-wx">
                  <WeatherIconVi code={day.weather_code} size={22} />
                  <span className="v2-wx-label">{describeWmoCode(day.weather_code).labelVi}</span>
                </div>

                <div className="v2-day-col-rain">
                  <span className={`v2-pop-pill ${popPct >= 60 ? "is-high" : ""}`}>
                    {popPct}%
                  </span>
                  <div className="v2-rain-amount-col">
                    <strong>{formatNum(day.precipitation_sum, 1)} mm</strong>
                    {hasSpread && (
                      <span className="v2-rain-spread" title={VI.forecast.rainSpreadPrefix}>
                        {formatNum(day.rain_p50, 1)}–{formatNum(day.rain_p90, 1)} mm
                      </span>
                    )}
                  </div>
                </div>

                <div className="v2-day-col-temp">
                  <span className="v2-temp-low">{formatNum(day.temperature_2m_min, 0)}°</span>
                  <div className="v2-temp-track" aria-hidden="true">
                    <div
                      className="v2-temp-fill"
                      style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                    />
                  </div>
                  <span className="v2-temp-high">{formatNum(day.temperature_2m_max, 0)}°</span>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <div className="v2-section-block v2-aqi-card">
        <div className="v2-block-head">
          <h3>{VI.forecast.aqiTitle}</h3>
          <span
            className="v2-aqi-badge"
            style={{ backgroundColor: air_quality_today.aqi_color_hex }}
          >
            AQI {air_quality_today.us_aqi_max ?? "--"} • {air_quality_today.aqi_category_vi}
          </span>
        </div>

        <div className="v2-aqi-bar-wrap">
          <div className="v2-aqi-bar" />
          <div className="v2-aqi-marker" style={{ left: `${aqiPercent}%` }} />
        </div>

        <div className="v2-aqi-stats">
          <div>
            <span>PM2.5 trung bình</span>
            <strong>{formatNum(air_quality_today.pm2_5_mean, 1)} µg/m³</strong>
          </div>
          <div>
            <span>PM2.5 đỉnh ngày</span>
            <strong>{formatNum(air_quality_today.pm2_5_max, 1)} µg/m³</strong>
          </div>
          <div>
            <span>PM10 trung bình</span>
            <strong>{formatNum(air_quality_today.pm10_mean, 1)} µg/m³</strong>
          </div>
          <div>
            <span>{VI.forecast.uvLabel}</span>
            <strong>
              {formatNum(air_quality_today.uv_index_max, 1)} ({air_quality_today.uv_category_vi})
            </strong>
          </div>
        </div>
      </div>

      <div className="v2-section-block">
        <div className="v2-block-head">
          <h3>{VI.forecast.highlightsTitle}</h3>
        </div>
        <div className="v2-highlights-grid">
          <div className="v2-hl-tile">
            <span className="v2-hl-label">{VI.forecast.uvLabel}</span>
            <strong className="v2-hl-value">{formatNum(today_highlights.uv_index_max, 1)}</strong>
            <span className="v2-hl-sub">{today_highlights.uv_category_vi}</span>
          </div>

          <div className="v2-hl-tile">
            <span className="v2-hl-label">{VI.forecast.humidityLabel}</span>
            <strong className="v2-hl-value">
              {formatNum(today_highlights.relative_humidity_2m_mean, 0)}%
            </strong>
            <span className="v2-hl-sub">{today_highlights.humidity_label_vi}</span>
          </div>

          <div className="v2-hl-tile">
            <span className="v2-hl-label">{VI.forecast.windLabel}</span>
            <div className="v2-wind-row">
              <strong className="v2-hl-value">
                {formatNum(today_highlights.wind_speed_10m_max, 1)} km/h
              </strong>
              <span
                className="v2-wind-arrow"
                title={`Hướng ${today_highlights.wind_direction_cardinal_vi} (${windDeg}°)`}
                style={{ transform: `rotate(${(windDeg + 180) % 360}deg)` }}
                aria-hidden="true"
              >
                ↑
              </span>
            </div>
            <span className="v2-hl-sub">
              Hướng {today_highlights.wind_direction_cardinal_vi} ({windDeg}°) •{" "}
              {VI.forecast.gustLabel}: {formatNum(today_highlights.wind_gusts_10m_max, 1)} km/h
            </span>
          </div>

          <div className="v2-hl-tile">
            <span className="v2-hl-label">{VI.forecast.apparentTempLabel}</span>
            <strong className="v2-hl-value">
              {formatNum(today_highlights.apparent_temperature_max, 1)}°C
            </strong>
            <span className="v2-hl-sub">
              {VI.forecast.rainHoursLabel}: {formatNum(today_highlights.precipitation_hours, 1)}{" "}
              {VI.forecast.hoursUnit}
            </span>
          </div>
        </div>
      </div>
    </section>
  );
};
