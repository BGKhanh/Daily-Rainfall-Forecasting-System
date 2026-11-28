# Báo Cáo Tổng Kết Mini-Task v2.0 — Wave A (Maps, Local SQLite v4, Hourly Side-Quest)

## 1. WP-0: Nhánh phát triển & Kiểm toán hiệu năng Mobile Map
- **Nhánh Git riêng biệt**: `feat/v2-open-meteo` (tách từ `main`, không đụng vào code v1.0).
- **Kiểm toán `frontend/src/components/VietnamMap.tsx` & `styles.css` (bản v1.0)**:
  - `VietnamMap.tsx` cũ dùng `<svg className="vietnam-svg">` tính toán tọa độ bằng `projectCoord()` và bắt `onTouchMove` tính `Math.hypot` -> gọi `applyZoomFactor` cập nhật `setZoom`/`setPan` React state ở mọi khung hình, ép re-render toàn bộ DOM `<path>`.
  - `frontend/src/styles.css` không có bất kỳ quy tắc `touch-action` nào trong `.map-svg-wrap`, khiến cử chỉ pinch-to-zoom bị trình duyệt mobile giành với pan cuộn trang.
  - **Giải pháp Wave B**: Thay thế hoàn toàn SVG map bằng **MapLibre GL JS** WebGL canvas với `touch-action: none` và lazy TopoJSON.
- **Kiểm chứng `wind_direction_10m_dominant`**:
  - Kiểm tra trên `era5_seamless` (`2026-10-20..2026-11-18`) và `ecmwf_ifs` / `gfs_seamless` tại 5 điểm (`HANOI`, `DANANG`, `HCMC`, `HOANG_SA` với `cell_selection='sea'`, `TRUONG_SA` với `cell_selection='sea'`): `all_ok: true`, `0` giá trị null, toàn bộ nằm trong `[0, 360]` (`scratch/v2_build/wp0_wind_dir_check.json`).

---

## 2. WP-1: Ranh Giới 34 Tỉnh Thành, 709 Phường Đô Thị, Hải Đảo & 5-Model `unit_grid_map`
- **Các tệp bản đồ TopoJSON đã xuất tại `frontend/public/map_v2/`**:
  - `vn_provinces_34_and_islands.topojson` (`81,164 B` / `79.3 KB`, object `"provinces"`): 34 tỉnh/thành phố sau sáp nhập + `HOANG_SA` + `TRUONG_SA` (`36` features).
  - `vn_urban_wards_709.topojson` (`430,738 B` / `420.6 KB`, object `"wards"`): `709` phường đô thị (`units`).
  - `sea_neighbors_context.topojson` (`33,635 B` / `32.8 KB`, object `"neighbors"`): Đường bờ biển và lân cận khu vực từ Natural Earth 10m (cắt vùng `[99..120, 6..26]`, đã loại `PGA`/`SCR` trùng lặp với Trường Sa).
  - `locations_search_index.json` (`15,633` bí danh): Chỉ mục tìm kiếm `745` đơn vị hành chính mới và `15,633` bí danh địa chỉ cũ (`province=68`, `district=1415`, `ward=14150`).
- **Đối chiếu 5 mô hình lưới (`unit_grid_map` = `3,725` ánh xạ, `model_grid_cells` = `1,463` ô duy nhất)**:
  - `era5_seamless`: **376** cells
  - `ecmwf_ifs`: **443** cells
  - `gfs_seamless`: **330** cells
  - `ecmwf_ifs025`: **188** cells
  - `cams_global` (`0.4°`): **126** cells

---

## 3. WP-2: Cơ Sở Dữ Liệu Cục Bộ `vn_rainfall_v2.db` (SQLite DDL v4)
- **Container Open-Meteo local**: Chạy với `CACHE_SIZE=50GB`.
- **Số liệu kiểm tra sau khi rebuild (`scratch/v2_build/wp2_rebuild_summary.json`) & cập nhật dự báo (`update_local_forecast.py`)**:
  - **PRAGMA `integrity_check`**: `ok` (`journal_mode = delete`)
  - **Dung lượng DB**: `268.55 MB` ngay sau backfill lịch sử → **`270.60 MB`** sau khi nạp dự báo (`< 300 MB`), hoàn tất WAL checkpoint sạch sẽ.
  - **`admin_units`**: `745` (`34` tỉnh/thành + `2` đặc khu + `709` phường)
  - **`location_aliases`**: `15,633` (`bad_split_count = 0`, kiểm chứng `Quận 1`, `Bình Dương`, `Hải Dương`)
  - **`weather_daily_history` (`2001-01-01..2026-11-20`)**: `3,555,080` dòng
  - **`air_quality_daily` (`2022-08-04..2026-11-27`)**: `199,332` dòng (`198,576` archive + `756` forecast; `wp2_rebuild_summary.json` ghi `198,702` trước bước forecast)
  - **Dự báo (`update_local_forecast.py`)**: `13,141` dòng dự báo (`ecmwf_ifs=7,531`, `gfs_seamless=5,610`), `1,504` dòng ensemble (`ecmwf_ifs025`), `756` upsert chất lượng không khí tương lai.
  - **Kiểm tra đặc khu hải đảo (`cell_selection='sea'`)**:
    - `HOANG_SA`: `9,455` ngày, `0` null mưa.
    - `TRUONG_SA`: `9,455` ngày, `0` null mưa.

---

## 4. WP-SQ: Hourly Side-Quest Benchmark
Xem chi tiết đầy đủ tại [`docs/open_meteo_hourly_sidequest_report.md`](../../docs/open_meteo_hourly_sidequest_report.md):
- **`era5_seamless`** trả `168/168` `null` cho `precipitation_probability` (không có PoP quá khứ), hỗ trợ 6/7 biến còn lại (`0` nulls); **`ecmwf_ifs`** hỗ trợ đủ 7/7 biến theo giờ.
- Đo thực tế SQLite: `weather_hourly` = `40.96 B/row` (file), `aq_hourly` = `24.87 B/row` (file).
- **H1** (full 25 năm hourly = `3.491 GB`): vượt trần `2 GB` `--from-file` của Turso.
- **H2** (rolling 72h, `2x/ngày`): `1.46 MB` DB, `24.58%` quota ghi/tháng Turso, `11.38%` weighted calls/ngày Open-Meteo — khả thi nhất nếu triển khai mở rộng lên Turso sau này.
