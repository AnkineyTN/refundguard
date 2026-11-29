# T00-ai · Báo cáo

- **Agent:** sonnet-dev
- **Nhánh:** `worktree-agent-a0fd9338a7ca4af52` (nhánh do harness tạo; chưa đổi tên theo `feat/T00-ai-sonnet`)

## Đã làm gì

- Dựng `services/ai/app/llm/` đúng `docs/contracts/llm.md`: `types`, `errors`, `base`, `config`, `pricing`, `schema`, `runner`, `fake`, `anthropic_client`, `factory`.
- `LLMRunner.run`: chọn hạng theo tác vụ, kiểm JSON và Pydantic, gọi lại lỗi tạm thời (backoff `min(8, 0,5·2^n)` + jitter ≤ 0,25 s, `retry_after_s` tối đa 8 s) và đầu ra sai (1 lần, kèm câu sửa), sinh một `LlmUsage` cho mỗi lần thử, kể cả lần lỗi.
- Giá bằng `Decimal` nên `ceil` không dính sai số số thực; Haiku trên 100.000 token vào tính 0,50 / 2,50; `LLM_PRICES_JSON` ghi đè; thiếu giá thì `LLMConfigError` ngay khi dựng runner.
- `FakeLLMClient` (script theo tác vụ, fixture, `from_fixture_dir`, `calls`, `served_model`) và `fake_runner()` không chờ thật, để A2–A4 dùng.
- Adapter Anthropic: `messages.create` hoặc `beta.messages.create` (fallback), `with_options(timeout=...)`, client `max_retries=0`, đổi lỗi SDK theo bảng; chữ ký đã đối chiếu với mã của `anthropic` 1.17.0 trong `.venv`. Cô lập SDK khỏi môi trường: ghim `base_url`, tắt tracing, chặn log DEBUG của mọi logger `anthropic.*`, từ chối chạy khi có `ANTHROPIC_CUSTOM_HEADERS` (vòng review 1, bên dưới).
- `scripts/llm_smoke.py` (`--tier`, `--no-resize`, mã thoát 0/1/2, không in khóa) cùng phần thu ảnh bằng Pillow tách thành hàm có test. Chưa chạy với API thật.
- `tests/conftest.py` chặn socket; `tests/test_import_boundary.py` quét AST; `tests/llm/conftest.py` xóa biến `LLM_*`, `ANTHROPIC_*` của máy khỏi mọi test LLM.
- `pyproject.toml` (anthropic, pillow, mypy strict), `uv.lock`, `.env.example`.

## File đã sửa

- `services/ai/app/llm/**` (mới, 11 file)
- `services/ai/scripts/llm_smoke.py` (mới)
- `services/ai/tests/llm/**` (mới: 18 file, gồm `conftest.py`, `helpers.py`, `fake_sdk.py`, `test_sdk_isolation.py`)
- `services/ai/tests/conftest.py`, `services/ai/tests/test_import_boundary.py` (mới)
- `services/ai/pyproject.toml`, `services/ai/uv.lock`, `services/ai/.env.example` (mới)
- `tasks/T00-ai.report.md`

Không đụng `contracts/`, `docs/`, `app/schemas/`, `tests/contracts/`.

## Lệnh kiểm thử đã chạy và kết quả

```
cd services/ai && uv sync && LLM_PROVIDER=fake uv run pytest -q && uv run ruff check . && uv run mypy app
509 passed in 15.08s           (97 test cũ + 412 test mới)
All checks passed!
Success: no issues found in 15 source files
```

Chạy thêm:

- `uv run --frozen --isolated pytest -q`: 509 passed (môi trường dựng chỉ từ `uv.lock`).
- Chạy khi shell có sẵn `ANTHROPIC_LOG=debug`, `ANTHROPIC_CUSTOM_HEADERS`, `ANTHROPIC_API_KEY`, `ANTHROPIC_BASE_URL`, `LLM_PROVIDER=anthropic`, `LLM_PRICES_JSON` hỏng...: 509 passed.
- `uv run mypy app scripts`: sạch. `uv lock --check`: sạch.
- 11 lần phá mã có chủ ý (gửi `temperature`, `max_retries=2`, trần chờ 30 s, 2 lần gọi lại JSON sai, `round` thay `ceil`, mốc 100K, không sao chép schema, không đệ quy schema, dùng biến khóa mặc định của SDK, không gắn bộ lọc log, tắt kiểm `ANTHROPIC_CUSTOM_HEADERS`): mỗi lần có test đỏ; đã khôi phục.
- Smoke chạy tay với `LLM_PROVIDER=fake` và fixture trong thư mục tạm: thoát 0, in JSON đầy đủ. Không chạy với `anthropic`.

