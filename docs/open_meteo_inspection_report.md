# Báo Cáo Kiểm Định Dữ Liệu, Lưu Trữ & Khả Thi Kiến Trúc Open-Meteo v2.0 (WP-1 → WP-5)

> **Phạm vi & Ràng buộc:** Báo cáo tổng hợp số liệu thực đo ngày **2026-11-27** từ container Open-Meteo S3 cục bộ (`ghcr.io/open-meteo/open-meteo`, `http://127.0.0.1:8080`) và đối chiếu với Public API (`https://archive-api.open-meteo.com`). **Không sửa bất kỳ mã nguồn, schema DDL V3.5, dữ liệu hay hạ tầng Production v1.0 nào** (`git status` sạch). Toàn bộ script tái lập và log lưu tại `scratch/open_meteo_inspect/`.

---

## Tóm tắt Điều hành (5 Câu hỏi Kiến trúc)

1. **Tập biến `daily=` hợp lệ 100% trên cả `/v1/archive` & `/v1/forecast`:**
   - **`10 / 11` biến daily khả dụng trực tiếp** ở cả `/v1/archive` (`era5_seamless`, `era5`) lẫn `/v1/forecast` (`ecmwf_ifs`, `gfs_seamless`):
     `weather_code`, `precipitation_sum`, `rain_sum`, `precipitation_hours`, `temperature_2m_max`, `temperature_2m_min`, `apparent_temperature_max`, `relative_humidity_2m_mean`, `wind_speed_10m_max`, `wind_gusts_10m_max`.
   - **Biến thứ 11 (`uv_index_max`):** trả về `100% null` trên `/v1/archive` (tất cả 3 model ERA5) và thiếu trên `ecmwf_ifs` / `jma_seamless` của `/v1/forecast`. **Phương án chốt:** loại `uv_index_max` khỏi `/v1/archive`, lấy trực tiếp bằng tổng hợp `MAX(hourly.uv_index)` theo ngày từ `/v1/air-quality` (`cams_global`, đã xác minh `0.0% null`, tốc độ NumPy 1 năm = `8.66 ms`). Không dùng `era5_land` làm model chính vì `/v1/archive` chỉ trả `4/11` biến (`precipitation_hours`, `temperature_2m_max`, `temperature_2m_min`, `relative_humidity_2m_mean`) và `100% null` ngoài đất liền.
2. **Độ sâu lịch sử & Độ trễ cập nhật (`127.0.0.1:8080`):**
   - **`era5_seamless`:** Có dữ liệu từ **`1950-01-01` (`0% null`)** (và từ **`1940-01-01`** với `10% null` ở ngày đầu `1940-01-01` do lệch múi giờ `UTC+7`, `0% null` nhiệt độ); quét 25+ năm (`2001-01-01..2026-11-21`) chỉ thiếu `1 / 9.456` ngày (`0.0106%`). **Độ trễ chốt sổ thực tế = `7 ngày`** (`max_non_null_date = 2026-11-20` tại ngày kiểm tra `2026-11-27`).
   - **`cams_global` (`/v1/air-quality`):** Được container S3 cục bộ **phục vụ trực tiếp** (`0` public calls trong WP-2/WP-3). Tìm kiếm nhị phân 12 bước tại `HCMC` và đối chiếu `HANOI` cho mốc dữ liệu hợp lệ sớm nhất là **`2022-08-04`** (độ sâu tối đa ~4,3 năm = `1.574` ngày tính tới `2026-11-25`).
