# C1c · Workflow deploy build và đưa web lên

- **Agent:** kiro
- **Làn:** Hạ tầng
- **Phụ thuộc:** C1b (đã merge). Không cần chờ PR web của B: bước web chỉ chạy khi repo đã có `apps/web/package.json`.
- **Ước lượng:** 1–2 giờ

## Mục tiêu

Thái deploy hoàn toàn bằng GitHub Actions, máy cá nhân không cần khóa AWS. Workflow `deploy` hiện chỉ build và deploy SAM; thẻ này thêm bước build `apps/web`, đồng bộ lên web bucket và xóa cache CloudFront. Phục vụ lát cắt đầu-cuối trên link thật (tối 30/11) và mốc đủ P0 (12:00 ngày 01/12).

## Đọc trước

- `.github/workflows/deploy.yml` và `infra/README.md` (mục "First deploy", "GitHub Actions", "Upload the web app").
- `infra/template.yaml`: output `CloudFrontUrl`, `DistributionId`, `WebBucketName`.
- `docs/contracts/infra.md` (bucket web, CloudFront, OAC).
- `.nvmrc`, `package.json`, `pnpm-workspace.yaml` ở gốc repo.
- `AGENTS.md` quy tắc 8 và 10.

## Được sửa (chỉ những đường dẫn này)

- `.github/workflows/deploy.yml`
- `infra/README.md`
- `infra/tests/**` (thêm test kiểm cấu trúc workflow, nếu cần)
- `tasks/C1c.report.md`

## Giao diện phải tuân theo

- **Input mới** `deploy_web` (boolean, mặc định `true`). Giữ nguyên 4 input hiện có và cách truyền tham số cho SAM.
- **Các bước mới**, chạy sau bước `Deploy`, và chỉ khi `inputs.deploy_web` bật **và** `hashFiles('apps/web/package.json') != ''`:
  1. `pnpm/action-setup` và `actions/setup-node` (phiên bản Node lấy từ `.nvmrc`, có cache pnpm); `pnpm install --frozen-lockfile`.
  2. `pnpm --filter web build`. Đây là bản gọi API thật (`vite build --mode real`, xem `apps/web/README.md` trên nhánh web). Không dùng `build:mock`.
  3. `pnpm --filter web check:bundle`, nếu script này có trong `apps/web/package.json`. Lỗi thì dừng workflow trước khi đồng bộ (quy tắc 8).
  4. Đọc `WebBucketName` và `DistributionId` bằng `aws cloudformation describe-stacks --stack-name thatkhong-${{ inputs.stage }}`; không ghi cứng tên.
  5. `aws s3 sync apps/web/dist s3://<WebBucketName> --delete`. `index.html` mang `Cache-Control: no-cache`; file có hash trong `assets/` mang `Cache-Control: public, max-age=31536000, immutable`. Làm bằng hai lần sync (hoặc một lần sync rồi một lần `cp` cho `index.html`).
  6. `aws cloudfront create-invalidation --distribution-id <DistributionId> --paths "/*"`. Không chờ invalidation xong.
- **Tóm tắt cuối job** (`$GITHUB_STEP_SUMMARY`): in `CloudFrontUrl`, kèm một dòng nhắc rằng nếu đây là lần deploy đầu thì chạy lại workflow với `public_base_url` bằng URL đó. Bước này chạy cả khi bỏ qua phần web.
- **Không** in giá trị SSM, khóa hay cookie. Không thêm secret mới. Role vẫn lấy từ `vars.AWS_DEPLOY_ROLE_ARN`.
- **`infra/README.md`:**
  - mục "Upload the web app" đổi thành: workflow tự làm, kèm điều kiện chạy và cách tắt bằng `deploy_web`;
  - mục "GitHub Actions" liệt kê quyền mà deploy role cần thêm: `cloudformation:DescribeStacks` trên stack, `s3:ListBucket`, `s3:PutObject`, `s3:DeleteObject` trên web bucket, `cloudfront:CreateInvalidation` trên distribution.

## Tiêu chí nghiệm thu

- [ ] Workflow có cú pháp hợp lệ (`actionlint` nếu cài được qua `uvx` hoặc `npx`; không cài được thì ghi rõ trong báo cáo, và test YAML trong `infra/tests` vẫn phải qua).
- [ ] Test trong `infra/tests` kiểm được:
  - các bước web có điều kiện `hashFiles('apps/web/package.json')` và `inputs.deploy_web`;
  - bước build dùng `pnpm --filter web build`, không dùng `build:mock`;
  - `check:bundle` chạy trước `s3 sync`;
  - tên bucket và distribution đọc từ output của stack, không ghi cứng;
  - bước tóm tắt in `CloudFrontUrl`.
- [ ] Không có khóa, ARN tài khoản hay tên bucket ghi cứng trong workflow.
- [ ] `infra/README.md` khớp workflow và liệt kê đủ quyền cần thêm cho deploy role.
- [ ] Báo cáo ghi phần người làm: thêm quyền cho deploy role, chạy workflow lần đầu khi `apps/web` đã có trên `main`, mở `CloudFrontUrl` trên điện thoại.

## Lệnh kiểm thử

```bash
uvx --with pyyaml --with pytest pytest infra/tests -q
uvx cfn-lint infra/template.yaml
```

## Cấm

- Chạy `aws`, `sam deploy` hay workflow thật; push.
- Sửa `infra/template.yaml`, `apps/`, `services/`, `contracts/`, `docs/`.
- Thêm bước build web vào CI (`ci.yml`): việc đó thuộc PR web của B.