## Tiêu chí nghiệm thu

- [x] `LLMRunner.run` trả model đã kiểm và `usages` đủ trường, mỗi lần thử một dòng, kể cả lần lỗi (`test_runner.py`: `test_success_...`, `test_transient_errors_*`). Mỗi dòng usage và mỗi lỗi đều qua kiểm bằng JSON Schema thật của `contracts/` (`test_contract_usage.py`: `llm_usage`, `ai_error_response`).
- [x] JSON sai rồi đúng: gọi lại 1 lần; sai 2 lần: `LLMBadOutputError` mang đủ usages; JSON hợp lệ nhưng sai schema Pydantic cũng tính là sai.
- [x] 429, timeout, 5xx gọi lại tối đa `LLM_MAX_RETRIES` lần, có backoff; test thay `sleep` bằng hàm giả; hết lượt thì đúng lớp lỗi; `retry_after_s` dùng, tối đa 8 s.
- [x] Refusal, bad request, lỗi cấu hình không gọi lại.
- [x] `classify` và `check_beat` dùng fast, `assess` dùng strong, `tier` ghi đè; `max_tokens` và timeout theo mục 3, ghi đè bằng biến môi trường.
- [x] Bảng giá đúng mục 6 (kể cả Haiku trên 100K, mốc đúng tại 100.000 và 100.001); `LLM_PRICES_JSON` ghi đè; thiếu giá thì `LLMConfigError` khi dựng runner; model lạ tính giá đắt nhất và ghi cảnh báo.
- [x] `to_provider_schema` bỏ đúng 16 từ khóa, đặt `additionalProperties: false` cho mọi object, không sửa schema vào. Đi theo cấu trúc schema nên tên thuộc tính như `title`, `default` không bị xóa nhầm.
- [x] `FakeLLMClient`: 6 kiểu trả lời, hết kịch bản thì trả fixture, `from_fixture_dir`, `calls`.
- [x] Adapter Anthropic (SDK giả ở `test_anthropic_client.py`; thêm `test_anthropic_wire.py` chạy SDK thật qua `httpx2.MockTransport`, không mạng): tham số gửi đi đúng; không có `temperature`, `top_p`, `top_k`, `tool_choice`; `messages.create` mặc định, `beta.messages.create` với `betas` và `fallbacks="default"` ở hạng strong; `with_options(timeout=...)`; `max_retries=0`; `refusal` và `max_tokens` đúng lớp lỗi; bảng đổi lỗi dựng từ lỗi thật của gói `anthropic`.
- [x] Factory: khóa chỉ từ `TK_ANTHROPIC_API_KEY` hoặc `api_key=` (có test đặt `ANTHROPIC_API_KEY` giả); thiếu khóa hoặc model thì `LLMConfigError` liệt kê đủ; `fake` không cần biến model; `openai_compat` thì `LLMConfigError`.
- [x] Smoke chạy đúng mục 8, có test cho phần không gọi mạng, kể cả chạy như chương trình con từ thư mục bất kỳ. Không chạy với API thật.
- [x] `tests/conftest.py` chặn socket (kể cả DNS, UDP, SDK thật); `tests/test_import_boundary.py` quét AST của `app/` và `scripts/`.
- [x] `pyproject.toml`: `anthropic>=1,<2`, `pillow>=10` ở nhóm dev, `[tool.mypy]` strict với plugin pydantic. Không cần override `ignore_errors` cho `generated.py` vì mypy strict không báo lỗi ở đó. `uv.lock` cập nhật.
- [x] `.env.example` liệt kê đủ 16 biến của mục 5, khóa để trống (có test).

## Vòng review 1 (REQUEST_CHANGES)

Sửa đúng các điểm reviewer nêu, trên cùng nhánh; không đổi `schema.py`, `tests/contracts/`, `docs/`.

