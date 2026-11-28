# Báo Cáo Tổng Kết Mini-Task v2.0 — Wave B.2 (`Lịch sử thời tiết`, Hourly 24h & Chuẩn Hóa Tên 3 Tỉnh)

## 1. Bảng Đối Chiếu DoD (Definition of Done)

| Hạng mục | Yêu cầu chi tiết | Trạng thái | Bằng chứng thực tế |
| :--- | :--- | :--- | :--- |
| **WP-B2.1** | Tạo `patch_province_prefixes.sql` (`BEGIN TRANSACTION...COMMIT`), sửa `22` Quảng Ninh, `24` Bắc Ninh, `75` Đồng Nai thành `"Tỉnh ..."` (`admin_units`, phường con, `location_aliases.mapping_note`), giữ nguyên `legacy_name_vi` | **Đạt** | Chạy `patch_province_prefixes.sql` **2 lần liên tiếp** trên `data/v2_local/vn_rainfall_v2.db`: `PRAGMA integrity_check = ok`, đúng `6` TP TW (`01, 31, 46, 48, 79, 92`), `0` `mapping_note` sai, `legacy_tp = 28` giữ nguyên |
| **WP-B2.1** | Đồng bộ 3 tệp `frontend/public/map_v2/` & chống hồi quy trong `build_geo_and_aliases.py` | **Đạt** | `vn_provinces_34_and_islands.topojson`, `vn_urban_wards_709.topojson`, `locations_search_index.json` còn `0` chuỗi sai; `CENTRAL_CITY_CODES` + `normalize_province_name_vi()` trong [`build_geo_and_aliases.py`](../../scripts/v2/build_geo_and_aliases.py) |
| **WP-B2.2** | Backend `avg_aqi`, `max_wind_kmh`, `GET /api/v2/observations/hourly`, khóa series theo `unit_id`, validate `422`/`404` | **Đạt** | [`schemas.py`](../../src/v2/schemas.py), [`store.py`](../../src/v2/store.py), [`app.py`](../../src/v2/app.py); `test_api_v2.py` xác nhận 3 địa điểm trùng `cell_id` (`1,37,2` & real DB `TP.HCM, Phường Sài Gòn, Hà Nội`) giữ nguyên 3 chuỗi, `24` giờ mỗi chuỗi |
| **WP-B2.3** | Gỡ subtitle header, đổi `h1` thương hiệu sang `span`, đổi `"Truy vấn dữ liệu"` → `"Lịch sử thời tiết"`, gỡ slider/`▶ Phát`, `VN_FULL_BOUNDS` Mobile/Desktop, thu gọn legend & fix cuộn thẻ `Hiện tại` | **Đạt** | [`App.tsx`](../../frontend/src/App.tsx), [`vi.ts`](../../frontend/src/i18n/vi.ts), [`VietnamMapV2.tsx`](../../frontend/src/components/VietnamMapV2.tsx), [`ForecastPanelV2.tsx`](../../frontend/src/components/ForecastPanelV2.tsx), [`styles.css`](../../frontend/src/styles.css) |
| **WP-B2.4** | Tái cấu trúc `Lịch sử thời tiết`: Primary 1 địa điểm + 5 KPIs → `+ So sánh (tối đa 3)`, sửa lỗi rơi điểm `1`, chế độ `Theo giờ (Hôm nay 24h)`, 4 SVG charts (`#2563eb`/`#ea580c`/`#16a34a`) + tooltip | **Đạt** | [`ObservationsTabV2.tsx`](../../frontend/src/components/ObservationsTabV2.tsx), [`v2.ts`](../../frontend/src/types/v2.ts), [`v2Client.ts`](../../frontend/src/api/v2Client.ts) |
| **WP-B2.5** | Cổng kiểm tra `ruff`, `pytest`, `vitest`, `tsc -b && vite build`, `6` ảnh Playwright E2E live | **Đạt** | `ruff` sạch; `pytest` **`3 passed in 1.18s`**; `vitest` **`4 passed in 1.16s`**; `vite build` **`57 modules` (`3.80s`)**; E2E **`6/6` check OK**, `console_errors = []`, `api_failures = []` |

