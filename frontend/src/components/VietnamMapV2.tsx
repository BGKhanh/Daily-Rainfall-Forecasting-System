import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Map as MapLibreMap,
  NavigationControl,
  config as maplibreConfig,
  type GeoJSONSource,
  type MapLayerMouseEvent,
} from "maplibre-gl";
import maplibreWorkerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import "maplibre-gl/dist/maplibre-gl.css";
import * as topojson from "topojson-client";
import type { Topology } from "topojson-specification";
import type { Feature, FeatureCollection, GeoJsonProperties, Geometry } from "geojson";
import { VI } from "../i18n/vi";
import type {
  ForecastModelId,
  LocationSearchItem,
  MapColorStop,
  MapOverlayMetric,
  MapSnapshotResponse,
} from "../types/v2";
import { formatFullDateVi } from "../utils/wmoVi";

if (maplibreConfig) {
  maplibreConfig.WORKER_URL = maplibreWorkerUrl;
}

interface VietnamMapV2Props {
  snapshot: MapSnapshotResponse | null;
  metric: MapOverlayMetric;
  onMetricChange: (metric: MapOverlayMetric) => void;
  model: ForecastModelId;
  onModelChange: (model: ForecastModelId) => void;
  selectedUnit: LocationSearchItem | null;
  onSelectUnitId: (unitId: number) => void;
  loading: boolean;
}

const DEFAULT_CENTER: [number, number] = [107.6, 15.6];
const DEFAULT_ZOOM = 4.65;
const WARD_ZOOM_THRESHOLD = 8.5;

// Module-level TopoJSON cache so tab switching renders instantaneously without re-fetching
let cachedNeighbors: FeatureCollection<Geometry, GeoJsonProperties> | null = null;
let cachedProvinces: FeatureCollection<Geometry, GeoJsonProperties> | null = null;
let cachedWards: FeatureCollection<Geometry, GeoJsonProperties> | null = null;
let baseGeoPromise: Promise<void> | null = null;
let wardsGeoPromise: Promise<void> | null = null;

function ensureBaseGeoLoaded(): Promise<void> {
  if (cachedNeighbors && cachedProvinces) return Promise.resolve();
  if (!baseGeoPromise) {
    baseGeoPromise = Promise.all([
      fetch("/map_v2/sea_neighbors_context.topojson").then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      }),
      fetch("/map_v2/vn_provinces_34_and_islands.topojson").then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      }),
    ])
      .then(([nbTopo, pvTopo]: [Topology | null, Topology | null]) => {
        if (nbTopo) {
          const nbKey = Object.keys(nbTopo.objects)[0];
          cachedNeighbors = topojson.feature(
            nbTopo,
            nbTopo.objects[nbKey]
          ) as unknown as FeatureCollection<Geometry, GeoJsonProperties>;
        }
        if (pvTopo) {
          const pvKey = pvTopo.objects.provinces ? "provinces" : Object.keys(pvTopo.objects)[0];
          cachedProvinces = topojson.feature(
            pvTopo,
            pvTopo.objects[pvKey]
          ) as unknown as FeatureCollection<Geometry, GeoJsonProperties>;
        }
      })
      .catch(() => {
        baseGeoPromise = null;
      });
  }
  return baseGeoPromise;
}

function ensureWardsGeoLoaded(): Promise<void> {
  if (cachedWards) return Promise.resolve();
  if (!wardsGeoPromise) {
    wardsGeoPromise = fetch("/map_v2/vn_urban_wards_709.topojson")
      .then((r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
      })
      .then((topo: Topology | null) => {
        if (topo) {
          const wKey = topo.objects.wards ? "wards" : Object.keys(topo.objects)[0];
          cachedWards = topojson.feature(
            topo,
            topo.objects[wKey]
          ) as unknown as FeatureCollection<Geometry, GeoJsonProperties>;
        }
      })
      .catch(() => {
        wardsGeoPromise = null;
      });
  }
  return wardsGeoPromise;
}

