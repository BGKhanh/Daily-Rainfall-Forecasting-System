# Báo Cáo Tổng Kết Mini-Task v2.0 — Wave C (`Production Packaging`: Turso Replica, Docker v2, Public Sync & Cloudflare)

## 1. Bảng Đối Chiếu DoD (Definition of Done)

| Hạng mục | Yêu cầu chi tiết | Trạng thái | Bằng chứng thực tế |
| :--- | :--- | :--- | :--- |
| **Guardrails v1.0 & `main`** | Giữ nguyên 100% `main` và toàn bộ tệp v1.0 (`Dockerfile`, `requirements-serving.txt`, `ci.yml`, `scheduled_ingest.yml`, `docker-compose.prod.yml`, `Caddyfile.example`, `.env.*.example`, `src/api/`, `src/data/`, `src/inference/`, `src/models/`) | **Đạt** | `git rev-parse main == origin/main` (`4670d345e8e5eef8e9a0fd3e428453f38d2c93e1`); `0` thay đổi trên các tệp v1.0; cô lập `test_v2_has_zero_ml_or_v1_serving_imports` PASS |
| **WP-P1 (1.1)** | Backend `src/v2/`: `STORE_MODE=local \| turso_replica`, `libsql` + `_LibsqlRow` (`row["col"]`/`dict(row)`), background sync thread + `lifespan`, `HealthV2Response` mới, `CORS_ALLOW_ORIGINS` cắt `/`, `APP_ENV=production` ẩn docs, redact credentials | **Đạt** | [`schemas.py`](../../src/v2/schemas.py), [`store.py`](../../src/v2/store.py), [`app.py`](../../src/v2/app.py); test fake `libsql` tuple thuần trong [`test_production_packaging_v2.py`](../../tests/v2/test_production_packaging_v2.py) PASS |
| **WP-P1 (1.2–1.3)** | `requirements-v2.txt` (không gói ML/`numpy`), `Dockerfile.v2` (`python:3.12-slim`, `appuser`, `< 250 MB`, `< 120 MiB`), `docker-compose.v2.yml` (`127.0.0.1:8001:8000`, `replica_v2_data`, `mem_limit: 256m`), `.env.v2.example`, `Caddyfile.v2.example` | **Đạt** | Build Docker thật đạt **`155.08 MB`** (`162,608,123 B < 250 MB`), `VmRSS = 60.66 MiB` & `docker stats = 103 MiB` (`< 120 MiB`), xác nhận `import libsql` OK và `0` gói ML/`node` |
| **WP-P2 (2.1–2.2)** | `sync_turso_production.py` + `om_sync_common.py` (`--mode forecast\|archive`, `--dry-run`, pacer `< 420` weighted/phút, backoff retry, thuần `UPSERT` không `DELETE ALL`, Hrana HTTP v2) + 3 workflows (`v2-sync-forecast.yml`, `v2-sync-archive.yml`, `v2-build-image.yml`) dùng `TURSO_V2_DB_URL`/`TURSO_V2_DB_TOKEN` | **Đạt** | Dry-run forecast (**70** batches) & archive (**17** batches) chạy xác định offline; `apply_upserts_sqlite` bảo toàn ngày chưa hết hạn trên cả 6 bảng |
| **WP-P3** | `frontend/public/_headers` (`Cache-Control` + security headers), kiểm chứng strict build `REQUIRE_VITE_API_BASE_URL=1` & `0` URL `127.0.0.1:8000` lọt bundle | **Đạt** | [`_headers`](../../frontend/public/_headers); `dist/_headers` + `3` `.topojson` đủ trong `dist/`; `0` chuỗi `127.0.0.1:8000` / `localhost:8000` trong `frontend/src/` và `dist/assets/*.js` |
| **WP-P4** | Unit tests, Docker smoke test cục bộ, `RUNBOOK_V2_CUTOVER.md`, commit nguyên tử & push `origin/feat/v2-open-meteo` | **Đạt** | `deploy/ec2/RUNBOOK_V2_CUTOVER.md` (đã hợp nhất sang bản nội bộ ở Wave C.1); `ruff` + **`8/8` `pytest`** + `4/4` `vitest` + strict `vite build` + Docker smoke PASS |

---

## 2. Bảng Đối Chiếu 1–1 Biến Môi Trường & Secrets (v1.0 ↔ v2.0)

