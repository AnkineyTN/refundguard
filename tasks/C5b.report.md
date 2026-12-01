# Báo cáo C5b · Dữ liệu mẫu theo số lượng

## Đã làm gì

- Đơn mẫu: mỗi đơn 1 đến 3 dòng, mỗi dòng một sản phẩm khác nhau (bỏ hai đơn có dòng trùng sản phẩm). Mỗi đơn thứ 4 (0, 4, 8, 12, 16) có dòng đầu số lượng 2 hoặc 3, nên 5 trong 20 đơn mỗi shop có dòng số lượng từ 2. Đơn vẫn tạo bằng `orders.create_order`.
- Manifest yêu cầu mẫu: thêm trường `quantity` cho mỗi món (1 đến 99, mặc định 1). Script báo lỗi khi `quantity` sai, hoặc khi hai món của một yêu cầu cùng sản phẩm (trước khi ghi gì).
- Hàng `requests.items[]` ghi `quantity` và `line_value_vnd` lấy từ dòng đơn. Giao dịch ghi yêu cầu giờ đặt thêm `has_requests = true` trên đơn, cùng Update khóa dòng.
- Nếu đơn của manifest đã có sẵn, script so cả số lượng với manifest, không chỉ sản phẩm.
- `requests.example.jsonl`: `reply_drafts` của mọi dòng nhắc đúng `order_code` của dòng đó (trước đây `MAU-01`, `MAU-03`, `MAU-04` nhắc `DH-7K2Q9M`, `MAU-02` nhắc `DH-8N4P6Q`). `MAU-03` món cốc số lượng 2, `MAU-04` món bình hoa (nhóm c) số lượng 2.
- `README.md` mô tả số lượng, `has_requests` và cách kiểm trong manifest. Chạy lại vẫn không tạo bản ghi mới.

## File đã sửa

- `services/api/scripts/seed_demo.py`
- `services/api/tests/seed/test_seed_demo.py`, `services/api/tests/seed/test_example_manifest.py`
- `infra/seed/requests.example.jsonl`, `infra/seed/README.md`
- `tasks/C5b.report.md`

## Lệnh kiểm thử đã chạy

- `uv run pytest -q tests/seed`: `62 passed, 1 skipped, 1 xfailed`.
- `uv run ruff check .`: `All checks passed!`; `uv run ruff format --check .`: `122 files already formatted`.
- `uv run mypy app tests`: 4 lỗi, tất cả ở `app/inbox.py` (xem mục cuối). Code và test của thẻ này không có lỗi mypy.
- Kiểm mã hóa 5 file đã sửa: không BOM, giải mã UTF-8 được, không có `Ã`, `áº`, `Ä‘`, U+FFFD, không có `\w?\w`.

## Tiêu chí nghiệm thu

- [x] Không đơn nào có hai dòng cùng sản phẩm; ít nhất 4 đơn mỗi shop có dòng số lượng từ 2 (5 đơn); endpoint 12 trả `quantity` và `line_value_vnd` đúng (test duyệt cả 2 shop, cả tổng đơn).
- [ ] Yêu cầu mẫu hiện đúng `quantity` và `line_value_vnd` qua endpoint 13 và 14: **chưa đạt, do chờ C2f**. Hàng `requests` và đơn (`has_requests: true`, khóa dòng) đã đúng và có test (`test_sample_requests_copy_the_quantity_and_the_line_value_and_lock_the_order`). Test qua endpoint 13 và 14 (`test_the_inbox_shows_the_quantity_and_the_line_value_of_a_sample_request`) đang `xfail` vì `app/inbox.py` chưa đọc hai trường này và trả `500` khi dựng `RequestItemSummary`. Khi C2f merge, test này tự đạt; lúc đó bỏ `xfail`.
- [x] `reply_drafts` của mọi dòng trong manifest mẫu chứa đúng mã đơn của dòng đó, và không chứa mã đơn khác hay `DH-` (có test).
- [x] Mã hóa `requests.example.jsonl` và `README.md` đạt (có test).
- [x] `tests/seed` xanh; chạy lại không tạo bản ghi mới (`test_a_second_run_creates_nothing`).

## Cần điều phối quyết định

- Lệnh kiểm thử của thẻ gồm `mypy app tests`, nhưng nhánh này chưa có C2f nên `app/inbox.py` (dòng 172 và 307) thiếu `quantity` và `line_value_vnd` khi dựng `RequestItemSummary` và `RequestItemView`. Thẻ cấm sửa `app/`. Cần merge C2f rồi chạy lại mypy và bỏ `xfail`.
- Thẻ nói `item_label` là tên sản phẩm. `item_label` không nằm trong hàng `requests.items[]` (`docs/contracts/data.md`), chỉ có trong phiên chụp, nên script không ghi trường này. `product_name` đã là tên sản phẩm.