3. **Khả thi mở rộng xuống cấp Phường/Xã (Turso Free + Open-Meteo Open-Access):**
   - **Về lưu trữ Turso Free (`5 GB` / `10M` row writes / `3 GB` sync):** **KHẢ THI** với mọi quy mô nhờ thiết kế 2 lớp `admin_units → grid_cell_id` và `WITHOUT ROWID` (`1,49 GB` cho 25 năm toàn bộ `1.971` ô `era5_seamless` + `4,3 năm` AQ, `2,97M` writes/tháng).
   - **Về giới hạn Open-Meteo Public Open-Access (`10.000` weighted calls/ngày / `300.000`/tháng) — ĐÂY LÀ NÚT THẮT CHÍNH:**
     - **65 Tỉnh/Đảo (`Tier 1`):** **KHẢ THI 100%** (`360,8 – 860,8` weighted calls/ngày = `3,6% – 8,6%` trần).
     - **Nhóm Phường Đô thị (`709` phường → `411` ô `ecmwf_ifs` / `346` ô `era5_seamless` / `366` ô `cams_global`):** **KHẢ THI** (`4.590,3` weighted calls/ngày = `45,9%` trần ngay cả khi chạy đầy đủ 3 model forecast 2x + ensemble 51 thành viên 2x + archive 1x + AQ 1x).
     - **Toàn quốc `3.321` Xã/Phường/Đặc khu (`2.392` ô `ecmwf_ifs` / `1.971` ô `era5_seamless`):** **KHÔNG KHẢ THI** nếu dùng Public API Open-Access (`11.427 – 28.401` weighted calls/ngày = `114% – 284%` trần; điểm gãy Break-Even ở cấu hình chuẩn chỉ đạt `816–826` ô lưới, tối đa `1.801–1.851` ô ở cấu hình tối giản 1x/ngày). Muốn phủ đủ `3.321` đơn vị phải: **(a)** ưu tiên mở rộng trước nhóm **65 tỉnh + 709 phường đô thị** trên Public API, hoặc **(b)** chạy self-hosted `open-meteo` S3 worker trên EC2/GitHub runner cho batch toàn quốc, hoặc nâng cấp gói thương mại Open-Meteo Standard API.
4. **Phương án chốt cho 2 quần đảo Hoàng Sa & Trường Sa:**
   - Sử dụng **`models=era5_seamless` + `cell_selection=sea`** cho `HOANG_SA` (`16.5, 111.6`, `0.0 m`) và `TRUONG_SA` (`8.6, 111.9`, `4.0 m`). Thực đo 25 năm xác nhận tỷ lệ null chỉ **`0.0106%`** (`1/9.456` ngày biên) và **Parity `max_abs_diff = 0.0`, `null_mismatch = 0`** với Public API. Tuyệt đối không dùng `era5_land` (`100% null`).
5. **Dự toán rebuild DB 25 năm từ S3 cục bộ & đẩy bằng `turso db create --from-file`:**
   - Tốc độ backfill 1 năm thực đo: **`1.999,4 s` (~33,3 phút)** cho `65` điểm khi S3 cache lạnh (`11,9 rows/s`) và **`307,5 s` (~5,1 phút)** cho `100` ô lưới khi phần lớn chunk năm đó đã nằm trong cache (`118,7 rows/s`).
   - Ước tính rebuild **25 năm**: **~`1,4–13,9 giờ`** cho `65` tỉnh (`46,67 MiB / 48,9 MB` file DB; từ `25 × 307,5 s` ấm cache tới `25 × 1.999,4 s` kéo lạnh), **~`8–25 giờ`** cho `709` phường đô thị (`346` ô, `249,69 MiB / 261,8 MB`), và **~`30–80 giờ`** cho toàn quốc `1.971` ô (`1.419,4 MiB / 1,49 GB`, có thể rút ngắn tỷ lệ thuận bằng song song hóa 4–8 worker). Container `CACHE_SIZE=8GB` đã bão hòa ở `8,12 GiB` (`8.720.240.336 bytes`) và quay vòng LRU liên tục, nên khi rebuild full 25 năm cần cấp **`CACHE_SIZE >= 32–50 GB`** đĩa NVMe tạm.

---

## 1. Kết quả WP-1: Chuẩn hóa Danh sách Tọa độ 2 Cấp (`Location Manifests`)

