# Lớp gọi LLM (`services/ai/app/llm/`)

Cập nhật: 01/12/2026 (B6a1: tác vụ `assistant`; trước đó 29/11/2026, T00). Nguồn: `docs/plan.md` mục 5 và `AGENTS.md` quy tắc 5, 10. Ràng buộc của Anthropic API tra lại ngày 29/11/2026.

## 1. Quy tắc

- Chỉ `services/ai/app/llm/` được import SDK của nhà cung cấp mô hình (`anthropic`; sau này `openai` cho `openai_compat`). Có test tự động kiểm điều này.
- Provider chọn bằng `LLM_PROVIDER` (`anthropic` | `fake` | `openai_compat`). Cấu hình deploy luôn là `anthropic`; test luôn là `fake`.
- Tên model chỉ lấy từ `LLM_FAST_MODEL` và `LLM_STRONG_MODEL`, không có giá trị mặc định trong code.
- Kiểm JSON Schema, gọi lại và tính chi phí nằm ở `LLMRunner`, phía trên adapter.
- Khóa Anthropic lấy từ `TK_ANTHROPIC_API_KEY` và truyền thẳng `api_key=` cho SDK. Không bao giờ dùng tên `ANTHROPIC_API_KEY`, vì Claude Code sẽ dùng biến đó thay cho gói đăng ký.
- Không ghi log nội dung prompt, lời khiếu nại hay ảnh. Log chỉ gồm tác vụ, hạng, model, số token, độ trễ và mã lỗi.
- Quy tắc trên áp dụng cả cho log của SDK. `anthropic._base_client` ghi toàn bộ body request ở mức DEBUG, khi tiến trình chạy ở DEBUG hoặc khi đặt `ANTHROPIC_LOG=debug`. Vì vậy adapter gắn một bộ lọc loại mọi bản ghi dưới INFO vào các logger `anthropic.*`. Dùng bộ lọc chứ không dùng `setLevel`, vì mức log có thể bị đặt lại về sau.

## 2. Interface

```python
# app/llm/types.py: dùng enum và model sinh từ contracts (app.schemas.generated)
from app.schemas.generated import AiErrorCode, LlmProvider, LlmTask, LlmTier, LlmUsage

@dataclass(frozen=True)
class ImageInput:
    data_b64: str                                   # base64 chuẩn, không xuống dòng
    media_type: Literal["image/jpeg", "image/png"] = "image/jpeg"

@dataclass(frozen=True)
class LLMCall:                                      # runner -> adapter
    task: LlmTask
    tier: LlmTier
    model: str
    system: str
    user_text: str
    images: tuple[ImageInput, ...]
    json_schema: dict[str, Any]                     # đầy đủ, từ output_model.model_json_schema()
    max_output_tokens: int
    timeout_s: float

@dataclass(frozen=True)
class RawLLMResponse:                               # adapter -> runner
    text: str                                       # JSON do mô hình viết, chưa parse
    input_tokens: int
    output_tokens: int
    model: str                                      # model thực sự trả lời

# app/llm/base.py
class LLMClient(Protocol):
    provider: LlmProvider
    def complete_json(self, call: LLMCall) -> RawLLMResponse: ...

# app/llm/runner.py
class LLMResult[T: BaseModel]:                      # generic kiểu PEP 695
    output: T                                       # model Pydantic đã kiểm
    usages: list[LlmUsage]                          # mỗi lần thử một dòng, kể cả lần lỗi
    model: str

class LLMRunner:
    def run(self, *, task: LlmTask, output_model: type[T], system: str, user_text: str,
            images: Sequence[ImageInput] = (), tier: LlmTier | None = None) -> LLMResult[T]: ...

# app/llm/factory.py
def build_llm_runner(env: Mapping[str, str] | None = None, *, api_key: str | None = None,
                     provider: str | None = None) -> LLMRunner: ...
```

**Lỗi** (`app/llm/errors.py`). Mọi lỗi kế thừa `LLMError`, với các thuộc tính:

