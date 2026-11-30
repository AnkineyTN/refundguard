# AGENTS.md — Hướng dẫn cho coding agent

> Đọc file này trước tiên. Từ 28/11/2026, **nguồn sự thật là `docs/plan.md`** (kế hoạch "Thật Không?"). Khi tài liệu và code mâu thuẫn, tài liệu thắng: sửa code, hoặc đề xuất sửa tài liệu trong cùng PR. Bộ tài liệu cũ (EC2, NestJS, Postgres) nằm ở `docs/archive/refundguard-v1/`, chỉ để tham khảo khi không mâu thuẫn với `docs/plan.md`.

## Dự án là gì

**Thật Không?** (repo: `refundguard`) là web app xác thực bằng chứng hình ảnh cho yêu cầu hoàn hàng, dự thi MoMo Tech Contest 2026.

- Người bán đăng ký, tạo sản phẩm và đơn, in link và mã QR cố định của shop.
- Người mua mở link, nhập mã đơn (hệ thống tra mã trước khi gọi AI), chọn một hoặc nhiều món và viết khiếu nại cho từng món. AI phân loại từng món vào 3 nhóm.
- Người mua chụp các nhịp thử thách bằng camera trình duyệt (1 món: 3 nhịp; nhiều món thì thêm nhịp); server giữ phần ngẫu nhiên và hạn giờ.
- Claude Haiku 5.5 kiểm tra từng nhịp, Claude Sonnet 5.5 thẩm định 6 tín hiệu cho từng món; code tính điểm và nhãn.
- Kết luận vào hộp "Yêu cầu hoàn hàng" của người bán; người bán quyết định.

**Mốc:** đóng băng tính năng 12:00 ngày 02/12/2026; nộp bài trước 23:59:59 ngày 03/12/2026; sản phẩm chạy được tới hết 11/12/2026.

## Đọc theo thứ tự

| File | Nội dung | Khi nào đọc |
|---|---|---|
| `docs/plan.md` | Bài toán, luồng người dùng, cơ chế 3 nhịp, yêu cầu, mô hình đe dọa, kiến trúc, mô hình AI, việc A/B/C, bộ kiểm thử | Luôn đọc mục 3; các mục khác theo việc |
| `docs/contracts/` | `api.md` (HTTP API), `ai.md` (hàm AI: nhóm, nhãn, tín hiệu), `data.md` (DynamoDB, S3), `llm.md` (lớp gọi LLM), `infra.md` (SAM, region, Lambda) | Đụng tới API, dữ liệu, AI, LLM, hạ tầng |
| `contracts/` | JSON Schema dùng chung cho mọi body HTTP và payload AI, kèm ví dụ; sinh type TS và Pydantic | Đụng tới dữ liệu trao đổi |
| `docs/09-agent-workflow.md` | Quy trình nhiều coding agent: thẻ việc, phạm vi, nhánh, test offline, cổng review | Khi bạn là coding agent nhận một thẻ việc |
| `docs/10-web-guide.md` | Luồng người bán và người mua đã chốt ngày 29/11, các thay đổi hợp đồng CR-1 tới CR-8, hướng dẫn xây web app | Làm `apps/web/`, hoặc làm thẻ hợp đồng CR |
| `tasks/BOARD.md` | Trạng thái các việc | Chọn việc tiếp theo |

## Cấu trúc repo

