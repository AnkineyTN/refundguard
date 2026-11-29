# C2a · Tài khoản người bán: đăng ký, đăng nhập, cookie phiên

- **Agent:** sonnet-dev
- **Làn:** API
- **Phụ thuộc:** T00 (khung `services/api`, trên `feat/T00-plan-architecture`, PR #3)
- **Ước lượng:** tối đa nửa ngày

## Mục tiêu

Viết phần tài khoản của `services/api`:

- đăng ký, đăng nhập, đăng xuất, hồ sơ shop, link shop;
- cookie phiên ký HMAC, dùng chung cho người bán và người mua;
- băm mật khẩu;
- khóa tạm khi đăng nhập sai.

C2b và C2c dựng tiếp trên lớp này. Thẻ phục vụ mốc đủ P0 (12:00 ngày 01/12) trong `docs/plan.md` mục 6, và mở đường cho B3.

## Đọc trước

- `docs/plan.md` mục 3.2.1 bước 1 và 4; việc C2 ở mục 7.
- `docs/contracts/api.md` mục 1–3 và mục 5 (endpoint 1–5).
- `docs/contracts/data.md`: mục 1; các bảng `shops`, `accounts`, `counters`; mục 4.
- `docs/contracts/infra.md` mục 3 (biến môi trường, quyền) và mục 6 (SSM).
- `AGENTS.md` quy tắc 9 và 10 (dữ liệu cá nhân, bí mật).
- Khung có sẵn trong `services/api/app/`: `main.py`, `router.py`, `gateway.py`, `errors.py`, `config.py`, `db.py`, `tables.py`, `routes/`.
- Model sinh sẵn trong `services/api/app/schemas/generated.py`. Chỉ đọc, không sửa.

## Được sửa (chỉ những đường dẫn này)

- `services/api/**`, trừ `services/api/app/schemas/generated.py`. Được thêm extra `ssm` cho `moto` và `boto3-stubs` trong `pyproject.toml`, rồi cập nhật `uv.lock`.
- `tasks/C2a.report.md`

## Giao diện phải tuân theo

- **Endpoint** (`api.md` mục 5, số 1–5):
  - Body và response theo `SellerRegisterRequest`, `SellerLoginRequest`, `SellerProfile`, `ShopLink`.
  - Lỗi: `phone_taken`, `invalid_credentials`, `login_locked`, `unauthenticated`.
- **Cookie** (`api.md` mục 2):
  - Giá trị là `base64url(payload).base64url(HMAC-SHA256(key, payload))`. Payload của người bán là `{"v":1,"typ":"seller","shop_id","exp"}`.
  - Thuộc tính `HttpOnly; Secure; SameSite=Lax; Path=/api/seller`, hạn 7 ngày.
  - Đăng xuất đặt lại cookie rỗng, với `Max-Age=0` và cùng `Path`.
  - Viết dạng chung (`typ` là `seller` hoặc `buyer`, payload tùy loại), để C2c dùng lại cho `tk_buyer`. C2a chưa cấp cookie người mua.
  - So chữ ký bằng `hmac.compare_digest`. Trả `401 unauthenticated` khi:
    - sai chữ ký;
    - sai `typ` hoặc sai `v`;
    - hết hạn;
    - hỏng định dạng.
- **Khóa ký:**
  - Đọc từ SSM theo `SESSION_KEY_PARAM` (`GetParameter`, `WithDecryption=True`), giữ trong bộ nhớ giữa các lần gọi Lambda.
  - Không đọc được thì trả `500 internal_error` (fail closed). Không bao giờ ký bằng khóa rỗng.
  - Khóa không bao giờ vào log.
- **Băm:**
  - Mật khẩu: `hashlib.scrypt` (n=2^14, r=8, p=1, dklen=32, muối 16 byte). Lưu dạng `scrypt$16384$8$1$<salt b64>$<hash b64>` (`data.md`, bảng `accounts`).
  - `phone_hash` và `ip_hash`: HMAC-SHA256 bằng khóa phiên, rút gọn còn 32 ký tự hex (`data.md`, bảng `counters`).
- **Đăng ký:**
  - Một `TransactWriteItems` gồm Put `accounts` với `attribute_not_exists(phone)` và Put `shops` với `attribute_not_exists(shop_id)`.
  - `shop_id` là 8 ký tự `[a-hjkmnp-z2-9]` sinh bằng `secrets`; trùng thì sinh lại.
  - `shop_url` = `{PUBLIC_BASE_URL}/s/{shop_id}`; `is_demo: false`.
- **Đăng nhập sai:**
  - Bộ đếm `login_fail#<phone_hash>` (`count`, `locked_until`, `ttl` là 15 phút sau lần sai cuối), cộng bằng `ADD` nguyên tử.
  - Sai 5 lần thì trả `429 login_locked`, kèm `details.retry_after_s`, cho tới hết 15 phút.
  - Sai số điện thoại hay sai mật khẩu đều trả cùng `401 invalid_credentials` với cùng `message_vi`. Khi số điện thoại không có, vẫn chạy scrypt một lần, để thời gian trả lời không lộ số nào đã đăng ký.
  - Đăng nhập đúng thì xóa bộ đếm.
- **Bảo vệ route người bán:** một helper (decorator hoặc hàm) lấy `shop_id` từ cookie. Route người bán không bao giờ đọc `shop_id` từ body hay URL.

## Tiêu chí nghiệm thu

Kiểm bằng test `moto` (DynamoDB và SSM), chạy offline:

- [ ] **Đăng ký:**
  - 201, body hợp lệ theo `bundle.schema.json#/$defs/seller_profile` (kiểm bằng `jsonschema`);
  - có `Set-Cookie` `tk_seller` đúng thuộc tính;
  - bảng có `accounts` và `shops` đúng `data.md`;
  - `password_hash` đúng định dạng, không phải mật khẩu thô.
- [ ] **Đăng ký trùng số điện thoại:** `409 phone_taken`, và không để lại `shops` mồ côi.
- [ ] **Đăng nhập:**
  - đúng: 200 kèm cookie;
  - sai số hoặc sai mật khẩu: cùng `401 invalid_credentials`;
  - từ lần sai thứ 5: `429 login_locked` có `retry_after_s`;
  - sau 15 phút (giả lập đồng hồ) thì đăng nhập lại được.
- [ ] **`GET /api/seller/me` và `GET /api/seller/shop-link`:** 200 với cookie đúng. Trả `401 unauthenticated` khi:
  - thiếu cookie;
  - cookie hết hạn ("Phiên quá hạn bị từ chối" trong plan);
  - payload bị sửa, ví dụ đổi `shop_id` sang shop khác;
  - sai chữ ký;
  - cookie loại `buyer`.
- [ ] Shop A không đọc được hồ sơ của shop B bằng bất kỳ cách nào ở 5 endpoint này.
- [ ] **Đăng xuất:** 204, và cookie bị xóa.
- [ ] Log và body lỗi không chứa mật khẩu, số điện thoại, khóa ký hay giá trị cookie.
- [ ] Không đọc được khóa ký từ SSM: `500 internal_error`.

## Lệnh kiểm thử

```bash
cd services/api && uv sync && uv run pytest -q && uv run ruff check . && uv run mypy app
```

## Cấm

- Gọi AWS thật; chạy `aws`, `sam` hay `sam deploy`.
- Viết endpoint ngoài số 1–5:
  - sản phẩm, đơn và tra mã đơn thuộc C2b;
  - yêu cầu và phiên chụp thuộc C2c;
  - tài khoản dùng thử thuộc C5.
- Sửa `contracts/`, `docs/`, `services/ai/`, `services/api/app/schemas/generated.py`. Thấy hợp đồng thiếu hay sai thì ghi vào mục "Cần điều phối quyết định" của báo cáo.
