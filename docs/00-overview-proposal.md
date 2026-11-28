# 00 — Tổng quan & Proposal

Cập nhật: 28/11/2026 · Hạn nộp: 02/12/2026

## Tóm tắt

RefundGuard là web app thẩm định yêu cầu hoàn tiền bằng AI, làm lớp trung gian cho shop và sàn thương mại điện tử. Người mua chụp bằng chứng theo một **chuỗi nhịp thử thách ngẫu nhiên, mỗi nhịp có hạn vài chục giây**, ngay trên trình duyệt điện thoại. AI kiểm tra từng nhịp, rồi kết luận tổng hợp theo **6 tín hiệu**. **Điểm 0–100 do code tính**, kèm gợi ý cho người bán. Người bán là người quyết định cuối cùng.

- **Khách hàng của sản phẩm:** người bán (shop) và sàn TMĐT.
- **Người dùng chính:** người bán, có tài khoản.
- **Người mua:** là khách, không cần tài khoản. Vào qua một QR/link chung của shop, nhập mã đơn và email liên hệ (bản MVP chưa xác thực hai thông tin này).
- **Giá trị:** chặn bằng chứng dựng cảnh, ảnh có sẵn hoặc ảnh chỉnh sửa; giảm thời gian kiểm tra thủ công; vẫn bảo vệ khách thật (cảnh báo lỗi theo lô).

## Bài toán

Ảnh là bằng chứng chính trong yêu cầu hoàn tiền, nhưng làm giả ảnh ngày càng rẻ:

- **Dựng cảnh:** ảnh lấy trên mạng, chụp sản phẩm khác, cố tình làm hỏng.
- **Ảnh chỉnh bằng AI:** thêm vết nứt, vết xước, vết bẩn vào ảnh thật.
- **Tái sử dụng:** một ảnh cho nhiều đơn, nhiều tài khoản dùng chung ảnh.
- **Chi phí kiểm tra thủ công:** người bán phải so từng ảnh và nhắn tin qua lại. Dễ duyệt ẩu hoặc từ chối nhầm khách thật.

Hiện chưa có mô hình nào phát hiện ảnh AI một cách đáng tin cậy. Vì vậy hệ thống **không đặt cược vào việc phát hiện ảnh giả**, mà dựa vào:

1. **Kiểm soát lúc chụp:** chỉ chụp bằng camera trong trình duyệt, không cho chọn ảnh từ thư viện.
2. **Thử thách ngẫu nhiên do server sinh**, có hạn theo từng nhịp. Kẻ gian không biết trước để chuẩn bị ảnh.
3. **AI chỉ trả lời câu hỏi kiểm chứng được:** bao nhiêu ngón tay, mã viết gì, có phải cùng một vật không, vết lỗi ở đâu.
4. **Code tính điểm** từ các quan sát đó, có luật cứng chặn trường hợp rõ ràng.

## Giải pháp một dòng cho mỗi bên

- **Người bán:** thiết lập một lần (SKU, ảnh chuẩn, QR của shop) → nhận hồ sơ đã có điểm và lý do → chọn chấp nhận / yêu cầu chụp lại / từ chối.
- **Người mua:** quét QR → nhập mã đơn + email → chọn sản phẩm từ danh mục của shop và chọn lý do → làm 3–4 nhịp chụp, mỗi nhịp có phản hồi ngay → theo dõi kết quả qua link.

## Phạm vi

MVP được cắt xuống mức tối thiểu: người bán chỉ cần **danh mục SKU + ảnh chuẩn**. Không có danh sách đơn, không có OTP.

| Trong phạm vi (MVP dự thi) | Phiên bản sau | Ngoài phạm vi |
|---|---|---|
| Tài khoản người bán (seed sẵn tài khoản demo) | **Xác thực email người mua bằng OTP** | Quản lý đơn hàng đầy đủ, thanh toán thật |
| QR/link chung của shop | **Danh sách đơn (thêm tay, import CSV, đồng bộ từ sàn) để tự xác minh mã đơn + email** | Admin, nhiều nhân viên/phân quyền, nhiều sàn |
| Danh mục SKU + ảnh chuẩn | Chỉ hiện các sản phẩm có trong đơn, nút "Xác nhận đơn" cho người bán | Khiếu nại quyết định của người bán |
| Luồng khách: nhập mã đơn + email (chưa xác thực), chọn SKU từ danh mục, tạo hồ sơ, chụp nhịp | Tích hợp API/webhook với sàn | SMS, push notification |
| AI: sinh thử thách, chấm nhịp, kết luận, 6 tín hiệu, pHash | CAPTCHA chống tạo hồ sơ hàng loạt | Video, ghi âm, chứng minh lỗi chức năng bằng clip |
| Hàng đợi tra soát, trang kết luận, 3 hành động | | Lý do "không nhận được hàng" |
| Cảnh báo lỗi theo lô | | Ứng dụng mobile native |
| Email thông báo (link theo dõi, kết quả) | | |
| Trang "Dùng thử" cho ban giám khảo, chế độ demo | | |
| P1: trợ lý tra soát (chat), nhịp bổ sung nhắm tín hiệu yếu | | |

**Đánh đổi đã chấp nhận của MVP:** ai có link shop cũng tạo được hồ sơ với mã đơn bất kỳ. Giảm thiểu bằng rate limit theo IP, và hiển thị rõ cho người bán rằng "Mã đơn do người mua nhập, chưa xác minh". Vì danh tính người mua chưa được xác thực, mọi ảnh trùng giữa hai hồ sơ khác nhau đều bị coi là gian lận (luật cứng `duplicate_across_requests`).

