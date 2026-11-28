# 02 — Kiến trúc

## 1. Tổng quan

Một EC2 chạy docker compose. Chỉ Caddy mở ra internet. Ảnh lưu trên S3. AI gọi API của OpenAI hoặc Anthropic qua lớp adapter trong AI service.

```mermaid
flowchart LR
  subgraph Clients
    BUYER[Người mua<br/>trình duyệt điện thoại]
    SELLER[Người bán<br/>trình duyệt]
  end

  subgraph EC2["EC2 t4g.small · docker compose"]
    CADDY[caddy<br/>HTTPS + file tĩnh SPA]
    BFF[bff<br/>NestJS API]
    WORKER[worker<br/>NestJS + BullMQ]
    AI[ai<br/>Python FastAPI]
    PG[(postgres)]
    REDIS[(redis)]
  end

  S3[(S3 bucket<br/>private)]
  LLM[OpenAI / Anthropic API]
  MAIL[Resend]

  BUYER --> CADDY
  SELLER --> CADDY
  CADDY -- /api/* --> BFF
  BFF --> PG
  BFF --> REDIS
  WORKER --> PG
  WORKER --> REDIS
  BFF -- "/v1/steps/check (đồng bộ)" --> AI
  WORKER -- "/v1/verdicts (bất đồng bộ)" --> AI
  BFF -- PutObject / presign --> S3
  AI -- GetObject (chỉ đọc) --> S3
  AI --> LLM
  BFF --> MAIL
  WORKER --> MAIL
```

## 2. Thành phần

