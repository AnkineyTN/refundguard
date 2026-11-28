# 04 — Hợp đồng API

Phần 1 là API công khai của BFF (web gọi). Phần 2 là API nội bộ của AI service (chỉ bff/worker gọi). Phần 3 là các schema dùng chung, phải được hiện thực thành file trong `contracts/`.

**Quy ước chung**
- BFF: tiền tố `/api`, JSON `camelCase`, thời gian ISO 8601 UTC.
- AI service: tiền tố `/v1`, JSON `snake_case`.
- Giá trị enum ở mọi nơi là `lower_snake_case` (xem `03`).
- Mọi request thay đổi dữ liệu tới BFF phải có header `X-Requested-With: rg-web`.
- Phiên bản schema: trường `schema_version` (hiện là `"1.0"`) trong payload của AI service.

## 0. Định dạng lỗi (BFF)

```json
{ "error": { "code": "STEP_DEADLINE_EXCEEDED", "message": "Đã quá thời gian cho nhịp này.", "details": {} } }
```

| HTTP | `code` | Khi nào |
|---|---|---|
| 400 | `VALIDATION_FAILED` | Body sai schema (`details.fields`) |
| 401 | `UNAUTHENTICATED` | Thiếu hoặc sai phiên |
| 403 | `FORBIDDEN` | Không có quyền với tài nguyên |
| 404 | `NOT_FOUND` | |
| 409 | `INVALID_STATE` | Sai trạng thái, ví dụ phát nhịp khi thử thách đã `completed` |
| 409 | `REQUEST_ALREADY_OPEN` | Vi phạm BR-06 |
| 409 | `NO_ATTEMPTS_LEFT` | Hết lượt nhịp hoặc hết lượt thử thách |
| 410 | `CHALLENGE_EXPIRED` | |
| 422 | `STEP_DEADLINE_EXCEEDED` | Khung hình đến sau hạn + grace (vẫn trả kết quả `late` trong `details`) |
| 413 | `PAYLOAD_TOO_LARGE` | Ảnh vượt giới hạn |
| 415 | `UNSUPPORTED_MEDIA` | Không phải JPEG |
| 429 | `RATE_LIMITED` | `details.retryAfterS` |
| 502 | `AI_UNAVAILABLE` | AI service lỗi hoặc timeout |

## 1. API của BFF

### 1.1 Công khai

| Method | Path | Mô tả |
|---|---|---|
| GET | `/api/health` | `{ "status": "ok" }` |
| GET | `/api/public/config` | `{ "demoMode": true, "maxUploadBytes": 2097152 }` |
| GET | `/api/public/shops/{shopSlug}` | `{ "shopName", "shopSlug" }` |
| GET | `/api/public/demo` | Chỉ khi `DEMO_MODE`: tài khoản demo, link shop, mã đơn gợi ý, kịch bản thử |

### 1.2 Người mua — tạo hồ sơ và phiên

MVP không có OTP (D15). Phiên người mua được cấp khi tạo hồ sơ, hoặc khi đổi token của link theo dõi.

**`GET /api/public/shops/{shopSlug}/products?q=`** — danh mục cho người mua chọn (chỉ SKU `is_active`)
```json
[{ "productId": "…", "sku": "MUG-01", "name": "Cốc sứ trắng 350ml", "thumbnailUrl": "…" }]
```

**`POST /api/buyer/requests`**
```json
{
  "shopSlug": "demo-shop",
  "orderCode": "DEMO-001",
  "email": "a@gmail.com",
  "productId": "…",
  "reason": "damaged",
  "description": "Cốc bị nứt ở quai khi mở hộp."
}
```
→ `201`, đặt cookie `rg_buyer` cho hồ sơ này:
```json
{ "requestCode": "HS-7K2Q9M", "status": "draft", "trackingUrl": "https://{domain}/r/HS-7K2Q9M?t=…" }
```
`trackingUrl` chỉ trả về **một lần** ở đây (và trong email). Lỗi: `VALIDATION_FAILED`, `REQUEST_ALREADY_OPEN` (`details.requestCode`), `RATE_LIMITED`.

