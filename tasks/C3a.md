# C3a · Hộp yêu cầu, trang kết luận, quyết định, mở lại

- **Agent:** kiro (trượt review 2 lần thì chuyển `sonnet-dev`)
- **Làn:** API, chạy song song với C2c và C5 (tập file không giao nhau, xem "Được sửa")
- **Phụ thuộc:** C2a, C2b đã merge vào `main`. Không chờ C2c: test tự dựng hàng `requests` theo `data.md`.
- **Ước lượng:** tối đa nửa ngày

## Mục tiêu

Phần người bán xem và xử lý yêu cầu: endpoint **13–16** trong `docs/contracts/api.md`. B4 gọi tới phần này. Phục vụ mốc đủ P0 (12:00 ngày 01/12).

## Đọc trước

- `docs/plan.md` mục 3.2.1 bước 5, 3.6 và việc C3 ở mục 7.
- `docs/contracts/api.md`: mục 3; mục 5 (endpoint 13–16 và ghi chú "Hộp yêu cầu", "Trang kết luận", "Quyết định", "Mở lại").
- `docs/contracts/data.md`: bảng `requests`, `orders` (`active_requests`), `capture_sessions` (S3 key của khung hình), `audit_log`; mục 3 (S3).
- `docs/contracts/ai.md` mục 6 (`Verdict`, ảnh căn cứ).
- `docs/10-web-guide.md` mục 2 (CR-1 tới CR-8).
- Mã có sẵn: `app/session.py` (cookie `tk_seller`, C2a); `app/media.py` (`presign_get`, C2b); `app/orders.py` (C2b). Model sinh sẵn trong `app/schemas/generated.py` (chỉ đọc).

## Được sửa (chỉ những đường dẫn này)

File mới của thẻ:

- `services/api/app/routes/inbox.py`: endpoint 13–16
- `services/api/app/inbox.py`: đọc, lọc, xếp yêu cầu; dựng `RequestDetail`; quyết định; mở lại
- `services/api/tests/inbox/**` (có `__init__.py` và `conftest.py` riêng, kèm hàm dựng hàng `requests` và `capture_sessions` mẫu theo đúng `data.md`)
- `tasks/C3a.report.md`

File dùng chung, sửa có giới hạn:

- `services/api/app/routes/__init__.py`: chỉ thêm `inbox` vào dòng import và vào tuple đăng ký.

Chỉ đọc: mọi file khác trong `services/api/`, kể cả `errors.py`, `config.py`, `tests/conftest.py`, `db.py`, `media.py`, `orders.py`, `pyproject.toml`, `uv.lock`.

- Lỗi `409 invalid_state`: dựng `HttpError(409, "invalid_state", ...)` ngay trong `inbox.py`, không sửa `errors.py` (C2c đang thêm hàm lỗi vào đó).
- Nhật ký: viết hàm riêng `_record_audit(...)` trong `inbox.py` theo đúng `data.md` `audit_log`. C2c đang viết `app/audit.py`; C3b sẽ chuyển chỗ này sang dùng chung.

## Giao diện phải tuân theo

- **Mọi endpoint** lấy `shop_id` từ cookie `tk_seller` (C2a). Yêu cầu của shop khác trả `404 not_found`; không lộ yêu cầu đó có tồn tại hay không.
- **Hộp yêu cầu (13):**
  - nhãn của yêu cầu là nhãn tệ nhất trong các món; `trust_score` là điểm thấp nhất trong các món có điểm; cả hai null cho tới khi mọi món đều có nhãn;
  - không truyền `label` thì trả mọi yêu cầu có ít nhất một món nhóm (a) hoặc (b); `label=<nhãn>` trả yêu cầu có ít nhất một món mang nhãn đó; `status=` lọc thêm;
  - xếp đúng thứ tự rủi ro ở `api.md` mục 5, cùng hạng thì `trust_score` thấp trước, rồi yêu cầu mới hơn;
  - `Query` theo `shop_id`, tối đa 500 yêu cầu mới nhất, không phân trang.
- **Trang kết luận (14):**
  - `RequestDetail` với `items[]` theo `item_id`, kèm `product_id`, `product_name`, `price_vnd`; `buyer` gồm `full_name` và `email`;
  - URL presigned GET hạn 15 phút, sinh lại mỗi lần gọi, cho ảnh gốc, khung hình và ảnh căn cứ của từng món (`overview`, `closeup`, `rotate`, `reference_1`–`3`, `sibling_1`–`3`; tối đa 9 ảnh mỗi món);
  - `verdict` null với món nhóm (c) và món chưa thẩm định xong;
  - nhật ký `Query` theo `request_id`, tăng dần.
- **Quyết định (15):**
  - body `items[]` là `{item_id, decision, note}`; chỉ nhận khi yêu cầu ở `ready` hoặc `needs_human`, khác thì `409 invalid_state`;
  - `item_id` lặp lại hoặc không thuộc yêu cầu thì `400 validation_failed`;
  - món không có trong body giữ quyết định cũ;
  - mỗi món ghi một dòng `decision_recorded`.
- **Mở lại (16):**
  - **một** `TransactWriteItems`: Update `requests` sang `reopened` (điều kiện: chưa `reopened`), và Update `orders` với `REMOVE` khóa `active_requests.<item_id>` của mọi dòng trong yêu cầu, có điều kiện mỗi khóa vẫn trỏ tới đúng `request_id` này;
  - đã mở lại thì `409 invalid_state`;
  - ghi `request_reopened`.

## Tiêu chí nghiệm thu

Kiểm bằng test `moto` (DynamoDB, S3), chạy offline:

- [ ] Hộp yêu cầu xếp đúng thứ tự rủi ro, có test đủ 10 trạng thái hoặc nhãn trong thứ tự ở `api.md` mục 5.
- [ ] `label=` khớp yêu cầu có ít nhất một món mang nhãn đó; mặc định bỏ yêu cầu chỉ có món nhóm (c); `label=not_photo_verified` trả các yêu cầu đó.
- [ ] Nhãn và điểm của yêu cầu theo luật "tệ nhất / thấp nhất", null khi còn món chưa có nhãn.
- [ ] Trang kết luận hợp lệ theo `request_detail` trong `bundle.schema.json` (kiểm bằng `jsonschema`), có kết luận riêng từng món, URL ảnh có hạn 15 phút.
- [ ] Quyết định cho một món không đổi quyết định của món khác; `item_id` lặp lại trả `400`; yêu cầu ở `assessing` trả `409 invalid_state`.
- [ ] Mở lại xóa đúng khóa của các dòng trong yêu cầu, giữ nguyên khóa của yêu cầu khác cùng đơn; mở lại lần hai trả `409 invalid_state`; sau khi mở lại, tra mã đơn (19) thấy các dòng đó chưa có yêu cầu.
- [ ] Shop A không đọc, không quyết định và không mở lại được yêu cầu của shop B.
- [ ] Log không có họ tên, email hay lời khiếu nại.

## Lệnh kiểm thử

```bash
cd services/api && uv sync && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests
```

## Cấm

- Gọi AWS thật; chạy `aws` hay `sam`.
- Viết pipeline thẩm định hay `AiClient` (C2c, C3b); endpoint 17 (C4); luồng người mua (C2c).
- Sửa `contracts/`, `docs/`, `services/ai/`, `app/schemas/generated.py`, hoặc file chỉ đọc ở trên.
