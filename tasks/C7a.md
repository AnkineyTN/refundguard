# C7a · Bản nháp README gốc và hướng dẫn 1 trang

- **Agent:** sonnet-dev
- **Làn:** Chung (chỉ tài liệu)
- **Phụ thuộc:** không (làm trên `main` hiện tại)
- **Ước lượng:** 2–3 giờ

## Mục tiêu

Repo chưa có `README.md` ở thư mục gốc, mà bài nộp cần "Mã nguồn (.zip) và README" (`docs/plan.md` mục 9). Thẻ này viết **bản nháp** để Thái sửa rồi nộp. Kèm bản nháp nội dung của "Hướng dẫn sử dụng 1 trang" để Thái dàn thành PDF.

## Đọc trước

- `docs/plan.md`:
  - mục 1–3 (vấn đề, giải pháp, luồng dùng);
  - mục 9 "Checklist bài nộp": README phải có cách chạy, công nghệ, tài sản có sẵn, thư viện mã nguồn mở kèm giấy phép, công cụ AI đã dùng, nguồn và căn cứ sử dụng dữ liệu;
  - việc C7 ở mục 7: "làm theo README, một máy chưa cài gì chạy được mã nguồn";
  - mục 11 "Nguồn".
- `AGENTS.md`: "Cấu trúc repo", "Quy ước", "Lệnh thường dùng".
- `docs/contracts/infra.md` mục 1–3, `infra/README.md` (deploy bằng workflow, tham số), `eval/README.md`.
- `docs/10-web-guide.md` mục 1–3 (luồng người bán, người mua), `apps/web/README.md` nếu có (chế độ mock).
- `tasks/BOARD.md`, phần "Phạm vi và thứ tự" (P0, P1, P2 đã có gì).
- `package.json`, `apps/web/package.json`, `contracts/package.json`, `services/*/pyproject.toml` (thư viện).

## Được sửa (chỉ những đường dẫn này)

- `README.md` (mới)
- `docs/licenses.md` (mới, nếu bảng thư viện quá dài để nằm trong README)
- `docs/18-huong-dan-1-trang.md` (mới)
- `tasks/C7a.report.md`

## Nội dung `README.md`

Viết tiếng Việt, câu ngắn, giọng như `docs/plan.md`. Tên lệnh, tên file, tên biến giữ nguyên tiếng Anh. Các mục, theo thứ tự:

1. **Thật Không? là gì:** 3–5 câu.
   - Vấn đề: ảnh do AI tạo dùng để đòi hoàn tiền; người bán nhỏ không có đội tra soát.
   - Giải pháp: người mua chứng minh hàng hỏng bằng phiên chụp thử thách trực tiếp; AI chọn thử thách và thẩm định; người bán quyết định.
   - Link sản phẩm: `https://d3bed9ugxzwag2.cloudfront.net`.
2. **Tính năng:** gạch đầu dòng theo P0, P1, P2 **đã có trên `main`**:
   - nhiều sản phẩm mỗi đơn, phiên chụp 3–15 nhịp, chuyển thiết bị bằng QR;
   - hộp yêu cầu xếp theo rủi ro, kết luận 6 tín hiệu;
   - nhịp bổ sung;
   - trợ lý hỏi đáp của người bán (endpoint 32);
   - email quyết định gửi người mua;
   - MCP server (`services/mcp`);
   - WebMCP: ghi là đang làm ở phía web nếu `apps/web` chưa có;
   - giới hạn tần suất và trần chi phí.

   Không liệt kê tính năng chưa có.
3. **Kiến trúc:** một sơ đồ Mermaid (GitHub vẽ được):
   - CloudFront → S3 (web) và API Gateway → `ApiFunction`;
   - `PipelineFunction`, `AiFunction` (Anthropic API), DynamoDB, S3 media, SSM;
   - kèm 4–6 câu về vai trò của AI: mô hình nào làm gì (`classify`, `check_beat`, `assess`, `assistant`), hạng `fast`/`strong`, điểm do code tính chứ không do mô hình.

   Lấy đúng từ `docs/contracts/ai.md`, `infra.md`.
4. **Công nghệ:** bảng ngắn: web, API, AI, hạ tầng, CI.
5. **Cấu trúc repo:** rút gọn từ `AGENTS.md`.
6. **Chạy trên máy (máy chưa cài gì).** Các bước cài: Node (theo `.nvmrc`), pnpm, Python 3.12, uv. Rồi:
   - `pnpm install`;
   - web ở chế độ mock (MSW, không cần AWS hay khóa API);
   - test của `contracts`, `services/ai` (`LLM_PROVIDER=fake`), `services/api`, `services/mcp`.

   **Chạy thật từng lệnh trên máy này** và ghi lệnh nào đã chạy được vào báo cáo. Lệnh nào chưa chạy được (ví dụ cần Chromium cho e2e, hay chỉ chạy trên Linux) thì ghi rõ trong README là chỉ chạy trong CI. **Không cài Chromium.** Ghi chú Windows: `core.autocrlf`.
7. **Deploy lên AWS:** tóm tắt `infra/README.md`:
   - workflow `deploy` trên GitHub Actions;
   - các secret và tham số SSM cần tạo tay: chỉ **tên**, không có giá trị;
   - các input của workflow.

   Không chép số tài khoản AWS, không chép ARN thật.