- `code: AiErrorCode`.
- `message`: không bao giờ rỗng (rỗng thì lấy mã lỗi), tối đa 500 ký tự, đúng ràng buộc của `AiError.message`, nên A5 đưa thẳng vào `AiErrorResponse` được.
- `usages: list[LlmUsage]`: mọi lần thử trước khi lỗi, để C4 vẫn cộng được chi phí.
- `input_tokens`, `output_tokens`, `served_model`: adapter điền khi API đã trả lời mà vẫn tính là lỗi (từ chối, bị cắt ở `max_tokens`). Nhờ vậy runner vẫn tính tiền cho lần thử đó, thay vì ghi 0.

| Lớp | `code` | Runner gọi lại? |
|---|---|---|
| `LLMTimeoutError` | `llm_timeout` | Có |
| `LLMRateLimitError` (có `retry_after_s`) | `llm_rate_limited` | Có |
| `LLMUnavailableError` | `llm_unavailable` | Có |
| `LLMBadOutputError` | `llm_bad_output` | 1 lần gọi lại kèm thông báo sửa |
| `LLMRefusedError` | `llm_refused` | Không |
| `LLMBadRequestError` | `llm_bad_request` | Không |
| `LLMConfigError` | `llm_config` | Không; cũng báo ngay lúc khởi động khi thiếu biến hoặc thiếu giá |

**Hành vi của `LLMRunner.run`:**

1. **Chọn hạng:** `classify` → `fast`, `check_beat` → `fast`, `assess` → `strong`, `assistant` (P1) → `fast`. Tham số `tier` ghi đè, ví dụ `assess` dùng `fast` sau trần mềm.
2. **Model, timeout, `max_output_tokens`** lấy theo hạng và tác vụ (mục 3).
3. **Lỗi tạm thời** (timeout, 429, 5xx/mất kết nối): gọi lại tối đa `LLM_MAX_RETRIES` lần. Chờ `min(8, 0.5·2^n)` giây, với `n` đếm từ 0 (lần gọi lại đầu chờ 0,5 giây), cộng jitter ngẫu nhiên tối đa 0,25 giây. Nếu có `retry_after_s` thì chờ đúng giá trị đó (tối đa 8 giây) thay cho backoff, không cộng jitter.
4. **Đầu ra sai** (`json.loads` hoặc `output_model.model_validate` lỗi): gọi lại 1 lần. `user_text` được nối thêm câu "Your previous answer did not match the required JSON schema: <lỗi đầu tiên, ≤ 300 ký tự>. Answer again with JSON only." Sai lần nữa thì `LLMBadOutputError`.
5. **Mỗi lần thử** sinh một `LlmUsage`: `attempt` đếm tăng trong một lần `run`; token lấy từ phản hồi (0 nếu không có phản hồi); `latency_ms` đo bằng đồng hồ monotonic; `cost_usd_micros` theo bảng giá của model thực sự trả lời.

## 3. Tác vụ, hạng và giới hạn

| Tác vụ | Hạng | Model (deploy) | `max_tokens` (mặc định) | Timeout |
|---|---|---|---|---|
| `classify` | `fast` | `claude-haiku-5-5` | 2048 (`LLM_MAX_TOKENS_CLASSIFY`), đủ cho 10 món | `LLM_TIMEOUT_FAST_S` = 10 giây |
| `check_beat` | `fast` | `claude-haiku-5-5` | 1024 (`LLM_MAX_TOKENS_CHECK_BEAT`) | 10 giây |
| `assess` | `strong` (hoặc `fast` sau trần mềm) | `claude-sonnet-5-5` | 4096 (`LLM_MAX_TOKENS_ASSESS`) | `LLM_TIMEOUT_STRONG_S` = 45 giây |
| `assistant` (P1) | `fast` | `claude-haiku-5-5` | 1024 (`LLM_MAX_TOKENS_ASSISTANT`) | `LLM_TIMEOUT_FAST_S` = 10 giây |