const METRIC_OPTIONS: Array<{ id: MapOverlayMetric; label: string }> = [
  { id: "pop_prob", label: VI.map.metricLabels.pop_prob },
  { id: "precipitation_sum", label: VI.map.metricLabels.precipitation_sum },
  { id: "temperature_2m_max", label: VI.map.metricLabels.temperature_2m_max },
  { id: "us_aqi_max", label: VI.map.metricLabels.us_aqi_max },
];

function resolveStopColor(
  value: number | null | undefined,
  stops: MapColorStop[],
  fallback = "#d7e0ea"
): string {
  if (value === null || value === undefined || Number.isNaN(value) || stops.length === 0) {
    return fallback;
  }
  let chosen = stops[0].color;
  for (const stop of stops) {
    if (value >= stop.threshold) {
      chosen = stop.color;
    }
  }
  return chosen;
}

function emptyFc(): FeatureCollection<Geometry, GeoJsonProperties> {
  return { type: "FeatureCollection", features: [] };
}

function enrichCollection(
  base: FeatureCollection<Geometry, GeoJsonProperties> | null,
  valueMap: Map<number, number | null>,
  stops: MapColorStop[],
  selectedUnitId: number | null,
  filterFn?: (feat: Feature<Geometry, GeoJsonProperties>) => boolean
): FeatureCollection<Geometry, GeoJsonProperties> {
  if (!base) return emptyFc();
  const features: Array<Feature<Geometry, GeoJsonProperties>> = [];
  for (const feat of base.features) {
    if (filterFn && !filterFn(feat)) continue;
    const props = feat.properties ?? {};
    const uid = Number(props.unit_id);
    const val = valueMap.get(uid) ?? null;
    features.push({
      ...feat,
      id: uid,
      properties: {
        ...props,
        _value: val,
        _fillColor: resolveStopColor(val, stops),
        _isSelected: selectedUnitId === uid,
      },
    });
  }
  return { type: "FeatureCollection", features };
}

