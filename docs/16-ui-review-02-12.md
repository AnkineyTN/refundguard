# 16 — Kết quả kiểm giao diện theo danh sách sửa ngày 02/12 (PR #36)

Tài liệu gửi bạn làm web. Ngày 02/12/2026. Điều phối kiểm bản `main` sau PR #36:
- chạy `pnpm --filter web build:mock` rồi `vite preview` ở `127.0.0.1:4173`, đúng lệnh bạn gửi;
- bấm thử bằng tài khoản dùng thử và các đơn mẫu;
- đối chiếu với danh sách sửa của Thái.

**Tóm tắt:** phần lớn đã đúng. Còn **3 việc cần sửa**:
1. email đang do trình duyệt tự soạn, có mã đơn và họ tên người mua, và không đọc bản ghi email của server;
2. luồng người mua còn chữ "món";
3. (thêm chiều 02/12) trên link thật, trang `/demo` và nút "Tôi là người mua" ở trang chủ trỏ tới shop và tài khoản của bản mock (mục 2.4).

Việc "Tổng giá trị đơn" trên trang người mua đã được Thái xác nhận là đúng như hiện tại (mục 2.3).

## 1. Đã đạt

**Người bán**
- **Tab Đơn hàng:**
  - khung tạo và sửa đơn có chữ "Số lượng" ở ô số lượng của mỗi sản phẩm;
  - danh sách đơn ghi số lượng tách khỏi tên ("Cốc gốm men lam · SL: 2 · 240.000 ₫").
- **Hộp yêu cầu:** số lượng tách khỏi tên ("SL: 1").
- **Trang chi tiết yêu cầu:**
  - khung đơn hàng chỉ có tên sản phẩm và kết quả ("Bình gốm men lam · Đáng tin · 93"), không còn "x1" hay số tiền;
  - thẻ từng sản phẩm ghi "Số lượng: 1 · Giá trị hoàn: 850.000 ₫";
  - các ô "Tin nhắn soạn sẵn" đã bỏ;
  - chữ "sản phẩm" thay "món" ("1 sản phẩm", "Gửi quyết định cho 1 sản phẩm");
  - thanh gửi quyết định có các thẻ riêng ("Bình gốm men lam · Hoàn tiền ×") xếp hàng ngang, bấm × bỏ được, có nút "Bỏ chọn tất cả".

**Người mua (tra mã đơn)**
- Mỗi sản phẩm chỉ hiện giá của cả sản phẩm ("Giá trị hoàn: 240.000 ₫" cho 2 chiếc). Không còn giá từng chiếc hay phần trăm giảm.
- Có "Tổng giá trị hoàn trả", cập nhật khi chọn sản phẩm.

## 2. Cần sửa

### 2.1 Email quyết định: dùng bản ghi của server, bỏ phần web tự soạn

Thái đã chốt cách gửi email (hợp đồng E1, đã ở `main`):
- `docs/contracts/api.md`: ghi chú (15) và mục "Email quyết định cho người mua";
- `contracts/api-seller.schema.json`: `DecisionEmailView` và `RequestDetail.emails`.

