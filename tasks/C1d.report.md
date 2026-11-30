# C1d báo cáo

## Đã làm gì

- Đổi mọi `ap-southeast-1` thành `ap-southeast-2`: `AGENTS.md`, `docs/contracts/infra.md`, `docs/plan.md` (nguyên tắc 6, có lý do tài khoản kiểu "project", gói Free, AWS gán Sydney), `infra/`, `services/api` (`DEFAULT_REGION`, `.env.example`, test), `services/ai` (README, test), URL mẫu trong `contracts/examples/valid/`.
- `deploy.yml` và `seed.yml`: bỏ OIDC (`id-token`, `role-to-assume`, `AWS_DEPLOY_ROLE_ARN`); dùng `secrets.AWS_ACCESS_KEY_ID` và `secrets.AWS_SECRET_ACCESS_KEY`, `aws-region: ap-southeast-2`, `mask-aws-account-id: true` ở cả hai. Thêm bước đầu "Check the AWS secrets" (secret qua `env:`, dừng nếu rỗng, không in giá trị). Phần còn lại giữ nguyên.
- `infra/README.md` mục "GitHub Actions" viết lại cho access key (IAM user riêng, 2 secret, danh sách quyền, lưu ý an toàn, xóa key sau 11/12) và ghi stack không dùng Lambda@Edge hay WAF. `infra/seed/README.md` đổi sang 2 secret.
- `docs/contracts/infra.md`: mục 1 (region, không Lambda@Edge/WAF, xác thực deploy) và mục 8 (AgentCore chỉ sau cổng P0, P0 dùng Lambda, kiểm AgentCore ở `ap-southeast-2` lúc đó).
- Test: sửa test deploy (`..._uses_access_key_secrets`) và test seed (`test_credentials_are_the_access_key_secrets_like_deploy_yml`, thêm `test_a_missing_aws_secret_stops_the_run_first`); thêm test template không có `AWS::WAFv2::*`, `WebACLId`, `LambdaFunctionAssociations`; thêm test `samconfig.toml` có `region = "ap-southeast-2"` ở `default`, `dev`, `prod`.

## File đã sửa

Chỉ các đường dẫn trong mục "Được sửa" của thẻ; `contracts/generated/*` không có trong commit (chúng không chứa URL mẫu, git chỉ báo đổi do cảnh báo CRLF của Windows). Vòng 1 thêm `infra/iam/deploy-user-policy.json`. `infra/template.yaml` chỉ đổi chú thích dòng 5.

## Lệnh kiểm thử đã chạy và kết quả

- `services/api`: `uv run pytest -q` 1028 passed, 1 skipped (skip là test `actionlint` của seed khi không có `actionlint` trong PATH; chạy actionlint riêng bên dưới); `ruff check`, `ruff format --check`, `mypy app tests` sạch.
- `services/ai`: `LLM_PROVIDER=fake uv run pytest -q` 1146 passed; `ruff check`, `mypy app` sạch.
- `uvx --with pyyaml --with pytest pytest infra/tests -q`: 31 passed; `uvx ruff check infra/tests` sạch.
- `uvx cfn-lint infra/template.yaml`: sạch.
- `uvx --from actionlint-py actionlint.exe deploy.yml seed.yml` (chạy trong `.github/workflows`): sạch.
- `pnpm --filter @refundguard/contracts test`: 126 passed, không lỗi type. `pnpm contracts:gen` rồi `git status --porcelain` trên các file sinh ra: không có thay đổi (sạch). Lưu ý: script `pnpm contracts:check` dùng cú pháp bash (`$(...)`, `||`) nên báo "stale" giả khi pnpm chạy bằng cmd.exe trên Windows; chạy hai bước tay như trên, hoặc chạy trên Linux/CI.
- Kiểm mã hóa: script đọc mọi file `git diff --name-only`, kiểm không BOM, không CR, không chuỗi hỏng dấu (`Ã`, `áº`, `Ä‘`, `U+FFFD`, `á»`, `â€`) và không `?` thay chữ có dấu. Kết quả: chỉ trúng `<MÃ>` hợp lệ ở `AGENTS.md` dòng 78 (có sẵn từ trước).