- **`assistant`:** mỗi vòng của trợ lý là một lần `LLMRunner.run` với `output_model` là một model con chỉ gồm phần mô hình trả (`kind`, `calls`, `answer_vi`, `cited_request_ids`, `drafts`); code của hàm AI ghép `schema_version` và `llm_usage` để thành `AssistantStep` (`ai.md` mục 6b). Luật `assistant_step_rule` và luật "`rounds_left: 0` thì `kind` phải là `answer`" được kiểm trong cơ chế gọi lại khi đầu ra sai (mục 2, bước 4), nên một bước vi phạm được gọi lại một lần kèm thông báo sửa, rồi mới thành `llm_bad_output`. Lời gọi không có ảnh, và không có tham số `tier` ghi đè (trợ lý luôn dùng `fast`, kể cả sau trần mềm). Mô hình chọn tool qua đầu ra JSON có schema chứ không qua tool use gốc của API mô hình, nên adapter không đổi. Với tác vụ `assistant`, runner gọi lại tối đa 1 lần khi lỗi tạm thời (B6a2 làm, thay cho `LLM_MAX_RETRIES`), để một lời gọi không kéo quá mốc 24 giây của endpoint 32. Timeout 10 giây mỗi lần thử cùng với giới hạn 29 giây của API Gateway là lý do endpoint 32 có ngân sách thời gian riêng (`api.md`).

- **Effort:** `LLM_FAST_EFFORT=low`, `LLM_STRONG_EFFORT=low`.
- **Thinking:** hạng fast gửi `thinking: {type: "disabled"}`. Hạng strong để adaptive (không gửi tham số `thinking`), vì Sonnet 5.5 trả lỗi 400 khi tắt thinking.
- Token thinking nằm trong `output_tokens` và trong `max_tokens`. **A1 đo số token thinking của `assess` ở effort `low`, rồi mới quyết định có tăng effort (và `LLM_MAX_TOKENS_ASSESS`) không.**

## 4. Provider

### `anthropic` (`app/llm/anthropic_client.py`, module duy nhất import `anthropic`)

- Tạo client bằng `anthropic.Anthropic(api_key=<khóa>, max_retries=0, base_url="https://api.anthropic.com", open_telemetry={"traces": False, "propagation": False})`. Mỗi lời gọi đặt timeout bằng `client.with_options(timeout=call.timeout_s)`.
  - `max_retries=0`: SDK không tự gọi lại, để runner ghi log từng lần thử.
  - `base_url` ghim cứng, để biến `ANTHROPIC_BASE_URL` trong shell không chuyển hướng được khóa sang nơi khác.
  - Tắt tracing OpenTelemetry của SDK, để lời khiếu nại và ảnh không lọt vào trace span kể cả khi máy đặt `ANTHROPIC_OPEN_TELEMETRY_TRACES_CONTENT_MODE=content`.
- **Biến môi trường mà SDK tự đọc:**

  | Biến | Xử lý |
  |---|---|
  | `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` | Vô hiệu nhờ truyền `api_key=` tường minh, kể cả ở bản sao do `with_options` tạo |
  | `ANTHROPIC_BASE_URL` | Vô hiệu nhờ `base_url=` tường minh |
  | `ANTHROPIC_OPEN_TELEMETRY*` | Vô hiệu nhờ `open_telemetry=` tường minh |
  | `ANTHROPIC_CUSTOM_HEADERS` | SDK trộn vào sau header xác thực, nên thay được `x-api-key`, và không tham số nào vô hiệu được. **Có giá trị khác rỗng thì adapter báo `LLMConfigError`** (nêu tên biến, không nêu giá trị), ở lúc dựng client và ở đầu mỗi lời gọi |
  | `ANTHROPIC_LOG` | Chỉ đọc lúc `import anthropic`; bộ lọc log ở mục 1 chặn phần nội dung |
  | `ANTHROPIC_PROFILE` và các biến tìm thông tin xác thực khác | Chỉ dùng khi không có khóa tường minh, nên không tác động tới request |
  | `HTTPS_PROXY`, `SSL_CERT_FILE` (của `httpx2`) | Giữ nguyên: không đổi khóa, header hay host |
- **Request:**
  - `model`, `max_tokens`, `system`.
  - `messages=[{"role": "user", "content": [<các ảnh>, {"type": "text", "text": user_text}]}]`, ảnh đặt trước câu hỏi, dạng `{"type": "image", "source": {"type": "base64", "media_type": ..., "data": ...}}`.
  - `output_config={"effort": <effort>, "format": {"type": "json_schema", "schema": to_provider_schema(json_schema)}}`.
  - `thinking={"type": "disabled"}` khi hạng fast.
