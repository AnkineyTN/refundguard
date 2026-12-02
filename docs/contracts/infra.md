# Hạ tầng (quyết định cho C1)

Cập nhật: 02/12/2026 (E1: SMTP cho email quyết định; trước đó 29/11/2026, T00). Nguồn: `docs/plan.md` mục 4, 5 và việc C1, C4. Phần này chốt công cụ, tên và ràng buộc. Template cụ thể do C1b viết.

## 1. Công cụ và region

- **Hạ tầng dạng mã:** AWS SAM. Template nằm ở `infra/template.yaml`, cấu hình ở `infra/samconfig.toml`.
- **Region:** `ap-southeast-2` (Sydney) cho mọi tài nguyên; riêng CloudFront là dịch vụ toàn cầu. Tài khoản là kiểu "project", gói Free: AWS gán region theo quốc gia và không cho đổi.
- **Không dùng Lambda@Edge và WAF:** hai dịch vụ này không có trong Free Tier của kiểu tài khoản này.
- **Xác thực deploy:** workflow GitHub Actions dùng access key của một IAM user riêng, lưu trong secret `AWS_ACCESS_KEY_ID` và `AWS_SECRET_ACCESS_KEY` (SCP của tài khoản chặn `iam:*Provider*`, nên không tạo được identity provider cho GitHub). Quyền của user nằm ở `infra/README.md`.
- **Stack:** `thatkhong-{stage}`, với `stage` là `prod` (có thể thêm `dev`). Tên tài nguyên có tiền tố `tk-{stage}-`.
- **Tên miền:** dùng tên mặc định `*.cloudfront.net`, nên không cần chứng chỉ ACM hay Route 53.

## 2. Sơ đồ

```
Trình duyệt ─HTTPS─> CloudFront
  ├─ /*      -> S3 bucket web (OAC); đường dẫn không có đuôi file trả /index.html
  └─ /api/*  -> API Gateway HTTP API (ANY /api/{proxy+}) -> ApiFunction
ApiFunction ─Event─> PipelineFunction
ApiFunction, PipelineFunction ─invoke─> AiFunction        (AI_RUNTIME=lambda)
                              └────────> AgentCore Runtime (AI_RUNTIME=agentcore)
ApiFunction, PipelineFunction -> DynamoDB tk-{stage}-*, S3 media
ApiFunction ─SMTP, cổng 587─> smtp.gmail.com   (email quyết định, E1)
AiFunction / AgentCore -> S3 media (chỉ đọc), Anthropic API (khóa trong SSM)
Trình duyệt ─PUT ký sẵn─> S3 media (CORS)
```

## 3. Hàm Lambda

Mọi hàm chạy Python 3.12 trên arm64.

| Hàm | Mã | Handler | Gọi bởi | Timeout | Bộ nhớ |
|---|---|---|---|---|---|
| `ApiFunction` | `services/api` | `app.main.handler` | HTTP API | 29 giây | 512 MB |
| `PipelineFunction` | `services/api` | `app.pipeline.handler` (C3) | `ApiFunction`, bất đồng bộ, `MaximumRetryAttempts: 0` | 900 giây (một yêu cầu 10 món gọi `assess` 10 lần) | 512 MB |
| `AiFunction` | `services/ai` | `app.entrypoint.handler` (A5) | `ApiFunction`, `PipelineFunction`, đồng bộ | 90 giây | 1024 MB |

**API Gateway:**

- HTTP API với route `ANY /api/{proxy+}` và stage `$default`, tức không có tên stage. Router của `ApiFunction` khớp trên `rawPath`; stage có tên sẽ thêm tiền tố `/<stage>` vào `rawPath`, và mọi route trả 404.
- `ORIGIN_VERIFY_SECRET` bắt buộc ở mọi stage đã deploy. `STAGE` khác `local` mà biến này rỗng thì `ApiFunction` từ chối mọi request (`500 internal_error`) và ghi log lỗi cấu hình.