| Container | Công nghệ | Trách nhiệm | Không làm |
|---|---|---|---|
| `caddy` | Caddy 2 | TLS tự động (Let's Encrypt), phục vụ file build của SPA, chuyển `/api/*` tới `bff`, giới hạn kích thước body | Logic nghiệp vụ |
| `bff` | Node 22, NestJS, Prisma | Auth người bán, catalog SKU, tạo hồ sơ (kèm rate limit), **phiên thử thách và hạn giờ**, upload S3, gọi AI chấm nhịp (đồng bộ), tìm ảnh trùng, đẩy job | Gọi LLM trực tiếp |
| `worker` | Cùng image với `bff`, entry `worker.ts` | Job `verdict` (gọi AI, lưu kết luận, cập nhật trạng thái), job `batch-alert`, job `email` | Phục vụ HTTP |
| `ai` | Python 3.12, FastAPI | Sinh thử thách, chấm nhịp, tính hash ảnh, kết luận + công thức điểm, trợ lý (P1). **Không trạng thái**, chỉ đọc S3 | Ghi DB, tự lưu phiên |
| `postgres` | Postgres 16 | Toàn bộ dữ liệu nghiệp vụ (`03`) | |
| `redis` | Redis 7 (AOF bật) | Hàng đợi BullMQ, rate limit | Lưu dữ liệu lâu dài |

Dịch vụ bên ngoài: **S3** (ảnh), **OpenAI/Anthropic** (LLM), **Resend** (email).

## 3. Luồng chính

### 3.1 Phát nhịp và chấm nhịp (đồng bộ)

```mermaid
sequenceDiagram
  participant W as Web (điện thoại)
  participant B as bff
  participant S as S3
  participant A as ai
  participant L as LLM

  W->>B: POST /api/buyer/challenges/{challengeId}/next-step
  B->>B: Chọn nhịp kế tiếp, set issued_at=now, deadline_at=now+time_limit_s
  B-->>W: step (kind, instructionVi, params, deadlineAt, serverNow)
  Note over W: Hiện hướng dẫn + đếm ngược theo deadlineAt - serverNow
  W->>B: POST /api/buyer/steps/{stepId}/frames (JPEG + captureMeta)
  B->>B: Kiểm received_at ≤ deadline_at + grace, kiểm lượt thử
  alt quá hạn
    B-->>W: outcome=late (không gọi AI)
  else trong hạn
    B->>S: PutObject frames/...
    B->>A: POST /v1/steps/check (s3_key, step, context)
    A->>S: GetObject
    A->>L: fast model + câu hỏi kiểm chứng (JSON schema)
    L-->>A: observations
    A->>A: code quyết định outcome + hint, tính phash
    A-->>B: outcome, observations, hint, phash, llm_usage
    B->>B: Lưu frame, cập nhật step, ghi llm_calls
    B-->>W: outcome, hintVi, next (retry | next_step | challenge_completed)
  end
```

Mục tiêu độ trễ: AI ≤ 3 giây (trung vị), toàn vòng ≤ 5 giây trên 4G.

### 3.2 Kết luận (bất đồng bộ)

```mermaid
sequenceDiagram
  participant B as bff
  participant Q as Redis/BullMQ
  participant K as worker
  participant A as ai
  participant M as Resend

  B->>B: Nhịp cuối xong → challenge.completed, request.analyzing
  B->>Q: add job verdict {challengeId}
  Q->>K: job
  K->>K: Gom steps + frames + ảnh chuẩn + capture meta
  K->>K: Tìm ảnh trùng bằng SQL (Hamming trên phash)
  K->>A: POST /v1/verdicts
  A->>A: strong model → quan sát; code tính 6 tín hiệu, luật cứng, điểm, nhãn
  A-->>K: verdict JSON
  K->>K: Lưu verdicts, llm_calls; request.awaiting_review
  K->>Q: add job batch-alert {sellerId, productId}
  K->>M: Email người bán "Có hồ sơ chờ duyệt"
```

Job `verdict`: thử lại 3 lần, backoff mũ (5s, 20s, 60s). Hết lượt → `analysis_failed`.

### 3.3 Tạo hồ sơ và duyệt

Người mua `POST /api/buyer/requests` → bff kiểm rate limit, tạo hồ sơ `draft` + token theo dõi, đặt cookie `rg_buyer` → trả link theo dõi → job `email` gửi link tới email người mua nhập.

Người bán `POST /api/seller/requests/{id}/decision` → bff cập nhật trạng thái → job `email` cho người mua. Với `reshoot`, bff tạo token theo dõi mới và gửi link.

## 4. Bảo mật

- **Mạng:** Security Group mở 80/443 cho mọi nơi; 22 chỉ dùng xác thực bằng key (xem `06`). Trong compose, chỉ `caddy` publish port; `ai`, `postgres`, `redis` không lộ ra ngoài.
- **Giữa các service:** `bff`/`worker` gọi `ai` kèm header `X-Internal-Token` (secret dùng chung). `ai` từ chối mọi request không có header này.
- **Phiên:**
  - Người bán: JWT trong cookie `rg_seller` (httpOnly, Secure, SameSite=Lax), hạn 12 giờ.
  - Người mua (MVP không có OTP): JWT trong cookie `rg_buyer`, hạn 2 giờ, chứa `sellerId` và `requestIds[]`. Cookie được cấp khi tạo hồ sơ, hoặc khi đổi token của link theo dõi.
  - Link theo dõi: token ngẫu nhiên 32 byte, chỉ lưu bản hash, đổi lấy cookie `rg_buyer` cho đúng một hồ sơ. Token là thứ duy nhất chứng minh quyền với hồ sơ, nên không ghi token vào log.
  - *(sau MVP)* OTP email: phiên người mua gắn với email đã xác thực.
- **CSRF:** cùng origin qua Caddy + SameSite=Lax + bắt buộc header `X-Requested-With: rg-web` cho mọi request thay đổi dữ liệu.
- **AWS:** EC2 dùng IAM role (instance profile). bff: `s3:PutObject`, `s3:GetObject` trên bucket; ai: chỉ `s3:GetObject`. Hai container dùng chung role của máy, nên quyền tách ở mức code; ghi rõ là giới hạn đã chấp nhận. Không có access key trong `.env`.
- **Upload:** chỉ nhận `image/jpeg`; tối đa 2 MB cho khung hình, 5 MB cho ảnh chuẩn; kiểm magic bytes; ảnh do server đặt tên (UUID).
- **Rate limit:** tạo hồ sơ theo IP và theo email (BR-02); `frames` tối đa 30 request/phút/phiên; đăng nhập người bán 10 lần/phút/IP.
- **Rủi ro đã chấp nhận của MVP:** không xác minh mã đơn và email, nên ai có link shop cũng tạo được hồ sơ. Người bán luôn thấy nhãn "chưa xác minh"; luật `duplicate_across_requests` coi mọi ảnh trùng giữa hai hồ sơ là gian lận.
- **Dữ liệu cá nhân:** ảnh có thể chứa mặt người, địa chỉ. Chỉ giữ trong thời gian demo. Có lệnh xóa toàn bộ dữ liệu demo.

## 5. Cấu hình

Mọi tham số nghiệp vụ đặt bằng biến môi trường, có mặc định. Danh sách đầy đủ ở `06-infra-deployment.md`. Các tham số chính:

| Biến | Mặc định | Dùng ở |
|---|---|---|
| `UPLOAD_GRACE_S` | 3 | bff |
| `MAX_STEP_ATTEMPTS` | 2 | bff |
| `MAX_CHALLENGES_PER_REQUEST` | 3 | bff |
| `CHALLENGE_IDLE_TIMEOUT_MIN` | 15 | bff |
| `PHASH_DUP_THRESHOLD` | 5 | worker |
| `BATCH_ALERT_MIN_REQUESTS` / `BATCH_ALERT_WINDOW_DAYS` | 3 / 7 | worker |
| `LLM_PROVIDER` / `LLM_FAST_MODEL` / `LLM_STRONG_MODEL` | — | ai |
| `DEMO_MODE` | false | bff, web (qua `/api/public/config`) |

## 6. Quan sát và log

- Log JSON ra stdout ở mọi service, có `request_id` (header `X-Request-Id`, do Caddy/bff sinh và truyền sang ai). Xem bằng `docker compose logs`.
- Bảng `llm_calls` ghi token, độ trễ, chi phí ước tính của từng lần gọi LLM. Đây là nguồn số liệu cho chi phí và độ trễ trên slide.
- `GET /api/health` (bff) và `GET /healthz` (ai) cho healthcheck của compose.

## 7. Mục tiêu hiệu năng (đủ cho buổi chấm)

- 5 phiên chụp đồng thời không lỗi (test tải ngày 01/12).
- Chấm nhịp: AI p50 ≤ 3 giây, p95 ≤ 6 giây.
- Kết luận: ≤ 60 giây từ khi xong nhịp cuối đến khi người bán thấy.
- Trang người bán tải ≤ 2 giây (ảnh dùng presigned URL, thu nhỏ sẵn ~1024 px).

## 8. Quyết định kiến trúc và đánh đổi

| Quyết định | Lý do | Đánh đổi |
|---|---|---|
| Compose trên 1 EC2 | Nhóm quen, deploy nhanh, rẻ | Không HA. Chấp nhận được cho buổi demo |
| AI service tách riêng bằng Python | A làm việc độc lập; hệ sinh thái AI của Python | Thêm một hop mạng nội bộ (không đáng kể) |
| AI service không giữ trạng thái | A test độc lập, không phụ thuộc DB của C | bff phải gom đủ ngữ cảnh khi gọi |
| Chấm nhịp đồng bộ, kết luận bất đồng bộ | Người mua cần phản hồi ngay; kết luận lâu hơn | Cần xử lý timeout ở bước chấm nhịp |
| Caddy phục vụ luôn file SPA | Bớt một container, ít RAM | Image Caddy phải build lại khi web đổi |
| S3 thật thay cho MinIO | Ảnh vẫn còn nếu máy hỏng, có presigned URL, gần như miễn phí | Phụ thuộc IAM role |
| Tìm ảnh trùng bằng SQL trong worker | AI service không cần DB | Quét tuyến tính, đủ nhanh ở quy mô demo |