- **Fallback phía server tắt theo mặc định** (`LLM_STRONG_FALLBACKS=off`). Bị từ chối thì runner nhận `LLMRefusedError`, và yêu cầu chuyển `needs_human`. Đặt `LLM_STRONG_FALLBACKS=default` thì hạng strong gọi `client.beta.messages.create(..., betas=["server-side-fallback-2026-07-01"], fallbacks="default")`; chi phí vẫn tính theo `response.model`.
- **Phản hồi:**
  - `stop_reason == "refusal"` → `LLMRefusedError`.
  - `stop_reason` là `"max_tokens"` hoặc `"model_context_window_exceeded"` → `LLMBadOutputError` (JSON bị cắt).
  - Còn lại lấy khối `text` đầu tiên, cùng `usage.input_tokens`, `usage.output_tokens` và `response.model`.
- **Đổi lỗi SDK.** Xét theo đúng thứ tự dưới đây, vì `APITimeoutError` là lớp con của `APIConnectionError`:

  | Lỗi SDK | Lỗi của lớp LLM |
  |---|---|
  | `anthropic.APITimeoutError` | `LLMTimeoutError` |
  | `anthropic.RateLimitError` | `LLMRateLimitError`, đọc header `retry-after` |
  | `AuthenticationError`, `PermissionDeniedError`, `NotFoundError` | `LLMConfigError` |
  | `BadRequestError` | `LLMBadRequestError` |
  | `InternalServerError`, `APIStatusError` có mã ≥ 500, `APIConnectionError` | `LLMUnavailableError` |
  | `APIStatusError` khác | `LLMBadRequestError` |
  | `CredentialsError` | `LLMConfigError` |
  | Lỗi SDK khác ngoài bảng (ví dụ `APIResponseValidationError`) | `LLMUnavailableError` |

- **`to_provider_schema`** (`app/llm/schema.py`): structured outputs không hỗ trợ một số từ khóa, nên hàm này chép sâu schema và bỏ chúng đi: `minimum`, `maximum`, `exclusiveMinimum`, `exclusiveMaximum`, `multipleOf`, `minLength`, `maxLength`, `pattern`, `minItems`, `maxItems`, `uniqueItems`, `prefixItems`, `contains`, `default`, `examples`, `title`. Nó cũng đặt `additionalProperties: false` cho mọi object. Giữ `description`, `enum`, `const`, `anyOf`, `$ref`/`$defs`, `format`. Runner vẫn kiểm đầy đủ bằng Pydantic sau khi nhận kết quả.
  - Mọi object bị ép `additionalProperties: false`, nên model đầu ra của A2–A4 không được dùng trường kiểu `dict[str, X]`: trường đó sẽ chỉ còn nhận `{}`.
  - `oneOf` và `discriminator` được giữ nguyên nhưng chưa thử với API thật. Muốn dùng thì A1 xác nhận trước.

### `fake` (`app/llm/fake.py`, dùng trong mọi test)

- `FakeLLMClient(script=None, fixtures=None, served_model=None)` nhận kịch bản theo từng tác vụ, mỗi phần tử là một kiểu trả lời:

  | Kiểu trả lời | Giả lập |
  |---|---|
  | `FakeJSON(data, input_tokens=100, output_tokens=20)` | Trả JSON hợp lệ |
  | `FakeBadJSON(text="{not json")` | JSON sai |
  | `FakeTimeout()` | Quá thời gian |
  | `FakeRateLimited(retry_after_s=None)` | 429 |
  | `FakeUnavailable()` | 5xx hoặc mất kết nối |
  | `FakeRefused()` | Mô hình từ chối |

- Hết kịch bản thì trả `fixtures[task]`; không có fixture thì báo `LLMConfigError`. `FakeLLMClient.from_fixture_dir(path)` đọc các file `<task>.json`.
- Mọi `LLMCall` được ghi vào `fake.calls` để test kiểm prompt, ảnh, hạng và model.
- Với `LLM_PROVIDER=fake`, model mặc định là `fake-fast` / `fake-strong`, giá bằng 0. Fixture đọc từ thư mục `FAKE_LLM_FIXTURES` nếu biến này được đặt.
- A2–A4 dựng runner giả bằng `from app.llm.fake import FakeLLMClient, FakeJSON, fake_runner` (không chờ thật khi gọi lại), hoặc `build_llm_runner({"LLM_PROVIDER": "fake"})`.