---

## 2. Chi Tiết Thay Đổi Kỹ Thuật
- **[`scripts/v2/patch_province_prefixes.sql`](../../scripts/v2/patch_province_prefixes.sql) & [`scripts/v2/build_geo_and_aliases.py`](../../scripts/v2/build_geo_and_aliases.py)**: Chuẩn hóa tiền tố 3 tỉnh (`22`, `24`, `75`) về `Tỉnh Quảng Ninh`, `Tỉnh Bắc Ninh`, `Tỉnh Đồng Nai` kèm chống hồi quy khi rebuild manifest/TopoJSON.
- **[`src/v2/schemas.py`](../../src/v2/schemas.py), [`src/v2/store.py`](../../src/v2/store.py), [`src/v2/app.py`](../../src/v2/app.py)**: Trích helper dùng chung `_load_today_hourly_points`, `_dedupe_unit_ids` và `_parse_unit_ids`; bổ sung `GET /api/v2/observations/hourly` (`1–3` `unit_id`, khóa độc lập theo `unit_id` kể cả khi cùng `cell_id`) cùng `avg_aqi` và `max_wind_kmh` trong tóm tắt ngày/giờ.
- **[`frontend/src/components/VietnamMapV2.tsx`](../../frontend/src/components/VietnamMapV2.tsx) & [`frontend/src/components/ForecastPanelV2.tsx`](../../frontend/src/components/ForecastPanelV2.tsx)**: Gỡ thanh trượt 7 ngày và nút `▶ Phát`, dùng `fitBounds(VN_FULL_BOUNDS)` thích ứng chiều rộng Mobile (`390×844`) với `minZoom = 3.2`, legend `fit-content`, và căn `strip.scrollLeft = Math.max(0, card.offsetLeft - 8)`.
- **[`frontend/src/components/ObservationsTabV2.tsx`](../../frontend/src/components/ObservationsTabV2.tsx)**: Phân tách bất biến `primaryUnit` + `compareUnits`, trích subcomponent tái sử dụng `UnitPickerBox` (hỗ trợ `Địa chỉ mới | Địa chỉ cũ` cho cả chọn chính & so sánh) và `mapDailySeries` / `mapHourlySeries`, khóa biên `>= 3` (disable ô thứ 4, không xóa `loc1`), 5 KPI ↔ bảng đối chiếu 2–3 điểm, cùng `MultiSeriesSvgChart` có hover tooltip đối chiếu đồng thời 1–3 địa điểm trên cả 4 biểu đồ Ngày và 24h Hôm nay.

---

## 3. Kết Quả Kiểm Chứng & Ảnh Nghiệm Thu (`scratch/v2_build/screenshots_b2/`)
- **Linter & Backend**: `ruff check src/v2 scripts/v2 tests/v2` → `All checks passed!`; `pytest tests/v2/test_api_v2.py -v` → **`3 passed in 1.18s`**.
- **Frontend**: `vitest run --run` → **`4 passed in 1.16s`** (`Duration 2.81s`); `tsc -b && vite build` → **`57 modules transformed`, built in `3.80s`**.
- **Playwright Live E2E (`run_e2e_v2_b2.py`)**:
  - `checks`: `desktop_forecast_clean_and_now_card_ok`, `legacy_search_province_prefix_fixed_ok`, `history_default_single_ok`, `history_compare3_daily_ok`, `history_compare3_hourly_ok`, `mobile_390_forecast_framing_ok`.
  - `console_errors = []`, `api_failures = []`.
  - `6` ảnh tại `scratch/v2_build/screenshots_b2/`:
    - `desktop_1440_forecast_clean.png`
    - `desktop_1440_legacy_search_fixed.png`
    - `mobile_390_forecast_framing.png`
    - `desktop_1440_history_default_single.png`
    - `desktop_1440_history_compare3_daily.png`
    - `desktop_1440_history_compare3_hourly.png`
