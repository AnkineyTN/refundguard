# C2c · Gửi yêu cầu nhiều món và phiên chụp

- **Agent:** kiro (trượt review 2 lần thì chuyển `sonnet-dev`)
- **Làn:** API, chạy song song với C3a và C5 (tập file không giao nhau, xem "Được sửa")
- **Phụ thuộc:** C2a, C2b đã merge vào `main`. Không cần chờ A5: test dùng `AI_RUNTIME=fake`.
- **Ước lượng:** tối đa nửa ngày

## Mục tiêu

Viết phía người mua, từ lúc gửi form tới lúc chụp xong nhịp cuối: endpoint **20, 21, 24, 25, 26** trong `docs/contracts/api.md`. Một yêu cầu có 1–10 món, chung một phiên chụp 3–15 nhịp. Chuyển thiết bị (22, 23 và lỗi `session_moved`) tách sang C2d. Thẻ này cũng viết bản `lambda` của `AiClient` và bản thật của lời gọi `PipelineFunction`, để bản deploy chạy được tới bước kiểm nhịp bằng mô hình thật. Phục vụ lát cắt đầu-cuối (tối 30/11) và mốc đủ P0 (12:00 ngày 01/12); B2 và B5 gọi tới phần này.

## Đọc trước

- `docs/plan.md` mục 3.2.2, 3.4, 3.4.1 và việc C2 ở mục 7.
- `docs/contracts/api.md`: mục 1–3; mục 6 (endpoint 20, 21, 24–26, "Gửi yêu cầu (20)", "Luồng chụp (21–26)"); mục 7.
- `docs/contracts/data.md`: bảng `orders`, `requests`, `capture_sessions`, `counters`, `audit_log`; mục 3 (S3).
- `docs/contracts/ai.md` mục 2 (phong bì, xử lý lỗi), 3 (phân loại), 4 (thử thách), 5 (kiểm tra nhịp).
- `docs/contracts/infra.md` mục 3 (biến môi trường, kể cả biến tùy chọn `COST_EST_*`).
- `docs/10-web-guide.md` mục 2 (CR-1 tới CR-8).
- `AGENTS.md` quy tắc 3, 4, 7, 9.
- Mã có sẵn trong `services/api/app/`: `session.py`, `signing_key.py` (C2a); `orders.py`, `products.py`, `lookup_guard.py`, `routes/buyer.py` (C2b). Model sinh sẵn trong `app/schemas/generated.py` (chỉ đọc).

## Được sửa (chỉ những đường dẫn này)

File mới của thẻ:

- `services/api/app/routes/capture.py`: endpoint 20, 21, 24, 25, 26
- `services/api/app/buyer_requests.py`: gửi yêu cầu (20)
- `services/api/app/capture_session.py`: đọc phiên theo cookie `tk_buyer`, phát nhịp, URL tải ảnh, báo xong nhịp
- `services/api/app/ai_client.py`: interface `AiClient`, bản `fake`, bản `lambda`, hàm chọn theo `AI_RUNTIME`
- `services/api/app/pipeline_trigger.py`: interface gọi `PipelineFunction`, bản ghi lại lời gọi (test), bản `lambda`
- `services/api/app/cost.py`: bộ đếm `cost#<ngày>` và trạng thái trần
- `services/api/app/audit.py`: ghi một dòng `audit_log`
- `services/api/tests/capture/**` (có `__init__.py` và `conftest.py` riêng)
- `tasks/C2c.report.md`

File dùng chung, sửa có giới hạn:

- `services/api/app/routes/__init__.py`: chỉ thêm `capture` vào dòng import và vào tuple đăng ký.
- `services/api/app/errors.py`: chỉ **thêm** hàm lỗi mới ở cuối file (`item_not_in_order`, `request_exists`, `beat_not_ready`, `session_complete`, `invalid_state`, `session_expired`, `beat_closed`, `frame_too_large`, `frames_missing`, `ai_unavailable`, `daily_cap_reached`). Không sửa hàm có sẵn.
- `services/api/app/config.py`: chỉ **thêm** trường mới ở cuối `Settings` và cuối `from_env` (`COST_EST_CHECK_BEAT_MICROS`, `COST_EST_ASSESS_STRONG_MICROS`, `COST_EST_ASSESS_FAST_MICROS` với mặc định ở `infra.md` mục 3; `AI_INVOKE_TIMEOUT_S` nếu cần).

Chỉ đọc: mọi file khác trong `services/api/`, kể cả `tests/conftest.py`, `db.py`, `tables.py`, `session.py`, `lookup_guard.py`, `orders.py`, `products.py`, `routes/buyer.py`, `pyproject.toml`, `uv.lock`. Cần sửa một file chỉ đọc thì dừng lại và ghi lý do vào báo cáo; không thêm phụ thuộc mới.