## Tiêu chí nghiệm thu

- [x] `git grep -n -i 'ap-southeast-1'` ngoài `docs/archive/` và `tasks/`: 0 dòng.
- [x] `git grep -n -i -E 'oidc|role-to-assume|AWS_DEPLOY_ROLE_ARN|id-token'`: còn trúng `droidcam` (không liên quan) và hai test kiểm *không có* các chuỗi này (`infra/tests/test_template.py`, `services/api/tests/seed/test_seed_workflow.py`); đây là chủ ý, vì test phải nêu chuỗi cấm.
- [x] Ba bộ test, lint, typecheck sạch.
- [x] Kiểm file sinh ra sạch (hai bước tay, xem trên) và test `contracts` qua.
- [x] `cfn-lint` sạch; `actionlint` sạch.
- [x] UTF-8 không BOM, LF, không hỏng dấu (lệnh ở trên).
- [x] Phần người làm: ghi dưới đây.

## Phần người làm

1. Trong IAM, thêm cho user deploy các quyền liệt kê ở `infra/README.md`, mục "GitHub Actions" (CloudFormation, S3, Lambda, IAM chỉ trên `role/thatkhong-*` kể cả `iam:PassRole`, API Gateway, DynamoDB, CloudFront, `ssm:GetParameters`/`GetParameter` trên `/thatkhong/*`, CloudWatch Logs).
2. Chạy workflow `deploy` (lần đầu để `public_base_url` trống, rồi chạy lại với `CloudFrontUrl`). Sau đó chạy `seed`.
3. Xóa access key (và user) sau 11/12.

## Cần điều phối quyết định

- Không có gì cần quyết định về `contracts/generated/*`: commit không đụng tới chúng.
- `pnpm contracts:check` không chạy đúng trên Windows (cú pháp bash trong `package.json`); không sửa vì ngoài phạm vi.
- `docs/contracts/infra.md` mục 7 nói "workflow deploy do C1b viết"; không đổi vì thẻ không yêu cầu.

## Vòng 1 (review: danh sách quyền IAM)

- Thêm `infra/iam/deploy-user-policy.json` (UTF-8 không BOM, LF, chỗ giữ chỗ `ACCOUNT_ID`): CloudFormation trên `thatkhong-*` và `aws-sam-cli-managed-default` (cùng transform `Serverless-2016-10-31` và `ValidateTemplate`), bucket của SAM, 2 bucket của stack, Lambda (kể cả `...EventInvokeConfig`), IAM chỉ cho `role/thatkhong-*` (`AttachRolePolicy` giới hạn ở `AWSLambdaBasicExecutionRole`, `PassRole` chỉ tới `lambda.amazonaws.com`), API Gateway, DynamoDB `table/tk-*`, CloudFront (distribution, function, OAC, response headers policy, 2 policy managed, invalidation), SSM `/thatkhong/*`, Logs. `Resource: "*"` chỉ ở `ValidateTemplate` và CloudFront (id chưa có trước khi tạo); lý do ghi trong README.
- `infra/README.md` mục "GitHub Actions" viết lại: trỏ tới file này, liệt kê action rõ, bỏ câu "all in ap-southeast-2" (IAM, CloudFront, tên bucket S3 là toàn cầu). Sửa lại hướng dẫn: policy dài khoảng 6.000 ký tự, vượt giới hạn 2.048 của inline policy cho user, nên phải tạo thành customer managed policy (giới hạn 6.144) rồi gắn vào user. Test giữ file dưới 6.144 ký tự không tính khoảng trắng.
- Test mới trong `infra/tests/test_template.py`: file hợp lệ, không có account ID thật; mỗi `Type:` của template có prefix dịch vụ trong policy (bảng ánh xạ trong test, loại mới mà chưa có hàng thì test đỏ); có stack `aws-sam-cli-managed-default` và transform Serverless; các action then chốt; phạm vi ARN; dung lượng. Bỏ assert gần như luôn đúng về `Lambda::Version`.
- Sửa câu sai trong báo cáo về `contracts/generated`.
- Kết quả: `pytest infra/tests -q` 37 passed; `cfn-lint infra/template.yaml` sạch; kiểm mã hóa (không BOM, không CR, không chuỗi hỏng dấu) sạch cho mọi file đổi.
- Chưa kiểm: policy chưa được chạy với `sam deploy` thật (cấm chạy AWS). Nếu lần deploy đầu vẫn AccessDenied, đọc tên action trong thông báo lỗi và thêm vào file.

