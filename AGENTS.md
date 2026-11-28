# AGENTS.md — Hướng dẫn cho coding agent

> Đọc file này trước tiên. Mọi quyết định thiết kế đã chốt nằm trong `docs/`. Khi tài liệu và code mâu thuẫn, **tài liệu thắng** — sửa code, hoặc đề xuất sửa tài liệu trong cùng PR.

## Dự án là gì

**RefundGuard** (tên tạm) là web app thẩm định yêu cầu hoàn tiền/trả hàng bằng AI, làm lớp trung gian cho shop và sàn thương mại điện tử. Người mua (khách, không cần tài khoản) chụp bằng chứng theo **chuỗi nhịp thử thách ngẫu nhiên** ngay trong trình duyệt điện thoại. AI chỉ quan sát những điều kiểm chứng được, code tính điểm từ 6 tín hiệu, người bán ra quyết định cuối cùng.

Đồ án dự thi. Hạn nộp: **02/12/2026**. Ban giám khảo dùng thử qua một link public.

## Đọc theo thứ tự

| File | Nội dung | Khi nào đọc |
|---|---|---|
| `docs/00-overview-proposal.md` | Bài toán, giải pháp, phạm vi, quyết định đã chốt, thuật ngữ | Luôn đọc |
| `docs/01-product-spec.md` | Luồng người dùng, màn hình, luật nghiệp vụ, tiêu chí chấp nhận | Làm tính năng bất kỳ |
| `docs/02-architecture.md` | Thành phần, luồng dữ liệu, bảo mật, cấu hình | Làm backend/infra/tích hợp |
| `docs/03-data-model.md` | Bảng Postgres, enum, state machine, khóa Redis | Đụng tới DB |
| `docs/04-api-contracts.md` | API của BFF, API nội bộ của AI service, schema JSON dùng chung | Đụng tới API |
| `docs/05-ai-pipeline.md` | Bộ sinh thử thách, chấm nhịp, 6 tín hiệu, công thức điểm, LLM adapter, đánh giá | Làm `services/ai` |
| `docs/06-infra-deployment.md` | EC2, compose, Caddy, S3, CI/CD, biến môi trường, runbook | Làm infra/deploy |
| `docs/07-roadmap.md` | Kế hoạch theo ngày, mã việc A/B/C, cổng nghiệm thu, danh sách cắt giảm | Chọn việc tiếp theo |
| `docs/08-testing-demo.md` | Chiến lược test, kịch bản gian lận, bộ đánh giá, kịch bản demo | Viết test, chuẩn bị demo |

## Cấu trúc repo

```
/
├─ AGENTS.md
├─ docs/                      # tài liệu (file này trỏ tới)
├─ contracts/                 # JSON Schema dùng chung — NGUỒN SỰ THẬT của dữ liệu trao đổi
│  ├─ bff.openapi.yaml        # OpenAPI 3.1 của BFF (web ↔ BFF), $ref tới các schema dưới
│  ├─ common.schema.json      # enum + kiểu nhỏ dùng chung
│  ├─ challenge.schema.json
│  ├─ check-step.schema.json
│  ├─ verdict.schema.json
│  ├─ capture-meta.schema.json
│  ├─ examples/               # valid/ + invalid/: ví dụ dùng cho test hợp đồng
│  ├─ generated/              # SINH TỰ ĐỘNG: bundle.schema.json + index.ts (type TS) + bff.ts (type OpenAPI)
│  └─ scripts/                # bundle.ts, gen.ts (`pnpm contracts:gen`)
├─ apps/
│  ├─ web/                    # React + Vite + TS (B)
│  └─ bff/                    # NestJS: entry `main.ts` (API) và `worker.ts` (BullMQ) (C)
├─ services/
│  └─ ai/                     # Python + FastAPI (A)
├─ infra/
│  ├─ docker-compose.yml      # production
│  ├─ docker-compose.dev.yml  # local: postgres, redis, (tùy chọn) ai
│  ├─ caddy/                  # Dockerfile + Caddyfile (phục vụ SPA + reverse proxy)
│  └─ scripts/                # deploy.sh, backup.sh, seed
├─ eval/                      # bộ dữ liệu + script đánh giá AI (A6)
└─ .github/workflows/         # CI/CD
```

Quản lý gói: **pnpm workspaces** cho `apps/*` và sinh type từ `contracts/`; **uv** cho `services/ai` và `eval/`.

## Quy tắc bất biến (không được vi phạm)