1. **Lời khiếu nại và ảnh lọt vào log qua chính SDK.** Logger `anthropic._base_client` ghi DEBUG "Request options" kèm toàn bộ body; `ANTHROPIC_LOG=debug` (SDK tự bật khi `import anthropic`) hoặc root logger ở DEBUG là đủ. Nay `anthropic_client.py` gắn một `logging.Filter` loại mọi bản ghi dưới INFO (không dùng `setLevel`) vào `anthropic._base_client` và mọi logger `anthropic.*` có sẵn lúc import. Đã đọc mọi chỗ ghi log của SDK 1.17.0, `httpx2` và `httpcore2`: chỉ `_base_client` ghi nội dung request; `_response`, `_tracing`, `lib.*` chỉ ghi siêu dữ liệu hoặc traceback; `httpx2` chỉ ghi URL và mã trạng thái ở INFO; `httpcore2` chỉ ghi repr không có body. Docstring "logs nothing" đã sửa.
   - Test mới `tests/llm/test_sdk_isolation.py`: SDK thật qua `httpx2.MockTransport`, `caplog` ở DEBUG cho `anthropic`, `httpx2`, `httpcore2`, kèm `ANTHROPIC_LOG=debug`; 5 tình huống (trả lời, lỗi 400, hết giờ, mất kết nối, đường beta); không bản ghi nào của logger nào chứa chuỗi đánh dấu của system, user_text, số điện thoại hay ảnh, và dòng `HTTP Request` của `httpx2` vẫn có (chứng tỏ log đang bật).
   - Thêm 2 test chạy tiến trình mới (`ANTHROPIC_LOG=debug` thật, và root logger DEBUG) kiểm cả stdout và stderr; và test đối chứng cho thấy bỏ bộ lọc là lộ toàn bộ body.
2. **`ANTHROPIC_CUSTOM_HEADERS` thay được khóa.** Đúng như reviewer nêu: SDK đọc biến này ở mỗi lần `__init__` và `copy`, trộn sau header xác thực, nên thay được `x-api-key`, thêm `authorization` và `anthropic-beta`. Fail closed: `refuse_ambient_sdk_configuration()` báo `LLMConfigError` nêu tên biến, không nêu giá trị, khi dựng client và ở đầu mỗi `complete_json` (vì `with_options` tạo bản sao và bản sao đọc lại biến). Rà các biến khác mà `anthropic/_client.py` đọc:

   | Biến | Xử lý |
   |---|---|
   | `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` | Vô hiệu bằng `api_key=` tường minh (SDK bỏ qua môi trường khi có tham số xác thực), kể cả ở bản sao của `with_options` |
   | `ANTHROPIC_BASE_URL` | Vô hiệu bằng `base_url=` tường minh |
   | `ANTHROPIC_OPEN_TELEMETRY*` | Vô hiệu bằng `open_telemetry=` tường minh |
   | `ANTHROPIC_PROFILE`, `ANTHROPIC_CONFIG_DIR`, `ANTHROPIC_IDENTITY_TOKEN[_FILE]`, `ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID`, `ANTHROPIC_SERVICE_ACCOUNT_ID`, `ANTHROPIC_WORKSPACE_ID`, `ANTHROPIC_SCOPE` | Chuỗi tìm thông tin xác thực, chỉ chạy khi không có khóa tường minh; không tác động tới request |
   | `ANTHROPIC_WEBHOOK_SIGNING_KEY` | Chỉ dùng để xác minh webhook |
   | `ANTHROPIC_CUSTOM_HEADERS` | Không có tham số nào vô hiệu được: từ chối |
   | `ANTHROPIC_LOG` | Chỉ đọc lúc `import anthropic`: xử lý bằng bộ lọc log ở điểm 1 |
   | `HTTPS_PROXY`, `SSL_CERT_FILE`... của `httpx2` | Giữ nguyên: không đổi header, khóa hay host; môi trường doanh nghiệp có thể cần |

   - Hai test "nothing in the environment changes the credentials" (`test_anthropic_client.py`, `test_anthropic_wire.py`) nay đặt toàn bộ các biến trên (trừ `ANTHROPIC_CUSTOM_HEADERS`) và kiểm header thật gửi đi qua `MockTransport` cho cả hai hạng và cả đường beta: `x-api-key` đúng khóa dự án, không có `authorization`, `anthropic-beta` chỉ khi bật fallback, không `traceparent`, không chuỗi `AMBIENT` nào trong URL hay header.
   - `test_sdk_isolation.py`: constructor từ chối và không lộ giá trị; giá trị rỗng chấp nhận; đặt biến sau khi dựng thì lần gọi sau bị từ chối, không có request nào được gửi, runner không gọi lại và ghi một dòng usage `llm_config`; factory từ chối provider `anthropic` nhưng không đụng provider `fake`; smoke thoát 2 mà không in giá trị; test đối chứng cho thấy khi tắt kiểm, biến thay khóa trên đường truyền.
3. **Ba điểm "nên sửa", đều đã làm:** `test_building_a_runner_does_not_touch_the_network` có assert; `test_fake.py` tách thành test kiểm thật việc không chờ (chặn `time.sleep` của `app.llm.runner`, kịch bản đòi chờ 0,5 + 8 s), test báo các độ trễ bị bỏ qua, và test giá 0; docstring của `NetworkBlockedError` nay nêu đúng lý do (SDK bọc mọi exception thành `APIConnectionError`, runner gọi lại, nguyên nhân nằm ở `__cause__`).

