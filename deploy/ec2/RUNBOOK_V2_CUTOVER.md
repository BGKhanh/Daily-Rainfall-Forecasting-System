# Runbook Vận Hành & Cutover — Open-Meteo v2.0 (EC2 + Turso + Cloudflare Workers)

## 1. Bảng Đối Chiếu 1–1 Biến Môi Trường & GitHub Secrets

> **Nguyên tắc sống còn:** Tuyệt đối **không dùng lại** `TURSO_DB_URL` / `TURSO_DB_TOKEN` của v1.0 đang vận hành live (`39,52 MB`). Hệ thống v2.0 dùng database Turso độc lập (`~271,31 MB`) với cặp secrets tách biệt.

| Thành phần | Tên biến chính (v2.0) | Fallback hỗ trợ trong code | Nơi cấu hình | Giá trị / Ghi chú bảo mật |
| :--- | :--- | :--- | :--- | :--- |
| **EC2 Backend** | `STORE_MODE` | `STORE_BACKEND` | `deploy/ec2/.env.v2` | `turso_replica` (Production EC2) / `local` (dev, test) |
| **EC2 Backend** | `TURSO_DB_URL` | `TURSO_DATABASE_URL` | `deploy/ec2/.env.v2` | `libsql://<vn-rainfall-v2>.turso.io` |
| **EC2 Backend** | `TURSO_AUTH_TOKEN` | `TURSO_READONLY_AUTH_TOKEN`, `TURSO_DB_TOKEN` | `deploy/ec2/.env.v2` | **Bắt buộc Read-Only token** (`--read-only`) |
| **EC2 Backend** | `REPLICA_PATH` | `TURSO_REPLICA_PATH` | `deploy/ec2/.env.v2` | `/app/replica_data/vn_rainfall_v2.db` (Named Volume `replica_v2_data`) |
| **EC2 Backend** | `SYNC_INTERVAL_SECONDS` | `TURSO_SYNC_INTERVAL_SEC` | `deploy/ec2/.env.v2` | `1800` (30 phút đồng bộ nền 1 lần, kẹp tối thiểu `60`) |
| **EC2 Backend** | `CORS_ALLOW_ORIGINS` | `CORS_ALLOWED_ORIGINS` | `deploy/ec2/.env.v2` | Origin Cloudflare Workers, tự cắt `/` ở cuối |
| **EC2 Backend** | `APP_ENV` | — | `deploy/ec2/.env.v2` | `production` (ẩn `/docs`, `/redoc`, `/openapi.json`) |
| **EC2 Caddy** | `BACKEND_DOMAIN` | — | `deploy/ec2/.env.v2` | Tên miền public trỏ về Caddy |
| **GH Actions Sync** | `secrets.TURSO_V2_DB_URL` → `TURSO_DB_URL` | — | GitHub Actions Secrets | URL database Turso v2.0 |
| **GH Actions Sync** | `secrets.TURSO_V2_DB_TOKEN` → `TURSO_AUTH_TOKEN` | — | GitHub Actions Secrets | **Read-Write token** riêng cho database Turso v2.0 |
| **GH Actions Image** | `secrets.GITHUB_TOKEN` | — | GitHub Actions mặc định | Push image lên `ghcr.io/<owner>/<repo>-v2:v2-latest` |
| **Cloudflare Frontend** | `VITE_API_BASE_URL` + `REQUIRE_VITE_API_BASE_URL=1` | — | Cloudflare Workers Build | URL HTTPS backend không có dấu `/` cuối |

---

## 2. Khởi Tạo Database Turso v2.0 (1 Lần Duy Nhất Trước Cutover)

1. Tạo database Turso mới (tách biệt khỏi DB v1.0) và import file `data/v2_local/vn_rainfall_v2.db` đã chuẩn hóa DDL v4.1 + bản vá Wave B.2:
   ```bash
   # Khuyến nghị kiểm tra pragma trước khi import
   sqlite3 data/v2_local/vn_rainfall_v2.db "PRAGMA wal_checkpoint(TRUNCATE); PRAGMA journal_mode=DELETE; PRAGMA integrity_check;"

   turso db create vn-rainfall-v2 --from-file data/v2_local/vn_rainfall_v2.db
   turso db show vn-rainfall-v2 --url
   ```
2. Cấp **2 token riêng biệt** theo nguyên tắc tối thiểu quyền:
   ```bash
   # Token 1 (Read-Write): nạp vào GitHub Secret `TURSO_V2_DB_TOKEN`
   turso db tokens create vn-rainfall-v2

   # Token 2 (Read-Only): nạp vào `TURSO_AUTH_TOKEN` trong `deploy/ec2/.env.v2` trên EC2
   turso db tokens create vn-rainfall-v2 --read-only
   ```
