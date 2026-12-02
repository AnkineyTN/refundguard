# F2b · Không trình duyệt nào được lưu đệm phản hồi API (Safari giữ `410` của (21) 1 năm)

- **Agent:** sonnet-dev
- **Làn:** Web, API
- **Phụ thuộc:** F2 (PR #57, đã merge)
- **Ước lượng:** dưới 1 giờ

## Mục tiêu

Lỗi F2 trên iPhone (Safari) chưa hết sau PR #57. Thái thử ngày 03/12:
- đơn mới `DH-ZC5H66` (TK thử 5), lần gửi đầu, mở bằng QR (tab mới), vẫn báo "Phiên chụp đã hết hạn (30 phút)";
- cùng việc đó trong tab riêng tư thì chụp bình thường.

**Nguyên nhân (điều phối đã xác minh):**
- WebKit coi phản hồi `410 Gone` không có header bộ nhớ đệm là còn hạn **365 ngày**: `Source/WebCore/platform/network/CacheValidation.cpp`, "Implicit lifetime", `case 301` / `case 410`.
- API không gửi `Cache-Control` nào. Vì vậy sau khi (21) `GET /api/buyer/session` trả `410 session_expired` một lần (trang `/done` gọi lại sau khi người bán mở lại yêu cầu), Safari giữ phản hồi đó trong bộ nhớ đệm HTTP chung của mọi tab thường.
- Từ đó mọi trang chụp đọc lại `410` cũ mà không hỏi server, với bất kỳ đơn nào. Tab riêng tư có bộ nhớ đệm riêng nên không bị.

PR #57 (xóa cache React Query sau (20) và (23)) vẫn đúng cho trường hợp cùng tab, nhưng không chạm tới bộ nhớ đệm HTTP.

## Đọc trước

- `apps/web/src/api/http.ts`: `api()`, chỗ duy nhất web gọi `/api`
- `apps/web/src/api/upload.ts`: PUT lên S3; **không** đổi
- `services/api/app/gateway.py`: `Response`, cách dựng header và `cookies` cho API Gateway v2; `services/api/app/main.py`: `create_handler`, gồm cả nhánh lỗi
- `apps/web/src/features/buyer/ResendAfterReopen.test.tsx`: test của F2, dùng lại cách dựng
- `docs/contracts/api.md` mục 2 (cookie, phiên)

## Được sửa (chỉ những đường dẫn này)

- `apps/web/src/api/http.ts` và `apps/web/src/api/http.test.ts`
- `apps/web/src/features/buyer/*.test.tsx` (test mới)
- `services/api/app/gateway.py` (hoặc `main.py` nếu header chung đặt ở đó)
- `services/api/tests/**`
- `docs/contracts/api.md`: một câu ở mục 2
- `tasks/F2b.report.md`

## Việc cần làm

1. **Web.** Trong `api()`, mọi lời gọi `fetch` thêm `cache: "no-store"`.
   - Đây là phần sửa được cho máy **đã** lưu `410`: header của server không xóa được bản đã lưu, còn `no-store` ở request bỏ qua bộ nhớ đệm hoàn toàn.
   - Không đổi `upload.ts`.
2. **API.** Mọi phản hồi của `ApiFunction` có header `Cache-Control: no-store`:
   - mọi mã: 2xx, 204, 4xx (gồm `410`), 5xx;
   - cả lỗi do `HttpError` lẫn lỗi không lường trước.

   Đặt ở một chỗ chung (nơi dựng dict trả cho API Gateway), không rải theo từng route.
3. **Test web (vitest), mô phỏng đúng lỗi:**
   - Thay `globalThis.fetch` bằng một lớp bọc giả làm bộ nhớ đệm HTTP của trình duyệt. Request `GET` có `cache` khác `"no-store"` mà URL có trong bộ nhớ thì trả bản đã lưu; còn lại gọi `fetch` gốc (MSW).
   - Lưu sẵn trong đó một `410 session_expired` cho `/api/buyer/session`.
   - Dựng một tab mới: `QueryClient` mới, không có cookie phiên cũ, mock store có sẵn một phiên cũ đã hết hạn.
   - Gửi (20) cho một đơn **khác**, sang `/capture`. Khẳng định:
     - trang hiện "Bật camera và bắt đầu", không hiện "Phiên chụp đã hết hạn";
     - bấm bắt đầu thì (24) chạy cho phiên mới.
   - Test phải đỏ khi bỏ `cache: "no-store"`; ghi vào báo cáo.
   - Thêm một test đơn vị: `api()` luôn gọi `fetch` với `cache: "no-store"`.
4. **Test API (pytest):**
   - Qua handler, (21) không cookie (`401`) và (21) với phiên của yêu cầu đã `reopened` (`410`) đều có `Cache-Control: no-store`.
   - (20) thành công (`201` có `Set-Cookie`) cũng vậy.
   - Một phản hồi `204` cũng vậy.
5. `docs/contracts/api.md` mục 2: thêm câu "Mọi phản hồi API có `Cache-Control: no-store`, và web gọi API với `cache: "no-store"`. Safari giữ phản hồi `410` không có header bộ nhớ đệm tới 1 năm."

## Tiêu chí nghiệm thu

- [ ] Test web mô phỏng bộ nhớ đệm đỏ trước khi sửa, xanh sau khi sửa (ghi trong báo cáo).
- [ ] `cd apps/web && pnpm test && pnpm lint && pnpm typecheck` sạch.
- [ ] `cd services/api && uv run pytest tests/<thư mục liên quan> -q`, `uv run ruff check .`, `uv run mypy app tests` sạch.
  - Chạy toàn bộ `uv run pytest -q` một lần ở cuối.
  - Bỏ qua 2 test chỉ đỏ vì CRLF của Windows: `eval_export::test_the_file_is_utf8_without_bom_and_lf` và `infra/tests::test_policy_file_is_clean_json`.
- [ ] Không đổi mã lỗi, không đổi `410` của `session_expired`.
- [ ] Mọi file đã sửa là UTF-8 không BOM, LF.

## Cấm

- Gọi AWS hay mô hình thật.
- Sửa file ngoài mục "Được sửa".
- Cài Chromium hay chạy Playwright trên máy.
- Dùng PowerShell để ghi file.

## Commit

`fix(web,api): no browser may cache an API answer; Safari kept the 410 of (21) for a year (F2b)`