**Biến môi trường:**

- `ApiFunction`, `PipelineFunction`: `STAGE`, `TABLE_PREFIX`, `MEDIA_BUCKET`, `PUBLIC_BASE_URL`, `SESSION_KEY_PARAM`, `ORIGIN_VERIFY_SECRET`, `AI_RUNTIME`, `AI_FUNCTION_NAME`, `AI_AGENT_RUNTIME_ARN`, `PIPELINE_FUNCTION_NAME`, `DAILY_COST_SOFT_USD` (0,9), `DAILY_COST_HARD_USD` (1,2). Hai biến này lấy từ tham số stack `DailyCostSoftUsd` và `DailyCostHardUsd`.
- `ApiFunction` đặt thêm từ tham số stack: `RATE_REQUESTS_PER_IP_DAY` (20, tham số `RateRequestsPerIpDay`), `RATE_SESSIONS_PER_SHOP_DAY` (40, tham số `RateSessionsPerShopDay`) và (P1) `RATE_ASSISTANT_PER_SHOP_DAY` (30, tham số `RateAssistantPerShopDay`: số câu mỗi shop được hỏi trợ lý mỗi ngày UTC, endpoint 32).
- Công tắc nhịp bổ sung P1 (cả hai hàm Lambda đều đọc): `EXTRA_BEAT_ENABLED` (`true` hoặc `false`, mặc định `false`), lấy từ tham số stack `ExtraBeatEnabled`. `EXTRA_BEAT_WINDOW_S` (600) là hằng số trong code, không phải biến môi trường (`api.md` mục 6).
- `ApiFunction` đọc thêm `APP_VERSION`: phiên bản trả trong `GET /api/health`, mặc định `0.1.0`, tối đa 40 ký tự.
- **Email quyết định (E1, E2; `ApiFunction`).** Template đặt các biến này, biến mới phải có cả trong `services/api/.env.example`; `config.py` đọc cùng danh sách (`tests/test_decision_email_infra.py` đối chiếu cả hai với dòng này):
  - `SMTP_HOST` (`smtp.gmail.com`), `SMTP_PORT` (`587`, STARTTLS);
  - `SMTP_SENDER_PARAM` (`/thatkhong/{stage}/smtp-sender`), `SMTP_PASSWORD_PARAM` (`/thatkhong/{stage}/smtp-app-password`): tên tham số SSM, không phải giá trị;
  - `EMAIL_SENDING_ENABLED` (`true` khi deploy; stage `local` luôn coi là tắt dù biến thế nào, khi đó bản ghi email chỉ lưu với `status: not_sent`);
  - `RATE_EMAILS_PER_SHOP_DAY` (50), `RATE_EMAILS_PER_RECIPIENT_DAY` (5): giới hạn tần suất theo ngày UTC (`api.md` mục 2).
  - Lambda gọi ra internet cổng 587: không cần VPC hay NAT, vì `ApiFunction` chạy ngoài VPC. Mỗi lần thử gửi có **hạn tổng 6 giây theo đồng hồ** cho cả lần thử (không phải `timeout=` của từng thao tác socket), tối đa 2 lần thử, và chỉ thử lại khi lỗi xảy ra trước lúc gửi xong thân thư (`api.md`, "Email quyết định cho người mua"). Không mở lần thử 2 nếu thời gian còn lại của Lambda không đủ, để (15) nằm trong timeout 29 giây của `ApiFunction`. Log của bước gửi không ghi địa chỉ hay câu trả lời của SMTP.
  - Google có thể chặn đăng nhập từ IP của AWS: khi đó email `failed` với `smtp_auth`, quyết định vẫn lưu và người bán vẫn xem được nội dung.
