# C2e · Sản phẩm và đơn: số lượng, sửa, xóa; tra mã đơn có số lượng

- **Agent:** kiro (trượt review 2 lần thì chuyển `sonnet-dev`)
- **Làn:** API, trên nhánh tích hợp `feat/T03-integration`. Chạy **trước** C2f, C3c, C5b, vì các thẻ đó tạo đơn qua mã của thẻ này.
- **Phụ thuộc:** T03 (hợp đồng, type sinh ra)
- **Ước lượng:** 2–3 giờ

## Mục tiêu

Phần người bán của mô hình mới (`docs/11-ui-changes.md` mục 1, `tasks/T03.md`): dòng đơn là một sản phẩm kèm số lượng, sửa và xóa sản phẩm và đơn, tra mã đơn trả số lượng.

## Đọc trước

- `tasks/T03.md`, `docs/11-ui-changes.md` mục 1–2.
- `docs/contracts/api.md`: endpoint 6–12, 19, 28–31, ghi chú "Tạo đơn (10)", "Sửa và xóa (28–31)", "Đơn dùng thử", mục 3 (mã lỗi).
- `docs/contracts/data.md`: bảng `products`, `orders`.
- Mã có sẵn: `app/products.py`, `app/orders.py`, `app/routes/catalog.py`, `app/routes/buyer.py`, `app/errors.py`.

## Được sửa (chỉ những đường dẫn này)

- `services/api/app/products.py`, `services/api/app/orders.py`, `services/api/app/routes/catalog.py`
- `services/api/app/routes/buyer.py`: chỉ phần tra mã đơn (19)
- `services/api/app/errors.py`: chỉ thêm `product_in_use`, `order_has_requests` ở cuối
- `services/api/tests/test_products.py`, `test_orders.py`, `test_order_lookup.py`, `test_catalog_units.py`, `catalog_helpers.py`, `tests/rate_limit/**` (nếu test đỏ vì hợp đồng mới), và thư mục test mới `services/api/tests/catalog/**`
- `tasks/C2e.report.md`

**Giữ nguyên chữ ký** các hàm công khai trong `products.py` và `orders.py` mà module hay test khác đang gọi (ví dụ `create_order`, `create_product`, `get_many`, `suggest_code`, các hàm tra đơn). Chỉ thêm tham số tùy chọn, ví dụ `quantity` mặc định 1. Các thẻ C2f, C3c, C5b chạy song song sau thẻ này và gọi các hàm đó.

## Giao diện phải tuân theo

- **Tạo đơn (10):**
  - `items[].quantity` 1–99, thiếu thì 1;
  - `product_id` lặp lại thì `400 validation_failed` ở `items.<n>.product_id`;
  - `line_value_vnd` = `price_vnd` × `quantity`; `order_value_vnd` = tổng;
  - hàng `orders.items[]` lưu `quantity`;
  - `Order` trả `has_requests` (thuộc tính của hàng; thiếu thì `false`).
- **Danh sách đơn (12):** mỗi đơn có `quantity`, `line_value_vnd`, `has_requests`. `active_requests` giữ như cũ.
- **Sản phẩm (7, 8):** `Product` có `in_use`. Danh sách sản phẩm tính `in_use` bằng **một** `Query` bảng `orders` theo `shop_id` cho cả danh sách, không truy vấn riêng từng sản phẩm.
- **Sửa sản phẩm (28):** `PATCH`, đổi `name`, `price_vnd`, `image_ids` (kiểm ảnh như endpoint 7). Sản phẩm `in_use` thì `409 product_in_use`. Shop khác hay không có thì `404 product_not_found`.
- **Xóa sản phẩm (29):** `DELETE`, 204. Có điều kiện `attribute_exists`. `in_use` thì 409. Không xóa ảnh gốc trên S3.
- **Sửa đơn (30):**
  - `PUT /api/seller/orders/{order_code}` (mã chuẩn hóa như khi tạo);
  - thay toàn bộ `items`, gán lại `item_id` từ `i1`, tính lại giá trị;
  - ghi có điều kiện `attribute_exists(order_code) AND (attribute_not_exists(has_requests) OR has_requests = :false) AND size(active_requests) = :zero`;
  - đơn đã có yêu cầu thì `409 order_has_requests`; sản phẩm không có trong shop thì `404 product_not_found`.
- **Xóa đơn (31):** `DELETE`, 204, cùng điều kiện như sửa đơn.
- **Đơn dùng thử (11):** mỗi dòng một sản phẩm mẫu khác nhau, `quantity` ngẫu nhiên 1–3 (`secrets`).
- **Tra mã đơn (19):** mỗi `items[]` có `quantity`. Phần khóa theo IP giữ nguyên.
- **Hàng cũ** thiếu `quantity` thì đọc là 1; đơn cũ có dòng trùng sản phẩm vẫn đọc được (dữ liệu thử trước T03).

## Tiêu chí nghiệm thu

Kiểm bằng test `moto`, chạy offline, mọi response kiểm theo `bundle.schema.json`:

- [ ] Tạo đơn với số lượng 1, 3, 99 đúng giá trị; số lượng 0 hoặc 100 trả `400`; thiếu số lượng thì là 1; hai dòng cùng sản phẩm trả `400` ở đúng trường.
- [ ] `in_use`: sản phẩm có trong một đơn thì `true`, sau khi xóa đơn đó thì `false`. Danh sách 20 sản phẩm chỉ gọi một `Query` vào `orders` (đếm bằng spy).
- [ ] Sửa và xóa sản phẩm chưa dùng thì được. Sản phẩm đang dùng thì `409 product_in_use`, và hàng không đổi. Shop B không sửa, không xóa được sản phẩm của shop A (`404`).
- [ ] Sửa đơn chưa có yêu cầu thì thay đúng dòng và `item_id`. Đơn có `has_requests: true` hoặc còn khóa trong `active_requests` thì `409 order_has_requests`, và hàng không đổi. Xóa đơn có cùng luật.
- [ ] Đơn dùng thử: các dòng khác sản phẩm, số lượng trong 1–3.
- [ ] Tra mã đơn (19) trả `quantity`, khớp schema.
- [ ] Test có sẵn của C2b vẫn qua, hoặc sửa theo hợp đồng mới kèm lý do trong báo cáo.

## Lệnh kiểm thử

```bash
cd services/api && uv sync && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests
```

Test của C2f, C3c, C5b (`tests/capture`, `tests/inbox`, `tests/pipeline`, `tests/seed`, `tests/e2e`...) có thể đỏ vì hợp đồng mới. Đó là việc của các thẻ đó; ghi danh sách test đỏ vào báo cáo, không sửa.

## Cấm

- Gọi AWS thật; push.
- Sửa `contracts/`, `docs/`, `generated.py`, `buyer_requests.py`, `capture_session.py`, `inbox.py`, `pipeline.py`, `cleanup.py`.
