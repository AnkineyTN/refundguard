# Ảnh gốc cho sản phẩm mẫu

Thư mục này có **3 ảnh JPEG** gốc của 3 sản phẩm mẫu: ảnh thật do nhóm chụp đồ của nhóm (ngày 02/12/2026), cạnh dài 1024 px, đã xóa EXIF. Workflow `seed` lấy ảnh theo thứ tự tên file và gán cho 3 sản phẩm mẫu:

| File | Sản phẩm mẫu | Trong ảnh |
|---|---|---|
| `1-ly.jpg` | Ly thủy tinh | Cốc thủy tinh trong **có quai**, thân có hoa văn nổi dạng ô tròn dài, đặt trên mặt bàn gỗ, nền tường trắng |
| `2-chen.jpg` | Chén sứ | Chén sứ trắng trơn, không hoa văn, thấy rõ miệng và lòng chén, trên mặt bàn gỗ |
| `3-binh.jpg` | Bình nước | Bình nhựa trong, **nắp tròn màu xanh ngọc**, thân in chữ "love what you do" màu xanh ngọc, chụp đứng (dọc) |

Giám khảo chụp ly, chén, bình của chính họ, nên vật trong phiên chụp có thể khác ảnh gốc: khác hình, khác màu nắp, không có quai, không có chữ. Khi đó hệ thống có thể báo khác mẫu (tín hiệu "Khớp ảnh gốc" không đạt). Đó là hành vi đúng: hệ thống so vật được chụp với ảnh gốc của shop. `docs/18-huong-dan-1-trang.md` dặn giám khảo điều này.

Muốn đổi ảnh thì giữ yêu cầu: đuôi `.jpg` hoặc `.jpeg`, cạnh dài khoảng 1024 px, ảnh thật do nhóm chụp (không dùng ảnh của người khác), xóa EXIF, giữ tên `1-…`, `2-…`, `3-…` để thứ tự không đổi. Với đồ thủy tinh, tránh lóa trên thành ly (đèn, cửa sổ phản chiếu).

Thiếu ảnh thì script dừng với thông báo rõ trước khi ghi bất cứ thứ gì.
