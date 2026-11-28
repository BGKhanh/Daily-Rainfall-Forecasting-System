import { useEffect, useRef, useState } from "react";
import {
  fetchForecastV2,
  fetchHealthV2,
  fetchMapSnapshotV2,
  searchLocationsV2,
} from "./api/v2Client";
import { AttributionTabV2 } from "./components/AttributionTabV2";
import { ForecastPanelV2 } from "./components/ForecastPanelV2";
import { LocationSearchV2 } from "./components/LocationSearchV2";
import { ObservationsTabV2 } from "./components/ObservationsTabV2";
import { SystemLimitsTabV2 } from "./components/SystemLimitsTabV2";
import { VietnamMapV2 } from "./components/VietnamMapV2";
import { VI } from "./i18n/vi";
import type {
  ForecastModelId,
  ForecastV2Response,
  HealthV2Response,
  LocationSearchItem,
  MapOverlayMetric,
  MapSnapshotResponse,
} from "./types/v2";

type ActiveTab = "forecast" | "observations" | "limits" | "attribution";

const NAV_ITEMS: Array<{ id: ActiveTab; label: string }> = [
  { id: "forecast", label: VI.nav.forecast },
  { id: "observations", label: VI.nav.observations },
  { id: "limits", label: VI.nav.limits },
  { id: "attribution", label: VI.nav.attribution },
];

export default function App() {
  const [activeTab, setActiveTab] = useState<ActiveTab>("forecast");
  const [health, setHealth] = useState<HealthV2Response | null>(null);
  const [model, setModel] = useState<ForecastModelId>("ecmwf_ifs");
  const [metric, setMetric] = useState<MapOverlayMetric>("pop_prob");
  const [dateOffset, setDateOffset] = useState<number>(0);

  const [selectedUnit, setSelectedUnit] = useState<LocationSearchItem | null>(null);
  const [selectedUnitId, setSelectedUnitId] = useState<number | null>(null);

  const [forecast, setForecast] = useState<ForecastV2Response | null>(null);
  const [forecastLoading, setForecastLoading] = useState<boolean>(false);
  const [forecastError, setForecastError] = useState<string | null>(null);

  const [snapshot, setSnapshot] = useState<MapSnapshotResponse | null>(null);
  const [mapLoading, setMapLoading] = useState<boolean>(false);
  const snapshotCacheRef = useRef<Map<string, MapSnapshotResponse>>(new Map());

  // Bootstrap health & initial default city (TP. Hồ Chí Minh)
  useEffect(() => {
    const ctrl = new AbortController();
    fetchHealthV2(ctrl.signal)
      .then((h) => setHealth(h))
      .catch(() => {});

    searchLocationsV2("Thành phố Hồ Chí Minh", "post_merger", 5, ctrl.signal)
      .then((res) => {
        if (res.results.length > 0) {
          const first = res.results[0];
          setSelectedUnit(first);
          setSelectedUnitId(first.unit_id);
        }
      })
      .catch(() => {});

    return () => ctrl.abort();
  }, []);

  // Load forecast whenever unit or model changes
  useEffect(() => {
    if (!selectedUnitId) return;
    const ctrl = new AbortController();
    setForecastLoading(true);
    setForecastError(null);
    fetchForecastV2(selectedUnitId, model, ctrl.signal)
      .then((res) => {
        setForecast(res);
        setSelectedUnit((prev) =>
          prev && prev.unit_id === res.unit.unit_id && prev.legacy_name_vi
            ? {
                ...res.unit,
                legacy_name_vi: prev.legacy_name_vi,
                legacy_level: prev.legacy_level,
                mapping_note: prev.mapping_note,
              }
            : res.unit
        );
      })
      .catch((err) => {
        if ((err as Error).name !== "AbortError") {
          setForecastError((err as Error).message);
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setForecastLoading(false);
      });

    return () => ctrl.abort();
  }, [selectedUnitId, model]);

  const provinceContextId =
    selectedUnit?.unit_type === "ward"
      ? selectedUnit.parent_province_id
      : selectedUnit?.unit_type === "province"
      ? selectedUnit.unit_id
      : null;

  useEffect(() => {
    const cacheKey = `${metric}|${model}|${provinceContextId ?? "all"}|${dateOffset}`;
    const cached = snapshotCacheRef.current.get(cacheKey);
    if (cached) {
      setSnapshot(cached);
      setMapLoading(false);
      return;
    }

    const ctrl = new AbortController();
    setMapLoading(true);
    fetchMapSnapshotV2(metric, model, provinceContextId, dateOffset, ctrl.signal)
      .then((res) => {
        snapshotCacheRef.current.set(cacheKey, res);
        setSnapshot(res);
      })
      .catch(() => {})
      .finally(() => {
        if (!ctrl.signal.aborted) setMapLoading(false);
      });
    return () => ctrl.abort();
  }, [metric, model, provinceContextId, dateOffset]);

  const handleSelectUnitFromSearch = (unit: LocationSearchItem) => {
    setSelectedUnit(unit);
    setSelectedUnitId(unit.unit_id);
    if (activeTab !== "forecast") {
      setActiveTab("forecast");
    }
  };

  const handleSelectUnitIdFromMap = (unitId: number) => {
    setSelectedUnitId(unitId);
  };

  return (
    <div className="v2-shell">
      <header className="v2-topbar">
        <div className="v2-topbar-inner">
          <div className="v2-brand">
            <div className="v2-brand-mark" aria-hidden="true">
              VN
            </div>
            <div>
              <h1 className="v2-brand-title">{VI.appTitle}</h1>
              <p className="v2-brand-sub">{VI.appSubtitle}</p>
            </div>
          </div>

          <nav className="v2-nav" aria-label="Điều hướng chính">
            {NAV_ITEMS.map((item) => (
              <button
                key={item.id}
                type="button"
                aria-current={activeTab === item.id ? "page" : undefined}
                className={`v2-nav-btn ${activeTab === item.id ? "is-active" : ""}`}
                onClick={() => setActiveTab(item.id)}
              >
                {item.label}
              </button>
            ))}
          </nav>
        </div>
      </header>

      <main className="v2-main">
        {activeTab === "forecast" && (
          <div className="v2-forecast-layout">
            <div className="v2-left-col">
              <LocationSearchV2
                selectedUnit={selectedUnit}
                onSelectUnit={handleSelectUnitFromSearch}
              />
              <VietnamMapV2
                snapshot={snapshot}
                metric={metric}
                onMetricChange={setMetric}
                dateOffset={dateOffset}
                onDateOffsetChange={setDateOffset}
                selectedUnit={selectedUnit}
                onSelectUnitId={handleSelectUnitIdFromMap}
                loading={mapLoading}
              />
            </div>

            <div className="v2-right-col">
              <ForecastPanelV2
                forecast={forecast}
                model={model}
                onModelChange={setModel}
                loading={forecastLoading}
                error={forecastError}
              />
            </div>
          </div>
        )}

        {activeTab === "observations" && (
          <ObservationsTabV2
            initialUnit={selectedUnit}
            defaultEndDate={health?.history_end_date ?? null}
          />
        )}

        {activeTab === "limits" && <SystemLimitsTabV2 health={health} />}

        {activeTab === "attribution" && <AttributionTabV2 />}
      </main>
    </div>
  );
}