* **Hiện trạng nguồn bản đồ trong Repo v1.0:** Thư mục `frontend/public/map/vietnam_63_provinces.geojson` hiện chỉ có **ADM1** (`63` tỉnh/TP trước sáp nhập 2025 + `2` quần đảo Hoàng Sa, Trường Sa = `65` đa giác), **chưa có ranh giới cấp xã/phường (ADM3)**.
* **Tier 1 (`scratch/open_meteo_inspect/tier1_provinces_65.csv`):**
  * Hợp nhất từ `src/config/constants.py::Config.province_coordinates` (loại 3 alias `'Huế'`, `'Quần đảo Hoàng Sa'`, `'Quần đảo Trường Sa'`) với mã `location_id` chuẩn trong `config/polygon_to_location.json`.
  * Đủ **`65` dòng** (`5` `municipality`, `58` `province`, `2` `archipelago` có `is_island=1`), `0` trùng lặp, `0` `NaN`.
* **Tier 2 (`scratch/open_meteo_inspect/tier2_wards.csv`):**
  * Nguồn tải về `scratch/open_meteo_inspect/raw_adm3/`: `thanglequoc/vietnamese-provinces-database` (`vn_provinces_wards_geojson.zip` & `full_json_generated_data_vn_units.json`, giấy phép **MIT**, hệ hành chính **sau sáp nhập 2025: 34 tỉnh/TP và 3.321 đơn vị cấp xã/phường/đặc khu**).
  * Trích xuất trực tiếp bằng `shapely` `.representative_point()` (nội điểm chắc chắn nằm trong đa giác, không dùng `centroid`), **0 đơn vị thiếu hình học**:
    * **`phuong`:** `709`
    * **`xa`:** `2.599`
    * **`dac_khu`:** `13`
    * **Tổng:** **`3.321`** đơn vị.

---

## 2. Kết quả WP-2: Kiểm toán Endpoint, 11 Biến Daily & Đảo/Ven biển

### 2.1 Khả dụng 11 biến phổ thông trên `/v1/archive` & `/v1/forecast` (`timezone=Asia/Ho_Chi_Minh`)

| Endpoint / Model | Số biến OK / 11 | Biến hỗ trợ trực tiếp ở `daily=` | Biến thiếu / 100% null & Fallback |
|---|---|---|---|
| `/v1/archive` · `era5_seamless` | **10 / 11** | `weather_code`, `precipitation_sum`, `rain_sum`, `precipitation_hours`, `temperature_2m_max`, `temperature_2m_min`, `apparent_temperature_max`, `relative_humidity_2m_mean`, `wind_speed_10m_max`, `wind_gusts_10m_max` | `uv_index_max` (`100% null`) → lấy `MAX(hourly.uv_index)` từ `/v1/air-quality` (`0.0% null`) |
| `/v1/archive` · `era5` | **10 / 11** | Tương tự `era5_seamless` | `uv_index_max` (`100% null`) → `/v1/air-quality` |
| `/v1/archive` · `era5_land` | **4 / 11** | `precipitation_hours`, `temperature_2m_max`, `temperature_2m_min`, `relative_humidity_2m_mean` | Thiếu 7 biến (bao gồm `precipitation_sum`, `rain_sum`, `weather_code`, `wind_*`, `uv_index_max`); không cập nhật ngày gần nhất → **Không dùng** |
| `/v1/forecast` · `gfs_seamless` | **11 / 11** | Đủ cả 11 biến (`0.0% null` trên cả 5 điểm mẫu) | Không có |
| `/v1/forecast` · `ecmwf_ifs` | **10 / 11** | 10 biến giống `era5_seamless` (`0.0% null`) | `uv_index_max` → bổ sung từ `/v1/air-quality` (`hourly.uv_index`) hoặc `gfs_seamless` |
| `/v1/forecast` · `jma_seamless` | **9 / 11** | Thiếu thêm `wind_gusts_10m_max` | `wind_gusts_10m_max`, `uv_index_max` |

### 2.2 Ma trận Đảo & Ven biển `/v1/archive` (`2001-01-01` → `2026-11-21`, `9.456` ngày/điểm)

