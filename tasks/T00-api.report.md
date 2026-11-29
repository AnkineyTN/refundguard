# T00-api · Báo cáo

Nhánh: `worktree-agent-a5fd0063ba2cda2ea` (nhánh của worktree được giao; không đổi tên, không push).

## Đã làm gì

1. Dựng dự án uv `services/api` (Python 3.12): `pyproject.toml`, `.python-version`, `uv.lock`, `.env.example`; chép `contract_json.py` từ `services/ai`.
2. `main.py`: `handler` nhận payload v2, kiểm `X-Origin-Verify` bằng `hmac.compare_digest` (trên bytes, nên ký tự lạ là `403` chứ không `500`), tra route, không bao giờ ném lỗi ra ngoài.
3. `router.py`: khớp method và mẫu `/x/{id}`; không khớp, kể cả sai method, là `404 not_found`; đăng ký trùng route bị từ chối.
4. `gateway.py`: `Request` (header chữ thường, cookie, body base64, IP người mua, `parse_body`), `Response` (`"cookies"` chỉ khi có), hàm dựng cookie phiên theo `api.md` mục 2.
5. `errors.py`: `HttpError(status, code, message_vi, details=None)`; lỗi Pydantic thành `details.fields` bằng câu tiếng Việt cố định, không lặp lại điều người dùng gõ.
6. `config.py` (biến ở `infra.md` mục 3 cộng `APP_VERSION`, mặc định an toàn), `db.py` (tên bảng logic, một resource boto3 dùng lại, `Decimal` thành `int`), `tables.py` (9 bảng, `create_tables`), `ids.py`.
7. Hai route mẫu `GET /api/health` và `GET /api/buyer/shops/{shop_id}`; `shop_id` sai dạng thì 404 mà không dựng client DynamoDB; route chỉ đọc hai cột công khai.
8. Lỗi không lường trước là `500 internal_error`; log là một dòng JSON (loại lỗi, mẫu route, request id, `file:dòng:hàm`), không có thông điệp lỗi, body, cookie, IP hay đường dẫn cụ thể.
9. 381 test chạy offline: chặn socket và DNS, credential AWS giả đè lên cả tiến trình, DynamoDB và S3 qua `moto`.

## File đã sửa

Tất cả nằm trong `services/api/` (mới hoàn toàn, không đụng `app/schemas/generated.py`), cộng báo cáo này:

- Cấu hình: `pyproject.toml`, `uv.lock`, `.python-version`, `.env.example`
- Mã: `app/{__init__,config,db,errors,gateway,ids,main,router,tables}.py`, `app/routes/{__init__,health,buyer}.py`, `app/schemas/{__init__,contract_json}.py`
- Test: `tests/{__init__,conftest,offline,contract_schema,events}.py` và 16 file `tests/test_*.py`
- `tasks/T00-api.report.md`

Không sửa `contracts/`, `docs/`, `services/ai/`, `AGENTS.md`, `tasks/BOARD.md`.

## Lệnh kiểm thử đã chạy và kết quả

Lệnh của thẻ, chạy từ virtualenv mới (`rm -rf .venv` rồi `uv sync`):

```
cd services/api && uv sync && uv run pytest -q && uv run ruff check . && uv run mypy app
381 passed in 8.52s
All checks passed!
Success: no issues found in 15 source files
```

Chạy thêm:

```
uv run ruff format --check .      35 files already formatted
uv run mypy app tests             Success: no issues found in 36 source files
uv sync --locked                  Checked 61 packages (lock khớp pyproject)
pytest theo thứ tự file ngược, và từng file riêng: đều đạt (không test nào phụ thuộc thứ tự)
```

Kiểm độ nhạy của test: 12 đột biến có chủ đích (bỏ kiểm dạng `shop_id`, đổi `compare_digest` thành `==`, trả 405, bỏ kiểm origin, dùng `model_dump`, log thông điệp lỗi, thiếu TTL, giữ `Decimal`, giữ cổng trong IP, bỏ kiểm content type, health đụng DB, route lộ cột chủ shop). 11 bị test bắt; đột biến còn lại không đổi phản hồi nên bổ sung `test_the_route_reads_only_the_public_columns`. Mã đã khôi phục sau mỗi đột biến.

## Tiêu chí nghiệm thu

