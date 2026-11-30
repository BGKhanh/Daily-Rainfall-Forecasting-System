# Production Deployment Guide — Open-Meteo v2.0 (Cloudflare Workers + AWS EC2 + Turso)

> **Hướng dẫn vận hành & cutover chi tiết cho `/opt/rainfall-app`:** Xem đầy đủ tại [`deploy/ec2/RUNBOOK.md`](./ec2/RUNBOOK.md).

## Tổng quan kiến trúc v2.0

- **Frontend SPA**: Static Vite + React + MapLibre GL bundle host trên **Cloudflare Workers Assets** (`frontend/wrangler.jsonc`), gọi backend qua HTTPS CORS (`VITE_API_BASE_URL`, không có `/` ở cuối).
- **Backend Serving API**: Python 3.12 non-root runtime container (`Dockerfile`, `requirements-serving.txt`, image `ghcr.io/${GHCR_OWNER:-bgkhanh}/daily-rainfall-forecasting-system:${IMAGE_TAG:-2.0.0}`, RAM `< 120 MiB`, kích thước `< 250 MB`), chạy tại `/opt/rainfall-app` sau **Caddy TLS reverse proxy** (`reverse_proxy app:8000` giữ nguyên).
- **Database**: **Turso v2.0 Primary** (`libsql://...`) đồng bộ Read-Only Embedded Replica (`TURSO_AUTH_TOKEN --read-only`) vào Docker Named Volume `replica_data` (`/app/replica_data/vn_rainfall_v2.db`).
- **Tác vụ đồng bộ định kỳ (GitHub Actions)**:
  - [`.github/workflows/sync-forecast.yml`](../.github/workflows/sync-forecast.yml) (`15 17 * * *`, `30 1 * * *`)
  - [`.github/workflows/sync-archive.yml`](../.github/workflows/sync-archive.yml) (`0 4 * * *`)
  - [`.github/workflows/build-image.yml`](../.github/workflows/build-image.yml) (build `Dockerfile`, assert `< 250 MB`, push GHCR `:2.0.0`, `:latest`, `:sha-<short>`)

## Bộ tệp cấu hình chuẩn trong `deploy/ec2/`

- [`deploy/ec2/docker-compose.prod.yml`](./ec2/docker-compose.prod.yml) — Compose production (`app` + `caddy`, Named Volumes `replica_data`, `caddy_data`, `caddy_config`).
- [`deploy/ec2/.env.prod.example`](./ec2/.env.prod.example) — Template biến môi trường EC2 (`chmod 600 .env.prod` trên máy chủ).
- [`deploy/ec2/Caddyfile.example`](./ec2/Caddyfile.example) — Cấu hình Caddy TLS chuẩn (`reverse_proxy app:8000`).
- [`deploy/ec2/RUNBOOK.md`](./ec2/RUNBOOK.md) — Quy trình 4 bước từ seed Turso → chạy Actions → cập nhật `/opt/rainfall-app` → Cloudflare & Rollback `< 2 phút`.
