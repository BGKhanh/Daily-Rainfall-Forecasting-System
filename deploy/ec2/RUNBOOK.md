# Runbook Vận Hành & Triển Khai Production — Open-Meteo v2.0 (`/opt/rainfall-app`)

> **Mục tiêu:** Cập nhật tại chỗ hạ tầng đang vận hành tại `/opt/rainfall-app` (`docker-compose.prod.yml`, `Caddyfile`, `.env.prod`) với **0 thay đổi** trên `Caddyfile` (`reverse_proxy app:8000`), giữ nguyên cơ sở dữ liệu Turso v1.0 cô lập hoàn toàn, và đảm bảo khả năng **Rollback `< 2 phút`**.

---

## Bảng Đối Chiếu Biến Môi Trường & Secrets

| Thành phần | Tên biến / Secret | Nơi cấu hình | Giá trị / Quy tắc bảo mật |
| :--- | :--- | :--- | :--- |
| **EC2 Serving** | `BACKEND_DOMAIN` | `/opt/rainfall-app/.env.prod` | Tên miền HTTPS public trỏ về Caddy |
| **EC2 Serving** | `IMAGE_TAG` | `/opt/rainfall-app/.env.prod` | `2.0.0` (hoặc `latest` / `sha-<short_sha>`) |
| **EC2 Serving** | `STORE_MODE` | `/opt/rainfall-app/.env.prod` | `turso_replica` (Production EC2) / `local` (test) |
| **EC2 Serving** | `TURSO_DB_URL` | `/opt/rainfall-app/.env.prod` | `libsql://<ten-db-v2>.turso.io` |
| **EC2 Serving** | `TURSO_AUTH_TOKEN` | `/opt/rainfall-app/.env.prod` | **Bắt buộc Read-Only token** (`turso db tokens create <db> --read-only`) |
| **EC2 Serving** | `REPLICA_PATH` | `/opt/rainfall-app/.env.prod` | `/app/replica_data/vn_rainfall_v2.db` (Named Volume `replica_data`) |
| **EC2 Serving** | `SYNC_INTERVAL_SECONDS` | `/opt/rainfall-app/.env.prod` | `1800` (30 phút/lần, tối thiểu `60`) |
| **EC2 Serving** | `CORS_ALLOW_ORIGINS` | `/opt/rainfall-app/.env.prod` | Origin Cloudflare Workers (tự động cắt `/` cuối) |
| **EC2 Serving** | `APP_ENV` | `/opt/rainfall-app/.env.prod` | `production` (ẩn `/docs`, `/redoc`, `/openapi.json`) |
| **GH Sync Jobs** | `TURSO_V2_DB_URL`, `TURSO_V2_DB_TOKEN` | GitHub Repository Secrets | URL & **Read-Write token** riêng của DB Turso v2.0 |
| **Cloudflare UI** | `VITE_API_BASE_URL`, `REQUIRE_VITE_API_BASE_URL=1` | Cloudflare Workers Build | URL HTTPS backend không có dấu `/` cuối |

---

## Bước 1 — Seed Database Cục Bộ lên Turso v2.0 (Kiểm Chứng `10/10` Bảng)

1. Tạo database Turso v2.0 độc lập (không đụng DB v1.0) và cấp riêng **2 token**: Read-Write (cho GitHub Secret `TURSO_V2_DB_TOKEN`) và Read-Only (`--read-only`, cho `/opt/rainfall-app/.env.prod`).
2. Kiểm tra kế hoạch lô bằng `--dry-run` (không cần credentials, không ghi remote):
   ```bash
   python scripts/v2/seed_turso_from_local.py --dry-run
   ```
3. Nạp trực tiếp toàn bộ 10 bảng domain (tự động chọn `libsql` hoặc `hrana`, hỗ trợ resume theo từng `cell_id` với lô `5.000` dòng/transaction) và xác nhận `10/10` bảng khớp `local == remote`:
   ```bash
   python scripts/v2/seed_turso_from_local.py
   ```
   *(Trường hợp gián đoạn mạng hoặc cần nạp lại riêng bảng lịch sử: chạy lại đúng lệnh trên hoặc truyền `--tables weather_daily_history,air_quality_daily`; script tự bỏ qua mọi `cell_id` đã đủ 100% số dòng).*

---

