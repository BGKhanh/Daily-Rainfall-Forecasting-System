import React, { useEffect, useMemo, useState } from "react";
import {
  fetchObservationsHourlyV2,
  fetchObservationsV2,
  searchLocationsV2,
} from "../api/v2Client";
import { VI } from "../i18n/vi";
import type {
  HourlyObservationPointSeries,
  HourlyObservationsV2Response,
  HourlyPointV2,
  LocationSearchItem,
  ObservationDayItem,
  ObservationPointSeries,
  ObservationsV2Response,
  SearchMode,
} from "../types/v2";
import { formatFullDateVi, formatNum, formatShortDateVi } from "../utils/wmoVi";

interface ObservationsTabV2Props {
  initialUnit: LocationSearchItem | null;
  defaultEndDate: string | null;
}

const SERIES_COLORS = ["#2563eb", "#ea580c", "#16a34a"] as const;

type RangePreset = "30d" | "90d" | "1y" | "5y";
type TimeGranularity = "daily" | "hourly";
type DailyTempSubMetric = "tmax" | "humidity";
type DailyAqSubMetric = "aqi" | "pm25" | "pm10" | "uv";
type HourlyRainSubMetric = "precip" | "pop";
type HourlyTempSubMetric = "temp" | "humidity";
type HourlyAqSubMetric = "aqi" | "pm25" | "uv";

interface ChartPoint {
  xKey: string;
  xLabel: string;
  xFullLabel: string;
  value: number | null | undefined;
}

interface ChartSeries {
  seriesKey: string;
  name: string;
  color: string;
  points: ChartPoint[];
}

function subtractDays(isoDate: string, days: number): string {
  const dt = new Date(`${isoDate}T00:00:00Z`);
  if (Number.isNaN(dt.getTime())) return isoDate;
  dt.setUTCDate(dt.getUTCDate() - days);
  return dt.toISOString().slice(0, 10);
}

function downsample<T>(rows: T[], maxPoints = 180): T[] {
  if (rows.length <= maxPoints) return rows;
  const step = Math.ceil(rows.length / maxPoints);
  return rows.filter((_, idx) => idx % step === 0 || idx === rows.length - 1);
}

function buildUniqueUnitLabels(locations: LocationSearchItem[]): Map<number, string> {
  const counts = new Map<string, number>();
  for (const loc of locations) {
    counts.set(loc.name_vi, (counts.get(loc.name_vi) ?? 0) + 1);
  }
  const labels = new Map<number, string>();
  for (const loc of locations) {
    const isDup = (counts.get(loc.name_vi) ?? 0) > 1;
    labels.set(
      loc.unit_id,
      isDup && loc.parent_province_name_vi
        ? `${loc.name_vi} (${loc.parent_province_name_vi})`
        : loc.name_vi
    );
  }
  return labels;
}

function formatAqiPair(avgAqi: number | null | undefined, maxAqi: number | null | undefined): string {
  const avgTxt = avgAqi !== null && avgAqi !== undefined ? formatNum(avgAqi, 1) : "--";
  const maxTxt = maxAqi !== null && maxAqi !== undefined ? String(maxAqi) : "--";
  if (avgTxt === "--" && maxTxt === "--") return "--";
  return `TB ${avgTxt} / Đỉnh ${maxTxt}`;
}

interface UnitPickerBoxProps {
  placeholder: string;
  ariaLabel: string;
  searchMode: SearchMode;
  onSearchModeChange: (mode: SearchMode) => void;
  excludeUnitIds: number[];
  disabled?: boolean;
  onSelect: (item: LocationSearchItem) => void;
  modeAriaLabel: string;
}

