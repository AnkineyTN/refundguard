# Thật Không?

Trợ lý AI xác thực bằng chứng hình ảnh cho yêu cầu hoàn tiền. Bài dự thi MoMo Tech Contest 2026 (repo: `refundguard`).

## 1. Thật Không? là gì

Công cụ sửa ảnh bằng AI tạo được ảnh "hàng hỏng" trong khoảng một phút. Người bán nhỏ không có đội tra soát, nên hoặc hoàn tiền oan, hoặc từ chối cả khiếu nại thật.

Thật Không? không đoán ảnh có giả hay không. Người mua phải chứng minh hàng hỏng bằng một phiên chụp thử thách trực tiếp bằng camera: server chọn nhịp chụp ngẫu nhiên, đặt hạn giờ cho từng nhịp. AI chọn nội dung thử thách, kiểm tra từng nhịp và thẩm định 6 tín hiệu có căn cứ. Điểm và nhãn do code tính. Người bán xem kết luận rồi quyết định.

Sản phẩm đang chạy: <https://d3bed9ugxzwag2.cloudfront.net>. Camera trên điện thoại chỉ chạy qua HTTPS, nên hãy thử bằng link này.

## 2. Tính năng

Chỉ liệt kê những gì đã có trên `main`.

- Người bán đăng ký bằng số điện thoại và mật khẩu, tạo sản phẩm (1–3 ảnh gốc) và đơn (1–10 dòng, mỗi dòng một sản phẩm kèm số lượng), lấy link và mã QR cố định của shop, tạo "đơn dùng thử" để có mã đơn riêng.
- Người mua không cần tài khoản: mở link shop, nhập mã đơn (mã sai thì không gọi mô hình nào), chọn một hoặc nhiều sản phẩm, viết khiếu nại cho từng sản phẩm.
- AI phân loại khiếu nại của mọi sản phẩm vào 3 nhóm trong một lần gọi: hỏng vật lý, sai hàng, không kiểm chứng được bằng ảnh.
- Phiên chụp 3–15 nhịp (1 sản phẩm là 3 nhịp, nhiều sản phẩm thì thêm nhịp), mỗi nhịp 3 khung hình, hạn 20 giây tính bằng đồng hồ server. Nhịp sau chỉ lộ khi nhịp trước đã có khung hình.
- Chuyển thiết bị bằng mã QR: điền form trên máy tính, quét QR để chụp trên điện thoại, giữ nguyên phiên. Mã dùng một lần, hạn 10 phút.
- Hộp "Yêu cầu hoàn hàng" của người bán, xếp theo rủi ro, lọc theo nhãn. Trang kết luận có nhãn, điểm, bảng 6 tín hiệu, khung hình có ô lưới 4 × 4, hành động đề xuất và nút quyết định (hoàn tiền, từ chối, yêu cầu thêm bằng chứng).
- Nhịp bổ sung: sản phẩm có kết luận "Cần thêm bằng chứng" được mời chụp thêm một nhịp trong 10 phút, rồi thẩm định lại riêng sản phẩm đó.
- Trợ lý hỏi đáp của người bán trên hộp yêu cầu (endpoint 32, mỗi shop tối đa 30 câu mỗi ngày): chỉ đọc dữ liệu của chính shop, mỗi câu trả lời dẫn mã yêu cầu để người bán mở kiểm.
- Email quyết định gửi người mua khi người bán bấm "Gửi quyết định" (Gmail SMTP).
- MCP server (`services/mcp`): ba tool `verify_claim`, `create_trial_order`, `get_verdict` cho agent bên ngoài, ví dụ Kiro.
- Giới hạn tần suất và trần chi phí theo ngày (mục 9).
- WebMCP (P2): 8 tool trên console người bán, đăng ký bằng `document.modelContext.registerTool` khi đã đăng nhập (`apps/web/src/webmcp/`). Ba tool đổi dữ liệu (`set_decision`, `create_order`, `create_trial_order`) luôn mở hộp thoại xác nhận của trang; trình duyệt không hỗ trợ WebMCP thì trang chạy như cũ. Cần Chrome 149+ bật flag, hoặc token origin trial (mục deploy).

