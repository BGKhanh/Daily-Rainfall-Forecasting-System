import type {
  ForecastModelId,
  ForecastV2Response,
  HealthV2Response,
  HourlyObservationsV2Response,
  LocationSearchResponse,
  MapOverlayMetric,
  MapSnapshotResponse,
  ObservationsV2Response,
  SearchMode,
} from "../types/v2";

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

function buildUrl(path: string, params?: Record<string, string | number | undefined>): string {
  const qs = new URLSearchParams();
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      if (v !== undefined && v !== "") {
        qs.set(k, String(v));
      }
    }
  }
  const query = qs.toString();
  return `${API_BASE}${path}${query ? `?${query}` : ""}`;
}

async function fetchJson<T>(url: string, signal?: AbortSignal): Promise<T> {
  const res = await fetch(url, {
    headers: { Accept: "application/json" },
    signal,
  });
  if (!res.ok) {
    const detail = await res.text().catch(() => "");
    throw new Error(`HTTP ${res.status}: ${detail || res.statusText}`);
  }
  return (await res.json()) as T;
}

export function fetchHealthV2(signal?: AbortSignal): Promise<HealthV2Response> {
  return fetchJson<HealthV2Response>(buildUrl("/api/v2/health"), signal);
}

export function searchLocationsV2(
  q: string,
  mode: SearchMode,
  limit = 20,
  signal?: AbortSignal
): Promise<LocationSearchResponse> {
  return fetchJson<LocationSearchResponse>(
    buildUrl("/api/v2/locations/search", { q, mode, limit }),
    signal
  );
}

export function fetchMapSnapshotV2(
  metric: MapOverlayMetric,
  model: ForecastModelId,
  provinceId?: number | null,
  dateOffset = 0,
  signal?: AbortSignal
): Promise<MapSnapshotResponse> {
  return fetchJson<MapSnapshotResponse>(
    buildUrl("/api/v2/map/snapshot", {
      metric,
      model,
      province_id: provinceId ?? undefined,
      date_offset: dateOffset,
    }),
    signal
  );
}

export function fetchForecastV2(
  unitId: number,
  model: ForecastModelId,
  signal?: AbortSignal
): Promise<ForecastV2Response> {
  return fetchJson<ForecastV2Response>(
    buildUrl(`/api/v2/forecast/${unitId}`, { model }),
    signal
  );
}

export function fetchObservationsV2(
  unitIds: number[],
  startDate: string,
  endDate: string,
  metrics: string[] = ["rain", "temp", "humidity", "wind", "aq", "uv"],
  signal?: AbortSignal
): Promise<ObservationsV2Response> {
  return fetchJson<ObservationsV2Response>(
    buildUrl("/api/v2/observations", {
      unit_ids: unitIds.join(","),
      start_date: startDate,
      end_date: endDate,
      metrics: metrics.join(","),
    }),
    signal
  );
}

export function fetchObservationsHourlyV2(
  unitIds: number[],
  signal?: AbortSignal
): Promise<HourlyObservationsV2Response> {
  return fetchJson<HourlyObservationsV2Response>(
    buildUrl("/api/v2/observations/hourly", {
      unit_ids: unitIds.join(","),
    }),
    signal
  );
}
