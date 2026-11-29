# Thiết kế cũ (RefundGuard v1) — chỉ tham khảo

Ngày 28/11/2026 nhóm chọn `docs/plan.md` (kế hoạch "Thật Không?") làm nguồn sự thật. Các file trong thư mục này mô tả bản thiết kế trước đó: EC2 + docker compose, NestJS BFF + BullMQ, Postgres + Redis, AI service FastAPI, email Resend, không có danh sách đơn.

Những điểm đã bị thay thế:

| Chủ đề | Thiết kế cũ | Hiện tại (`docs/plan.md`) |
|---|---|---|
| Hạ tầng | EC2, docker compose, Caddy | S3 + CloudFront, API Gateway + Lambda, AgentCore Runtime |
| Dữ liệu | Postgres, Redis | DynamoDB, S3 |
| Backend | NestJS BFF + worker | Lambda Python |
| Mô hình | OpenAI hoặc Anthropic | Anthropic (Haiku 5.5, Sonnet 5.5); adapter giữ `fake` cho test |
| Đơn hàng | Không có danh sách đơn (D15) | Người bán tạo đơn; người mua nhập mã đơn, hệ thống tra trước khi gọi AI |
| Liên hệ người mua | Email, có thông báo qua Resend | Họ tên, số điện thoại, địa chỉ; không gửi email |

Vẫn có thể đọc để lấy ý tưởng chi tiết (luật nghiệp vụ, kịch bản test, kịch bản demo), miễn là không mâu thuẫn với `docs/plan.md`.