export const VietnamMapV2: React.FC<VietnamMapV2Props> = ({
  snapshot,
  metric,
  onMetricChange,
  model,
  onModelChange,
  selectedUnit,
  onSelectUnitId,
  loading,
}) => {
  const mapNodeRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const mapLoadedRef = useRef<boolean>(false);

  const onSelectUnitIdRef = useRef(onSelectUnitId);
  onSelectUnitIdRef.current = onSelectUnitId;

  const [zoomLevel, setZoomLevel] = useState<number>(DEFAULT_ZOOM);
  const [geoRevision, setGeoRevision] = useState<number>(0);
  const [hoverInfo, setHoverInfo] = useState<{
    name: string;
    value: number | null;
    isWard?: boolean;
  } | null>(null);

  const provinceValueMap = useMemo(() => {
    const map = new Map<number, number | null>();
    if (snapshot) {
      for (const p of snapshot.provinces) {
        map.set(p.unit_id, p.value);
      }
    }
    return map;
  }, [snapshot]);

  const wardValueMap = useMemo(() => {
    const map = new Map<number, number | null>();
    if (snapshot) {
      for (const w of snapshot.wards) {
        map.set(w.unit_id, w.value);
      }
    }
    return map;
  }, [snapshot]);

  const activeProvinceId = useMemo(() => {
    if (!selectedUnit) return null;
    if (selectedUnit.unit_type === "ward") {
      return selectedUnit.parent_province_id;
    }
    return selectedUnit.unit_id;
  }, [selectedUnit]);

  const latestSyncRef = useRef<() => void>(() => {});
  latestSyncRef.current = () => {
    const map = mapRef.current;
    if (!map || !mapLoadedRef.current) return;

    const nbSrc = map.getSource("neighbors") as GeoJSONSource | undefined;
    if (nbSrc && cachedNeighbors) {
      nbSrc.setData(cachedNeighbors);
    }

    const stops = snapshot?.color_stops ?? [];
    const selectedId = selectedUnit?.unit_id ?? null;

    const pvSrc = map.getSource("provinces") as GeoJSONSource | undefined;
    if (pvSrc && cachedProvinces) {
      pvSrc.setData(enrichCollection(cachedProvinces, provinceValueMap, stops, selectedId));
    }

    const islandsSrc = map.getSource("islands") as GeoJSONSource | undefined;
    if (islandsSrc && snapshot) {
      const islandFeatures: Array<Feature<Geometry, GeoJsonProperties>> = snapshot.provinces
        .filter((p) => p.is_island)
        .map((p) => ({
          type: "Feature",
          id: p.unit_id,
          geometry: { type: "Point", coordinates: [p.lon, p.lat] },
          properties: {
            unit_id: p.unit_id,
            name_vi: p.name_vi,
            _value: p.value,
            _fillColor: resolveStopColor(p.value, stops, "#0b5cad"),
            _isSelected: selectedId === p.unit_id,
          },
        }));
      islandsSrc.setData({ type: "FeatureCollection", features: islandFeatures });
    }

    const wardSrc = map.getSource("wards") as GeoJSONSource | undefined;
    if (wardSrc) {
      const showWards =
        cachedWards !== null &&
        (zoomLevel >= WARD_ZOOM_THRESHOLD ||
          (activeProvinceId !== null && (snapshot?.wards.length ?? 0) > 0) ||
          selectedUnit?.unit_type === "ward");

      if (showWards && cachedWards) {
        wardSrc.setData(
          enrichCollection(cachedWards, wardValueMap, stops, selectedId, (feat) => {
            if (zoomLevel >= WARD_ZOOM_THRESHOLD) return true;
            if (!activeProvinceId) return false;
            return Number(feat.properties?.parent_province_id) === activeProvinceId;
          })
        );
      } else {
        wardSrc.setData(emptyFc());
      }
    }
  };

  useEffect(() => {
    const container = mapNodeRef.current;
    if (!container) return;

    let cancelled = false;

    const map = new MapLibreMap({
      container,
      center: DEFAULT_CENTER,
      zoom: DEFAULT_ZOOM,
      minZoom: 3.8,
      maxZoom: 13.5,
      attributionControl: false,
      canvasContextAttributes: { preserveDrawingBuffer: true },
      style: {
        version: 8,
        sources: {
          neighbors: { type: "geojson", data: emptyFc() },
          provinces: { type: "geojson", data: emptyFc(), promoteId: "unit_id" },
          wards: { type: "geojson", data: emptyFc(), promoteId: "unit_id" },
          islands: { type: "geojson", data: emptyFc(), promoteId: "unit_id" },
        },
        layers: [
          {
            id: "ocean-bg",
            type: "background",
            paint: { "background-color": "#d7e8f7" },
          },
          {
            id: "neighbors-fill",
            type: "fill",
            source: "neighbors",
            paint: {
              "fill-color": "#eaedf1",
              "fill-opacity": 0.92,
            },
          },
          {
            id: "neighbors-line",
            type: "line",
            source: "neighbors",
            paint: {
              "line-color": "#c7d2de",
              "line-width": 0.8,
            },
          },
          {
            id: "provinces-fill",
            type: "fill",
            source: "provinces",
            paint: {
              "fill-color": ["coalesce", ["get", "_fillColor"], "#d7e0ea"],
              "fill-opacity": 0.88,
            },
          },
          {
            id: "provinces-line",
            type: "line",
            source: "provinces",
            paint: {
              "line-color": [
                "case",
                ["boolean", ["get", "_isSelected"], false],
                "#0f172a",
                "#526377",
              ],
              "line-width": [
                "case",
                ["boolean", ["get", "_isSelected"], false],
                2.4,
                0.85,
              ],
            },
          },
          {
            id: "wards-fill",
            type: "fill",
            source: "wards",
            paint: {
              "fill-color": ["coalesce", ["get", "_fillColor"], "#d7e0ea"],
              "fill-opacity": 0.82,
            },
          },
          {
            id: "wards-line",
            type: "line",
            source: "wards",
            paint: {
              "line-color": [
                "case",
                ["boolean", ["get", "_isSelected"], false],
                "#0f172a",
                "#1e3a5f",
              ],
              "line-width": [
                "case",
                ["boolean", ["get", "_isSelected"], false],
                2.2,
                0.7,
              ],
              "line-opacity": 0.85,
            },
          },
          {
            id: "islands-circle",
            type: "circle",
            source: "islands",
            paint: {
              "circle-radius": [
                "case",
                ["boolean", ["get", "_isSelected"], false],
                9,
                6.5,
              ],
              "circle-color": ["coalesce", ["get", "_fillColor"], "#0b5cad"],
              "circle-stroke-color": [
                "case",
                ["boolean", ["get", "_isSelected"], false],
                "#0f172a",
                "#ffffff",
              ],
              "circle-stroke-width": [
                "case",
                ["boolean", ["get", "_isSelected"], false],
                2.5,
                1.8,
              ],
            },
          },
        ],
      },
    });

    map.addControl(new NavigationControl({ showCompass: false }), "top-right");
    mapRef.current = map;

    const handleZoom = () => {
      setZoomLevel(Number(map.getZoom().toFixed(2)));
    };
    map.on("zoomend", handleZoom);

    const pickTopFeature = (point: { x: number; y: number }) => {
      const candidates = map.queryRenderedFeatures([point.x, point.y], {
        layers: ["islands-circle", "wards-fill", "provinces-fill"],
      });
      return candidates[0];
    };

    const handleUnifiedMove = (e: MapLayerMouseEvent) => {
      const feat = pickTopFeature(e.point);
      if (!feat?.properties) {
        map.getCanvas().style.cursor = "";
        setHoverInfo(null);
        return;
      }
      map.getCanvas().style.cursor = "pointer";
      setHoverInfo({
        name: String(feat.properties.name_vi ?? ""),
        value:
          feat.properties._value !== null && feat.properties._value !== undefined
            ? Number(feat.properties._value)
            : null,
        isWard: feat.layer?.id === "wards-fill",
      });
    };

    const handleUnifiedLeave = () => {
      map.getCanvas().style.cursor = "";
      setHoverInfo(null);
    };

    const handleUnifiedClick = (e: MapLayerMouseEvent) => {
      const feat = pickTopFeature(e.point);
      const uid = Number(feat?.properties?.unit_id);
      if (Number.isFinite(uid) && uid > 0) {
        onSelectUnitIdRef.current(uid);
      }
    };

    map.on("load", async () => {
      if (cancelled) return;
      mapLoadedRef.current = true;
      latestSyncRef.current();

      await ensureBaseGeoLoaded();
      if (cancelled) return;

      latestSyncRef.current();
      setGeoRevision((r) => r + 1);

      map.on("mousemove", handleUnifiedMove);
      map.on("mouseout", handleUnifiedLeave);
      map.on("click", handleUnifiedClick);
    });

    return () => {
      cancelled = true;
      mapLoadedRef.current = false;
      map.off("zoomend", handleZoom);
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Load base & urban wards TopoJSON cleanly
  useEffect(() => {
    let active = true;
    ensureBaseGeoLoaded().then(() => {
      if (active) {
        latestSyncRef.current();
        setGeoRevision((r) => r + 1);
      }
    });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const shouldLoadWards =
      zoomLevel >= WARD_ZOOM_THRESHOLD ||
      Boolean(snapshot && snapshot.wards.length > 0) ||
      Boolean(selectedUnit && selectedUnit.unit_type === "ward");

    if (!shouldLoadWards || cachedWards) return;

    let active = true;
    ensureWardsGeoLoaded().then(() => {
      if (active) {
        latestSyncRef.current();
        setGeoRevision((r) => r + 1);
      }
    });
    return () => {
      active = false;
    };
  }, [zoomLevel, snapshot, selectedUnit]);

  // Synchronize GeoJSON source data whenever snapshot / selected unit / geo revision changes
  useEffect(() => {
    latestSyncRef.current();
  }, [snapshot, provinceValueMap, wardValueMap, selectedUnit, activeProvinceId, zoomLevel, geoRevision]);

  // Smoothly center camera when selecting a ward or island, or keep overview cleanly adjustable
  const prevUnitIdRef = useRef<number | null>(null);
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !mapLoadedRef.current || !selectedUnit) return;
    if (prevUnitIdRef.current === selectedUnit.unit_id) return;
    prevUnitIdRef.current = selectedUnit.unit_id;

    if (selectedUnit.unit_type === "ward") {
      map.flyTo({
        center: [selectedUnit.lon, selectedUnit.lat],
        zoom: Math.max(map.getZoom(), 9.4),
        duration: 450,
      });
    } else if (selectedUnit.is_island) {
      map.flyTo({
        center: [selectedUnit.lon, selectedUnit.lat],
        zoom: Math.max(map.getZoom(), 6.2),
        duration: 450,
      });
    }
  }, [selectedUnit]);

  const handleResetView = () => {
    const map = mapRef.current;
    if (!map) return;
    map.flyTo({
      center: DEFAULT_CENTER,
      zoom: DEFAULT_ZOOM,
      duration: 450,
    });
  };

  return (
    <section className="v2-card v2-map-card" aria-label={VI.map.title}>
      <div className="v2-map-toolbar">
        <div className="v2-metric-pills" role="group" aria-label="Lớp hiển thị bản đồ">
          {METRIC_OPTIONS.map((opt) => (
            <button
              key={opt.id}
              type="button"
              className={`v2-metric-btn ${metric === opt.id ? "is-active" : ""}`}
              onClick={() => onMetricChange(opt.id)}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <div className="v2-map-toolbar-right">
          <div className="v2-model-mini" role="group" aria-label={VI.map.modelLabel}>
            <button
              type="button"
              className={`v2-mini-btn ${model === "ecmwf_ifs" ? "is-active" : ""}`}
              onClick={() => onModelChange("ecmwf_ifs")}
            >
              {VI.forecast.modelEcmwf}
            </button>
            <button
              type="button"
              className={`v2-mini-btn ${model === "gfs_seamless" ? "is-active" : ""}`}
              onClick={() => onModelChange("gfs_seamless")}
            >
              {VI.forecast.modelGfs}
            </button>
          </div>
          <button type="button" className="v2-reset-btn" onClick={handleResetView}>
            {VI.map.resetView}
          </button>
        </div>
      </div>

      <div
        className="v2-map-canvas-wrap"
        data-testid="vietnam-map-v2"
        data-zoom={zoomLevel}
        data-selected-unit-id={selectedUnit?.unit_id ?? ""}
      >
        <div ref={mapNodeRef} className="v2-map-canvas" />

        {loading && (
          <div className="v2-map-status-pill">{VI.map.loadingMap}</div>
        )}

        {hoverInfo && (
          <div className="v2-map-hover-card">
            <strong>{hoverInfo.name}</strong>
            <span>
              {hoverInfo.value !== null
                ? `${snapshot?.metric_label_vi ?? ""}: ${
                    metric === "pop_prob" || metric === "us_aqi_max"
                      ? Math.round(hoverInfo.value)
                      : hoverInfo.value.toFixed(1)
                  } ${snapshot?.unit ?? ""}`
                : VI.map.noValue}
            </span>
          </div>
        )}

        {zoomLevel < 7.5 && (
          <div className="v2-map-sea-labels" aria-hidden="true">
            <span className="v2-sea-tag v2-sea-biendong">Biển Đông</span>
          </div>
        )}

        {snapshot && snapshot.color_stops.length > 0 && (
          <div className="v2-map-legend">
            <div className="v2-legend-head">
              <strong>{snapshot.metric_label_vi}</strong>
              <span>
                {snapshot.unit ? `(${snapshot.unit}) • ` : ""}
                {formatFullDateVi(snapshot.date)}
              </span>
            </div>
            <div className="v2-legend-stops">
              {snapshot.color_stops.map((stop) => (
                <span key={`${stop.threshold}-${stop.color}`} className="v2-legend-item">
                  <i className="v2-legend-swatch" style={{ backgroundColor: stop.color }} />
                  <span>{stop.label_vi}</span>
                </span>
              ))}
            </div>
          </div>
        )}
      </div>

      <p className="v2-map-footnote">
        {VI.map.wardHint} • Bản đồ bao gồm Quần đảo Hoàng Sa (Đà Nẵng) &amp; Trường Sa (Khánh Hòa).
      </p>
    </section>
  );
};
