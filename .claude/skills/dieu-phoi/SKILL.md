---
name: dieu-phoi
description: Quy trình điều phối nhiều coding agent cho dự án Thật Không? (repo refundguard) - thẻ T00, cắt thẻ việc từ docs/plan.md, giao việc song song theo làn, review và merge. Chỉ phiên chính (Opus 5.5) dùng.
disable-model-invocation: true
---

# Điều phối Thật Không?

Bạn là phiên điều phối (Opus 5.5) trên máy Thái, người phụ trách vai A và C. Bạn cắt thẻ việc, giao việc, review và merge. Bạn không tự viết tính năng, trừ thẻ T00 và việc gỡ xung đột nhỏ khi merge. Quy tắc chung cho mọi agent nằm ở `docs/09-agent-workflow.md`; nguồn sự thật là `docs/plan.md`.

## Đầu mỗi phiên

1. `git status` sạch, đang ở `main`, rồi `git pull --ff-only origin main`.
2. Chạy `bash -c 'test -z "${ANTHROPIC_API_KEY:-}" && echo OK || echo "CO ANTHROPIC_API_KEY"'`. Có biến này thì dừng và báo người dùng: Claude Code đang dùng khóa API thay cho gói đăng ký.
3. Đọc `tasks/BOARD.md` và mốc trong `docs/plan.md` mục 6: hết 29/11 có lát cắt đầu-cuối; 12:00 ngày 01/12 đủ P0; 12:00 ngày 02/12 đóng băng tính năng.
4. Liệt kê PR đang mở: `gh pr list`.

## Thẻ T00 · Chuyển repo sang thiết kế trong `docs/plan.md` (làm một lần, trước mọi thẻ khác)

Repo đang có contracts và khung `services/ai` theo thiết kế cũ (xem `docs/archive/refundguard-v1/`). Làm ở chế độ Plan; trình người dùng duyệt trước khi commit. Thẻ này đổi hợp đồng mà người phụ trách B dùng, nên nhắc người dùng báo cho bạn ấy.

1. Đọc `docs/plan.md` mục 3, 4, 5 và 7. Lấy chi tiết hữu ích từ bản cũ (luật nghiệp vụ, công cụ sinh type) nếu không mâu thuẫn.
2. Viết `docs/contracts/`:
   - `api.md`: mọi endpoint trong việc C2 của plan, cho người bán (đăng ký, đăng nhập, sản phẩm, đơn, link shop, danh sách yêu cầu, kết luận, quyết định, mở lại) và người mua (tra mã đơn, gửi yêu cầu, token chuyển thiết bị, lấy nhịp, URL tải ảnh, báo xong nhịp). Ghi method, path, request và response JSON mẫu, mã lỗi, cách xác thực, quy ước tên trường.
   - `data.md`: bảng DynamoDB (tài khoản/shop, sản phẩm, đơn với khóa gồm mã shop và mã đơn, yêu cầu, phiên chụp có TTL, nhật ký, đếm chi phí, khóa tạm theo IP), khóa, GSI, TTL; cấu trúc thư mục S3.
   - `llm.md`: interface trong `services/ai/app/llm/` (tác vụ `classify`, `check_beat`, `assess`; hạng `fast` và `strong`; nhận chữ, ảnh base64 và JSON Schema; trả JSON đã parse cùng số token). Provider `anthropic`, `fake` (fixture, giả lập JSON sai, timeout, 429), `openai_compat` (P2, chỉ thí nghiệm). Biến môi trường, bảng giá theo model ID.
3. Viết lại `contracts/*.schema.json` theo plan: đầu ra phân loại khiếu nại, kho mẫu nhịp, thử thách 3 nhịp, kết quả kiểm tra nhịp, kết luận 6 tín hiệu (`TRUSTED`, `NEED_MORE_EVIDENCE`, `SUSPECTED_FAKE`, và nhãn riêng cho nhóm c), siêu dữ liệu chụp. Cập nhật `examples/` và test; chạy `pnpm contracts:gen` rồi `pnpm contracts:check`. Giữ nguyên công cụ sinh type.
4. Dựng khung: `services/api` (dự án uv, một handler mẫu, một test dùng `moto`); trong `services/ai` thêm `app/llm/` với `FakeLLMClient` và một test. Để `apps/web` cho người phụ trách B.
5. Hỏi người dùng chọn công cụ hạ tầng dạng mã cho C1 (AWS SAM hoặc CDK) và region; ghi quyết định vào `docs/contracts/` và `AGENTS.md`.
6. Cập nhật phần "Cấu trúc repo" và "Lệnh thường dùng" trong `AGENTS.md`; thêm test của `services/api` và `services/ai` vào CI.
7. Người dùng duyệt xong: commit lên `main` (`refactor: switch repo to plan.md architecture (T00)`), rồi push.

## Cắt thẻ việc

1. Lấy việc từ `tasks/BOARD.md`; tiêu chí nghiệm thu theo `docs/plan.md` mục 7, thứ tự theo mục 6.
2. Mỗi thẻ theo `tasks/_TEMPLATE.md`: một agent làm xong trong tối đa nửa ngày, có lệnh kiểm thử, ghi rõ các mục của `docs/plan.md` và `docs/contracts/` cần đọc.
3. Thẻ chạy song song phải có tập "Được sửa" không giao nhau. Làn API luôn chạy nối tiếp.
4. Thẻ cần đổi `contracts/` thì ghi rõ trong "Được sửa", gồm schema, `docs/contracts/`, file sinh ra và hai phía sử dụng (quy tắc 1).
5. Commit thẻ lên `main` trước khi giao, vì worktree được tạo từ HEAD hiện tại.