8. **Đo và kiểm thử AI:** 3–4 câu trỏ tới `eval/README.md` (bộ kiểm thử 4 lớp, `export-eval`). Chưa có số đo thì ghi "Số đo: xem slide", không bịa số.
9. **Bảo mật và dữ liệu cá nhân:** gạch đầu dòng từ các quy tắc bất biến của `AGENTS.md` và hợp đồng:
   - không lưu ảnh quá hạn;
   - người mua xóa được khung hình;
   - log không có số điện thoại hay email;
   - email không có mã đơn;
   - trần chi phí ngày;
   - nghi giả luôn do người quyết định.

   Chỉ ghi điều đã có trong mã hoặc hợp đồng.
10. **Tài sản có sẵn, dữ liệu và căn cứ sử dụng:**
    - ảnh sản phẩm mẫu và ảnh trong bộ kiểm thử do nhóm tự chụp;
    - dữ liệu mẫu trong `infra/seed/`;
    - không dùng dữ liệu của bên thứ ba;
    - các nguồn bối cảnh ở `docs/plan.md` mục 11 chỉ để dẫn chứng.

    Điều gì chưa chắc (ví dụ nguồn ảnh trong `infra/seed/references/`) thì để `<!-- TODO Thái: ... -->`, không đoán.
11. **Công cụ AI đã dùng:**
    - khi chạy sản phẩm: Claude Haiku 5.5 và Sonnet 5.5 qua Anthropic API;
    - khi làm sản phẩm: Claude Code (Opus 5.5 điều phối, Sonnet 5.5 viết mã), Kiro;
    - công cụ tạo ảnh giả cho lớp C của bộ kiểm thử: để `<!-- TODO Thái: tên công cụ -->`.

    Tra `tasks/BOARD.md` để biết agent nào đã làm phần nào; tóm tắt 2–3 câu, không liệt kê từng thẻ.
12. **Thư viện mã nguồn mở và giấy phép:**
    - bảng các thư viện **trực tiếp** (dependencies, devDependencies, Python dependencies) với phiên bản và giấy phép;
    - lấy giấy phép từ metadata đã cài trên máy (`node_modules/<gói>/package.json`, `importlib.metadata` trong môi trường uv), **không đoán**;
    - không đọc được thì ghi "chưa rõ" và liệt kê vào báo cáo;
    - bảng dài thì đặt ở `docs/licenses.md` và README trỏ tới.
13. **Nhóm:** để `<!-- TODO Thái: tên thành viên, vai trò -->`.

## Nội dung `docs/18-huong-dan-1-trang.md`

Bản nháp chữ cho PDF 1 trang A4 (mục 9 của plan). Ngắn, đọc trong 1 phút:

- link HTTPS;
- tài khoản người bán dùng thử: để chỗ trống `<số điện thoại>`, `<mật khẩu>` cho Thái điền, **không** chép số hay mật khẩu nào từ repo hay workflow;
- 4 bước dùng thử:
  1. người bán đăng nhập, bấm "Tạo đơn dùng thử" để lấy mã đơn;
  2. mở link shop (hoặc quét QR) trên điện thoại, nhập mã đơn, chọn sản phẩm, viết lời khiếu nại;
  3. chụp theo từng nhịp;
  4. người bán xem kết luận và gửi quyết định;
- lưu ý "dùng điện thoại để chụp", và mỗi địa chỉ email nhận tối đa 5 email kết quả mỗi ngày.

Kiểm tên nút và tên trang bằng chữ đang có trong `apps/web/src` (chỉ đọc), để hướng dẫn khớp giao diện thật.

## Tiêu chí nghiệm thu

- [ ] README có đủ 13 mục trên; mục 6 chỉ ghi lệnh đã chạy được trên máy, hoặc ghi rõ "chỉ chạy trong CI".
- [ ] Không có khóa, mật khẩu, số điện thoại, số tài khoản AWS, ARN thật, hay email thật nào ngoài địa chỉ gửi thư đã có trong tài liệu. Kiểm bằng grep, ghi lệnh vào báo cáo.
- [ ] Mọi tính năng được nêu đều có trên `main`; mọi con số (giới hạn, hạn, trần chi phí) khớp hợp đồng.
- [ ] Giấy phép lấy từ metadata đã cài; danh sách "chưa rõ" (nếu có) nằm trong báo cáo.
- [ ] Link trong README mở được trên GitHub (đường dẫn tương đối đúng).
- [ ] UTF-8 không BOM, LF, không có chữ Việt hỏng dấu.

## Lệnh kiểm thử

```bash
pnpm install && pnpm --filter @refundguard/contracts test
pnpm --filter web test
cd services/ai && uv sync && LLM_PROVIDER=fake uv run pytest -q
cd services/mcp && uv sync && uv run pytest -q
# services/api: chạy một thư mục test nhỏ để chứng minh lệnh đúng (toàn bộ mất khoảng 15 phút)
cd services/api && uv sync && uv run pytest tests/test_config.py -q
```

## Cấm

- Sửa mã, `apps/web/`, `contracts/`, `docs/contracts/`, workflow.
- Ghi số đo, số người dùng hay kết quả chưa có.
- Gọi mô hình thật, gọi AWS.
- Cài Chromium hay trình duyệt Playwright.

## Commit

`docs: README and one-page guide drafts (C7a)`
