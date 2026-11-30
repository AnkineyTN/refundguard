# C2f · Gửi yêu cầu theo sản phẩm có số lượng

- **Agent:** kiro (trượt review 2 lần thì chuyển `sonnet-dev`)
- **Làn:** API, trên nhánh tích hợp `feat/T03-integration`, sau C2e; song song với C3c và C5b
- **Phụ thuộc:** T03, C2e
- **Ước lượng:** 1–2 giờ

## Mục tiêu

Phía người mua của mô hình mới: mỗi dòng là một sản phẩm kèm số lượng, người mua chụp một chiếc, yêu cầu ghi số lượng và giá trị dòng, và đơn được đánh dấu `has_requests`.

## Đọc trước

- `tasks/T03.md`, `docs/11-ui-changes.md` mục 1 và 4.
- `docs/contracts/api.md` mục 6 ("Gửi yêu cầu (20)", "Luồng chụp (21–26)").
- `docs/contracts/data.md` bảng `orders` (`has_requests`), `requests` (`items[].quantity`, `line_value_vnd`).
- Mã có sẵn: `app/buyer_requests.py`, `app/capture_session.py`, `app/orders.py` (C2e, chỉ đọc).

## Được sửa (chỉ những đường dẫn này)

- `services/api/app/buyer_requests.py`
- `services/api/app/capture_session.py`: chỉ chỗ dựng `item_labels`/`item_label`, nếu có
- `services/api/tests/capture/**`, `services/api/tests/handoff/**`, `services/api/tests/e2e/**`
- `tasks/C2f.report.md`

## Giao diện phải tuân theo

- **`item_label` = `product_name`.** Bỏ hoàn toàn quy tắc hậu tố "(món k/m)" ở mọi chỗ dựng nhãn (gửi `classify`, `Challenge`, `BeatView.item_labels`, `BeatCheckInput.items[]`).
- **Hàng `requests.items[]`:** chép `quantity` (thiếu ở hàng đơn cũ thì 1) và `line_value_vnd` = `price_vnd` × `quantity` của dòng lúc gửi.
- **Update khóa dòng trên `orders`** trong `TransactWriteItems` tạo yêu cầu: đặt thêm `has_requests = :true`. Yêu cầu toàn nhóm (c) cũng đặt cờ này.
- Response 20 và các response phiên chụp hợp lệ theo `bundle.schema.json` mới.

## Tiêu chí nghiệm thu

Kiểm bằng test `moto` và `AI_RUNTIME=fake`, chạy offline:

- [ ] Đơn có dòng "Bánh x3": gửi yêu cầu cho dòng đó cho đúng 3 nhịp (1 dòng nhóm a hoặc b). Hàng `requests` có `quantity: 3` và `line_value_vnd` đúng.
- [ ] `item_labels` của mọi `BeatView` và mọi `item_label` gửi tới `FakeAiClient` (`classify`, `check_beat`) đều bằng đúng tên sản phẩm, không có "(món".
- [ ] Sau khi gửi, `orders.has_requests` là `true`. Gửi thất bại (`409`, `422`, `503`, AI lỗi) thì cờ không đổi.
- [ ] Các test cũ dựa trên đơn có hai dòng cùng sản phẩm được sửa cho mô hình mới (một dòng có số lượng). Báo cáo liệt kê từng test đã đổi.
- [ ] Test đi hết luồng (`tests/e2e`) qua với một dòng số lượng 3.
- [ ] Toàn bộ `tests/capture`, `tests/handoff`, `tests/e2e` xanh.

## Lệnh kiểm thử

```bash
cd services/api && uv sync && uv run pytest -q tests/capture tests/handoff tests/e2e && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests
```

Test của C3c và C5b (`tests/inbox`, `tests/pipeline`, `tests/cleanup`, `tests/seed`) có thể còn đỏ; ghi vào báo cáo, không sửa.

## Cấm

- Gọi AWS thật; push.
- Sửa `contracts/`, `docs/`, `generated.py`, `products.py`, `orders.py`, `routes/catalog.py`, `inbox.py`, `pipeline.py`.
