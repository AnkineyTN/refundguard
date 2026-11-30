# Báo cáo C1b

## Đã làm gì

- `infra/template.yaml`: 9 bảng DynamoDB, 2 bucket S3 (media, web), 3 hàm Lambda, HTTP API (`$default`, không giới hạn tốc độ), CloudFront (OAC, CloudFront Function, policy header phản hồi, origin request policy managed), 9 output.
- `PublicBaseUrl` là tham số, không đọc từ distribution, nên không có vòng phụ thuộc. Cách làm hai lần deploy ghi ở `infra/README.md`.
- `infra/samconfig.toml` (`default`, `prod`, `dev`), `infra/scripts/export-requirements.sh` (sinh `requirements.txt` từ `uv.lock`), `infra/README.md`.
- `.github/workflows/deploy.yml`: chỉ `workflow_dispatch`, OIDC, biến repo `AWS_DEPLOY_ROLE_ARN`, `sam build --use-container` rồi `sam deploy`.
- `infra/tests/test_template.py`: 21 test offline đối chiếu template với `tables.py`, `config.py` và `infra.md`.
- `.gitignore`: thêm `.aws-sam/` và hai `requirements.txt` sinh ra.

## File đã sửa

`infra/template.yaml`, `infra/samconfig.toml`, `infra/README.md`, `infra/scripts/export-requirements.sh`, `infra/tests/test_template.py`, `.github/workflows/deploy.yml`, `.gitignore`, `tasks/C1b.report.md`

## Lệnh kiểm thử đã chạy

- `uvx cfn-lint infra/template.yaml`: không in cảnh báo hay lỗi.
- `uvx --with pyyaml --with pytest pytest infra/tests`: `21 passed`.
- `bash infra/scripts/export-requirements.sh`: chạy được cho cả hai service (file sinh ra đã xóa).
- Chưa chạy `sam validate` và `sam build` (máy này không có `sam` và Docker; không được chạy lệnh AWS).

## Tiêu chí nghiệm thu

- [x] cfn-lint sạch.
- [x] Test đối chiếu 9 bảng (tên, PK, SK, TTL, billing) với `tables.py`, chạy đạt.
- [x] Không resource public: 2 bucket bật Block Public Access, chặn HTTP thường; web bucket chỉ cho CloudFront đọc qua OAC; API Gateway chỉ dùng qua CloudFront (header `X-Origin-Verify`), `ApiFunction` kiểm header.
- [x] IAM đúng danh sách ở `infra.md` mục 3. Các statement trong template không có `*` ở action hay cả resource. SAM tự gắn managed policy `AWSLambdaBasicExecutionRole` vào cả 3 role; policy này cấp `logs:CreateLogGroup`, `logs:CreateLogStream`, `logs:PutLogEvents` trên `Resource: "*"`. Các wildcard ở cuối ARN đã giới hạn phạm vi: `table/tk-{stage}-*`, `${MediaBucket.Arn}/*`, `frames/*`, `references/*`, `runtime-endpoint/*`.
- [x] `infra/README.md` có deploy lần đầu, lệnh build/deploy, cách tải web lên.
- [x] Không khóa, mật khẩu, account ID hay ARN thật (test quét các file).
- [x] Phần cần người làm ghi bên dưới.

## Chỗ khác với `infra.md`

- Origin request policy của `/api/*` là managed `Managed-AllViewerExceptHostHeader` (`b689b0a8-53d0-40ab-baf2-68738e2966ac`), đúng `infra.md` mục 4. Người deploy kiểm sau lần deploy đầu rằng `CloudFront-Viewer-Address` tới được Lambda; nếu không, API dùng IP của edge và khóa tra mã theo IP khóa chung mọi người (đã ghi trong README).
- `bedrock-agentcore:InvokeAgentRuntime` chỉ được cấp khi tham số `AiAgentRuntimeArn` khác rỗng, với đúng ARN đó, để tránh resource `*`.
- `ORIGIN_VERIFY_SECRET` lấy bằng `{{resolve:ssm:...}}` lúc deploy nên nằm trong cấu hình hàm và header CloudFront (như `infra.md` mô tả, tham số kiểu String).
- Thêm lifecycle hủy upload dở của bucket media; `infra.md` không yêu cầu. Không đặt giới hạn tốc độ HTTP API (theo IP và theo shop là việc của C4).
- CORS bucket media: `prod` chỉ cho `PublicBaseUrl`, và bỏ hẳn CORS khi `PublicBaseUrl` rỗng; `http://localhost:5173` chỉ có ở `dev`.
- `PublicBaseUrl` và `AiAgentRuntimeArn` có `AllowedPattern` (rỗng, hoặc URL https không có `/` cuối, hoặc ARN AgentCore Runtime).
- `deploy.yml` chỉ truyền `PublicBaseUrl=` và `AiAgentRuntimeArn=` khi input khác rỗng (SAM CLI từ chối giá trị rỗng).
- `export-requirements.sh` giữ hash (bỏ `--no-hashes`).
- Gói Lambda lấy cả thư mục `services/api/` và `services/ai/` nên chứa thêm test và `pyproject.toml` (vô hại).
- `app.pipeline.handler` (C3) và `app.entrypoint.handler` (A5) chưa có: hàm deploy được nhưng lỗi khi gọi tới khi hai việc đó xong.

## Phần cần người làm

- Tạo 3 tham số SSM (C1a), deploy, điền `PublicBaseUrl`, deploy lại.
- Tạo role IAM OIDC cho GitHub Actions và đặt biến repo `AWS_DEPLOY_ROLE_ARN`.
- Chạy `sam validate --lint` và `sam build --use-container` (cần `sam` và Docker); kiểm AgentCore Runtime ở `ap-southeast-1`.

## Cần điều phối quyết định

- `.github/workflows/ci.yml` không nằm trong phạm vi thẻ nên chưa có job chạy `infra/tests`. Có thể thêm bằng thẻ riêng.
