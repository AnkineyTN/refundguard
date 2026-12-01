# C3c · Hộp yêu cầu theo đơn: số lượng, giá trị dòng, lọc theo mã đơn

- **Agent:** kiro (trượt review 2 lần thì chuyển `sonnet-dev`)
- **Làn:** API, trên nhánh tích hợp `feat/T03-integration`, sau C2e; song song với C2f và C5b
- **Phụ thuộc:** T03, C2e
- **Ước lượng:** 1–2 giờ

## Mục tiêu

Tab "Yêu cầu hoàn hàng" quản lý theo đơn (`docs/11-ui-changes.md` mục 3.3). Web ghép danh sách đơn (12, có `has_requests`) với danh sách yêu cầu (13) lọc theo mã đơn. Thẻ này thêm phần API còn thiếu: số lượng, giá trị dòng và bộ lọc `order_code`.

## Đọc trước

- `tasks/T03.md`, `docs/11-ui-changes.md` mục 2 và 3.3.
- `docs/contracts/api.md` mục 5 (endpoint 13–17 và ghi chú).
- `docs/contracts/data.md` bảng `requests`.
- Mã có sẵn: `app/inbox.py`, `app/routes/inbox.py`, `app/pipeline.py`, `app/cleanup.py`.

## Được sửa (chỉ những đường dẫn này)

- `services/api/app/inbox.py`, `services/api/app/routes/inbox.py`
- `services/api/app/pipeline.py`: chỉ khi test chứng minh cần, vì lý do hợp đồng mới
- `services/api/tests/inbox/**`, `services/api/tests/pipeline/**`, `services/api/tests/cleanup/**`
- `tasks/C3c.report.md`

## Giao diện phải tuân theo

- **`RequestSummary.items[]` và `RequestDetail.items[]`:** `quantity` và `line_value_vnd` đọc từ hàng `requests.items[]`. Hàng cũ thiếu thì `quantity` là 1 và `line_value_vnd` bằng `price_vnd`.
- **Endpoint 13:** tham số `order_code=`, đúng `api.md` mục 5 (ghi chú "Hộp yêu cầu (13)"):
  - chuẩn hóa như mã đơn (cắt khoảng trắng, chữ hoa), lọc đúng một đơn; rỗng thì coi như không truyền;
  - khi có `order_code=`, xếp **mới nhất trước** (không theo rủi ro), và trả **mọi** yêu cầu của đơn, kể cả yêu cầu chỉ có món nhóm (c);
  - `label=` và `status=` vẫn áp nếu truyền;
  - không có đơn khớp thì danh sách rỗng;
  - giới hạn 500 giữ nguyên.
- **Pipeline:** `sibling_closeup_keys` luôn rỗng, vì một đơn không còn hai dòng cùng sản phẩm. Không cần đổi logic; chỉ sửa test dựa trên hai dòng cùng sản phẩm.

## Tiêu chí nghiệm thu

Kiểm bằng test `moto`, chạy offline, mọi response kiểm theo `bundle.schema.json`:

- [ ] Hộp yêu cầu và trang kết luận trả `quantity` và `line_value_vnd` đúng, kể cả với hàng cũ thiếu hai trường này.
- [ ] `order_code=`: lọc đúng đơn, chuẩn hóa chữ thường và khoảng trắng; xếp mới nhất trước; có cả yêu cầu chỉ có món nhóm (c); kết hợp với `label=` đúng; rỗng thì trả như không lọc; mã không có thì danh sách rỗng; shop B không thấy yêu cầu của shop A dù cùng mã đơn.
- [ ] Các test pipeline dựa trên hai dòng cùng sản phẩm được sửa cho mô hình mới. Test `sibling_closeup_keys` khẳng định danh sách rỗng với đơn chỉ có dòng khác sản phẩm.
- [ ] `tests/inbox`, `tests/pipeline`, `tests/cleanup` xanh.

## Lệnh kiểm thử

```bash
cd services/api && uv sync && uv run pytest -q tests/inbox tests/pipeline tests/cleanup && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests
```

Test của C2f và C5b (`tests/capture`, `tests/e2e`, `tests/seed`) có thể còn đỏ; ghi vào báo cáo, không sửa.

## Cấm

- Gọi AWS thật; push.
- Sửa `contracts/`, `docs/`, `generated.py`, `products.py`, `orders.py`, `buyer_requests.py`, `capture_session.py`.
