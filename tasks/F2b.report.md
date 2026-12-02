# F2b · Báo cáo

## Đã làm gì

- API: `Response.to_lambda()` (`services/api/app/gateway.py`), chỗ duy nhất dựng dict trả cho API Gateway, luôn đặt `Cache-Control: no-store` và bỏ mọi `Cache-Control` do route tự đặt. Mọi nhánh của `create_handler` (2xx, 204, `HttpError`, lỗi không lường trước, 404) đều đi qua đó.
- Web: `api()` gọi `fetch` với `cache: "no-store"`. `upload.ts` không đổi.
- Test web mô phỏng bộ nhớ đệm HTTP của Safari: `globalThis.fetch` được bọc, GET có `cache` khác `"no-store"` mà URL đã lưu thì trả bản lưu. Lưu sẵn `410 session_expired` cho `/api/buyer/session`; tab mới (QueryClient mới, không cookie, store có phiên cũ đã hết hạn); gửi (20) cho đơn khác, sang `/capture`.
- Test API qua handler: (21) không cookie (401), (21) phiên đã `reopened` (410), (21) 200, (20) 201 có `Set-Cookie`, 204, 404, 500, và route không tự làm phản hồi cacheable được.
- `docs/contracts/api.md` mục 2: thêm một dòng "Bộ nhớ đệm" (bảng của mục 2 là bảng, nên câu nằm thành một hàng).

## File đã sửa

- `apps/web/src/api/http.ts`, `apps/web/src/api/http.test.ts`
- `apps/web/src/features/buyer/NoStoreCache.test.tsx` (mới)
- `services/api/app/gateway.py`
- `services/api/tests/capture/test_no_store.py` (mới), `services/api/tests/test_gateway.py` (hai assert header)
- `docs/contracts/api.md`
- `tasks/F2b.report.md`

## Test đỏ trước khi sửa

- Web, khi bỏ `cache: "no-store"` (3 đỏ): `NoStoreCache.test.tsx` "captures a different order from its first request, never reading the stored 410" (trang hiện "Phiên chụp đã hết hạn"), "start calls (24) for the new session", và `http.test.ts` "always calls fetch with cache: no-store".
- API, trước khi sửa `gateway.py`: cả 7 test của `test_no_store.py` đỏ.

## Lệnh đã chạy

- `cd apps/web && pnpm test`: 391 passed (391). `pnpm lint`, `pnpm typecheck`: sạch.
- `cd services/api && uv run ruff check .`: sạch. `uv run mypy app tests`: sạch. `uv run pytest tests/capture/test_no_store.py -q`: 7 passed. Toàn bộ `uv run pytest -q`: 1804 passed, 2 skipped, 1 failed (chỉ `eval_export::test_the_file_is_utf8_without_bom_and_lf`, đỏ vì CRLF của Windows như thẻ cho phép bỏ qua). Hai test cũ của `tests/test_gateway.py` assert đúng dict header nên được cập nhật thêm `Cache-Control: no-store`.

## Tiêu chí nghiệm thu

- [x] Test web mô phỏng bộ nhớ đệm đỏ trước, xanh sau.
- [x] web: test, lint, typecheck sạch.
- [x] API: pytest liên quan, ruff, mypy sạch; toàn bộ pytest chạy một lần ở cuối.
- [x] Không đổi mã lỗi, không đổi `410` của `session_expired`.
- [x] File sửa là UTF-8 không BOM, LF (kiểm bằng `file`/grep).

## Cần điều phối quyết định

- Máy của Thái đã lưu `410` cũ: bản lưu hết hạn sau 1 năm hoặc khi xóa dữ liệu trang. Sau khi deploy web mới, `cache: "no-store"` ở request bỏ qua bản đó nên không cần xóa tay.
