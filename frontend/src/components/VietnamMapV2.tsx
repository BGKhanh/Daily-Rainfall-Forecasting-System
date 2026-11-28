import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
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
  LocationSearchItem,
  MapColorStop,
  MapMetricValue,
  MapOverlayMetric,
  MapSnapshotResponse,
} from "../types/v2";
import { describeWmoCode, formatNum, formatShortDateVi } from "../utils/wmoVi";
import { WeatherIconVi } from "./WeatherIconVi";

if (maplibreConfig) {
  maplibreConfig.WORKER_URL = maplibreWorkerUrl;
}

interface VietnamMapV2Props {
  snapshot: MapSnapshotResponse | null;
  metric: MapOverlayMetric;
  onMetricChange: (metric: MapOverlayMetric) => void;
  dateOffset: number;
  onDateOffsetChange: (nextOffset: number | ((prev: number) => number)) => void;
  selectedUnit: LocationSearchItem | null;
  onSelectUnitId: (unitId: number) => void;
  loading: boolean;
}

const DEFAULT_CENTER: [number, number] = [107.8, 14.7];
const DEFAULT_ZOOM = 4.55;
const WARD_ZOOM_THRESHOLD = 8.5;
const HANOI_COORDS: [number, number] = [105.8542, 21.0285];

const METRIC_OPTIONS: Array<{ id: MapOverlayMetric; label: string }> = [
  { id: "pop_prob", label: VI.map.metricLabels.pop_prob },
  { id: "precipitation_sum", label: VI.map.metricLabels.precipitation_sum },
  { id: "temperature_2m_max", label: VI.map.metricLabels.temperature_2m_max },
  { id: "us_aqi_max", label: VI.map.metricLabels.us_aqi_max },
  { id: "wind_speed_10m_max", label: VI.map.metricLabels.wind_speed_10m_max },
];

interface GeoLabelAnchor {
  id: string;
  label: string;
  lon: number;
  lat: number;
  kind: "capital" | "country" | "sea" | "island";
  minZoom: number;
  maxZoom: number;
}

const GEO_LABELS: GeoLabelAnchor[] = [
  { id: "hanoi", label: "Hà Nội", lon: 105.8542, lat: 21.0285, kind: "capital", minZoom: 3.5, maxZoom: 8.99 },
  { id: "lao", label: "Lào", lon: 102.6, lat: 19.3, kind: "country", minZoom: 3.8, maxZoom: 8.5 },
  { id: "campuchia", label: "Campuchia", lon: 104.8, lat: 12.6, kind: "country", minZoom: 3.8, maxZoom: 8.5 },
  { id: "trungquoc", label: "Trung Quốc", lon: 106.4, lat: 23.8, kind: "country", minZoom: 3.8, maxZoom: 7.5 },
  { id: "hainam", label: "Đảo Hải Nam", lon: 109.7, lat: 19.2, kind: "island", minZoom: 4.2, maxZoom: 8.2 },
  { id: "vinhbacbo", label: "Vịnh Bắc Bộ", lon: 107.8, lat: 19.8, kind: "sea", minZoom: 4.4, maxZoom: 8.2 },
  { id: "biendong", label: "Biển Đông", lon: 113.5, lat: 13.8, kind: "sea", minZoom: 3.8, maxZoom: 8.0 },
  { id: "hoangsa", label: "Quần đảo Hoàng Sa", lon: 112.1, lat: 16.5, kind: "island", minZoom: 4.2, maxZoom: 11.5 },
  { id: "truongsa", label: "Quần đảo Trường Sa", lon: 112.5, lat: 9.2, kind: "island", minZoom: 4.2, maxZoom: 11.5 },
];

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

function createCapitalStarImage(): ImageData {
  const size = 36;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  if (!ctx) return new ImageData(size, size);

  const cx = size / 2;
  const cy = size / 2;
  ctx.beginPath();
  ctx.arc(cx, cy, 13, 0, Math.PI * 2);
  ctx.fillStyle = "#dc2626";
  ctx.fill();
  ctx.lineWidth = 2.4;
  ctx.strokeStyle = "#ffffff";
  ctx.stroke();

  // 5-point gold star
  const outer = 8.2;
  const inner = 3.4;
  ctx.beginPath();
  for (let i = 0; i < 10; i++) {
    const r = i % 2 === 0 ? outer : inner;
    const angle = -Math.PI / 2 + (i * Math.PI) / 5;
    const x = cx + r * Math.cos(angle);
    const y = cy + r * Math.sin(angle);
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }
  ctx.closePath();
  ctx.fillStyle = "#facc15";
  ctx.fill();
  return ctx.getImageData(0, 0, size, size);
}