## Quyết định đã chốt

| # | Chủ đề | Quyết định | Ngày |
|---|---|---|---|
| D1 | Nền tảng | Web app. Người mua chụp trên trình duyệt điện thoại. Máy tính: có camera ngoài thì cho dùng, không có thì hiện QR để mở tiếp trên điện thoại | 28/11 |
| D2 | Vai trò | Người bán có tài khoản; người mua là khách, nhập mã đơn + email liên hệ, chưa xác thực (xem D15) | 28/11 |
| D3 | Cách vào luồng khách | Một QR/link chung cho mỗi shop, không tạo link theo từng yêu cầu | 28/11 |
| D4 | Ảnh chuẩn | Theo SKU, up một lần. Cho phép tạo sau khi có khiếu nại đầu tiên (được đánh dấu) | 28/11 |
| D5 | Thử thách | Chuỗi 3–4 nhịp. Mỗi nhịp có hạn riêng (mặc định 20 giây; nhịp viết mã dài hơn). Phản hồi ngay từng nhịp | 28/11 |
| D6 | Chấm điểm | 6 tín hiệu, điểm 0–100 do code tính, có luật cứng. LLM chỉ trả quan sát | 28/11 |
| D7 | Frontend | React + Vite + TypeScript (SPA) | 28/11 |
| D8 | Backend | NestJS (BFF + worker BullMQ) | 28/11 |
| D9 | CSDL | Postgres 16 (không dùng DynamoDB) | 28/11 |
| D10 | AI | Service Python riêng trong compose, gọi API OpenAI hoặc Anthropic qua lớp adapter; đổi hãng/model bằng biến môi trường. Không dùng Bedrock/AgentCore/Lambda | 28/11 |
| D11 | Hạ tầng | Một EC2 (ARM, Singapore) chạy docker compose; S3 cho ảnh; Caddy cho HTTPS; tên miền riêng | 28/11 |
| D12 | Email | Gửi email thông báo (link theo dõi, kết quả, hồ sơ chờ duyệt) bằng Resend với tên miền riêng. OTP chuyển sang phiên bản sau (D15) | 28/11 |
| D13 | Ngân sách | AWS ~20 USD credit (EC2 + S3); API AI trả trước, có giới hạn chi tiêu và key riêng cho production | 28/11 |
| D14 | Hạn | Đóng băng code 12:00 ngày 02/12 | 28/11 |
| D15 | MVP tối thiểu | Không OTP, không danh sách đơn. Người bán chỉ cần danh mục SKU + ảnh chuẩn. Mã đơn và email do người mua nhập, chưa xác minh. OTP và danh sách đơn để phiên bản sau | 28/11 |

## Tiêu chí thành công (cho buổi chấm)

1. Giám khảo mở link public trên điện thoại, đi hết luồng người mua và người bán mà không cần hướng dẫn ngoài trang "Dùng thử".
2. Bộ đánh giá A6 (70 hồ sơ, 4 lớp) chạy bằng một lệnh, có số liệu trên phần holdout:
   - Hồ sơ gian lận (lớp 2–4) **không** được gợi ý chấp nhận: mục tiêu ≥ 90%.
   - Hồ sơ hợp lệ (lớp 1) không bị gợi ý từ chối: mục tiêu ≥ 90%.
3. Chấm một nhịp: trung vị < 3 giây (phía AI). Có kết luận trong vòng 60 giây sau nhịp cuối.
4. Biết chi phí thật cho một hồ sơ (từ bảng `llm_calls`).
5. Mọi con số trên slide truy được về một lần chạy có log.

## Thuật ngữ

| Thuật ngữ | Nghĩa |
|---|---|
| Hồ sơ (refund request) | Một yêu cầu hoàn tiền cho **một** sản phẩm, kèm mã đơn do người mua nhập. Có mã dễ đọc dạng `HS-7K2Q9M` |
| Thử thách (challenge) | Một lượt chụp gồm 3–4 nhịp. Một hồ sơ có tối đa 3 thử thách (lần đầu + chụp lại) |
| Nhịp (step) | Một yêu cầu chụp cụ thể có hạn giờ, ví dụ "Giơ 3 ngón tay cạnh sản phẩm" |
| Lần thử (attempt) | Một lần nộp khung hình cho một nhịp. Tối đa 2 lần mỗi nhịp |
| Khung hình (frame) | Ảnh JPEG lấy từ luồng camera tại thời điểm người mua bấm chụp |
| Quan sát (observations) | Dữ liệu LLM trả về: giá trị kiểm chứng được, không phải điểm |
| Tín hiệu (signal) | Một trong 6 thành phần của điểm, giá trị 0–1, do code tính |
| Luật cứng (hard rule) | Điều kiện chặn nhãn bất kể tổng điểm, ví dụ ảnh trùng với một hồ sơ khác |
| Kết luận (verdict) | Kết quả tổng hợp: điểm, nhãn gợi ý, tín hiệu, lời nhắn soạn sẵn |
| Ảnh chuẩn (reference image) | Ảnh sản phẩm do người bán up theo SKU |
| Lỗi theo lô (batch alert) | Nhiều hồ sơ thật cùng SKU, cùng loại lỗi trong một khoảng thời gian |
| Chế độ demo | Cờ `DEMO_MODE`. Bật trang `/demo` (tài khoản người bán demo, link shop demo, gợi ý kịch bản) |