1. **Contracts là nguồn sự thật.** Dữ liệu qua lại giữa web ↔ BFF ↔ AI service phải khớp `contracts/*.schema.json` và `docs/04-api-contracts.md`. Đổi contract = sửa schema + tài liệu + sinh lại type (TS và Pydantic) + sửa cả hai phía **trong cùng một PR**.
2. **Không bao giờ hỏi mô hình "ảnh này có phải AI tạo / ảnh giả không".** Mô hình chỉ trả lời câu kiểm chứng được (đếm ngón tay, đọc mã, có cùng một vật không, vết lỗi ở đâu). Mô hình trả **quan sát**, không trả **điểm** hay **kết luận**.
3. **Điểm số và nhãn do code tính** trong `services/ai/app/scoring/`. Không để LLM sinh `score`, `label` hay `outcome`.
4. **Chỉ module `services/ai/app/llm/` được import SDK của OpenAI/Anthropic.** Tên model, hãng, API key chỉ đến từ biến môi trường. Không hardcode tên model ở đâu khác.
5. **AI service không giữ trạng thái và không ghi DB.** Chỉ BFF/worker ghi Postgres. AI service chỉ **đọc** S3.
6. **Thời hạn do server tính** bằng đồng hồ server (`issued_at`, `deadline_at`). Đồng hồ đếm ngược trên client chỉ để hiển thị.
7. **Luồng người mua không có chỗ chọn file từ thư viện.** Không dùng `<input type="file">` trong luồng người mua; chỉ `getUserMedia` + canvas. (Người bán thì được upload ảnh chuẩn bằng file.)
8. **AI chỉ gợi ý, người bán quyết định.** Chữ trên UI dùng "Gợi ý chấp nhận / Gợi ý xem kỹ / Gợi ý từ chối".
9. **Secret chỉ nằm trong `.env`** (không commit). Có file `.env.example` cho mỗi service.
10. **Ngôn ngữ:** chữ hiển thị cho người dùng là **tiếng Việt**; code, tên biến, tên trường API, commit, log là **tiếng Anh**.
11. **Không thêm tính năng ngoài phạm vi** (xem `docs/00` mục Phạm vi). MVP **không có OTP và không có danh sách đơn hàng** — đừng dựng module `orders` hay `otp`. Cần thêm → hỏi trước.

## Quy ước

- **Đặt tên trường:** API nội bộ của AI service và JSON Schema trong `contracts/` dùng `snake_case`. Object nào có JSON Schema trong `contracts/` (`Verdict` và mọi thứ lồng trong nó, `CaptureMeta` — trường multipart `meta`, `params` của nhịp) đi qua BFF **nguyên vẹn, giữ `snake_case`**, cả hai chiều; BFF không đổi tên trường của chúng. Chỉ các trường do BFF tự định nghĩa (xem `contracts/bff.openapi.yaml`) mới dùng `camelCase`. Giá trị enum luôn là `lower_snake_case` ở mọi nơi.
- **TypeScript:** `strict: true`, ESLint + Prettier. NestJS chia module theo miền: `auth`, `buyer`, `seller`, `catalog`, `requests`, `capture`, `analysis`, `notifications`, `storage`, `demo`. Prisma cho DB, migration bằng `prisma migrate`. Kiểm biến môi trường bằng `zod` lúc khởi động.
- **Python:** 3.12, FastAPI, Pydantic v2, `ruff` + `mypy` + `pytest`.
- **Web:** React Router, TanStack Query, Tailwind + shadcn/ui. Gọi API qua một client sinh từ type (`openapi-fetch` + `@refundguard/contracts/bff`; không gọi `fetch` rải rác).
- **Commit:** Conventional Commits (`feat(bff): ...`). Nhánh theo mã việc: `feat/B5-capture-screen`, `fix/C3-verdict-retry`.
- **Lỗi API:** luôn theo dạng `{ "error": { "code", "message", "details" } }` (xem `docs/04`).

## Lệnh thường dùng (dự kiến)

```bash
pnpm install
docker compose -f infra/docker-compose.dev.yml up -d        # postgres + redis
pnpm --filter bff prisma migrate dev && pnpm --filter bff seed
pnpm --filter bff dev            # API ở :3000
pnpm --filter bff dev:worker     # BullMQ worker
pnpm --filter web dev            # Vite ở :5173, proxy /api -> :3000
cd services/ai && uv run fastapi dev app/main.py --port 8000
pnpm contracts:gen               # sinh type TS + model Pydantic từ contracts/
pnpm contracts:check             # sinh lại và báo lỗi nếu file sinh ra chưa được commit (chạy trong CI)
pnpm test && (cd services/ai && uv run pytest)
```

Camera trên điện thoại chỉ chạy qua HTTPS. Để test trên điện thoại thật khi dev, dùng môi trường staging trên EC2 hoặc một tunnel HTTPS.

## Ai sở hữu phần nào

| Người | Phạm vi | Thư mục |
|---|---|---|
| A | Lõi AI: thử thách, chấm nhịp, kết luận, công thức điểm, đánh giá | `services/ai/`, `eval/`, `contracts/` (đồng sở hữu) |
| B | Web app | `apps/web/` |
| C | BFF, worker, DB, hạ tầng, deploy | `apps/bff/`, `infra/`, `.github/` |

## Định nghĩa "xong" cho một việc

- Đạt cổng nghiệm thu của việc đó trong `docs/07-roadmap.md`.
- Có test cho logic mới (unit; e2e nếu là luồng chính).
- Không vi phạm quy tắc bất biến; lint/typecheck sạch.
- Đã chạy trên môi trường deploy (link public) nếu việc chạm tới luồng người dùng.
- Tài liệu liên quan đã cập nhật nếu hành vi khác với mô tả.
