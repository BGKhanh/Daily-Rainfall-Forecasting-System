import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";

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
    fitBounds = vi.fn();
    getContainer = vi.fn(() => ({ clientWidth: 640 }));
    getZoom = vi.fn(() => 4.55);
    getCanvas = vi.fn(() => ({ style: { cursor: "" } }));
    getSource = vi.fn((id: string) => this.sources[id]);
    queryRenderedFeatures = vi.fn(() => []);
    hasImage = vi.fn(() => true);
    addImage = vi.fn();
    project = vi.fn(() => ({ x: 120, y: 120 }));
    setFeatureState = vi.fn();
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
  HourlyObservationsV2Response,
  LocationSearchItem,
  MapSnapshotResponse,
  ObservationsV2Response,
} from "../types/v2";

const HCMC_UNIT: LocationSearchItem = {
  unit_id: 29,
  code: "79",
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

const SAI_GON_WARD: LocationSearchItem = {
  unit_id: 37,
  code: "26734",
  name_vi: "Phường Sài Gòn",
  unit_type: "ward",
  parent_province_id: 29,
  parent_province_name_vi: "Thành phố Hồ Chí Minh",
  lat: 10.775,
  lon: 106.701,
  elevation_m: 8,
  is_island: false,
  legacy_name_vi: null,
  legacy_level: null,
  mapping_note: null,
};

const HANOI_UNIT: LocationSearchItem = {
  unit_id: 2,
  code: "01",
  name_vi: "Thành phố Hà Nội",
  unit_type: "province",
  parent_province_id: null,
  parent_province_name_vi: null,
  lat: 21.0285,
  lon: 105.8542,
  elevation_m: 19,
  is_island: false,
  legacy_name_vi: null,
  legacy_level: null,
  mapping_note: null,
};

const UNIT_CATALOG: Record<number, LocationSearchItem> = {
  29: HCMC_UNIT,
  37: SAI_GON_WARD,
  2: HANOI_UNIT,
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
  date: "2026-11-28",
  date_offset: 0,
  available_dates: [
    "2026-11-28",
    "2026-11-29",
    "2026-11-30",
    "2026-12-01",
    "2026-12-02",
    "2026-12-03",
    "2026-12-04",
  ],
  color_stops: [
    { threshold: 0, color: "#f1f5f9", label_vi: "0%" },
    { threshold: 50, color: "#38bdf8", label_vi: "50%" },
    { threshold: 90, color: "#1d4ed8", label_vi: "90%+" },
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
      weather_code: 80,
      pop_prob: 75,
      precipitation_sum: 12.4,
      temperature_2m_min: 25.0,
      temperature_2m_max: 32.5,
      us_aqi_max: 72,
      wind_speed_10m_max: 19.5,
      wind_direction_10m_dominant: 135,
    },
  ],
  wards: [],
};

const MOCK_FORECAST: ForecastV2Response = {
  unit: HCMC_UNIT,
  model: "ecmwf_ifs",
  yesterday: {
    date: "2026-11-27",
    data_stage: "archive",
    weather_code: 63,
    precipitation_sum: 14.2,
    temperature_2m_min: 24.5,
    temperature_2m_max: 31.8,
    pop_prob: null,
  },
  today_hourly: Array.from({ length: 24 }, (_, hr) => ({
    hour_of_day: hr,
    hour_label: `${String(hr).padStart(2, "0")}:00`,
    date: "2026-11-28",
    weather_code: hr >= 14 ? 80 : 2,
    precipitation_probability: hr >= 14 ? 75 : 20,
    precipitation_mm: hr >= 14 ? 2.1 : 0.0,
    rain_mm: hr >= 14 ? 2.1 : 0.0,
    temperature_c: 25 + (hr % 10),
    relative_humidity_pct: 76,
    wind_speed_kmh: 12.0,
    us_aqi: 68,
    pm2_5: 19.4,
    uv_index: hr >= 10 && hr <= 15 ? 7.5 : 0.4,
  })),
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
        avg_aqi: 65.0,
        max_aqi: 68,
        max_uv: 7.5,
        max_wind_kmh: 17.5,
      },
    },
  ],
};

