# 06 — Hạ tầng & triển khai (phần của C)

## 1. Tài nguyên

| Tài nguyên | Cấu hình | Ghi chú |
|---|---|---|
| Region | `ap-southeast-1` (Singapore) | Gần người dùng Việt Nam |
| EC2 | `t4g.small` (2 vCPU ARM, 2 GB RAM), Ubuntu 24.04 arm64 | Nâng lên `t4g.medium` nếu bị OOM. Image Docker phải là `linux/arm64` |
| EBS | 30 GB gp3 | OS + Docker + dữ liệu Postgres |
| Elastic IP | 1 | Gắn vào EC2. Tên miền trỏ vào IP này |
| Security Group `rg-web` | Inbound 80, 443 từ `0.0.0.0/0`; 22 từ `0.0.0.0/0` **chỉ xác thực bằng key** (cần cho GitHub Actions deploy) | Tắt đăng nhập bằng mật khẩu, bật `fail2ban` |
| S3 bucket | `rg-{tên-miền}-media`, private, chặn mọi truy cập public, bật mã hóa SSE-S3 | Tiền tố `frames/`, `references/`, `demo/`, `backups/` |
| IAM role `rg-ec2-role` | Gắn vào EC2 (instance profile) | Policy chỉ trên bucket này: `s3:GetObject`, `s3:PutObject`, `s3:DeleteObject`, `s3:ListBucket` |
| AWS Budgets | Cảnh báo email ở 10 USD và 15 USD (thực tế + dự báo) | |
| DNS | Bản ghi A `@` (hoặc `app`) → Elastic IP, ở nơi quản lý tên miền | Không cần Route 53 |
| Resend | Tên miền phụ `mail.{domain}` với SPF, DKIM, DMARC | Gửi từ `no-reply@mail.{domain}` |

Chi phí tham khảo: EC2 + Elastic IP + EBS khoảng dưới 1 USD/ngày với `t4g.small`; S3 không đáng kể. Kiểm tra lại trên trang giá AWS và trong Billing. Tắt EC2 khi không dùng trước ngày demo (Elastic IP vẫn giữ nguyên).

## 2. Dựng máy (một lần)

1. Tạo bucket S3, IAM role + policy, Security Group, rồi tạo EC2 với role và SG đó.
2. Gắn Elastic IP và tạo bản ghi A cho tên miền.
3. Trên máy:
   ```bash
   sudo apt update && sudo apt -y upgrade
   curl -fsSL https://get.docker.com | sh && sudo usermod -aG docker ubuntu
   sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
   echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
   sudo apt -y install fail2ban
   sudo mkdir -p /opt/refundguard && sudo chown ubuntu /opt/refundguard
   ```
4. Đặt `infra/docker-compose.yml` và các file `.env.*` vào `/opt/refundguard/`.
5. Đăng nhập GHCR trên máy (`docker login ghcr.io` bằng một PAT chỉ có quyền `read:packages`).
6. Kiểm tra cổng C1: deploy Caddy với trang "hello", mở `https://{domain}` trên điện thoại, cấp quyền camera trong một trang thử.

## 3. Docker Compose (production)

```yaml
# infra/docker-compose.yml
name: refundguard
x-restart: &restart { restart: unless-stopped }

services:
  caddy:
    <<: *restart
    image: ghcr.io/${GH_OWNER}/rg-caddy:${IMAGE_TAG}
    ports: ["80:80", "443:443"]
    environment: { DOMAIN: "${DOMAIN}", ACME_EMAIL: "${ACME_EMAIL}" }
    volumes: [caddy_data:/data, caddy_config:/config]
    depends_on: [bff]
    mem_limit: 96m

  bff:
    <<: *restart
    image: ghcr.io/${GH_OWNER}/rg-bff:${IMAGE_TAG}
    command: ["node", "dist/main.js"]
    env_file: .env.bff
    depends_on:
      postgres: { condition: service_healthy }
      redis: { condition: service_started }
      ai: { condition: service_started }
    healthcheck: { test: ["CMD", "wget", "-qO-", "http://localhost:3000/api/health"], interval: 15s, retries: 5 }
    mem_limit: 384m

  worker:
    <<: *restart
    image: ghcr.io/${GH_OWNER}/rg-bff:${IMAGE_TAG}
    command: ["node", "dist/worker.js"]
    env_file: .env.bff
    depends_on: [bff]
    mem_limit: 256m

  ai:
    <<: *restart
    image: ghcr.io/${GH_OWNER}/rg-ai:${IMAGE_TAG}
    env_file: .env.ai
    expose: ["8000"]
    healthcheck: { test: ["CMD", "python", "-c", "import urllib.request;urllib.request.urlopen('http://localhost:8000/healthz')"], interval: 15s, retries: 5 }
    mem_limit: 384m

  postgres:
    <<: *restart
    image: postgres:16-alpine
    env_file: .env.postgres
    volumes: [pgdata:/var/lib/postgresql/data]
    healthcheck: { test: ["CMD-SHELL", "pg_isready -U $${POSTGRES_USER}"], interval: 10s, retries: 10 }
    mem_limit: 384m

  redis:
    <<: *restart
    image: redis:7-alpine
    command: ["redis-server", "--appendonly", "yes", "--maxmemory", "96mb", "--maxmemory-policy", "noeviction"]
    volumes: [redisdata:/data]
    mem_limit: 128m

volumes: { caddy_data: {}, caddy_config: {}, pgdata: {}, redisdata: {} }
```

