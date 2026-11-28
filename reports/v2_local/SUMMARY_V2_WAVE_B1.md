# Báo Cáo Tổng Kết Mini-Task v2.0 — Wave B.1 (`Today Hourly DDL v4.1`, MapLibre Polish & 8 Điểm Kiểm Toán)

## 1. Phần 1 — Bổ Sung Dữ Liệu Hourly Hôm Nay (`DDL v4.1`, Ingest & Backend API)
- **Cập nhật Schema [`src/v2/db_schema.py`](../../src/v2/db_schema.py)**: Bổ sung 2 bảng `WITHOUT ROWID` vào `DDL_V4_STATEMENTS`:
  - `weather_hourly_today` (`cell_id`, `hour_of_day` `0..23`, `date_int`, `weather_code`, `precipitation`, `rain`, `precipitation_probability`, `temperature_2m`, `relative_humidity_2m`, `wind_speed_10m`).
  - `air_quality_hourly_today` (`cell_id`, `hour_of_day` `0..23`, `date_int`, `us_aqi`, `pm2_5`, `uv_index`).
- **Cập nhật [`scripts/v2/update_local_forecast.py`](../../scripts/v2/update_local_forecast.py)** (`0` Public API calls):
  - Nạp `weather_hourly_today` cho `443` ô `ecmwf_ifs` × `24` giờ = **`10.632` dòng** từ `http://127.0.0.1:8080/v1/forecast` (`forecast_days=1`, tách riêng `'land'`/`'sea'`).
  - Tái sử dụng payload `cams_global` (`past_days=1, forecast_days=5`) để trích lát cắt `24` giờ ngày hiện tại theo `Asia/Ho_Chi_Minh` (`0` HTTP request cộng thêm) nạp **`3.024` dòng** (`126 × 24`) vào `air_quality_hourly_today`.
  - Kết quả thực tế trên `data/v2_local/vn_rainfall_v2.db`:
    - `weather_hourly_today`: **`10.632` dòng** (`20261128`)
    - `air_quality_hourly_today`: **`3.024` dòng** (`20261128`)
    - Tổng dung lượng `vn_rainfall_v2.db`: **`271.31 MB`** (`< 275 MB`), `PRAGMA integrity_check = ok`, `PRAGMA journal_mode = DELETE`.
- **Cập nhật Backend [`src/v2/schemas.py`](../../src/v2/schemas.py), [`src/v2/store.py`](../../src/v2/store.py), [`src/v2/app.py`](../../src/v2/app.py)**:
  - `GET /api/v2/forecast/{unit_id}` trả thêm `today_hourly: List[HourlyPointV2]` (`24` điểm `00:00..23:00`).
  - `GET /api/v2/map/snapshot` hỗ trợ đủ `5` lớp (`pop_prob`, `precipitation_sum`, `temperature_2m_max`, `us_aqi_max`, `wind_speed_10m_max`), tham số `date_offset=0..6`, trả `available_dates`, thang màu tươi hơn (`#1d4ed8` thay cho `#1e3a8a`) và đầy đủ trường hover tooltip + `wind_direction_10m_dominant`.

---

## 2. Phần 2 & 3 — Giao Diện 24h Hôm Nay & Nâng Cấp Bản Đồ MapLibre GL JS (`$0`)
- **Dải `Diễn biến hôm nay (theo giờ)` ([`ForecastPanelV2.tsx`](../../frontend/src/components/ForecastPanelV2.tsx))**:
  - Đặt ngay dưới thẻ `Hôm qua` và trên `Dự báo 7 ngày tới`, hiển thị đủ `24` thẻ (`00h..23h`) kèm biểu tượng WMO, nhiệt độ, xác suất mưa (`%`), lượng mưa (`mm`) và chấm màu AQI.
  - Tự động căn giữa khung giờ hiện tại theo `Asia/Ho_Chi_Minh` bằng cuộn ngang thuần túy trong strip (`strip.scrollTo`, không kéo cuộn dọc cửa sổ trên Mobile), thẻ hiện tại nổi bật nhãn `"Hiện tại"`, khung giờ đã qua dịu opacity, kèm 2 nút cuộn `◀`/`▶` trên Desktop.
- **Nâng cấp [`VietnamMapV2.tsx`](../../frontend/src/components/VietnamMapV2.tsx)**:
  - **Thủ đô Hà Nội**: Icon ngôi sao vàng/đỏ viền trắng vẽ trên offscreen `<canvas>` (`map.addImage("capital-star", ...)`) kèm nhãn `Hà Nội`, ẩn ở `zoom >= 9.0`.
  - **Floating Hover Tooltip & Highlight viền**: `feature-state` làm sáng viền đơn vị đang rê chuột và hiển thị tooltip nổi bám con trỏ (chống tràn mép) với đầy đủ thời tiết, mưa, nhiệt độ, AQI và gió (`0` API call thêm).
  - **Thanh trượt 7 ngày & `▶ Phát / ⏸ Dừng`**: Chuyển mượt qua `Hôm nay → +6 ngày`, có cache snapshot theo `(metric, model, provinceContextId, date_offset)`.
  - **Phường & Đường bờ biển**: Thang màu xanh dương tươi (`#1d4ed8`), viền `709` phường dùng trắng mảnh `rgba(255, 255, 255, 0.58)`, casing đôi trắng + đậm cho đơn vị đang chọn, `coastal-halo` xanh dịu và nhãn khu vực (`Lào`, `Campuchia`, `Trung Quốc`, `Đảo Hải Nam`, `Vịnh Bắc Bộ`, `Biển Đông`, `Quần đảo Hoàng Sa`, `Quần đảo Trường Sa`).
  - **Lớp phủ thứ 5 `Gió`**: Biểu tượng mũi tên canvas (`map.addImage("wind-arrow", ...)`) xoay theo `wind_direction_10m_dominant` trên nền tốc độ gió (`km/h`).

