# C3c · Báo cáo

## Đã làm gì

- `RequestSummary.items[]` và `RequestDetail.items[]` trả `quantity` và `line_value_vnd` đọc từ hàng `requests.items[]`. Hàng cũ thiếu thì `quantity` là 1 và `line_value_vnd` là `price_vnd` x `quantity`, tức `price_vnd`.
- Trang kết luận: `order_value_vnd` dự phòng (khi đơn không còn) cộng `line_value_vnd` thay vì `price_vnd`.
- Endpoint 13 nhận `order_code=`: chuẩn hóa bằng `orders.normalize_code`, rỗng thì như không truyền, lọc đúng một đơn, xếp mới nhất trước, trả cả yêu cầu chỉ có món nhóm (c), vẫn áp `label=` và `status=`, không có đơn thì danh sách rỗng, giới hạn 500 giữ nguyên.
- `pipeline.py` không đổi: với đơn không có hai dòng cùng sản phẩm thì `sibling_closeup_keys` tự rỗng.
- Test: `tests/inbox/conftest.py` mỗi dòng một sản phẩm riêng, thêm `quantity` và `legacy` cho `Line`; thêm `tests/inbox/test_order_code.py`; ba test sibling của pipeline viết lại cho mô hình mới.

## File đã sửa

- `services/api/app/inbox.py`, `services/api/app/routes/inbox.py`
- `services/api/tests/inbox/conftest.py`, `services/api/tests/inbox/test_order_code.py` (mới)
- `services/api/tests/pipeline/test_pipeline.py`
- `tasks/C3c.report.md`

## Lệnh kiểm thử

- `uv run pytest -q tests/inbox tests/pipeline tests/cleanup`: 131 passed.
- `uv run pytest -q`: 28 failed, 1376 passed, 1 skipped. 28 test đỏ đều ở `tests/capture` (27) và `tests/e2e` (1), thuộc C2f và C5b, không sửa.
- `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy app tests`: sạch.
- Trước thẻ này, `tests/inbox`, `tests/pipeline` và `tests/cleanup` có 59 test đỏ vì builder đặt hai dòng cùng sản phẩm và vì `RequestDetail` thiếu `quantity`.

## Tiêu chí nghiệm thu

- [x] Hộp yêu cầu và trang kết luận trả `quantity`, `line_value_vnd` đúng, kể cả hàng cũ (`test_order_code.py`, kiểm theo `request_list` và `request_detail`).
- [x] `order_code=`: lọc đúng đơn, chuẩn hóa, mới nhất trước, có yêu cầu chỉ nhóm (c), kết hợp `label=`/`status=`, rỗng như không lọc, mã không có thì rỗng, shop B không thấy dữ liệu shop A.
- [x] Test pipeline sibling sửa cho mô hình mới; khẳng định danh sách rỗng khi mọi dòng khác sản phẩm.
- [x] `tests/inbox`, `tests/pipeline`, `tests/cleanup` xanh.

## Cần điều phối quyết định

- Chuỗi tiếng Việt trong `services/api/app/inbox.py` (`_DECISION_VI`, thông báo lỗi, nhật ký), `tests/catalog_helpers.py` và `tests/capture/helpers.py` đã bị hỏng thành `?` ở các thẻ trước (có trong commit gốc). Thẻ này không sửa vì không biết nguyên văn và `catalog_helpers.py`, `capture/helpers.py` ngoài phạm vi. Nên có một thẻ khôi phục chuỗi.
- Hai file `app/inbox.py` và `app/routes/inbox.py` trong working tree đang CRLF (autocrlf); tôi ghi lại bằng LF, khớp index và `.editorconfig`.