- Biến tùy chọn, có giá trị mặc định trong code nên template không cần đặt: `ASSESS_CONCURRENCY` (3: số lời gọi `assess` chạy cùng lúc trong `PipelineFunction`); `COST_EST_CHECK_BEAT_MICROS` (500), `COST_EST_ASSESS_STRONG_MICROS` (25000), `COST_EST_ASSESS_FAST_MICROS` (1500): ước tính chi phí ở bước gửi yêu cầu (`api.md`). A1 chỉnh các con số này theo số đo thật. `AI_INVOKE_TIMEOUT_S` (25: số giây `ApiFunction` chờ hàm AI trả lời, nằm trong 29 giây của API Gateway; mặc định đọc từ `app/config.py`). `RATE_IMAGES_PER_SHOP_DAY` (60): giới hạn tần suất theo ngày UTC (`api.md` mục 2).
- `AiFunction`: `LLM_PROVIDER=anthropic`, `LLM_FAST_MODEL=claude-haiku-5-5`, `LLM_STRONG_MODEL=claude-sonnet-5-5`, các biến `LLM_*` khác theo `llm.md` (kể cả `LLM_MAX_TOKENS_ASSISTANT` = 1024 cho chế độ `assistant`), `ANTHROPIC_KEY_PARAM`, `MEDIA_BUCKET`, `HIGH_VALUE_ORDER_VND` (1.000.000).

**IAM, quyền vừa đủ:**

- `ApiFunction`:
  - DynamoDB CRUD trên `table/tk-{stage}-*`;
  - S3 `GetObject`, `PutObject`, `DeleteObject`, `ListBucket` trên bucket media;
  - `lambda:InvokeFunction` cho `AiFunction` và `PipelineFunction`;
  - `bedrock-agentcore:InvokeAgentRuntime` khi dùng AgentCore;
  - `ssm:GetParameter` cho khóa phiên;
  - (E1, E2) `ssm:GetParameter` trên đúng hai ARN `/thatkhong/{stage}/smtp-app-password` và `/thatkhong/{stage}/smtp-sender`. Không cần `kms:Decrypt`, như khóa Anthropic: SecureString dùng khóa AWS managed mặc định.
- `PipelineFunction`: giống `ApiFunction`, trừ quyền gọi chính nó.
- `AiFunction`: S3 `GetObject` trên `frames/*` và `references/*`; `ssm:GetParameter` cho khóa Anthropic.

## 4. CloudFront

- **Hai origin:** bucket web (qua OAC) và API Gateway (chỉ HTTPS).
- **Behavior `/api/*`:**
  - Cache policy `CachingDisabled`.
  - Origin request policy riêng: chuyển mọi header của người xem trừ `Host`, mọi cookie, mọi query string, cộng header `CloudFront-Viewer-Address`.
  - Cho mọi method.
  - Header tùy chỉnh `X-Origin-Verify`, giá trị lấy từ `{{resolve:ssm:/thatkhong/{stage}/origin-verify-secret}}`.
