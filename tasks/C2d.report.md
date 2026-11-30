# Báo cáo C2d · Chuyển phiên chụp sang điện thoại

## Đã làm gì

- Endpoint 22 (`POST /api/buyer/session/handoff`): token 32 byte từ `secrets` (43 ký tự base64url), lưu `token_hash` (SHA-256 hex), hạn 10 phút, URL `{PUBLIC_BASE_URL}/h#<token>`. Phiên `complete` thì `409 session_complete`, phiên hết hạn thì `410 session_expired`.
- Endpoint 23 (`POST /api/buyer/handoff/redeem`): một giao dịch DynamoDB gồm đánh dấu `used_at` (điều kiện `attribute_exists(token_hash) AND attribute_not_exists(used_at) AND expires_at > :now`) và đổi `device_nonce` (điều kiện `rev` và phiên đang `open`). Cấp cookie `tk_buyer` mới với `dev` mới, hạn bằng phần còn lại của phiên, trả `BuyerSession`, ghi `handoff_redeemed`.
- Token sai, đã dùng hoặc hết hạn: `410 handoff_invalid`. Hai lần đổi cùng lúc: một bên thắng, bên kia nhận `410 handoff_invalid`. Nếu `rev` của phiên đổi giữa lúc đọc và lúc ghi thì đọc lại, tối đa 3 vòng.
- `load_session` so `dev` trong cookie với `device_nonce`; khác nhau thì `409 session_moved` (áp dụng cho 21, 22, 24, 25, 26).
- Thêm `session_moved`, `handoff_invalid` vào `errors.py`; đăng ký router `handoff`.
- Token không vào log, lỗi hay `audit_log`; bảng `handoffs` chỉ có `token_hash` (cùng `request_id`, `shop_id`, `expires_at`, `ttl`, `used_at`).

## File đã sửa

- `services/api/app/handoff.py` (mới)
- `services/api/app/routes/handoff.py` (mới)
- `services/api/app/capture_session.py` (kiểm `dev` trong `load_session`; thêm `device_nonce_update`; sửa import)
- `services/api/app/routes/__init__.py` (thêm `handoff`)
- `services/api/app/errors.py` (thêm 2 lỗi ở cuối file)
- `services/api/tests/handoff/` (mới: `__init__.py`, `conftest.py`, `test_handoff.py`, 20 test)
- `tasks/C2d.report.md`

## Lệnh kiểm thử đã chạy

```
cd services/api && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests
```

- `pytest`: 1203 passed, 1 skipped (trước khi gộp giao dịch vào biến `items`); sau đó chạy lại `tests/handoff`, `tests/capture`, `tests/test_router.py` đều xanh.
- `ruff check`: All checks passed. `ruff format --check`: 98 files already formatted. `mypy app tests`: Success, no issues found in 98 source files.

## Tiêu chí nghiệm thu

- [x] Luồng đủ: gửi yêu cầu → tạo token → đổi token → điện thoại lấy nhịp, tải ảnh, báo xong nhịp (`test_the_phone_takes_over_and_plays_a_beat`).
- [x] Cookie cũ nhận `409 session_moved` ở 21, 22, 24, 25, 26 (`test_the_old_cookie_gets_session_moved_everywhere`).
- [x] Token dùng lần hai, token sai, token quá 10 phút đều `410 handoff_invalid`.
- [x] Hai lần đổi đồng thời: đúng một lần thành công (`test_two_trades_of_one_token_at_once_give_one_winner`).
- [x] Bảng `handoffs` chỉ có `token_hash`; log, lỗi và `audit_log` không chứa token.
- [x] Response hợp lệ theo `bundle.schema.json` (`handoff_created`, `buyer_session`, `api_error_response`).

## Cần điều phối quyết định

- Token có sai định dạng (không phải 43 ký tự base64url) trả `400 validation_failed` do schema `HandoffRedeemRequest`, không phải `410 handoff_invalid`. Giữ theo schema; nếu muốn mọi token sai đều là 410 thì cần đổi contract.
- Test đồng thời bọc `transact_write_items` bằng một khóa, vì khi giao dịch bị huỷ, `moto` khôi phục ảnh chụp bảng và làm mất giao dịch của luồng khác. DynamoDB thật thì giao dịch là nguyên tử.
- `LogAction` chưa có hành động cho việc tạo token, nên endpoint 22 không ghi `audit_log`.

## Vòng 1 (sửa theo review)

- `load_session` (`services/api/app/capture_session.py`): bước kiểm `dev` (`409 session_moved`) chuyển xuống sau bước kiểm `reopened`, ngay trước `return`. Yêu cầu đã mở lại thì cả cookie cũ lẫn cookie mới đều nhận `410 session_expired`.
- Test mới `test_a_reopened_request_beats_session_moved` (`tests/handoff/test_handoff.py`): chuyển phiên sang điện thoại, đặt `requests.status = "reopened"`, kiểm endpoint 21 và 24 với cả hai cookie đều `410 session_expired`.
- Bỏ `logger` và `import logging` không dùng trong `app/handoff.py`; sửa docstring đầu `test_handoff.py` thành "Chuyển thiết bị".
- Giữ nguyên theo điều phối: token sai định dạng trả `400 validation_failed`; endpoint 22 không ghi `audit_log`.
- Sau 3 lần thua `rev` khi đổi token, endpoint trả `409 invalid_state` (giữ nguyên theo điều phối).
- Kiểm thử: `pytest tests/handoff tests/capture` 176 passed; `ruff check`, `ruff format --check` sạch; `mypy app tests` không lỗi.