**`POST /api/buyer/track/exchange`** — đổi token trong link theo dõi lấy phiên
```json
{ "requestCode": "HS-7K2Q9M", "token": "…" }
```
→ đặt cookie `rg_buyer` (giới hạn trong hồ sơ này), trả `{ "requestCode": "HS-7K2Q9M" }`.

*(sau MVP)* `POST /api/buyer/otp/request`, `POST /api/buyer/otp/verify`: xác thực email và đối chiếu với danh sách đơn.

### 1.3 Người mua — theo dõi và chụp

**`GET /api/buyer/requests/{requestCode}`**
```json
{
  "requestCode": "HS-7K2Q9M",
  "status": "reshoot_requested",
  "product": { "sku": "MUG-01", "name": "Cốc sứ trắng 350ml" },
  "reason": "damaged",
  "challengesUsed": 1,
  "challengesMax": 3,
  "activeChallengeId": null,
  "sellerMessage": "Ảnh vết nứt hơi mờ, bạn chụp lại giúp shop nhé.",
  "decision": "reshoot"
}
```
Người mua không bao giờ thấy điểm, tín hiệu hay nhãn gợi ý.

**`POST /api/buyer/requests/{requestCode}/challenges`** — bắt đầu thử thách (lần đầu, sau khi hết hạn, hoặc khi chụp lại)
→ `201`
```json
{ "challengeId": "…", "attemptNo": 1, "stepCount": 4, "steps": [{ "index": 0, "kind": "code_with_product", "status": "pending" }] }
```
Lỗi: `NO_ATTEMPTS_LEFT`, `INVALID_STATE`.

**`POST /api/buyer/challenges/{challengeId}/next-step`** — phát nhịp kế tiếp (hoặc phát lại nhịp hiện tại cho lần thử 2)
→ `200`
```json
{
  "stepId": "…",
  "index": 0,
  "kind": "code_with_product",
  "attemptNo": 1,
  "instructionVi": "Viết mã K7M4 lên một tờ giấy, đặt cạnh sản phẩm và chụp sao cho thấy rõ cả hai.",
  "params": { "code": "K7M4" },
  "timeLimitS": 60,
  "issuedAt": "2026-11-29T08:00:00.000Z",
  "deadlineAt": "2026-11-29T08:01:00.000Z",
  "serverNow": "2026-11-29T08:00:00.120Z"
}
```
Gọi lại khi nhịp đang `issued` và chưa quá hạn → trả lại đúng nhịp đó (idempotent, không tăng lượt). Lỗi: `INVALID_STATE` (thử thách đã xong), `CHALLENGE_EXPIRED`.

**`POST /api/buyer/steps/{stepId}/frames`** — `multipart/form-data`
- `image`: JPEG, cạnh dài ≤ 1280 px, ≤ 2 MB
- `meta`: chuỗi JSON theo **CaptureMeta** (mục 3.4, dạng camelCase)

→ `200`
```json
{
  "attemptNo": 1,
  "outcome": "fail",
  "hintVi": "Chưa đọc được mã trên giấy. Viết to, đậm hơn và đưa giấy gần camera.",
  "stepStatus": "issued",
  "next": "retry",
  "challengeStatus": "active"
}
```
- `outcome`: `pass` | `fail` | `unclear` | `late`
- `next`: `retry` (gọi `next-step` để nhận tham số mới) | `next_step` | `challenge_completed`
- Quá hạn: HTTP 422 `STEP_DEADLINE_EXCEEDED`, `details` có cùng cấu trúc với `outcome="late"`.

### 1.4 Người bán — xác thực và cấu hình

| Method | Path | Body / Trả về |
|---|---|---|
| POST | `/api/seller/auth/login` | `{ email, password }` → cookie `rg_seller`, `{ sellerId, shopName }` |
| POST | `/api/seller/auth/logout` | |
| GET | `/api/seller/me` | `{ sellerId, shopName, shopSlug, shopUrl }` |
| GET | `/api/seller/shop/qr.png` | Ảnh PNG QR của `shopUrl` |
| GET | `/api/seller/products` | `[{ id, sku, name, description, referenceSource, images: [{ id, url }] }]` |
| POST | `/api/seller/products` | `{ sku, name, description, isActive }` |
| PATCH | `/api/seller/products/{id}` | Một phần của trên |
| POST | `/api/seller/products/{id}/images` | multipart `image` (JPEG ≤ 5 MB) → `{ id, url }` |
| DELETE | `/api/seller/products/{id}/images/{imageId}` | |