function buildDynamicObsResponse(unitIds: number[]): ObservationsV2Response {
  return {
    ...MOCK_OBS,
    series: unitIds.map((uid, idx) => {
      const base = MOCK_OBS.series[0];
      const loc = UNIT_CATALOG[uid] ?? HCMC_UNIT;
      return {
        ...base,
        location: loc,
        summary: {
          ...base.summary,
          total_precip_mm: Number((18.7 + idx * 3.1).toFixed(1)),
          avg_aqi: Number((65 + idx * 7.5).toFixed(1)),
          max_aqi: 68 + idx * 10,
        },
      };
    }),
  };
}

function buildDynamicHourlyObsResponse(unitIds: number[]): HourlyObservationsV2Response {
  return {
    date: "2026-11-28",
    series: unitIds.map((uid, idx) => ({
      location: UNIT_CATALOG[uid] ?? HCMC_UNIT,
      rows: MOCK_FORECAST.today_hourly.map((pt) => ({
        ...pt,
        precipitation_mm: Number(((pt.precipitation_mm ?? 0) + idx * 0.4).toFixed(1)),
        temperature_c: Number(((pt.temperature_c ?? 26) - idx * 1.5).toFixed(1)),
        us_aqi: (pt.us_aqi ?? 60) + idx * 9,
      })),
      summary: {
        hours_count: 24,
        total_precip_mm: Number((21.0 + idx * 4.2).toFixed(1)),
        rain_hours_count: 10,
        max_hourly_rain_mm: 2.9,
        max_hourly_rain_label: "14:00",
        max_pop_pct: 75,
        min_temp_c: 22.0,
        max_temp_c: 32.0,
        avg_aqi: 68.0 + idx * 9,
        max_aqi: 74 + idx * 9,
        max_uv: 7.5,
        max_wind_kmh: 14.0 + idx * 2,
      },
    })),
  };
}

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
    vi.restoreAllMocks();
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
        const parsedSearch = new URL(url, "http://127.0.0.1");
        const qMatch = (parsedSearch.searchParams.get("q") ?? "").toLowerCase();
        if (qMatch.includes("sài gòn") || qMatch.includes("sai gon")) {
          return makeJsonResponse({
            mode: "post_merger",
            query: "Sài Gòn",
            total: 1,
            results: [SAI_GON_WARD],
          });
        }
        if (qMatch.includes("hà nội") || qMatch.includes("ha noi")) {
          return makeJsonResponse({
            mode: "post_merger",
            query: "Hà Nội",
            total: 1,
            results: [HANOI_UNIT],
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
      if (url.includes("/api/v2/observations/hourly")) {
        const parsed = new URL(url, "http://127.0.0.1");
        const ids = (parsed.searchParams.get("unit_ids") ?? "29")
          .split(",")
          .map((x) => Number(x))
          .filter(Number.isFinite);
        return makeJsonResponse(buildDynamicHourlyObsResponse(ids));
      }
      if (url.includes("/api/v2/observations")) {
        const parsed = new URL(url, "http://127.0.0.1");
        const ids = (parsed.searchParams.get("unit_ids") ?? "29")
          .split(",")
          .map((x) => Number(x))
          .filter(Number.isFinite);
        return makeJsonResponse(buildDynamicObsResponse(ids));
      }
      return makeJsonResponse({ type: "Topology", objects: {} });
    });
  });

  it("renders 100% Vietnamese UI without forbidden subtitle, slider, coordinate, duplicate, or export labels", async () => {
    render(<App />);

    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Thành phố Hồ Chí Minh" })).toBeInTheDocument();
    });

    expect(screen.queryByText(/63 → 34 tỉnh thành/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Phát/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("slider")).not.toBeInTheDocument();

    expect(screen.getByText("Diễn biến hôm nay (theo giờ)")).toBeInTheDocument();
    expect(screen.getByText("Dự báo 7 ngày tới")).toBeInTheDocument();
    expect(screen.getByText("Chất lượng không khí hôm nay")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Gió" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Lịch sử thời tiết" })).toBeInTheDocument();
    expect(screen.getByText(/Đông Nam/)).toBeInTheDocument();
    expect(screen.queryByText(/Tọa độ/)).not.toBeInTheDocument();

    // Verify single model toggle and non-duplicated UV
    expect(screen.getAllByRole("button", { name: "ECMWF IFS" })).toHaveLength(1);
    expect(screen.getAllByText("Chỉ số UV")).toHaveLength(1);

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

  it("renders Lịch sử thời tiết (1 primary + KPIs by default) & Ghi công & Nguồn dữ liệu cleanly", async () => {
    render(<App />);
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Thành phố Hồ Chí Minh" })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Lịch sử thời tiết" }));

    await waitFor(() => {
      expect(screen.getByRole("heading", { level: 1, name: "Lịch sử thời tiết" })).toBeInTheDocument();
      expect(screen.getByText("Tổng lượng mưa")).toBeInTheDocument();
    });

    expect(
      screen.getByRole("button", { name: "+ So sánh với địa phương khác (tối đa 3)" })
    ).toBeInTheDocument();
    expect(screen.getByText("Số ngày có mưa (≥ 1 mm)")).toBeInTheDocument();
    expect(screen.getByText("AQI trung bình / đỉnh")).toBeInTheDocument();

    const buttons = screen.getAllByRole("button");
    for (const btn of buttons) {
      expect(btn.textContent ?? "").not.toMatch(/export|tải xuống|xuất/i);
    }

    fireEvent.click(screen.getByRole("button", { name: "Ghi công & Nguồn dữ liệu" }));
    await waitFor(() => {
      expect(screen.getByText(/thanglequoc\/vietnamese-provinces-database/)).toBeInTheDocument();
    });
    expect(screen.getByText(/nguyenduy1133\/Free-GIS-Data/)).toBeInTheDocument();
  });

  it("preserves all 3 units [TP.HCM, Phường Sài Gòn, Hà Nội] on comparison & 24h hourly mode", async () => {
    render(<App />);
    await waitFor(() => {
      expect(screen.getByRole("heading", { name: "Thành phố Hồ Chí Minh" })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Lịch sử thời tiết" }));
    await waitFor(() => {
      expect(screen.getByText("Tổng lượng mưa")).toBeInTheDocument();
    });

    // Open secondary comparison drawer
    fireEvent.click(screen.getByRole("button", { name: "+ So sánh với địa phương khác (tối đa 3)" }));

    const compareInput = screen.getByLabelText("Tìm thêm tỉnh/thành phố hoặc phường để so sánh...");
    fireEvent.change(compareInput, { target: { value: "Sài Gòn" } });
    await waitFor(() => {
      expect(screen.getByText("Phường Sài Gòn")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /Phường Sài Gòn/ }));

    fireEvent.change(compareInput, { target: { value: "Hà Nội" } });
    await waitFor(() => {
      expect(screen.getByText("Thành phố Hà Nội")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByRole("button", { name: /Thành phố Hà Nội/ }));

    // Assert all 3 units preserved (TP.HCM was NOT dropped!), input disabled, notice visible
    await waitFor(() => {
      expect(
        screen.getByText("Đã chọn tối đa 3 địa điểm — hãy bỏ bớt 1 địa điểm trước khi thêm mới")
      ).toBeInTheDocument();
    });
    expect(compareInput).toBeDisabled();
    expect(screen.getByText("Đang chọn 3/3 địa điểm")).toBeInTheDocument();
    expect(screen.getByLabelText("Xóa Thành phố Hồ Chí Minh")).toBeInTheDocument();
    expect(screen.getByLabelText("Xóa Phường Sài Gòn")).toBeInTheDocument();
    expect(screen.getByLabelText("Xóa Thành phố Hà Nội")).toBeInTheDocument();

    // All 4 daily charts must show 3 legend items
    const dailyLegends = screen.getAllByRole("list");
    expect(dailyLegends).toHaveLength(4);
    for (const legend of dailyLegends) {
      expect(within(legend).getAllByRole("listitem")).toHaveLength(3);
    }

    // Switch to 24h hourly mode and assert /api/v2/observations/hourly?unit_ids=29,37,2 is called & 4 charts show 3 series
    fireEvent.click(screen.getByRole("button", { name: "Theo giờ (Hôm nay 24h)" }));
    await waitFor(() => {
      expect(screen.getByText("Lượng mưa (mm) & Xác suất mưa (%)")).toBeInTheDocument();
      const hourlyLegends = screen.getAllByRole("list");
      expect(hourlyLegends).toHaveLength(4);
      for (const legend of hourlyLegends) {
        expect(within(legend).getAllByRole("listitem")).toHaveLength(3);
      }
    });

    const fetchCalls = vi.mocked(globalThis.fetch).mock.calls.map((c) => String(c[0]));
    expect(
      fetchCalls.some((u) => u.includes("/api/v2/observations/hourly") && u.includes("29%2C37%2C2"))
    ).toBe(true);
  });
});
