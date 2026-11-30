# C1d · Chuyển sang ap-southeast-2 và bỏ OIDC

- **Agent:** sonnet-dev (thẻ sửa nhiều tài liệu tiếng Việt; Kiro đã làm hỏng dấu ở C1c vòng 2 và C5 vòng 1)
- **Làn:** Hạ tầng. **Ưu tiên trên mọi thẻ khác:** thẻ chặn lần deploy đầu.
- **Phụ thuộc:** không
- **Ước lượng:** 1–2 giờ

## Mục tiêu

Lần deploy đầu chạy được trên tài khoản AWS của Thái. Tài khoản này là kiểu "project" mới của AWS, gói Free:
- AWS gán region Sydney (`ap-southeast-2`) theo quốc gia và không cho đổi;
- SCP của kiểu tài khoản này chặn `iam:*Provider*` (cả gói Free lẫn Paid), nên không tạo được identity provider OIDC cho GitHub.

Vì vậy thẻ này đổi mọi chỗ từ `ap-southeast-1` sang `ap-southeast-2`, và cho workflow GitHub Actions dùng access key lưu trong secret thay cho role OIDC. Ba tham số SSM đã có ở `ap-southeast-2`, và hai secret `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` đã có trên GitHub.

## Đọc trước

- `docs/contracts/infra.md` (mục 1, 6, 8), `infra/README.md`, `infra/template.yaml`, `infra/samconfig.toml`.
- `.github/workflows/deploy.yml`, `.github/workflows/seed.yml`, `infra/seed/README.md`.
- `AGENTS.md` (phần cấu trúc repo và hạ tầng), `docs/plan.md` mục 5, nguyên tắc 6 ("Một region AWS duy nhất").
- Danh sách chỗ cần đổi: `git grep -n -i 'ap-southeast-1'` và `git grep -n -i -E 'oidc|role-to-assume|AWS_DEPLOY_ROLE_ARN|id-token'`.

## Được sửa (chỉ những đường dẫn này)

- `AGENTS.md`: 2 dòng nói về region
- `docs/contracts/infra.md`: mục 1 (region) và mục 8 (AgentCore), cùng mọi chỗ khác nói tới region hay OIDC
- `docs/plan.md`: chỉ nguyên tắc 6 "Một region AWS duy nhất" ở mục 5. Ghi region mới và lý do (tài khoản kiểu "project", gói Free, AWS gán Sydney theo quốc gia, không đổi được)
- `infra/README.md`, `infra/seed/README.md`
- `infra/template.yaml`: **chỉ** chú thích (dòng 5); không đổi tài nguyên
- `infra/samconfig.toml`
- `infra/tests/**`
- `.github/workflows/deploy.yml`, `.github/workflows/seed.yml`
- `services/api/app/config.py`: **chỉ** `DEFAULT_REGION`
- `services/api/.env.example`
- `services/api/tests/**`: chỉ chuỗi region và test workflow `seed`
- `services/ai/README.md`, `services/ai/tests/**`: chỉ chuỗi region
- `contracts/examples/valid/*.json`: chỉ URL mẫu có region
- `tasks/C1d.report.md`

Không sửa `docs/archive/**`, các thẻ và báo cáo cũ trong `tasks/` (chúng là lịch sử), hay mã ứng dụng ngoài `DEFAULT_REGION`.

## Giao diện phải tuân theo

- **Region:** `ap-southeast-2` cho mọi tài nguyên; CloudFront vẫn là dịch vụ toàn cầu. Sau thẻ này, `git grep -n 'ap-southeast-1'` chỉ còn trúng trong `docs/archive/` và `tasks/` (thẻ, báo cáo cũ).
- **Workflow `deploy.yml` và `seed.yml`:**
  - `aws-actions/configure-aws-credentials@v4` dùng `aws-access-key-id: ${{ secrets.AWS_ACCESS_KEY_ID }}`, `aws-secret-access-key: ${{ secrets.AWS_SECRET_ACCESS_KEY }}`, `aws-region: ap-southeast-2`, giữ `mask-aws-account-id: true`;
  - bỏ `role-to-assume`, `vars.AWS_DEPLOY_ROLE_ARN` và quyền `id-token: write`; giữ `contents: read`;
  - thêm một bước đầu, trước khi cấu hình AWS: nếu một trong hai secret rỗng thì dừng với thông báo rõ (không in giá trị). Secret đi qua `env:`, không chèn thẳng vào `run:`;
  - mọi phần khác giữ nguyên: input, các bước web của C1c, bước tóm tắt in `CloudFrontUrl`, cách seed đọc output của stack.
