# C2c · Báo cáo

Nhánh: `feat/C2c-kiro`.

## Đã làm gì

- Endpoint 20, 21, 24, 25, 26 (`app/routes/capture.py`). Gửi yêu cầu (`app/buyer_requests.py`) làm đủ các bước của `api.md`: giữ chỗ khóa IP trước khi đọc đơn, kiểm `items` (400, 422, 409), trần cứng, một lần `classify`, nhánh toàn nhóm (c), ước tính chi phí và chốt `assess_tier`, một `TransactWriteItems` (một Update khóa mọi dòng, Put `requests`, Put `capture_sessions`), cookie `tk_buyer`.
- Phiên chụp (`app/capture_session.py`): `load_session(request)` là chỗ duy nhất đọc cookie và phiên (C2d thêm kiểm `dev` ở đó). Phát từng nhịp khi `camera_ready`, hạn 20 giây, URL PUT hết hạn ở hạn nhịp + 5 giây, lần thử 2 dùng biến thể 2, `HeadObject` kiểm 3 khung, mọi ghi phiên có điều kiện `rev`. Quá hạn + 5 giây ghi `late` và không gọi mô hình. `check_beat` lỗi thì `unclear`, không tính lần thử, (24) kế tiếp phát lại đúng lần thử đó.
- Xong nhịp cuối: một `TransactWriteItems` đặt phiên `complete` và yêu cầu `assessing` (kèm `capture`, điều kiện `status = capturing`), rồi `PipelineTrigger.start`. P1 không bật: không trả `extra`, `assessing`/`extra_pending` của phiên, `awaiting_extra`.
- `app/ai_client.py`: interface 3 hàm, `FakeAiClient` (dựng từ `contracts/examples/valid/`, đếm lời gọi, giả lập lỗi), `LambdaAiClient` (`RequestResponse`, không gọi lại), `get_ai_client`. `app/pipeline_trigger.py`: `RecordingPipelineTrigger`, `LambdaPipelineTrigger` (`Event`). `app/cost.py`, `app/audit.py` theo thẻ.

## File đã sửa

- Mới: `services/api/app/{ai_client,audit,buyer_requests,capture_session,cost,pipeline_trigger}.py`, `services/api/app/routes/capture.py`, `services/api/tests/capture/**`, `tasks/C2c.report.md`.
- Sửa có giới hạn: `services/api/app/routes/__init__.py` (thêm `capture`), `services/api/app/errors.py` (thêm 11 hàm lỗi ở cuối), `services/api/app/config.py` (thêm 4 trường ở cuối `Settings`/`from_env`, và 4 tên vào `ENV_VARS` để `conftest` xóa chúng giữa các test).

## Lệnh kiểm thử

`cd services/api && uv sync && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests`

- `uv run pytest -q`: `1058 passed in 846.54s` (riêng `tests/capture`: 145 test, đều đạt)
- `uv run ruff check .`: `All checks passed!`
- `uv run ruff format --check .`: `78 files already formatted`
- `uv run mypy app tests`: `Success: no issues found in 79 source files`

Test hai yêu cầu đồng thời chung một dòng từng chập chờn: moto hoàn tác một giao dịch hỏng bằng cách khôi phục bản sao toàn bộ bảng chụp trước giao dịch, nên hai `TransactWriteItems` chạy cùng lúc trong moto có thể xóa mất bản ghi của bên thắng. DynamoDB thật không như vậy. Test nay dùng một barrier (hai luồng đều đã đọc đơn là còn trống trước khi ghi) và một khóa quanh lời gọi `transact_write_items`; chạy lặp nhiều lần đều đạt.

## Tiêu chí nghiệm thu

- [x] Gửi yêu cầu 1, 4, 10 món: 3, 6, 14 nhịp; hàng `requests`, `capture_sessions`, response (`test_submit.py`).
- [x] `item_id` lặp (400), không thuộc đơn (422), đã có yêu cầu (409): `FakeAiClient` đếm 0 lời gọi.
- [x] Yêu cầu thứ hai cho các dòng còn lại; hai yêu cầu chung dòng đồng thời: đúng một thành công (có test luồng thật và test chèn đối thủ giữa lúc đọc và lúc ghi); không chung dòng: cả hai thành công.
- [x] Hai dòng cùng sản phẩm: gửi riêng hoặc chung; `item_labels` của hai dòng khác nhau.
- [x] Mọi món nhóm (c): không có `capture_sessions`, `ready`, `not_photo_verified`.
- [x] Trần chi phí: cứng trả 503 và 0 lời gọi; ước tính vượt trần mềm thì `fast`; đủ ngân sách thì `strong`.
- [x] URL sau hạn + 5 giây: `beat_closed`; báo xong sau hạn + 5 giây: `late`, không gọi `check_beat`.
- [x] URL của nhịp chưa phát: `beat_not_ready`.
- [x] Món của nhịp đổi góc không lộ trước nhịp đó (test duyệt mọi response).
- [x] `check_beat` lỗi cho `unclear`, không tính lần thử, (24) phát lại lần thử đó với hạn mới.
- [x] Xong nhịp cuối: `assessing`, phiên `complete`, `RecordingPipelineTrigger` ghi đúng một lời gọi `{"shop_id", "request_id"}`.
- [x] Chi phí của `classify` và `check_beat` (kể cả lần lỗi có `llm_usage`) có trong `cost#<ngày>`.
- [x] Phiên quá 30 phút: `410 session_expired`.
- [x] `LambdaAiClient`, `LambdaPipelineTrigger` có test `Stubber`: tên hàm, `InvocationType`, lỗi thành `AiUnavailable` hoặc `PipelineStartError`.
- [x] Log không có họ tên, email, lời khiếu nại, token (test ở mức INFO; xem mục dưới về botocore DEBUG).

