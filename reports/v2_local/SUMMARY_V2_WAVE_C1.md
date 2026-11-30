# Báo Cáo Tổng Kết Mini-Task v2.0 — Wave C.1 (`Canonical Packaging & Turso Direct Seeder`)

## 1. Bảng Đối Chiếu DoD (Definition of Done)

| Hạng mục | Yêu cầu chi tiết | Trạng thái | Bằng chứng thực tế |
| :--- | :--- | :--- | :--- |
| **Guardrails & Dọn Working Tree** | Giữ nguyên `main` (`4670d345e8e5eef8e9a0fd3e428453f38d2c93e1`); khôi phục diff vô ý ở 2 tệp frontend; không ghi Turso/EC2/Cloudflare thật trong phạm vi Wave C.1 | **Đạt** | `git checkout -- frontend/src/components/ObservationsTabV2.tsx frontend/src/__tests__/App.test.tsx`; mọi kiểm thử chạy bằng `--dry-run`, fake `libsql` + Docker cục bộ |
| **WP-1: Bộ tệp Canonical (`/opt/rainfall-app`)** | Ghi đè `Dockerfile`, `requirements-serving.txt`, `deploy/ec2/docker-compose.prod.yml`, `deploy/ec2/.env.prod.example`, `deploy/ec2/Caddyfile.example`, `.env.example`; xóa `Dockerfile.v2`, `requirements-v2.txt`, `*.v2.*`, `.env.serving.example`, `.env.ingest.example` | **Đạt** | [`Dockerfile`](../../Dockerfile), [`requirements-serving.txt`](../../requirements-serving.txt), [`docker-compose.prod.yml`](../../deploy/ec2/docker-compose.prod.yml) (`app` + `caddy`, `expose: ["8000"]`, `replica_data:/app/replica_data`), [`Caddyfile.example`](../../deploy/ec2/Caddyfile.example) (`reverse_proxy app:8000`), `0` tệp dư thừa còn sót |
| **WP-2: Chuẩn hóa Workflows & GHCR** | Đổi `v2-*.yml` → `sync-forecast.yml`, `sync-archive.yml`, `build-image.yml` (`ghcr.io/${REPO_LOWER}` với 3 tag `:${VERSION_TAG}`, `:latest`, `:sha-${SHORT_SHA}`); xóa `scheduled_ingest.yml`; gọn hóa `ci.yml` không cần LFS | **Đạt** | [`build-image.yml`](../../.github/workflows/build-image.yml), [`sync-forecast.yml`](../../.github/workflows/sync-forecast.yml), [`sync-archive.yml`](../../.github/workflows/sync-archive.yml), [`ci.yml`](../../.github/workflows/ci.yml) (`tier1-ci` + `docker-smoke` dùng `init_ddl_v4` & `V2_SQLITE_DB_PATH`) |
| **WP-3: Nâng cấp `seed_turso_from_local.py` & Tests** | `?mode=ro`, ưu tiên `os.environ` → `.env`, `--transport auto\|libsql\|hrana`, `--dry-run`, `--tables` whitelist, `--batch-size 5000`, resume từng `cell_id` bằng `INSERT OR REPLACE`, đối chiếu `10/10` bảng, test fake `libsql` + idempotent + partial cell resume | **Đạt** | [`seed_turso_from_local.py`](../../scripts/v2/seed_turso_from_local.py), [`test_seed_turso_from_local.py`](../../tests/v2/test_seed_turso_from_local.py); dry-run DB thật: `3,804,279` dòng / `893` batches (`10/10` bảng domain) |
| **WP-4: `deploy/ec2/RUNBOOK.md` & Kiểm định** | Hợp nhất `RUNBOOK.md` nội bộ (4 bước + Rollback `< 2 phút`), cập nhật `deploy/README.md`, xóa `RUNBOOK_V2_CUTOVER.md`, build & smoke test Docker cục bộ (`< 250 MB`, `< 120 MiB`), dọn container test | **Đạt** | `deploy/ec2/RUNBOOK.md` (local-only, gitignored), [`deploy/README.md`](../../deploy/README.md); image **`155.08 MB`**, `VmRSS = 56.73 MiB` (`58,096 KB`), `docker stats = 46.71 MiB` |

---

## 2. Danh Sách Tệp Thêm / Sửa / Xóa

