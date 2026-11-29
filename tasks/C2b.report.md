# C2b · Báo cáo

Nhánh: `feat/C2b-kiro`.

## Đã làm gì

- Endpoint 6–12 (người bán) trong `app/routes/catalog.py`: ảnh gốc (URL PUT ký sẵn gắn `image/jpeg`), sản phẩm có `price_vnd`, danh sách sản phẩm, mã đơn gợi ý `DH-` + 6 ký tự từ `secrets`, tạo đơn 1–10 dòng (cho phép trùng sản phẩm), đơn dùng thử, danh sách đơn. Mọi route lấy `shop_id` từ cookie.
- Endpoint 19 (tra mã đơn) trong `app/routes/buyer.py`: chuẩn hóa mã, khóa theo IP (`app/lookup_guard.py`), trả mọi dòng kèm ảnh bằng một `BatchGetItem`, `409 request_exists` khi mọi dòng đã có yêu cầu. Mã sai không đi qua hàm AI nào.
- Logic nằm ở `app/products.py`, `app/orders.py`, `app/media.py` (S3: URL ký sẵn, `HeadObject`). Thêm `new_ulid`, `new_order_code` vào `app/ids.py`, `query_by_shop` và `batch_get` vào `app/db.py`, 5 lỗi mới vào `app/errors.py`.
- Khóa tra mã: `lookup_fail#<ip_hash>#<floor(epoch/600)>`, IPv6 theo /64, IPv4-mapped IPv6 tính như IPv4. Lần sai thứ 5 vẫn là `404 order_not_found`; từ lần tra thứ 6 (đúng hay sai) là `429 lookup_locked` kèm `retry_after_s`, tới hết cửa sổ.

## File đã sửa

- Mới: `services/api/app/{products,orders,media,lookup_guard}.py`, `services/api/app/routes/catalog.py`, `services/api/tests/{catalog_helpers,test_products,test_orders,test_order_lookup,test_catalog_units}.py`, `tasks/C2b.report.md`.
- Sửa: `services/api/app/{db,errors,ids}.py`, `services/api/app/routes/{__init__,buyer}.py`, `services/api/tests/conftest.py` (fixture `media_bucket`, reset cache S3).

## Lệnh kiểm thử

`cd services/api && uv sync && uv run pytest -q && uv run ruff check . && uv run mypy app`

- pytest: `908 passed`
- ruff check: `All checks passed!`
- mypy: `Success: no issues found in 27 source files`

## Tiêu chí nghiệm thu

- [x] Response của 6–12 và 19 hợp lệ theo `bundle.schema.json` (test gọi `assert_matches_schema` cho từng response thành công và lỗi).
- [x] Tạo đơn 1 dòng, 10 dòng, 2 dòng cùng sản phẩm: `item_id` theo thứ tự, giá mặc định và giá sửa, `order_value_vnd` là tổng, `active_requests: {}`. Sản phẩm lạ (kể cả của shop khác) trả `404 product_not_found`; mã trùng trả `409 order_code_taken` và không ghi đè đơn cũ.
- [x] Đơn dùng thử có 1 hoặc 2 dòng, đều là sản phẩm mẫu của shop (40 lần chạy, thấy cả hai cỡ); chưa có sản phẩm mẫu thì `404 product_not_found`.
- [x] Mã sai trả `404 order_not_found`, không chạm hàm AI. Sai 5 lần thì lần 6 bị `429`; qua cửa sổ 10 phút tra lại được; hai IPv6 cùng /64 chung bộ đếm.
- [x] `has_active_request` khóa theo `item_id` (2 dòng cùng sản phẩm khóa riêng); mọi dòng có yêu cầu thì `409 request_exists`.
- [x] Shop A không đọc được sản phẩm hay đơn của shop B, không dùng được ảnh của shop B (key luôn dựng từ `shop_id` trong cookie, nên `HeadObject` không thấy).
- [x] Log không có số điện thoại, IP thô hay URL ký sẵn (test dùng `caplog`); bộ đếm chỉ chứa `ip_hash`.

## Cần điều phối quyết định