### `openai_compat`

P2, chỉ để thí nghiệm, chưa viết. Factory báo `LLMConfigError`.

## 5. Biến môi trường

| Biến | Mặc định | Ghi chú |
|---|---|---|
| `LLM_PROVIDER` | (bắt buộc) | `anthropic` khi deploy, `fake` khi test |
| `LLM_FAST_MODEL`, `LLM_STRONG_MODEL` | (bắt buộc với `anthropic`) | `claude-haiku-5-5`, `claude-sonnet-5-5` |
| `LLM_FAST_EFFORT`, `LLM_STRONG_EFFORT` | `low`, `low` | `low` \| `medium` \| `high` \| `xhigh` \| `max` |
| `LLM_STRONG_FALLBACKS` | `off` | `off` \| `default` |
| `LLM_TIMEOUT_FAST_S`, `LLM_TIMEOUT_STRONG_S` | `10`, `45` | Giây, cho mỗi lần thử |
| `LLM_MAX_RETRIES` | `2` | Số lần gọi lại khi gặp lỗi tạm thời |
| `LLM_MAX_TOKENS_CLASSIFY`, `LLM_MAX_TOKENS_CHECK_BEAT`, `LLM_MAX_TOKENS_ASSESS` | `2048`, `1024`, `4096` | |
| `LLM_MAX_TOKENS_ASSISTANT` | `1024` | (P1) Tác vụ `assistant`. Biến này được thêm vào `infra.md` và `config.py` ở B6a2 (thẻ hợp đồng không sửa `infra.md`) |
| `LLM_PRICES_JSON` | — | Ghi đè bảng giá, ví dụ `{"claude-haiku-5-5": {"input": 0.1, "output": 0.5}}`. Mỗi mục thay hẳn giá của model đó. Khóa tùy chọn `long_above_tokens`, `long_input`, `long_output` cho mức giá khi lời gọi vượt số token vào; khóa lạ bị từ chối |
| `TK_ANTHROPIC_API_KEY` | — | Chỉ khi chạy local, nằm trong `services/ai/.env` (đã gitignore) |
| `ANTHROPIC_KEY_PARAM` | — | Trên Lambda/AgentCore: tên tham số SSM `/thatkhong/{stage}/anthropic-api-key`. Entrypoint (A5) đọc một lần lúc khởi động rồi gọi `build_llm_runner(api_key=...)` |
| `FAKE_LLM_FIXTURES` | — | Thư mục fixture cho `fake` |

## 6. Bảng giá

USD trên 1 triệu token, gọi thẳng Anthropic API (`docs/plan.md` mục 5, tra lại ngày 29/11/2026).

| Model | Vào | Ra | Ghi chú |
|---|---|---|---|
| `claude-haiku-5-5` | 0,10 | 0,50 | Lời gọi trên 100.000 token vào thì 0,50 / 2,50 |
| `claude-sonnet-5-5` | 2 | 10 | |
| `claude-sonnet-5` | 2 | 10 | Có trong bảng để tính đúng tiền khi API chuyển sang model dự phòng |
| `claude-opus-5-5` | 4 | 20 | Như trên |

- `cost_usd_micros = ceil(input_tokens × giá_vào + output_tokens × giá_ra)`. Với giá tính bằng USD trên 1 triệu token, giá đó cũng chính là số micro-USD cho mỗi token.
- Model được cấu hình mà không có giá thì báo `LLMConfigError` ngay khi khởi động.
- Model có hậu tố ngày (ví dụ `claude-haiku-5-5-20261001`) tính theo giá của model gốc. Nếu không, mọi lần gọi sẽ bị tính giá đắt nhất, và trần chi phí ngày của C4 chạm sớm khoảng 20 lần.
- Model lạ do API trả về (fallback) thì tính theo giá đắt nhất trong bảng và ghi cảnh báo.
- Giá tính bằng `Decimal` rồi mới làm tròn lên, nên không dính sai số của số thực.

