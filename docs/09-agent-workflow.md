# 09 — Làm việc với nhiều coding agent

Cập nhật: 28/11/2026. Áp dụng cho Claude Code, Kiro, Copilot CLI, Codex và mọi agent khác làm việc trong repo. Đọc sau `AGENTS.md`.

## Vai trò

| Vai | Ai | Làm gì |
|---|---|---|
| Điều phối | Phiên Claude Code (Opus 5.5) trên máy Thái | Cắt thẻ việc từ `docs/plan.md` mục 7, giao việc, chạy cổng review, merge. Không tự viết tính năng, trừ thẻ T00 |
| Worker | `sonnet-dev` (Claude Code Sonnet 5.5, worktree riêng), Kiro CLI, Copilot/Codex | Làm đúng một thẻ việc, trong phạm vi file của thẻ |
| Reviewer | Subagent `reviewer` (Opus 5.5, chỉ đọc) | Kiểm tra độc lập trước khi merge |
| Người phụ trách B | Người | Làm `apps/web/` bằng công cụ của mình, mở PR. PR đi qua cùng cổng review |

## Thẻ việc

- Mỗi việc là một file `tasks/<MÃ>.md` theo `tasks/_TEMPLATE.md`. Mã lấy từ `docs/plan.md` mục 7; việc lớn được tách nhỏ, ví dụ `C2a`, `C2b`.
- Chỉ sửa các đường dẫn trong mục "Được sửa" của thẻ, cộng file báo cáo `tasks/<MÃ>.report.md`.
- Không sửa nếu thẻ không ghi rõ: `contracts/**`, `docs/**`, `AGENTS.md`, `tasks/BOARD.md`, `.claude/`, `.kiro/`, `scripts/`, `.github/`.
  Đổi contract phải sửa schema, tài liệu và cả hai phía trong cùng một thay đổi (quy tắc 1 của `AGENTS.md`), nên chỉ thẻ do điều phối giao riêng mới được làm.
- Cần sửa ngoài phạm vi, hoặc thấy contract hay tài liệu sai: dừng lại và ghi vào mục "Cần điều phối quyết định" của báo cáo.

## Nhánh và commit

- Nhánh `feat/<MÃ>-<agent>`, ví dụ `feat/A2-sonnet`, `feat/C1b-kiro`.
- Conventional Commits, ghi mã việc ở cuối: `feat(ai): challenge generator (A2)`.
- Không push, không merge, không rebase `main`. Điều phối làm các việc đó.

## Test

- Mọi test chạy offline:
  - `services/ai`: `LLM_PROVIDER=fake`. `FakeLLMClient` trả fixture và giả lập JSON sai, timeout, 429.
  - `services/api`: DynamoDB và S3 dùng `moto`; hàm AI dùng `AI_RUNTIME=fake`, trả nội dung từ `contracts/examples/valid/`.
  - `apps/web`: gọi API qua mock sinh từ ví dụ trong `contracts/`.
- Không test nào gọi API Anthropic thật hay tài nguyên AWS thật.
- Đo bằng mô hình thật (A1, A3, A6) do người chạy, bằng khóa riêng cho việc thử, vì mọi lời gọi đều trừ vào 17 USD ngân sách.

## Bí mật và môi trường thật

- Không đọc, in, ghi log hay commit file `.env`.
- Không `export` biến từ `.env` ra shell đang chạy Claude Code. Khóa Anthropic dùng tên `TK_ANTHROPIC_API_KEY` (quy tắc 10 của `AGENTS.md`).
- Không chạy lệnh đụng tới tài nguyên AWS thật: `aws`, `sam deploy`, `cdk deploy`, `agentcore deploy`, `terraform apply`. Người deploy.

## Báo cáo `tasks/<MÃ>.report.md`

- Đã làm gì (tối đa 10 dòng)
- File đã sửa
- Lệnh kiểm thử đã chạy và kết quả (dán dòng tóm tắt)
- Tiêu chí nghiệm thu: đạt hoặc chưa đạt, từng ý
- Cần điều phối quyết định (nếu có)

## Cổng review trước khi merge

1. **Phạm vi:** file thay đổi nằm trong mục "Được sửa" của thẻ.
2. **Bí mật:** diff không chứa key, mật khẩu hay file `.env`.
3. **Chất lượng:** lint, typecheck, test của phần bị đụng đều sạch. Nếu đụng `contracts/` thì chạy thêm `pnpm contracts:check`.
4. **Nghiệm thu:** đạt tiêu chí của việc đó trong `docs/plan.md` mục 7, hoặc báo rõ ý nào chưa đạt.
5. **Quy tắc bất biến:** không vi phạm điều nào trong 13 quy tắc của `AGENTS.md`.
6. **Hợp đồng:** request, response và bảng dữ liệu khớp `docs/contracts/` và `contracts/`.

Không merge khi chưa có APPROVE của reviewer, hoặc khi test trên `main` còn đỏ.

## Làn chạy song song

| Làn | Thư mục | Quy tắc |
|---|---|---|
| AI | `services/ai/`, `eval/` | Chạy song song với các làn khác |
| API | `services/api/` | Mỗi lúc một thẻ, vì các thẻ dùng chung thiết kế bảng DynamoDB và handler |
| Hạ tầng | `infra/`, `.github/` | Worker viết file hạ tầng dạng mã; người tạo tài khoản, ngân sách và deploy |
| Web | `apps/web/` | Người phụ trách B |

Trên một laptop 8 GB RAM, tối đa 3 việc chạy cùng lúc.
