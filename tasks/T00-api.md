# T00-api · Khung services/api

- **Agent:** sonnet-dev
- **Làn:** API
- **Phụ thuộc:** phần hợp đồng của T00 (đã commit trên `feat/T00-plan-architecture`)
- **Ước lượng:** tối đa nửa ngày

## Mục tiêu

Dựng dự án uv `services/api`: một Lambda Python 3.12 sau API Gateway HTTP API. Khung gồm router, phong bì lỗi, cấu hình, truy cập DynamoDB, đặc tả 9 bảng, và một handler mẫu có test `moto`. Nhờ vậy C2a–C2c, C3 và C4 viết tiếp mà không phải dựng lại khung. Thẻ này phục vụ mốc lát cắt đầu-cuối trong `docs/plan.md` mục 6.

## Đọc trước

- `docs/contracts/api.md` mục 1–3 (quy ước, xác thực, mã lỗi); endpoint số 18 và `GET /api/health`.
- `docs/contracts/data.md` mục 1–2: quy ước và 9 bảng.
- `docs/contracts/infra.md` mục 3: handler `app.main.handler` và biến môi trường.
- `docs/09-agent-workflow.md` mục Test.
- Model sinh sẵn trong `services/api/app/schemas/generated.py`, bản chép giống hệt của `services/ai`. Chỉ đọc, không sửa.

## Được sửa (chỉ những đường dẫn này)

- `services/api/**`, trừ `services/api/app/schemas/generated.py`
- `tasks/T00-api.report.md`

## Giao diện phải tuân theo

- **Handler:** `app.main.handler(event, context)` nhận payload v2 của API Gateway HTTP API, trả `{"statusCode", "headers", "body"}`, và thêm `"cookies"` khi cần.
- **Router:** khớp method và mẫu đường dẫn có tham số, ví dụ `/api/buyer/shops/{shop_id}`. Không khớp (kể cả sai method) thì trả `404 not_found`.
- **Lỗi:** body là `ApiErrorResponse` (`docs/contracts/api.md` mục 3). Exception nội bộ đặt tên `HttpError(status, code, message_vi, details=None)`, để khỏi nhầm với model `ApiError` sinh ra. Lỗi không lường trước thì trả `500 internal_error`, và log không có dữ liệu cá nhân.
- **Response JSON** dựng từ model trong `app.schemas.generated`, xuất bằng `to_contract_json` (tức `exclude_unset`), header `Content-Type: application/json; charset=utf-8`.
- **`X-Origin-Verify`:** khi `ORIGIN_VERIFY_SECRET` khác rỗng, header phải khớp, so bằng `hmac.compare_digest`; sai thì `403 forbidden`. Biến rỗng thì bỏ qua kiểm tra.
- **IP người mua:** một helper đọc `CloudFront-Viewer-Address` (bỏ phần cổng, xử lý được IPv6 có ngoặc vuông), không có thì lùi về `requestContext.http.sourceIp`.
- **`app/config.py`:** đọc các biến ở `infra.md` mục 3 (`STAGE`, `TABLE_PREFIX`, `MEDIA_BUCKET`, `PUBLIC_BASE_URL`, `ORIGIN_VERIFY_SECRET`, `AI_RUNTIME`, ...), với giá trị mặc định an toàn khi chạy local.
- **`app/tables.py`:** đặc tả 9 bảng đúng `data.md` mục 2 (tên logic, PK, SK, thuộc tính TTL), và hàm `create_tables(client, prefix)` dùng cho test.
- **`app/db.py`:** lấy bảng theo tên logic (`table("orders")` → `{TABLE_PREFIX}orders`); dùng lại client boto3 giữa các lần gọi Lambda; đổi `Decimal` về `int` khi đọc.
- **Route mẫu:**
  - `GET /api/health` trả `Health`; `version` lấy từ biến `APP_VERSION`, mặc định `0.1.0`.
  - `GET /api/buyer/shops/{shop_id}` trả `ShopPublic` từ bảng `shops`. `shop_id` sai dạng thì trả `404 shop_not_found` mà không đụng DynamoDB; không có shop cũng trả `404 shop_not_found`.

## Tiêu chí nghiệm thu

- [ ] **Dự án uv:**
  - Python 3.12, có `.python-version` và `uv.lock`;
  - dependencies `pydantic>=2.9`, `boto3`; nhóm dev `pytest`, `ruff`, `mypy`, `moto[dynamodb,s3]>=5`, `boto3-stubs[dynamodb,s3]`, `jsonschema[format-nongpl]`;
  - `[tool.ruff]` giống `services/ai` (bỏ qua `app/schemas/generated.py`); `[tool.mypy]` strict kèm plugin `pydantic.mypy`; `[tool.pytest.ini_options] testpaths = ["tests"]`; `[tool.uv] package = false`.
- [ ] Có `app/__init__.py`, `app/schemas/__init__.py`, và `app/schemas/contract_json.py` (chép từ `services/ai/app/schemas/contract_json.py`).
- [ ] **Test `moto`** (`mock_aws`, credential AWS giả trong env) cho shop:
  - shop có: 200, body khớp `contracts/generated/bundle.schema.json#/$defs/shop_public` (kiểm bằng `jsonschema`);
  - shop không có: 404, body `ApiErrorResponse` với `code: shop_not_found`;
  - `shop_id` sai dạng: 404, không gọi DynamoDB.
- [ ] **Test route và header:**
  - `GET /api/health` trả 200, khớp `health`;
  - đường dẫn lạ trả `404 not_found`;
  - đã đặt secret mà `X-Origin-Verify` sai thì `403 forbidden`; đúng thì qua.
- [ ] **Test `tables.py`:** đủ 9 bảng, đúng khóa và TTL như `data.md`; `create_tables` tạo được bảng trong moto.
- [ ] **Test contract:** mọi file `contracts/examples/valid/*.json` parse được bằng `app.schemas.generated` (qua `TypeAdapter`), để chắc bản chép model dùng được.
- [ ] `tests/conftest.py` chặn kết nối socket và đặt credential AWS giả. Không test nào gọi AWS thật.
- [ ] Test chặn import: `app/` không import `anthropic` hay `openai`.
- [ ] `.env.example` liệt kê các biến ở `infra.md` mục 3, không có bí mật thật.

## Lệnh kiểm thử

```bash
cd services/api && uv sync && uv run pytest -q && uv run ruff check . && uv run mypy app
```

## Cấm

- Gọi AWS thật; chạy `aws` hay `sam deploy`.
- Viết endpoint ngoài 2 route mẫu: các endpoint còn lại để cho C2a–C2c.
- Sửa `contracts/`, `docs/`, `services/ai/`, `services/api/app/schemas/generated.py`.