*(sau MVP)* `/api/seller/orders` (danh sách, thêm, import CSV) và `/api/seller/requests/{id}/confirm-order`.

### 1.5 Người bán — tra soát

**`GET /api/seller/requests?status=awaiting_review&cursor=`**
```json
{
  "items": [{
    "id": "…", "code": "HS-7K2Q9M", "createdAt": "…", "status": "awaiting_review",
    "product": { "sku": "MUG-01", "name": "Cốc sứ trắng 350ml" },
    "reason": "damaged", "score": 86, "label": "accept",
    "orderCode": "DEMO-001",
    "flags": { "batchAlertId": null, "hardRules": [], "lowConfidence": false }
  }],
  "nextCursor": null
}
```

**`GET /api/seller/requests/{id}`**
```json
{
  "id": "…", "code": "HS-7K2Q9M", "status": "awaiting_review",
  "buyerEmail": "a@gmail.com", "orderCode": "DEMO-001", "buyerInputVerified": false,
  "product": { "sku": "MUG-01", "name": "…", "description": "…", "referenceImages": [{ "url": "…" }], "referenceSource": "pre_upload" },
  "reason": "damaged", "description": "…",
  "challenges": [{
    "attemptNo": 1, "status": "completed",
    "steps": [{
      "index": 0, "kind": "code_with_product", "status": "passed",
      "frames": [{ "attemptNo": 1, "url": "…", "outcome": "pass", "params": { "code": "K7M4" }, "issuedAt": "…", "receivedAt": "…" }]
    }]
  }],
  "verdict": { "...": "Verdict (mục 3.3) chuyển sang camelCase" },
  "batchAlert": null,
  "canReshoot": true
}
```

**`POST /api/seller/requests/{id}/decision`**
```json
{ "decision": "reshoot", "messageToBuyer": "Ảnh vết nứt hơi mờ, bạn chụp lại giúp shop nhé." }
```
→ `200 { "status": "reshoot_requested" }`. Lỗi: `INVALID_STATE`, `NO_ATTEMPTS_LEFT`.

| Method | Path | Mô tả |
|---|---|---|
| POST | `/api/seller/requests/{id}/retry-analysis` | Chỉ khi `analysis_failed` |
| GET | `/api/seller/batch-alerts?status=new` | `[{ id, product, defectType, requestCount, requestCodes, windowStart, status }]` |
| PATCH | `/api/seller/batch-alerts/{id}` | `{ status: "confirmed" \| "dismissed" }` |
| POST | `/api/seller/assistant/messages` (P1) | `{ message, history: [{ role, content }] }` → `{ answer, citedRequestCodes: [] }` |

## 2. API nội bộ của AI service

Mọi request phải có header `X-Internal-Token: {AI_SERVICE_TOKEN}` và nên có `X-Request-Id`. Lỗi trả theo dạng `{ "error": { "code", "message" } }` với HTTP 4xx/5xx; `bff`/`worker` coi 5xx và timeout là `AI_UNAVAILABLE`.

| Method | Path | Timeout phía gọi | Mô tả |
|---|---|---|---|
| GET | `/healthz` | 2 giây | |
| POST | `/v1/challenges` | 3 giây | Sinh thử thách |
| POST | `/v1/challenges/step-variant` | 3 giây | Tham số mới cho lần thử 2 của một nhịp |
| POST | `/v1/steps/check` | 10 giây | Chấm một khung hình |
| POST | `/v1/verdicts` | 90 giây | Kết luận tổng hợp |
| POST | `/v1/image-hash` | 5 giây | pHash cho ảnh chuẩn |
| POST | `/v1/assistant/answer` | 30 giây | P1 |