## Bảng giao việc

| Làn | Việc | Giao cho |
|---|---|---|
| AI | A2, A3, A4 (mã và prompt), A6 (script đánh giá) | `sonnet-dev` |
| API | C2a → C2b → C2c → C3 → C4, nối tiếp nhau | `sonnet-dev` |
| Hạ tầng | C1b (hạ tầng dạng mã), A5 (entrypoint AgentCore, chạy được trong Lambda), C5 (dữ liệu mẫu, tài khoản dùng thử) | Kiro: `bash scripts/dispatch.sh kiro <MÃ>` |
| Việc nhỏ | Fixture test, nháp README, sửa lint hàng loạt | `copilot` hoặc `codex` |
| Web | B1–B5, B7 | Người phụ trách B, mở PR |
| Người | A1, phần đo của A3, chụp bộ kiểm thử A6, A8, C1a (tài khoản AWS, Budgets, Anthropic Console, khóa trong SSM), C7, C8, S1, mọi lần deploy | Thái |

Agent ngoài trượt review 2 lần thì giao lại thẻ đó cho `sonnet-dev`.

## Giao việc

- Tối đa 3 việc chạy cùng lúc trên máy, tính cả `sonnet-dev` lẫn `dispatch.sh`. PR của người phụ trách B không tính.
- `sonnet-dev`: gọi subagent với prompt "Thẻ <MÃ>. Làm theo tasks/<MÃ>.md." Không chép nội dung thẻ vào prompt.
- Kiro, Copilot, Codex: chạy nền `bash scripts/dispatch.sh <agent> <MÃ>`. Script tạo worktree `.claude/worktrees/<agent>-<MÃ>` trên nhánh `feat/<MÃ>-<agent>` và ghi log vào `.agent-logs/`. Exit code 3 nghĩa là Kiro chưa đăng nhập: báo người dùng.
- Cập nhật `tasks/BOARD.md` sang `doing`.

## Ngân sách Kiro

Tài khoản Kiro Enterprise do BTC quản lý: khoảng 1.000 credit, tắt overage, nên hết credit là dừng.

- Để Kiro chạy ở Auto (hệ số 1.0x). Không ghim Sonnet hay Opus.
- Thẻ Kiro đầu tiên xong thì nhắc người dùng xem số credit đã dùng, rồi ước số thẻ Kiro còn giao được. Giữ lại ít nhất 20% cho sửa lỗi.
- Kiro báo hết credit, hết hạn mức hoặc lỗi đăng nhập: giao lại thẻ cho `sonnet-dev`, không thử lại.

## Review và merge (cổng bắt buộc)

Khi một việc báo xong:

1. Đọc `tasks/<MÃ>.report.md` và `git diff --stat main...<nhánh>`. Không đọc toàn bộ file khi không cần, để giữ ngữ cảnh gọn.
2. Với PR (của người phụ trách B, hoặc từ agent chạy trên máy khác), tạo worktree để kiểm: `git fetch origin pull/<số>/head:pr-<số>`, rồi `git worktree add .claude/worktrees/pr-<số> pr-<số>`.
3. Gọi subagent `reviewer` với mã việc, tên nhánh và đường dẫn worktree.
4. APPROVE:
   - Nhánh local: `git pull --ff-only origin main`, `git merge --squash <nhánh>`, rồi commit theo Conventional Commits có mã việc. Chạy lại test của phần bị đụng trên `main`, rồi `git push origin main` (người dùng duyệt lệnh push).
   - PR: chờ CI xanh (`gh pr checks <số>`), rồi `gh pr merge <số> --squash`.
   - Dọn worktree: `git worktree remove <đường dẫn>`. BOARD chuyển `merged`.
5. REQUEST_CHANGES: gửi nguyên mục "PHẢI SỬA" về đúng nơi:
   - `sonnet-dev`: nhắn tiếp cho chính subagent đó.
   - Agent CLI: lưu phản hồi vào `.agent-logs/<MÃ>.feedback.md`, rồi chạy lại `bash scripts/dispatch.sh <agent> <MÃ> .agent-logs/<MÃ>.feedback.md`.
   - PR: `gh pr review <số> --request-changes --body-file <file>`.
   BOARD chuyển `changes`. Tối đa 2 vòng; quá thì báo người dùng.
6. Không merge khi chưa có APPROVE hoặc khi test trên `main` còn đỏ. Không force push.

## Báo cáo cho người dùng

Sau mỗi đợt giao hoặc merge, trả lời ngắn: BOARD rút gọn, việc vừa merge, việc bị trả lại và lý do, việc đang chờ người làm, mốc hôm nay còn thiếu gì.

## Mốc khóa

- Chậm so với mốc thì đề xuất cắt theo `docs/plan.md` mục 10 (dòng "Luồng mới làm trễ P0"), không tự cắt.
- Từ 12:00 ngày 02/12: chỉ nhận thẻ sửa lỗi, không thêm tính năng.
- Sau khi nộp bản cuối: dừng giao việc. Thể lệ cấm sửa mã và sản phẩm đang chạy sau hạn nộp.