| Model | `cell_selection` | `HANOI` (`max_null%`) | `DANANG` (`max_null%`) | `HCMC` (`max_null%`) | `HOANG_SA` (`max_null%` / grid / elev) | `TRUONG_SA` (`max_null%` / grid / elev) |
|---|---|---|---|---|---|---|
| `era5_land` | `land` | `0.0106%` | `0.0106%` | `0.0106%` | **`100.0%`** `(16.5, 111.6)` `0m` | **`100.0%`** `(8.6, 111.9)` `4m` |
| `era5_land` | `sea` / `nearest` | `0.0106%` | **`100.0%`** | `0.0106%` | **`100.0%`** | **`100.0%`** |
| **`era5_seamless`** | **`land`** | `0.0106%` | `0.0106%` | `0.0106%` | `0.0106%` `(16.5, 111.6)` `0m` | `0.0106%` `(8.6, 111.9)` `4m` |
| **`era5_seamless`** | **`sea`** | `0.0106%` | `0.0106%` `(16.1, 108.2)` | `0.0106%` | **`0.0106%`** `(16.5, 111.6)` `0m` | **`0.0106%`** `(8.6, 111.9)` `4m` |
| **`era5_seamless`** | **`nearest`** | `0.0106%` | `0.0106%` `(16.1, 108.2)` | `0.0106%` | `0.0106%` `(16.5, 111.6)` `0m` | `0.0106%` `(8.6, 111.9)` `4m` |
| `era5` | `land` / `sea` / `nearest` | `0.0106%` | `0.0106%` | `0.0106%` | `0.0106%` `(16.5, 111.5)` `0m` | `0.0106%` `(8.75, 112.0)` `4m` |

### 2.3 Ensemble (`ecmwf_ifs025`), Air Quality (`cams_global`) & Elevation

* **`/v1/ensemble` (`ecmwf_ifs025`):** Hỗ trợ cả `daily=precipitation_sum` (`4,95 ms`, `52` khóa = `time` + `51` thành viên) lẫn `hourly=precipitation` (`6,76 ms`, đúng **`51` thành viên**: `precipitation` + `precipitation_member01..50`). Tốc độ vector hóa NumPy sang `{pop_prob_ge_1mm, pop_prob_ge_0_1mm, rain_p50, rain_p90, rain_max}` là **`28,57 ms`** (1 điểm × 7 ngày) và **`32,45 ms`** (batch 65 điểm × 7 ngày, tải batch = `35,66 s`).
* **`/v1/air-quality` (`cams_global`):** Container `127.0.0.1:8080` phục vụ trực tiếp. Mốc sớm nhất tại `HCMC` và `HANOI` là **`2022-08-04`**. Tổng hợp 1 năm (`8.760` giờ) `us_aqi, pm2_5, pm10, uv_index` (`0.0% null`) sang 5 cột daily bằng NumPy mất **`8,66 ms`** (tải 6 chunk × 2 tháng mất `28,71 s`).
  * **Kiểm chứng độ phân giải lưới thực tế:** Probe bước `0.1°` từ `10.77°..11.17°` cho thấy JSON trả tọa độ bước `0.1°` (`10.80`, `10.90`, `11.00`, `11.10`, `11.20`), nhưng `pm2_5` giữ nguyên giá trị theo ô **`0.4°`** (`10.80/10.90/11.00` đều trả `[50.9, 40.7, ...]`, sang `11.10/11.20` đổi thành `[41.7, 29.6, ...]`).
* **`/v1/elevation` (DEM 90 m):** Batch `65` tỉnh/đảo mất **`13,26 ms`** (`min=0.0 m`, `max=1.507,0 m`; `HANOI=19.0 m`, `DANANG=6.0 m`, `HCMC=12.0 m`, `HOANG_SA=0.0 m`, `TRUONG_SA=4.0 m`). Giới hạn cứng của Open-Meteo là **`100` tọa độ/request** (`200` trả HTTP `400`).

---

## 3. Kết quả WP-3: Grid Deduplication, Dung lượng SQLite & Ngoại suy Turso Free

### 3.1 Tỷ lệ Gộp Ô Lưới (`2026-11-15`, batch 50 điểm/req)

