# Báo cáo C3b · Pipeline thẩm định và AiClient AgentCore

## Đã làm gì

- `app/pipeline.py`: `handler({"shop_id", "request_id"})`. Dựng `AssessInput` cho từng món nhóm (a) và (b) từ `capture_sessions` (nhịp toàn cảnh của nhóm, cận cảnh của món, đổi góc nếu là món được chọn, ảnh gốc, `sibling_closeup_keys`), gọi `assess` tối đa `ASSESS_CONCURRENCY` lời gọi cùng lúc, ghi `verdict`, `label`, `trust_score` của từng món bằng Update có điều kiện `#s = :assessing` (không ghi đè cả item).
- Xong hết thì ghi nhãn tệ nhất, điểm thấp nhất, `assessed_at`, `status: ready`. Có món lỗi hoặc quá thời gian thì `needs_human`, các món khác giữ kết luận. Yêu cầu không còn `assessing` (đã `ready`, `needs_human`, `reopened`) thì gọi lại không làm gì; mở lại giữa chừng thì dừng, không ghi đè.
- Hạng mô hình lấy từ `assess_tier` đã lưu; chi phí ngày vượt trần mềm lúc thẩm định thì hạ xuống `fast` (không bao giờ nâng `fast` lên `strong`). Chi phí mọi lần gọi, kể cả `error.llm_usage`, cộng bằng `cost.add_usage`. Ghi `assessment_ready` hoặc `assessment_failed` bằng `audit.record_best_effort`.
- `handler` không ném lỗi: lỗi bất ngờ thì chuyển `needs_human` (có điều kiện) và ghi `assessment_failed`.
- `app/agentcore_client.py`: `AgentCoreAiClient` (`InvokeAgentRuntime`, phong bì `ai.md` mục 2, mỗi lần gọi một `runtimeSessionId`). Lỗi gọi, status khác 200, payload không đọc được thì `AiUnavailable`. `get_ai_client` trả bản này khi `AI_RUNTIME=agentcore` (thiếu `AI_AGENT_RUNTIME_ARN` thì `ConfigError`).
- `inbox.py`: `_record_audit` bỏ, dùng `audit.record`. `config.py`: thêm `ASSESS_CONCURRENCY` (mặc định 3, tối thiểu 1).

## File đã sửa

- Mới: `services/api/app/pipeline.py`, `services/api/app/agentcore_client.py`, `services/api/tests/pipeline/` (`conftest.py`, `helpers.py`, `test_pipeline.py`, `test_agentcore_client.py`), `services/api/tests/e2e/` (`conftest.py`, `test_request_to_inbox.py`), `tasks/C3b.report.md`.
- Sửa: `services/api/app/ai_client.py` (nhánh `agentcore` của `get_ai_client`, và một dòng docstring đầu file), `services/api/app/inbox.py`, `services/api/app/config.py`.
- Ngoài mục "Được sửa": `services/api/tests/capture/test_ai_client.py`, đúng 1 dòng. Test cũ chờ `ConfigError("agentcore AiClient arrives with C3b")`; nay thông báo là `AI_AGENT_RUNTIME_ARN is required...`, nên đổi `match=` cho khớp. Không có cách giữ test cũ xanh mà vẫn làm đúng thẻ.

## Lệnh kiểm thử đã chạy

`cd services/api && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests`

- pytest: `1237 passed, 1 skipped in 823.09s`
- ruff check: `All checks passed!`; ruff format --check: `103 files already formatted`
- mypy: `Success: no issues found in 103 source files`

## Tiêu chí nghiệm thu

- [x] Pipeline với 1, 3 và 10 món: đúng số lời gọi `assess`, mỗi `AssessInput` hợp lệ theo `bundle.schema.json` (`ai_assess_request`) và đúng nhịp của món (overview của nhóm, closeup riêng, rotate đúng món được chọn), đúng `tier`; nhãn và điểm yêu cầu đúng luật (nhãn tệ nhất, điểm thấp nhất, món nhóm (c) giữ `not_photo_verified` và không có điểm).
- [x] Đơn có 2 dòng cùng sản phẩm: `sibling_closeup_keys` của mỗi dòng trỏ tới khung cận cảnh của dòng kia; tối đa 3; món nhóm (c) không được tính là sibling.
- [x] Không quá `ASSESS_CONCURRENCY` lời gọi cùng lúc (đo bằng bọc `FakeAiClient.assess`, với 1, 2 và mặc định 3: đỉnh đúng bằng giới hạn).
- [x] Món lỗi (`AiUnavailable`, `AiErrorResponse`, verdict của món khác) hoặc quá thời gian: `needs_human`, không treo, các món khác giữ kết luận; chi phí của lần lỗi vẫn được cộng (test đo cả `cost_usd_micros` và `llm_calls`).
- [x] Chi phí ngày vượt trần mềm lúc thẩm định: mọi lời gọi dùng `fast`.
- [x] Gọi lại pipeline cho yêu cầu `ready`, `needs_human` hay `reopened`: không gọi `assess`, hàng và bộ đếm không đổi.
- [x] Mở lại (16) giữa lúc thẩm định: pipeline dừng, `reopened` giữ nguyên, không món nào có kết luận, chi phí của lời gọi đã chạy vẫn được cộng.
- [x] Test đi hết luồng (`tests/e2e/`): (20) → (24–26) → `pipeline.handler` với payload của `RecordingPipelineTrigger` → (13) và (14); trang kết luận hợp lệ theo `request_detail`.
- [x] `AgentCoreAiClient` có test (Stubber và client giả); `get_ai_client` trả đúng bản theo `AI_RUNTIME`.
- [ ] Đo trung vị từ khung hình cuối tới kết luận: cần người đo sau khi deploy (xem dưới).

