# 19 — Kết quả kiểm PR #48 và PR #49 (chiều 02/12)

Tài liệu gửi bạn làm web. Ngày 02/12/2026.

Điều phối kiểm hai cách:
- **Đọc mã:** subagent `reviewer` đọc diff.
- **Bấm thử:** chạy `build:mock` và `vite preview`, thử ở màn 1024 px và điện thoại 375 px. Build thật (`pnpm --filter web build`) để kiểm trang `/demo`.

**Tóm tắt:**
- **PR #48** (đã merge; `docs/14` và `docs/16`): đạt gần hết, còn **1 lỗi** chữ lặp ở trạng thái email lỗi (mục 2.1).
- **PR #49** (khung chat, `docs/13`; **chưa merge**): chạy đúng hợp đồng, nhưng còn **2 lỗi phải sửa trước khi merge** (mục 1.1, 1.2), đều trên màn hẹp.

Test: 319/319 vitest, lint và typecheck sạch. CI của PR #49 xanh cả 6 job.

## 1. PR #49: khung chat trợ lý (phải sửa trước khi merge)

### 1.1 Nút "Hỏi trợ lý" che nút "Gửi quyết định"

- **Ở đâu:** trên điện thoại và màn 1024 px. Nút nổi "Hỏi trợ lý" (`AssistantShell.tsx:66`, `fixed`, góc phải dưới) che nửa phải nút "Gửi quyết định cho N sản phẩm" mỗi khi thanh quyết định dính đáy trang kết luận (`VerdictPage.tsx:216`).
- **Cách thấy lỗi:** thanh quyết định chỉ hiện sau khi người bán **chọn ít nhất một quyết định**. Chưa chọn thì không thấy lỗi.
  1. Ở màn 375 px hoặc 1024 px, mở trang kết luận của một yêu cầu đã có kết luận.
  2. Bấm "Hoàn tiền" (hoặc "Từ chối", "Yêu cầu thêm bằng chứng") ở một sản phẩm.
  3. Thanh quyết định dính đáy màn hình, nút "Gửi quyết định cho 1 sản phẩm" nằm ở góc phải dưới, ngay dưới nút "Hỏi trợ lý".
  - Điều phối đã chụp ở 375 px và 1024 px trên bản mock của PR #49 (`69eefd6`): nút "Hỏi trợ lý" che gần hết chữ "Gửi quyết định cho 1 sản phẩm".
- **Vì sao phải sửa:** đây là thao tác chính của người bán. `docs/13` mục 2 ghi nút chat "không chiếm chỗ".
- **Cách sửa**, chọn một:
  - ẩn nút "Hỏi trợ lý" khi thanh quyết định đang hiện (người bán đang chọn quyết định thì chưa cần hỏi);
  - hoặc trên màn hẹp đặt thanh quyết định cao hơn nút (khoảng 6,5rem từ đáy), hay dời nút sang góc trái.
- **Kiểm lại:** chụp màn hình ở 375–390 px và 1024 px, khi thanh quyết định có ít nhất một thẻ.

### 1.2 Bấm mã yêu cầu trong ngăn kéo: trang đã đổi mà ngăn kéo vẫn che

- **Ở đâu:** trên điện thoại (dưới 640 px), ngăn kéo phủ kín màn hình (`h-dvh w-full`, `AssistantShell.tsx:76-90`).
- **Lỗi:** bấm mã được dẫn hoặc chip "Yêu cầu được dẫn" (`ReplyView.tsx:35, 49`) thì URL đổi, nhưng ngăn kéo vẫn mở và che trang kết luận. Người bán không thấy gì thay đổi. Như vậy là chưa đạt `docs/13` mục 3: "bấm thì mở trang kết luận".
- **Cách sửa:** khi đang ở dạng ngăn kéo (màn chưa đủ rộng), đóng ngăn kéo khi `pathname` đổi (effect theo `useLocation` trong `AssistantShell`), hoặc ngay khi bấm link. Lịch sử chat vẫn giữ.
- **Test:** `AssistantShell.test.tsx:132-140` chỉ kiểm `pathname` và `findByText`, mà `findByText` vẫn thấy chữ nằm dưới lớp phủ. Thêm một assert rằng `dialog` đã biến mất sau khi bấm.