3. Khai báo GitHub Repository Secrets: `TURSO_V2_DB_URL` và `TURSO_V2_DB_TOKEN`.

---

## 3. Deploy Song Song Lên EC2 (`127.0.0.1:8001`)

Container v1.0 vẫn tiếp tục chạy bình thường trên mạng Docker `app:8000`. Container v2.0 chạy song song ở `127.0.0.1:8001` (`mem_limit: 256m`):

```bash
cd /opt/ds108/deploy/ec2
cp .env.v2.example .env.v2
# Chỉnh .env.v2 với TURSO_DB_URL, TURSO_AUTH_TOKEN (read-only), CORS_ALLOW_ORIGINS, BACKEND_DOMAIN

docker compose -f docker-compose.v2.yml pull
docker compose -f docker-compose.v2.yml up -d
# Cho phép container Caddy (trong docker-compose.prod.yml) gọi nội bộ tới `rainfall-v2-app:8000`
V2_CID=$(docker compose -f docker-compose.v2.yml ps -q rainfall-v2-app)
docker network connect ec2_default "$V2_CID" || true
docker compose -f docker-compose.v2.yml ps
```

---

## 4. Kiểm Thử Pre-Cutover Trên EC2 Trước Khi Chuyển Traffic

```bash
# Kiểm tra health (xác nhận store_mode=turso_replica, db_ready=true, zero secret leak)
curl -sf http://127.0.0.1:8001/api/v2/health | jq .

# Kiểm tra các API cốt lõi
curl -sf "http://127.0.0.1:8001/api/v2/locations/search?q=Bình+Dương&mode=pre_merger" | jq '.results[0]'
curl -sf "http://127.0.0.1:8001/api/v2/forecast/28?model=ecmwf_ifs" | jq '.today_hourly | length'
curl -sf "http://127.0.0.1:8001/api/v2/observations/hourly?unit_ids=28,562,1" | jq '.series | length'

# Kiểm tra RAM container < 120 MiB
docker stats --no-stream
```

---

## 5. Cutover Caddy & Triển Khai Cloudflare Workers Frontend

1. Cập nhật `Caddyfile` sang template `deploy/ec2/Caddyfile.v2.example` (`reverse_proxy rainfall-v2-app:8000` khi Caddy chạy trong `docker-compose.prod.yml` và đã nối mạng `ec2_default`, hoặc `127.0.0.1:8001` nếu dùng Caddy native trên host), kiểm tra & reload không gián đoạn:
   ```bash
   caddy validate --config /path/to/Caddyfile
   docker compose -f docker-compose.prod.yml exec caddy caddy reload --config /etc/caddy/Caddyfile
   ```
2. Build & deploy Frontend SPA lên Cloudflare Workers Assets (với `VITE_API_BASE_URL` trỏ về domain Caddy):
   ```bash
   cd frontend
   REQUIRE_VITE_API_BASE_URL=1 VITE_API_BASE_URL="https://api.your-domain.example" npm run build
   npx wrangler deploy
   ```
3. Kích hoạt thử GitHub Actions workflows `v2-sync-forecast.yml` và `v2-sync-archive.yml` qua `workflow_dispatch` (trước tiên với `dry_run=true`, sau đó chạy thật).

---

## 6. Quy Trình Rollback Về v1.0 (`< 5 Phút`)

Vì container `v1.0` (`app:8000`), database Turso `v1.0`, và `docker-compose.prod.yml` đều còn nguyên vẹn:

1. **Hoàn nguyên upstream Caddy về v1.0 (< 1 phút):**
   ```bash
   # Đổi `reverse_proxy 127.0.0.1:8001` -> `reverse_proxy app:8000` trong Caddyfile
   docker compose -f deploy/ec2/docker-compose.prod.yml exec caddy caddy reload --config /etc/caddy/Caddyfile
   curl -sf https://api.your-domain.example/health
   ```
2. **Rollback Cloudflare Workers Assets về version v1.0 trước đó (< 2 phút):**
   ```bash
   cd frontend
   npx wrangler deployments list
   npx wrangler rollback <PREVIOUS_V1_VERSION_ID>
   ```
3. *(Tùy chọn)* Dừng tạm container v2.0 để giải phóng RAM nếu cần điều tra thêm:
   ```bash
   docker compose -f deploy/ec2/docker-compose.v2.yml stop
   ```