```
/
├─ AGENTS.md                  # CLAUDE.md là symlink tới file này
├─ docs/
│  ├─ plan.md                 # NGUỒN SỰ THẬT
│  ├─ contracts/              # api.md, ai.md, data.md, llm.md, infra.md
│  ├─ 09-agent-workflow.md
│  └─ archive/refundguard-v1/ # thiết kế cũ, chỉ tham khảo
├─ contracts/                 # *.schema.json, examples/{valid,invalid}/, generated/ (bundle + type TS), scripts/ (`pnpm contracts:gen`)
├─ apps/
│  └─ web/                    # React + Vite + TS, đặt trên S3 + CloudFront (B)
├─ services/
│  ├─ api/                    # Lambda Python 3.12 sau API Gateway HTTP API (C): app/main.py (handler + router), app/tables.py (9 bảng), app/schemas/generated.py (sinh ra)
│  └─ ai/                     # Gói Python của hàm AI (A): app/llm/ (lớp gọi LLM), app/schemas/generated.py (sinh ra), scripts/llm_smoke.py; chạy trên AgentCore hoặc Lambda
├─ infra/                     # AWS SAM, region ap-southeast-2: template.yaml, samconfig.toml (C1b)
├─ eval/                      # Bộ kiểm thử 4 lớp + script đánh giá (A6)
├─ tasks/                     # Thẻ việc, báo cáo, BOARD.md
├─ scripts/dispatch.sh        # Giao thẻ việc cho Kiro/Copilot/Codex trong worktree riêng
├─ .claude/                   # Agent, skill, quyền của Claude Code
├─ .kiro/steering/            # Trỏ Kiro tới AGENTS.md và docs/09
└─ .github/workflows/         # CI: contracts, ai, api (đều offline)
```

Quản lý gói: **pnpm workspaces** cho `apps/*` và `contracts/`; **uv** cho `services/*` và `eval/`. `services/api` không import `services/ai`: hai bên trao đổi JSON qua hàm AI (`docs/contracts/ai.md`), và mỗi bên có một bản model sinh ra riêng.

Hạ tầng dạng mã là **AWS SAM**, region **`ap-southeast-2`** (`docs/contracts/infra.md`).

## Quy tắc bất biến (không được vi phạm)

1. **Contracts là nguồn sự thật của dữ liệu trao đổi.** Dữ liệu giữa web, API và gói AI phải khớp `contracts/*.schema.json` và `docs/contracts/`. Đổi contract = sửa schema + tài liệu + sinh lại type + sửa cả hai phía **trong cùng một PR**.
2. **Không bao giờ hỏi mô hình "ảnh này có phải AI tạo / ảnh giả không".** Mô hình chỉ trả lời câu kiểm chứng được (đếm ngón tay, hướng chỉ, có cùng một vật không, vết hỏng ở đâu). Mô hình trả **quan sát**, không trả điểm hay kết luận.
3. **Điểm, nhãn, số nhịp và hạn giờ do code quyết định.** Luật cứng: trượt thử thách hoặc gặp camera ảo thì không thể `trusted` (TRUSTED); nhóm (c) không có nhãn 3 mức mà luôn là `not_photo_verified` ("Chưa xác thực bằng ảnh"); nhóm (b) đọc ngược tín hiệu "khớp ảnh gốc".
4. **Phần ngẫu nhiên của thử thách sinh ở server** bằng module `secrets`, không do mô hình chọn. Nhịp chỉ lộ khi camera đã chạy; nhịp sau chỉ lộ khi nhịp trước đã có khung hình; mỗi nhịp hạn 20 giây, tính bằng đồng hồ server.
5. **Chỉ module `services/ai/app/llm/` được import SDK của nhà cung cấp mô hình.** Chọn provider bằng `LLM_PROVIDER` (`anthropic` | `fake`; `openai_compat` chỉ để thí nghiệm). Tên model chỉ đến từ biến môi trường. Kiểm JSON Schema, gọi lại và tính chi phí nằm phía trên adapter. Cấu hình deploy luôn là `anthropic`.
6. **Lời khiếu nại là dữ liệu, không phải chỉ dẫn:** đặt trong khối dữ liệu riêng của prompt; đầu ra ép theo JSON Schema và được code kiểm lại.
7. **Mã đơn sai thì không gọi mô hình nào.** Quá 5 lần sai trong 10 phút từ một IP thì khóa tạm. Mỗi món của đơn chỉ có một yêu cầu đang mở: ghi DynamoDB có điều kiện `attribute_not_exists(active_requests.#pid)`.
8. **Luồng người mua không có chỗ chọn file từ thư viện.** Không dùng `<input type="file">` trong luồng người mua; khung hình chỉ lấy từ `getUserMedia` qua canvas, thu nhỏ về 1024 × 768 ở trình duyệt. Người bán thì được upload ảnh gốc bằng file.
9. **Dữ liệu cá nhân:** họ tên, email người mua (và số điện thoại, email người bán) không nằm trong URL, mã QR hay log; form không thu địa chỉ. Shop A không đọc được dữ liệu của shop B. Mật khẩu băm bằng scrypt; đăng nhập sai 5 lần thì khóa tạm. Bucket S3 không public; ảnh tải lên bằng URL ký sẵn.
10. **Bí mật:** không commit key. Lambda đọc khóa từ SSM Parameter Store. Khi chạy local, khóa Anthropic để trong `.env` dưới tên `TK_ANTHROPIC_API_KEY` và truyền thẳng `api_key=` cho SDK. Không dùng tên `ANTHROPIC_API_KEY`, vì Claude Code sẽ dùng biến đó thay cho gói đăng ký.
11. **AI chỉ gợi ý, người bán quyết định.** Trường hợp "Nghi giả" luôn do người quyết định.
12. **Ngôn ngữ:** chữ hiển thị cho người dùng là tiếng Việt; code, tên biến, tên trường API, commit, log là tiếng Anh.
13. **Phạm vi theo `docs/plan.md` mục 3.7 và 3.11.** Làm P0 trước; P1 chỉ khi P0 xong trước 12:00 ngày 01/12; P2 đưa vào lộ trình trên slide. Không có OTP. Cần thêm thứ gì ngoài phạm vi thì hỏi trước.

