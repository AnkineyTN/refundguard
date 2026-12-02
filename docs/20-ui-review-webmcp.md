# 20 — Kết quả kiểm WebMCP (PR #53, tối 02/12)

Tài liệu gửi bạn làm web. Ngày 02/12/2026.

**Tóm tắt:** WebMCP đạt `docs/17`. `reviewer` kết luận APPROVE: 363/363 test trên máy, lint, typecheck, build và `check:bundle` đều đạt. Còn **1 việc phải sửa ngay**: một test chập chờn làm CI của `main` đỏ (mục 1). Các mục ở phần 2 nên sửa, nhưng không chặn deploy.

## 1. Phải sửa: test chập chờn làm CI của `main` đỏ

- **Test:** `apps/web/src/webmcp/useWebMcp.test.tsx:117`, `does nothing outside the seller console: leaving /seller/* removes the tools`.
- **CI:** job `web` của `main` (run 46886182176) trượt ở `expect(signal.aborted).toBe(true)`, báo "expected false to be true". Trên máy Windows thì đạt.
- **Lý do:** khi chuyển sang trang người mua, React dọn effect của `SellerLayout` (gọi `ac.abort()`) sau khi trang mới đã hiện, nên ngay lúc `findByText("trang người mua")` trả về, `signal` có thể chưa bị hủy.
- **Sửa:** chờ thay vì kiểm ngay.
  ```ts
  await router.navigate("/s/k7m4q2xa");
  expect(await screen.findByText("trang người mua")).toBeInTheDocument();
  await waitFor(() => expect(signal.aborted).toBe(true));
  ```
  Nên sửa tương tự cho test "signing out aborts the signal" (dòng 120–125), vì nó cùng kiểu.
- Chức năng không sai: điều phối thử tay (mục 3), đăng xuất thì cả 8 tool đều bị gỡ.

## 2. Nên sửa (không chặn)

1. **Gọi tool khi hộp thoại khác đang mở** (`tools.ts:135, 181-182, 203-207`):
   - **Lỗi:** `open_request` và `set_decision` chuyển trang và tải dữ liệu **trước** khi biết có hộp thoại nào đang mở. Nếu agent gọi `set_decision` cho yêu cầu B trong lúc người bán đang xác nhận yêu cầu A, trang phía sau sang B nhưng hộp thoại vẫn là của A.
   - Hộp thoại chỉ có tên sản phẩm, nên người bán dễ tưởng mình đang quyết cho B.
   - **Sửa:** kiểm "đang bận" trước khi `navigate` (ví dụ thêm `isConfirmPending()` vào `confirm.tsx`), và ghi **mã đơn** (`detail.order.order_code`) vào tiêu đề hộp thoại `set_decision`, ví dụ "Agent đề nghị gửi quyết định · đơn DH-…".
2. **Hộp thoại cũ hiện lại sau khi rời console** (`useWebMcp.ts:38-41`, `tools.ts:203-206, 270, 292`):
   - **Lỗi:** `cancelPendingConfirm()` chỉ đóng hộp thoại **đã mở**. Nếu tool đang chờ `navigate` hay `fetchDetail` mà người bán rời `/seller/*`, thì sau đó `requestConfirm` vẫn giữ chỗ.
   - Khi người bán quay lại, một hộp thoại cũ hiện ra. Bấm đồng ý thì API ghi vẫn được gọi.
   - **Sửa:** truyền `ac.signal` vào `createTools`, rồi gộp với `signal` của `execute` (`AbortSignal.any([...])`) trước khi gọi `confirm` và trước lời gọi API ghi.
3. **Test còn thiếu theo `docs/17` mục 5:**
   - render thẳng các trang người mua (`/s/:shopId`, `/capture`, `/done`) khi có `modelContext`, kiểm `registerTool` không được gọi;
   - `signal` của `execute` bị hủy khi hộp thoại đang mở thì tính là Hủy, không có POST.
4. **Hộp thoại (`confirm.tsx:76-81`):**
   - có `aria-modal` nhưng chưa giữ focus trong hộp, nên phím Tab đi ra được trang phía sau;
   - nếu khung trợ lý đang mở, một lần Esc vừa đóng khung trợ lý vừa hủy hộp thoại.

## 3. Điều phối đã thử tay (bản mock của `main`)

Trình duyệt thử không có WebMCP thật, nên điều phối giả `document.modelContext` để bắt các tool rồi gọi `execute`:

| Kiểm | Kết quả |
|---|---|
| Chưa đăng nhập | Không có tool nào |
| Đăng nhập | Đủ 8 tool; annotation và schema (`additionalProperties: false`) đúng mục 2 |
| `list_requests`, `open_request` | Không có email, họ tên người mua, URL ảnh. Lời khiếu nại nằm trong `buyer_text_untrusted`. `open_request` chuyển sang trang kết luận |
| `set_decision` | Hộp thoại "Agent đề nghị gửi quyết định" có tên sản phẩm, quyết định, ghi chú, câu mở lại sản phẩm, câu email. Focus ở "Hủy" |
| Gọi tool thứ hai khi hộp thoại còn mở | `confirmation_pending`: "Đang chờ người bán xác nhận việc trước." |
| Hủy, Esc | `cancelled: true`, quyết định không đổi |
| `item_id` lạ | Lỗi `validation_failed`, không mở hộp thoại |
| Đồng ý gửi | Quyết định lưu, trang cập nhật, tool trả `email.status` |
| Đăng xuất | Cả 8 tool bị `abort` |

## 4. Tiếp theo

1. Sửa mục 1, mở PR, **chờ CI xanh rồi mới merge**. CI giờ chỉ chạy job liên quan, nên một PR chỉ sửa `apps/web` chạy `web` và `web-e2e`, khoảng 5 phút.
2. Mục 2 làm khi có thời gian, cùng PR hoặc PR sau.
