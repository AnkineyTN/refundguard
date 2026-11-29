# T00-ai · Lớp gọi LLM, adapter Anthropic và smoke

- **Agent:** sonnet-dev
- **Làn:** AI
- **Phụ thuộc:** phần hợp đồng của T00 (đã commit trên `feat/T00-plan-architecture`)
- **Ước lượng:** tối đa nửa ngày

## Mục tiêu

Dựng `services/ai/app/llm/` đúng theo `docs/contracts/llm.md`:

- `LLMRunner`: kiểm schema, gọi lại khi lỗi, tính chi phí;
- `FakeLLMClient` cho mọi test;
- adapter Anthropic thật cho Haiku 5.5 và Sonnet 5.5;
- lệnh smoke chạy tay cho A1.

Thẻ này mở đường cho A1 đo bằng mô hình thật, và để A2–A4 gọi mô hình qua một chỗ duy nhất. Nó phục vụ mốc lát cắt đầu-cuối trong `docs/plan.md` mục 6.

## Đọc trước

- `docs/contracts/llm.md`, toàn bộ: đây là đặc tả của thẻ.
- `docs/contracts/ai.md` mục 1–2: vai trò của gói AI và mã lỗi `AiErrorCode`.
- `AGENTS.md` quy tắc 5 và 10.
- Model sinh sẵn trong `services/ai/app/schemas/generated.py`: `LlmTask`, `LlmTier`, `LlmProvider`, `LlmUsage`, `AiErrorCode`. Chỉ đọc, không sửa.

## Được sửa (chỉ những đường dẫn này)

- `services/ai/app/llm/**` (mới)
- `services/ai/scripts/llm_smoke.py` (mới)
- `services/ai/tests/llm/**` (mới)
- `services/ai/tests/conftest.py` (mới)
- `services/ai/tests/test_import_boundary.py` (mới)
- `services/ai/pyproject.toml`, `services/ai/uv.lock`
- `services/ai/.env.example` (mới)
- `tasks/T00-ai.report.md`

## Giao diện phải tuân theo

- `docs/contracts/llm.md`:
  - mục 2: các type, `LLMClient`, `LLMRunner.run`, `build_llm_runner` và các lớp lỗi;
  - mục 3: tác vụ, hạng, `max_tokens`, timeout;
  - mục 4: provider `anthropic` và `fake`;
  - mục 5: biến môi trường; mục 6: bảng giá; mục 8: smoke.
- `LlmUsage` khớp schema `contracts/common.schema.json#/$defs/llm_usage`.
- Đọc mã của gói `anthropic` đã cài trong `.venv` để xác nhận chữ ký thật (`messages.create`, `beta.messages.create`, `with_options`, các lớp lỗi trong `_exceptions.py`). Không đoán.

## Tiêu chí nghiệm thu

- [ ] `LLMRunner.run` trả model Pydantic đã kiểm, cùng `usages` (mỗi lần thử một dòng, kể cả lần lỗi). Mỗi dòng có `attempt`, token vào/ra, `latency_ms`, `cost_usd_micros`, `ok`, `error_code`.
- [ ] JSON sai rồi đúng: gọi lại 1 lần và thành công. Sai 2 lần: `LLMBadOutputError` mang đủ usages. Đầu ra hợp lệ JSON nhưng sai schema Pydantic cũng tính là sai.
- [ ] 429, timeout, 5xx: gọi lại tối đa `LLM_MAX_RETRIES` lần, có backoff; test thay `sleep` bằng hàm giả, không chờ thật. Hết lượt thì báo đúng lớp lỗi. `retry_after_s` được dùng, tối đa 8 giây.
- [ ] Refusal, bad request và lỗi cấu hình không được gọi lại.
- [ ] Chọn hạng: `classify` và `check_beat` dùng fast, `assess` dùng strong; tham số `tier` ghi đè được. `max_tokens` và timeout theo bảng ở mục 3, ghi đè được bằng biến môi trường.
- [ ] Bảng giá:
  - đúng giá ở mục 6, kể cả giá Haiku khi trên 100K token;
  - `LLM_PRICES_JSON` ghi đè được;
  - model được cấu hình mà thiếu giá thì báo `LLMConfigError` ngay khi dựng runner;
  - model lạ do API trả về thì tính theo giá đắt nhất và ghi cảnh báo.