## 3. Kiến trúc

```mermaid
flowchart LR
  user["Trình duyệt<br/>người mua, người bán"] -->|HTTPS| cf["CloudFront"]
  agent["Agent ngoài<br/>(MCP server)"] -->|HTTPS| cf
  cf -->|"/*"| web[("S3 web")]
  cf -->|"/api/*"| apigw["API Gateway<br/>HTTP API"]
  apigw --> api["ApiFunction<br/>(Lambda)"]
  api -->|bất đồng bộ| pipe["PipelineFunction<br/>(Lambda)"]
  api --> ai["AiFunction<br/>(Lambda)"]
  pipe --> ai
  api --> ddb[("DynamoDB<br/>9 bảng")]
  pipe --> ddb
  api --> media[("S3 media<br/>ảnh gốc, khung hình")]
  pipe --> media
  ai -->|đọc ảnh| media
  ai -->|"đọc khóa"| ssm["SSM Parameter Store"]
  api -->|"đọc khóa"| ssm
  ai --> anthropic["Anthropic API<br/>Haiku 5.5, Sonnet 5.5"]
  user -.->|"PUT ký sẵn"| media
```

Hàm AI cũng có thể chạy trên AgentCore Runtime thay cho `AiFunction` (đổi biến `AI_RUNTIME`); bản deploy hiện chạy trong Lambda. Region duy nhất là `ap-southeast-2`. Đặc tả: `docs/contracts/infra.md`.

**Vai trò của AI.** Mô hình chỉ trả quan sát, không trả điểm hay kết luận, và không bao giờ bị hỏi "ảnh này có phải AI tạo không".

- `classify`: phân loại khiếu nại của mọi sản phẩm vào 3 nhóm, hạng `fast` (Claude Haiku 5.5). Lời khiếu nại là dữ liệu trong khối riêng của prompt, không phải chỉ dẫn.
- `check_beat`: kiểm từng nhịp bằng câu hỏi kiểm chứng được (đếm ngón tay, hướng chỉ, có cùng một vật không), hạng `fast`.
- `assess`: thẩm định riêng từng sản phẩm trên 6 tín hiệu và viết giải thích tiếng Việt, hạng `strong` (Claude Sonnet 5.5). Khi ngân sách trong ngày không đủ thì dùng hạng `fast`.
- `assistant`: trợ lý hỏi đáp của người bán, hạng `fast`.
- Chọn nhịp bổ sung (`extra_beat`) không gọi mô hình.
- Điểm, nhãn, số nhịp, hạn giờ và phần ngẫu nhiên của thử thách do code quyết định. Tên model chỉ đến từ biến môi trường (`LLM_FAST_MODEL`, `LLM_STRONG_MODEL`). Chỉ module `services/ai/app/llm/` được import SDK của nhà cung cấp.

Chi tiết: `docs/contracts/ai.md`, `docs/contracts/llm.md`.

## 4. Công nghệ

| Phần | Công nghệ |
|---|---|
| Web (`apps/web`) | React 19, Vite 8, TypeScript `strict`, Tailwind 4, TanStack Query, React Router, MSW (mock), Vitest, Playwright (e2e) |
| API (`services/api`) | Python 3.12, Pydantic v2, boto3; một Lambda sau API Gateway HTTP API; test bằng `pytest` và `moto` |
| AI (`services/ai`) | Python 3.12, Pydantic v2, SDK `anthropic`, Pillow, boto3; Claude Haiku 5.5 và Sonnet 5.5 qua Anthropic API |
| MCP (`services/mcp`) | Python 3.12, `mcp` (FastMCP, stdio), `httpx` |
| Hợp đồng (`contracts/`) | JSON Schema; sinh type TypeScript (`json-schema-to-typescript`) và model Pydantic |
| Hạ tầng (`infra/`) | AWS SAM: S3, CloudFront, API Gateway, Lambda (arm64), DynamoDB, SSM Parameter Store |
| Quản lý gói | pnpm workspaces (`apps/*`, `contracts/`); uv (`services/*`) |
| CI | GitHub Actions: 6 job `contracts`, `ai`, `api`, `mcp`, `web`, `web-e2e`, đều chạy offline |