### 1.3 Nên sửa (không chặn)

- **Commit `69eefd6`:** commit ghi là "portal ngăn kéo", nhưng gộp cả phần chỉnh bố cục ngoài khung chat. `docs/13` mục 9 ghi các trang khác giữ nguyên. Không thấy chỗ nào làm hỏng logic, nhưng nên ghi rõ trong mô tả PR. Các file:
  - `CapturePage.tsx`, `ItemPicker.tsx` (luồng người mua);
  - `OrdersPage.tsx`, `ProductsPage.tsx` (lưới 2 cột);
  - `SellerLayout.tsx`, `OrderForm.tsx`, `InboxPage.tsx`.
- **`CapturePage.tsx:320`:** video có thêm `max-h-[50dvh]` cùng `aspect-[3/4] object-cover`. Khung xem trước bị cắt nhiều hơn khung hình thật sẽ chụp, nên người mua có thể đặt vật lệch khỏi khung. Thử trên điện thoại thật; nếu khung bị cắt, bỏ `max-h` hoặc dùng `object-contain`.
- **Ngăn kéo (`AssistantShell.tsx:79-83`):** có `role="dialog" aria-modal`, nhưng còn thiếu:
  - giữ focus trong hộp;
  - đặt focus vào ô nhập khi mở, trả focus về nút khi đóng;
  - khóa cuộn trang nền.
- **Lỗi 500 (`useAssistantChat.ts:35-37`):** `internal_error` có đủ envelope mà vẫn hiện "Không kết nối được, bạn thử lại.". Nên hiện `message_vi` của server khi có.
- **Tiêu đề thẻ tin soạn sẵn (`ReplyView.tsx:62`):** hiện "sản phẩm i1". `item_id` là mã nội bộ, người bán khó hiểu. Nên hiện tên sản phẩm:
  - nếu câu trả lời có tên thì dùng tên;
  - không có thì bỏ phần này, chỉ giữ quyết định và mã yêu cầu.
- **Chỉ ở bản mock:** nút ⚙ của bảng thử đè khoảng 1rem phần dưới nút "Hỏi trợ lý".

### 1.4 Đã đạt

- **`history`:** 10 lượt gần nhất, mỗi `text` tối đa 2100 ký tự. Chỉ thêm câu hỏi và `answer_vi` của phản hồi 200; lỗi không vào `history`.
- **`message`:** cắt khoảng trắng. Câu rỗng hoặc quá 500 ký tự thì không gửi. Có bộ đếm từ 400 ký tự.
- **Lỗi 429, 502, 503:** hiện `message_vi` và giữ câu đã nhập. Điều phối thử tay 429: "Hôm nay bạn đã hỏi đủ 30 câu.", không vào lịch sử.
- **Đang chờ:** khóa nút gửi và ô nhập, chặn gửi đúp, có dòng "Trợ lý đang xem dữ liệu…".
- **Mã được dẫn:** chỉ mã trong `cited_request_ids` mới thành link. Không render HTML hay Markdown (có test `<script>`).
- **`drafts`:** chỉ có nút "Sao chép", kèm dòng nhắc email tự gửi.
- **Dòng cố định:** "Trợ lý chỉ đọc dữ liệu, không quyết định thay bạn."
- **Dữ liệu:** câu hỏi và câu trả lời không vào URL hay `localStorage`. Lịch sử mất khi đăng xuất.
- **Gọi API:** chỉ qua `api("seller.assistant")`. Mock kiểm body và câu trả lời theo schema.
- Các chỗ khác với bản đầu của `docs/13` mà bạn đã ghi vào đầu tài liệu (mốc 1280 px, lịch sử ở `SellerLayout`, dòng nhắc email ở thẻ tin) đều hợp lý.

## 2. PR #48 (đã merge): sửa ở PR tiếp theo

### 2.1 Chữ lặp khi email lỗi (phải sửa)

- **Lỗi:** `EmailStatus.tsx:13` ghép "Chưa gửi được email. " với `error_vi`. Nhưng `error_vi` của lỗi SMTP (`api.md`, mục "Email quyết định cho người mua") đã là "Chưa gửi được email. Nội dung vẫn lưu ở đây.". Vì vậy người bán thấy:

  > Chưa gửi được email. Chưa gửi được email. Nội dung vẫn lưu ở đây.

