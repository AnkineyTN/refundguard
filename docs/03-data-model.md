# 03 — Mô hình dữ liệu

Postgres 16, quản lý bằng Prisma. Tên bảng và cột là `snake_case` (Prisma dùng `@@map` / `@map`). Khóa chính là `uuid` (v7 nếu có, không thì v4). Mọi bảng có `created_at timestamptz default now()`; bảng có cập nhật thì có thêm `updated_at`.

## 1. Sơ đồ quan hệ

```mermaid
erDiagram
  sellers ||--o{ products : has
  sellers ||--o{ refund_requests : receives
  sellers ||--o{ batch_alerts : has
  products ||--o{ product_images : has
  products ||--o{ refund_requests : about
  refund_requests ||--o{ challenges : has
  refund_requests ||--o{ verdicts : has
  refund_requests ||--o{ llm_calls : costs
  challenges ||--o{ challenge_steps : has
  challenges ||--o| verdicts : produces
  challenge_steps ||--o{ frames : has
```

## 2. Enum

Giá trị enum là `lower_snake_case`, giống nhau ở DB, API và contracts.

| Enum | Giá trị |
|---|---|
| `refund_reason` | `damaged`, `wrong_item`, `missing_parts`, `not_as_described` |
| `request_status` | `draft`, `capturing`, `analyzing`, `awaiting_review`, `reshoot_requested`, `accepted`, `rejected`, `analysis_failed` |
| `challenge_status` | `active`, `completed`, `expired` |
| `step_status` | `pending`, `issued`, `passed`, `failed` |
| `step_kind` | `code_with_product`, `fingers_with_product`, `fingers_at_defect`, `defect_closeup`, `side_view`, `label_closeup`, `box_contents`, `shipping_label` |
| `frame_outcome` | `pass`, `fail`, `unclear`, `late` |
| `verdict_label` | `accept`, `review`, `reject` |
| `seller_decision` | `accept`, `reject`, `reshoot` |
| `defect_type` | `crack_broken`, `scratch`, `stain`, `tear`, `deformed`, `wrong_color_size`, `missing_part`, `wrong_item`, `other`, `none` |
| `reference_source` | `pre_upload`, `post_claim` |
| `batch_alert_status` | `new`, `confirmed`, `dismissed` |
| `llm_purpose` | `check_step`, `verdict`, `assistant` |

## 3. Bảng

### `sellers`
| Cột | Kiểu | Ghi chú |
|---|---|---|
| id | uuid PK | |
| shop_name | text | |
| shop_slug | text unique | Dùng trong URL `/s/{shop_slug}` |
| email | citext unique | Đăng nhập |
| password_hash | text | argon2id |
| is_demo | boolean default false | |

### `products`
| Cột | Kiểu | Ghi chú |
|---|---|---|
| id | uuid PK | |
| seller_id | uuid FK → sellers | |
| sku | text | unique (seller_id, sku) |
| is_active | boolean default true | Chỉ SKU đang bật mới hiện cho người mua |
| name | text | |
| description | text | Dùng khi không có ảnh chuẩn |
| reference_source | reference_source null | `post_claim` nếu ảnh chuẩn đầu tiên được up sau khi SKU đã có hồ sơ |

### `product_images`
| Cột | Kiểu | Ghi chú |
|---|---|---|
| id | uuid PK | |
| product_id | uuid FK → products | |
| s3_key | text | `references/{seller_id}/{product_id}/{uuid}.jpg` |
| phash | bigint | Hash 64-bit (lưu dạng có dấu) |
| sort_order | int | |

### *(sau MVP)* `orders`, `order_items`

Không tạo trong MVP. Phiên bản sau sẽ thêm `orders` (mã đơn, email người mua) và `order_items` (SKU, số lượng) để đối chiếu mã đơn + email, cùng cột `refund_requests.order_id` / `order_verified`.