**`POST /v1/challenges`**
```json
{
  "request_id": "…",
  "reason": "damaged",
  "product": { "sku": "MUG-01", "name": "Cốc sứ trắng 350ml" },
  "attempt_no": 1,
  "focus_signal": null,
  "seed": null
}
```
→ **Challenge** (mục 3.1). `seed=null` thì AI tự sinh và trả về; truyền `seed` cũ để tái lập (dùng trong test).

**`POST /v1/challenges/step-variant`**
```json
{ "seed": "…", "reason": "damaged", "step": { "index": 0, "kind": "code_with_product", "params": { "code": "K7M4" } }, "attempt_no": 2 }
```
→ `{ "index": 0, "kind": "code_with_product", "instruction_vi": "…", "params": { "code": "R4MX" }, "time_limit_s": 60 }`

**`POST /v1/steps/check`** → request/response theo **CheckStep** (mục 3.2).

**`POST /v1/verdicts`** → request theo **VerdictRequest**, response theo **Verdict** (mục 3.3).

**`POST /v1/image-hash`** `{ "s3_key": "…" }` → `{ "phash": "c3a1f0e19a7b2d44" }` (chuỗi hex 16 ký tự; bff đổi sang bigint có dấu).

## 3. Schema dùng chung (`contracts/`)

Định dạng dưới đây là ví dụ + bảng trường. Khi hiện thực, viết thành JSON Schema draft 2020-12 và sinh type bằng `json-schema-to-typescript` (TS) và `datamodel-code-generator` (Pydantic).

**Cách hiện thực (X0):**
- Enum và kiểu nhỏ dùng chung (`refund_reason`, `step_kind`, `step_params`, `llm_usage`, …) nằm trong `contracts/common.schema.json`; các file khác tham chiếu bằng `common.schema.json#/$defs/<tên>`. Mỗi `$def` có `title` PascalCase, là tên type được sinh ra.
- `pnpm contracts:gen` gộp mọi file thành `contracts/generated/bundle.schema.json` (chỉ còn `$ref` nội bộ), rồi sinh `contracts/generated/index.ts` (import qua `@refundguard/contracts/types`) và `services/ai/app/schemas/generated.py`. File sinh ra được commit; `pnpm contracts:check` (chạy trong CI) báo lỗi nếu chúng cũ.
- Mọi object có `additionalProperties: false`. Trường có thể null: kiểu nguyên thủy dùng `"type": ["string", "null"]`, tham chiếu dùng `anyOf: [{ "$ref" }, { "type": "null" }]`.
- Luật liên trường **chỉ** kiểm bằng JSON Schema validator (ajv), không có trong type TS hay Pydantic: `kind` ↔ `params` (`step_kind_params_rule`) và nhịp 0 luôn là `code_with_product` (`challenge_first_step_rule`). Bộ sinh thử thách ở AI service phải tự bảo đảm hai luật này.
- Ví dụ hợp lệ/không hợp lệ nằm trong `contracts/examples/`, được test ở cả hai phía.
- **Kiểm lúc chạy (BFF):** nạp `@refundguard/contracts/bundle.schema.json` vào `new Ajv2020({ strictTuples: false })` + `ajv-formats`, rồi lấy validator bằng `bundle.schema.json#/$defs/<tên>`.
- **Xuất JSON (AI service):** luôn dùng `app.schemas.contract_json.to_contract_json(model)` (hoặc `response_model_exclude_unset=True` trên route FastAPI). Không dùng `model_dump()` trơn — nó xuất `"code": null` cho trường tùy chọn và vi phạm schema — và không dùng `exclude_none=True` vì nó bỏ mất trường bắt buộc có thể null như `hint_code`.

### 3.1 Challenge — `challenge.schema.json`
```json
{
  "schema_version": "1.0",
  "challenge_version": "catalog-2026-11-28",
  "seed": "b1f3…",
  "steps": [
    { "index": 0, "kind": "code_with_product", "instruction_vi": "Viết mã K7M4 lên một tờ giấy, đặt cạnh sản phẩm…", "params": { "code": "K7M4" }, "time_limit_s": 60 },
    { "index": 1, "kind": "fingers_at_defect", "instruction_vi": "Giơ 3 ngón tay ngay cạnh chỗ bị lỗi…", "params": { "fingers": 3 }, "time_limit_s": 20 },
    { "index": 2, "kind": "defect_closeup", "instruction_vi": "Chụp cận cảnh chỗ bị lỗi…", "params": {}, "time_limit_s": 20 },
    { "index": 3, "kind": "side_view", "instruction_vi": "Xoay sản phẩm, chụp mặt sau…", "params": { "side": "back" }, "time_limit_s": 20 }
  ]
}
```

