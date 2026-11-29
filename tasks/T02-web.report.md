# T02-web · Báo cáo

## Đã làm

- Đưa `apps/web` lên `main`: lấy toàn bộ `apps/web/**` và `pnpm-lock.yaml` từ `feat/B4-claude` (`2f5ca5d`, gồm B2, B5, B3, B4). Không lấy commit hợp đồng của T01 (`1598fa1`, `d2d4376`, `90206bc`); `contracts/`, `docs/`, `services/` giữ nguyên bản `main`.
- Sửa web theo hợp đồng T00:
  - `OrderLookupResult.items[]` gồm `product_id`, `product_name`, `images`, `has_active_request`, thay cho `products[]` với `name` và `has_request`.
  - `Order` có `items[] {product_id, product_name}` và `active_requests[] {request_id, product_id, status, label}`, thay cho `items[].request`.
- Mock theo `api.md` của `main`:
  - `product_id` không thuộc đơn → `422 product_not_in_order`, không tính lần tra sai;
  - `product_ids` trùng → `400 validation_failed` trên trường `product_ids`;
  - đơn dùng thử gồm 1–2 sản phẩm mẫu (`is_sample`) chọn ngẫu nhiên; shop không có sản phẩm mẫu → `404 product_not_found`;
  - mọi món đã có yêu cầu → "Đơn này đã gửi yêu cầu".
- UI: `ClaimFormPage` hiện nút "Chọn lại món" khi gặp `product_not_in_order` hoặc `request_exists`. Dòng chữ của món đã khiếu nại là "Món này đã gửi yêu cầu" (`api.md` mục 6).
- Thêm `src/mocks/handlers/seller.test.ts`: chạy luồng người bán → người mua qua MSW, kiểm từng phản hồi bằng Ajv theo `bundle.schema.json` của `main`.
- Thêm `scripts/check-no-file-input.mjs` (`pnpm --filter web check:bundle`), job `web` trong `.github/workflows/ci.yml`, và `apps/web/README.md` mô tả cách nối với API thật theo từng thẻ.

## File đã sửa

`apps/web/**` (mới trên `main`), `pnpm-lock.yaml`, `.github/workflows/ci.yml`, `tasks/T02-web.report.md`.

## Kiểm thử

- `pnpm --filter web typecheck` → 0 lỗi; `pnpm --filter web lint` → sạch
- `pnpm --filter web test` → 24 file, 133 passed
- `pnpm --filter web e2e` → 6 passed (B3, E-01, E-01 nhiều món, E-02, E-03, E-12)
- `pnpm --filter web build` và `build:mock` → thành công; `check:bundle` → chỉ `ProductsPage` có input file. Đã thử một chunk giả chứa input file: lệnh báo lỗi, exit 1.
- `pnpm install --frozen-lockfile` → lockfile khớp

## Nghiệm thu

- [x] Mock trả đúng hình dạng hợp đồng trên `main` (test Ajv qua MSW)
- [x] Không có `<input type="file">` ngoài trang sản phẩm của người bán
- [ ] Chạy `--mode real` với API thật: chờ C2a/C2b/C2c, xem bảng trong `apps/web/README.md`
- [ ] Thử camera trên iPhone Safari và Android Chrome thật (B1): cần người

## Cần điều phối quyết định

1. Duyệt việc sửa `.github/workflows/ci.yml` (thêm job `web`). Thẻ này do người điều phối giao trực tiếp.
2. Sau khi merge: đổi B2, B3, B4, B5 trên BOARD thành `merged`; các nhánh `feat/T01-claude`, `feat/B2-claude`, `feat/B3-claude`, `feat/B4-claude`, `feat/B5-claude` không còn cần.
3. `src/mocks/store/catalog.ts` vẫn dùng 3 mẫu nhịp mặc định ở `plan.md` mục 3.4, cho tới khi A2 có `catalog.json`.
4. Điểm và nhãn của kết luận mock vẫn là số giữ chỗ, cho tới khi A4 chốt công thức trong `docs/contracts/ai.md`.