## Cần điều phối quyết định

1. **Cookie khi mọi món nhóm (c).** Không đặt `tk_buyer`, vì không có phiên để gắn. `api.md` bảng 6 ghi "đặt cookie" cho endpoint 20 nói chung. Nếu web cần cookie ở nhánh này thì đó là một dòng trong `buyer_requests.submit`.
2. **Cookie hết hạn đọc thành 410.** `session.read` trả 401 khi `exp` đã qua, nên `load_session` đọc chữ ký với `now_s=0` rồi tự so `exp`: cookie thật mà quá hạn trả `410 session_expired` (đúng tiêu chí), không phải 401. Phiên đang `open` mà hết hạn được đặt `expired` và yêu cầu `capture_expired` (cố gắng hết sức, không chặn câu trả lời), kèm dòng `capture_expired` trong nhật ký. Hợp đồng chưa nói ai làm việc này; C4 có thể thay bằng một lượt quét.
3. **Thuộc tính ngoài `data.md`.** `capture_sessions` thêm `units` (tên món, `item_label`, nhóm, vị trí hỏng của các món cần chụp), `created_at` và `started` (đã ghi `capture_started` hay chưa). `beats[i].attempts[]` của phiên lưu mỗi lần thử với những gì pipeline cần: `attempt`, `params`, `instruction_vi`, `outcome`, `hint_vi`, `frame_keys`, `best_frame_index`, `check` (cả `BeatCheckResult`), `capture_meta`, `issued_at`, `deadline_at`, `completed_at`. C3b đọc các trường này từ `capture_sessions`. `requests.capture` (khi xong nhịp cuối, và khi phiên hết hạn giữa chừng) có đúng dạng `CaptureBeatView` với `s3_key` thay `url`: mỗi nhịp `{index, role, template_id, item_ids, status, attempts}`, mỗi lần thử chỉ `{attempt, instruction_vi, outcome, hint_vi, frames: [{frame_index, s3_key}], issued_at, completed_at}`. `app/inbox.py` (C3a) đọc được dạng này. Nên bổ sung vào `data.md` trong PR hợp đồng kế tiếp.
4. **`capture_started`** ghi ở lần (24) đầu tiên (camera đã chạy, nhịp 1 được phát), không phải lúc gửi yêu cầu. `beat_completed` ghi mỗi khi một nhịp xong hẳn (đạt, hoặc trượt sau 2 lần), không ghi từng lần thử.
5. **Nhật ký không bao giờ trùng mili giây** trong một tiến trình (`audit._next_moment` đẩy giờ thêm 1 ms khi cần), vì `at_event` xếp theo `<at>#<ULID>` và hai dòng cùng mili giây sẽ xếp theo phần ngẫu nhiên của ULID.
6. **Lỗi mới dùng cho tình huống hợp đồng chưa nêu:** khung không phải `image/jpeg` trả `422 frames_missing`; (25) cho nhịp đã xong hoặc phiên đã `complete` trả `410 beat_closed`; (26) và (25) với `{index}` ngoài 1–25 trả `404 not_found`; (26) cho nhịp không phải nhịp đang chạy, sai `attempt`, hoặc phiên đã xong trả `409 invalid_state`; ghi thua `rev` cũng là `409 invalid_state`.
7. **Pipeline không khởi động được** (invoke lỗi, kể cả `ConfigError`): ghi log `pipeline_start_failed` (kiểu lỗi và `request_id`), chuyển yêu cầu từ `assessing` sang `needs_human` bằng Update có điều kiện `#s = :assessing`, ghi dòng nhật ký `assessment_failed`, và vẫn trả `done` cho người mua. Nếu yêu cầu đã sang trạng thái khác thì không ghi đè.
8. **Log của botocore ở DEBUG** in cả tham số (kể cả `Item` có họ tên và email). Code của thẻ không ghi log nội dung nào; cần giữ `botocore`, `boto3`, `urllib3` ở WARNING khi deploy (như A5 đã chốt cho `services/ai`).
9. `.env.example` (chỉ đọc) chưa liệt kê `COST_EST_*` và `AI_INVOKE_TIMEOUT_S`; `infra.md` đã ghi `COST_EST_*` là biến tùy chọn. `AI_INVOKE_TIMEOUT_S` (mặc định 25 giây) là biến mới của thẻ, chưa có trong `infra.md`.
10. `FakeAiClient` đọc `contracts/examples/valid/` từ cây mã nguồn, nên `AI_RUNTIME=fake` chỉ chạy được khi có thư mục `contracts/` (local, test), không chạy trong gói Lambda đã đóng.

