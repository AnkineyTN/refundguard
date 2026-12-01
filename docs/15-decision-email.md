# 15 — Email kết quả cho người mua khi người bán quyết định (đề xuất cho API)

Tài liệu gửi Thái. Ngày 02/12/2026. Phía web và mock đã làm xong; phần server chưa có, nên bản thật chưa gửi email.

## Thay đổi ở web

- Trang kết luận bỏ khung "Tin nhắn soạn sẵn" (3 tin và nút "Sao chép" của mỗi món).
- Người bán chọn quyết định cho từng sản phẩm rồi bấm "Gửi quyết định cho N sản phẩm". Hệ thống soạn **một** email gồm mọi quyết định của lần gửi đó và gửi tới email người mua đã nhập cho yêu cầu.
- Thanh gửi có phần "Email gửi người mua" để xem trước nội dung.
- Mock (`apps/web/src/mocks/store/inbox.ts`, `decide`) soạn và "gửi" email, lưu vào `outbox` của mock store. Devpanel hiện 3 email gần nhất.
- Gọi API thật thì web chưa biết server có gửi hay không. Vì vậy sau khi lưu quyết định, web báo "Hệ thống chưa tự gửi email" và cho người bán sao chép email (`decisionEmailSentByServer()` trong `apps/web/src/lib/decisionEmail.ts`).

## Nội dung email

Code soạn từ câu cố định, không do mô hình viết (giống `reply_drafts`, `ai.md` mục 6). Hàm mẫu ở `apps/web/src/lib/decisionEmail.ts`, test ở `decisionEmail.test.ts`; server nên cho ra đúng chữ như vậy.

```
Tiêu đề: Kết quả yêu cầu hoàn hàng đơn {order_code}

Chào {buyer_name},

{shop_name} đã xem yêu cầu hoàn hàng của bạn cho đơn {order_code}. Kết quả cho từng sản phẩm:

- {product_name} (số lượng {quantity}): Đồng ý hoàn tiền {line_value_vnd}.
- {product_name} (số lượng {quantity}): Chưa đủ căn cứ để hoàn tiền cho sản phẩm này.
- {product_name} (số lượng {quantity}): Shop cần thêm ảnh. Bạn mở lại link của shop, nhập lại mã đơn và gửi yêu cầu mới cho sản phẩm này giúp shop nhé. Link: {shop_url}

Tổng giá trị hoàn: {tổng line_value_vnd của các dòng hoàn tiền}.   ← chỉ khi có ít nhất một dòng hoàn tiền

Bạn liên hệ shop nếu cần trao đổi thêm.

Trân trọng,
{shop_name}
```

- Chỉ liệt kê các món có trong body của lần gọi (15) đó.
- **Không** đưa vào email: ghi chú nội bộ (`decision.note`), điểm, nhãn, tín hiệu, lý do.
- Dòng "Shop cần thêm ảnh" khớp với C2h: món đó được mở lại để người mua gửi yêu cầu mới.

## Đề xuất phía server (cần Thái chốt)

1. **Gửi:** sau khi `TransactWriteItems` của (15) thành công, API soạn và gửi email qua Amazon SES (`ap-southeast-2`). Gửi lỗi không làm hỏng quyết định đã lưu; chỉ ghi nhận kết quả gửi.
2. **Hợp đồng:** thêm vào response của (15) (`RequestDetail`) một trường để web biết email đã gửi chưa, ví dụ `decision_email: { status: "sent" | "failed" | "disabled", sent_at }`. Cách khác là thêm `LogAction` `buyer_emailed` vào nhật ký. Khi có trường này, web bỏ `decisionEmailSentByServer()` và đọc response.
3. **Hạ tầng:** SES identity cho tên miền gửi, quyền `ses:SendEmail` cho Lambda API, biến `DECISION_EMAIL_ENABLED` (mặc định tắt) để demo không gửi nhầm.
4. **Quy tắc 9 của `AGENTS.md`:** email người mua không nằm trong log; log chỉ ghi `request_id` và kết quả gửi.

Đổi hợp đồng thì theo quy tắc 1: schema, `docs/contracts/api.md`, type sinh lại, web và API trong cùng một PR.