## Giao diện phải tuân theo

- **Endpoint 20, 21, 24, 25, 26** đúng `api.md` mục 6. Endpoint 22, 23 thuộc C2d, endpoint 27 thuộc C4. Thẻ này không bao giờ trả `409 session_moved`; đọc phiên chỉ kiểm chữ ký, hạn của cookie và `request_id`, gom vào **một** hàm `load_session(request) -> ...` trong `capture_session.py` để C2d thêm phần kiểm `dev` ở đúng một chỗ.
- **Gửi yêu cầu (20)**, làm đủ các bước ở mục "Gửi yêu cầu (20)":
  - Bước 1: giữ chỗ trong khóa tra mã theo IP bằng hàm giữ chỗ và trả chỗ của `app/lookup_guard.py`, trước khi đọc `orders`; mã đúng thì trả chỗ.
  - Kiểm `items`: `item_id` lặp lại trả `400 validation_failed`; `item_id` không phải một dòng của đơn trả `422 item_not_in_order`; dòng đã có yêu cầu trả `409 request_exists`. Không lỗi nào trong 3 lỗi này gọi hàm AI.
  - Chạm trần cứng thì trả `503 daily_cap_reached` mà không gọi hàm AI.
  - Gọi `classify` **một** lần cho mọi món, với `item_label` theo đúng cách đặt tên ở `api.md`.
  - Mọi món nhóm (c) thì không có `capture_sessions`, yêu cầu `ready`, mọi món `not_photo_verified`.
  - Ước tính chi phí rồi chốt `assess_tier` theo `COST_EST_*` và `DAILY_COST_SOFT_USD`.
  - Một `TransactWriteItems`: **một** Update khóa mọi dòng trên item `orders` (`active_requests.#i0`, ...), Put `requests` với `attribute_not_exists(request_id)`, Put `capture_sessions` khi có món nhóm (a) hoặc (b).
  - Hàng `requests` có `status`, `items[].item_id`, `items[].label` đúng `data.md`, vì danh sách đơn (12) đọc các thuộc tính này.
  - Cấp cookie `tk_buyer` bằng bộ ký của C2a, có `dev` ngẫu nhiên.
- **`AiClient`** (`ai_client.py`):
  - Interface có đủ **3** hàm `classify`, `check_beat`, `assess`, nhận và trả đúng phong bì ở `ai.md` mục 2. C3b sẽ dùng `assess` mà không phải sửa interface.
  - `FakeAiClient`: nội dung dựng từ `contracts/examples/valid/`, đếm lời gọi theo từng hàm, giả lập được lỗi và timeout.
  - `LambdaAiClient`: `lambda:Invoke` đồng bộ (`RequestResponse`) tới `AI_FUNCTION_NAME`. Lỗi gọi, timeout hay `FunctionError` thì ném `AiUnavailable`. Test bằng `botocore.stub.Stubber`.
  - `get_ai_client(settings)`: `fake` → `FakeAiClient`; `lambda` → `LambdaAiClient`; `agentcore` → `ConfigError("agentcore AiClient arrives with C3b")`. C3b thay dòng này.
- **`pipeline_trigger.py`:** interface `PipelineTrigger.start(shop_id, request_id)`; `RecordingPipelineTrigger` cho test; `LambdaPipelineTrigger` gọi `PIPELINE_FUNCTION_NAME` với `InvocationType=Event` và payload `{"shop_id", "request_id"}` (`api.md` mục 7). Stage `local` dùng bản ghi lại; stage đã deploy mà thiếu tên hàm thì `ConfigError`. Test bằng `Stubber`.
- **Phiên chụp:**
  - lộ từng nhịp theo đúng thứ tự trong `Challenge`, chỉ khi `camera_ready: true`;
  - `BeatView` có `role`, `product_names` và `item_labels`; món của nhịp đổi góc không lộ qua bất kỳ response nào trước khi nhịp đó được phát;
  - hạn nhịp 20 giây theo đồng hồ server; URL PUT hết hạn ở hạn nhịp cộng 5 giây; lần thử 2 dùng biến thể 2;
  - báo xong nhịp: `HeadObject` kiểm 3 khung (tồn tại, ≤ 1,5 MB, `image/jpeg`);
  - mọi cập nhật phiên ghi có điều kiện `rev = :rev`.
