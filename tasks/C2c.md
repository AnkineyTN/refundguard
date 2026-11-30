# C2c · Gửi yêu cầu nhiều món và phiên chụp

- **Agent:** sonnet-dev
- **Làn:** API (nối tiếp: chỉ chạy khi C2a và C2b đã merge)
- **Phụ thuộc:** C2a (cookie, khóa ký), C2b (đơn, sản phẩm, tra mã đơn, khóa tạm theo IP), hợp đồng "một yêu cầu nhiều món". Không cần chờ A2: hàm AI dùng `AI_RUNTIME=fake`.
- **Ước lượng:** tối đa nửa ngày

## Mục tiêu

Viết phía người mua, từ lúc gửi form tới lúc chụp xong nhịp cuối: endpoint 20–26 trong `docs/contracts/api.md`. Một yêu cầu có 1–10 món, chung một phiên chụp 3–15 nhịp. Thẻ phục vụ mốc đủ P0 (12:00 ngày 01/12) và là phần API mà B2, B5 gọi tới.

## Đọc trước

- `docs/plan.md` mục 3.2.2, 3.4, 3.4.1 và việc C2 ở mục 7.
- `docs/contracts/api.md`: mục 1–3; mục 6 (endpoint 20–26, "Gửi yêu cầu (20)", "Luồng chụp (21–26)"); mục 7.
- `docs/contracts/data.md`: các bảng `orders`, `requests`, `capture_sessions`, `handoffs`, `counters`, `audit_log`; mục 3 (S3).
- `docs/contracts/ai.md` mục 2 (phong bì, xử lý lỗi), 4 (thử thách) và 5 (kiểm tra nhịp).
- `docs/contracts/infra.md` mục 3 (biến môi trường, kể cả các biến tùy chọn).
- `AGENTS.md` quy tắc 4, 7, 9.
- Mã có sẵn trong `services/api/app/` của C2a và C2b. Model sinh sẵn trong `app/schemas/generated.py` (chỉ đọc).

## Được sửa (chỉ những đường dẫn này)

- `services/api/**`, trừ `services/api/app/schemas/generated.py`
- `tasks/C2c.report.md`

## Giao diện phải tuân theo

- **Endpoint 20–26** đúng `api.md` mục 6. Endpoint 27 ("Xóa ngay") thuộc C4.
- **Gửi yêu cầu (20)**, làm đủ 8 bước ở mục "Gửi yêu cầu (20)":
  - kiểm `items`: lặp `product_id`, món không thuộc đơn, món đã có yêu cầu;
  - chạm trần cứng thì trả `503 daily_cap_reached` mà không gọi hàm AI;
  - gọi `classify` một lần cho mọi món;
  - mọi món nhóm (c) thì không mở camera;
  - ước tính chi phí rồi chốt `assess_tier`, dùng các biến `COST_EST_*` (mặc định trong `app/config.py`);
  - một `TransactWriteItems`: **một** Update khóa mọi món trên item `orders`, Put `requests`, Put `capture_sessions`;
  - cấp cookie `tk_buyer` bằng bộ ký của C2a.
- **Hàm AI:** viết interface `AiClient` với `classify(...)` và `check_beat(...)`, nhận và trả đúng phong bì ở `ai.md` mục 2. Thẻ này chỉ viết bản `fake`: trả nội dung dựng từ `contracts/examples/valid/`, và giả lập lỗi khi test cần. C3 viết bản `lambda` và `agentcore`.
- **Phiên chụp:**
  - lộ từng nhịp theo đúng thứ tự trong `Challenge`, chỉ khi `camera_ready: true`;
  - `BeatView` có `role` và `product_names`; món của nhịp đổi góc không lộ qua bất kỳ response nào trước khi nhịp đó được phát;
  - hạn nhịp 20 giây theo đồng hồ server; URL PUT hết hạn ở hạn nhịp cộng 5 giây; lần thử 2 dùng biến thể 2;
  - `HeadObject` kiểm 3 khung khi báo xong nhịp;
  - mọi cập nhật phiên ghi có điều kiện `rev = :rev`.
- **Kiểm nhịp (26):** gọi `check_beat` với `items` và `compare_frame_key` đúng `ai.md` mục 5. Hàm AI lỗi thì trả `unclear`, không tính lần thử. Xong nhịp cuối thì yêu cầu chuyển `assessing` và gọi `PipelineFunction` qua một interface (C3 viết bản thật; test dùng bản giả ghi lại lời gọi).
- **Chi phí:** cộng `llm_usage` của `classify` và `check_beat`, kể cả lần lỗi, vào `cost#<ngày>` bằng `ADD` nguyên tử.
- **Chuyển thiết bị (22, 23):** token 32 byte, hạn 10 phút, dùng một lần; đổi token thì cookie cũ nhận `409 session_moved`.

## Tiêu chí nghiệm thu

Kiểm bằng test `moto` (DynamoDB, S3) và `AI_RUNTIME=fake`, chạy offline:

