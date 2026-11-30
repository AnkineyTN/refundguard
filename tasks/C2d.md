# C2d · Chuyển phiên chụp sang điện thoại

- **Agent:** kiro (trượt review 2 lần thì chuyển `sonnet-dev`)
- **Làn:** API, chạy sau khi C2c đã merge; song song với C3b và C4
- **Phụ thuộc:** C2c
- **Ước lượng:** 2–3 giờ
- **Mốc cắt:** tới 22:00 ngày 30/11 mà thẻ chưa qua review thì cắt chuyển thiết bị (F10). Khi đó máy tính chỉ hiện QR của link shop, theo `docs/plan.md` mục 10.

## Mục tiêu

Người mua điền form trên máy tính, quét QR để chụp trên điện thoại, và giữ nguyên phiên (F10, `docs/plan.md` mục 3.7): endpoint **22, 23**, và lỗi `409 session_moved` ở mọi endpoint dùng cookie `tk_buyer`.

## Đọc trước

- `docs/plan.md` mục 3.2.2 (bước chuyển thiết bị) và 3.12 (mô hình đe dọa).
- `docs/contracts/api.md`: mục 2 (dòng "Chuyển thiết bị", "Cookie người mua"); mục 3; mục 6 (endpoint 21–26).
- `docs/contracts/data.md`: bảng `handoffs`, `capture_sessions` (`device_nonce`, `rev`), `audit_log`.
- Mã của C2c: `app/capture_session.py` (`load_session`), `app/routes/capture.py`, `app/audit.py`.

## Được sửa (chỉ những đường dẫn này)

- `services/api/app/handoff.py` (mới): tạo và đổi token
- `services/api/app/routes/handoff.py` (mới): endpoint 22 và 23
- `services/api/app/capture_session.py`: chỉ phần kiểm `dev` trong `load_session`, và phần ghi `device_nonce` mới
- `services/api/app/routes/__init__.py`: chỉ thêm `handoff` vào dòng import và vào tuple đăng ký
- `services/api/app/errors.py`: chỉ thêm `session_moved`, `handoff_invalid` ở cuối file, nếu chưa có
- `services/api/tests/handoff/**`
- `tasks/C2d.report.md`

## Giao diện phải tuân theo

- **Tạo token (22):** 32 byte từ `secrets`, base64url (43 ký tự). Lưu `token_hash` (SHA-256 hex), không lưu token thô, hạn 10 phút. Response `HandoffCreated` có URL dạng `{PUBLIC_BASE_URL}/h#<token>`. Phiên đã `complete` thì `409 session_complete`; quá hạn thì `410 session_expired`.
- **Đổi token (23):**
  - `UPDATE SET used_at = :now`, điều kiện `attribute_exists(token_hash) AND attribute_not_exists(used_at) AND expires_at > :now`;
  - đổi `device_nonce` của phiên, có điều kiện `rev = :rev`;
  - cấp cookie `tk_buyer` mới với `dev` mới, trả `BuyerSession`;
  - ghi nhật ký `handoff_redeemed`.
  - Token sai, đã dùng hoặc hết hạn thì `410 handoff_invalid`.
- **`session_moved`:** `load_session` so `dev` trong cookie với `device_nonce`. Khác nhau thì `409 session_moved`, ở mọi endpoint dùng `load_session` (21, 22, 24, 25, 26).
- Token không bao giờ xuất hiện trong log, response lỗi hay `audit_log`.

## Tiêu chí nghiệm thu

Kiểm bằng test `moto`, chạy offline:

- [ ] Luồng đủ: gửi yêu cầu trên "máy tính" → tạo token → đổi token trên "điện thoại" → điện thoại lấy nhịp và báo xong nhịp được.
- [ ] Sau khi đổi token, cookie cũ nhận `409 session_moved` ở 21, 22, 24, 25, 26.
- [ ] Token dùng lần hai, token sai và token quá 10 phút đều trả `410 handoff_invalid`.
- [ ] Hai lần đổi cùng một token chạy đồng thời: đúng một lần thành công.
- [ ] Bảng `handoffs` chỉ có `token_hash`; log, response lỗi và `audit_log` không chứa token.
- [ ] Response hợp lệ theo `bundle.schema.json`.

## Lệnh kiểm thử

```bash
cd services/api && uv sync && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests
```

## Cấm

- Gọi AWS thật; chạy `aws` hay `sam`.
- Sửa phần khác của luồng chụp (C2c), endpoint của người bán, `contracts/`, `docs/`, `services/ai/`, `app/schemas/generated.py`.
