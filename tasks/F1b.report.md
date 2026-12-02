# F1b · Báo cáo

## Đã làm gì

- `detailRefetchMs`: `capturing` trả 4000 (mới); `assessing` 2000 và `awaiting_extra` 5000 như cũ; mọi trạng thái khác `false`. Chú thích của hàm đã sửa cho khớp.
- `DecisionPanel`: `reopened` và `capture_expired` không còn `return null`, mỗi trạng thái hiện một `Alert tone="info"` với đúng chữ của thẻ, không có nút. Các trạng thái khác giữ nguyên.
- `docs/10-web-guide.md` mục 4.4, "Trang kết luận (14)": thêm gạch đầu dòng `capturing` (gọi lại mỗi 4 giây) và hai gạch đầu dòng cho `reopened`, `capture_expired`.
- Test mới:
  - `detailRefetchMs("capturing") === 4000` và `false` cho `needs_human`, `capture_expired`, `reopened` (cạnh test có sẵn trong `VerdictExtraBeat.test.tsx`).
  - `VerdictPage` với MSW và fake timer (`shouldAdvanceTime`): (14) trả `capturing` thì thẻ hiện "Người mua đang chụp." và chưa có 3 nút; store chuyển yêu cầu sang `ready` có kết luận; sau 4,2 giây giả trang tự hiện 3 nút, không tải lại, không gọi `refetch` tay.
  - `DecisionPanel.test.tsx`: với `reopened` và `capture_expired`, thẻ hiện đúng dòng chữ và không có nút Hoàn tiền / Từ chối / Yêu cầu thêm bằng chứng.

## Test đỏ trước khi sửa

Chạy hai file test trước khi sửa mã: 4 test đỏ.
- `VerdictExtraBeat.test.tsx`: "reads endpoint 14 every 4 s while capturing..." (nhận `false`, cần 4000).
- `VerdictExtraBeat.test.tsx`: "shows the capturing line without the 3 buttons, then the verdict and the 3 buttons by itself..." (không tìm thấy nút "Hoàn tiền" vì `capturing` không poll).
- `DecisionPanel.test.tsx`: `reopened` và `capture_expired` (không có dòng chữ vì panel trả `null`).

Sau khi sửa: tất cả xanh.

## File đã sửa

- `apps/web/src/queries/seller.ts`
- `apps/web/src/features/seller/DecisionPanel.tsx`
- `apps/web/src/features/seller/VerdictExtraBeat.test.tsx`
- `apps/web/src/features/seller/DecisionPanel.test.tsx`
- `docs/10-web-guide.md`
- `tasks/F1b.report.md`

## Lệnh kiểm thử đã chạy

```
cd apps/web && pnpm test && pnpm lint && pnpm typecheck
```

- `pnpm test`: 50 file, 376 test passed.
- `pnpm lint`: eslint sạch.
- `pnpm typecheck`: tsc --noEmit sạch.

## Tiêu chí nghiệm thu

- [x] `pnpm test`, `pnpm lint`, `pnpm typecheck` sạch.
- [x] Test mới đỏ khi chưa sửa, xanh sau khi sửa.
- [x] Không đổi hợp đồng. Chữ mới trên giao diện chỉ có hai dòng ở bước 5.
- [x] File đã sửa là UTF-8 không BOM, LF trong index (kiểm bằng `git ls-files --eol` và `git diff --cached --check`; bản làm việc là CRLF do `core.autocrlf` của Windows, như mọi file khác của repo).

## Cần điều phối quyết định

- Không có.
