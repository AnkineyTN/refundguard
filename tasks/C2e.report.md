# C2e · Báo cáo

## Đã làm gì

- Dòng đơn có `quantity` (1–99, thiếu thì 1) và `line_value_vnd` = `price_vnd` × `quantity`; `order_value_vnd` là tổng. Hàng `orders` lưu `quantity` và `has_requests: false`.
- `product_id` lặp trong một đơn (tạo hay sửa) trả `400 validation_failed` ở `items.<n>.product_id`; `quantity` null trả `400` ở `items.<n>.quantity`.
- `Product.in_use`: một `Query` bảng `orders` theo `shop_id` cho cả danh sách (`products.used_product_ids`).
- Mới: `PATCH` và `DELETE /api/seller/products/{product_id}` (28, 29), `PUT` và `DELETE /api/seller/orders/{order_code}` (30, 31). Ghi có điều kiện như thẻ; thua điều kiện thì đọc lại để phân biệt 404 và 409.
- Đơn dùng thử: 1–2 sản phẩm mẫu khác nhau, `quantity` 1–3 bằng `secrets`.
- Tra mã đơn (19) trả `quantity`; phần khóa IP không đổi.
- Hàng cũ thiếu `quantity` đọc là 1; đơn cũ có dòng trùng sản phẩm vẫn đọc được (có test).
- Thêm lỗi `product_in_use`, `order_has_requests` ở cuối `errors.py`.

## File đã sửa

- `services/api/app/products.py`, `app/orders.py`, `app/errors.py`, `app/routes/catalog.py`
- `services/api/tests/test_orders.py`, `tests/test_order_lookup.py` (sửa theo hợp đồng mới, lý do ở dưới)
- Mới: `services/api/tests/catalog/` (`conftest.py`, `test_quantity.py`, `test_products_edit.py`, `test_orders_edit.py`)
- `tasks/C2e.report.md`
- `app/routes/buyer.py` không cần sửa: `lookup_view` trong `orders.py` đã đủ.

## Lệnh kiểm thử đã chạy

- `uv run pytest -q tests/catalog` → `70 passed`
- `uv run pytest -q tests/test_products.py tests/test_orders.py tests/test_order_lookup.py tests/test_catalog_units.py` → qua hết
- `uv run ruff check .` → `All checks passed!`
- `uv run ruff format --check .` → `122 files already formatted`
- `uv run mypy app tests` → 4 lỗi, đều ở `app/inbox.py` (thiếu `quantity`, `line_value_vnd` khi dựng `RequestItemSummary` và `RequestItemView`); việc của C3c, không được sửa ở thẻ này.
- `uv run pytest -q` (cả bộ) → `90 failed, 1272 passed, 1 skipped, 12 errors`. Toàn bộ lỗi nằm ngoài phạm vi thẻ (danh sách dưới).

## Test C2b đã sửa theo hợp đồng mới

- `test_orders.py`: các test cũ cho phép hai dòng cùng sản phẩm (`two_lines_may_hold_the_same_product`, `item_ids_follow...`, `a_null_price...`, `a_line_may_be_sold_at_another_price`, các test đơn có khóa) nay dùng sản phẩm khác nhau, vì hợp đồng mới cấm trùng. Các assert về hàng đơn và `OrderItem` có thêm `quantity`, `line_value_vnd`, `has_requests`. Test đơn dùng thử kiểm `quantity` 1–3 và giá trị dòng.
- `test_order_lookup.py`: fixture đơn dùng ba sản phẩm khác nhau (số lượng 2, 1, 3); `quantity` có trong khóa của `items[]`; `BatchGetItem` nay hỏi 3 sản phẩm. Thêm 2 test đọc hàng cũ (thiếu `quantity`; hai dòng trùng sản phẩm).

## Tiêu chí nghiệm thu