## Cần điều phối quyết định

1. **CI chưa chạy test mới.** `.github/workflows/ci.yml` chỉ chạy `uv run pytest tests/contracts`. Cần thêm bước `LLM_PROVIDER=fake uv run pytest`, `ruff check`, `mypy app` cho `services/ai` (`.github/` ngoài phạm vi thẻ này).
2. **Cập nhật `docs/contracts/llm.md`** (ngoài phạm vi thẻ). Những điểm code thêm hoặc khác chữ của tài liệu:
   - `LLMError` có thêm `input_tokens`, `output_tokens`, `served_model`: adapter điền khi API đã trả lời mà vẫn coi là lỗi (refusal, cắt ở `max_tokens`), để runner tính tiền cho lần thử đó. Không có thì chi phí refusal bị tính 0.
   - `LLMError.message` không bao giờ rỗng (rỗng thì lấy mã lỗi) và cắt ở 500 ký tự, đúng ràng buộc của `AiError.message` ở `contracts/`, để A5 đưa thẳng vào `AiErrorResponse`.
   - Backoff: `n` đếm từ 0 (lần gọi lại đầu chờ 0,5 s); `retry_after_s` thay hẳn backoff và không cộng jitter.
   - `AnthropicClient` cô lập SDK khỏi môi trường và log (xem "Vòng review 1"): ghim `base_url="https://api.anthropic.com"`; tắt tracing OpenTelemetry (`open_telemetry={"traces": False, "propagation": False}`); gắn bộ lọc loại mọi bản ghi dưới INFO vào các logger `anthropic.*`; từ chối dựng client và từ chối mỗi lần gọi khi `ANTHROPIC_CUSTOM_HEADERS` có giá trị (`LLMConfigError`, chỉ nêu tên biến). Không có thì `ANTHROPIC_BASE_URL` chuyển hướng khóa, `ANTHROPIC_OPEN_TELEMETRY_TRACES_CONTENT_MODE=content` và log DEBUG của SDK (`ANTHROPIC_LOG=debug` hoặc root logger ở DEBUG) đưa system prompt, lời khiếu nại và ảnh base64 vào trace và log, còn `ANTHROPIC_CUSTOM_HEADERS` thay được `x-api-key`.
   - Model có hậu tố ngày (`claude-haiku-5-5-20261001`) tính theo giá model gốc, không coi là model lạ. Lý do: API thật thường trả tên đã phân giải ngày; nếu không, mọi lần gọi bị tính giá Opus và trần chi phí ngày của C4 chạm sớm 20 lần. A1 nên xem `usage.model` trong kết quả smoke để xác nhận.
   - `LLM_PRICES_JSON`: mỗi mục thay hẳn giá của model đó; có thêm khóa tùy chọn `long_input`, `long_output`, `long_above_tokens` để diễn tả mức giá trên 100K; khóa lạ bị từ chối.
   - `stop_reason` `model_context_window_exceeded` xử lý như `max_tokens`; lỗi SDK ngoài bảng (ví dụ `APIResponseValidationError`) thành `LLMUnavailableError`, `CredentialsError` thành `LLMConfigError`.
   - `LLMResult` viết theo PEP 695 (`class LLMResult[T: BaseModel]`) vì ruff 0.17.6 mặc định báo UP046 với `Generic[T]`; hành vi giống nhau.
   - API thêm ngoài tài liệu: `LLMRunner.build_call/client/settings/prices`, `AnthropicClient.describe_request/sdk`, `fake_runner()`, `FakeBadJSON` và `FakeRefused` nhận thêm số token tùy chọn.
3. **Cho A2–A4:** dùng `from app.llm.fake import FakeLLMClient, FakeJSON, fake_runner` hoặc `build_llm_runner({"LLM_PROVIDER": "fake"})`. `tests/llm/conftest.py` chỉ xóa biến môi trường trong `tests/llm/`; các thư mục test khác vẫn thấy `LLM_PROVIDER=fake` từ lệnh chạy.
4. **Việc cho A1 khi chạy thật** (tôi không được gọi API): xác nhận Haiku nhận `thinking: disabled` với effort `low`; schema đã làm sạch được `output_config.format` chấp nhận; token ảnh 1024 × 768 so với ước lượng 1.036 (smoke in sẵn `estimated_tokens`); `response.model` có hậu tố ngày hay không; hình dạng `fallbacks="default"` ở hạng strong.
5. Tên nhánh: giữ `worktree-agent-a0fd9338a7ca4af52`; điều phối đổi tên khi merge nếu muốn theo `feat/<MÃ>-<agent>`.
