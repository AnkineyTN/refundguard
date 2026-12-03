# 18 — Hướng dẫn sử dụng 1 trang (bản nháp chữ)

Cập nhật: 02/12/2026 (C7a). Bản nháp chữ cho PDF 1 trang A4 ở `docs/plan.md` mục 9. Thái điền các chỗ `<...>` rồi dàn thành PDF. Tên nút và tên trang lấy từ chữ đang có trong `apps/web/src` (kiểm ngày 02/12/2026).

<!-- TODO Thái: điền số điện thoại, mật khẩu và link shop vào khung dưới đây khi dàn PDF. Đừng commit bản đã điền số điện thoại và mật khẩu. -->

---

## Thật Không? – dùng thử trong 3 phút

AI giúp người bán nhỏ biết một yêu cầu hoàn tiền có đáng tin không: người mua phải chụp sản phẩm trực tiếp theo thử thách ngẫu nhiên, AI thẩm định, người bán quyết định.

| | |
|---|---|
| **Link sản phẩm (HTTPS)** | https://d3bed9ugxzwag2.cloudfront.net |
| **Tài khoản người bán dùng thử** | Số điện thoại: `<số điện thoại>` · Mật khẩu: `<mật khẩu>` |
| **Link shop (hoặc quét mã QR)** | `<link shop>` |

**Cách dùng thử, 4 bước**

1. **Người bán lấy mã đơn.** Mở link sản phẩm, bấm "Tôi là người bán", đăng nhập bằng tài khoản trên. Vào tab "Đơn hàng", bấm "Tạo đơn dùng thử". Mã đơn mới hiện ra ngay cạnh nút; bấm "Sao chép mã" để lấy.
2. **Người mua mở link shop trên điện thoại.** Mở link shop (hoặc quét mã QR; tab "Link shop" của người bán cũng hiện link và mã QR này). Nhập mã đơn ở ô "Mã đơn hàng", bấm "Xác nhận". Chọn một hoặc nhiều sản phẩm, viết lời khiếu nại cho từng sản phẩm (ví dụ "cốc bị mẻ miệng"), nhập họ tên và email, tick ô đồng ý, bấm "Gửi yêu cầu".
3. **Chụp theo từng nhịp.** Bấm "Bật camera và bắt đầu". Làm đúng chỉ dẫn trên màn hình rồi bấm "Chụp". Mỗi nhịp có 20 giây. Một sản phẩm cần 3 nhịp, chỉ cần chụp 1 chiếc. Chụp xong, màn hình báo "Đã gửi, người bán sẽ phản hồi".
4. **Người bán xem kết luận và gửi quyết định.** Quay lại tab "Yêu cầu hoàn hàng", mở yêu cầu vừa gửi: xem nhãn, điểm, bảng 6 tín hiệu và khung hình. Chọn "Hoàn tiền", "Từ chối" hoặc "Yêu cầu thêm bằng chứng" cho từng sản phẩm, rồi bấm "Gửi quyết định cho … sản phẩm" và "Gửi" ở hộp xác nhận. Mỗi sản phẩm chỉ quyết định một lần; muốn làm lại thì bấm "Mở lại yêu cầu".

**Lưu ý**

- **Dùng điện thoại để chụp.** Camera chỉ chạy qua HTTPS; hãy cho phép trình duyệt dùng camera. Máy tính điền form được rồi quét mã QR hiện ra để chuyển sang điện thoại.
- Mỗi địa chỉ email nhận tối đa 5 email kết quả mỗi ngày. Dùng email thật của bạn để nhận thử.
- Email kết quả có thể vào thư mục Spam; hãy kiểm tra cả Spam và bấm "Không phải thư rác" để mở được link.
- Mỗi sản phẩm của một đơn chỉ gửi được một yêu cầu. Muốn thử lại, người bán bấm "Tạo đơn dùng thử" để lấy mã đơn mới.
- Chụp dở thì tiếp tục được trong 30 phút. AI chỉ gợi ý, người bán quyết định.
- Đơn từ 1.000.000 ₫ có thêm thử thách mã viết tay: tạo đơn thường, sửa giá để tổng đơn từ 1.000.000 ₫, chuẩn bị giấy bút.
- Sản phẩm mẫu là đồ thông dụng (ly thủy tinh, chén sứ, bình nước): bạn dùng ly, chén hay bình bất kỳ đang có để chụp. Nếu vật của bạn khác mẫu trong ảnh gốc của shop, hệ thống có thể báo khác mẫu. Đó là hành vi đúng: hệ thống so vật được chụp với ảnh gốc.
- Trợ lý nhận câu hỏi bằng giọng nói và đọc câu trả lời (dùng tốt nhất trên Chrome); giọng nói được trình duyệt gửi tới dịch vụ nhận dạng của trình duyệt.
