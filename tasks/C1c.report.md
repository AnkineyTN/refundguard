# C1c report

## Đã làm gì
- Thêm input `deploy_web` (boolean, mặc định true) vào `.github/workflows/deploy.yml`; 4 input cũ và cách truyền tham số SAM giữ nguyên.
- Thêm các bước sau `Deploy`, chỉ chạy khi `inputs.deploy_web` bật và `hashFiles('apps/web/package.json') != ''`: pnpm + Node (từ `.nvmrc`, cache pnpm), `pnpm install --frozen-lockfile`, `pnpm --filter web build`, `check:bundle` (`--if-present`, chạy trước khi upload), đọc `WebBucketName` và `DistributionId` từ stack `thatkhong-<stage>`, `s3 sync` hai lần (assets immutable, `index.html` no-cache), tạo invalidation `/*` không chờ.
- Bước `Summary` cuối job ghi `CloudFrontUrl` và lời nhắc chạy lại với `public_base_url`; chạy cả khi bỏ qua web.
- `infra/README.md`: viết lại mục "Upload the web app", thêm quyền cho deploy role vào mục "GitHub Actions".
- Thêm 6 test cấu trúc workflow và README vào `infra/tests/test_template.py`.

## File đã sửa
- `.github/workflows/deploy.yml`
- `infra/README.md`
- `infra/tests/test_template.py`
- `tasks/C1c.report.md`

## Lệnh kiểm thử đã chạy
- `uvx --with pyyaml --with pytest pytest infra/tests -q`: 27 passed
- `uvx cfn-lint infra/template.yaml`: không có lỗi
- `uvx --from actionlint-py actionlint.exe .github/workflows/deploy.yml`: exit 0, không có lỗi

## Tiêu chí nghiệm thu
- Cú pháp workflow hợp lệ (actionlint qua uvx): đạt
- Test kiểm điều kiện, build không mock, thứ tự check:bundle trước sync, output stack, tóm tắt CloudFrontUrl: đạt
- Không có khóa, ARN hay tên bucket ghi cứng (có test): đạt
- README khớp workflow và liệt kê đủ quyền: đạt
- Báo cáo ghi phần người làm: đạt (bên dưới)

## Cần điều phối quyết định
Phần người làm:
1. Thêm quyền cho deploy role: `cloudformation:DescribeStacks` (stack), `s3:ListBucket`, `s3:PutObject`, `s3:DeleteObject` (web bucket), `cloudfront:CreateInvalidation` (distribution).
2. Chạy workflow lần đầu khi `apps/web` đã có trên `main`; sau lần deploy đầu, chạy lại với `public_base_url` = `CloudFrontUrl`.
3. Mở `CloudFrontUrl` trên điện thoại.

Ghi chú: `check:bundle` dùng `run --if-present`, nên thiếu script thì bước bị bỏ qua thay vì lỗi. Nếu web không có script này, quy tắc 8 không được kiểm tự động.

## Vòng 2 (sửa theo review)
- Cache header: chỉ `assets/` nhận `public, max-age=31536000, immutable`; mọi file còn lại, kể cả `index.html`, nhận `no-cache`.
- Thứ tự upload: sync `assets/` (không `--delete`), sync phần còn lại trừ `assets/` với `no-cache` (không `--delete`), rồi một lần `sync --delete` cuối, không đặt header. Có test kiểm thứ tự.
- Bớt log: `--only-show-errors` cho mọi lệnh `aws s3`; `--query Invalidation.Id --output text` cho `create-invalidation`; `mask-aws-account-id: true` cho bước cấu hình credentials.
- Thêm `--fail-if-no-match` cho `pnpm --filter web` (build và check:bundle); thêm bước kiểm `apps/web/dist/index.html` tồn tại trước khi upload, thiếu thì thoát 1.
- Định dạng: thêm dòng trống trước `def _deploy_steps` (E302) và trước `## Notes` trong `infra/README.md`; README mô tả đúng ba lần sync.
- Kiểm thử: `uvx --with pyyaml --with pytest pytest infra/tests -q`: 27 passed; actionlint: exit 0.

## Vòng 3 (sửa mã hóa theo review)
- `infra/README.md` dòng 3: khôi phục "Thật Không?" từ `main`; không còn chuỗi `Ã`, `áº`, `Ä`.
- Bỏ BOM UTF-8 và đổi CRLF thành LF ở `deploy.yml`, `infra/README.md`, `infra/tests/test_template.py`, `tasks/C1c.report.md` (ghi bằng Python, không dùng PowerShell).
- Thêm test `test_deploy_files_have_no_bom_and_readme_keeps_vietnamese_title` và `test_upload_step_rejects_empty_bucket_name`.
- `deploy.yml`: thêm lại dòng trống giữa "Upload web" và "Invalidate CloudFront"; thêm kiểm `WEB_BUCKET` không rỗng trước `aws s3` đầu tiên.
- Test: bỏ assert so vị trí chữ "immutable" trên cả khối (dính vào comment).