- [x] **Dự án uv:** Python 3.12, có `.python-version` và `uv.lock`; dependencies `pydantic>=2.9`, `boto3>=1.35`; nhóm dev `pytest`, `ruff`, `mypy`, `moto[dynamodb,s3]>=5`, `boto3-stubs[dynamodb,s3]`, `jsonschema[format-nongpl]`; `[tool.ruff]` y hệt `services/ai`; `[tool.mypy]` strict kèm `pydantic.mypy`; `testpaths = ["tests"]`; `package = false`.
- [x] `app/__init__.py`, `app/schemas/__init__.py`, `app/schemas/contract_json.py` (giống hệt bản của `services/ai`; có test so sánh).
- [x] **Test `moto` cho shop** (`tests/test_shop_route.py`): có shop thì 200 và khớp `#/$defs/shop_public` (jsonschema); không có thì 404 `shop_not_found` đúng `ApiErrorResponse`; `shop_id` sai dạng (15 dạng, gồm xuống dòng cuối, `%00`, `' OR 1=1`) thì 404 mà `boto3.client`, `boto3.resource`, `db.table` đều không được gọi.
- [x] **Test route và header:** `/api/health` 200 khớp `health`; đường dẫn lạ và sai method (POST, PUT, DELETE, PATCH, HEAD, OPTIONS) là `404 not_found`; có secret mà `X-Origin-Verify` thiếu hoặc sai thì `403 forbidden`, đúng thì qua, secret rỗng thì bỏ qua; kiểm origin chạy trước tra route.
- [x] **Test `tables.py`:** đủ 9 bảng; khóa và TTL khớp `data.md` (test đọc thẳng bảng trong `docs/contracts/data.md` mục 2 và so); `create_tables` tạo đủ 9 bảng trong moto, đúng khóa, kiểu `S`, `PAY_PER_REQUEST`, không GSI, TTL bật đúng thuộc tính `ttl` ở 3 bảng.
- [x] **Test contract:** cả 43 file `contracts/examples/valid/*.json` parse được bằng `app.schemas.generated` qua `TypeAdapter` và serialize lại khớp schema; thêm: 42 ví dụ (trừ union `AiRequest`) đi qua `Request.parse_body` ở chế độ strict.
- [x] `tests/conftest.py` chặn socket và DNS (autouse) và đặt credential AWS giả (qua `tests/offline.py`, nạp đầu tiên). Có test kiểm cả hai, và test S3 trong moto chạy được khi socket bị chặn.
- [x] Test chặn import: quét AST toàn bộ `app/`, bắt `import`, `from ... import` và `import_module("...")` / `__import__("...")` với `anthropic`, `openai`; có test cho chính bộ quét.
- [x] `.env.example` liệt kê đủ 12 biến ở `infra.md` mục 3 cộng `APP_VERSION`, không có bí mật; test đối chiếu danh sách biến với dòng tương ứng của `infra.md`.

Ý chưa đạt: không có. Chưa chạy trên bản deploy (việc deploy do người làm, thuộc C1b).

## Cần điều phối quyết định

1. **`GET /api/health` chưa có trong `docs/contracts/api.md`** (chỉ có schema `health` trong `api-common.schema.json`). Đề nghị thêm một dòng vào mục 5 hoặc mục 6. `APP_VERSION` cũng chưa có trong danh sách biến ở `infra.md` mục 3; C1b có thể đặt khi deploy, mặc định `0.1.0`, quá 40 ký tự thì bị cắt.
2. **`AGENTS.md` mục "Lệnh thường dùng"** có thể thêm: `cd services/api && uv sync && uv run pytest -q && uv run ruff check . && uv run mypy app`. Ngoài phạm vi thẻ nên tôi không sửa.
3. **`Request.parse_body` bắt buộc `Content-Type: application/json` và kiểm kiểu strict** (không nhận `"5"` cho số 5, không nhận khóa lạ): đúng `api.md` mục 1–2 ("API chỉ nhận body JSON", `400 validation_failed`). Người làm `apps/web/` cần gửi header này ở mọi `fetch` có body; nên báo cho B.
4. **`db.table("orders")` trả đối tượng `Table` của boto3** (tên đầy đủ ở `.name`; chuỗi tên có ở `db.table_name("orders")`). Thẻ viết `table("orders")` → `{TABLE_PREFIX}orders`, tôi hiểu là bảng mang tên đó. Nếu muốn `table()` trả chuỗi thì đổi nhỏ. `db.dynamodb_client()` là client của chính resource đó nên nhận giá trị Python thuần ở cả `transact_write_items` và `update_item` (đã thử trong moto), C2a và C2c không cần serializer.
5. **Ba test đọc tài liệu hoặc file của làn khác để bắt lệch**: `docs/contracts/data.md` mục 2 (bảng và khóa), `docs/contracts/infra.md` mục 3 (danh sách biến), và `services/ai/app/schemas/{generated,contract_json}.py` (bản chép phải giống hệt). Đổi một bên mà không đổi bên kia thì test đỏ; đó là chủ đích, nhưng ai sửa các file đó cần biết.
6. **Hai điều chỉnh nhỏ ngoài lời thẻ**: (a) thêm override mypy `ignore_missing_imports` cho `jsonschema` để `uv run mypy app tests` cũng sạch (`mypy app` không bị ảnh hưởng); (b) với cấu hình ruff giống `services/ai`, ruff 0.17.6 (bản trong `uv.lock`) vẫn báo `BLE001` và `FURB157`; `services/ai` hiện còn sạch vì chưa có mã vi phạm. Tôi sửa mã chứ không đổi cấu hình, và dùng một `# noqa: BLE001` có lý do ở chỗ bắt mọi ngoại lệ của handler. Nếu `services/ai` sau này cũng cần catch-all thì sẽ gặp lại.
7. `tests/offline.py` có `"AWS_SECRET_ACCESS_KEY": "testing"`: giá trị giả cố ý, để reviewer khỏi nhầm là bí mật.
