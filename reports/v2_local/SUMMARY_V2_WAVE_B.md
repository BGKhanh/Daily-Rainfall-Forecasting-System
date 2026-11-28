# Báo Cáo Tổng Kết Mini-Task v2.0 — Wave B (FastAPI v2, UI Tiếng Việt, MapLibre GL JS & E2E)

## 1. WP-3: FastAPI Backend v2 (`src/v2/`) & Kiểm Thử Tích Hợp
- **Module mới hoàn toàn tách biệt với v1.0** (`src/api/`, `src/data/`, `src/inference/`, `src/config/` giữ nguyên 100%, không import MLflow/LightGBM/PyTorch):
  - [`src/v2/schemas.py`](../../src/v2/schemas.py): Hợp đồng Pydantic v2 cho `/api/v2/health`, `/api/v2/locations/search`, `/api/v2/map/snapshot`, `/api/v2/forecast/{unit_id}`, `/api/v2/observations`.
  - [`src/v2/store.py`](../../src/v2/store.py): `V2WeatherStore` đọc thuần túy SQLite DDL v4 (`?mode=ro` + `PRAGMA query_only = ON`, `RLock` + cache cho `/api/v2/health` với `PRAGMA quick_check(1)`).
  - [`src/v2/app.py`](../../src/v2/app.py): `create_v2_app()` độc lập, chỉ gắn 5 route `/api/v2/*`.
  - [`tests/v2/test_api_v2.py`](../../tests/v2/test_api_v2.py): `3 passed` (end-to-end fixture, kiểm tra cô lập không import ML/v1, và smoke test trên `data/v2_local/vn_rainfall_v2.db` thật).
- **Cập nhật fallback PoP thực tế (`scripts/v2/update_local_forecast.py`)**: Khi endpoint `/v1/ensemble` (`ecmwf_ifs025`) trên container S3 local trả toàn `None`, script tự động lấy `precipitation_probability_max` từ `/v1/forecast` (`ecmwf_ifs`) quy về `[0..1]` và để `rain_p50/p90/max = NULL` thay vì ghi `0.0` giả (`1,504` dòng, `AVG(pop_prob) = 0.602`).

---

## 2. WP-4: Giao Diện Tiếng Việt 100% + MapLibre GL JS (`frontend/src/`)
- **Bản đồ Vector `$0` không cần tile trả phí**:
  - [`frontend/src/components/VietnamMapV2.tsx`](../../frontend/src/components/VietnamMapV2.tsx): MapLibre GL JS style `version: 8` dùng worker nội bộ (`config.WORKER_URL = maplibre-gl-worker.mjs?url`, `optimizeDeps.exclude: ["maplibre-gl"]` trong `vite.config.ts`) + `topojson-client`.
  - Lớp nền khu vực `sea_neighbors_context.topojson` (Lào, Campuchia, Trung Quốc, Hải Nam...), choropleth `34` tỉnh/thành + `Hoàng Sa` + `Trường Sa`, lazy-load `709` phường đô thị khi chọn tỉnh/phường hoặc `zoom >= 8.5`.
  - 4 lớp phủ số liệu (`Xác suất mưa`, `Lượng mưa`, `Nhiệt độ cao nhất`, `Chất lượng không khí (AQI)`), nút chuyển mô hình (`ECMWF IFS` | `NOAA GFS`), nút `Toàn cảnh Việt Nam`, `touch-action: none` cho cảm ứng mobile 60fps.
- **Tra cứu địa danh & Dự báo**:
  - [`frontend/src/components/LocationSearchV2.tsx`](../../frontend/src/components/LocationSearchV2.tsx): 2 chế độ `Địa chỉ mới` (`post_merger`) và `Địa chỉ cũ` (`pre_merger`), hỗ trợ tìm không dấu (`Quận 1`, `Bình Dương`, `Hải Dương`...), kèm 5 điểm nhanh (`Hà Nội`, `TP. Hồ Chí Minh`, `Đà Nẵng`, `Hoàng Sa`, `Trường Sa`).
  - [`frontend/src/components/ForecastPanelV2.tsx`](../../frontend/src/components/ForecastPanelV2.tsx): Thẻ `Hôm qua`, bảng dự báo `7` ngày (biểu tượng WMO SVG tiếng Việt, % mưa, mm mưa, thanh biên độ nhiệt), thẻ `Chất lượng không khí hôm nay` (dải màu US AQI + PM2.5/PM10/UV) và lưới `Điểm nhấn hôm nay` 2×2 (UV, độ ẩm, gió + mũi tên hướng gió xoay theo góc thực tế, nhiệt độ cảm nhận & giờ mưa).
