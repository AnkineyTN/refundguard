# C1b · Hạ tầng dạng mã bằng AWS SAM

- **Agent:** kiro
- **Làn:** Hạ tầng
- **Phụ thuộc:** T00 (`docs/contracts/infra.md`, `data.md`). C1a (tài khoản AWS, tham số SSM) chỉ cần có trước lúc người deploy, không cần để viết template.
- **Ước lượng:** tối đa nửa ngày

## Mục tiêu

Viết template AWS SAM dựng toàn bộ hạ tầng trong `docs/contracts/infra.md`, cùng một workflow deploy chạy tay trên GitHub Actions. Người deploy bằng template này để có link HTTPS cho mốc lát cắt đầu-cuối (`docs/plan.md` mục 6). Agent chỉ viết và kiểm file, không tạo tài nguyên thật.

## Đọc trước

- `docs/contracts/infra.md`, toàn bộ: đây là đặc tả của thẻ.
- `docs/contracts/data.md` mục 1–3: 9 bảng, TTL, bucket media.
- `docs/contracts/api.md` mục 2: header `X-Origin-Verify`, `CloudFront-Viewer-Address`, cookie.
- `services/api/app/tables.py`: đặc tả bảng trong code; template phải khớp file này.
- `services/api/app/config.py`: tên các biến môi trường mà `ApiFunction` đọc.
- `docs/09-agent-workflow.md` mục "Bí mật và môi trường thật".

## Được sửa (chỉ những đường dẫn này)

- `infra/**` (mới): `template.yaml`, `samconfig.toml`, `README.md`, mã CloudFront Function, script build, test đối chiếu template
- `.github/workflows/deploy.yml` (mới)
- `.gitignore`: chỉ thêm dòng bỏ qua file sinh lúc build (`.aws-sam/`, các `requirements.txt` sinh ra)
- `tasks/C1b.report.md`

## Giao diện phải tuân theo

- **Stack** `thatkhong-{stage}`, tham số `Stage` (mặc định `prod`), region `ap-southeast-1`, tên tài nguyên có tiền tố `tk-{stage}-` (`infra.md` mục 1).
- **3 hàm Lambda**, đúng bảng ở `infra.md` mục 3:
  - Python 3.12, arm64;
  - đúng mã, handler, timeout, bộ nhớ, biến môi trường;
  - IAM vừa đủ theo danh sách trong mục đó;
  - `PipelineFunction` có `MaximumRetryAttempts: 0`.

  Handler `app.pipeline.handler` (C3) và `app.entrypoint.handler` (A5) chưa có; template vẫn trỏ tới đúng các tên đó.
- **HTTP API:** route `ANY /api/{proxy+}`, stage `$default`, tích hợp payload 2.0 với `ApiFunction`.
- **9 bảng DynamoDB**, khớp `services/api/app/tables.py`:
  - `PAY_PER_REQUEST`, khóa kiểu `S`;
  - TTL ở thuộc tính `ttl` của 3 bảng có TTL;
  - tên `tk-{stage}-<bảng>`.
- **S3** theo `infra.md` mục 5 và `data.md` mục 3:
  - bucket media: riêng tư, Block Public Access, SSE-S3, lifecycle xóa `frames/` sau 7 ngày, CORS cho `PUT`;
  - bucket web: chỉ CloudFront đọc được, qua OAC.
- **CloudFront**, đúng `infra.md` mục 4:
  - 2 origin; behavior `/api/*` không cache;
  - origin request policy chuyển mọi header của người xem trừ `Host`, và có `CloudFront-Viewer-Address`;
  - header `X-Origin-Verify` lấy từ `{{resolve:ssm:/thatkhong/${Stage}/origin-verify-secret}}`;
  - CloudFront Function đổi đường dẫn không có đuôi file thành `/index.html`;
  - response headers policy; chuyển HTTP sang HTTPS.
- **Vòng phụ thuộc phải tránh:**
  - `PUBLIC_BASE_URL` (biến của `ApiFunction`) và CORS của bucket media cần tên miền CloudFront;
  - CloudFront lại cần HTTP API, mà HTTP API cần `ApiFunction`.

  Dùng tham số `PublicBaseUrl` điền sau lần deploy đầu, hoặc một cách khác không tạo vòng. Ghi cách làm vào `infra/README.md`.
- **SSM:** template không tạo tham số nào; chỉ đọc 3 tham số ở `infra.md` mục 6 (tên theo `Stage`).
- **Build** (`infra.md` mục 7):
  - gói Python lấy từ `uv.lock` của từng service (`uv export --frozen --no-dev --no-emit-project`);
  - build bằng `sam build --use-container` hoặc trên `ubuntu-latest`, không đóng gói trên Windows.
- **`.github/workflows/deploy.yml`:**
  - chỉ chạy bằng `workflow_dispatch` (người bấm), runner `ubuntu-latest`;
  - lấy quyền AWS bằng OIDC qua `aws-actions/configure-aws-credentials`, với ARN role đọc từ biến của repo;
  - chạy `sam build`, rồi `sam deploy --config-file infra/samconfig.toml`;
  - không có khóa AWS hay Anthropic nào trong file.
- **Outputs:** tên miền CloudFront, URL HTTP API, tên 2 bucket, tên 3 hàm.

## Tiêu chí nghiệm thu

Lấy từ việc C1 ở `docs/plan.md` mục 7 và từ `infra.md`; mọi ý kiểm được mà không đụng AWS:

- [ ] `uvx cfn-lint infra/template.yaml` không báo lỗi. Cảnh báo nào giữ lại thì giải thích trong báo cáo.
- [ ] Có test hoặc script chạy offline, đối chiếu 9 bảng trong template với `services/api/app/tables.py` (tên, PK, SK, TTL), và chạy đạt.
- [ ] Không resource nào public: 2 bucket bật Block Public Access; API chỉ dùng được qua CloudFront, vì `ApiFunction` kiểm `X-Origin-Verify`.
- [ ] IAM của từng hàm đúng danh sách quyền ở `infra.md` mục 3. Không có `*` trên action hay resource, trừ chỗ AWS bắt buộc; có chỗ nào như vậy thì ghi rõ trong báo cáo.
- [ ] `infra/README.md` ghi cho người:
  - thứ tự deploy lần đầu: tạo 3 tham số SSM (C1a), deploy, điền `PublicBaseUrl`, deploy lại;
  - lệnh `sam build --use-container` và lệnh `sam deploy`;
  - cách tải web lên bucket web.
- [ ] Không file nào chứa khóa, mật khẩu, account ID thật hay ARN thật.
- [ ] Báo cáo ghi rõ phần cần người làm: deploy, tạo role OIDC cho GitHub Actions, kiểm AgentCore ở `ap-southeast-1`.

## Lệnh kiểm thử

```bash
uvx cfn-lint infra/template.yaml
# cộng lệnh chạy test đối chiếu bảng do thẻ này viết; ghi lệnh đó trong báo cáo
```

## Cấm

- Chạy `aws`, `sam deploy`, `sam sync`, `cdk`, `terraform`, hay bất kỳ lệnh nào tạo, sửa hoặc đọc tài nguyên AWS thật.
- Cài công cụ toàn cục mới. Kiểm template bằng `uvx cfn-lint`.
- Ghi khóa, mật khẩu, account ID thật vào file.
- Sửa `services/`, `contracts/`, `docs/`, `apps/`, hay `.github/workflows/ci.yml`.