`ai`, `postgres`, `redis` không publish port. Chỉ `caddy` lộ ra ngoài.

## 4. Caddy

`infra/caddy/Dockerfile` build SPA rồi copy vào image Caddy:

```dockerfile
FROM node:22-alpine AS web
# build (real BFF) | build:mock (MSW in the bundle; staging until the BFF lands)
ARG WEB_BUILD=build
WORKDIR /repo
COPY . .
RUN corepack enable && pnpm install --frozen-lockfile && pnpm --filter web $WEB_BUILD

FROM caddy:2-alpine
COPY infra/caddy/Caddyfile /etc/caddy/Caddyfile
COPY --from=web /repo/apps/web/dist /srv/web
```

```caddyfile
# infra/caddy/Caddyfile
{
  email {$ACME_EMAIL}
}

{$DOMAIN} {
  encode zstd gzip
  header {
    Strict-Transport-Security "max-age=31536000"
    X-Content-Type-Options "nosniff"
    Referrer-Policy "strict-origin-when-cross-origin"
    Permissions-Policy "camera=(self)"
  }

  handle /api/* {
    request_body { max_size 6MB }
    reverse_proxy bff:3000 {
      header_up X-Request-Id {http.request.uuid}
    }
  }

  @msw path /mockServiceWorker.js
  header @msw Cache-Control "no-cache"

  handle {
    root * /srv/web
    try_files {path} /index.html
    file_server
  }
}
```

Staging chạy bản mock: `docker compose build --build-arg WEB_BUILD=build:mock caddy`. Bản mock giữ dữ liệu trong trình duyệt (localStorage + IndexedDB), không dùng BFF.

## 5. Biến môi trường

Mỗi service có `.env.example` trong repo; file `.env.*` thật chỉ nằm trên máy chủ và máy dev.

**`.env` (cho compose):** `GH_OWNER`, `IMAGE_TAG`, `DOMAIN`, `ACME_EMAIL`

**`.env.bff`** (dùng cho cả `bff` và `worker`)

| Biến | Ví dụ / mặc định | Ghi chú |
|---|---|---|
| `NODE_ENV` | `production` | |
| `PORT` | `3000` | |
| `APP_BASE_URL` | `https://{domain}` | Dùng trong link email, QR |
| `DATABASE_URL` | `postgresql://rg:***@postgres:5432/rg` | |
| `REDIS_URL` | `redis://redis:6379` | |
| `JWT_SECRET` | 32+ byte ngẫu nhiên | |
| `AWS_REGION` | `ap-southeast-1` | Thông tin xác thực lấy từ IAM role |
| `S3_BUCKET` | `rg-...-media` | |
| `AI_SERVICE_URL` | `http://ai:8000` | |
| `AI_SERVICE_TOKEN` | 32+ byte ngẫu nhiên | Giống bên `ai` |
| `RESEND_API_KEY` | | |
| `MAIL_FROM` | `RefundGuard <no-reply@mail.{domain}>` | |
| `DEMO_MODE` | `true` khi chấm | |
| `DEMO_SELLER_PASSWORD` | | Dùng cho seed |
| `UPLOAD_GRACE_S` | `3` | |
| `MAX_STEP_ATTEMPTS` | `2` | |
| `MAX_CHALLENGES_PER_REQUEST` | `3` | |
| `CHALLENGE_IDLE_TIMEOUT_MIN` | `15` | |
| `REQUEST_RATE_PER_IP_HOUR` | `30` | BR-02 |
| `REQUEST_RATE_PER_EMAIL_HOUR` | `5` | BR-02 |
| `PHASH_DUP_THRESHOLD` | `5` | |
| `BATCH_ALERT_MIN_REQUESTS` | `3` | |
| `BATCH_ALERT_WINDOW_DAYS` | `7` | |

**`.env.ai`**

