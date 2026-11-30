# C1d báo cáo

## Đã làm gì

- Đổi mọi `ap-southeast-1` thành `ap-southeast-2`: `AGENTS.md`, `docs/contracts/infra.md`, `docs/plan.md` (nguyên tắc 6, có lý do tài khoản kiểu "project", gói Free, AWS gán Sydney), `infra/`, `services/api` (`DEFAULT_REGION`, `.env.example`, test), `services/ai` (README, test), URL mẫu trong `contracts/examples/valid/`.
- `deploy.yml` và `seed.yml`: bỏ OIDC (`id-token`, `role-to-assume`, `AWS_DEPLOY_ROLE_ARN`); dùng `secrets.AWS_ACCESS_KEY_ID` và `secrets.AWS_SECRET_ACCESS_KEY`, `aws-region: ap-southeast-2`, `mask-aws-account-id: true` ở cả hai. Thêm bước đầu "Check the AWS secrets" (secret qua `env:`, dừng nếu rỗng, không in giá trị). Phần còn lại giữ nguyên.
- `infra/README.md` mục "GitHub Actions" viết lại cho access key (IAM user riêng, 2 secret, danh sách quyền, lưu ý an toàn, xóa key sau 11/12) và ghi stack không dùng Lambda@Edge hay WAF. `infra/seed/README.md` đổi sang 2 secret.
- `docs/contracts/infra.md`: mục 1 (region, không Lambda@Edge/WAF, xác thực deploy) và mục 8 (AgentCore chỉ sau cổng P0, P0 dùng Lambda, kiểm AgentCore ở `ap-southeast-2` lúc đó).
- Test: sửa test deploy (`..._uses_access_key_secrets`) và test seed (`test_credentials_are_the_access_key_secrets_like_deploy_yml`, thêm `test_a_missing_aws_secret_stops_the_run_first`); thêm test template không có `AWS::WAFv2::*`, `WebACLId`, `LambdaFunctionAssociations`; thêm test `samconfig.toml` có `region = "ap-southeast-2"` ở `default`, `dev`, `prod`.

## File đã sửa

Trong phạm vi thẻ, cộng `contracts/generated/bundle.schema.json` và `contracts/generated/index.ts` (xem "Cần điều phối quyết định"). `infra/template.yaml` chỉ đổi chú thích dòng 5.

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

- `contracts/generated/*` không có trong mục "Được sửa" nhưng chứa bản sao ví dụ nên đổi theo; không commit thì `pnpm contracts:check` đỏ. Tôi đã commit file sinh ra bằng `pnpm contracts:gen`, không sửa tay.
- `pnpm contracts:check` không chạy đúng trên Windows (cú pháp bash trong `package.json`); không sửa vì ngoài phạm vi.
- `docs/contracts/infra.md` mục 7 nói "workflow deploy do C1b viết"; không đổi vì thẻ không yêu cầu.