## Bước 2 — Chạy Thử GitHub Actions (`build-image.yml` & `sync-forecast.yml`)

1. Khai báo GitHub Repository Secrets: `TURSO_V2_DB_URL` và `TURSO_V2_DB_TOKEN` (Read-Write token).
2. Trên nhánh `feat/v2-open-meteo`, kích hoạt **`workflow_dispatch`**:
   - `.github/workflows/build-image.yml` (input `version_tag=2.0.0`): build từ `Dockerfile`, kiểm tra cứng `< 250 MB` và push lên `ghcr.io/<owner>/<repo>:2.0.0`, `:latest`, `:sha-<short>`.
   - `.github/workflows/sync-forecast.yml`: chạy thử `dry_run=true` trước, sau đó chạy `dry_run=false`.
   - `.github/workflows/sync-archive.yml`: kiểm tra tương tự với `dry_run=true` → `false`.
3. **Lưu ý quyền pull image trên EC2:** Vào GitHub Packages → chọn package `daily-rainfall-forecasting-system` → chuyển **Visibility sang Public** (khuyến nghị), hoặc chạy `docker login ghcr.io` trên EC2 bằng PAT có quyền `read:packages`.

---

## Bước 3 — Cập Nhật Tại Chỗ Trên EC2 (`/opt/rainfall-app`)

1. Sao lưu cấu hình cũ để sẵn sàng rollback `< 2 phút`:
   ```bash
   cd /opt/rainfall-app
   cp .env.prod .env.prod.v1.bak
   cp docker-compose.prod.yml docker-compose.prod.yml.v1.bak
   ```
2. Cập nhật `.env.prod` theo mẫu `deploy/ec2/.env.prod.example` (điền `TURSO_DB_URL`, **Read-Only `TURSO_AUTH_TOKEN`**, `IMAGE_TAG=2.0.0`, `CORS_ALLOW_ORIGINS`, `BACKEND_DOMAIN`) và khóa quyền:
   ```bash
   chmod 600 .env.prod
   ```
3. Cập nhật `deploy/ec2/docker-compose.prod.yml` lên bản canonical mới (Named Volume `replica_data:/app/replica_data`, `mem_limit: 256m`, healthcheck `/api/v2/health`). **Giữ nguyên hoàn toàn `Caddyfile`** (`reverse_proxy app:8000`).
4. Pull image v2.0 và khởi động lại duy nhất service `app`:
   ```bash
   docker compose -f docker-compose.prod.yml pull
   docker compose -f docker-compose.prod.yml up -d app
   ```
5. Kiểm tra endpoint và bộ nhớ (`< 120 MiB`):
   ```bash
   curl -sf https://<BACKEND_DOMAIN>/api/v2/health
   docker compose -f docker-compose.prod.yml ps
   docker stats --no-stream
   # Nếu cần reload Caddy sau khi chỉnh Caddyfile:
   docker compose -f docker-compose.prod.yml exec caddy caddy reload --config /etc/caddy/Caddyfile
   ```

---

## Bước 4 — Deploy Frontend Cloudflare Workers & Merge `main`

1. Build strict và deploy Frontend SPA lên Cloudflare Workers Assets:
   ```bash
   cd frontend
   REQUIRE_VITE_API_BASE_URL=1 VITE_API_BASE_URL="https://<BACKEND_DOMAIN>" npm run build
   npx wrangler deploy
   ```
2. Nghiệm thu thực địa trên cả Desktop & Mobile (tìm kiếm địa danh trước/sau sáp nhập, biểu đồ 24h hôm nay, bản đồ MapLibre, lịch sử & AQI nhiều tỉnh/xã).
3. Khi đã nghiệm thu ổn định: merge `feat/v2-open-meteo` → `main` và gắn tag phát hành `v2.0.0`.

---

## Quy Trình Rollback Về v1.0 (`< 2 Phút`)

Nếu phát hiện lỗi sau cutover:

```bash
cd /opt/rainfall-app
cp .env.prod.v1.bak .env.prod
cp docker-compose.prod.yml.v1.bak docker-compose.prod.yml
docker compose -f docker-compose.prod.yml up -d app
curl -sf https://<BACKEND_DOMAIN>/health
```

Nếu đã cutover Frontend Cloudflare Workers, dùng **Cloudflare Dashboard → Deployments → Rollback** về phiên bản v1.0 ngay trước đó.