- **Behavior mặc định:** bucket web, `CachingOptimized`. Một CloudFront Function đổi đường dẫn không có đuôi file (`/s/...`, `/h`, ...) thành `/index.html`.
- **Response headers policy:** HSTS, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(self)`.
- HTTP chuyển hướng sang HTTPS.

## 5. S3

- Bucket media theo `data.md` mục 3: riêng tư, Block Public Access, SSE-S3, lifecycle xóa `frames/` sau 7 ngày, CORS cho `PUT` từ `PUBLIC_BASE_URL`.
- Bucket web chỉ CloudFront đọc được (OAC).

## 6. SSM Parameter Store

C1a tạo bằng tay; các tham số này không nằm trong template.

| Tên | Kiểu | Dùng cho |
|---|---|---|
| `/thatkhong/{stage}/anthropic-api-key` | SecureString | Khóa Anthropic dành riêng cho sản phẩm, đọc bởi `AiFunction` hoặc AgentCore |
| `/thatkhong/{stage}/session-signing-key` | SecureString | Ký cookie, băm IP và số điện thoại. Giá trị là 32 byte ngẫu nhiên dạng base64, ví dụ tạo bằng `openssl rand -base64 32`; API giải mã và đòi đúng 32 byte, sai thì từ chối mọi request |
| `/thatkhong/{stage}/origin-verify-secret` | String | CloudFront gắn header, `ApiFunction` so khớp |
| `/thatkhong/{stage}/smtp-app-password` | SecureString | (E1) Mật khẩu ứng dụng của tài khoản Gmail riêng của sản phẩm, để `ApiFunction` gửi email quyết định qua `smtp.gmail.com:587`. Thái tự tạo |
| `/thatkhong/{stage}/smtp-sender` | String | (E1) Địa chỉ Gmail gửi (đồng thời là tên đăng nhập SMTP). Thái tự tạo |

## 7. Build và deploy

- **Không đóng gói thẳng trên Windows.** Lambda chạy arm64 và có thư viện native, ví dụ `pydantic-core` (extension Rust). Build trên Windows sẽ lấy wheel của Windows, và Lambda lỗi ngay khi import. Chỉ build và deploy bằng một trong hai cách:
  - GitHub Actions trên `ubuntu-latest`: workflow deploy do C1b viết, người bấm chạy (`workflow_dispatch`);
  - `sam build --use-container -t infra/template.yaml`: dùng image build của SAM cho Python 3.12 arm64, cần Docker.
- **Gói Python** lấy từ `uv.lock` của từng service, ví dụ `uv export --frozen --no-dev --no-emit-project -o requirements.txt` ngay lúc build. C1b chọn cách nối với SAM: `requirements.txt` sinh lúc build, hoặc `BuildMethod: makefile`.
- **Tham số chi phí và tần suất** (`Type: String`, workflow `deploy` luôn truyền cả bốn): `DailyCostSoftUsd` (`"0.9"`), `DailyCostHardUsd` (`"1.2"`), `RateRequestsPerIpDay` (`"20"`), `RateSessionsPerShopDay` (`"40"`). Ngày chụp bộ kiểm thử, deploy với 3 / 4 / 100 / 100 (workflow từ chối trần cứng trên 10 USD hoặc trần mềm cao hơn trần cứng). **Phải deploy lại với giá trị mặc định trước 04/12.**
- **Tham số nhịp bổ sung:** `ExtraBeatEnabled` (`Type: String`, `AllowedValues: ["true", "false"]`, mặc định `"true"`), input `extra_beat_enabled` của workflow `deploy` (boolean, mặc định `true`); workflow luôn truyền tham số này và in giá trị trong summary. Web đã hỗ trợ nhịp bổ sung (A7a4, PR #30), nên bật mặc định; bỏ chọn input khi deploy để tắt.
- **Kiểm template:** `sam validate --lint -t infra/template.yaml`.
- **Deploy do người làm** (`docs/09-agent-workflow.md`): `sam deploy --config-file infra/samconfig.toml`. Agent không chạy `sam deploy` hay các lệnh `aws`.

## 8. AgentCore và phương án lùi

- AgentCore chỉ làm sau cổng P0. P0 chạy hàm AI trong Lambda (`AI_RUNTIME=lambda`). Lúc bắt đầu làm AgentCore, kiểm AgentCore Runtime có ở `ap-southeast-2` hay không (tài khoản bị gán region này, không đổi được). A5 deploy bằng AgentCore CLI; người chạy lệnh deploy.
- Nếu không có, hoặc tới tối 30/11 vẫn chưa deploy được: đặt `AI_RUNTIME=lambda` để dùng `AiFunction`, cùng mã và cùng payload (`ai.md` mục 1).

## 9. Ngân sách

- AWS Budgets cảnh báo ở 10, 25 và 50 USD (C1a).
- Anthropic: nạp trước 17 USD, không bật tự nạp lại. Trần theo ngày nằm ở `data.md` (bộ đếm `cost#<ngày>`).
