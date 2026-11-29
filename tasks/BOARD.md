# BOARD

Chỉ phiên điều phối sửa file này. Mã và tiêu chí nghiệm thu theo `docs/plan.md` mục 7; việc lớn được tách nhỏ (C2a, C2b...). Cách giao việc: `docs/09-agent-workflow.md`.

Trạng thái: `todo`, `doing`, `review`, `changes`, `merged`, `cut`.

| Mã | Việc | Làn | Giao cho | Trạng thái | Nhánh / PR | Phụ thuộc |
|---|---|---|---|---|---|---|
| T00 | Chuyển repo sang thiết kế trong `docs/plan.md`; đơn có nhiều món; một yêu cầu nhiều món, chụp chung một phiên | Chung | điều phối (Opus) | review | PR #3 đã merge; phần "một yêu cầu nhiều món" ở `feat/T00-multi-item-requests`, PR vào `main` | — |
| T00-ai | `services/ai/app/llm`: runner, `FakeLLMClient`, adapter Anthropic, smoke cho A1 | AI | sonnet-dev | merged | gộp vào `feat/T00-plan-architecture` | phần hợp đồng của T00 |
| T00-api | Khung `services/api`: router, lỗi, cấu hình, 9 bảng, handler mẫu + test `moto` | API | sonnet-dev | merged | gộp vào `feat/T00-plan-architecture` | phần hợp đồng của T00 |
| A1 | Chọn mô hình bằng số đo | AI | Thái | todo | — | — |
| A2 | Phân loại mọi món một lần + bộ dựng thử thách 3–15 nhịp | AI | sonnet-dev | todo | thẻ mới `tasks/A2.md`; bản 3 nhịp dừng ở `2f624a3` (`worktree-agent-a2b98d93b5325dfb7`) | hợp đồng nhiều món |
| A3 | Kiểm tra từng nhịp (mã + prompt; đo 60 khung do người) | AI | sonnet-dev | todo | — | T00 |
| A4 | Thẩm định từng món + công thức điểm | AI | sonnet-dev | todo | thẻ `tasks/A4.md` | hợp đồng nhiều món |
| A5 | Entrypoint AgentCore, chạy được trong Lambda (deploy do người) | Hạ tầng | kiro | todo | — | A3, A4, C1b |
| A6 | Script đánh giá 4 lớp (chụp bộ kiểm thử: cả nhóm) | AI | sonnet-dev | todo | — | A4 |
| A7 | Nhịp bổ sung (P1), trợ lý hỏi đáp (P2) | AI | — | todo | — | P0 xong |
| A8 | Số liệu và 3 slide kỹ thuật | — | Thái | todo | — | A6 |
| B1 | Thử camera trên máy thật | Web | thành viên B | todo | — | — |
| B2 | Trang người mua: tra mã đơn, chọn nhiều món, form, phiên chụp nhiều nhịp | Web | thành viên B | todo | — | T00 |
| B3 | Tài khoản, sản phẩm, đơn, link shop | Web | thành viên B | todo | — | T00 |
| B4 | Hộp "Yêu cầu hoàn hàng" + trang kết luận | Web | thành viên B | todo | — | T00 |
| B5 | Chặn đường tắt: nhãn camera, chuyển phiên bằng QR | Web | thành viên B | todo | — | B2 |
| B6 | Khung chat trợ lý (P1), WebMCP (P2) | Web | — | todo | — | P0 xong |
| B7 | Video 3 phút | — | thành viên B | todo | — | P0 xong |
| C1a | Tài khoản AWS, Budgets, IAM user, Anthropic Console, khóa trong SSM | Hạ tầng | Thái | todo | — | — |
| C1b | Hạ tầng dạng mã: S3 + CloudFront, API Gateway + Lambda, DynamoDB | Hạ tầng | kiro | review | APPROVE vòng 2; gộp vào `feat/T00-multi-item-requests` (chờ PR merge) | T00 (C1a chỉ cần trước khi deploy) |
| C2a | Bảng DynamoDB, đăng ký và đăng nhập, cookie phiên | API | sonnet-dev | doing | worktree `agent-a2fc8b902814db500`, chưa commit; dừng vì hết hạn mức Sonnet, chạy tiếp sau 18:20 | T00 |
| C2b | Sản phẩm, đơn, link shop, tra mã đơn + khóa tạm theo IP | API | sonnet-dev | todo | — | C2a |
| C2c | Gửi yêu cầu nhiều món (khóa từng món, ước tính chi phí), phiên chụp 3–15 nhịp, URL ký sẵn, chuyển thiết bị; nhận 2 ý nghiệm thu của A2 | API | sonnet-dev | todo | thẻ `tasks/C2c.md` | C2a, C2b |
| C3 | Pipeline thẩm định từng món, `AiClient` thật, hộp yêu cầu và trang kết luận, quyết định từng món, mở lại | API | sonnet-dev | todo | thẻ `tasks/C3.md` | C2c (A4, A5 khi chạy thật) |
| C4 | Giới hạn tần suất, xóa dữ liệu (endpoint 17, 27), kiểm trần chi phí khi chạy thật | API | sonnet-dev | todo | — | C3 |
| C5 | Dữ liệu mẫu, tài khoản dùng thử, API "Tạo đơn dùng thử" | Hạ tầng | kiro | todo | — | C2c |
| C6 | MCP tool (P1) | API | — | todo | — | P0 xong |
| C7 | README, hướng dẫn 1 trang, nộp bài | — | Thái | todo | — | P0 xong |
| C8 | Trực sản phẩm tới 11/12 | — | Thái | todo | — | C7 |
| S1 | Slide 10 trang | — | cả nhóm | todo | — | A8 |

## Đường lùi

- **Nhiều món làm chậm P0** (12:00 ngày 01/12): web tạm giới hạn mỗi yêu cầu 1 món (chọn 1 món, 3 nhịp). Hợp đồng và API giữ nguyên 1–10 món, nên bỏ giới hạn chỉ cần sửa web.