## Vòng 2 (review: quyền ngầm của CloudFormation)

- Viết lại `infra/iam/deploy-user-policy.json` theo wildcard của dịch vụ, mỗi statement vẫn giới hạn ở ARN tài nguyên của stack: `cloudformation:*` trên stack `thatkhong-*` và `aws-sam-cli-managed-default` (giữ transform Serverless; `ValidateTemplate` và `GetTemplateSummary` trên `*`), `s3:*` trên 3 mẫu bucket (cả bucket lẫn `/*`), `lambda:*` trên `function:tk-*`, `dynamodb:*` trên `table/tk-*` và `index/*`, `apigateway:*` trên `/apis*` và `/tags/*`, `cloudfront:*` trên `*`, `logs:*` trên `/aws/lambda/tk-*` và `/aws/lambda/thatkhong-*`. SSM chỉ `GetParameter`, `GetParameters`, `DescribeParameters`. IAM giữ chặt như cũ, thêm `UpdateRole` và `UpdateRoleDescription`. Mọi mẫu ARN khớp tên trong template (hàm `tk-<stage>-api|pipeline|ai`, bảng `tk-<stage>-*`, bucket `tk-<stage>-media|web-<account>`, role SAM `thatkhong-<stage>-<Logical>Role-*`); không cần sửa template.
- Độ dài còn khoảng 3.000 ký tự (đo sau khi thay `ACCOUNT_ID` bằng 12 chữ số, bỏ khoảng trắng), dưới giới hạn 6.144 của managed policy. Vẫn vượt 2.048 của inline policy, nên README vẫn bảo tạo customer managed policy.
- README "GitHub Actions": ghi lý do dùng wildcard có giới hạn tài nguyên, cái giá (user làm được mọi việc trong các dịch vụ đó trên các tên `tk-*`, `thatkhong-*`) và vì sao chấp nhận được (tài khoản riêng cho cuộc thi, xóa key sau 11/12), sửa con số độ dài, thêm cách xử lý AccessDenied (đọc action trong "Resource handler returned message", thêm vào file, cập nhật policy trong IAM, chạy lại).
- Test: đo độ dài sau khi thay `ACCOUNT_ID`; tên mọi bucket, hàm, bảng, log group, role của template (stage `prod` và `dev`) khớp ít nhất một ARN trong policy bằng `fnmatch`; không có `"Action": "*"`, `iam:*` hay `ssm:*`; wildcard chỉ ở 7 dịch vụ cho phép; `"Resource": "*"` chỉ cho CloudFront và 2 action CloudFormation không giới hạn được; ARN IAM, SSM, DynamoDB, Lambda, S3 đúng mẫu; các action then chốt (kể cả `s3:PutBucketOwnershipControls`, `cloudfront:CreateDistributionWithTags`) được policy cho phép.
- Kết quả: `pytest infra/tests -q` 39 passed; `cfn-lint infra/template.yaml` sạch; `ruff check infra/tests` sạch; kiểm mã hóa (không BOM, không CR, không chuỗi hỏng dấu) sạch.
- Chưa kiểm: policy chưa chạy với `sam deploy` thật (cấm chạy AWS).
