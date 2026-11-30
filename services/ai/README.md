# services/ai

Gói Python của hàm AI (`classify`, `check_beat`, `assess`). Hợp đồng ở `docs/contracts/ai.md`, `llm.md`, `infra.md`.

## Chạy hàm AI

Cả hai đường chạy dùng chung một mã: `app/entrypoint.py` (`handle` là hàm thuần, `serve` gắn phần khởi động, `handler` là handler của Lambda). Request và response là phong bì JSON của `ai.md` mục 2. Mọi lỗi trả `AiErrorResponse`, không ném ra ngoài.

> **Trạng thái:** các lệnh dưới đây chưa được chạy thử. Agent làm A5 không chạy `aws`, `sam` hay `agentcore` và không gọi Anthropic. Chỉ phần chạy local với `LLM_PROVIDER=fake` và test offline đã chạy.

### Biến môi trường

Giống `AiFunction` trong `infra.md` mục 3:

| Biến | Ghi chú |
|---|---|
| `LLM_PROVIDER` | `anthropic` khi deploy; `fake` để chạy thử |
| `LLM_FAST_MODEL`, `LLM_STRONG_MODEL`, các biến `LLM_*` khác | theo `llm.md` |
| `ANTHROPIC_KEY_PARAM` | tên tham số SSM SecureString chứa khóa, ví dụ `/thatkhong/dev/anthropic-api-key` |
| `MEDIA_BUCKET` | bucket ảnh; chỉ bắt buộc khi `LLM_PROVIDER=anthropic`; hàm chỉ đọc `frames/*` và `references/*` |
| `HIGH_VALUE_ORDER_VND` | mặc định 1000000 |

Khóa Anthropic chỉ được đọc từ SSM một lần mỗi container (`GetParameter`, `WithDecryption=True`). Không đặt `ANTHROPIC_API_KEY` và không đặt khóa vào biến môi trường. Khởi động lỗi thì mọi request trả `internal_error` và log một dòng `startup_failed`; request sau thử khởi động lại. Logger `botocore`, `boto3`, `urllib3` luôn ở WARNING, bất kể `LOG_LEVEL`, vì `botocore` ghi cả nội dung phản hồi của SSM ở mức DEBUG. Logger `app` theo `LOG_LEVEL`, mặc định INFO.

### Chạy thử local (không gọi mô hình, không gọi AWS)

`classify` với mô hình giả cần một thư mục fixture (`FAKE_LLM_FIXTURES`, xem `llm.md` mục 4); không có thì mô hình giả báo `llm_config` và `classify` tự lùi (`source: "fallback"`). Để có một câu trả lời đầy đủ, chạy test:

```bash
cd services/ai
uv sync
LLM_PROVIDER=fake uv run pytest tests/entrypoint -q
```

Gọi `handle` trực tiếp với mô hình giả và ảnh trong bộ nhớ:

```bash
cd services/ai
LLM_PROVIDER=fake uv run python - <<'PY'
import json
from app.entrypoint import handle
from app.llm import build_llm_runner

class NoFrames:
    def read(self, s3_key: str) -> bytes:
        raise OSError("no frames in a local run")

request = json.load(open("../../contracts/examples/valid/ai_classify_request.docs.json", encoding="utf-8"))
print(json.dumps(handle(request, runner=build_llm_runner(), frames=NoFrames()), ensure_ascii=False)[:600])
PY
```

### Lambda `AiFunction`

Handler `app.entrypoint.handler`, đã khai trong `infra/template.yaml`. Sau khi người deploy `sam deploy`, gọi thử với payload ví dụ (response nằm trong `out.json`):

```bash
aws lambda invoke --function-name <AiFunction> --cli-binary-format raw-in-base64-out \
  --payload fileb://contracts/examples/valid/ai_classify_request.docs.json out.json
```

Gói Lambda không chứa `bedrock-agentcore` (nhóm `agentcore` của `pyproject.toml` không được cài mặc định).

### AgentCore Runtime

Entrypoint: `app/agentcore_app.py` (`BedrockAgentCoreApp`, cổng 8080, `POST /invocations`, `GET /ping`). Cần nhóm phụ thuộc `agentcore`:

```bash
cd services/ai
uv sync --group agentcore
uv run --group agentcore python -m app.agentcore_app      # chạy local; cần biến môi trường ở trên
curl -s -X POST localhost:8080/invocations -H 'content-type: application/json' \
  -d @../../contracts/examples/valid/ai_classify_request.docs.json
```

Deploy bằng AgentCore CLI (người deploy chạy; tên lệnh và cờ cần đối chiếu với bản CLI đang cài):

```bash
agentcore configure --entrypoint app/agentcore_app.py --region ap-southeast-2
agentcore launch --env LLM_PROVIDER=anthropic --env LLM_FAST_MODEL=... --env LLM_STRONG_MODEL=... \
  --env ANTHROPIC_KEY_PARAM=/thatkhong/<stage>/anthropic-api-key --env MEDIA_BUCKET=<bucket> \
  --env HIGH_VALUE_ORDER_VND=1000000
agentcore invoke '{"schema_version":"1.0","mode":"classify","input":{...}}'
```

Vai trò thực thi của runtime cần đúng hai quyền, như `AiFunction`:

- `s3:GetObject` trên `arn:aws:s3:::<bucket>/frames/*` và `arn:aws:s3:::<bucket>/references/*`;
- `ssm:GetParameter` trên tham số khóa Anthropic (C1a dùng khóa mặc định `aws/ssm` nên không cần `kms:Decrypt`).

Sau khi deploy, đặt `AI_RUNTIME=agentcore` và `AI_AGENT_RUNTIME_ARN` cho `ApiFunction` và `PipelineFunction`.

### Lùi về Lambda

Nếu AgentCore không dùng được ở `ap-southeast-2` hoặc chưa deploy được tới 30/11 (`infra.md` mục 8): đặt `AI_RUNTIME=lambda` (và `AI_FUNCTION_NAME`) cho `ApiFunction` và `PipelineFunction`. Cùng mã, cùng payload; không đổi gì ở `services/api`.