### `refund_requests`
| Cột | Kiểu | Ghi chú |
|---|---|---|
| id | uuid PK | |
| code | text unique | `HS-` + 6 ký tự, bảng chữ đúng bằng `[A-HJ-NP-Z2-9]` (A–Z và 2–9, bỏ I, O, 0, 1). Pattern `^HS-[A-HJ-NP-Z2-9]{6}$` trong `contracts/` là nguồn sự thật |
| seller_id | uuid FK | |
| order_code | text | Mã đơn người mua nhập, đã chuẩn hóa (trim, viết hoa). **Chưa xác minh** trong MVP |
| product_id | uuid FK | |
| buyer_email | citext | Email người mua nhập, **chưa xác minh** trong MVP. Chỉ dùng để gửi thông báo |
| client_ip | inet | Dùng cho rate limit và điều tra lạm dụng |
| reason | refund_reason | |
| description | text | ≤ 500 ký tự |
| status | request_status | |
| challenge_count | int default 0 | ≤ `MAX_CHALLENGES_PER_REQUEST` |
| latest_verdict_id | uuid null | |
| decision | seller_decision null | Quyết định gần nhất |
| decision_note | text null | Lời nhắn gửi người mua |
| decided_at | timestamptz null | |
| tracking_token_hash | text | sha256 của token theo dõi |

Ràng buộc: chỉ một hồ sơ đang mở cho mỗi bộ (seller_id, order_code, product_id) — unique index một phần với điều kiện `status not in ('accepted','rejected')` (BR-06).

### `challenges`
| Cột | Kiểu | Ghi chú |
|---|---|---|
| id | uuid PK | |
| request_id | uuid FK | |
| attempt_no | int | 1..3 |
| status | challenge_status | |
| seed | text | Seed của bộ sinh, để tái lập |
| challenge_version | text | Phiên bản catalog nhịp của AI service |
| focus_signal | text null | P1: tín hiệu cần nhắm khi chụp lại |
| started_at | timestamptz | |
| last_activity_at | timestamptz | Dùng cho hết hạn do không hoạt động |
| completed_at | timestamptz null | |

### `challenge_steps`
| Cột | Kiểu | Ghi chú |
|---|---|---|
| id | uuid PK | |
| challenge_id | uuid FK | |
| step_index | int | 0..n-1, unique (challenge_id, step_index) |
| kind | step_kind | |
| params | jsonb | Tham số của lần thử hiện tại, ví dụ `{"code":"K7M4"}` |
| instruction_vi | text | Hướng dẫn của lần thử hiện tại |
| time_limit_s | int | |
| status | step_status | |
| attempts | int default 0 | ≤ `MAX_STEP_ATTEMPTS` |
| issued_at | timestamptz null | Lần phát gần nhất |
| deadline_at | timestamptz null | issued_at + time_limit_s |

### `frames`
| Cột | Kiểu | Ghi chú |
|---|---|---|
| id | uuid PK | Là `frame_id` trong `VerdictRequest` và `frameId` ở API người bán; `Verdict.signals[].frame_refs` chứa các id này, **không bao giờ** chứa S3 key |
| step_id | uuid FK | |
| attempt_no | int | |
| params_snapshot | jsonb | Tham số của nhịp tại lần thử này |
| s3_key | text null | null nếu `late` (không lưu ảnh) |
| phash | bigint null | |
| capture_meta | jsonb | Theo `contracts/capture-meta.schema.json` |
| issued_at | timestamptz | |
| received_at | timestamptz | |
| outcome | frame_outcome | |
| observations | jsonb null | Từ AI service |
| hint_code | text null | |
| ai_latency_ms | int null | |

Index: `(phash)` để tìm ảnh trùng; `(step_id, attempt_no)` unique.

### `verdicts`
| Cột | Kiểu | Ghi chú |
|---|---|---|
| id | uuid PK | |
| request_id | uuid FK | |
| challenge_id | uuid FK unique | Mỗi thử thách hoàn thành có một kết luận |
| score | int | 0–100 |
| label | verdict_label | |
| defect_type | defect_type | Dùng cho cảnh báo lô |
| hard_rules | text[] | Mã luật cứng đã kích hoạt |
| low_confidence | boolean | |
| payload | jsonb | Toàn bộ JSON theo `contracts/verdict.schema.json` |
| prompt_version | text | |

### `llm_calls`
| Cột | Kiểu | Ghi chú |
|---|---|---|
| id | uuid PK | |
| request_id | uuid FK null | null cho trợ lý |
| purpose | llm_purpose | |
| provider | text | `openai` / `anthropic` |
| model | text | |
| input_tokens / output_tokens | int | |
| latency_ms | int | |
| cost_usd_est | numeric(10,6) | Tính từ bảng giá trong cấu hình |
| ok | boolean | |
| error_code | text null | |

