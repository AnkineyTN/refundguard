# C5b · Dữ liệu mẫu theo số lượng

- **Agent:** kiro (trượt review 2 lần thì chuyển `sonnet-dev`)
- **Làn:** Hạ tầng, trên nhánh tích hợp `feat/T03-integration`, sau C2e; song song với C2f và C3c
- **Phụ thuộc:** T03, C2e
- **Ước lượng:** 1 giờ

## Mục tiêu

Script nạp dữ liệu mẫu (C5) theo mô hình mới: đơn mẫu có số lượng, không có dòng trùng sản phẩm, yêu cầu mẫu có `quantity` và `line_value_vnd`.

## Đọc trước

- `tasks/T03.md`, `tasks/C5.md`, `infra/seed/README.md`.
- `docs/contracts/data.md` bảng `orders`, `requests`.
- Mã có sẵn: `services/api/scripts/seed_demo.py`, `app/orders.py` (C2e, chỉ đọc).

## Được sửa (chỉ những đường dẫn này)

- `services/api/scripts/seed_demo.py`
- `services/api/tests/seed/**`
- `infra/seed/requests.example.jsonl`, `infra/seed/README.md`
- `tasks/C5b.report.md`

## Giao diện phải tuân theo

- **Đơn mẫu:** mỗi đơn 1–3 sản phẩm **khác nhau**. Ít nhất 4 trong 20 đơn có một dòng `quantity` ≥ 2. Tạo qua hàm của `app/orders.py`.
- **Yêu cầu mẫu:** mỗi dòng có `quantity` và `line_value_vnd` đúng. Đơn được nạp yêu cầu mẫu có `has_requests: true`. `item_label` là tên sản phẩm.
- **`requests.example.jsonl`:** có ít nhất một yêu cầu cho dòng số lượng ≥ 2. Mã đơn trong `reply_drafts` khớp `order_code` của dòng; đây là điểm review C5 vòng 2 đã nêu.
- Chạy lại không nhân đôi (giữ như C5).

## Tiêu chí nghiệm thu

- [ ] Sau khi nạp: không đơn nào có hai dòng cùng sản phẩm; ít nhất 4 đơn mỗi shop có dòng số lượng ≥ 2; endpoint 12 trả `quantity` và `line_value_vnd` đúng.
- [ ] Yêu cầu mẫu hiện đúng `quantity` và `line_value_vnd` qua endpoint 13 và 14. Đơn của chúng có `has_requests: true`.
- [ ] `reply_drafts` của mọi dòng trong manifest mẫu chứa đúng mã đơn của dòng đó (có test).
- [ ] Mã hóa của `requests.example.jsonl` và `README.md` đạt (lệnh kiểm như ở C5).
- [ ] `tests/seed` xanh; chạy lại không tạo bản ghi mới.

## Lệnh kiểm thử

```bash
cd services/api && uv sync && uv run pytest -q tests/seed && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests
```

## Cấm

- Gọi AWS thật; chạy workflow; push.
- Sửa `services/api/app/`, `contracts/`, `docs/`, `.github/`.