| Nhóm | Biến v2.0 chính | Fallback v1.0 | Nơi cấu hình | Mục đích & Cô lập v1.0 |
| :--- | :--- | :--- | :--- | :--- |
| **EC2 Serving** | `STORE_MODE` | `STORE_BACKEND` | `deploy/ec2/.env.v2` | `local` \| `turso_replica` |
| **EC2 Serving** | `TURSO_DB_URL` | `TURSO_DATABASE_URL` | `deploy/ec2/.env.v2` | URL **DB Turso v2** (`libsql://...`) |
| **EC2 Serving** | `TURSO_AUTH_TOKEN` | `TURSO_READONLY_AUTH_TOKEN`, `TURSO_DB_TOKEN` | `deploy/ec2/.env.v2` | **Read-Only token** riêng cho DB v2 |
| **EC2 Serving** | `REPLICA_PATH` | `TURSO_REPLICA_PATH` | `deploy/ec2/.env.v2` | `/app/replica_data/vn_rainfall_v2.db` (`replica_v2_data`) |
| **EC2 Serving** | `SYNC_INTERVAL_SECONDS` | `TURSO_SYNC_INTERVAL_SEC` | `deploy/ec2/.env.v2` | `1800` (giây, kẹp `>= 60`) |
| **EC2 Serving** | `CORS_ALLOW_ORIGINS` | `CORS_ALLOWED_ORIGINS` | `deploy/ec2/.env.v2` | Tự cắt `/` cuối mỗi origin |
| **EC2 Serving** | `APP_ENV` / `ENABLE_API_DOCS` | — | `deploy/ec2/.env.v2` | `APP_ENV=production` tắt `/docs`, `/redoc`, `/openapi.json` |
| **GH Sync Jobs** | `TURSO_DB_URL` ← `secrets.TURSO_V2_DB_URL` | — | GitHub Secrets | Tách biệt khỏi `secrets.TURSO_DB_URL` (v1.0) |
| **GH Sync Jobs** | `TURSO_AUTH_TOKEN` ← `secrets.TURSO_V2_DB_TOKEN` | — | GitHub Secrets | **Read-Write token** riêng cho DB v2 (tách `secrets.TURSO_DB_TOKEN`) |
| **GH Image CI** | `secrets.GITHUB_TOKEN` | — | GitHub Actions mặc định | Push `ghcr.io/<owner>/<repo>-v2:v2-latest` & `v2-<sha>` |
| **Cloudflare UI** | `VITE_API_BASE_URL` + `REQUIRE_VITE_API_BASE_URL=1` | — | Cloudflare Build Env | URL HTTPS backend không có dấu `/` cuối |

---

## 3. Số Liệu Thực Đo (Docker Local & Weighted API Calls)
- **Docker Image (`Dockerfile.v2` / `ds108-v2:local-test`)**:
  - **Dung lượng image**: **`155.08 MB`** (`162,608,123` bytes — dưới ngưỡng `< 250 MB`).
  - **Runtime RAM (`ds108-v2-smoke`)**: **`VmRSS = 60.66 MiB`** (`/proc/1/status`), **`docker stats --no-stream = 103 MiB`** (`< 120 MiB`).
  - **Kiểm tra runtime trong container**: `import libsql` (`0.1.11`) thành công; không có `node`, `lightgbm`, `xgboost`, `pandas`, `numpy`, `scikit-learn`, `mlflow`; `/api/v2/health`, `/api/v2/forecast/28` (`24` giờ), `/api/v2/observations/hourly?unit_ids=28,562,1` (`3 × 24` giờ) và `Access-Control-Allow-Origin` (đã cắt `/` cuối) đều `200 OK`.
- **Ước lượng Weighted Calls Public Open-Meteo (`--dry-run`, `batch_size=24`, trần pacer `420` calls/phút)**:
  - `--mode forecast` (`70` batches HTTP): `ecmwf_ifs` daily (`591.72`) + `ecmwf_ifs` hourly today (`443.0`) + `gfs_seamless` daily (`440.79`) + `cams_global` AQ daily/hourly (`126.0`) = **`1,601.51`** cho các mô hình chuẩn; riêng `ecmwf_ifs025` (`188` ô) ước tính bảo thủ theo `51` thành viên (`958.8`) đưa 1 lượt forecast lên **`2,560.31`** (hoặc ~`1,789.51` nếu tính theo `1` biến yêu cầu `precipitation`).
  - `--mode archive` (`17` batches HTTP, cửa sổ 14 ngày `today-20d..today-7d`, `376` ô): **`413.60`** weighted calls.
  - **Tổng mỗi ngày (`2×forecast + 1×archive`)**: **`5,534.22`** weighted calls theo công thức bảo thủ nhất (với `1` biến ensemble ~`3,992.62` `< 4,800`), nằm an toàn dưới hạn mức `10,000` calls/ngày của Open-Meteo Free Tier.
- **Kết quả Cổng Kiểm Định Tự Động**:
  - `ruff check src/v2 scripts/v2 tests/v2` → `All checks passed!`
  - `pytest tests/v2/ -v` → **`8 passed in 4.39s`**
  - `cd frontend && npm test -- --run` → **`4 passed (4)`** (`1.19s`)
  - `REQUIRE_VITE_API_BASE_URL=1 VITE_API_BASE_URL=https://api.example.com npm run build` → `57 modules transformed`, built in `6.20s` (`dist/_headers` + `3` `.topojson` + `0` URL local).