## Vòng 1 (sửa theo review)

Đã `git merge main` (xung đột một dòng ở `routes/__init__.py`, giữ cả `capture` lẫn `inbox`).

- **`requests.capture` đọc được bằng `app/inbox.py`:** `_capture_summary` chỉ ghi các trường của `AttemptView` (với `s3_key` thay `url`); `params`, `frame_keys`, `check`, `capture_meta`, `best_frame_index`, `deadline_at` ở lại `capture_sessions.beats[].attempts[]`. Test: `test_the_request_keeps_the_capture_for_the_pipeline` (đã sửa), `test_the_stored_capture_has_the_shape_of_capture_beat_view` (đổi `s3_key` thành URL, kiểm `CaptureBeatView` và `capture_beat_view`, đủ 3 khung 0..2, kể cả nhịp có lần thử lại), `test_the_conclusion_page_reads_a_request_that_was_just_captured` (gọi `inbox.detail`, kết quả hợp lệ theo `request_detail`).
- **Pipeline không khởi động được:** yêu cầu sang `needs_human`, nhật ký `assessment_failed`, người mua vẫn nhận `done` (3 test: lỗi thường, `ConfigError`, yêu cầu đã sang trạng thái khác thì không ghi đè).
- **Yêu cầu đã mở lại:** `load_session` đọc `requests.status`; `reopened` thì trả `410 session_expired` ở mọi endpoint phiên và đặt phiên `expired` bằng ghi có điều kiện `rev` (2 test, gồm lần gọi (24) sau khi người bán mở lại).
- **`attempts_left`:** lần thử không được tính (AI lỗi) trả `attempts_left: 1` (hợp đồng chỉ cho 0 hoặc 1), nên lần thử 2 không còn trả `0` cùng `retry` (test `test_attempts_left_stays_when_the_second_try_is_not_counted`).
- **`capture_started` một lần:** cờ `started` lưu cùng phiên; lần (24) sau một `check_beat` lỗi không ghi lại (test đếm dòng nhật ký).
- **Test yếu:** `test_a_cookie_signed_for_another_request_finds_no_session` giờ ký cookie hợp lệ cho `request_id` không có phiên và cho `shop_id` khác hàng phiên, cả hai trả `401 unauthenticated`. `test_the_response_sets_the_buyer_cookie` giải mã cookie và kiểm `typ`, `shop_id`, `request_id`, `exp` (30 phút), `dev` khớp `device_nonce`.
- **Nên sửa (đã làm):** phiên hết hạn giữa chừng ghi `requests.capture` các nhịp đã chụp (test `test_a_capture_that_ran_out_keeps_the_beats_taken_so_far`); test chi phí so bằng `==` trên phần tăng thêm của ba lần `check_beat`.

Lệnh kiểm thử vòng 1: `ruff check .`: `All checks passed!`; `ruff format --check .`: sạch; `mypy app tests`: `Success: no issues found in 93 source files`; `pytest -q`: `1058 passed in 846.54s` (số của lần chạy đầu, xem mục "Kết quả" ở trên).

## Vòng 2 (sửa theo review)

Đã `git merge main` để lấy `data.md` mới.

- **Bản tóm tắt sau mỗi lần thử:** `_save` có thêm `record_capture`. Khi một lần thử vừa đóng (`complete_beat`, và nhánh `late` của `next_beat`), cùng `TransactWriteItems` có thêm một Update `requests`: `SET capture, updated_at`, điều kiện `status = capturing`. Nhánh AI lỗi (`pop`) không ghi.
- **Yêu cầu mở lại giữa phiên:** `_expire_session_only` ghi bản tóm tắt hiện có vào `requests.capture` cùng lúc đặt phiên `expired`, điều kiện `status = reopened`, không đổi `status`.
- **Test mới:** `test_the_summary_is_written_after_every_attempt_while_capturing` (3 khung `{frame_index, s3_key}`, `inbox.detail` hợp lệ), `test_a_late_attempt_is_in_the_summary_with_no_frames`, và kiểm `capture` được giữ trong `test_a_request_the_seller_reopened_cannot_be_finished`.
- **Sửa nhỏ:** test "không ghi đè" dùng `ready` thay cho `decided`.

Lệnh vòng 2: `ruff check .` sạch; `ruff format --check .` sạch; `mypy app tests`: `Success: no issues found in 93 source files`; `pytest -q`: `1182 passed, 1 skipped in 273.24s` (riêng `tests/capture`: 155 test, đều đạt).