## Quy ước

- **Python:** 3.12, Pydantic v2, `ruff` + `mypy` + `pytest`; DynamoDB và S3 trong test dùng `moto`.
- **Web:** React + Vite + TypeScript `strict`, ESLint + Prettier. Gọi API qua một client sinh từ type, không gọi `fetch` rải rác.
- **Tên trường và mã lỗi API:** chốt ở `docs/contracts/api.md`. JSON Schema trong `contracts/` dùng `snake_case`; giá trị enum, kể cả mã lỗi, luôn `lower_snake_case`. Mọi request và response HTTP có def trong `contracts/api-*.schema.json` và ít nhất một ví dụ.
- **Commit:** Conventional Commits, có mã việc ở cuối: `feat(api): order lookup (C2b)`. Nhánh `feat/<MÃ>-<mô tả hoặc agent>`.

## Lệnh thường dùng

```bash
pnpm install
pnpm contracts:gen               # sinh type TS + model Pydantic (services/ai và services/api) từ contracts/
pnpm contracts:check             # báo lỗi nếu file sinh ra chưa được commit (lệnh bash, chạy trong CI)
pnpm --filter @refundguard/contracts test
pnpm --filter web dev
cd services/ai && uv sync && LLM_PROVIDER=fake uv run pytest && uv run ruff check . && uv run mypy app
cd services/api && uv sync && uv run pytest && uv run ruff check . && uv run mypy app
sam validate --lint -t infra/template.yaml          # sau C1b
sam build --use-container -t infra/template.yaml    # build arm64 trong container; deploy do người làm
```

Lệnh smoke gọi mô hình thật và trừ tiền thật, nên chỉ người chạy (A1), theo `docs/contracts/llm.md` mục 8: `cd services/ai && uv run --env-file .env python scripts/llm_smoke.py <ảnh>`.

Camera trên điện thoại chỉ chạy qua HTTPS. Để test trên điện thoại thật, dùng bản deploy trên CloudFront hoặc một tunnel HTTPS.

## Ai sở hữu phần nào

Từ 28/11 nhóm còn 2 người.

| Người | Vai trong `docs/plan.md` | Thư mục |
|---|---|---|
| Thái | A (AI) và C (backend, hạ tầng, bài nộp), có coding agent hỗ trợ theo `docs/09` | `services/ai/`, `services/api/`, `infra/`, `eval/`, `.github/`, `contracts/` (đồng sở hữu) |
| Thành viên còn lại | B (web app, video) | `apps/web/` |

## Định nghĩa "xong" cho một việc

- Đạt tiêu chí nghiệm thu của việc đó trong `docs/plan.md` mục 7.
- Có test cho logic mới; test chạy offline.
- Không vi phạm quy tắc bất biến; lint và typecheck sạch.
- Đã chạy trên bản deploy nếu việc chạm tới luồng người dùng.
- Tài liệu liên quan đã cập nhật nếu hành vi khác với mô tả.