## Cần người đo sau khi deploy

- Trung vị thời gian từ khung hình cuối của nhịp cuối tới lúc `status: ready`, không quá 12 giây, trên 20 phiên 1 món.
- Thời gian tương tự với đơn 10 món (14 nhịp, 10 lời gọi `assess`, `ASSESS_CONCURRENCY=3` thì 4 lượt).
- Nếu vượt: thử `ASSESS_CONCURRENCY` cao hơn (giới hạn bởi 429 của Anthropic) hoặc hạng `fast`.

## Cần điều phối quyết định

1. `AI_INVOKE_TIMEOUT_S` (mặc định 25 giây, vừa trong 29 giây của API Gateway) cũng là `read_timeout` của client gọi `assess` trong `PipelineFunction`. Một lần `assess` Sonnet có thể lâu hơn. Template (C1b) nên đặt `AI_INVOKE_TIMEOUT_S` lớn hơn (ví dụ 120) riêng cho `PipelineFunction`. Tôi không sửa `infra/`.
2. `ASSESS_CONCURRENCY` chưa có trong `services/api/.env.example` (file đó ngoài mục "Được sửa"). Biến này đã có trong `infra.md` mục 3 phần tùy chọn, và test `test_env_example...` không đòi nó.
3. Khóa cache của `get_ai_client` dùng `AI_FUNCTION_NAME`, không dùng `AI_AGENT_RUNTIME_ARN`; đổi ARN giữa chừng trong một process sẽ không có hiệu lực. Trên Lambda, biến môi trường cố định suốt vòng đời container nên không ảnh hưởng.
4. Lời gọi `assess` còn chạy khi hết ngân sách thời gian của Lambda không được tính chi phí (không có đường nào để biết kết quả). Ngân sách chờ là thời gian còn lại của Lambda trừ 30 giây.
5. `InvokeAgentRuntime`: tôi dựa vào schema của botocore 1.44 (`agentRuntimeArn`, `runtimeSessionId`, `payload`, trả `response` dạng stream). Cần A5 xác nhận định dạng phản hồi thật của entrypoint (JSON thuần của `Verdict` hoặc `AiErrorResponse`) khi deploy AgentCore.

## Vòng 1 (sửa theo review)

### Đã sửa

- **Timeout `assess` của pipeline** (`pipeline.py`): thêm hằng `PIPELINE_AI_TIMEOUT_S = 150`; `_run` dựng client bằng `dataclasses.replace(settings, ai_invoke_timeout_s=max(settings.ai_invoke_timeout_s, PIPELINE_AI_TIMEOUT_S))`. Khóa cache của `get_ai_client` có timeout nên pipeline có client riêng, client của API vẫn 25 giây. 150 giây nằm trong timeout 900 giây của `PipelineFunction` và ngân sách 840 giây. Mục 1 của "Cần điều phối quyết định" ở trên được thay bằng cách sửa này, template không cần đặt `AI_INVOKE_TIMEOUT_S` riêng.
- **Test timeout** (`tests/pipeline/test_pipeline.py::test_the_pipeline_waits_longer_for_assess_than_the_api_does`): client pipeline dùng có `read_timeout` ≥ 150 và lớn hơn 45 giây của `assess` hạng strong (`llm.md` mục 3); client của API giữ 25.
- **Test đi hết luồng qua endpoint 25** (`tests/e2e/test_request_to_inbox.py`): mỗi nhịp gọi `upload-urls` (25), lấy key từ URL ký sẵn, ghi khung hình lên đúng các key đó rồi mới gọi (26). Thêm assert: mọi key trong `frame_keys` và `sibling_closeup_keys` của các `AssessInput` mà `FakeAiClient` nhận đều thuộc tập key mà (25) đã phát.
- **Khóa cache** (`ai_client.py`): thêm `ai_agent_runtime_arn` (mục 3 ở trên không còn đúng). Với `AI_RUNTIME=fake`, timeout không nằm trong khóa, để API và pipeline dùng chung một `FakeAiClient` trong test.

### Ghi chú cho điều phối

- Lời gọi `assess` còn chạy khi hết ngân sách thời gian của Lambda thì không được cộng chi phí (không có đường nào để biết kết quả). Cần ghi vào `api.md` mục 7.

### File đã sửa trong vòng này

`services/api/app/pipeline.py`, `services/api/app/ai_client.py`, `services/api/tests/pipeline/test_pipeline.py`, `services/api/tests/e2e/test_request_to_inbox.py`, `tasks/C3b.report.md`.

### Lệnh đã chạy

- `uv run pytest -q`: `1238 passed, 1 skipped in 683.93s`
- `uv run ruff check .`: `All checks passed!`; `uv run ruff format --check .`: `103 files already formatted`
- `uv run mypy app`: `Success: no issues found in 38 source files`