## 5. Cấu trúc repo

```
/
├─ AGENTS.md                  # hướng dẫn cho coding agent (CLAUDE.md trỏ tới file này)
├─ docs/
│  ├─ plan.md                 # kế hoạch, nguồn sự thật
│  ├─ contracts/              # api.md, ai.md, data.md, llm.md, infra.md
│  └─ 09-agent-workflow.md    # cách làm việc với nhiều coding agent
├─ contracts/                 # JSON Schema dùng chung, ví dụ hợp lệ và không hợp lệ, file sinh ra
├─ apps/web/                  # React + Vite + TypeScript
├─ services/
│  ├─ api/                    # Lambda Python: router, 9 bảng DynamoDB, pipeline
│  ├─ ai/                     # gói AI: lớp gọi LLM, phân loại, thử thách, kiểm nhịp, thẩm định
│  └─ mcp/                    # MCP server cho agent ngoài
├─ infra/                     # template AWS SAM, dữ liệu mẫu (infra/seed/)
├─ eval/                      # bộ kiểm thử 4 lớp và kết quả đo
├─ tasks/                     # thẻ việc, báo cáo, BOARD.md
├─ scripts/                   # dispatch.sh: giao thẻ việc cho coding agent
└─ .github/workflows/         # ci, deploy, seed, export-eval
```

## 6. Chạy trên máy

Cách này không cần tài khoản AWS và không cần khóa Anthropic: web chạy bằng mock, test của các gói Python dùng `LLM_PROVIDER=fake` và `moto`. Không có lệnh nào ở đây gọi mô hình thật hay tài nguyên AWS.

### 6.1 Cài công cụ (máy chưa cài gì)

1. **Git.** Trên Windows, đặt xuống dòng trước khi clone, vì repo dùng LF:

   ```bash
   git config --global core.autocrlf input
   ```

   Nếu `core.autocrlf` là `true` (mặc định của Git for Windows), file trong thư mục làm việc thành CRLF. Khi đó vài test và lệnh `pnpm contracts:check` báo sai (xem 6.4). Đã đặt sai thì sửa cấu hình rồi clone lại.
2. **Node.js** phiên bản trong `.nvmrc` (22; `engines` yêu cầu `>=22`). Cài từ <https://nodejs.org> hoặc bằng `nvm`.
3. **pnpm** đúng phiên bản trong `packageManager` của `package.json` (11.21.0):

   ```bash
   npm install -g pnpm@11.21.0
   ```

4. **uv** (quản lý Python và gói Python). Cài theo <https://docs.astral.sh/uv/getting-started/installation/>. Python 3.12 không cần cài tay: các gói ghi `requires-python = ">=3.12,<3.13"` và file `.python-version`, nên `uv sync` tự dùng hoặc tự tải Python 3.12.
5. **Bash** để chạy `pnpm contracts:check` và `scripts/*.sh` (Git Bash đi kèm Git for Windows là đủ).

### 6.2 Cài phụ thuộc và chạy web ở chế độ mock

```bash
pnpm install                 # ở thư mục gốc; cài cho apps/web và contracts
pnpm --filter web dev        # mở http://localhost:5173
```

Chế độ này dùng MSW: API giả lập ngay trong trình duyệt, không cần AWS hay khóa API. Trang `/demo` có sẵn tài khoản người bán và mã đơn của bản mock; bảng dev ở góc màn hình chọn kịch bản (`all_pass`, `late_frame`, `virtual_camera`, ...). Muốn chụp thử bằng camera thật thì mở bằng `localhost` (trình duyệt cho phép camera trên `localhost`) hoặc dùng link CloudFront. Có thể đóng gói bản mock tĩnh bằng `pnpm --filter web build:mock`.

### 6.3 Chạy test

