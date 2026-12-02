# F1b · Trang kết luận tự cập nhật khi người mua đang chụp

- **Agent:** sonnet-dev
- **Làn:** Web
- **Phụ thuộc:** không (làm trên `main` hiện tại)
- **Ước lượng:** dưới 1 giờ

## Mục tiêu

Lỗi a của lần chạy thử prod 02/12 (thẻ F1). Thái tái hiện ngày 03/12 và chốt nguyên nhân:
- `detailRefetchMs` trong `apps/web/src/queries/seller.ts` trả `false` khi `status` là `capturing`.
- Vì vậy trang kết luận (14) mở lúc người mua còn đang chụp **không bao giờ tự cập nhật**. Trang giữ "Người mua đang chụp." và không có 3 nút, trong khi danh sách yêu cầu (poll 5 giây) đã hiện nhãn mới.
- Mở trang **sau khi** người mua chụp xong thì đủ 3 nút.

Thẻ này là một PR nhỏ, merge cùng đợt với PR #57 (F2) rồi deploy một lần.

## Đọc trước

- `apps/web/src/queries/seller.ts`: `detailRefetchMs`, `useRequestDetail`
- `apps/web/src/features/seller/VerdictPage.tsx`, `DecisionPanel.tsx`
- `apps/web/src/features/seller/VerdictExtraBeat.test.tsx` (test có sẵn của `detailRefetchMs`, dòng 139–141)
- `docs/10-web-guide.md` mục 4.4, phần "Trang kết luận (14)"

## Được sửa (chỉ những đường dẫn này)

- `apps/web/src/queries/seller.ts`: chỉ `detailRefetchMs` và chú thích của nó
- `apps/web/src/features/seller/*.test.tsx`
- `docs/10-web-guide.md`: thêm một gạch đầu dòng ở mục 4.4 về `capturing`
- `tasks/F1b.report.md`

## Việc cần làm

1. `detailRefetchMs`:
   - `capturing`: **4000** (mới);
   - `assessing`: 2000, như cũ;
   - `awaiting_extra`: 5000, như cũ;
   - mọi trạng thái khác (`ready`, `needs_human`, `capture_expired`, `reopened`): `false`, như cũ.
2. Sửa chú thích của hàm cho khớp.
3. Test:
   - Thêm kiểm `detailRefetchMs("capturing") === 4000` và `false` cho `needs_human`, `capture_expired`, `reopened`, cạnh test có sẵn.
   - Thêm một test vitest cho `VerdictPage`, với MSW hoặc mock store, không tải lại trang và không gọi `refetch` bằng tay:
     - (14) trả `capturing` thì trang hiện "Người mua đang chụp." và chưa có 3 nút;
     - server chuyển yêu cầu sang `ready` có kết luận;
     - trang tự hiện 3 nút Hoàn tiền / Từ chối / Yêu cầu thêm bằng chứng.

     Dùng fake timer (`vi.useFakeTimers({ shouldAdvanceTime: true })` hoặc tương tự) để không phải chờ 4 giây thật.
   - Test phải **đỏ** khi `capturing` còn trả `false`. Ghi điều này vào báo cáo.
4. `docs/10-web-guide.md` mục 4.4, phần đầu trang của "Trang kết luận (14)": thêm gạch đầu dòng "Khi `capturing`: gọi lại (14) mỗi 4 giây, để người bán mở trang lúc người mua còn đang chụp vẫn thấy kết luận và 3 nút ngay khi có."

## Tiêu chí nghiệm thu

- [ ] `cd apps/web && pnpm test && pnpm lint && pnpm typecheck` sạch.
- [ ] Test mới đỏ khi chưa sửa, xanh sau khi sửa (ghi trong báo cáo).
- [ ] Không đổi hợp đồng, không đổi chữ trên giao diện.
- [ ] Mọi file đã sửa là UTF-8 không BOM, LF.

## Cấm

- Sửa file ngoài mục "Được sửa".
- Cài Chromium hay chạy Playwright trên máy.
- Dùng PowerShell để ghi file.

## Commit

`fix(web): the verdict page reads (14) again while the buyer is capturing (F1b)`