`params` theo `kind`:

| kind | params |
|---|---|
| `code_with_product` | `{ "code": string(4) }` — bảng chữ `ACDEFHJKMNPRTUVWXY34679` |
| `fingers_with_product`, `fingers_at_defect` | `{ "fingers": 1..5 }` |
| `side_view` | `{ "side": "front" \| "back" \| "left" \| "right" \| "top" \| "bottom" }` |
| `defect_closeup`, `label_closeup`, `box_contents`, `shipping_label` | `{}` |

### 3.2 CheckStep — `check-step.schema.json`

Request:
```json
{
  "schema_version": "1.0",
  "request_id": "…",
  "reason": "damaged",
  "description": "Cốc bị nứt ở quai khi mở hộp.",
  "product": { "sku": "MUG-01", "name": "Cốc sứ trắng 350ml" },
  "step": { "index": 1, "kind": "fingers_at_defect", "params": { "fingers": 3 }, "instruction_vi": "…" },
  "attempt_no": 1,
  "frame": { "s3_key": "frames/…/1-1.jpg" }
}
```

Response:
```json
{
  "schema_version": "1.0",
  "outcome": "pass",
  "observations": {
    "image_quality": "ok",
    "product_visible": true,
    "screen_bezel_visible": false,
    "hand_visible": true,
    "finger_count": 3,
    "near_defect": true,
    "defect_visible": true,
    "defect_type": "crack_broken",
    "defect_location": "quai cốc, phía trên"
  },
  "hint_code": null,
  "hint_vi": null,
  "phash": "c3a1f0e19a7b2d44",
  "prompt_version": "check-step-v1",
  "llm_usage": [{ "purpose": "check_step", "provider": "anthropic", "model": "…", "input_tokens": 1800, "output_tokens": 120, "latency_ms": 1900, "ok": true }]
}
```
- `outcome` ∈ `pass | fail | unclear` (AI không bao giờ trả `late`).
- `observations`: luôn có `image_quality` (`ok|blurry|dark|too_far|obstructed`), `product_visible`, `screen_bezel_visible`; các trường còn lại tùy `kind` (xem `05` mục 3).
- `hint_code` thuộc danh sách cố định ở `05` mục 3.3; `hint_vi` sinh từ bảng mẫu câu, không do LLM viết.

### 3.3 Verdict — `verdict.schema.json`

VerdictRequest (worker → ai):
```json
{
  "schema_version": "1.0",
  "request_id": "…",
  "request_code": "HS-7K2Q9M",
  "reason": "damaged",
  "description": "…",
  "product": { "sku": "MUG-01", "name": "…", "description": "…", "reference_images": [{ "s3_key": "references/…" }] },
  "challenge": {
    "attempt_no": 1,
    "steps": [{
      "index": 1, "kind": "fingers_at_defect", "status": "passed",
      "frames": [{
        "attempt_no": 1, "params": { "fingers": 3 }, "s3_key": "…", "outcome": "pass",
        "observations": { "…": "…" },
        "issued_at": "…", "received_at": "…",
        "capture_meta": { "…": "CaptureMeta" }
      }]
    }]
  },
  "duplicates": [{ "frame_s3_key": "…", "match_type": "other_request", "distance": 2, "other_request_code": "HS-ABC234" }],
  "previous_verdict": null
}
```
`match_type` ∈ `same_request | other_request | reference_image` (`same_request` chỉ gồm các cặp trùng giữa **hai nhịp khác nhau**; xem `03` mục 5).