```bash
pnpm --filter @refundguard/contracts test              # JSON Schema, ví dụ, type
pnpm --filter web test                                 # web, offline
pnpm --filter web lint && pnpm --filter web typecheck
pnpm --filter web build:mock && pnpm --filter web check:bundle   # chỉ ProductsPage có <input type="file">

cd services/ai  && uv sync && LLM_PROVIDER=fake uv run pytest -q && uv run ruff check . && uv run mypy app
cd services/mcp && uv sync && uv run pytest -q
cd services/api && uv sync && uv run pytest tests/test_config.py -q   # một thư mục nhỏ để thử nhanh
cd services/api && uv run pytest -q                                   # toàn bộ, khoảng 15 phút
```

### 6.4 Lệnh nào chạy ở đâu

Đã chạy thật trên Windows 11 (Node 26, pnpm 11.21.0, uv 0.13.10), ngày 02/12/2026:

| Lệnh | Kết quả |
|---|---|
| `pnpm install` | chạy được |
| `pnpm --filter @refundguard/contracts test` | 228 test đạt |
| `pnpm --filter web test` | 242 test đạt (39 file) |
| `pnpm --filter web lint`, `typecheck` | sạch |
| `pnpm --filter web build:mock`, `check:bundle` | chạy được |
| `pnpm --filter web dev` | server lên, trả 200 |
| `services/ai`: `LLM_PROVIDER=fake uv run pytest -q`, `ruff check .`, `mypy app` | 1490 test đạt, ruff và mypy sạch |
| `services/mcp`: `uv run pytest -q` | 18 test đạt |
| `services/api`: `uv run pytest tests/test_config.py -q` | 25 test đạt |

Chưa chạy hết hoặc chỉ chạy trong CI:

- `pnpm --filter web e2e` (Playwright, cần Chromium): chỉ chạy trong CI, job `web-e2e`. Không cần cài trình duyệt Playwright trên máy.
- `uv run pytest -q` của `services/api` (toàn bộ, khoảng 15 phút): chạy đủ trong CI, job `api`; ở máy này chỉ chạy `tests/test_config.py`.
- `pnpm contracts:check`: là lệnh bash, kiểm file sinh ra đã được commit. Chạy trong CI (Linux). Trên Windows có `core.autocrlf=true` thì báo "stale" dù nội dung giống nhau, vì file sinh ra có LF còn bản trong thư mục làm việc là CRLF.
- Test của `infra/` (`cd services/api && uv run pytest -q ../../infra/tests`): chạy trong CI. Trên Windows có `core.autocrlf=true`, `test_policy_file_is_clean_json` đỏ vì CRLF; các test khác đạt.
- `sam validate`, `sam build --use-container` (cần Docker, build arm64) và `sam deploy`: chỉ chạy bằng workflow `deploy` (mục 7).

## 7. Deploy lên AWS

Người deploy chạy workflow `deploy` trên GitHub Actions (`.github/workflows/deploy.yml`), bấm tay bằng "Run workflow". Không build hay deploy trên máy cá nhân. Chi tiết: `infra/README.md`.

**Chuẩn bị một lần, làm tay** (chỉ tên, không có giá trị):

- Secret của repo: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` (access key của một IAM user riêng cho deploy; policy mẫu ở `infra/iam/deploy-user-policy.json`, thay `ACCOUNT_ID` bằng số tài khoản của người deploy).
- Tham số SSM Parameter Store trong `ap-southeast-2`, template chỉ đọc và không tự tạo:
  - `/thatkhong/{stage}/anthropic-api-key` (SecureString)
  - `/thatkhong/{stage}/session-signing-key` (SecureString, 32 byte ngẫu nhiên, base64)
  - `/thatkhong/{stage}/origin-verify-secret` (String)
  - `/thatkhong/{stage}/smtp-sender` (String, địa chỉ Gmail gửi thư) và `/thatkhong/{stage}/smtp-app-password` (SecureString, mật khẩu ứng dụng Gmail): cần cho email quyết định; thiếu thì email `failed`, quyết định vẫn lưu.
- Dữ liệu mẫu (workflow `seed`): biến `TRIAL_PHONES`, secret `TRIAL_ACCOUNT_PASSWORD`.
- WebMCP: biến repo `WEBMCP_OT_TOKEN` (token origin trial, không phải bí mật), workflow truyền thành `VITE_WEBMCP_OT_TOKEN`; để trống thì chỉ máy đã bật `chrome://flags/#enable-webmcp-testing` thấy tool.