- **3 Tab bổ sung**:
  - [`frontend/src/components/ObservationsTabV2.tsx`](../../frontend/src/components/ObservationsTabV2.tsx): So sánh 1–3 địa điểm với khoảng thời gian nhanh (`30 ngày`, `90 ngày`, `1 năm`, `5 năm`, tùy chọn ngày), 3 biểu đồ SVG đáp ứng + bảng tổng hợp giai đoạn (**không có nút xuất/tải CSV/JSON**).
  - [`frontend/src/components/SystemLimitsTabV2.tsx`](../../frontend/src/components/SystemLimitsTabV2.tsx) & [`frontend/src/components/AttributionTabV2.tsx`](../../frontend/src/components/AttributionTabV2.tsx): Trình bày rõ phạm vi dữ liệu `01/01/2001–20/11/2026`, độ trễ tái phân tích, lưới biển đảo và giấy phép `CC-BY 4.0` / `Public Domain` / `MapLibre GL JS` hoàn toàn bằng tiếng Việt.

---

## 3. WP-5: Kết Quả Kiểm Chứng Tổng Hợp (5 Tiêu Chí Definition of Done)

| # | Tiêu chí DoD | Kết quả đo thực tế | Trạng thái |
|---|---|---|---|
| 1 | Backend lint & pytest v2 (`ruff`, `pytest tests/v2/test_api_v2.py -v`) | `ruff`: `All checks passed!`; `pytest`: `3 passed in 2.55s` (gồm real DB smoke test trên `vn_rainfall_v2.db` `270.60 MB`, `integrity_check == ok`) | **PASS** |
| 2 | Frontend Unit Tests & Production Build (`vitest`, `tsc -b && vite build`) | `vitest`: `3 passed in 687ms`; `tsc -b && vite build`: `57 modules transformed`, built in `5.35s` (kèm `maplibre-gl-worker-B9FtPRkf.mjs`) | **PASS** |
| 3 | E2E Live Playwright Desktop (`1440×900`, `1920×1080`) & Pre/Post-Merger + Islands + Ward | Kiểm tra sống với `uvicorn` + `vite`: `pre_merger` (`Bình Dương` → `TP.HCM`, `Quận 1` → `TP.HCM`, `Hải Dương` → `Hải Phòng`), `Đà Nẵng`, `Hoàng Sa`, `Trường Sa`, `Phường Sài Gòn`, 4 metric bản đồ, 2 mô hình, 4 tab; tỷ lệ cột trái/phải = `0.486` (`48.6% / 51.4%`); `console_errors = []`, `api_failures = []` | **PASS** |
| 4 | Mobile Viewport (`390×844`) Smooth Touch MapLibre | `touch-action: none` xác nhận qua computed style, không tràn ngang (`scrollWidth <= innerWidth + 2`), thao tác zoom tăng mượt `4.65 -> 5.65` | **PASS** |
| 5 | 100% Tiếng Việt & Cô lập v1.0 | `0` nút Export/Tải xuống, `0` tên cột DB thô (`precipitation_sum`, `us_aqi_max`, `era5_seamless`, `pop_prob`), `0` chữ kỹ thuật (`MLflow`, `CI Runs`, `Active store`); `git diff main` không đụng bất kỳ file v1.0 nào | **PASS** |

- Ảnh kiểm chứng lưu tại `scratch/v2_build/screenshots/` (đã kiểm tra trực quan `desktop_1440_forecast.png`, `desktop_1440_island.png`, `desktop_1440_ward_zoom.png`, `desktop_1440_observations.png`, `desktop_1440_limits.png`, `desktop_1440_attribution.png`, `desktop_1920_forecast.png`, `mobile_390_map.png`, `mobile_390_forecast.png`).