- **Kiểm nhịp (26):** gọi `check_beat` với `items` và `compare_frame_key` đúng `ai.md` mục 5. Hàm AI lỗi thì trả `unclear` và không tính lần thử. Xong nhịp cuối thì yêu cầu chuyển `assessing`, phiên chuyển `complete`, rồi gọi `PipelineTrigger.start`.
- **Chi phí** (`cost.py`):
  - `add_usage(llm_usage)` cộng vào `cost#<ngày UTC>` bằng `ADD` nguyên tử. Gọi cho mọi lần `classify` và `check_beat`, kể cả lần lỗi có `llm_usage`.
  - `today_micros()` và trạng thái trần dùng `DAILY_COST_SOFT_USD`, `DAILY_COST_HARD_USD`.
  - C3b và C4 sẽ dùng lại các hàm này.
- **Nhật ký** (`audit.py`): `record(shop_id, request_id, actor, action, detail_vi)` theo `data.md` `audit_log`. Ghi `request_created`, `request_classified`, `capture_started`, `beat_completed`, `capture_completed`. `detail_vi` không chứa họ tên, email hay số điện thoại.
- **P1 chưa bật:** server không bao giờ trả `beat_role: extra`, `capture_session_status` `assessing`/`extra_pending` hay `request_status: awaiting_extra`. Phiên đi thẳng từ `open` sang `complete`.

## Tiêu chí nghiệm thu

Kiểm bằng test `moto` (DynamoDB, S3) và `AI_RUNTIME=fake`, chạy offline:

- [ ] Gửi yêu cầu 1 món, 4 món và 10 món: đúng số nhịp (3, 6, 14), đúng `capture_required`, hàng `requests` và `capture_sessions` đúng `data.md`, response hợp lệ theo `bundle.schema.json` (kiểm bằng `jsonschema`).
- [ ] `item_id` lặp lại trả `400`; `item_id` không thuộc đơn trả `422 item_not_in_order`; dòng đã có yêu cầu trả `409 request_exists`. Trong cả 3 trường hợp, `FakeAiClient` đếm 0 lời gọi.
- [ ] Cùng mã đơn gửi được yêu cầu thứ hai cho các dòng còn lại. Hai yêu cầu đồng thời có chung một dòng: đúng một yêu cầu thành công. Hai yêu cầu không chung dòng: cả hai thành công.
- [ ] Đơn có 2 dòng cùng sản phẩm gửi được 2 yêu cầu riêng (mỗi lần một dòng), hoặc một yêu cầu gồm cả hai dòng; `BeatView.item_labels` của 2 dòng đó khác nhau.
- [ ] Mọi món nhóm (c): không có `capture_sessions`, yêu cầu `ready`, mọi món `not_photo_verified`.
- [ ] Trần chi phí:
  - chi phí ngày đã chạm trần cứng: `503 daily_cap_reached`, `FakeAiClient` đếm 0 lời gọi;
  - ước tính vượt trần mềm: `assess_tier: fast`;
  - còn đủ ngân sách: `assess_tier: strong`.
- [ ] Xin URL sau hạn cộng 5 giây trả `beat_closed`; báo xong sau hạn cộng 5 giây cho `outcome: late` và không gọi `check_beat`.
- [ ] Không lấy được URL tải ảnh của nhịp chưa phát (`beat_not_ready`).
- [ ] Món của nhịp đổi góc không lộ trước khi nhịp đó được phát: test duyệt mọi response của phiên.
- [ ] `check_beat` lỗi cho `unclear`, không tính lần thử; lần gọi (24) sau phát lại đúng lần thử đó với hạn giờ mới.
- [ ] Xong nhịp cuối: yêu cầu `assessing`, phiên `complete`, `RecordingPipelineTrigger` ghi đúng một lời gọi với `{"shop_id", "request_id"}`.
- [ ] Chi phí của `classify` và `check_beat` (kể cả lần lỗi) có trong `cost#<ngày>`.
- [ ] Phiên quá 30 phút trả `410 session_expired`.
- [ ] `LambdaAiClient` và `LambdaPipelineTrigger` có test với `Stubber`: đúng tên hàm, đúng `InvocationType`, lỗi gọi thành `AiUnavailable`.
- [ ] Log không có họ tên, email, số điện thoại, lời khiếu nại hay token.

## Lệnh kiểm thử

```bash
cd services/api && uv sync && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests
```

## Cấm

- Gọi AWS hay Anthropic thật; chạy `aws` hay `sam`.
- Viết endpoint 22, 23 và lỗi `session_moved` (C2d); endpoint 13–17 (C3a, C4); `PipelineFunction` (`app/pipeline.py`) hay bản `agentcore` của `AiClient` (C3b); endpoint 27 và giới hạn tần suất (C4).
- Sửa `contracts/`, `docs/`, `services/ai/`, `services/api/app/schemas/generated.py`, hoặc file chỉ đọc ở trên.