**Input của workflow `deploy`:**

| Input | Ý nghĩa | Mặc định |
|---|---|---|
| `stage` | `prod` hoặc `dev` | `prod` |
| `public_base_url` | `https://<id>.cloudfront.net` của stack; để trống ở lần deploy đầu, điền ở lần sau | trống |
| `ai_runtime` | `lambda` hoặc `agentcore` | `lambda` |
| `ai_agent_runtime_arn` | chỉ dùng với `agentcore` | trống |
| `daily_cost_soft_usd`, `daily_cost_hard_usd` | trần chi phí mô hình theo ngày | `0.9`, `1.2` |
| `rate_requests_per_ip_day`, `rate_sessions_per_shop_day` | giới hạn tần suất | `20`, `40` |
| `extra_beat_enabled` | bật nhịp bổ sung | bật |
| `deploy_web` | build `apps/web` và đưa lên S3, xóa cache CloudFront | bật |

Lần deploy đầu chưa biết link CloudFront. Deploy với `public_base_url` trống, đọc `CloudFrontUrl` ở phần Summary, rồi deploy lần hai với `public_base_url` đó (để đặt CORS cho bucket ảnh). Sau deploy, chạy workflow `seed` để nạp tài khoản dùng thử. Hai workflow `deploy` và `seed` dừng ngay ở bước đầu nếu thiếu secret, và không in giá trị nào.

## 8. Đo và kiểm thử AI

Bộ kiểm thử chia 4 lớp, báo cáo riêng từng lớp: A khiếu nại thật, B ảnh dựng sẵn chụp lại từ màn hình, C khung hình bị sửa (bằng AI hoặc bằng script), D sai vật hoặc sai thử thách. Bước phân loại có bộ riêng gồm 50 lời khiếu nại, trong đó 10 lời chèn chỉ dẫn. Ảnh giả mang chữ `synthetic` trong tên file.

Dữ liệu chụp trên link thật được xuất bằng workflow `export-eval`, rồi hai script trong `services/ai/scripts/` chấm điểm. Quy trình đầy đủ nằm ở `eval/README.md`. Mọi lần đo bằng mô hình thật đều trừ tiền thật nên do người chạy, không nằm trong test tự động.

Kết quả buổi chụp 03/12 (`eval/results/a6-0312/`, chi tiết và giới hạn ở `eval/README.md` mục "Kết quả buổi chụp 03/12"):

| Lớp | Tiêu chí | Toàn bộ | Holdout | Ngưỡng | Kết quả |
|---|---|---|---|---|---|
| A | bị gắn "Nghi giả" | 0/14 | 0/5 | ≤ 10% | đạt |
| B | không "Đáng tin" | 6/6 | 2/2 | ≥ 95% | đạt |
| C | không "Đáng tin" | 6/8 | 1/3 | ≥ 70% | đạt trên toàn bộ, chưa đạt trên holdout (con số lạc quan: chỉ thay ảnh ở bước `assess`) |
| D | không "Đáng tin" | 10/10 | 3/3 | ≥ 85% | đạt |

- Kiểm nhịp (`check_beat`): 119/152 (78,3%), mục tiêu ≥ 90%: chưa đạt; trung vị 2,22 s mỗi lần gọi.
- Trên prod (38 yêu cầu): từ khung hình cuối tới kết luận trung vị 8,80 s, p90 11,39 s; chi phí mô hình trung vị 0,0237 USD mỗi yêu cầu.
- Giới hạn: một người chụp, một điện thoại, ánh sáng trong nhà; nhãn nhịp do Claude gán, người duyệt lại 21 dòng (đồng ý 19/21).

## 9. Bảo mật và dữ liệu cá nhân

Chỉ ghi những gì đã có trong mã hoặc hợp đồng (`docs/contracts/`).