---

## 3. Phần 4 — Giải Quyết Toàn Bộ 8 Điểm Kiểm Toán Wave B
1. **[`AttributionTabV2.tsx`](../../frontend/src/components/AttributionTabV2.tsx)**: Thay `GADM v4.1` bằng nguồn thực tế **`thanglequoc/vietnamese-provinces-database` (MIT)** cho `34` tỉnh & `709` phường + **`nguyenduy1133/Free-GIS-Data` (Nguyễn Duy Liêm, 2025)** cho Hoàng Sa & Trường Sa; bổ sung thẻ giải thích **`model point` / ô lưới khí tượng**.
2. **[`SystemLimitsTabV2.tsx`](../../frontend/src/components/SystemLimitsTabV2.tsx)**: Sửa độ trễ ERA5 thành **`~7 ngày`**, bổ sung độ phân giải **`~40 km (0,4°)`** của CAMS AQ, nêu rõ **25 năm Daily vs 24h hôm nay**, quy tắc **xã ngoài 709 phường theo tỉnh/TP chủ quản**, và định dạng **`15.633`**.
3. **[`ForecastPanelV2.tsx`](../../frontend/src/components/ForecastPanelV2.tsx)**: Gỡ hoàn toàn dòng `"Tọa độ ... • Độ cao địa hình: ..."` dưới tiêu đề.
4. **Bỏ trùng `Chỉ số UV`**: Giữ `Chỉ số UV` duy nhất tại `Điểm nhấn hôm nay` (thẻ AQI chỉ giữ `PM2.5 trung bình`, `PM2.5 đỉnh ngày`, `PM10 trung bình`).
5. **Bỏ trùng nút chuyển mô hình**: Giữ duy nhất 1 bộ chuyển `ECMWF IFS | NOAA GFS` dùng chung cho cả bản đồ và cột Dự báo.
6. **Đồng bộ 4 tab & sửa CSS active tab ([`vi.ts`](../../frontend/src/i18n/vi.ts), [`styles.css`](../../frontend/src/styles.css))**: Đổi tên thành `Dự báo`, `Truy vấn dữ liệu`, `Giới hạn hệ thống`, `Ghi công & Nguồn dữ liệu`; sửa `:focus`/`:hover` để duy nhất 1 tab đang mở có nền nổi bật.
7. **Tối ưu Header Mobile (`<= 768px`)**: Thanh điều hướng thu về `1` hàng cuộn ngang duy nhất (`flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none`) và `position: static` để không che nội dung khi cuộn.
8. **Tìm kiếm 2 chế độ trên `Truy vấn dữ liệu` ([`ObservationsTabV2.tsx`](../../frontend/src/components/ObservationsTabV2.tsx))**: Bổ sung công tắc `Địa chỉ mới | Địa chỉ cũ` giúp tra cứu *Bình Dương*, *Quận 1*, *Hải Dương* ngay tại màn hình so sánh lịch sử.

---

## 4. Phần 5 — Kết Quả Kiểm Chứng Tổng Hợp
- **Backend (`ruff` + `pytest`)**: `ruff check src/v2 scripts/v2 tests/v2` → `All checks passed!`; `pytest tests/v2/test_api_v2.py -v` → **`3 passed in 1.15s`** (xác nhận `today_hourly` `24` giờ cho tỉnh, phường, `Hoàng Sa`, `Trường Sa` và `/api/v2/map/snapshot?metric=wind_speed_10m_max&date_offset=3`).
- **Frontend (`vitest` + `tsc -b && vite build`)**: `vitest run` → **`3 passed in 573ms`**; `vite build` → **`57 modules transformed`, built in `3.46s`**.
- **Playwright E2E live (`run_e2e_v2_b1.py`)**:
  - `checks`: `hourly_24_and_no_duplicates_ok`, `wind_layer_slider_and_hover_tooltip_ok`, `observations_dual_search_ok`.
  - `console_errors = []`, `api_failures = []`.
  - Bộ `9` ảnh nghiệm thu lưu tại `scratch/v2_build/screenshots_b1/` (`desktop_1440_forecast_hourly.png`, `desktop_1440_map_hover_and_wind.png`, `desktop_1440_ward_zoom_clear.png`, `desktop_1440_observations_dual_search.png`, `desktop_1440_limits_fixed.png`, `desktop_1440_attribution_fixed.png`, `desktop_1920_forecast.png`, `mobile_390_top.png`, `mobile_390_hourly.png`).