## 7. Ràng buộc Anthropic API (tra ngày 29/11/2026)

- Ép JSON bằng structured outputs (`output_config.format`, kiểu `json_schema`). Haiku 5.5 và Sonnet 5.5 đều hỗ trợ.
- **Không** ép `tool_choice` `any` hoặc `tool`: Sonnet 5.5 trả lỗi 400.
- **Không** gửi `temperature`, `top_p`, `top_k`: Haiku 5.5 và Sonnet 5.5 trả lỗi 400 với giá trị khác mặc định.
- Sonnet 5.5 không nhận `thinking: {type: "disabled"}` (lỗi 400). Haiku 5.5 nhận `disabled` khi effort từ `high` trở xuống.
- Phải kiểm `stop_reason == "refusal"` trước khi đọc nội dung. Haiku 5.5 không có fallback phía server.
- Lần gọi đầu với một schema mới chậm hơn, vì schema được biên dịch rồi lưu đệm 24 giờ. A1 đo độ trễ từ lần gọi thứ hai.
- Một khung 1024 × 768 tốn khoảng 1.036 token (`docs/plan.md` mục 5).

## 8. Smoke chạy tay cho A1

Script `services/ai/scripts/llm_smoke.py` gọi mô hình thật một lần: gửi 1 ảnh và hỏi có bao nhiêu ngón tay đang giơ lên. pytest chỉ quét `tests/` nên không chạy script này; CI cũng không gọi tới. **Mỗi lần chạy trừ tiền thật vào 17 USD**: khoảng 0,0002 USD với hạng fast và 0,003 USD với hạng strong.

1. Tạo `services/ai/.env` từ `services/ai/.env.example`, điền `TK_ANTHROPIC_API_KEY`. Không commit file này và không `export` biến của nó ra shell.
2. Chạy, từ thư mục `services/ai`:

   ```bash
   uv run --env-file .env python scripts/llm_smoke.py duong/dan/anh-tay.jpg                 # hạng fast (Haiku)
   uv run --env-file .env python scripts/llm_smoke.py duong/dan/anh-tay.jpg --tier strong   # hạng strong (Sonnet)
   uv run --env-file .env python scripts/llm_smoke.py duong/dan/anh-tay.jpg --no-resize     # gửi ảnh nguyên cỡ
   ```

3. Kết quả in ra:
   - JSON đã parse: `hand_visible`, `finger_count`, `image_quality`;
   - các tùy chọn đã gửi: model, hạng, effort, thinking, fallbacks;
   - `input_tokens`, `output_tokens`, `latency_ms`, chi phí.

   Script không in khóa.
4. Mã thoát: `0` khi thành công; `1` khi lớp LLM báo lỗi (in `code`); `2` khi sai tham số hoặc thiếu cấu hình.

Mặc định script thu ảnh vào khung 1024 × 768 (giữ tỷ lệ, JPEG chất lượng 85) bằng Pillow, giống trình duyệt, để số token khớp với sản phẩm thật.

**A1 cần xác nhận khi chạy thật.** Các điểm này test offline không kiểm được:

- Haiku 5.5 nhận `thinking: {type: "disabled"}` cùng effort `low`.
- `output_config.format` chấp nhận schema đã làm sạch.
- Số token của một ảnh 1024 × 768 so với ước lượng 1.036 (smoke in sẵn `estimated_tokens`).
- `response.model` có hậu tố ngày hay không (xem `usage.model` trong kết quả smoke).
- Nếu bật `LLM_STRONG_FALLBACKS=default`: hạng strong gửi được `fallbacks="default"` cùng structured outputs.

## 9. Test offline

- Chạy bằng `cd services/ai && LLM_PROVIDER=fake uv run pytest`. Không test nào gọi Anthropic hay AWS thật.
- `tests/conftest.py` chặn mọi kết nối socket.
- Adapter Anthropic được test bằng một SDK client giả: test ghi lại tham số gửi đi và giả lập từng lỗi SDK.
- Test factory dùng `monkeypatch` cho biến môi trường. Chúng kiểm rằng khóa chỉ lấy từ `TK_ANTHROPIC_API_KEY`, kể cả khi `ANTHROPIC_API_KEY` cũng có mặt.