- **`infra/README.md`, mục "GitHub Actions":** viết lại cho access key:
  - tạo IAM user riêng cho deploy;
  - tạo access key và lưu vào 2 repository secret;
  - liệt kê quyền mà user cần cho `sam deploy`, đưa web lên và seed: CloudFormation; S3 (bucket của SAM và 2 bucket của stack); Lambda; IAM để tạo role cho hàm (`role/thatkhong-*`, kể cả `iam:PassRole`); API Gateway; DynamoDB; CloudFront; `ssm:GetParameters` và `ssm:GetParameter` trên `/thatkhong/*`; CloudWatch Logs;
  - lưu ý an toàn: key sống lâu, chỉ nằm trong GitHub secret, không bao giờ trong repo; xoay key nếu nghi lộ; xóa key sau ngày 11/12;
  - bỏ mọi chữ về OIDC và trust policy.
- **`infra/README.md`, phần còn lại:** mục "First deploy" đổi region; ghi rằng stack không dùng Lambda@Edge hay WAF, vì hai dịch vụ này không có trong Free Tier của kiểu tài khoản này.
- **`docs/contracts/infra.md` mục 8:** AgentCore chỉ làm sau cổng P0; lúc đó kiểm AgentCore Runtime có ở `ap-southeast-2` hay không. P0 chạy hàm AI trong Lambda.
- **Test:**
  - sửa `infra/tests/test_template.py` (test `..._uses_oidc`) và `services/api/tests/seed/test_seed_workflow.py` (test `..._from_oidc_...`) cho cách mới: workflow dùng 2 secret, không có `id-token`, không có `role-to-assume`, `aws-region` là `ap-southeast-2`, và `deploy.yml` với `seed.yml` dùng cùng một cách;
  - thêm test: `infra/template.yaml` không có tài nguyên `AWS::WAFv2::*`, không có `WebACLId` trên distribution, và không có `LambdaFunctionAssociations` (Lambda@Edge);
  - thêm test: `infra/samconfig.toml` có `region = "ap-southeast-2"` ở mọi môi trường.

## Tiêu chí nghiệm thu

- [ ] `git grep -n -i 'ap-southeast-1'` chỉ còn trúng trong `docs/archive/` và `tasks/`; `git grep -n -i -E 'oidc|role-to-assume|AWS_DEPLOY_ROLE_ARN|id-token'` không còn trúng ngoài `docs/archive/`, `tasks/` và các chữ không liên quan như `droidcam`.
- [ ] Ba bộ test, lint và typecheck đều sạch: `services/api`, `services/ai` (`LLM_PROVIDER=fake`) và `infra/tests`.
- [ ] `pnpm contracts:check` sạch, và test của `contracts` qua sau khi đổi URL mẫu.
- [ ] `uvx cfn-lint infra/template.yaml` sạch; `actionlint` sạch nếu cài được.
- [ ] Mọi file đã sửa là UTF-8 không BOM, LF, không có chữ Việt hỏng dấu (`?` thay chữ có dấu, `Ã`, `áº`, `Ä‘`). Báo cáo ghi lệnh đã dùng để kiểm.
- [ ] Báo cáo ghi phần người làm: thêm quyền cho IAM user deploy theo `infra/README.md`, rồi chạy workflow `deploy`.

## Lệnh kiểm thử

```bash
pnpm install && pnpm contracts:check && pnpm --filter @refundguard/contracts test
cd services/api && uv sync && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests
cd services/ai && uv sync && LLM_PROVIDER=fake uv run pytest -q && uv run ruff check . && uv run mypy app
uvx --with pyyaml --with pytest pytest infra/tests -q && uvx cfn-lint infra/template.yaml
```

## Cấm

- Chạy `aws`, `sam deploy` hay workflow thật; push.
- Đổi tài nguyên trong `infra/template.yaml`, hay logic ứng dụng.
- Ghi khóa, account ID thật hay tên user IAM thật vào repo.
