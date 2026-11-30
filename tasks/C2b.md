# C2b · Sản phẩm có giá, đơn nhiều dòng, link shop, tra mã đơn

- **Agent:** kiro
- **Làn:** API (nối tiếp: chỉ chạy khi C2a đã merge)
- **Phụ thuộc:** C2a (cookie `tk_seller`, khóa ký, `ip_hash`), hợp đồng "một yêu cầu nhiều món"
- **Ước lượng:** tối đa nửa ngày

## Mục tiêu

Viết phần sản phẩm và đơn của người bán, cùng bước tra mã đơn của người mua: endpoint 6–12 và 19 trong `docs/contracts/api.md`. Một đơn có 1–10 món, mỗi món có khóa yêu cầu riêng. Thẻ phục vụ mốc đủ P0 (12:00 ngày 01/12) và là phần API mà B3, B2 gọi tới.

## Đọc trước

- `docs/plan.md` mục 3.2.1 (bước 2, 3), 3.2.2 (bước 2) và việc C2 ở mục 7.
- `docs/contracts/api.md`: mục 1–3; mục 5 (endpoint 6–12 và ghi chú "Ảnh gốc", "Tạo đơn (10)", "Đơn dùng thử (C5)", "Danh sách đơn (12)"); mục 6 (endpoint 19 và mục "Tra mã đơn (19)").
- `docs/contracts/data.md`: các bảng `products`, `orders`, `counters` (khóa `lookup_fail#...`); mục 3 (S3, URL ký sẵn); mục 4.
- `AGENTS.md` quy tắc 7 và 9.
- Mã có sẵn trong `services/api/app/`, gồm phần của C2a: cookie, bảo vệ route người bán, `ip_hash`. Model sinh sẵn trong `app/schemas/generated.py` (chỉ đọc).

## Được sửa (chỉ những đường dẫn này)

- `services/api/**`, trừ `services/api/app/schemas/generated.py`
- `tasks/C2b.report.md`

## Giao diện phải tuân theo

- **Ảnh gốc (6, 7):**
  - (6) trả `ProductImageUpload`: URL `PUT` ký sẵn tới `references/{shop_id}/{image_id}.jpg`, gắn `Content-Type: image/jpeg`;
  - (7) nhận thêm `price_vnd` (bắt buộc) và lưu vào sản phẩm; kiểm từng `image_id` bằng `HeadObject`: phải có, phải nằm dưới `references/{shop_id}/`, đúng `image/jpeg`; sai thì `400 validation_failed`.
- **Sản phẩm (8):** `ProductList`, mới nhất trước; URL ảnh là presigned GET hạn 15 phút.
- **Mã đơn gợi ý (9):** `DH-` cộng 6 ký tự ngẫu nhiên từ `secrets`, chưa có trong shop.
- **Tạo đơn (10)**, đúng ghi chú "Tạo đơn (10)" ở `api.md` mục 5:
  - `items` gồm 1–10 dòng `{product_id, price_vnd?}`, **được trùng** `product_id`; dòng không có `price_vnd` thì lấy giá hiện tại của sản phẩm.
  - Sản phẩm không có trong shop thì `404 product_not_found`.
  - Gán `item_id` từ `i1` tới `i10` theo thứ tự dòng, chép tên và giá vào từng dòng, tính `order_value_vnd` bằng tổng `price_vnd`, và ghi `active_requests: {}`, với điều kiện `attribute_not_exists(order_code)`; trùng mã thì `409 order_code_taken`.
- **Đơn dùng thử (11):** chọn ngẫu nhiên 1 hoặc 2 sản phẩm mẫu (`is_sample`) của shop, mỗi sản phẩm một dòng với giá của sản phẩm; shop chưa có sản phẩm mẫu thì `404 product_not_found`.
- **Danh sách đơn (12):** `OrderList`, mới nhất trước. `active_requests` dựng từ map trên đơn, cộng `status` và nhãn của món lấy từ bảng `requests` (đọc một lần theo shop, không đọc từng yêu cầu).
- **Tra mã đơn (19)**, đúng mục "Tra mã đơn (19)":
  - chuẩn hóa mã;
  - khóa theo IP: sai 5 lần trong 10 phút thì `429 lookup_locked` kèm `retry_after_s`; bộ đếm `lookup_fail#<ip_hash>#<floor(epoch/600)>`, IPv6 tính theo /64;
  - trả mọi dòng kèm `item_id`, `price_vnd`, ảnh và `has_active_request` (khóa theo `item_id`), đọc ảnh bằng một `BatchGetItem`;
  - mọi món đều có yêu cầu thì `409 request_exists`;
  - mã sai không gọi hàm AI nào.
- Mọi route người bán lấy `shop_id` từ cookie, không bao giờ từ body hay URL.

## Tiêu chí nghiệm thu

Lấy từ việc C2 ở `docs/plan.md` mục 7; kiểm bằng test `moto` (DynamoDB, S3), chạy offline:

- [ ] Mọi response của endpoint 6–12 và 19 hợp lệ theo `contracts/generated/bundle.schema.json`, kiểm bằng `jsonschema`.
- [ ] Tạo đơn 1 dòng, 10 dòng và đơn có 2 dòng cùng sản phẩm đúng `data.md`: `item_id` theo thứ tự, giá mặc định và giá sửa, `order_value_vnd` là tổng, `active_requests: {}`. Sản phẩm lạ và mã đơn trùng trả đúng lỗi.
- [ ] Đơn dùng thử có 1 hoặc 2 món, đều là sản phẩm mẫu của shop.
- [ ] Tra mã đơn sai trả lỗi mà không gọi hàm AI. Quá 5 lần sai trong 10 phút từ một IP thì bị khóa tạm; hết cửa sổ 10 phút thì tra lại được. Hai địa chỉ IPv6 cùng /64 chung một bộ đếm.
- [ ] Dòng đã có yêu cầu hiện `has_active_request: true` (khóa theo `item_id`, nên 2 dòng cùng sản phẩm khóa riêng); mọi dòng đều có yêu cầu thì `request_exists`.
- [ ] Shop A không đọc được sản phẩm hay đơn của shop B, và không dùng được ảnh của shop B khi tạo sản phẩm.
- [ ] Log không có số điện thoại, IP thô hay URL ký sẵn.

## Lệnh kiểm thử

```bash
cd services/api && uv sync && uv run pytest -q && uv run ruff check . && uv run mypy app
```

## Cấm

- Gọi AWS thật; chạy `aws` hay `sam`.
- Viết endpoint ngoài 6–12 và 19: yêu cầu và phiên chụp thuộc C2c, hộp yêu cầu thuộc C3, dữ liệu mẫu và tài khoản dùng thử thuộc C5.
- Sửa `contracts/`, `docs/`, `services/ai/`, `services/api/app/schemas/generated.py`.