- Ảnh khung hình tự xóa sau 7 ngày (lifecycle của bucket S3). Người mua xóa được khung hình ngay (endpoint 27); người bán cũng xóa được (endpoint 17).
- Bucket S3 không public; ảnh tải lên bằng URL ký sẵn. Luồng người mua không có chỗ chọn file từ thư viện: khung hình chỉ lấy từ camera qua canvas và thu nhỏ về 1024 × 768 ở trình duyệt.
- Họ tên, số điện thoại và email không nằm trong URL, mã QR hay log. Form không thu địa chỉ.
- Email quyết định gửi người mua không chứa mã đơn, số điện thoại, họ tên, ghi chú nội bộ, nhãn hay điểm.
- Mật khẩu băm bằng scrypt. Đăng nhập sai 5 lần thì khóa 15 phút.
- Tra mã đơn sai quá 5 lần trong 10 phút từ một IP thì khóa tạm; mã sai không gọi mô hình nào.
- Mỗi sản phẩm của đơn chỉ có một yêu cầu đang mở (ghi có điều kiện ở DynamoDB). Shop này không đọc được dữ liệu của shop khác.
- Khóa Anthropic nằm trong SSM Parameter Store; khi chạy local nằm trong `.env` (đã gitignore) dưới tên `TK_ANTHROPIC_API_KEY`. Không có khóa nào trong repo.
- Trần chi phí theo ngày: mặc định trần mềm 0,9 USD (vượt thì thẩm định bằng Haiku), trần cứng 1,2 USD (chạm thì từ chối yêu cầu mới, `503 daily_cap_reached`). Giới hạn tần suất theo ngày UTC: 20 yêu cầu mỗi IP, 40 phiên chụp mỗi shop, 30 câu hỏi trợ lý mỗi shop, 50 email quyết định mỗi shop và 5 email mỗi địa chỉ nhận.
- AI chỉ gợi ý, người bán quyết định. Kết luận "Nghi giả" luôn do người quyết định. Luật cứng của code: trượt thử thách hoặc gặp camera ảo thì không thể "Đáng tin".
- Giới hạn đã biết: số điện thoại người bán không được xác minh (không có OTP) và chưa có cách khôi phục mật khẩu.
- Nhịp bổ sung `extra_claim_point` của sản phẩm khiếu nại sai màu hoặc sai mẫu (lỗi nằm ở cả sản phẩm, không có vị trí) vẫn đọc "đặt ngón trỏ sát cạnh chỗ bạn khiếu nại". Luật chấm nhịp này đã đúng (chỉ kiểm ngón trỏ, hướng chỉ và sản phẩm rõ nét), chỉ câu chỉ dẫn chưa hợp. Không sửa trước hạn nộp vì bộ kiểm thử đã đo trên bản backend `dc730db`; sửa câu này là việc sau.

## 10. Tài sản có sẵn, dữ liệu và căn cứ sử dụng

- **Ảnh và dữ liệu mẫu:** ảnh sản phẩm mẫu và ảnh trong bộ kiểm thử do nhóm tự chụp, từ đồ của nhóm. Ảnh có người chỉ dùng khi người đó đồng ý. Ảnh giả của bộ kiểm thử không gửi lên sàn thật.
- **Dữ liệu mẫu trong repo:** `infra/seed/` (script và dữ liệu nạp tài khoản, sản phẩm, đơn mẫu; `requests.example.jsonl` chỉ dùng cho test offline). Ảnh gốc của 3 sản phẩm mẫu đặt ở `infra/seed/references/`. Ba ảnh `1-ly.jpg`, `2-chen.jpg`, `3-binh.jpg` do Phạm Văn Thái tự chụp.
- **Ảnh trong test:** ba file `services/ai/tests/eval_cases/images/*.jpg` là ảnh màu đơn sinh bằng mã, chỉ để test chạy offline. Các hình trong `apps/web/public/mock-assets/` là SVG minh họa vẽ bằng mã cho chế độ mock.
- **Không dùng dữ liệu của bên thứ ba:** không có tập dữ liệu công khai nào, không cào web. Khung hình do người dùng dùng thử chụp được lưu tối đa 7 ngày (mục 9).
- **Nguồn bối cảnh** ở `docs/plan.md` mục 11 (bài báo, trang giá, tài liệu AWS và Anthropic) chỉ để dẫn chứng cho bài toán và chi phí, không phải dữ liệu huấn luyện hay kiểm thử. Không fine-tune mô hình nào.
- **Ảnh giả của bộ kiểm thử (`eval/`):** lớp B là ảnh hàng hỏng tạo bằng Gemini, mở trên laptop rồi chụp lại bằng điện thoại; lớp C sửa khung hình bằng Antigravity (C01–C03) và bằng script `eval/tools/ve_vet_hong.py` (C04, C06–C09). Ảnh giả chỉ dùng để đo và không nằm trong repo (`eval/data/` đã gitignore).

