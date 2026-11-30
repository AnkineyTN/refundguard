# Báo cáo C3a

## Đã làm gì

- Endpoint 13 đến 16 của `api.md` mục 5: hộp yêu cầu, trang kết luận, quyết định, mở lại.
- `app/inbox.py`: lọc, xếp rủi ro, nhãn tệ nhất / điểm thấp nhất, dựng `RequestDetail` (URL presigned 15 phút mỗi lần gọi), quyết định theo từng món, mở lại bằng một `TransactWriteItems`, hàm `_record_audit` riêng.
- `app/routes/inbox.py`: 4 route, mỗi route bắt đầu bằng `require_seller`. `routes/__init__.py` chỉ thêm `inbox`.
- Quyết định ghi bằng `SET items[n].decision` có điều kiện (trạng thái `ready`/`needs_human` và đúng `item_id` ở vị trí n), nên món khác không bị ghi đè.
- Mở lại: Update `requests` (điều kiện chưa `reopened`) và Update `orders` (`REMOVE active_requests.<item_id>`, điều kiện khóa còn trỏ tới đúng `request_id`) trong cùng giao dịch.
- 57 test trong `tests/inbox/` (moto, offline).

## File đã sửa

- `services/api/app/inbox.py` (mới)
- `services/api/app/routes/inbox.py` (mới)
- `services/api/app/routes/__init__.py` (thêm `inbox`)
- `services/api/tests/inbox/` (`__init__.py`, `conftest.py`, `test_list.py`, `test_detail.py`, `test_decision.py`, `test_reopen.py`)
- `tasks/C3a.report.md`

## Lệnh kiểm thử đã chạy

- `uv run pytest -q`: `970 passed` (57 test mới)
- `uv run ruff check .`: `All checks passed!`
- `uv run ruff format --check .`: `71 files already formatted`
- `uv run mypy app tests`: `Success: no issues found in 72 source files`

## Tiêu chí nghiệm thu

- [x] Hộp yêu cầu xếp đúng thứ tự rủi ro; có test đủ 10 trạng thái/nhãn (`test_the_ten_states_come_in_the_order_of_api_md`).
- [x] `label=` khớp yêu cầu có ít nhất một món mang nhãn; mặc định chỉ yêu cầu có món nhóm (a)/(b); `label=not_photo_verified` trả các yêu cầu đó.
- [x] Nhãn tệ nhất / điểm thấp nhất, null khi còn món chưa có nhãn.
- [x] Trang kết luận khớp `request_detail` (kiểm bằng `jsonschema`), kết luận riêng từng món, URL ảnh có `X-Amz-Expires=900`.
- [x] Quyết định một món không đổi món khác; `item_id` lặp hoặc lạ trả `400`; `assessing` (và các trạng thái khác) trả `409 invalid_state`.
- [x] Mở lại xóa đúng khóa của yêu cầu, giữ khóa yêu cầu khác; lần hai trả `409`; sau khi mở lại, tra mã đơn (19) thấy các dòng không còn yêu cầu.
- [x] Shop A không đọc, không quyết định, không mở lại yêu cầu của shop B (`404 not_found`, cùng nội dung với yêu cầu không tồn tại).
- [x] Không log họ tên, email hay lời khiếu nại; `detail_vi` của nhật ký chỉ có tên sản phẩm và tên quyết định (test kiểm).

## Cần điều phối quyết định

- **Dạng lưu khung hình trong `requests.capture`:** `data.md` chỉ nói "S3 key thay cho URL". Tôi đọc `capture[].attempts[].frames[]` là `{"frame_index", "s3_key"}`. C2c/C4 cần ghi đúng dạng này, hoặc chốt lại trong `data.md`.
- **Khi `frames_deleted: true`:** trang kết luận bỏ ảnh `frames/...` (trong `capture` và `evidence_images`), giữ ảnh gốc `references/...`.
- **Khóa lạ:** S3 key trong verdict hoặc capture không thuộc `references/{shop_id}/`, `frames/{shop_id}/{request_id}/` hay `samples/` thì không được ký URL.
- **Mở lại chỉ chạy được khi mọi khóa của yêu cầu còn trỏ tới nó** (đúng thẻ). Nếu C2c/C4 giải phóng khóa khi phiên hết hạn (`capture_expired`), yêu cầu đó sẽ nhận `409` khi mở lại. Cần chốt hành vi này.
- **Nhãn món nhóm (c):** nếu hàng `requests` chưa có `label`, code coi là `not_photo_verified` (quy tắc 3).
- **Hộp yêu cầu** đọc toàn bộ hàng của shop rồi lọc, lấy 500 yêu cầu mới nhất khớp bộ lọc. Chấp nhận được với MVP, không phân trang.