Verdict (ai → worker, lưu nguyên vào `verdicts.payload`):
```json
{
  "schema_version": "1.0",
  "request_id": "…",
  "score": 86,
  "label": "accept",
  "low_confidence": false,
  "signals": [
    { "key": "step_compliance",   "value": 1.0,  "weight": 0.25, "status": "ok",   "evidence_vi": "4/4 nhịp đạt.", "frame_refs": [] },
    { "key": "object_consistency","value": 1.0,  "weight": 0.15, "status": "ok",   "evidence_vi": "Cùng một chiếc cốc ở cả 4 khung hình.", "frame_refs": [] },
    { "key": "reference_match",   "value": 0.75, "weight": 0.20, "status": "ok",   "evidence_vi": "Khớp hình dáng, màu; logo đáy chưa thấy.", "frame_refs": ["…"] },
    { "key": "claim_consistency", "value": 0.8,  "weight": 0.20, "status": "ok",   "evidence_vi": "Vết nứt ở quai, khớp mô tả; cùng vị trí ở 2 khung.", "frame_refs": ["…"] },
    { "key": "image_reuse",       "value": 1.0,  "weight": 0.10, "status": "ok",   "evidence_vi": "Không có ảnh trùng.", "frame_refs": [] },
    { "key": "capture_integrity", "value": 0.8,  "weight": 0.10, "status": "weak", "evidence_vi": "Ứng dụng bị ẩn 1 lần trong nhịp 2.", "frame_refs": [] }
  ],
  "weakest_signal": "reference_match",
  "hard_rules": [],
  "defect": { "type": "crack_broken", "location_vi": "quai cốc, phía trên", "description_vi": "Vết nứt dài khoảng một đốt ngón tay." },
  "summary_vi": "Bằng chứng nhất quán, vết nứt khớp với mô tả.",
  "messages": {
    "to_seller_vi": "Gợi ý chấp nhận. Tín hiệu yếu nhất: khớp ảnh chuẩn (chưa thấy logo đáy).",
    "to_buyer_accept_vi": "Shop đã chấp nhận yêu cầu của bạn…",
    "to_buyer_reshoot_vi": "Bạn vui lòng chụp lại…",
    "to_buyer_reject_vi": "Rất tiếc, bằng chứng chưa đủ…"
  },
  "suggested_focus": "reference_match",
  "prompt_version": "verdict-v1",
  "llm_usage": [{ "purpose": "verdict", "provider": "anthropic", "model": "…", "input_tokens": 9000, "output_tokens": 600, "latency_ms": 14000, "ok": true }]
}
```
- `signals[].key` ∈ `step_compliance | object_consistency | reference_match | claim_consistency | image_reuse | capture_integrity`.
- `signals[].status` ∈ `ok | weak | fail | skipped`. `skipped` khi không có ảnh chuẩn: `weight` được chia lại cho các tín hiệu còn lại, và `low_confidence=true`.
- `hard_rules[]`: `{ "code", "message_vi" }`, với `code` ∈ `duplicate_across_requests | reused_reference_image | code_step_failed | object_mismatch | virtual_camera | no_defect_visible` (ý nghĩa ở `05` mục 4.3).
- `defect.type` thuộc enum `defect_type` ở `03`; worker lưu vào `verdicts.defect_type` để dùng cho cảnh báo lô.

### 3.4 CaptureMeta — `capture-meta.schema.json`

Do web gửi kèm mỗi khung hình (camelCase ở BFF, bff lưu nguyên trong `frames.capture_meta` và chuyển sang snake_case khi gửi cho AI).

| Trường | Kiểu | Ghi chú |
|---|---|---|
| `capturedAtClient` | ISO string | Đồng hồ thiết bị lúc bấm chụp |
| `stepShownAtClient` | ISO string | Lúc nhịp hiện lên màn hình |
| `cameraLabel` | string | `MediaStreamTrack.label`; có thể rỗng trên iOS |
| `facingMode` | `environment` \| `user` \| `unknown` | Từ `getSettings()` |
| `trackWidth` / `trackHeight` | int | Độ phân giải luồng video |
| `deviceIsMobile` | boolean | Từ `navigator.userAgentData?.mobile` hoặc UA |
| `hiddenCount` | int | Số lần `visibilitychange` sang `hidden` trong nhịp này |
| `cameraRestarted` | boolean | Luồng camera bị dừng/khởi động lại trong nhịp |
| `userAgent` | string | |