- [ ] Gửi yêu cầu 1 món, 4 món và 10 món: đúng số nhịp, đúng `capture_required`, bảng `requests` và `capture_sessions` đúng `data.md`, response hợp lệ theo `bundle.schema.json` (kiểm bằng `jsonschema`).
- [ ] `product_id` lặp lại trả `400 validation_failed`; món không thuộc đơn trả `422 product_not_in_order`; món đã có yêu cầu trả `409 request_exists`. Không lỗi nào trong 3 lỗi này làm gọi hàm AI.
- [ ] Cùng mã đơn gửi được yêu cầu thứ hai cho các món còn lại. Hai yêu cầu đồng thời có chung một món: đúng một yêu cầu thành công. Hai yêu cầu không chung món: cả hai thành công.
- [ ] Mọi món nhóm (c): không có `capture_sessions`, yêu cầu `ready`, mọi món `not_photo_verified`.
- [ ] Trần chi phí:
  - chi phí ngày đã chạm trần cứng: `503 daily_cap_reached`, hàm AI không được gọi;
  - ước tính vượt trần mềm: `assess_tier: fast`;
  - còn đủ ngân sách: `assess_tier: strong`.
- [ ] Khung hình gửi sau hạn bị từ chối: xin URL sau hạn cộng 5 giây thì trả `beat_closed`; báo xong sau hạn cộng 5 giây thì `outcome: late`. Hai ý này chuyển từ A2.
- [ ] Không lấy được nhịp kế tiếp khi nhịp trước chưa xong (`beat_not_ready`). Ý này chuyển từ A2.
- [ ] Món của nhịp đổi góc không lộ trước khi nhịp đó được phát: test duyệt mọi response của phiên.
- [ ] Phiên quá 30 phút trả `session_expired`. Token chuyển thiết bị dùng lần hai trả `handoff_invalid`.
- [ ] Log không có họ tên, số điện thoại hay token.

## Lệnh kiểm thử

```bash
cd services/api && uv sync && uv run pytest -q && uv run ruff check . && uv run mypy app
```

## Cấm

- Gọi AWS hay Anthropic thật; chạy `aws` hay `sam`.
- Viết các endpoint người bán 13–17, `PipelineFunction` hay bản `lambda`/`agentcore` của `AiClient` (C3); endpoint 27 và giới hạn tần suất (C4).
- Sửa `contracts/`, `docs/`, `services/ai/`, `services/api/app/schemas/generated.py`.

## Hợp đồng T02 (CR-1 tới CR-8, `docs/10-web-guide.md` mục 2)

Thẻ này viết trước T02. Khi chữ trong thẻ và hợp đồng lệch nhau, theo hợp đồng. Những chỗ đổi liên quan tới thẻ:

- `BuyerRequestCreate`: `buyer_email` thay cho `buyer_phone`; `items[]` là `{item_id, complaint_text}`, không trùng `item_id`; lỗi `422 item_not_in_order` thay cho `product_not_in_order`. Bảng `requests` lưu `buyer_email`.
- Khóa theo `item_id`: `active_requests.#i0`, ... (`data.md`, bảng `orders`). Hai dòng cùng sản phẩm khóa riêng.
- `ClassifyInput.items[]` gửi `item_id`, `product_name`, `item_label` và lời khiếu nại. `item_label` là tên sản phẩm, cộng " (món k/m)" khi đơn có m dòng cùng sản phẩm (`api.md`, bước gửi yêu cầu).
- `Challenge` và `BeatCheckInput` theo `item_ids`/`item_id`; `BeatCheckInput.items[]` có `item_label`.
- `BeatView` thêm `item_labels` (cùng cách đặt tên), cạnh `product_names`.
- P1: `beat_role: extra`, `capture_session_status` `assessing`/`extra_pending` và `request_status: awaiting_extra` đã có trong hợp đồng, nhưng server **không bao giờ trả** các giá trị này trong thẻ này. Phiên đi thẳng từ `open` sang `complete`.
- Thêm tiêu chí: đơn có 2 dòng cùng sản phẩm gửi được 2 yêu cầu riêng (mỗi lần một dòng), hoặc một yêu cầu gồm cả hai dòng; `BeatView.item_labels` của 2 dòng đó khác nhau.

## Ghi chú từ review C2b

- Bước 1 của "Gửi yêu cầu (20)" kiểm khóa tra mã theo IP: dùng lại hàm giữ chỗ và trả chỗ của `app/lookup_guard.py` (C2b), không viết bộ đếm riêng. Giữ chỗ trước khi đọc `orders`; mã đúng thì trả chỗ.
- Hàng `requests` phải có `status`, `items[].item_id` và `items[].label` đúng `data.md`: danh sách đơn (12) đọc các thuộc tính này để dựng `active_requests`.
- Test "lỗi không gọi hàm AI" phải kiểm trên bản `fake` của `AiClient` (đếm lời gọi), để test còn bắt được lỗi khi có mã gọi hàm AI.