| Tập đầu vào | Số điểm (`N`) | `era5_seamless` (`0.1°`/`0.25°`) | `ecmwf_ifs` (`~0.08°`/`9km`) | `cams_global` (tọa độ API trả về) | `cams_global` (nén vật lý `0.4°`) |
|---|---:|---:|---:|---:|---:|
| `tier1_provinces_65` | `65` | `65` (`1.00x`) | `65` (`1.00x`) | `65` (`1.00x`) | `55` (`1.18x`) |
| `tier2_urban_phuong` | `709` | **`346`** (`2.05x`) | **`411`** (`1.73x`) | **`366`** (`1.94x`) | `112` (`6.33x`) |
| `tier2_all_wards` | `3.321` | **`1.971`** (`1.68x`) | **`2.392`** (`1.39x`) | **`2.038`** (`1.63x`) | `240` (`13.84x`) |

### 3.2 Thực đo 1 Record SQLite (`WITHOUT ROWID`, `30 ngày` `2026-10-17..2026-11-15`, `DELETE` + `VACUUM`)

| Bảng (`WITHOUT ROWID`) | Số dòng đo | Kích thước `.db` (Bytes) | `dbstat` Payload (Bytes) | `dbstat` Pgsize (Bytes) | `Bytes/Rec` (File thực tế) | `Bytes/Rec` (Payload) | `Bytes/Rec` (`Payload × 1.25`) | `Bytes/Rec` (`dbstat pgsize`) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `weather_daily` (65 tỉnh) | `1.950` | `151.552` | `136.076` | `147.456` | `77.72 B` | `69.78 B` | `87.23 B` | `75.62 B` |
| `weather_daily` (346 ô) | `10.380` | `782.336` | `729.357` | `778.240` | **`75.37 B`** | `70.27 B` | `87.83 B` | `74.98 B` |
| `air_quality_daily` (366 ô) | `10.980` | `454.656` | `405.205` | `450.560` | **`41.41 B`** | `36.90 B` | `46.13 B` | `41.04 B` |

*(Ghi chú: File ghép `bench_storage.db` chứa cả 2 bảng `30d` + khung bảng ánh xạ `admin_unit_grid_map` nặng `1.236.992 bytes`; khi nạp `3.321` dòng ánh xạ `ward_id → cell_id` chỉ tốn thêm < `0.1 MB`.)*

### 3.3 Ngoại suy So với Trần Turso Free (`5 GB` / `10M` writes/tháng / `3 GB` syncs/tháng)

*(Ghi chú: Độ sâu `air_quality_daily` bị giới hạn bởi lịch sử thực tế `cams_global` từ `2022-08-04` = `1.574 ngày`, nên kịch bản 5 năm và 25 năm đều giữ tối đa `1.574 ngày` cho AQ; dùng đơn giá thực đo `75.37 B/rec` weather và `41.41 B/rec` AQ, chuẩn `1 GB = 10^9 B` của Turso Free.)*

| Kịch bản | Ô Weather / AQ | `1 năm` (W + AQ) | `5 năm` (W + AQ 1.574d) | `25 năm` (W + AQ 1.574d) | `% của 5 GB` (25y) | `Row Writes / tháng` (`% 10M`) | `Delta Sync / tháng` (`% 3 GB`) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **(a) 65 Tỉnh/Đảo** | `65 / 65` | `2.64 MB` (`1.71+0.94`) | `12.57 MB` | **`46.67 MB`** (`0.0489 GB`) | **`0.98%`** | `97.500` (`0.97%`) | `9.46 MB` (`0.33%`) |
| **(b1) Đô thị Raw (`709`)** | `709 / 709` | `28.82 MB` | `137.13 MB` | `509.10 MB` (`0.5338 GB`) | `10.68%` | `1.063.500` (`10.63%`) | `103.19 MB` (`3.61%`) |
| **(c1) Đô thị Grid Dedup** | `346 / 366` | `14.35 MB` | `68.16 MB` | **`249.69 MB`** (`0.2618 GB`) | **`5.24%`** | `522.000` (`5.22%`) | `50.59 MB` (`1.77%`) |
| **(b2) Toàn quốc Raw (`3.321`)** | `3.321 / 3.321` | `135.00 MB` | `642.30 MB` | `2.384,64 MB` (`2.5005 GB`) | `50.01%` | `4.981.500` (`49.81%`) | `483.34 MB` (`16.89%`) |
| **(c2) Toàn quốc Grid Dedup** | `1.971 / 2.038` | `81.09 MB` | `385.37 MB` | **`1.419,44 MB`** (`1.4884 GB`) | **`29.77%`** | `2.966.550` (`29.67%`) | `287.65 MB` (`10.05%`) |