### `batch_alerts`
| Cột | Kiểu | Ghi chú |
|---|---|---|
| id | uuid PK | |
| seller_id | uuid FK | |
| product_id | uuid FK | |
| defect_type | defect_type | unique (seller_id, product_id, defect_type) với cảnh báo chưa đóng |
| request_ids | uuid[] | Các hồ sơ thuộc cảnh báo |
| request_count | int | |
| window_start | timestamptz | |
| status | batch_alert_status | |

## 4. State machine

### Hồ sơ (`refund_requests.status`)

```mermaid
stateDiagram-v2
  [*] --> draft: tạo hồ sơ
  draft --> capturing: bắt đầu thử thách
  capturing --> analyzing: thử thách completed
  capturing --> capturing: thử thách expired → bắt đầu thử thách mới (còn lượt)
  analyzing --> awaiting_review: có kết luận
  analyzing --> analysis_failed: lỗi sau 3 lần thử
  analysis_failed --> analyzing: người bán bấm Phân tích lại
  analysis_failed --> accepted: người bán duyệt thủ công
  analysis_failed --> rejected: người bán duyệt thủ công
  awaiting_review --> accepted
  awaiting_review --> rejected
  awaiting_review --> reshoot_requested: còn lượt thử thách
  reshoot_requested --> capturing: người mua bắt đầu thử thách mới
  accepted --> [*]
  rejected --> [*]
```

### Thử thách (`challenges.status`)
- `active` → `completed` khi mọi nhịp ở `passed` hoặc `failed`.
- `active` → `expired` khi `now - last_activity_at > CHALLENGE_IDLE_TIMEOUT_MIN`. Kiểm tra lười mỗi khi có request, cộng một job định kỳ 5 phút.

### Nhịp (`challenge_steps.status`)
- `pending` → `issued` (next-step: tăng `attempts`, đặt `issued_at`, `deadline_at`).
- `issued` → `passed` khi một khung hình có `outcome=pass`.
- `issued` → `issued` (phát lại với tham số mới) khi outcome là `fail`/`unclear`/`late` và `attempts < MAX_STEP_ATTEMPTS`.
- `issued` → `failed` khi outcome không phải `pass` và `attempts = MAX_STEP_ATTEMPTS`.
- Lỗi AI service → frame `unclear` với `hint_code=service_busy` và **giảm lại** `attempts` (không tính lượt).

## 5. Tìm ảnh trùng (worker)

```sql
-- $1 = phash của khung hình (bigint), $2 = ngưỡng (PHASH_DUP_THRESHOLD)
SELECT f.id, r.id AS request_id, r.code, s.step_index, bit_count((f.phash # $1)::bit(64)) AS distance
FROM frames f
JOIN challenge_steps s ON s.id = f.step_id
JOIN challenges c ON c.id = s.challenge_id
JOIN refund_requests r ON r.id = c.request_id
WHERE f.phash IS NOT NULL
  AND bit_count((f.phash # $1)::bit(64)) <= $2
  AND f.id <> $3;
```

Phân loại kết quả (MVP chưa xác thực người mua, nên không phân biệt theo email):
- `same_request`: cùng hồ sơ nhưng **khác nhịp**. Các cặp trùng giữa hai lần thử của **cùng một** nhịp bị bỏ qua.
- `other_request`: hồ sơ khác, bất kể email.
- `reference_image`: trùng ảnh chuẩn trong `product_images` (truy vấn tương tự).

## 6. Khóa Redis

| Khóa | TTL | Nội dung |
|---|---|---|
| `rl:req:ip:{ip}` / `rl:req:email:{emailLower}` | 1 giờ | Bộ đếm tạo hồ sơ (BR-02) |
| `rl:frames:{buyerSessionId}` | 1 phút | Bộ đếm |
| `bull:*` | — | BullMQ: hàng đợi `verdict`, `batch-alert`, `email` |

## 7. Dữ liệu seed (demo)

- 1 người bán demo: `demo@{domain}` / mật khẩu đặt trong `.env`, shop `demo-shop`.
- 4–6 SKU với ảnh chuẩn thật do nhóm chụp (ví dụ: cốc sứ, ốp điện thoại, áo thun, tai nghe, hộp quà nhiều món).
- 1 SKU không có ảnh chuẩn, để demo trường hợp `low_confidence`.
- Lệnh `pnpm --filter bff seed:reset` xóa sạch dữ liệu và object S3 có tiền tố `demo/`, rồi seed lại.