- [ ] `to_provider_schema` bỏ đúng các từ khóa ở mục 4, đặt `additionalProperties: false` cho mọi object, và không sửa schema đầu vào.
- [ ] `FakeLLMClient`:
  - chạy kịch bản theo từng tác vụ: JSON, JSON sai, timeout, 429, 5xx, refusal;
  - hết kịch bản thì trả fixture; có `from_fixture_dir`;
  - ghi mọi lời gọi vào `calls`.
- [ ] Adapter Anthropic, test bằng SDK client giả (không mạng):
  - Tham số gửi đi gồm `model`, `max_tokens`, `system`; ảnh base64 đứng trước khối text; `output_config.format` là schema đã làm sạch; `output_config.effort` theo hạng; `thinking: {type: "disabled"}` chỉ ở hạng fast.
  - **Không** có `temperature`, `top_p`, `top_k`, `tool_choice`.
  - Mặc định (`LLM_STRONG_FALLBACKS=off`) gọi `messages.create`. Với `default`, hạng strong gọi `beta.messages.create` với `betas=["server-side-fallback-2026-07-01"]` và `fallbacks="default"`.
  - Timeout đặt qua `with_options(timeout=...)`; client được tạo với `max_retries=0`.
  - `stop_reason` là `refusal` thì `LLMRefusedError`; là `max_tokens` thì `LLMBadOutputError`.
  - Lỗi SDK đổi đúng bảng ở mục 4. Test dựng lỗi thật của gói `anthropic`.
- [ ] Factory:
  - `anthropic` chỉ lấy khóa từ `TK_ANTHROPIC_API_KEY` hoặc từ tham số `api_key=`. Có test đặt `ANTHROPIC_API_KEY` giả và kiểm rằng nó không được dùng.
  - Thiếu khóa hoặc thiếu model thì `LLMConfigError`.
  - `fake` không cần biến model.
  - `openai_compat` thì `LLMConfigError`.
- [ ] Smoke `scripts/llm_smoke.py` chạy đúng như `llm.md` mục 8:
  - có cờ `--tier`, `--no-resize`; mã thoát 0, 1, 2;
  - in JSON, các tùy chọn đã gửi, token, độ trễ, chi phí; không in khóa;
  - phần không gọi mạng (đọc tham số, thu ảnh) tách thành hàm và có test;
  - **không** chạy thật.
- [ ] `tests/conftest.py` chặn kết nối socket cho mọi test. `tests/test_import_boundary.py` quét AST của `app/`: chỉ `app/llm/` được import `anthropic` hoặc `openai`.
- [ ] `pyproject.toml`:
  - thêm `anthropic>=1,<2` vào dependencies và `pillow` vào nhóm dev;
  - thêm `[tool.mypy]` với `python_version = "3.12"`, `strict = true`, plugin `pydantic.mypy`. Nếu mypy strict báo lỗi trong `app/schemas/generated.py`, thêm override `ignore_errors = true` cho module đó, không sửa file sinh ra;
  - `uv.lock` cập nhật theo.
- [ ] `.env.example` liệt kê đủ biến ở mục 5, khóa để trống.

## Lệnh kiểm thử

```bash
cd services/ai && uv sync && LLM_PROVIDER=fake uv run pytest -q && uv run ruff check . && uv run mypy app
```

## Cấm

- Gọi Anthropic hay AWS thật, kể cả chạy thử smoke.
- Đọc, in hay tạo file `.env`. Dùng tên biến `ANTHROPIC_API_KEY` trong code (chỉ được nhắc trong test kiểm rằng nó bị bỏ qua).
- Gửi `temperature`, `top_p`, `top_k`, hay ép `tool_choice`.
- Sửa `contracts/`, `docs/`, `services/ai/app/schemas/`, `services/ai/tests/contracts/`.
