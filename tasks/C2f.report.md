# Báo cáo C2f · Gửi yêu cầu theo sản phẩm có số lượng

## Đã làm gì

- `buyer_requests.item_labels`: nhãn dòng = `product_name`, bỏ hậu tố "(món k/m)" (gửi `classify`, `Challenge`, `BeatView.item_labels`, `BeatCheckInput`, `AssessInput` đều lấy nhãn này).
- Hàng `requests.items[]` có thêm `quantity` (dòng đơn cũ thiếu thì 1) và `line_value_vnd` = `price_vnd` × `quantity`.
- Update khóa dòng trên `orders` trong `TransactWriteItems` đặt thêm `has_requests = :true`, kể cả yêu cầu toàn nhóm (c). Gửi thất bại thì giao dịch không chạy nên cờ không đổi.
- `capture_session.py` không cần sửa: nó chỉ đọc `item_label` do `buyer_requests` dựng.
- Test: `make_shop` nhận `quantities=`, mỗi sản phẩm một dòng; thêm test số lượng, nhãn, `has_requests` (thành công, nhóm c, 400/422/502/503, 409), đơn cũ thiếu `quantity`.

## File đã sửa

- `services/api/app/buyer_requests.py`
- `services/api/tests/capture/helpers.py`, `test_capture_flow.py`, `test_submit.py`
- `services/api/tests/e2e/test_request_to_inbox.py`
- `tasks/C2f.report.md`

## Test cũ đã đổi

- `capture/helpers.py`: `NAMES` còn 4 sản phẩm khác nhau (trước đó hai dòng cùng "Cốc gốm men lam"); `make_shop` từ chối tên trùng.
- `capture/test_submit.py`: `test_two_lines_of_one_product_are_two_units_with_different_labels` thành `test_the_label_of_a_line_is_the_product_name`; `test_one_request_can_hold_both_lines_of_a_product` thành `test_one_request_can_hold_several_lines_and_every_label_is_a_bare_name` (tổng đơn 840000 với số lượng 3, 1, 2, 1).
- `capture/test_capture_flow.py`: `test_two_lines_of_one_product_have_different_labels_in_their_beats` thành `test_beat_labels_are_the_bare_product_names_and_a_quantity_adds_no_beat`.
- `e2e/test_request_to_inbox.py`: đơn "Bánh x3" cùng hai dòng khác; tách thành `test_a_line_with_a_quantity_goes_through_capture_and_assessment` (xanh) và phần hộp thư.
- Các test khác trong `test_submit.py` (trước đây `i1` và `i2` là hai chiếc cốc cùng sản phẩm) vẫn đúng với bốn sản phẩm khác nhau, nội dung không đổi.

## Lệnh kiểm thử đã chạy

- `uv run pytest -q tests/capture tests/handoff tests/e2e`: 180 passed, 4 xfailed.
- `uv run pytest -q` (toàn bộ): 59 failed, 1338 passed, 1 skipped, 4 xfailed. 59 lỗi này giống hệt trước khi sửa (đã kiểm bằng `git stash`): `tests/inbox` (51), `tests/pipeline` (3), `tests/cleanup` (5), thuộc C3c và C5b, không sửa.
- `uv run ruff check .` và `uv run ruff format --check .`: sạch.
- `uv run mypy app tests`: 4 lỗi, đều ở `app/inbox.py` (thiếu `quantity`, `line_value_vnd` trong `RequestItemSummary` và `RequestItemView`), thuộc C3c.

## Tiêu chí nghiệm thu

- [x] Dòng "Bánh x3": đúng 3 nhịp, `quantity: 3`, `line_value_vnd` đúng (`test_a_line_with_a_quantity_is_one_unit_and_the_row_keeps_quantity_and_line_value`).
- [x] `item_labels` và `item_label` gửi tới `FakeAiClient` bằng tên sản phẩm, không có "(món".
- [x] `has_requests` thành `true` sau khi gửi; 400/422/409/502/503 không đổi cờ.
- [x] Test cũ đã sửa, liệt kê ở trên.
- [x] Luồng đi hết (gửi, chụp, pipeline, nhãn) qua một dòng số lượng 3. Phần đọc qua hộp thư người bán chưa đạt, xem dưới.
- [ ] `tests/capture`, `tests/handoff`, `tests/e2e` xanh: xanh, trừ 4 test đánh dấu `xfail(strict=True)`.

## Cần điều phối quyết định

- `app/inbox.py` (C3c, cấm sửa) chưa điền `quantity` và `line_value_vnd` cho `RequestItemView`, nên mọi lần đọc yêu cầu qua hộp thư (14, và cả (13) trong e2e) lỗi. 4 test dùng đường đó mang dấu `AWAITS_C3C` (`tests/capture/helpers.py`): 2 trong `test_capture_flow.py` và 2 trong `test_request_to_inbox.py`. Vì `strict=True`, khi C3c xong chúng báo XPASS và cần gỡ dấu.
- Các test ngoài phạm vi dùng tên trùng hoặc `make_shop` kiểu cũ (ví dụ sibling trong `tests/pipeline`, `tests/inbox/helpers.py`) cần sửa theo mô hình mới ở C3c và C5b.