1. **`rate_limited` ở endpoint 6.** `api.md` liệt kê lỗi này cho (6), nhưng `data.md` mục `counters` không có khóa đếm cho nó và thẻ không mô tả ngưỡng, nên tôi chưa làm. Cần chốt khóa đếm và ngưỡng (ví dụ `product_images#<shop_id>#<ngày>`) trong một thẻ hợp đồng.
2. **Định dạng thời gian.** `Response.json` dùng `model_dump(mode="json")` của Pydantic, nên `created_at` ra dạng `2026-11-29T08:00:00Z`, không có mili giây như ví dụ trong `api.md` mục 1. Cả hai đều hợp lệ với `format: date-time`; nếu web cần đúng `.000Z` thì sửa ở `app/schemas/contract_json.py` (ngoài phạm vi thẻ này).
3. **Giới hạn danh sách đơn.** Endpoint 12 chưa có giới hạn trong hợp đồng; tôi trả tối đa 500 đơn mới nhất, giống hộp yêu cầu. Cần ghi vào `api.md` nếu giữ.
4. **Khóa tra mã khi nhiều request chạy song song.** Bộ đếm chỉ cộng khi mã sai, và khóa được kiểm trước khi tra, nên một loạt request đồng thời có thể vượt 5 lần sai một chút trước khi bị khóa. Không có lời gọi mô hình nào ở đây, nên tôi chấp nhận; lần tra sau đó bị khóa.
5. **Shop không tồn tại ở endpoint 19.** Id đúng định dạng nhưng không có shop trả `404 order_not_found` (tính một lần sai), còn id sai định dạng trả `404 shop_not_found` không chạm DynamoDB. Làm vậy để không thêm một lần đọc `shops` và không cho dò shop bằng endpoint này.
6. **Danh sách đơn và yêu cầu chưa có.** Bảng `requests` do C2c ghi. Khi một dòng bị khóa mà không có hàng `requests` tương ứng (hoặc yêu cầu đã `reopened`), dòng đó không xuất hiện trong `active_requests` của đơn (schema đòi `status`). Test dùng hàng `requests` tối thiểu `{request_id, status, items[].item_id/label}`; C2c cần ghi đúng các thuộc tính này như `data.md`.


## Vòng 2

1. **Khóa tra mã giữ chỗ trước khi tra.** `lookup_guard.reserve(ip_hash, now_s)` là một `update_item` nguyên tử `ADD #c :one SET #ttl` với điều kiện `attribute_not_exists(#c) OR #c < :max` (5); lỗi điều kiện thì `429 lookup_locked` kèm `retry_after_s` tới hết cửa sổ. `release(ip_hash, now_s)` trả chỗ (`ADD -1`). Endpoint 19 gọi `reserve`, rồi mới đọc `orders`; mã sai giữ chỗ (tính một lần sai), mã đúng (kể cả `409 request_exists`) gọi `release`. `ensure_open` và `record_failure` bỏ. Test mới: 10 lần tra chồng nhau từ một IP cho đúng 5 `404` và 5 `429`, bộ đếm bằng 5, mã đúng nằm trong loạt bị `429` và không lộ; mã đúng trả chỗ lại; lần tra bị khóa không đọc bảng nào. Test `asked == ["counters"]` đổi thành "không đọc bảng `orders`".
2. **mypy sạch.** `tests/conftest.py` dùng `cast("BucketLocationConstraintType", settings.aws_region)`, import dưới `TYPE_CHECKING`. `mypy app tests` sạch.
3. **`price_vnd: null` là `400 validation_failed`** cho trường `items.<n>.price_vnd` (kiểm bằng `model_fields_set` trong `orders.create_from_request`). Thiếu trường vẫn lấy giá hiện tại. Có test cho cả hai.
4. **Test thứ tự `item_id`:** đơn [đĩa, cốc, đĩa] và [cốc, đĩa, đĩa], kiểm `i1`…`i3` theo thứ tự dòng gửi lên và tên món tương ứng.
5. **Endpoint 19 chỉ trả mã lỗi của `api.md`.** `shop_id` sai định dạng: giữ chỗ, không đọc bảng nào, `404 order_not_found`, tính một lần sai. Test cũ (`shop_not_found`) đổi theo.
6. **Không chặn, đã làm:** `db.batch_get` chờ 50 ms × 2^n (tối đa 3 lần gọi lại) trước khi hỏi lại các khóa chưa xử lý.

Kiểm thử: `uv run pytest -q` 913 passed; `ruff check`, `ruff format --check`, `mypy app tests` sạch.