| Biến | Ví dụ / mặc định | Ghi chú |
|---|---|---|
| `AI_SERVICE_TOKEN` | | Giống bên bff |
| `AWS_REGION`, `S3_BUCKET` | | Chỉ đọc |
| `LLM_PROVIDER` | `anthropic` \| `openai` | |
| `LLM_FAST_MODEL` / `LLM_STRONG_MODEL` | | A1 chốt |
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` | | Key **production**, có giới hạn chi tiêu |
| `LLM_TIMEOUT_FAST_S` / `LLM_TIMEOUT_STRONG_S` | `8` / `60` | |
| `LLM_MAX_RETRIES` | `2` | |
| `LLM_PRICES_JSON` | `{"<model>":{"in":…,"out":…}}` | USD / 1 triệu token, để ước tính chi phí |
| `LOG_LEVEL` | `info` | |

**`.env.postgres`:** `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`

## 6. CI/CD (GitHub Actions)

`.github/workflows/ci.yml` — chạy trên mọi PR: lint, typecheck, unit test (web, bff, ai); kiểm `contracts/` đã sinh type mới nhất.

`.github/workflows/deploy.yml` — chạy khi push vào `main`:
1. `docker/setup-qemu-action` + `docker/setup-buildx-action`, build 3 image `rg-caddy`, `rg-bff`, `rg-ai` cho `linux/arm64`, gắn tag `sha-{short}` và `latest`, đẩy lên GHCR, có cache. Có thể dùng runner ARM của GitHub nếu repo được phép, để build nhanh hơn QEMU.
2. SSH vào EC2 (`appleboy/ssh-action`, key trong `secrets.EC2_SSH_KEY`) và chạy `infra/scripts/deploy.sh sha-{short}`.

`infra/scripts/deploy.sh`:
```bash
#!/usr/bin/env bash
set -euo pipefail
cd /opt/refundguard
TAG="$1"
sed -i "s/^IMAGE_TAG=.*/IMAGE_TAG=${TAG}/" .env
docker compose pull
docker compose up -d postgres redis
docker compose run --rm bff npx prisma migrate deploy
docker compose up -d --remove-orphans
docker image prune -f
curl -fsS "https://$(grep ^DOMAIN= .env | cut -d= -f2)/api/health"
```

**Rollback:** `./deploy.sh sha-{tag-trước}`. Migration phải tương thích ngược: chỉ thêm cột/bảng, không xóa hay đổi tên trong tuần này.

## 7. Vận hành

| Việc | Lệnh |
|---|---|
| Xem log | `docker compose logs -f --tail=200 bff worker ai` |
| Khởi động lại một service | `docker compose restart ai` |
| Vào DB | `docker compose exec postgres psql -U rg rg` |
| Seed lại dữ liệu demo | `docker compose run --rm bff node dist/scripts/seed.js --reset` |
| Backup thủ công | `infra/scripts/backup.sh` (pg_dump → gzip → `s3://…/backups/`) |
| Backup tự động | cron hằng ngày 03:00 chạy `backup.sh` |
| Kiểm tra RAM | `docker stats --no-stream`, `free -h` |

**Trước buổi chấm (01–02/12):** backup DB, chạy `seed --reset`, kiểm tra `DEMO_MODE=true`, test luồng trên 2 điện thoại, kiểm tra hạn mức API key và AWS Billing, đặt ngưỡng cảnh báo chi tiêu trên console của nhà cung cấp LLM.

## 8. Môi trường dev

`infra/docker-compose.dev.yml` chạy `postgres` và `redis` (publish 5432, 6379). `bff`, `web`, `ai` chạy trực tiếp trên máy dev. S3 khi dev: dùng chung bucket với tiền tố `dev/{tên}/`, xác thực bằng AWS profile cá nhân (không dùng key root).

Test camera trên điện thoại cần HTTPS: dùng môi trường đã deploy, hoặc một tunnel HTTPS tới Vite dev server.

## 9. Danh sách kiểm tra bảo mật

- [ ] Không có secret trong repo; `.env*` nằm trong `.gitignore` (trừ `.env.example`).
- [ ] SSH chỉ bằng key; đã tắt `PasswordAuthentication`; `fail2ban` đang chạy.
- [ ] Bucket S3 chặn mọi truy cập public; ảnh chỉ xem qua presigned URL.
- [ ] `ai`, `postgres`, `redis` không publish port.
- [ ] `AI_SERVICE_TOKEN`, `JWT_SECRET` là chuỗi ngẫu nhiên đủ dài.
- [ ] Đã bật AWS Budgets; API key của LLM có giới hạn chi tiêu.
- [ ] Cookie có `Secure`, `HttpOnly`, `SameSite=Lax`.