- **Cách sửa:** `error_vi` đã mở đầu bằng "Chưa gửi được email" thì hiện nguyên `error_vi`. Còn lại (ví dụ "Đã chạm giới hạn email hôm nay.") mới thêm tiền tố "Chưa gửi được email.".
- **Test:** hai test đang khóa cứng câu lặp, sửa theo: `DecisionPanel.test.tsx:49` và `VerdictPage.test.tsx:165`.

### 2.2 Nên sửa

- **`DecisionPanel.tsx:52`:** câu "Email gửi người mua có kèm link shop." hiện cả khi email `failed` hoặc `not_sent`. Chỉ hiện câu này khi email mới nhất của sản phẩm đó là `sent` hoặc `pending`. Điều phối đã sửa `docs/14` cho khớp câu mới.

### 2.3 Đã đạt (điều phối thử tay)

- **Email:**
  - trước khi gửi, chỉ có một dòng "Hệ thống sẽ gửi email kết quả tới … sau khi bạn gửi quyết định.";
  - sau khi gửi, hiện "Đã gửi email"; bấm vào xem được tiêu đề và thân thư ("Chào bạn,", không mã đơn, không họ tên);
  - tải lại trang vẫn còn trạng thái;
  - web không còn tự soạn email.
- **"Yêu cầu thêm bằng chứng":** có dòng "Sản phẩm này sẽ được mở lại để người mua gửi yêu cầu mới và chụp lại."; sau khi gửi có "Người mua đã gửi lại được sản phẩm này.".
- **Chữ "món":** không còn chỗ nào người dùng nhìn thấy trong `apps/web/src`.
- **`/demo` và trang chủ trên bản build thật:** không còn shop, tài khoản và mã đơn mock. Có nút đăng nhập và đăng ký, và dòng "Sau khi đăng nhập, link shop và mã QR nằm ở tab Link shop." Trang chủ đã bỏ nút "Tôi là người mua".

## 3. Tiếp theo

1. Sửa mục 1.1 và 1.2 trên nhánh `feat/web-ai-assistant`, rồi merge PR #49 khi CI xanh. Mục 2.1 sửa cùng PR này hoặc PR riêng đều được.
2. Báo Thái để điều phối kiểm lại bằng ảnh chụp ở 375 px.
3. Sau đó làm `docs/17-ui-webmcp.md` (WebMCP).

## 4. Kiểm lại PR #49 ở bản `7ea369f` (tối 02/12)

Điều phối build mock lại và thử ở khổ 375 px.

| Mục | Kết quả |
|---|---|
| 1.1 Nút che "Gửi quyết định" | **Đã sửa.** "Hỏi trợ lý" giờ là một hàng dính dưới đầu trang. Chọn "Hoàn tiền" thì nút "Gửi quyết định cho 1 sản phẩm" hiện đủ, không bị che |
| 2.1 Chữ lặp khi email lỗi | **Đã sửa** (`EmailStatus.tsx`, có test) |
| 1.2 Ngăn kéo vẫn che trang | **Chưa sửa.** Hỏi "Hồ sơ nào cần xem trước?", bấm mã yêu cầu trong câu trả lời: URL đổi sang `/seller/requests/01KB…`, nhưng `dialog "Trợ lý"` vẫn mở, phủ kín màn hình. Người bán phải bấm "Đóng" mới thấy trang |

**Cách sửa 1.2**, trong `AssistantShell.tsx`. Ở màn rộng, khung chat là cột bên phải, không che trang, nên không cần đóng:

```tsx
const { pathname } = useLocation();
useEffect(() => {
  if (!wide) setOpen(false); // a link in the drawer (cited request, chip) opened a page: show it
}, [pathname]); // eslint-disable-line react-hooks/exhaustive-deps
```

Test: trong `AssistantShell.test.tsx` (màn hẹp), bấm link mã yêu cầu rồi `expect(screen.queryByRole("dialog")).not.toBeInTheDocument()`. Lịch sử chat vẫn còn khi mở lại.

Sửa xong 1.2 là merge được PR #49 khi CI xanh.