- [x] Tạo đơn với số lượng 1, 3, 99 đúng giá trị; 0 và 100 trả `400`; thiếu thì là 1; hai dòng cùng sản phẩm trả `400` ở đúng trường (`test_quantity.py`).
- [x] `in_use` đúng, và về `false` sau khi xóa đơn; danh sách 20 sản phẩm chỉ một `Query` vào `orders` (spy trên `query`) (`test_products_edit.py`).
- [x] Sửa, xóa sản phẩm chưa dùng thì được; đang dùng thì `409 product_in_use`, hàng không đổi; shop B nhận `404` (`test_products_edit.py`).
- [x] Sửa đơn thay đúng dòng và `item_id`; `has_requests: true` hoặc còn khóa thì `409 order_has_requests`, hàng không đổi; xóa đơn cùng luật; có test một yêu cầu chen vào giữa lúc đọc và ghi (`test_orders_edit.py`).
- [x] Đơn dùng thử: dòng khác sản phẩm, số lượng 1–3.
- [x] Tra mã đơn (19) trả `quantity`, khớp `order_lookup_result` của `bundle.schema.json`.
- [x] Test C2b còn lại qua; các test đã đổi nằm ở mục trên. Response của đường mới đều kiểm bằng `assert_matches_schema`.

## Test đỏ do hợp đồng mới (việc của C2f, C3c, C5b; không sửa)

Nguyên nhân chung: `tests/capture/helpers.py::make_shop` tạo đơn có dòng trùng sản phẩm (nay `400`), và `app/inbox.py` chưa trả `quantity`, `line_value_vnd` (lỗi `ValidationError` trong log).

- `tests/capture/test_capture_flow.py` (3), `tests/capture/test_submit.py` (26)
- `tests/cleanup/test_cleanup.py` (5)
- `tests/e2e/test_request_to_inbox.py` (2)
- `tests/inbox/test_decision.py` (19), `test_detail.py` (9), `test_list.py` (14), `test_reopen.py` (9)
- `tests/pipeline/test_pipeline.py` (3)
- `tests/rate_limit` không còn trong danh sách đỏ (đã sửa ở vòng 1).

## Vòng 1 (review REQUEST_CHANGES)

1. `tests/rate_limit/conftest.py` khai báo fixture `shop` riêng (4 sản phẩm khác nhau), không import từ `tests.capture.conftest`.
2. `update_order` gọi `untouched_row` (404, 409) trước `_lines_of` (400).
3. Route 28 và 30 gọi `products.editable_row` và `orders.untouched_row` (đổi tên thành hàm công khai) trước `parse_body`. Test mới: tài nguyên không có, của shop khác, bị khóa (`in_use`, `has_requests`), mỗi loại kèm body sai, trả 404 hoặc 409.
4. `_line_items` ghi `line_value_vnd` (tạo đơn, đơn dùng thử, sửa đơn); khi đọc, `order_of` dùng giá trị lưu và dự phòng `_line_value` cho hàng cũ. `test_the_order_row_is_what_data_md_describes` khớp `data.md`.
5. Điều kiện sửa và xóa đơn: `(attribute_not_exists(active_requests) OR size(active_requests) = :zero)`. Test với hàng thiếu `active_requests`.
6. `update_product` chỉ `HeadObject` các id ảnh chưa có trong `row["image_ids"]`, key cũ lấy từ `row["image_keys"]`. Test: giữ nguyên ảnh thì không gọi `HeadObject`; thêm một ảnh thì chỉ tra ảnh đó.

Lệnh đã chạy (`services/api`):
- `uv run pytest -q tests/rate_limit tests/catalog tests/test_orders.py tests/test_products.py tests/test_order_lookup.py tests/test_catalog_units.py` → `256 passed`; `test_n_concurrent_requests_from_one_ip_create_at_most_n` đỏ một lần trong lượt chạy gộp, rồi xanh 3 lần chạy riêng (đua luồng, không liên quan thay đổi này).
- `uv run pytest -q` (cả bộ) → `90 failed, 1304 passed, 1 skipped`; 90 lỗi đều ở `capture`, `cleanup`, `e2e`, `inbox`, `pipeline` (việc của C2f, C3c, C5b).
- `uv run ruff check .` → `All checks passed!`; `uv run ruff format --check .` → `122 files already formatted`.
- `uv run mypy app tests` → vẫn 4 lỗi ở `app/inbox.py` (việc của C3c).

## Cần điều phối quyết định

- Hạ tầng (`infra/template.yaml`, CORS) có thể cần cho phép `PATCH`, `PUT`, `DELETE` trên API Gateway; thẻ này không đụng `infra/`.
- Đua giữa "tạo đơn" và "xóa sản phẩm" vẫn có (đã ghi nhận ở `data.md`, chấp nhận ở MVP).