Theo hợp đồng này, **server** soạn và gửi email (Gmail SMTP), lưu thành bản ghi trong `RequestDetail.emails`. Thẻ E2 đang làm phần server. Đề xuất SES trước đó (`docs/15-decision-email.md`, đã xóa ở PR #48) không còn dùng; hợp đồng E1 thay cho nó.

Hiện web lệch hợp đồng ở ba chỗ:
1. **Nội dung:** `apps/web/src/lib/decisionEmail.ts` tự soạn email có **mã đơn** (tiêu đề "Kết quả yêu cầu hoàn hàng đơn DH-…" và trong thân thư) và **họ tên người mua** ("Chào Lê Thị Hoa,").
   - Thái quyết định thư **không** có mã đơn và số điện thoại: người mua gõ nhầm địa chỉ thì người lạ sẽ có mã đơn. Hợp đồng cũng bỏ họ tên.
   - Nội dung thật do server soạn theo mẫu trong `api.md`: "Chào bạn,", mỗi sản phẩm một đoạn, "Tổng tiền hoàn", chân thư.
2. **Trạng thái gửi không bền:** sau khi gửi, trang hiện "Đã gửi email kết quả tới …" nhưng chỉ nằm trong state của trang. Tải lại trang thì mất.
   - Hợp đồng: dưới quyết định của mỗi sản phẩm hiện trạng thái email **mới nhất có chứa sản phẩm đó**, lấy từ `RequestDetail.emails` (trường `item_ids`).
   - Ví dụ: "Đã gửi email" khi `sent`; "Chưa gửi được email" kèm `error_vi` khi `failed`; "Chế độ thử: email không được gửi." khi `not_sent`.
   - Bấm vào thì xem `subject` và `body_text`.
3. **Xem trước:** khung "Email gửi người mua" trước khi gửi đang hiện nội dung do web soạn, sẽ khác thư thật.
   - Thay bằng một dòng: "Hệ thống sẽ gửi email kết quả tới {email người mua} sau khi bạn gửi quyết định."
   - Bỏ phần web tự soạn, và bỏ nút "Sao chép email" của đường "server chưa gửi".

**Mock:** `decide` trong `mocks/store/inbox.ts` thêm một bản ghi vào `request.emails` đúng dạng `DecisionEmailView`:
- `email_id` = `{request_id}-{lượt}`;
- `status: "sent"`;
- `subject`, `body_text` theo mẫu của `api.md`: không mã đơn, "Chào bạn,";
- `item_ids` của lần gửi.

Có thể dùng `contracts/examples/valid/request_detail.with-emails.json` làm mẫu. Devpanel nên có kịch bản email `failed` để thử dòng "Chưa gửi được email".

**Test:** sửa `decisionEmail.test.ts`, `VerdictPage.test.tsx` theo cách mới. Thêm test:
- tải lại trang vẫn thấy trạng thái email;
- không có mã đơn trong khung email.

### 2.2 Đổi hết chữ "món" ở luồng người mua

Thái chốt: một sản phẩm là một dòng đơn (ví dụ 3 chai nước ngọt cùng loại là **1 sản phẩm**, số lượng 3). Mọi chữ "món" người dùng nhìn thấy đổi thành "sản phẩm"; chữ chỉ một cái cụ thể dùng "chiếc". Phía người mua còn các chỗ:

| File | Câu hiện tại | Gợi ý |
|---|---|---|
| `features/buyer/ShopPage.tsx:168` | "Đơn DH-CUP2X2 · 2 món" | "· 2 sản phẩm" |
| `features/buyer/ItemPicker.tsx:43` | "Chọn các món bạn muốn khiếu nại" | "Chọn các sản phẩm bạn muốn khiếu nại" |
| `features/buyer/ItemPicker.tsx:97` (và các test dùng nhãn này trong `ShopPage.test.tsx`) | "Món này gặp vấn đề gì?" | "Sản phẩm này gặp vấn đề gì?" |
| `features/buyer/ItemPicker.tsx:122` | "…, thiếu món…" | "…, thiếu hàng…" |
| `features/buyer/ShopPage.tsx:56, 151` | "Mọi món trong đơn này…", "Có món vừa được gửi yêu cầu…" | "sản phẩm" |
| `features/buyer/CaptureIntro.tsx:36, 45, 59` | "Chụp món hàng theo…", "… cho {n} món", "ghi rõ món cần chụp" | "sản phẩm" |
| `features/buyer/CapturePage.tsx:310` | "{n} món" / "món" | "sản phẩm" |
| `features/buyer/ExtraIntro.tsx:37` | "Mỗi món chụp thêm 1 nhịp…" | "Mỗi sản phẩm…" |
| `features/buyer/SubmittedPage.tsx:69` | "… cho {n} món (…). Các món này…" | "sản phẩm" |
| `mocks/store/*.ts` | các `message_vi`, nhật ký, câu chỉ dẫn của mock | khớp với câu server (thẻ S1 đổi phía server) |

Lệnh kiểm nhanh: `grep -rn "món" apps/web/src --include=*.tsx --include=*.ts`. Chỉ được còn trong comment hoặc test kiểm rằng chữ đó không xuất hiện.

### 2.3 (Đã chốt, không sửa) Trang người mua không có "Tổng giá trị đơn"

Thái và bạn làm web đã thống nhất bỏ dòng "Tổng giá trị đơn", chỉ giữ "Tổng giá trị hoàn trả". Bản hiện tại (kể cả test `ShopPage.test.tsx:174`) đã đúng.

### 2.4 Trang `/demo` và trang chủ trên link thật (thêm chiều 02/12)

Bản build thật (gọi API thật, không có MSW) vẫn hiện dữ liệu của bản mock. Giám khảo làm theo sẽ gặp lỗi ngay bước đầu.

| Chỗ | Hiện tại | Trên link thật thì |
|---|---|---|
| `features/common/DemoPage.tsx` | Link và QR của shop `k7m4q2xa`, nút "Đăng nhập người bán (SĐT 0912345678, mật khẩu demo1234)", 4 mã đơn `DH-…` | Shop không có, tài khoản không có, mã đơn không có |
| `features/common/HomePage.tsx:55` | Nút "Tôi là người mua (shop dùng thử)" tới `/s/k7m4q2xa` | "Không tìm thấy shop" |

**Sửa:** chỉ đổi khi không chạy mock (`mockedGroups().length === 0`, như `DemoPage` đang dùng cho khung kịch bản). Bản mock giữ nguyên.
- `/demo`:
  - bỏ link, QR của shop mock, tài khoản mock và các mã đơn mock;
  - giữ 3 bước, với câu: "Đăng nhập bằng tài khoản dùng thử trong hướng dẫn kèm bài nộp, hoặc đăng ký tài khoản mới", kèm nút tới `/seller/login` và `/seller/register`;
  - thêm một dòng: "Sau khi đăng nhập, link shop và mã QR nằm ở tab Link shop."
- Trang chủ: ẩn nút "Tôi là người mua (shop dùng thử)", hoặc cho nút đó tới `/demo`.
- "Tạo đơn dùng thử" (11) với tài khoản tự đăng ký trả `404 product_not_found` vì shop chưa có sản phẩm mẫu. Kiểm rằng trang hiện `message_vi` của server, không hiện màn lỗi chung.

**Test:** render `DemoPage` và `HomePage` ở chế độ thật: không có `k7m4q2xa`, `0912345678`, `demo1234` hay `DH-7K2Q9M`.

Tài khoản dùng thử thật do workflow `seed` nạp (Thái chạy), mật khẩu chỉ nằm trong hướng dẫn 1 trang, không đưa vào mã web.

## 3. Việc khác đã gửi trước

- `docs/13-ui-assistant.md`: khung chat trợ lý. Endpoint 32 sắp vào `main` (PR #38).
- `docs/14-ui-more-evidence.md`: dòng giải thích khi chọn "Yêu cầu thêm bằng chứng". Phần server (C2h) đang chờ CI (PR #39).
