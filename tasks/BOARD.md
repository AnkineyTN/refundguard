# BOARD

Chỉ phiên điều phối sửa file này. Mã và tiêu chí nghiệm thu theo `docs/plan.md` mục 7; việc lớn được tách nhỏ (C2a, C2b...). Cách giao việc: `docs/09-agent-workflow.md`.

Trạng thái: `todo`, `doing`, `review`, `changes`, `merged`, `cut`.

| Mã | Việc | Làn | Giao cho | Trạng thái | Nhánh / PR | Phụ thuộc |
|---|---|---|---|---|---|---|
| T00 | Chuyển repo sang thiết kế trong `docs/plan.md`: `docs/contracts/`, viết lại `contracts/`, khung `services/api`, `app/llm`; đơn có nhiều món | Chung | điều phối (Opus) | review | `feat/T00-plan-architecture`, PR #3 vào `main` (PR #2 đã merge vào `chore/agent-workflow`, chưa tới `main`) | — |
| T00-ai | `services/ai/app/llm`: runner, `FakeLLMClient`, adapter Anthropic, smoke cho A1 | AI | sonnet-dev | merged | gộp vào `feat/T00-plan-architecture` | phần hợp đồng của T00 |
| T00-api | Khung `services/api`: router, lỗi, cấu hình, 9 bảng, handler mẫu + test `moto` | API | sonnet-dev | merged | gộp vào `feat/T00-plan-architecture` | phần hợp đồng của T00 |
| A1 | Chọn mô hình bằng số đo | AI | Thái | todo | — | — |
| A2 | Phân loại khiếu nại + bộ sinh thử thách | AI | sonnet-dev | doing | worktree của `sonnet-dev`, từ `feat/T00-plan-architecture` | T00 |
| A3 | Kiểm tra từng nhịp (mã + prompt; đo 60 khung do người) | AI | sonnet-dev | todo | — | T00 |
| A4 | Thẩm định tổng hợp + công thức điểm | AI | sonnet-dev | todo | — | T00 |
| A5 | Entrypoint AgentCore, chạy được trong Lambda (deploy do người) | Hạ tầng | kiro | todo | — | A3, A4, C1b |
| A6 | Script đánh giá 4 lớp (chụp bộ kiểm thử: cả nhóm) | AI | sonnet-dev | todo | — | A4 |
| A7 | Nhịp bổ sung (P1), trợ lý hỏi đáp (P2) | AI | — | todo | — | P0 xong |
| A8 | Số liệu và 3 slide kỹ thuật | — | Thái | todo | — | A6 |
| B1 | Thử camera trên máy thật | Web | thành viên B | todo | — | — |
| B2 | Trang người mua: tra mã đơn, form, phiên chụp 3 nhịp | Web | thành viên B | todo | — | T00 |
| B3 | Tài khoản, sản phẩm, đơn, link shop | Web | thành viên B | todo | — | T00 |
| B4 | Hộp "Yêu cầu hoàn hàng" + trang kết luận | Web | thành viên B | todo | — | T00 |
| B5 | Chặn đường tắt: nhãn camera, chuyển phiên bằng QR | Web | thành viên B | todo | — | B2 |
| B6 | Khung chat trợ lý (P1), WebMCP (P2) | Web | — | todo | — | P0 xong |
| B7 | Video 3 phút | — | thành viên B | todo | — | P0 xong |
| C1a | Tài khoản AWS, Budgets, IAM user, Anthropic Console, khóa trong SSM | Hạ tầng | Thái | todo | — | — |
| C1b | Hạ tầng dạng mã: S3 + CloudFront, API Gateway + Lambda, DynamoDB | Hạ tầng | kiro | doing | `feat/C1b-kiro`, từ `feat/T00-plan-architecture` | T00 (C1a chỉ cần trước khi deploy) |
| C2a | Bảng DynamoDB, đăng ký và đăng nhập, cookie phiên | API | sonnet-dev | doing | worktree của `sonnet-dev`, từ `feat/T00-plan-architecture` | T00 |
| C2b | Sản phẩm, đơn, link shop, tra mã đơn + khóa tạm theo IP | API | sonnet-dev | todo | — | C2a |
| C2c | Yêu cầu (ghi có điều kiện theo từng món), phiên chụp, URL ký sẵn, token chuyển thiết bị; nhận 2 ý nghiệm thu của A2 (khung hình sau hạn bị từ chối, chưa xong nhịp 1 thì không lấy được nhịp 2) | API | sonnet-dev | todo | — | C2b, A2 |
| C3 | Điều phối pipeline: kiểm tra nhịp, thẩm định, ghi kết luận | API | sonnet-dev | todo | — | C2c, A3, A4 |
| C4 | Trần chi phí, giới hạn tần suất, xóa dữ liệu | API | sonnet-dev | todo | — | C3 |
| C5 | Dữ liệu mẫu, tài khoản dùng thử, API "Tạo đơn dùng thử" | Hạ tầng | kiro | todo | — | C2c |
| C6 | MCP tool (P1) | API | — | todo | — | P0 xong |
| C7 | README, hướng dẫn 1 trang, nộp bài | — | Thái | todo | — | P0 xong |
| C8 | Trực sản phẩm tới 11/12 | — | Thái | todo | — | C7 |
| S1 | Slide 10 trang | — | cả nhóm | todo | — | A8 |