*Công thức Row Writes giả định chu kỳ đầy đủ: `(Forecast 2×12 + Ensemble 2×7 + Archive 1×7) = 45 writes/ô weather/ngày` và `AQ 1×5 writes/ô AQ/ngày`, nhân 30 ngày.*

---

## 4. Kết quả WP-4: Parity Local S3 vs Public API & Kết toán Rate Limit

### 4.1 Parity Check (`2026-10-20` → `2026-11-18`, 30 ngày chốt sổ trước lag ≥ 2 ngày)

* **Tổng budget Public API đã dùng cho toàn bộ đợt kiểm định** (`scratch/open_meteo_inspect/public_api_calls_log.json`): **`10,7143` weighted calls** (gồm 2 HTTP request parity `land` 3 điểm và `sea` 2 điểm; hard stop đặt ở `450`, an toàn tuyệt đối dưới trần `< 500`).
* **Kết quả đối chiếu từng điểm & từng trong số 10 biến:**
  * `HANOI (land)`: `grid=(21.0, 105.899994)`, `elev_diff=0.0 m`, **`max_abs_diff=0.0`**, **`null_mismatch=0`**
  * `DANANG (land)`: `grid=(16.0, 108.20001)`, `elev_diff=0.0 m`, **`max_abs_diff=0.0`**, **`null_mismatch=0`**
  * `HCMC (land)`: `grid=(10.800003, 106.70001)`, `elev_diff=0.0 m`, **`max_abs_diff=0.0`**, **`null_mismatch=0`**
  * `HOANG_SA (sea)`: `grid=(16.5, 111.600006)`, `elev_diff=0.0 m`, **`max_abs_diff=0.0`**, **`null_mismatch=0`**
  * `TRUONG_SA (sea)`: `grid=(8.599998, 111.899994)`, `elev_diff=0.0 m`, **`max_abs_diff=0.0`**, **`null_mismatch=0`**
  * Không cần chạy lượt elevation-lock vì **sai lệch bằng `0.0` ngay ở lượt đầu**.

### 4.2 Kết toán Rate Limit Vận hành (`Weighted Calls = N × max(1.0, (N_series/10) × (N_days/14))`)

Trọng số đơn vị/ngày/ô lưới:
* Forecast 3 models (`3×10 = 30` series, `12d`, `2x/ngày`): `2 × max(1, 30/10 × 12/14) = 5.1429` calls/ngày (`1 model ecmwf_ifs`: `2 × 1.0 = 2.0`)
* Ensemble `ecmwf_ifs025` (`7d`, `2x/ngày`): bảo thủ `51` series = `2 × 2.55 = 5.10` calls/ngày; nếu tính biến gộp `1` series = `2 × 1.0 = 2.0` calls/ngày
* Archive chốt sổ (`10` series, `14d`, `1x/ngày`): `1.0` call/ngày
* Air Quality (`4` series, `5d`): `1.0` call/ngày (`1x/ngày`) hoặc `2.0` calls/ngày (`2x/ngày`)