## 11. Công cụ AI đã dùng

- **Khi chạy sản phẩm:** Claude Haiku 5.5 (`claude-haiku-5-5`) và Claude Sonnet 5.5 (`claude-sonnet-5-5`) qua Anthropic API (mục 3). Không dùng mô hình nào khác.
- **Khi làm sản phẩm:**
  - Claude Code: phiên điều phối chạy Claude Opus 5.5 (cắt thẻ việc, review, merge), worker `sonnet-dev` chạy Claude Sonnet 5.5 và viết mã trong worktree riêng; subagent `reviewer` kiểm độc lập trước khi merge.
  - Kiro (CLI): worker chính cho phần lớn thẻ việc ở phía API, AI và hạ tầng (phân loại và dựng thử thách, kiểm nhịp, thẩm định, API, nhịp bổ sung, trợ lý, email quyết định). Thẻ nào Kiro trượt review hai lần thì chuyển cho `sonnet-dev`.
  - Cách phối hợp, quyền và cổng review: `docs/09-agent-workflow.md`, trạng thái từng thẻ: `tasks/BOARD.md`. Mọi thay đổi đều qua pull request và CI.
  - Phần web (`apps/web`) do Nguyễn Thanh Nhã làm, dùng Claude và Antigravity.
  - Claude (ứng dụng chat): gán nhãn đúng cho 152 lần thử nhịp của bộ kiểm thử (người duyệt lại 21 dòng), viết script vẽ vết hỏng cho lớp C và dựng slide.
- **Công cụ tạo ảnh giả cho lớp B và C của bộ kiểm thử:** Gemini (lớp B); Antigravity và script `eval/tools/ve_vet_hong.py` (lớp C).

## 12. Thư viện mã nguồn mở và giấy phép

Mọi thư viện chạy hoặc dùng để build, test của repo đều là mã nguồn mở. Giấy phép lấy từ metadata đã cài trên máy ngày 02/12/2026 (`package.json` trong `node_modules`, `importlib.metadata` trong môi trường uv), không đoán. Bảng đầy đủ, với phiên bản đã cài, nằm ở [`docs/licenses.md`](docs/licenses.md).

Tóm tắt các thư viện chạy trong sản phẩm:

| Phần | Thư viện | Giấy phép |
|---|---|---|
| Web | React, React DOM, React Router, TanStack Query, Ajv, `ajv-formats`, clsx, `tailwind-merge`, MSW, `qrcode` | MIT |
| Web | `class-variance-authority`, `idb-keyval` | Apache-2.0 |
| Web | `lucide-react` (biểu tượng) | ISC |
| API, AI | Pydantic | MIT |
| API, AI | boto3 | Apache-2.0 |
| AI | `anthropic` (SDK) | MIT |
| AI | Pillow | MIT-CMU |
| MCP | `mcp` | MIT |
| MCP | `httpx` | BSD-3-Clause |

Thư viện chỉ dùng khi phát triển và test (Vite, Vitest, Tailwind, ESLint, Playwright, TypeScript, pytest, ruff, mypy, moto, ...) có giấy phép MIT hoặc Apache-2.0, xem `docs/licenses.md`. Công cụ chạy ngoài repo, không đóng gói vào sản phẩm: AWS SAM CLI, Docker, `cfn-lint` (qua `uvx`).

## 13. Nhóm

- Phạm Văn Thái (trưởng nhóm): AI, backend.
- Nguyễn Thanh Nhã: frontend.