- **Thêm mới:**
  - `deploy/ec2/.env.prod.example`
  - `deploy/ec2/RUNBOOK.md`
  - `.github/workflows/build-image.yml`
  - `.github/workflows/sync-archive.yml`
  - `.github/workflows/sync-forecast.yml`
  - `scripts/v2/seed_turso_from_local.py`
  - `tests/v2/test_seed_turso_from_local.py`
  - `reports/v2_local/SUMMARY_V2_WAVE_C1.md`
- **Cập nhật (ghi đè chuẩn hóa sang v2.0):**
  - `Dockerfile`, `requirements-serving.txt`, `.env.example`
  - `deploy/ec2/docker-compose.prod.yml`, `deploy/ec2/Caddyfile.example`, `deploy/README.md`
  - `.github/workflows/ci.yml`
- **Xóa (loại bỏ bản sao hậu tố `v2` & workflow/env v1.0 thừa):**
  - `Dockerfile.v2`, `requirements-v2.txt`
  - `deploy/ec2/docker-compose.v2.yml`, `deploy/ec2/.env.v2.example`, `deploy/ec2/Caddyfile.v2.example`, `deploy/ec2/RUNBOOK_V2_CUTOVER.md`
  - `.env.serving.example`, `.env.ingest.example`
  - `.github/workflows/v2-build-image.yml`, `.github/workflows/v2-sync-archive.yml`, `.github/workflows/v2-sync-forecast.yml`, `.github/workflows/scheduled_ingest.yml`

---

## 3. Số Đo Thực Tế (Docker, Dry-Run & Kiểm Định Tự Động)

- **Docker Image (`Dockerfile` → `ds108-app:2.0.0-test`, đã xóa sau kiểm thử):**
  - **Dung lượng:** **`162,608,123` bytes (`155.08 MB`)** — đạt `< 250 MB`.
  - **Smoke Runtime (`STORE_MODE=local`, `V2_SQLITE_DB_PATH=/data/vn_rainfall_v2.db`, `APP_ENV=production`):**
    - `GET /api/v2/health` → **`HTTP/1.1 200 OK`** (`status: "healthy"`, `integrity_check: "ok"`, `db_ready: true`, `admin_units_count: 745`, `aliases_count: 15633`, `history: 2001-01-01..2026-11-20`, `forecast: 2026-11-18..2026-12-04`, `aq: 2022-08-04..2026-12-02`).
    - `Access-Control-Allow-Origin` tự cắt `/` cuối (`https://daily-rainfall-forecasting-system.22520630.workers.dev`).
    - `GET /docs` → **`404`**.
    - **`VmRSS`:** **`58,096 KB` (`56.73 MiB`)**, `docker stats --no-stream`: **`46.71 MiB`** — đạt `< 120 MiB`.
    - Imports verified in container: `fastapi 0.162.4`, `uvicorn 0.54.0`, `libsql`.
- **Dry-Run (`scripts/v2/seed_turso_from_local.py --dry-run` trên `data/v2_local/vn_rainfall_v2.db`, `batch_size=5000`):**
  - Tổng cộng **`10/10` bảng domain**: **`3,804,279` dòng**, **`893` batches** (`air_quality_daily`: `199,332` dòng / `126` cells / `126` batches; `weather_daily_history`: `3,555,080` dòng / `376` cells / `752` batches).
- **Dry-Run (`scripts/v2/sync_turso_production.py`):**
  - `--mode forecast`: **`70` HTTP batches**, **`2,560.31` weighted calls** (ước tính bảo thủ).
  - `--mode archive`: **`17` HTTP batches** (`2026-11-10`..`2026-11-23`), **`413.6` weighted calls**.
- **Cổng Kiểm Định Tự Động:**
  - `ruff check src/v2 scripts/v2 tests/v2`: `All checks passed!`
  - `pytest tests/v2/ -v`: **`12 passed`** (`test_api_v2.py` + `test_production_packaging_v2.py` + `test_seed_turso_from_local.py`).
  - `cd frontend && npm test -- --run`: **`4 passed (4)`** (`vitest`).
  - `REQUIRE_VITE_API_BASE_URL=1 VITE_API_BASE_URL=https://api.example.com npm run build`: **`57 modules transformed`**, `dist/_headers`, `3` tệp `.topojson` tại `dist/map_v2/`, **`0`** URL local (`127.0.0.1:8000` / `localhost:8000`) trong `dist/assets/*.js`.