const UnitPickerBox: React.FC<UnitPickerBoxProps> = ({
  placeholder,
  ariaLabel,
  searchMode,
  onSearchModeChange,
  excludeUnitIds,
  disabled = false,
  onSelect,
  modeAriaLabel,
}) => {
  const [query, setQuery] = useState<string>("");
  const [suggestions, setSuggestions] = useState<LocationSearchItem[]>([]);
  const excludeKey = excludeUnitIds.join(",");

  useEffect(() => {
    if (disabled) {
      setSuggestions([]);
      return;
    }
    const trimmed = query.trim();
    if (!trimmed) {
      setSuggestions([]);
      return;
    }
    const excludeSet = new Set(
      excludeKey ? excludeKey.split(",").map((x) => Number(x)).filter(Number.isFinite) : []
    );
    const ctrl = new AbortController();
    const timer = window.setTimeout(async () => {
      try {
        const res = await searchLocationsV2(trimmed, searchMode, 8, ctrl.signal);
        setSuggestions(res.results.filter((r) => !excludeSet.has(r.unit_id)));
      } catch {
        setSuggestions([]);
      }
    }, 160);
    return () => {
      window.clearTimeout(timer);
      ctrl.abort();
    };
  }, [query, searchMode, excludeKey, disabled]);

  return (
    <div className="v2-unit-picker">
      <div className="v2-unit-picker-row">
        <input
          type="search"
          className="v2-search-input"
          value={query}
          disabled={disabled}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={placeholder}
          aria-label={ariaLabel}
        />
        <div className="v2-mode-switch" role="group" aria-label={modeAriaLabel}>
          <button
            type="button"
            className={`v2-mode-btn ${searchMode === "post_merger" ? "is-active" : ""}`}
            onClick={() => onSearchModeChange("post_merger")}
            disabled={disabled}
          >
            {VI.search.modeNew}
          </button>
          <button
            type="button"
            className={`v2-mode-btn ${searchMode === "pre_merger" ? "is-active" : ""}`}
            onClick={() => onSearchModeChange("pre_merger")}
            disabled={disabled}
          >
            {VI.search.modeOld}
          </button>
        </div>
      </div>

      {!disabled && suggestions.length > 0 && (
        <div className="v2-search-dropdown">
          {suggestions.map((item, idx) => (
            <button
              key={`${item.unit_id}-${item.legacy_name_vi ?? "cur"}-${idx}`}
              type="button"
              className="v2-search-option"
              onClick={() => {
                onSelect(item);
                setQuery("");
                setSuggestions([]);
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
  );
};

interface MultiSeriesChartProps {
  title: string;
  seriesList: ChartSeries[];
  unit: string;
  barOrGrouped?: boolean;
  headerControls?: React.ReactNode;
}

const MultiSeriesSvgChart: React.FC<MultiSeriesChartProps> = ({
  title,
  seriesList,
  unit,
  barOrGrouped = false,
  headerControls,
}) => {
  const width = 760;
  const height = 224;
  const pad = { top: 18, right: 16, bottom: 28, left: 46 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  const xAxisItems = useMemo(() => {
    const byKey = new Map<string, { xKey: string; xLabel: string; xFullLabel: string }>();
    for (const s of seriesList) {
      for (const p of s.points) {
        if (!byKey.has(p.xKey)) {
          byKey.set(p.xKey, { xKey: p.xKey, xLabel: p.xLabel, xFullLabel: p.xFullLabel });
        }
      }
    }
    return Array.from(byKey.values()).sort((a, b) => a.xKey.localeCompare(b.xKey));
  }, [seriesList]);

  const keyToIndex = useMemo(() => {
    const map = new Map<string, number>();
    xAxisItems.forEach((item, idx) => map.set(item.xKey, idx));
    return map;
  }, [xAxisItems]);

  const seriesValueByKey = useMemo(() => {
    return seriesList.map((s) => {
      const valMap = new Map<string, number | null | undefined>();
      for (const p of s.points) {
        valMap.set(p.xKey, p.value);
      }
      return valMap;
    });
  }, [seriesList]);

  const allValues = seriesList.flatMap((s) =>
    s.points.map((p) => p.value).filter((v): v is number => v !== null && v !== undefined)
  );
  const rawMin = allValues.length > 0 ? Math.min(...allValues) : 0;
  const rawMax = allValues.length > 0 ? Math.max(...allValues) : 10;
  const useBars = barOrGrouped && xAxisItems.length <= 45;
  const minY = useBars ? 0 : Math.floor(Math.min(0, rawMin) === 0 && rawMin >= 0 ? Math.max(0, rawMin - 2) : rawMin);
  const effectiveMinY = useBars ? 0 : minY;
  const maxY = Math.max(effectiveMinY + 1, Math.ceil(rawMax * 1.1));

  const xPos = (idx: number, len: number) => {
    if (len <= 1) return pad.left + plotW / 2;
    return pad.left + (idx / (len - 1)) * plotW;
  };
  const yPos = (val: number) => {
    return pad.top + plotH - ((val - effectiveMinY) / (maxY - effectiveMinY)) * plotH;
  };

  const ticksY = [effectiveMinY, effectiveMinY + (maxY - effectiveMinY) / 2, maxY];
  const labelIndices = useMemo(() => {
    const len = xAxisItems.length;
    if (len === 0) return [];
    const cand = [
      0,
      Math.floor((len - 1) * 0.25),
      Math.floor((len - 1) * 0.5),
      Math.floor((len - 1) * 0.75),
      len - 1,
    ];
    return cand.filter((v, i, arr) => arr.indexOf(v) === i);
  }, [xAxisItems.length]);

  const activeHoverItem = hoverIdx !== null ? xAxisItems[hoverIdx] : undefined;
  const sliceWidth = xAxisItems.length > 1 ? plotW / Math.max(1, xAxisItems.length - 1) : plotW;

  return (
    <div className="v2-chart-card">
      <div className="v2-chart-head">
        <div className="v2-chart-title-row">
          <h4>{title}</h4>
          {headerControls}
        </div>
        <div className="v2-chart-legend" role="list" aria-label={`Chú giải ${title}`}>
          {seriesList.map((s) => (
            <span key={s.seriesKey} className="v2-chart-legend-item" role="listitem">
              <i style={{ backgroundColor: s.color }} />
              {s.name}
            </span>
          ))}
        </div>
      </div>

      {xAxisItems.length === 0 || allValues.length === 0 ? (
        <div className="v2-chart-empty">Chưa có dữ liệu trong khoảng thời gian đã chọn.</div>
      ) : (
        <div className="v2-chart-body">
          <svg
            viewBox={`0 0 ${width} ${height}`}
            className="v2-svg-chart"
            role="img"
            aria-label={title}
            onMouseLeave={() => setHoverIdx(null)}
          >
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
                    {t.toFixed(0)}
                  </text>
                </g>
              );
            })}

            {labelIndices.map((idx) => (
              <text
                key={xAxisItems[idx].xKey}
                x={xPos(idx, xAxisItems.length)}
                y={height - 6}
                textAnchor="middle"
                fontSize="11"
                fill="#64748b"
              >
                {xAxisItems[idx].xLabel}
              </text>
            ))}

            {useBars
              ? seriesList.map((series, sIdx) => {
                  const groupSlotW = Math.max(
                    3,
                    Math.min(26, (plotW / Math.max(10, xAxisItems.length)) * 0.78)
                  );
                  const singleBarW = Math.max(2, groupSlotW / Math.max(1, seriesList.length) - 1);
                  return series.points.map((pt) => {
                    if (pt.value === null || pt.value === undefined) return null;
                    const dIdx = keyToIndex.get(pt.xKey);
                    if (dIdx === undefined) return null;
                    const cx = xPos(dIdx, xAxisItems.length);
                    const startX = cx - groupSlotW / 2;
                    const x = startX + sIdx * (singleBarW + 1);
                    const y = yPos(pt.value);
                    const h = Math.max(0, pad.top + plotH - y);
                    return (
                      <rect
                        key={`${series.seriesKey}-${pt.xKey}`}
                        x={x}
                        y={y}
                        width={singleBarW}
                        height={h}
                        rx="1.5"
                        fill={series.color}
                        fillOpacity="0.86"
                      />
                    );
                  });
                })
              : seriesList.map((series) => {
                  const segs: string[] = [];
                  const sortedPoints = [...series.points].sort((a, b) => a.xKey.localeCompare(b.xKey));
                  sortedPoints.forEach((pt) => {
                    if (pt.value === null || pt.value === undefined) return;
                    const dIdx = keyToIndex.get(pt.xKey);
                    if (dIdx === undefined) return;
                    const cmd = segs.length === 0 ? "M" : "L";
                    segs.push(`${cmd}${xPos(dIdx, xAxisItems.length).toFixed(1)},${yPos(pt.value).toFixed(1)}`);
                  });
                  if (segs.length === 0) return null;
                  return (
                    <path
                      key={series.seriesKey}
                      d={segs.join(" ")}
                      fill="none"
                      stroke={series.color}
                      strokeWidth="2.2"
                      strokeLinejoin="round"
                      strokeLinecap="round"
                    />
                  );
                })}

            {activeHoverItem && hoverIdx !== null && (
              <g className="v2-chart-guide">
                <line
                  x1={xPos(hoverIdx, xAxisItems.length)}
                  y1={pad.top}
                  x2={xPos(hoverIdx, xAxisItems.length)}
                  y2={pad.top + plotH}
                  stroke="#475569"
                  strokeWidth="1.2"
                  strokeDasharray="3 3"
                />
                {seriesList.map((s, sIdx) => {
                  const v = seriesValueByKey[sIdx].get(activeHoverItem.xKey);
                  if (v === null || v === undefined) return null;
                  return (
                    <circle
                      key={`dot-${s.seriesKey}`}
                      cx={xPos(hoverIdx, xAxisItems.length)}
                      cy={yPos(v)}
                      r="4"
                      fill={s.color}
                      stroke="#ffffff"
                      strokeWidth="1.5"
                    />
                  );
                })}
              </g>
            )}

            {/* Invisible column hit bands for smooth mouse & keyboard inspection across all points */}
            {xAxisItems.map((item, idx) => {
              const cx = xPos(idx, xAxisItems.length);
              const xLeft = Math.max(pad.left, cx - sliceWidth / 2);
              const xRight = Math.min(width - pad.right, cx + sliceWidth / 2);
              return (
                <rect
                  key={`hit-${item.xKey}`}
                  x={xLeft}
                  y={pad.top}
                  width={Math.max(4, xRight - xLeft)}
                  height={plotH}
                  fill="transparent"
                  pointerEvents="all"
                  onMouseEnter={() => setHoverIdx(idx)}
                  onMouseMove={() => setHoverIdx(idx)}
                />
              );
            })}
          </svg>

          {activeHoverItem && hoverIdx !== null && (
            <div className="v2-chart-tooltip" role="status">
              <div className="v2-chart-tip-time">{activeHoverItem.xFullLabel}</div>
              <div className="v2-chart-tip-rows">
                {seriesList.map((s, sIdx) => {
                  const v = seriesValueByKey[sIdx].get(activeHoverItem.xKey);
                  return (
                    <div key={`tip-${s.seriesKey}`} className="v2-chart-tip-row">
                      <span className="v2-chart-tip-name">
                        <i style={{ backgroundColor: s.color }} />
                        {s.name}
                      </span>
                      <strong>
                        {v !== null && v !== undefined
                          ? `${formatNum(v, unit === "AQI" ? 0 : 1)} ${unit}`.trim()
                          : "--"}
                      </strong>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export const ObservationsTabV2: React.FC<ObservationsTabV2Props> = ({
  initialUnit,
  defaultEndDate,
}) => {
  const safeEnd = defaultEndDate || "2026-11-18";

  // Invariant state separation: primaryUnit and up to 2 compareUnits keep exact order [loc1, loc2, loc3]
  const [primaryUnit, setPrimaryUnit] = useState<LocationSearchItem | null>(initialUnit);
  const [compareUnits, setCompareUnits] = useState<LocationSearchItem[]>([]);
  const [showCompare, setShowCompare] = useState<boolean>(false);

  const [primarySearchMode, setPrimarySearchMode] = useState<SearchMode>("post_merger");
  const [compareSearchMode, setCompareSearchMode] = useState<SearchMode>("post_merger");

  const [granularity, setGranularity] = useState<TimeGranularity>("daily");
  const [preset, setPreset] = useState<RangePreset>("30d");
  const [startDate, setStartDate] = useState<string>(() => subtractDays(safeEnd, 29));
  const [endDate, setEndDate] = useState<string>(safeEnd);

  const [dailyData, setDailyData] = useState<ObservationsV2Response | null>(null);
  const [hourlyData, setHourlyData] = useState<HourlyObservationsV2Response | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const [dailyTempSub, setDailyTempSub] = useState<DailyTempSubMetric>("tmax");
  const [dailyAqSub, setDailyAqSub] = useState<DailyAqSubMetric>("aqi");
  const [hourlyRainSub, setHourlyRainSub] = useState<HourlyRainSubMetric>("precip");
  const [hourlyTempSub, setHourlyTempSub] = useState<HourlyTempSubMetric>("temp");
  const [hourlyAqSub, setHourlyAqSub] = useState<HourlyAqSubMetric>("aqi");

  // Only seed primaryUnit on first mount if still null; never clobber user selection later
  useEffect(() => {
    if (!primaryUnit && initialUnit) {
      setPrimaryUnit(initialUnit);
    }
  }, [initialUnit, primaryUnit]);

  useEffect(() => {
    if (!defaultEndDate) return;
    setEndDate(defaultEndDate);
    if (preset === "30d") setStartDate(subtractDays(defaultEndDate, 29));
  }, [defaultEndDate, preset]);

  const selectedUnits = useMemo(
    () => (primaryUnit ? [primaryUnit, ...compareUnits] : compareUnits),
    [primaryUnit, compareUnits]
  );
  const selectedIds = useMemo(() => selectedUnits.map((u) => u.unit_id), [selectedUnits]);
  const selectedIdsKey = selectedIds.join(",");
  const isMaxCompareReached = selectedUnits.length >= 3;

  const uniqueLabels = useMemo(() => buildUniqueUnitLabels(selectedUnits), [selectedUnits]);

  const handleSelectPrimary = (item: LocationSearchItem) => {
    setPrimaryUnit(item);
    setCompareUnits((prev) => prev.filter((c) => c.unit_id !== item.unit_id));
  };

  const handleAddCompare = (item: LocationSearchItem) => {
    setCompareUnits((prev) => {
      const currentTotal = (primaryUnit ? 1 : 0) + prev.length;
      if (currentTotal >= 3) return prev;
      if (primaryUnit?.unit_id === item.unit_id || prev.some((c) => c.unit_id === item.unit_id)) {
        return prev;
      }
      return [...prev, item];
    });
  };

  const handleRemoveUnit = (unitId: number) => {
    if (selectedUnits.length <= 1) return;
    if (primaryUnit?.unit_id === unitId) {
      if (compareUnits.length > 0) {
        setPrimaryUnit(compareUnits[0]);
        setCompareUnits((prev) => prev.slice(1));
      }
      return;
    }
    setCompareUnits((prev) => prev.filter((c) => c.unit_id !== unitId));
  };

  useEffect(() => {
    if (selectedUnits.length === 0) return;
    if (granularity === "daily" && (!startDate || !endDate)) return;
    const ctrl = new AbortController();
    setLoading(true);
    setError(null);

    if (granularity === "daily") {
      fetchObservationsV2(
        selectedUnits.map((u) => u.unit_id),
        startDate,
        endDate,
        ["rain", "temp", "humidity", "wind", "aq", "uv"],
        ctrl.signal
      )
        .then((res) => setDailyData(res))
        .catch((err) => {
          if ((err as Error).name !== "AbortError") {
            setError((err as Error).message);
          }
        })
        .finally(() => {
          if (!ctrl.signal.aborted) setLoading(false);
        });
    } else {
      fetchObservationsHourlyV2(
        selectedUnits.map((u) => u.unit_id),
        ctrl.signal
      )
        .then((res) => setHourlyData(res))
        .catch((err) => {
          if ((err as Error).name !== "AbortError") {
            setError((err as Error).message);
          }
        })
        .finally(() => {
          if (!ctrl.signal.aborted) setLoading(false);
        });
    }

    return () => ctrl.abort();
  }, [granularity, selectedIdsKey, startDate, endDate]);

  const applyPreset = (nextPreset: RangePreset) => {
    setPreset(nextPreset);
    const anchor = defaultEndDate || endDate;
    setEndDate(anchor);
    if (nextPreset === "30d") setStartDate(subtractDays(anchor, 29));
    if (nextPreset === "90d") setStartDate(subtractDays(anchor, 89));
    if (nextPreset === "1y") setStartDate(subtractDays(anchor, 364));
    if (nextPreset === "5y") setStartDate(subtractDays(anchor, 1825));
  };

  // --- Daily chart series keyed strictly by unit_id ---
  const mapDailySeries = (
    fn: (row: ObservationDayItem) => number | null | undefined,
    prefix: string
  ): ChartSeries[] => {
    if (!dailyData) return [];
    const labelMap = buildUniqueUnitLabels(dailyData.series.map((s) => s.location));
    return dailyData.series.map((s: ObservationPointSeries, idx) => ({
      seriesKey: `${prefix}-${s.location.unit_id}`,
      name: labelMap.get(s.location.unit_id) ?? s.location.name_vi,
      color: SERIES_COLORS[idx % SERIES_COLORS.length],
      points: downsample(s.rows).map((r) => ({
        xKey: r.date,
        xLabel: formatShortDateVi(r.date),
        xFullLabel: formatFullDateVi(r.date),
        value: fn(r),
      })),
    }));
  };

  const dailyRainSeries = useMemo(
    () => mapDailySeries((r) => r.precipitation_sum, "rain"),
    [dailyData]
  );

  const dailyTempSeries: ChartSeries[] = useMemo(() => {
    if (!dailyData) return [];
    const labelMap = buildUniqueUnitLabels(dailyData.series.map((s) => s.location));
    if (dailyData.series.length === 1) {
      const s = dailyData.series[0];
      const sampled = downsample(s.rows);
      const unitName = labelMap.get(s.location.unit_id) ?? s.location.name_vi;
      const toPt = (r: ObservationDayItem, value: number | null | undefined): ChartPoint => ({
        xKey: r.date,
        xLabel: formatShortDateVi(r.date),
        xFullLabel: formatFullDateVi(r.date),
        value,
      });
      return [
        {
          seriesKey: `tmax-${s.location.unit_id}`,
          name: `${unitName} (T° cao nhất)`,
          color: SERIES_COLORS[0],
          points: sampled.map((r) => toPt(r, r.temperature_2m_max)),
        },
        {
          seriesKey: `tmin-${s.location.unit_id}`,
          name: `${unitName} (T° thấp nhất)`,
          color: "#0284c7",
          points: sampled.map((r) => toPt(r, r.temperature_2m_min)),
        },
        {
          seriesKey: `rh-${s.location.unit_id}`,
          name: `${unitName} (Độ ẩm %)`,
          color: "#6366f1",
          points: sampled.map((r) => toPt(r, r.relative_humidity_2m_mean)),
        },
      ];
    }

    return mapDailySeries(
      (r) => (dailyTempSub === "tmax" ? r.temperature_2m_max : r.relative_humidity_2m_mean),
      `th-${dailyTempSub}`
    );
  }, [dailyData, dailyTempSub]);

  const dailyAqSeries = useMemo(
    () =>
      mapDailySeries(
        (r) =>
          dailyAqSub === "aqi"
            ? r.us_aqi_max
            : dailyAqSub === "pm25"
            ? r.pm2_5_mean
            : dailyAqSub === "pm10"
            ? r.pm10_mean
            : r.uv_index_max,
        `aq-${dailyAqSub}`
      ),
    [dailyData, dailyAqSub]
  );

  const dailyWindSeries = useMemo(
    () => mapDailySeries((r) => r.wind_speed_10m_max, "wind"),
    [dailyData]
  );

  // --- Hourly (today 24h) chart series keyed strictly by unit_id ---
  const mapHourlySeries = (
    fn: (pt: HourlyPointV2) => number | null | undefined,
    prefix: string
  ): ChartSeries[] => {
    if (!hourlyData) return [];
    const labelMap = buildUniqueUnitLabels(hourlyData.series.map((s) => s.location));
    return hourlyData.series.map((s: HourlyObservationPointSeries, idx) => ({
      seriesKey: `${prefix}-${s.location.unit_id}`,
      name: labelMap.get(s.location.unit_id) ?? s.location.name_vi,
      color: SERIES_COLORS[idx % SERIES_COLORS.length],
      points: s.rows.map((pt) => {
        const hh = String(pt.hour_of_day).padStart(2, "0");
        return {
          xKey: hh,
          xLabel: `${hh}h`,
          xFullLabel: `${pt.hour_label} • ${formatFullDateVi(pt.date)}`,
          value: fn(pt),
        };
      }),
    }));
  };

  const hourlyRainSeries = useMemo(
    () =>
      mapHourlySeries(
        (pt) => (hourlyRainSub === "precip" ? pt.precipitation_mm : pt.precipitation_probability),
        `hr-rain-${hourlyRainSub}`
      ),
    [hourlyData, hourlyRainSub]
  );

  const hourlyTempSeries = useMemo(() => {
    if (!hourlyData) return [];
    const labelMap = buildUniqueUnitLabels(hourlyData.series.map((s) => s.location));
    if (hourlyData.series.length === 1) {
      const s = hourlyData.series[0];
      const unitName = labelMap.get(s.location.unit_id) ?? s.location.name_vi;
      return [
        {
          seriesKey: `hr-t-${s.location.unit_id}`,
          name: `${unitName} (Nhiệt độ °C)`,
          color: SERIES_COLORS[0],
          points: s.rows.map((pt) => {
            const hh = String(pt.hour_of_day).padStart(2, "0");
            return {
              xKey: hh,
              xLabel: `${hh}h`,
              xFullLabel: `${pt.hour_label} • ${formatFullDateVi(pt.date)}`,
              value: pt.temperature_c,
            };
          }),
        },
        {
          seriesKey: `hr-rh-${s.location.unit_id}`,
          name: `${unitName} (Độ ẩm %)`,
          color: "#6366f1",
          points: s.rows.map((pt) => {
            const hh = String(pt.hour_of_day).padStart(2, "0");
            return {
              xKey: hh,
              xLabel: `${hh}h`,
              xFullLabel: `${pt.hour_label} • ${formatFullDateVi(pt.date)}`,
              value: pt.relative_humidity_pct,
            };
          }),
        },
      ];
    }
    return mapHourlySeries(
      (pt) => (hourlyTempSub === "temp" ? pt.temperature_c : pt.relative_humidity_pct),
      `hr-th-${hourlyTempSub}`
    );
  }, [hourlyData, hourlyTempSub]);

  const hourlyAqSeries = useMemo(
    () =>
      mapHourlySeries(
        (pt) =>
          hourlyAqSub === "aqi" ? pt.us_aqi : hourlyAqSub === "pm25" ? pt.pm2_5 : pt.uv_index,
        `hr-aq-${hourlyAqSub}`
      ),
    [hourlyData, hourlyAqSub]
  );

  const hourlyWindSeries = useMemo(
    () => mapHourlySeries((pt) => pt.wind_speed_kmh, "hr-wind"),
    [hourlyData]
  );

  const activeSeriesCount =
    granularity === "daily" ? dailyData?.series.length ?? 0 : hourlyData?.series.length ?? 0;

  return (
    <div className="v2-observations-page">
      <section className="v2-card">
        <header className="v2-page-head">
          <div>
            <h1 className="v2-page-title">{VI.observations.title}</h1>
            <p className="v2-muted">{VI.observations.subtitle}</p>
          </div>

          <div className="v2-granularity-switch" role="group" aria-label="Chế độ xem thời gian">
            <button
              type="button"
              className={`v2-model-btn ${granularity === "daily" ? "is-active" : ""}`}
              onClick={() => setGranularity("daily")}
            >
              {VI.observations.modeDaily}
            </button>
            <button
              type="button"
              className={`v2-model-btn ${granularity === "hourly" ? "is-active" : ""}`}
              onClick={() => setGranularity("hourly")}
            >
              {VI.observations.modeHourly}
            </button>
          </div>
        </header>

        <div className="v2-obs-controls">
          <div className="v2-obs-locations-panel">
            <div className="v2-primary-location-box">
              <div className="v2-primary-head">
                <span className="v2-section-kicker">{VI.observations.primaryLabel}</span>
                {primaryUnit && (
                  <span className="v2-primary-pill">
                    <i className="v2-chip-dot" style={{ backgroundColor: SERIES_COLORS[0] }} />
                    <strong>{uniqueLabels.get(primaryUnit.unit_id) ?? primaryUnit.name_vi}</strong>
                  </span>
                )}
              </div>

              <UnitPickerBox
                placeholder={VI.observations.changePrimaryPlaceholder}
                ariaLabel={VI.observations.changePrimaryPlaceholder}
                searchMode={primarySearchMode}
                onSearchModeChange={setPrimarySearchMode}
                excludeUnitIds={primaryUnit ? [primaryUnit.unit_id] : []}
                onSelect={handleSelectPrimary}
                modeAriaLabel="Chế độ tìm địa điểm chính"
              />
            </div>

            <div className="v2-compare-section">
              <div className="v2-compare-bar">
                <button
                  type="button"
                  className={`v2-compare-toggle-btn ${showCompare || compareUnits.length > 0 ? "is-open" : ""}`}
                  onClick={() => setShowCompare((prev) => !prev)}
                >
                  {VI.observations.compareButton}
                </button>
                {compareUnits.length > 0 && (
                  <span className="v2-muted-small">
                    Đang chọn {selectedUnits.length}/3 địa điểm
                  </span>
                )}
              </div>

              {(showCompare || compareUnits.length > 0) && (
                <div className="v2-compare-drawer">
                  <div className="v2-chip-row">
                    {selectedUnits.map((chip, idx) => (
                      <span
                        key={chip.unit_id}
                        className="v2-location-chip"
                        style={{ borderColor: SERIES_COLORS[idx % SERIES_COLORS.length] }}
                      >
                        <i
                          className="v2-chip-dot"
                          style={{ backgroundColor: SERIES_COLORS[idx % SERIES_COLORS.length] }}
                        />
                        {uniqueLabels.get(chip.unit_id) ?? chip.name_vi}
                        {selectedUnits.length > 1 && (
                          <button
                            type="button"
                            className="v2-chip-remove"
                            aria-label={`Xóa ${chip.name_vi}`}
                            onClick={() => handleRemoveUnit(chip.unit_id)}
                          >
                            ×
                          </button>
                        )}
                      </span>
                    ))}
                  </div>

                  <UnitPickerBox
                    placeholder={
                      compareSearchMode === "post_merger"
                        ? VI.observations.addPlaceholder
                        : VI.search.placeholderOld
                    }
                    ariaLabel={VI.observations.addPlaceholder}
                    searchMode={compareSearchMode}
                    onSearchModeChange={setCompareSearchMode}
                    excludeUnitIds={selectedIds}
                    disabled={isMaxCompareReached}
                    onSelect={handleAddCompare}
                    modeAriaLabel="Chế độ tìm kiếm so sánh"
                  />

                  {isMaxCompareReached && (
                    <p className="v2-max-notice" role="status">
                      {VI.observations.maxLocationsNotice}
                    </p>
                  )}
                </div>
              )}
            </div>
          </div>

          <div className="v2-obs-dates-area">
            {granularity === "daily" ? (
              <>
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
              </>
            ) : (
              <div className="v2-hourly-date-banner" role="status">
                <strong>Hôm nay</strong>
                <span>
                  {formatFullDateVi(hourlyData?.date || new Date().toISOString().slice(0, 10))} (00:00 –
                  23:00 GMT+7)
                </span>
              </div>
            )}
          </div>
        </div>
      </section>

      {error && <div className="v2-error-banner">{error}</div>}
      {loading && <p className="v2-muted">{VI.observations.loading}</p>}

      {granularity === "daily" && dailyData && activeSeriesCount > 0 && (
        <>
          {activeSeriesCount === 1 ? (
            (() => {
              const s = dailyData.series[0].summary;
              return (
                <section className="v2-kpi-strip" aria-label="Tóm tắt lịch sử theo ngày">
                  <div className="v2-kpi-card">
                    <span className="v2-kpi-label">Tổng lượng mưa</span>
                    <strong className="v2-kpi-value">{formatNum(s.total_precip_mm, 1)} mm</strong>
                    <span className="v2-kpi-sub">{s.days_count} ngày quan trắc</span>
                  </div>
                  <div className="v2-kpi-card">
                    <span className="v2-kpi-label">Số ngày có mưa (≥ 1 mm)</span>
                    <strong className="v2-kpi-value">{s.rain_days_ge_1mm} ngày</strong>
                    <span className="v2-kpi-sub">Ngưỡng ≥ 1 mm/ngày</span>
                  </div>
                  <div className="v2-kpi-card">
                    <span className="v2-kpi-label">Ngày mưa lớn nhất</span>
                    <strong className="v2-kpi-value">
                      {s.max_daily_rain_mm !== null ? `${formatNum(s.max_daily_rain_mm, 1)} mm` : "--"}
                    </strong>
                    <span className="v2-kpi-sub">{formatFullDateVi(s.max_daily_rain_date)}</span>
                  </div>
                  <div className="v2-kpi-card">
                    <span className="v2-kpi-label">Biên độ nhiệt</span>
                    <strong className="v2-kpi-value">
                      {formatNum(s.min_temp_c, 1)}° – {formatNum(s.max_temp_c, 1)}°C
                    </strong>
                    <span className="v2-kpi-sub">Gió cực đại {formatNum(s.max_wind_kmh, 1)} km/h</span>
                  </div>
                  <div className="v2-kpi-card">
                    <span className="v2-kpi-label">AQI trung bình / đỉnh</span>
                    <strong className="v2-kpi-value">{formatAqiPair(s.avg_aqi, s.max_aqi)}</strong>
                    <span className="v2-kpi-sub">UV đỉnh {formatNum(s.max_uv, 1)}</span>
                  </div>
                </section>
              );
            })()
          ) : (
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
                      <th>{VI.observations.columns.aqiSummary}</th>
                      <th>{VI.observations.columns.maxUv}</th>
                      <th>{VI.observations.columns.maxWind}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {dailyData.series.map((s, idx) => (
                      <tr key={s.location.unit_id}>
                        <td>
                          <span className="v2-table-loc">
                            <i
                              className="v2-chip-dot"
                              style={{ backgroundColor: SERIES_COLORS[idx % SERIES_COLORS.length] }}
                            />
                            <strong>{uniqueLabels.get(s.location.unit_id) ?? s.location.name_vi}</strong>
                          </span>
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
                        <td>{formatAqiPair(s.summary.avg_aqi, s.summary.max_aqi)}</td>
                        <td>{formatNum(s.summary.max_uv, 1)}</td>
                        <td>{formatNum(s.summary.max_wind_kmh, 1)} km/h</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <div className="v2-charts-stack">
            <MultiSeriesSvgChart
              title={VI.observations.charts.rainTitle}
              seriesList={dailyRainSeries}
              unit="mm"
              barOrGrouped
            />

            <MultiSeriesSvgChart
              title={VI.observations.charts.tempHumidityTitle}
              seriesList={dailyTempSeries}
              unit={dailyData.series.length > 1 && dailyTempSub === "humidity" ? "%" : "°C"}
              headerControls={
                dailyData.series.length > 1 ? (
                  <div className="v2-submetric-pills" role="group" aria-label="Chọn chỉ số nhiệt độ hoặc độ ẩm">
                    <button
                      type="button"
                      className={`v2-mini-btn ${dailyTempSub === "tmax" ? "is-active" : ""}`}
                      onClick={() => setDailyTempSub("tmax")}
                    >
                      Nhiệt độ cao nhất (°C)
                    </button>
                    <button
                      type="button"
                      className={`v2-mini-btn ${dailyTempSub === "humidity" ? "is-active" : ""}`}
                      onClick={() => setDailyTempSub("humidity")}
                    >
                      Độ ẩm (%)
                    </button>
                  </div>
                ) : undefined
              }
            />

            <MultiSeriesSvgChart
              title={VI.observations.charts.aqUvTitle}
              seriesList={dailyAqSeries}
              unit={dailyAqSub === "aqi" ? "AQI" : dailyAqSub === "uv" ? "UV" : "µg/m³"}
              headerControls={
                <div className="v2-submetric-pills" role="group" aria-label="Chọn chỉ số không khí và UV">
                  {(
                    [
                      ["aqi", "AQI"],
                      ["pm25", "PM2.5"],
                      ["pm10", "PM10"],
                      ["uv", "UV"],
                    ] as Array<[DailyAqSubMetric, string]>
                  ).map(([id, lbl]) => (
                    <button
                      key={id}
                      type="button"
                      className={`v2-mini-btn ${dailyAqSub === id ? "is-active" : ""}`}
                      onClick={() => setDailyAqSub(id)}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>
              }
            />

            <MultiSeriesSvgChart
              title={VI.observations.charts.windTitle}
              seriesList={dailyWindSeries}
              unit="km/h"
            />
          </div>
        </>
      )}

      {granularity === "hourly" && hourlyData && activeSeriesCount > 0 && (
        <>
          {activeSeriesCount === 1 ? (
            (() => {
              const s = hourlyData.series[0].summary;
              return (
                <section className="v2-kpi-strip" aria-label="Tóm tắt hôm nay 24 giờ">
                  <div className="v2-kpi-card">
                    <span className="v2-kpi-label">Tổng lượng mưa</span>
                    <strong className="v2-kpi-value">{formatNum(s.total_precip_mm, 1)} mm</strong>
                    <span className="v2-kpi-sub">{s.hours_count} khung giờ (00h–23h)</span>
                  </div>
                  <div className="v2-kpi-card">
                    <span className="v2-kpi-label">Số giờ có mưa</span>
                    <strong className="v2-kpi-value">{s.rain_hours_count} giờ</strong>
                    <span className="v2-kpi-sub">Xác suất đỉnh {s.max_pop_pct ?? "--"}%</span>
                  </div>
                  <div className="v2-kpi-card">
                    <span className="v2-kpi-label">Giờ mưa lớn nhất</span>
                    <strong className="v2-kpi-value">
                      {s.max_hourly_rain_mm !== null ? `${formatNum(s.max_hourly_rain_mm, 1)} mm` : "--"}
                    </strong>
                    <span className="v2-kpi-sub">{s.max_hourly_rain_label ?? "--"}</span>
                  </div>
                  <div className="v2-kpi-card">
                    <span className="v2-kpi-label">Biên độ nhiệt</span>
                    <strong className="v2-kpi-value">
                      {formatNum(s.min_temp_c, 1)}° – {formatNum(s.max_temp_c, 1)}°C
                    </strong>
                    <span className="v2-kpi-sub">Gió cực đại {formatNum(s.max_wind_kmh, 1)} km/h</span>
                  </div>
                  <div className="v2-kpi-card">
                    <span className="v2-kpi-label">AQI trung bình / đỉnh</span>
                    <strong className="v2-kpi-value">{formatAqiPair(s.avg_aqi, s.max_aqi)}</strong>
                    <span className="v2-kpi-sub">UV đỉnh {formatNum(s.max_uv, 1)}</span>
                  </div>
                </section>
              );
            })()
          ) : (
            <section className="v2-card">
              <h3>{VI.observations.summaryTitle}</h3>
              <div className="v2-table-wrap">
                <table className="v2-summary-table">
                  <thead>
                    <tr>
                      <th>{VI.observations.columns.location}</th>
                      <th>{VI.observations.columns.hours}</th>
                      <th>{VI.observations.columns.totalRain}</th>
                      <th>{VI.observations.columns.rainHours}</th>
                      <th>{VI.observations.columns.maxRain}</th>
                      <th>{VI.observations.columns.tempRange}</th>
                      <th>{VI.observations.columns.aqiSummary}</th>
                      <th>{VI.observations.columns.maxUv}</th>
                      <th>{VI.observations.columns.maxWind}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {hourlyData.series.map((s, idx) => (
                      <tr key={s.location.unit_id}>
                        <td>
                          <span className="v2-table-loc">
                            <i
                              className="v2-chip-dot"
                              style={{ backgroundColor: SERIES_COLORS[idx % SERIES_COLORS.length] }}
                            />
                            <strong>{uniqueLabels.get(s.location.unit_id) ?? s.location.name_vi}</strong>
                          </span>
                        </td>
                        <td>{s.summary.hours_count}</td>
                        <td>{formatNum(s.summary.total_precip_mm, 1)}</td>
                        <td>{s.summary.rain_hours_count}</td>
                        <td>
                          {s.summary.max_hourly_rain_mm !== null
                            ? `${formatNum(s.summary.max_hourly_rain_mm, 1)} mm (${
                                s.summary.max_hourly_rain_label ?? "--"
                              })`
                            : "--"}
                        </td>
                        <td>
                          {formatNum(s.summary.min_temp_c, 1)}° – {formatNum(s.summary.max_temp_c, 1)}°
                        </td>
                        <td>{formatAqiPair(s.summary.avg_aqi, s.summary.max_aqi)}</td>
                        <td>{formatNum(s.summary.max_uv, 1)}</td>
                        <td>{formatNum(s.summary.max_wind_kmh, 1)} km/h</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <div className="v2-charts-stack">
            <MultiSeriesSvgChart
              title={VI.observations.charts.hourlyRainTitle}
              seriesList={hourlyRainSeries}
              unit={hourlyRainSub === "precip" ? "mm" : "%"}
              barOrGrouped={hourlyRainSub === "precip"}
              headerControls={
                <div className="v2-submetric-pills" role="group" aria-label="Chọn lượng mưa hoặc xác suất mưa">
                  <button
                    type="button"
                    className={`v2-mini-btn ${hourlyRainSub === "precip" ? "is-active" : ""}`}
                    onClick={() => setHourlyRainSub("precip")}
                  >
                    Lượng mưa (mm)
                  </button>
                  <button
                    type="button"
                    className={`v2-mini-btn ${hourlyRainSub === "pop" ? "is-active" : ""}`}
                    onClick={() => setHourlyRainSub("pop")}
                  >
                    Xác suất mưa (%)
                  </button>
                </div>
              }
            />

            <MultiSeriesSvgChart
              title={VI.observations.charts.hourlyTempTitle}
              seriesList={hourlyTempSeries}
              unit={hourlyData.series.length > 1 && hourlyTempSub === "humidity" ? "%" : "°C"}
              headerControls={
                hourlyData.series.length > 1 ? (
                  <div className="v2-submetric-pills" role="group" aria-label="Chọn nhiệt độ hoặc độ ẩm theo giờ">
                    <button
                      type="button"
                      className={`v2-mini-btn ${hourlyTempSub === "temp" ? "is-active" : ""}`}
                      onClick={() => setHourlyTempSub("temp")}
                    >
                      Nhiệt độ (°C)
                    </button>
                    <button
                      type="button"
                      className={`v2-mini-btn ${hourlyTempSub === "humidity" ? "is-active" : ""}`}
                      onClick={() => setHourlyTempSub("humidity")}
                    >
                      Độ ẩm (%)
                    </button>
                  </div>
                ) : undefined
              }
            />

            <MultiSeriesSvgChart
              title={VI.observations.charts.hourlyAqTitle}
              seriesList={hourlyAqSeries}
              unit={hourlyAqSub === "aqi" ? "AQI" : hourlyAqSub === "uv" ? "UV" : "µg/m³"}
              headerControls={
                <div className="v2-submetric-pills" role="group" aria-label="Chọn AQI, PM2.5 hoặc UV theo giờ">
                  {(
                    [
                      ["aqi", "AQI"],
                      ["pm25", "PM2.5"],
                      ["uv", "UV"],
                    ] as Array<[HourlyAqSubMetric, string]>
                  ).map(([id, lbl]) => (
                    <button
                      key={id}
                      type="button"
                      className={`v2-mini-btn ${hourlyAqSub === id ? "is-active" : ""}`}
                      onClick={() => setHourlyAqSub(id)}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>
              }
            />

            <MultiSeriesSvgChart
              title={VI.observations.charts.hourlyWindTitle}
              seriesList={hourlyWindSeries}
              unit="km/h"
            />
          </div>
        </>
      )}
    </div>
  );
};
