import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

// Mock MapLibre GL JS & CSS cleanly for jsdom tests
vi.mock("maplibre-gl/dist/maplibre-gl.css", () => ({}));
vi.mock("maplibre-gl/dist/maplibre-gl-worker.mjs?url", () => ({ default: "mock-worker.mjs" }));
vi.mock("maplibre-gl", () => {
  class MockGeoJSONSource {
    setData = vi.fn();
  }
  class MockMap {
    private handlers: Record<string, Array<(...args: unknown[]) => void>> = {};
    private sources: Record<string, MockGeoJSONSource> = {
      neighbors: new MockGeoJSONSource(),
      provinces: new MockGeoJSONSource(),
      wards: new MockGeoJSONSource(),
      islands: new MockGeoJSONSource(),
    };
    addControl = vi.fn();
    flyTo = vi.fn();
    getZoom = vi.fn(() => 4.65);
    getCanvas = vi.fn(() => ({ style: { cursor: "" } }));
    getSource = vi.fn((id: string) => this.sources[id]);
    queryRenderedFeatures = vi.fn(() => []);
    on = vi.fn((event: string, ...args: unknown[]) => {
      const cb = args[args.length - 1] as (...a: unknown[]) => void;
      this.handlers[event] = this.handlers[event] ?? [];
      this.handlers[event].push(cb);
      if (event === "load") {
        setTimeout(() => cb(), 0);
      }
    });
    off = vi.fn();
    remove = vi.fn();
  }
  class MockNavigationControl {}
  return {
    default: {
      Map: MockMap,
      NavigationControl: MockNavigationControl,
      config: { WORKER_URL: "" },
    },
    Map: MockMap,
    NavigationControl: MockNavigationControl,
    config: { WORKER_URL: "" },
  };
});

import App from "../App";
import type {
  ForecastV2Response,
  HealthV2Response,
  LocationSearchItem,
  MapSnapshotResponse,
  ObservationsV2Response,
} from "../types/v2";

const HCMC_UNIT: LocationSearchItem = {
  unit_id: 29,
  code: "VN_P_29",
  name_vi: "Thành phố Hồ Chí Minh",
  unit_type: "province",
  parent_province_id: null,
  parent_province_name_vi: null,
  lat: 10.78,
  lon: 106.7,
  elevation_m: 8,
  is_island: false,
  legacy_name_vi: null,
  legacy_level: null,
  mapping_note: null,
};

const BINH_DUONG_LEGACY: LocationSearchItem = {
  ...HCMC_UNIT,
  legacy_name_vi: "Tỉnh Bình Dương",
  legacy_level: "province",
  mapping_note: "Sáp nhập 2025",
};

const MOCK_HEALTH: HealthV2Response = {
  status: "ok",
  integrity_check: "ok",
  admin_units_count: 745,
  provinces_and_islands_count: 36,
  wards_count: 709,
  aliases_count: 15637,
  history_start_date: "2001-01-01",
  history_end_date: "2026-11-18",
  forecast_start_date: "2026-11-19",
  forecast_end_date: "2026-11-25",
  aq_start_date: "2013-01-01",
  aq_end_date: "2026-11-25",
};

const MOCK_SNAPSHOT: MapSnapshotResponse = {
  metric: "pop_prob",
  metric_label_vi: "Xác suất mưa",
  unit: "%",
  model: "ecmwf_ifs",
  date: "2026-11-19",
  color_stops: [
    { threshold: 0, color: "#e2e8f0", label_vi: "0%" },
    { threshold: 50, color: "#38bdf8", label_vi: "50%" },
    { threshold: 80, color: "#0369a1", label_vi: "80%+" },
  ],
  provinces: [
    {
      unit_id: 29,
      code: "VN_P_29",
      name_vi: "Thành phố Hồ Chí Minh",
      unit_type: "province",
      parent_province_id: null,
      is_island: false,
      value: 75,
      lat: 10.78,
      lon: 106.7,
    },
  ],
  wards: [],
};

const MOCK_FORECAST: ForecastV2Response = {
  unit: HCMC_UNIT,
  model: "ecmwf_ifs",
  yesterday: {
    date: "2026-11-18",
    data_stage: "archive",
    weather_code: 63,
    precipitation_sum: 14.2,
    temperature_2m_min: 24.5,
    temperature_2m_max: 31.8,
    pop_prob: null,
  },
  daily_7d: [
    {
      date: "2026-11-19",
      weekday_vi: "Thứ Năm",
      weather_code: 80,
      pop_prob: 75,
      precipitation_sum: 12.4,
      rain_p50: 9.0,
      rain_p90: 21.5,
      rain_max: 29.0,
      temperature_2m_min: 25.0,
      temperature_2m_max: 32.5,
    },
    {
      date: "2026-11-20",
      weekday_vi: "Thứ Sáu",
      weather_code: 2,
      pop_prob: 20,
      precipitation_sum: 0.4,
      rain_p50: 0.2,
      rain_p90: 1.5,
      rain_max: 2.0,
      temperature_2m_min: 24.8,
      temperature_2m_max: 33.1,
    },
  ],
  air_quality_today: {
    date: "2026-11-19",
    us_aqi_max: 72,
    aqi_category_vi: "Trung bình",
    aqi_color_hex: "#eab308",
    pm2_5_mean: 21.4,
    pm2_5_max: 31.2,
    pm10_mean: 36.8,
    uv_index_max: 8.4,
    uv_category_vi: "Rất cao",
  },
  today_highlights: {
    uv_index_max: 8.4,
    uv_category_vi: "Rất cao",
    relative_humidity_2m_mean: 78,
    humidity_label_vi: "Ẩm",
    wind_speed_10m_max: 19.5,
    wind_gusts_10m_max: 33.2,
    wind_direction_10m_dominant: 135,
    wind_direction_cardinal_vi: "Đông Nam",
    apparent_temperature_max: 36.2,
    precipitation_hours: 3.0,
  },
};