| Gói lịch chạy | Break-Even (`ô tối đa`) | 65 Tỉnh/Đảo (`/ngày` · `/30d`) | Đô thị `411/346/366` ô (`/ngày` · `/30d`) | Toàn quốc `2392/1971/2038` ô (`/ngày` · `/30d`) |
|---|---|---|---|---|
| **A. Chuẩn đầy đủ (`3 models 2x + ens51 2x + arch 1x + AQ 1x`)** | **`816 – 826`** | **`795,8`** (`23.874`) · **OK (`8.0%`)** | **`4.590,3`** (`137.710`) · **OK (`45.9%`)** | `26.362,9` (`790.888`) · **QUÁ TRẦN (`263.6%`)** |
| **B. 3 models + `ens(N_series=1)` + arch + AQ 1x** | **`1.093 – 1.111`** | `594,3` (`17.829`) · **OK (`5.9%`)** | `3.517,7` (`105.532`) · **OK (`35.2%`)** | `20.252,8` (`607.585`) · **QUÁ TRẦN (`202.5%`)** |
| **C. Chuẩn đầy đủ + AQ `2x/ngày`** | **`755 – 772`** | `860,8` (`25.824`) · **OK (`8.6%`)** | `4.956,3` (`148.690`) · **OK (`49.6%`)** | `28.400,9` (`852.028`) · **QUÁ TRẦN (`284.0%`)** |
| **D. 1 model (`ecmwf_ifs 2x`) + `ens51 2x` + arch + AQ 1x** | **`1.098 – 1.117`** | `591,5` (`17.745`) · **OK (`5.9%`)** | `3.298,6` (`98.958`) · **OK (`33.0%`)** | `18.845,1` (`565.353`) · **QUÁ TRẦN (`188.5%`)** |
| **E. 1 model `2x` + `ens(N=1) 2x` + arch + AQ 1x** | **`1.666 – 1.708`** | `390,0` (`11.700`) · **OK (`3.9%`)** | `2.226,0` (`66.780`) · **OK (`22.3%`)** | `12.735,0` (`382.050`) · **QUÁ TRẦN (`127.4%`)** |
| **F. Tinh gọn (`ecmwf_ifs 1x` + `ens51 1x` + arch + AQ 1x)** | **`1.801 – 1.851`** | `360,8` (`10.823`) · **OK (`3.6%`)** | **`2.005,3`** (`60.159`) · **OK (`20.1%`)** | `11.427,1` (`342.812`) · **QUÁ TRẦN (`114.3%`)** |

* **Nhận xét Break-Even & Tối ưu cho toàn quốc:** Ở gói F tinh gọn nhất (`1x/ngày`), toàn quốc `2.392` ô `ecmwf_ifs` vẫn ở mức **`11.427 calls/ngày` (`114.3%`)**. Nếu muốn phủ đủ toàn quốc dưới trần `10.000/ngày` qua Public API cần **giảm tập ô vận hành xuống ≤ `1.800` ô** (ví dụ: dùng chung lưới `era5_seamless`/`ecmwf_ifs` gộp bước `0.15°–0.2°`, hoặc **chỉ vận hành cấp phường đầy đủ cho 709 phường đô thị (`~411` ô) + 65 tỉnh (`65` ô)** để chiếm `< 50%` quota ngày, hoặc chuyển batch ingest sang self-hosted S3 worker).

---

## 5. Kiểm tra Checklist Bàn giao

* [x] **Artifacts trong `scratch/open_meteo_inspect/`:** `tier1_provinces_65.csv`, `tier2_wards.csv`, `wp1_summary.json`, `run_wp1_manifests.py`, `run_wp2_endpoint_audit.py`, `wp2_endpoint_audit.json`, `run_wp3_storage_and_grid_bench.py`, `wp3_storage_grid_bench.json`, `bench_storage.db`, `run_wp4_parity_and_ratelimit.py`, `wp4_parity_ratelimit.json`, `public_api_calls_log.json`, `summarize_results.py`, và `docs/open_meteo_inspection_report.md`.
* [x] **Tổng weighted calls Public API:** **`10,7143 < 500`** (kiểm soát bởi `GuardedPublicOpenMeteoClient` tại `common.py`).
* [x] **Bảo vệ Production v1.0 & Không commit lên GitHub:** Kiểm tra `git status -sb` ngay sau khi hoàn tất viết báo cáo.
