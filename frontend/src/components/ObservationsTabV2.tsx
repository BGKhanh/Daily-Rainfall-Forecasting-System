import React, { useEffect, useMemo, useState } from "react";
import { fetchObservationsV2, searchLocationsV2 } from "../api/v2Client";
import { VI } from "../i18n/vi";
import type {
  LocationSearchItem,
  ObservationDayItem,
  ObservationsV2Response,
  SearchMode,
} from "../types/v2";
import { formatFullDateVi, formatNum, formatShortDateVi } from "../utils/wmoVi";

interface ObservationsTabV2Props {
  initialUnit: LocationSearchItem | null;
  defaultEndDate: string | null;
}

const SERIES_COLORS = ["#0b5cad", "#d97706", "#0f766e"];

type RangePreset = "30d" | "90d" | "1y" | "5y";

function subtractDays(isoDate: string, days: number): string {
  const dt = new Date(`${isoDate}T00:00:00Z`);
  if (Number.isNaN(dt.getTime())) return isoDate;
  dt.setUTCDate(dt.getUTCDate() - days);
  return dt.toISOString().slice(0, 10);
}

interface MultiSeriesChartProps {
  title: string;
  seriesList: Array<{
    name: string;
    color: string;
    points: Array<{ date: string; value: number | null | undefined }>;
  }>;
  unit: string;
  barMode?: boolean;
  secondaryNote?: string;
}

