# 14 — "Yêu cầu thêm bằng chứng" tự mở lại món (ghi chú giao diện)

Tài liệu cho bạn làm web. Ngày 02/12/2026. Thái chốt hai thay đổi phía server, làm qua hai thẻ C2g và C2h:

1. **C2g:** tin soạn sẵn "Yêu cầu thêm bằng chứng" có thêm link trang shop ở cuối, ví dụ "… Bạn mở lại link của shop và chụp thêm giúp shop nhé. Link: https://…/s/k7m4q2xa". Server nối link khi trả (14) và (15).
2. **C2h:** người bán chọn **"Yêu cầu thêm bằng chứng"** cho một món thì server **tự mở lại riêng món đó**. Người mua vào link shop, nhập lại mã đơn, gửi yêu cầu mới cho món đó, và chụp lại từ đầu.
   - Món đã quyết định hoàn tiền hay từ chối không bị mở.
   - Yêu cầu cũ vẫn ở trạng thái "Đã có kết luận", kèm quyết định "Yêu cầu thêm bằng chứng". Yêu cầu mới hiện như một lần gửi mới của cùng đơn.

Không đổi schema, nên web chạy đúng mà không phải sửa. Các thay đổi dưới đây chỉ để người bán hiểu chuyện gì xảy ra.

## Việc cần làm ở web

**Trang kết luận (14):**
- Cạnh nút "Yêu cầu thêm bằng chứng" (hoặc trong dòng xác nhận trước khi gửi), thêm dòng nhỏ: "Món này sẽ được mở lại để người mua gửi yêu cầu mới và chụp lại."
- Món đã có quyết định "Yêu cầu thêm bằng chứng": sau dòng "Đã quyết định: Yêu cầu thêm bằng chứng lúc …", thêm "Người mua đã gửi lại được sản phẩm này." (02/12, sau E1: tin soạn sẵn đã bỏ, hệ thống tự gửi email có link shop; khi email mới nhất của sản phẩm là `sent` hoặc `pending` thì thêm "Email gửi người mua có kèm link shop.")
- Tin soạn sẵn "Yêu cầu thêm bằng chứng" giờ dài hơn một chút vì có link. Kiểm thẻ tin và nút "Sao chép" vẫn hiện gọn, link xuống dòng được.

**Tab Yêu cầu hoàn hàng (theo đơn):** khi người mua gửi lại, đơn có thêm một lần gửi mới, xếp mới nhất trước như hiện nay (`order_code=`). Không cần đổi gì; chỉ kiểm hiển thị đúng khi một đơn có 2 lần gửi cho cùng một món.

**Nút "Mở lại yêu cầu" (16)** giữ nguyên. Nó vẫn mở lại cả yêu cầu, dùng khi người lạ gửi hộ hoặc cần làm lại toàn bộ.

## Mock

- Trong mock store, quyết định `request_more_evidence` gỡ khóa món đó khỏi `active_requests` của đơn. Ví dụ: tra `DH-3P8XWA` sau khi quyết định thì món chọn được lại.
- Thêm `" Link: {origin}/s/{shop_id}"` vào cuối tin `request_more_evidence` khi trả (14).

## Test gợi ý

- Quyết định "Yêu cầu thêm bằng chứng" xong: trang kết luận hiện dòng "Người mua đã gửi lại được món này…".
- E2e (mock):
  1. người bán chọn "Yêu cầu thêm bằng chứng";
  2. người mua tra lại mã đơn, chọn được món đó và gửi;
  3. người bán thấy lần gửi thứ hai trong đơn.