function createWindArrowImage(): ImageData {
  const size = 32;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d");
  if (!ctx) return new ImageData(size, size);

  const cx = size / 2;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";

  // Crisp white halo behind dark arrow
  ctx.beginPath();
  ctx.moveTo(cx, 4);
  ctx.lineTo(cx, 27);
  ctx.moveTo(cx - 6, 11);
  ctx.lineTo(cx, 4);
  ctx.lineTo(cx + 6, 11);
  ctx.strokeStyle = "#ffffff";
  ctx.lineWidth = 5;
  ctx.stroke();

  ctx.beginPath();
  ctx.moveTo(cx, 4);
  ctx.lineTo(cx, 27);
  ctx.moveTo(cx - 6, 11);
  ctx.lineTo(cx, 4);
  ctx.lineTo(cx + 6, 11);
  ctx.strokeStyle = "#0f172a";
  ctx.lineWidth = 2.5;
  ctx.stroke();

  return ctx.getImageData(0, 0, size, size);
}

function resolveStopColor(
  value: number | null | undefined,
  stops: MapColorStop[],
  fallback = "#dbe4ee"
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
  valueMap: Map<number, MapMetricValue>,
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
    const entry = valueMap.get(uid);
    const val = entry?.value ?? null;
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

function formatSliderDateLabel(isoDate: string | undefined, offset: number): string {
  if (!isoDate) return offset === 0 ? "Hôm nay" : `+${offset} ngày`;
  if (offset === 0) return `Hôm nay • ${formatShortDateVi(isoDate)}`;
  const dt = new Date(`${isoDate}T00:00:00`);
  const weekdays = ["CN", "T2", "T3", "T4", "T5", "T6", "T7"];
  const wd = Number.isNaN(dt.getTime()) ? `+${offset}n` : weekdays[dt.getDay()];
  return `${wd} • ${formatShortDateVi(isoDate)}`;
}

export const VietnamMapV2: React.FC<VietnamMapV2Props> = ({
  snapshot,
  metric,
  onMetricChange,
  dateOffset,
  onDateOffsetChange,
  selectedUnit,
  onSelectUnitId,
  loading,
}) => {
  const mapNodeRef = useRef<HTMLDivElement | null>(null);
  const mapWrapRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const mapLoadedRef = useRef<boolean>(false);
  const hoveredFeatureRef = useRef<{ source: "provinces" | "wards"; id: number } | null>(null);

  const onSelectUnitIdRef = useRef(onSelectUnitId);
  onSelectUnitIdRef.current = onSelectUnitId;

  const [zoomLevel, setZoomLevel] = useState<number>(DEFAULT_ZOOM);
  const [geoRevision, setGeoRevision] = useState<number>(0);
  const [playing, setPlaying] = useState<boolean>(false);
  const [projectedLabels, setProjectedLabels] = useState<
    Array<GeoLabelAnchor & { x: number; y: number }>
  >([]);
  const [hoverState, setHoverState] = useState<{
    x: number;
    y: number;
    entry: MapMetricValue;
    isWard: boolean;
  } | null>(null);

  const provinceEntryMap = useMemo(() => {
    const map = new Map<number, MapMetricValue>();
    if (snapshot) {
      for (const p of snapshot.provinces) {
        map.set(p.unit_id, p);
      }
    }
    return map;
  }, [snapshot]);

  const wardEntryMap = useMemo(() => {
    const map = new Map<number, MapMetricValue>();
    if (snapshot) {
      for (const w of snapshot.wards) {
        map.set(w.unit_id, w);
      }
    }
    return map;
  }, [snapshot]);

  const latestLookupRef = useRef<{
    provinceMap: Map<number, MapMetricValue>;
    wardMap: Map<number, MapMetricValue>;
  }>({ provinceMap: provinceEntryMap, wardMap: wardEntryMap });
  latestLookupRef.current = { provinceMap: provinceEntryMap, wardMap: wardEntryMap };

  const activeProvinceId = useMemo(() => {
    if (!selectedUnit) return null;
    if (selectedUnit.unit_type === "ward") {
      return selectedUnit.parent_province_id;
    }
    return selectedUnit.unit_id;
  }, [selectedUnit]);

  const updateProjectedLabels = useCallback(() => {
    const map = mapRef.current;
    if (!map || !mapLoadedRef.current || typeof map.project !== "function") return;
    const z = map.getZoom();
    const next: Array<GeoLabelAnchor & { x: number; y: number }> = [];
    for (const anchor of GEO_LABELS) {
      if (z < anchor.minZoom || z > anchor.maxZoom) continue;
      const pt = map.project([anchor.lon, anchor.lat]);
      next.push({ ...anchor, x: pt.x, y: pt.y });
    }
    setProjectedLabels(next);
  }, []);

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
      pvSrc.setData(enrichCollection(cachedProvinces, provinceEntryMap, stops, selectedId));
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

    const windSrc = map.getSource("wind-points") as GeoJSONSource | undefined;
    if (windSrc) {
      if (metric === "wind_speed_10m_max" && snapshot) {
        const windFeatures: Array<Feature<Geometry, GeoJsonProperties>> = snapshot.provinces
          .filter((p) => p.wind_direction_10m_dominant !== null && p.wind_direction_10m_dominant !== undefined)
          .map((p) => ({
            type: "Feature",
            id: p.unit_id,
            geometry: { type: "Point", coordinates: [p.lon, p.lat] },
            properties: {
              unit_id: p.unit_id,
              wind_dir: ((p.wind_direction_10m_dominant ?? 0) + 180) % 360,
            },
          }));
        windSrc.setData({ type: "FeatureCollection", features: windFeatures });
      } else {
        windSrc.setData(emptyFc());
      }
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
          enrichCollection(cachedWards, wardEntryMap, stops, selectedId, (feat) => {
            if (zoomLevel >= WARD_ZOOM_THRESHOLD) return true;
            if (!activeProvinceId) return false;
            return Number(feat.properties?.parent_province_id) === activeProvinceId;
          })
        );
      } else {
        wardSrc.setData(emptyFc());
      }
    }

    updateProjectedLabels();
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
          capital: {
            type: "geojson",
            data: {
              type: "FeatureCollection",
              features: [
                {
                  type: "Feature",
                  geometry: { type: "Point", coordinates: HANOI_COORDS },
                  properties: { name: "Hà Nội" },
                },
              ],
            },
          },
          "wind-points": { type: "geojson", data: emptyFc() },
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
            id: "coastal-halo",
            type: "line",
            source: "provinces",
            paint: {
              "line-color": "#38bdf8",
              "line-width": 6,
              "line-blur": 4.5,
              "line-opacity": 0.36,
            },
          },
          {
            id: "provinces-fill",
            type: "fill",
            source: "provinces",
            paint: {
              "fill-color": ["coalesce", ["get", "_fillColor"], "#dbe4ee"],
              "fill-opacity": 0.9,
            },
          },
          {
            id: "provinces-line",
            type: "line",
            source: "provinces",
            paint: {
              "line-color": "#64748b",
              "line-width": 0.85,
            },
          },
          {
            id: "provinces-hover",
            type: "line",
            source: "provinces",
            paint: {
              "line-color": "#0f172a",
              "line-width": [
                "case",
                ["boolean", ["feature-state", "hover"], false],
                2.2,
                0,
              ],
            },
          },
          {
            id: "wards-fill",
            type: "fill",
            source: "wards",
            paint: {
              "fill-color": ["coalesce", ["get", "_fillColor"], "#dbe4ee"],
              "fill-opacity": 0.88,
            },
          },
          {
            id: "wards-line",
            type: "line",
            source: "wards",
            paint: {
              "line-color": "rgba(255, 255, 255, 0.58)",
              "line-width": 0.95,
            },
          },
          {
            id: "wards-hover",
            type: "line",
            source: "wards",
            paint: {
              "line-color": "#0f172a",
              "line-width": [
                "case",
                ["boolean", ["feature-state", "hover"], false],
                2.0,
                0,
              ],
            },
          },
          {
            id: "provinces-selected-outer",
            type: "line",
            source: "provinces",
            filter: ["==", ["get", "_isSelected"], true],
            paint: {
              "line-color": "#ffffff",
              "line-width": 4.0,
            },
          },
          {
            id: "provinces-selected-inner",
            type: "line",
            source: "provinces",
            filter: ["==", ["get", "_isSelected"], true],
            paint: {
              "line-color": "#0f172a",
              "line-width": 2.1,
            },
          },
          {
            id: "wards-selected-outer",
            type: "line",
            source: "wards",
            filter: ["==", ["get", "_isSelected"], true],
            paint: {
              "line-color": "#ffffff",
              "line-width": 3.8,
            },
          },
          {
            id: "wards-selected-inner",
            type: "line",
            source: "wards",
            filter: ["==", ["get", "_isSelected"], true],
            paint: {
              "line-color": "#0f172a",
              "line-width": 2.0,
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
          {
            id: "wind-arrows",
            type: "symbol",
            source: "wind-points",
            layout: {
              "icon-image": "wind-arrow",
              "icon-size": 0.7,
              "icon-rotate": ["get", "wind_dir"],
              "icon-rotation-alignment": "map",
              "icon-allow-overlap": true,
            },
          },
          {
            id: "capital-marker",
            type: "symbol",
            source: "capital",
            maxzoom: 9.0,
            layout: {
              "icon-image": "capital-star",
              "icon-size": 0.72,
              "icon-allow-overlap": true,
            },
          },
        ],
      },
    });

    map.addControl(new NavigationControl({ showCompass: false }), "top-right");
    mapRef.current = map;

    const handleZoom = () => {
      setZoomLevel(Number(map.getZoom().toFixed(2)));
      updateProjectedLabels();
    };
    map.on("zoomend", handleZoom);
    map.on("move", updateProjectedLabels);

    const clearHoverFeatureState = () => {
      const prev = hoveredFeatureRef.current;
      if (prev && typeof map.setFeatureState === "function") {
        map.setFeatureState({ source: prev.source, id: prev.id }, { hover: false });
      }
      hoveredFeatureRef.current = null;
    };

    const pickTopFeature = (point: { x: number; y: number }) => {
      const candidates = map.queryRenderedFeatures([point.x, point.y], {
        layers: ["islands-circle", "wards-fill", "provinces-fill"],
      });
      return candidates[0];
    };

    const handleUnifiedMove = (e: MapLayerMouseEvent) => {
      const feat = pickTopFeature(e.point);
      if (!feat?.properties) {
        clearHoverFeatureState();
        map.getCanvas().style.cursor = "";
        setHoverState(null);
        return;
      }
      const uid = Number(feat.properties.unit_id);
      const isWard = feat.layer?.id === "wards-fill";
      const src: "provinces" | "wards" = isWard ? "wards" : "provinces";
      if (
        !hoveredFeatureRef.current ||
        hoveredFeatureRef.current.source !== src ||
        hoveredFeatureRef.current.id !== uid
      ) {
        clearHoverFeatureState();
        if (Number.isFinite(uid) && uid > 0 && typeof map.setFeatureState === "function") {
          map.setFeatureState({ source: src, id: uid }, { hover: true });
          hoveredFeatureRef.current = { source: src, id: uid };
        }
      }

      map.getCanvas().style.cursor = "pointer";
      const lookup = latestLookupRef.current;
      const entry =
        (isWard ? lookup.wardMap.get(uid) : lookup.provinceMap.get(uid)) ?? {
          unit_id: uid,
          code: String(feat.properties.code ?? ""),
          name_vi: String(feat.properties.name_vi ?? ""),
          unit_type: isWard ? "ward" : "province",
          parent_province_id: null,
          is_island: false,
          value:
            feat.properties._value !== null && feat.properties._value !== undefined
              ? Number(feat.properties._value)
              : null,
          lat: 0,
          lon: 0,
          weather_code: null,
          pop_prob: null,
          precipitation_sum: null,
          temperature_2m_min: null,
          temperature_2m_max: null,
          us_aqi_max: null,
          wind_speed_10m_max: null,
          wind_direction_10m_dominant: null,
        };
      setHoverState({ x: e.point.x, y: e.point.y, entry, isWard });
    };

    const handleUnifiedLeave = () => {
      clearHoverFeatureState();
      map.getCanvas().style.cursor = "";
      setHoverState(null);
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
      if (typeof map.hasImage === "function" && typeof map.addImage === "function") {
        if (!map.hasImage("capital-star")) {
          map.addImage("capital-star", createCapitalStarImage());
        }
        if (!map.hasImage("wind-arrow")) {
          map.addImage("wind-arrow", createWindArrowImage());
        }
      }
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
      map.off("move", updateProjectedLabels);
      map.remove();
      mapRef.current = null;
    };
  }, [updateProjectedLabels]);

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

  useEffect(() => {
    latestSyncRef.current();
  }, [snapshot, metric, provinceEntryMap, wardEntryMap, selectedUnit, activeProvinceId, zoomLevel, geoRevision]);

  // 7-day forecast playback timer (~1.1s per step)
  useEffect(() => {
    if (!playing) return;
    const timer = window.setInterval(() => {
      onDateOffsetChange((prev) => (prev + 1) % 7);
    }, 1100);
    return () => window.clearInterval(timer);
  }, [playing, onDateOffsetChange]);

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

  // Clamp hover tooltip inside map wrap so it never clips off right/bottom
  const tooltipStyle = useMemo(() => {
    if (!hoverState) return undefined;
    const wrapW = mapWrapRef.current?.clientWidth ?? 560;
    const wrapH = mapWrapRef.current?.clientHeight ?? 560;
    const left = Math.min(Math.max(10, hoverState.x + 14), Math.max(10, wrapW - 236));
    const top = Math.min(Math.max(10, hoverState.y + 14), Math.max(10, wrapH - 142));
    return { left, top };
  }, [hoverState]);

  const availableDates = snapshot?.available_dates ?? [];
  const activeDateIso = availableDates[dateOffset] ?? snapshot?.date;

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

        <button type="button" className="v2-reset-btn" onClick={handleResetView}>
          {VI.map.resetView}
        </button>
      </div>

      <div
        ref={mapWrapRef}
        className="v2-map-canvas-wrap"
        data-testid="vietnam-map-v2"
        data-zoom={zoomLevel}
        data-date-offset={dateOffset}
        data-selected-unit-id={selectedUnit?.unit_id ?? ""}
      >
        <div ref={mapNodeRef} className="v2-map-canvas" />

        {loading && <div className="v2-map-status-pill">{VI.map.loadingMap}</div>}

        <div className="v2-map-labels-overlay" aria-hidden="true">
          {projectedLabels.map((lbl) => (
            <span
              key={lbl.id}
              className={`v2-geo-label v2-geo-label--${lbl.kind}`}
              style={{ left: `${lbl.x.toFixed(1)}px`, top: `${lbl.y.toFixed(1)}px` }}
            >
              {lbl.label}
            </span>
          ))}
        </div>

        {hoverState && (
          <div className="v2-map-floating-tooltip" style={tooltipStyle}>
            <div className="v2-tip-title">
              <strong>{hoverState.entry.name_vi}</strong>
              {hoverState.isWard && <span className="v2-tip-tag">Phường</span>}
            </div>
            <div className="v2-tip-wx">
              <WeatherIconVi code={hoverState.entry.weather_code} size={18} />
              <span>{describeWmoCode(hoverState.entry.weather_code).labelVi}</span>
            </div>
            <div className="v2-tip-grid">
              <span>Xác suất mưa:</span>
              <strong>
                {hoverState.entry.pop_prob != null ? `${Math.round(hoverState.entry.pop_prob)}%` : "--"}
              </strong>
              <span>Lượng mưa:</span>
              <strong>{formatNum(hoverState.entry.precipitation_sum, 1)} mm</strong>
              <span>Nhiệt độ:</span>
              <strong>
                {formatNum(hoverState.entry.temperature_2m_min, 0)}° –{" "}
                {formatNum(hoverState.entry.temperature_2m_max, 0)}°C
              </strong>
              <span>AQI:</span>
              <strong>{hoverState.entry.us_aqi_max ?? "--"}</strong>
              {metric === "wind_speed_10m_max" && (
                <>
                  <span>Gió cực đại:</span>
                  <strong>
                    {formatNum(hoverState.entry.wind_speed_10m_max, 1)} km/h (
                    {hoverState.entry.wind_direction_10m_dominant ?? "--"}°)
                  </strong>
                </>
              )}
            </div>
          </div>
        )}

        {snapshot && snapshot.color_stops.length > 0 && (
          <div className="v2-map-legend">
            <div className="v2-legend-head">
              <strong>{snapshot.metric_label_vi}</strong>
              <span>
                {snapshot.unit ? `(${snapshot.unit}) • ` : ""}
                {formatShortDateVi(snapshot.date)}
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

      <div className="v2-time-player" aria-label="Điều khiển mốc thời gian 7 ngày">
        <button
          type="button"
          className={`v2-play-btn ${playing ? "is-playing" : ""}`}
          onClick={() => setPlaying((p) => !p)}
        >
          {playing ? "⏸ Dừng" : "▶ Phát"}
        </button>

        <input
          type="range"
          min={0}
          max={6}
          step={1}
          value={dateOffset}
          onChange={(e) => {
            setPlaying(false);
            onDateOffsetChange(Number(e.target.value));
          }}
          className="v2-time-slider"
          aria-label="Chọn ngày dự báo trên bản đồ"
        />

        <span className="v2-time-date-pill">
          {formatSliderDateLabel(activeDateIso, dateOffset)}
        </span>
      </div>

      <p className="v2-map-footnote">
        {VI.map.wardHint} • Bản đồ bao gồm Quần đảo Hoàng Sa (Đà Nẵng) &amp; Trường Sa (Khánh Hòa).
      </p>
    </section>
  );
};