const MultiSeriesSvgChart: React.FC<MultiSeriesChartProps> = ({
  title,
  seriesList,
  unit,
  barMode = false,
  secondaryNote,
}) => {
  const width = 760;
  const height = 210;
  const pad = { top: 18, right: 16, bottom: 28, left: 46 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const dates = useMemo(() => {
    const uniq = new Set<string>();
    for (const s of seriesList) {
      for (const p of s.points) {
        uniq.add(p.date);
      }
    }
    return Array.from(uniq).sort();
  }, [seriesList]);

  const dateToIndex = useMemo(() => {
    const map = new Map<string, number>();
    dates.forEach((d, idx) => map.set(d, idx));
    return map;
  }, [dates]);

  const allValues = seriesList.flatMap((s) =>
    s.points.map((p) => p.value).filter((v): v is number => v !== null && v !== undefined)
  );
  const rawMin = allValues.length > 0 ? Math.min(...allValues) : 0;
  const rawMax = allValues.length > 0 ? Math.max(...allValues) : 10;
  const minY = barMode ? 0 : Math.floor(rawMin);
  const maxY = Math.max(minY + 1, Math.ceil(rawMax * 1.1));

  const xPos = (idx: number, len: number) => {
    if (len <= 1) return pad.left + plotW / 2;
    return pad.left + (idx / (len - 1)) * plotW;
  };
  const yPos = (val: number) => {
    return pad.top + plotH - ((val - minY) / (maxY - minY)) * plotH;
  };

  const ticksY = [minY, minY + (maxY - minY) / 2, maxY];
  const labelIndices =
    dates.length > 0
      ? [0, Math.floor((dates.length - 1) / 2), dates.length - 1].filter(
          (v, i, arr) => arr.indexOf(v) === i
        )
      : [];

  return (
    <div className="v2-chart-card">
      <div className="v2-chart-head">
        <h4>{title}</h4>
        <div className="v2-chart-legend">
          {secondaryNote && <span className="v2-muted-small">{secondaryNote}</span>}
          {seriesList.map((s) => (
            <span key={s.name} className="v2-chart-legend-item">
              <i style={{ backgroundColor: s.color }} />
              {s.name}
            </span>
          ))}
        </div>
      </div>

      {dates.length === 0 || allValues.length === 0 ? (
        <div className="v2-chart-empty">Chưa có dữ liệu trong khoảng thời gian đã chọn.</div>
      ) : (
        <svg viewBox={`0 0 ${width} ${height}`} className="v2-svg-chart" role="img" aria-label={title}>
          {ticksY.map((t, i) => {
            const y = yPos(t);
            return (
              <g key={i}>
                <line
                  x1={pad.left}
                  y1={y}
                  x2={width - pad.right}
                  y2={y}
                  stroke="#e2e8f0"
                  strokeDasharray="3 3"
                />
                <text x={pad.left - 8} y={y + 4} textAnchor="end" fontSize="11" fill="#64748b">
                  {t.toFixed(unit === "mm" || unit === "°C" ? 0 : 0)}
                </text>
              </g>
            );
          })}

          {labelIndices.map((idx) => (
            <text
              key={dates[idx]}
              x={xPos(idx, dates.length)}
              y={height - 6}
              textAnchor="middle"
              fontSize="11"
              fill="#64748b"
            >
              {formatShortDateVi(dates[idx])}
            </text>
          ))}

          {barMode && seriesList.length === 1
            ? seriesList[0].points.map((pt) => {
                if (pt.value === null || pt.value === undefined) return null;
                const dIdx = dateToIndex.get(pt.date);
                if (dIdx === undefined) return null;
                const barW = Math.max(2, plotW / Math.max(12, dates.length * 1.35));
                const x = xPos(dIdx, dates.length) - barW / 2;
                const y = yPos(pt.value);
                const h = Math.max(0, pad.top + plotH - y);
                return (
                  <rect
                    key={pt.date}
                    x={x}
                    y={y}
                    width={barW}
                    height={h}
                    rx="1.5"
                    fill={seriesList[0].color}
                    fillOpacity="0.82"
                  />
                );
              })
            : seriesList.map((series) => {
                const segs: string[] = [];
                const sortedPoints = [...series.points].sort((a, b) => a.date.localeCompare(b.date));
                sortedPoints.forEach((pt) => {
                  if (pt.value === null || pt.value === undefined) return;
                  const dIdx = dateToIndex.get(pt.date);
                  if (dIdx === undefined) return;
                  const cmd = segs.length === 0 ? "M" : "L";
                  segs.push(`${cmd}${xPos(dIdx, dates.length).toFixed(1)},${yPos(pt.value).toFixed(1)}`);
                });
                if (segs.length === 0) return null;
                return (
                  <path
                    key={series.name}
                    d={segs.join(" ")}
                    fill="none"
                    stroke={series.color}
                    strokeWidth="2.1"
                    strokeLinejoin="round"
                    strokeLinecap="round"
                  />
                );
              })}
        </svg>
      )}
    </div>
  );
};

export const ObservationsTabV2: React.FC<ObservationsTabV2Props> = ({
  initialUnit,
  defaultEndDate,
}) => {
  const safeEnd = defaultEndDate || "2026-11-18";
  const [selectedChips, setSelectedChips] = useState<LocationSearchItem[]>(
    initialUnit ? [initialUnit] : []
  );
  const [chipQuery, setChipQuery] = useState<string>("");
  const [searchMode, setSearchMode] = useState<SearchMode>("post_merger");
  const [chipSuggestions, setChipSuggestions] = useState<LocationSearchItem[]>([]);
  const [preset, setPreset] = useState<RangePreset>("30d");
  const [startDate, setStartDate] = useState<string>(() => subtractDays(safeEnd, 29));
  const [endDate, setEndDate] = useState<string>(safeEnd);
  const [data, setData] = useState<ObservationsV2Response | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (initialUnit && selectedChips.length === 0) {
      setSelectedChips([initialUnit]);
    }
  }, [initialUnit, selectedChips.length]);

  useEffect(() => {
    if (!defaultEndDate) return;
    setEndDate(defaultEndDate);
    if (preset === "30d") setStartDate(subtractDays(defaultEndDate, 29));
  }, [defaultEndDate]);

  useEffect(() => {
    const trimmed = chipQuery.trim();
    if (!trimmed) {
      setChipSuggestions([]);
      return;
    }
    const ctrl = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const res = await searchLocationsV2(trimmed, searchMode, 8, ctrl.signal);
        setChipSuggestions(
          res.results.filter((r) => !selectedChips.some((c) => c.unit_id === r.unit_id))
        );
      } catch {
        setChipSuggestions([]);
      }
    }, 180);
    return () => {
      window.clearTimeout(timer);
      ctrl.abort();
    };
  }, [chipQuery, searchMode, selectedChips]);

  useEffect(() => {
    if (selectedChips.length === 0 || !startDate || !endDate) return;
    const ctrl = new AbortController();
    setLoading(true);
    setError(null);
    fetchObservationsV2(
      selectedChips.map((c) => c.unit_id),
      startDate,
      endDate,
      ["rain", "temp", "humidity", "wind", "aq", "uv"],
      ctrl.signal
    )
      .then((res) => setData(res))
      .catch((err) => {
        if ((err as Error).name !== "AbortError") {
          setError((err as Error).message);
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoading(false);
      });
    return () => ctrl.abort();
  }, [selectedChips, startDate, endDate]);

  const applyPreset = (nextPreset: RangePreset) => {
    setPreset(nextPreset);
    const anchor = defaultEndDate || endDate;
    setEndDate(anchor);
    if (nextPreset === "30d") setStartDate(subtractDays(anchor, 29));
    if (nextPreset === "90d") setStartDate(subtractDays(anchor, 89));
    if (nextPreset === "1y") setStartDate(subtractDays(anchor, 364));
    if (nextPreset === "5y") setStartDate(subtractDays(anchor, 1825));
  };

  const downsample = <T,>(rows: T[], maxPoints = 180): T[] => {
    if (rows.length <= maxPoints) return rows;
    const step = Math.ceil(rows.length / maxPoints);
    return rows.filter((_, idx) => idx % step === 0 || idx === rows.length - 1);
  };

  const rainSeries = useMemo(() => {
    if (!data) return [];
    return data.series.map((s, idx) => ({
      name: s.location.name_vi,
      color: SERIES_COLORS[idx % SERIES_COLORS.length],
      points: downsample(s.rows).map((r: ObservationDayItem) => ({
        date: r.date,
        value: r.precipitation_sum,
      })),
    }));
  }, [data]);

  const tempHumiditySeries = useMemo(() => {
    if (!data) return [];
    const list: Array<{
      name: string;
      color: string;
      points: Array<{ date: string; value: number | null | undefined }>;
    }> = [];
    data.series.forEach((s, idx) => {
      const sampled = downsample(s.rows);
      list.push({
        name: `${s.location.name_vi} (T° max)`,
        color: SERIES_COLORS[idx % SERIES_COLORS.length],
        points: sampled.map((r) => ({ date: r.date, value: r.temperature_2m_max })),
      });
      if (data.series.length === 1) {
        list.push({
          name: `${s.location.name_vi} (Độ ẩm %)`,
          color: "#6366f1",
          points: sampled.map((r) => ({ date: r.date, value: r.relative_humidity_2m_mean })),
        });
      }
    });
    return list;
  }, [data]);

  const aqiUvSeries = useMemo(() => {
    if (!data) return [];
    const list: Array<{
      name: string;
      color: string;
      points: Array<{ date: string; value: number | null | undefined }>;
    }> = [];
    data.series.forEach((s, idx) => {
      const sampled = downsample(s.rows);
      list.push({
        name: `${s.location.name_vi} (AQI)`,
        color: SERIES_COLORS[idx % SERIES_COLORS.length],
        points: sampled.map((r) => ({ date: r.date, value: r.us_aqi_max })),
      });
      if (data.series.length === 1) {
        list.push({
          name: `${s.location.name_vi} (UV × 10)`,
          color: "#eab308",
          points: sampled.map((r) => ({
            date: r.date,
            value:
              r.uv_index_max !== null && r.uv_index_max !== undefined
                ? Number((r.uv_index_max * 10).toFixed(1))
                : null,
          })),
        });
      }
    });
    return list;
  }, [data]);

  return (
    <div className="v2-observations-page">
      <section className="v2-card">
        <header className="v2-page-head">
          <div>
            <h2>{VI.observations.title}</h2>
            <p className="v2-muted">{VI.observations.subtitle}</p>
          </div>
        </header>

        <div className="v2-obs-controls">
          <div className="v2-obs-chips-area">
            <div className="v2-search-top">
              <span className="v2-section-kicker">{VI.observations.locationsLabel}</span>
              <div className="v2-mode-switch" role="group" aria-label="Chế độ tìm kiếm so sánh">
                <button
                  type="button"
                  className={`v2-mode-btn ${searchMode === "post_merger" ? "is-active" : ""}`}
                  onClick={() => setSearchMode("post_merger")}
                >
                  {VI.search.modeNew}
                </button>
                <button
                  type="button"
                  className={`v2-mode-btn ${searchMode === "pre_merger" ? "is-active" : ""}`}
                  onClick={() => setSearchMode("pre_merger")}
                >
                  {VI.search.modeOld}
                </button>
              </div>
            </div>
            <div className="v2-chip-row">
              {selectedChips.map((chip, idx) => (
                <span
                  key={chip.unit_id}
                  className="v2-location-chip"
                  style={{ borderColor: SERIES_COLORS[idx % SERIES_COLORS.length] }}
                >
                  <i
                    className="v2-chip-dot"
                    style={{ backgroundColor: SERIES_COLORS[idx % SERIES_COLORS.length] }}
                  />
                  {chip.name_vi}
                  {selectedChips.length > 1 && (
                    <button
                      type="button"
                      className="v2-chip-remove"
                      aria-label={`Xóa ${chip.name_vi}`}
                      onClick={() =>
                        setSelectedChips((prev) => prev.filter((c) => c.unit_id !== chip.unit_id))
                      }
                    >
                      ×
                    </button>
                  )}
                </span>
              ))}
            </div>

            {selectedChips.length < 3 && (
              <div className="v2-obs-add-wrap">
                <input
                  type="search"
                  className="v2-search-input"
                  value={chipQuery}
                  onChange={(e) => setChipQuery(e.target.value)}
                  placeholder={
                    searchMode === "post_merger"
                      ? VI.observations.addPlaceholder
                      : VI.search.placeholderOld
                  }
                  aria-label={VI.observations.addPlaceholder}
                />
                {chipSuggestions.length > 0 && (
                  <div className="v2-search-dropdown">
                    {chipSuggestions.map((item, idx) => (
                      <button
                        key={`${item.unit_id}-${item.legacy_name_vi ?? "cur"}-${idx}`}
                        type="button"
                        className="v2-search-option"
                        onClick={() => {
                          setSelectedChips((prev) =>
                            prev.length >= 3 || prev.some((c) => c.unit_id === item.unit_id)
                              ? prev
                              : [...prev, item]
                          );
                          setChipQuery("");
                          setChipSuggestions([]);
                        }}
                      >
                        <div className="v2-search-opt-main">
                          <span className="v2-search-opt-name">
                            {item.legacy_name_vi ? (
                              <>
                                <strong>{item.legacy_name_vi}</strong>
                                <span className="v2-arrow-sep"> → </span>
                                <span>{item.name_vi}</span>
                              </>
                            ) : (
                              item.name_vi
                            )}
                          </span>
                          {item.parent_province_name_vi && (
                            <span className="v2-muted-small">{item.parent_province_name_vi}</span>
                          )}
                        </div>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          <div className="v2-obs-dates-area">
            <div className="v2-quick-ranges">
              {(
                [
                  ["30d", VI.observations.quickRanges.d30],
                  ["90d", VI.observations.quickRanges.d90],
                  ["1y", VI.observations.quickRanges.y1],
                  ["5y", VI.observations.quickRanges.y5],
                ] as Array<[RangePreset, string]>
              ).map(([id, label]) => (
                <button
                  key={id}
                  type="button"
                  className={`v2-preset-chip ${preset === id ? "is-active" : ""}`}
                  onClick={() => applyPreset(id)}
                >
                  {label}
                </button>
              ))}
            </div>

            <div className="v2-date-inputs">
              <label>
                <span>{VI.observations.fromDate}</span>
                <input
                  type="date"
                  value={startDate}
                  max={endDate}
                  onChange={(e) => setStartDate(e.target.value)}
                />
              </label>
              <label>
                <span>{VI.observations.toDate}</span>
                <input
                  type="date"
                  value={endDate}
                  min={startDate}
                  onChange={(e) => setEndDate(e.target.value)}
                />
              </label>
            </div>
          </div>
        </div>
      </section>

      {error && <div className="v2-error-banner">{error}</div>}
      {loading && <p className="v2-muted">{VI.observations.loading}</p>}

      {data && (
        <>
          <div className="v2-charts-stack">
            <MultiSeriesSvgChart
              title={VI.observations.charts.rainTitle}
              seriesList={rainSeries}
              unit="mm"
              barMode={data.series.length === 1}
            />
            <MultiSeriesSvgChart
              title={VI.observations.charts.tempHumidityTitle}
              seriesList={tempHumiditySeries}
              unit="°C"
            />
            <MultiSeriesSvgChart
              title={VI.observations.charts.aqUvTitle}
              seriesList={aqiUvSeries}
              unit="AQI"
              secondaryNote="UV nhân 10 khi xem đơn địa điểm"
            />
          </div>

          <section className="v2-card">
            <h3>{VI.observations.summaryTitle}</h3>
            <div className="v2-table-wrap">
              <table className="v2-summary-table">
                <thead>
                  <tr>
                    <th>{VI.observations.columns.location}</th>
                    <th>{VI.observations.columns.days}</th>
                    <th>{VI.observations.columns.totalRain}</th>
                    <th>{VI.observations.columns.rainDays}</th>
                    <th>{VI.observations.columns.maxRain}</th>
                    <th>{VI.observations.columns.tempRange}</th>
                    <th>{VI.observations.columns.maxAqi}</th>
                    <th>{VI.observations.columns.maxUv}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.series.map((s) => (
                    <tr key={s.location.unit_id}>
                      <td>
                        <strong>{s.location.name_vi}</strong>
                      </td>
                      <td>{s.summary.days_count}</td>
                      <td>{formatNum(s.summary.total_precip_mm, 1)}</td>
                      <td>{s.summary.rain_days_ge_1mm}</td>
                      <td>
                        {s.summary.max_daily_rain_mm !== null
                          ? `${formatNum(s.summary.max_daily_rain_mm, 1)} mm (${formatFullDateVi(
                              s.summary.max_daily_rain_date
                            )})`
                          : "--"}
                      </td>
                      <td>
                        {formatNum(s.summary.min_temp_c, 1)}° – {formatNum(s.summary.max_temp_c, 1)}°
                      </td>
                      <td>{s.summary.max_aqi ?? "--"}</td>
                      <td>{formatNum(s.summary.max_uv, 1)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
};
