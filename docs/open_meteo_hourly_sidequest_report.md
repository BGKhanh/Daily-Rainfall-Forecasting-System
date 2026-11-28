# Báo Cáo Side-Quest: Đánh Giá Tải & Dung Lượng Dữ Liệu Theo Giờ (`weather_hourly` & `aq_hourly`)

> **Mục tiêu**: Đo thực nghiệm kích thước SQLite trên mỗi bản ghi (`bytes/row`), tốc độ tải, mức độ hỗ trợ biến theo giờ trên `era5_seamless` vs `ecmwf_ifs`, và đối chiếu các kịch bản lưu trữ theo giờ **H1 / H2 / H3** với hạn mức miễn phí của Turso Cloud (`5 GB` storage, `2 GB` `--from-file`, `10M` writes/tháng, `3 GB` sync/tháng) và Open-Meteo (`10,000` weighted calls/ngày).

---

## 1. Kết Quả Kiểm Tra Hỗ Trợ Biến Theo Giờ (Hourly Variable Support)

Kiểm tra thực tế 7 ngày (`168` giờ) trên container Open-Meteo local (`http://127.0.0.1:8080`), kết quả ghi nhận tại `scratch/hourly_sidequest/hourly_sidequest_results.json`:

| Biến theo giờ | `era5_seamless` (`/v1/archive`) | `ecmwf_ifs` (`/v1/forecast`) | Ghi chú |
|---|---:|---:|---|
| `weather_code` | HTTP 200 (`0/168` null) | HTTP 200 (`0/168` null) | Hỗ trợ đầy đủ cả archive & forecast |
| `precipitation` | HTTP 200 (`0/168` null) | HTTP 200 (`0/168` null) | Hỗ trợ đầy đủ |
| `rain` | HTTP 200 (`0/168` null) | HTTP 200 (`0/168` null) | Hỗ trợ đầy đủ |
| `precipitation_probability` | **HTTP 200 (`168/168` null — KHÔNG hỗ trợ)** | HTTP 200 (`0/168` null) | Archive tái phân tích ERA5 không có xác suất mưa |
| `temperature_2m` | HTTP 200 (`0/168` null) | HTTP 200 (`0/168` null) | Hỗ trợ đầy đủ |
| `relative_humidity_2m` | HTTP 200 (`0/168` null) | HTTP 200 (`0/168` null) | Hỗ trợ đầy đủ |
| `wind_speed_10m` | HTTP 200 (`0/168` null) | HTTP 200 (`0/168` null) | Hỗ trợ đầy đủ |

**Kết luận**: `era5_seamless` hỗ trợ 6/7 biến (`weather_code`, `precipitation`, `rain`, `temperature_2m`, `relative_humidity_2m`, `wind_speed_10m`) và trả `null` cho `precipitation_probability`. Ngược lại, `ecmwf_ifs` dự báo hỗ trợ đầy đủ 7/7 biến theo giờ.

---

## 2. Benchmark Thực Nghiệm 50 Cells × 7 Ngày (`8,400` giờ-điểm)

Số lượng cell thực tế trên lưới Việt Nam (từ `geo_manifest.json` cho 745 đơn vị hành chính):
- `era5_seamless`: **376** cells
- `ecmwf_ifs`: **443** cells
- `cams_global`: **126** cells

Đo trên `50` cells mẫu trong `7` ngày (`8,400` dòng mỗi bảng), dùng schema `WITHOUT ROWID`:

| Bảng Benchmark | Số dòng | Kích thước file DB | Payload dữ liệu thuần | Kích thước trang (`pgsize`) | `bytes/row` (file) | `bytes/row` (payload) |
|---|---:|---:|---:|---:|---:|---:|
| `weather_hourly` | 8,400 | 344,064 B | 311,479 B | 339,968 B (`83` pages) | **40.96 B** | **37.08 B** |
| `aq_hourly` | 8,400 | 208,896 B | 175,204 B | 204,800 B (`50` pages) | **24.87 B** | **20.86 B** |
| `bench_hourly.db` (gộp) | 16,800 | **548,864 B** | — | — | — | — |

Thời gian phản hồi API S3 local (cold-warm fetch cho 50 cells × 7 ngày):
- `ecmwf_ifs`: `296,016.34 ms` (`404.66 KB` JSON)
- `era5_seamless`: `134,615.17 ms` (`381.15 KB` JSON)
- `cams_global`: `100,539.36 ms` (`283.07 KB` JSON)

---

## 3. Ngoại Suy Dung Lượng & Hạn Mức Free Tier (H1 / H2 / H3)

| Kịch bản | Mô tả | Tổng số dòng | Dung lượng ước tính | Turso `5 GB` Storage | Turso `2 GB` `--from-file` | Turso Writes / 30 ngày (`%` / 10M) | Turso Sync / 30 ngày (`%` / 3 GB) | Open-Meteo Public Calls / ngày (`%` / 10k) |
|---|---|---:|---:|:---:|:---:|---:|---:|---:|
| **H1** | Lưu full **25 năm** hourly (`376` weather cells + `126` AQ cells) | `87,103,776` (`82,344,000` wx + `4,759,776` AQ) | **3.491 GB** | Chạm ngưỡng (Tight) | **KHÔNG ĐẠT** (> 2 GB) | Vượt xa khi backfill | Không thể upload 1 lần | Không khả thi qua Public Free API |
| **H2** | Rolling **72 giờ** gần nhất, cập nhật `2 lần/ngày` | `40,968` (~`41.0k`, `569 × 72`) | **1.46 MB** | Đạt dư dả | Đạt (< 1%) | `2,458,080` (**24.58%**) | `132.71 MB` (**4.64%**) | `1,138.0` (**11.38%**) |
| **H3 (2x/ngày)** | Rolling **48 giờ** gần nhất, cập nhật `2 lần/ngày` | `27,312` (~`27.3k`, `569 × 48`) | **0.97 MB** | Đạt dư dả | Đạt (< 1%) | `1,638,720` (**16.39%**) | `88.47 MB` (~**3.09%**) | `1,138.0` (**11.38%**) |
| **H3 (1x/ngày)** | Rolling **48 giờ** gần nhất, cập nhật `1 lần/ngày` | `27,312` (~`27.3k`, `569 × 48`) | **0.97 MB** | Đạt dư dả | Đạt (< 1%) | `819,360` (**8.19%**) | `44.24 MB` (~**1.55%**) | `569.0` (**5.69%**) |

---

## 4. Khuyến Nghị Kiến Trúc

1. **Không nên** đưa 25 năm dữ liệu theo giờ (**H1**) lên Turso Cloud Free Tier vì tổng dung lượng `3.491 GB` vượt giới hạn `2 GB` của lệnh `turso db create --from-file`, đồng thời khi gộp cùng dữ liệu daily (`2001–2026`), chỉ mục và metadata sẽ áp sát trần `5 GB`.
2. **Nên chọn H2 (Rolling 72h, 2x/ngày) hoặc H3 (Rolling 48h, 1x–2x/ngày)** nếu triển khai lớp đồ thị theo giờ cho bản Production tương lai: dung lượng tĩnh chỉ **`0.97–1.46 MB`**, tiêu tốn `< 25%` hạn mức writes/tháng và `≤ 11.38%` quota Open-Meteo mỗi ngày.
3. Trên bản **v2.0 Local Wave A/B**, cơ sở dữ liệu `vn_rainfall_v2.db` sử dụng bảng daily cho lịch sử 25 năm và dự báo 7 ngày giúp giữ tổng dung lượng nhỏ gọn (`< 300 MB`), tốc độ truy vấn tức thì.