const MOCK_OBS: ObservationsV2Response = {
  start_date: "2026-10-20",
  end_date: "2026-11-18",
  metrics: ["rain", "temp", "humidity", "wind", "aq", "uv"],
  series: [
    {
      location: HCMC_UNIT,
      rows: [
        {
          date: "2026-11-17",
          data_stage: "archive",
          weather_code: 3,
          precipitation_sum: 4.5,
          rain_sum: 4.5,
          precipitation_hours: 1,
          temperature_2m_max: 32.0,
          temperature_2m_min: 24.2,
          apparent_temperature_max: 35.1,
          relative_humidity_2m_mean: 79,
          wind_speed_10m_max: 15.0,
          wind_gusts_10m_max: 25.0,
          wind_direction_10m_dominant: 120,
          us_aqi_max: 68,
          pm2_5_mean: 18.0,
          pm10_mean: 29.0,
          uv_index_max: 7.5,
        },
        {
          date: "2026-11-18",
          data_stage: "archive",
          weather_code: 63,
          precipitation_sum: 14.2,
          rain_sum: 14.2,
          precipitation_hours: 3,
          temperature_2m_max: 31.8,
          temperature_2m_min: 24.5,
          apparent_temperature_max: 34.8,
          relative_humidity_2m_mean: 82,
          wind_speed_10m_max: 17.5,
          wind_gusts_10m_max: 28.0,
          wind_direction_10m_dominant: 130,
          us_aqi_max: 62,
          pm2_5_mean: 16.5,
          pm10_mean: 26.0,
          uv_index_max: 6.8,
        },
      ],
      summary: {
        days_count: 2,
        total_precip_mm: 18.7,
        rain_days_ge_1mm: 2,
        max_daily_rain_mm: 14.2,
        max_daily_rain_date: "2026-11-18",
        max_temp_c: 32.0,
        min_temp_c: 24.2,
        max_aqi: 68,
        max_uv: 7.5,
      },
    },
  ],
};

function makeJsonResponse(payload: unknown): Response {
  return {
    ok: true,
    status: 200,
    json: async () => payload,
    text: async () => JSON.stringify(payload),
  } as unknown as Response;
}

describe("Vietnamese Weather Console v2.0", () => {
  beforeEach(() => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/api/v2/health")) return makeJsonResponse(MOCK_HEALTH);
      if (url.includes("/api/v2/locations/search")) {
        if (url.includes("mode=pre_merger")) {
          return makeJsonResponse({
            mode: "pre_merger",
            query: "Bình Dương",
            total: 1,
            results: [BINH_DUONG_LEGACY],
          });
        }
        return makeJsonResponse({
          mode: "post_merger",
          query: "Thành phố Hồ Chí Minh",
          total: 1,
          results: [HCMC_UNIT],
        });
      }
      if (url.includes("/api/v2/map/snapshot")) return makeJsonResponse(MOCK_SNAPSHOT);
      if (url.includes("/api/v2/forecast/")) return makeJsonResponse(MOCK_FORECAST);
      if (url.includes("/api/v2/observations")) return makeJsonResponse(MOCK_OBS);
      return makeJsonResponse({ type: "Topology", objects: {} });
    });
  });

  it("renders 100% Vietnamese UI without forbidden technical or export labels", async () => {
    render(<App />);

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Thành phố Hồ Chí Minh" })).toBeInTheDocument();
    });

    expect(screen.getByText("Dự báo 7 ngày tới")).toBeInTheDocument();
    expect(screen.getByText("Chất lượng không khí hôm nay")).toBeInTheDocument();
    expect(screen.getByText(/Đông Nam/)).toBeInTheDocument();

    const bodyText = document.body.textContent ?? "";
    const forbidden = [
      "precipitation_sum",
      "us_aqi_max",
      "era5_seamless",
      "MLflow",
      "CI Runs",
      "Active store",
      "Retrospective archive replay",
      "Export CSV",
      "Export JSON",
      "Xuất CSV",
    ];
    for (const token of forbidden) {
      expect(bodyText).not.toContain(token);
    }
  });

  it("supports switching search mode to Địa chỉ cũ and selecting pre-merger province", async () => {
    render(<App />);
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Thành phố Hồ Chí Minh" })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Địa chỉ cũ" }));
    const input = screen.getByLabelText("Tìm kiếm địa điểm");
    fireEvent.change(input, { target: { value: "Bình Dương" } });

    await waitFor(() => {
      expect(screen.getByText("Tỉnh Bình Dương")).toBeInTheDocument();
    });
  });

  it("renders Quan trắc lịch sử tab without any download/export button", async () => {
    render(<App />);
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Thành phố Hồ Chí Minh" })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Quan trắc lịch sử" }));

    await waitFor(() => {
      expect(screen.getByText("Bảng tổng hợp giai đoạn")).toBeInTheDocument();
    });

    const buttons = screen.getAllByRole("button");
    for (const btn of buttons) {
      expect(btn.textContent ?? "").not.toMatch(/export|tải xuống|xuất/i);
    }
  });
});
