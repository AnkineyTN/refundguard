# C7a · Báo cáo

## Đã làm gì

- Viết `README.md` gốc đủ 13 mục theo thẻ: giới thiệu, tính năng (chỉ cái đã có trên `main`), kiến trúc (sơ đồ Mermaid và vai trò của AI), công nghệ, cấu trúc repo, chạy trên máy, deploy, đo và kiểm thử, bảo mật, dữ liệu, công cụ AI, thư viện, nhóm.
- Mục 6 chỉ ghi lệnh đã chạy thật trên máy này, có bảng kết quả; lệnh chỉ chạy trong CI ghi rõ là chỉ chạy trong CI. Có ghi chú Windows về `core.autocrlf`.
- Viết `docs/licenses.md`: bảng thư viện trực tiếp (Node và 3 gói Python) với phiên bản đã cài và giấy phép đọc từ metadata. README mục 12 chỉ có bảng tóm tắt các thư viện chạy trong sản phẩm và trỏ tới file này.
- Viết `docs/18-huong-dan-1-trang.md`: bản nháp chữ cho PDF 1 trang, 4 bước dùng thử, tên nút và tên trang khớp chữ trong `apps/web/src`. Số điện thoại, mật khẩu, link shop để chỗ trống.
- Mọi chỗ chưa chắc để `<!-- TODO Thái: ... -->`: ảnh gốc ở `infra/seed/references/` (trong repo mới có README), nguồn ảnh giả lớp B, công cụ tạo ảnh giả, công cụ của bạn làm web, tên thành viên.

## File đã sửa

- `README.md` (mới)
- `docs/licenses.md` (mới)
- `docs/18-huong-dan-1-trang.md` (mới)
- `tasks/C7a.report.md`

## Lệnh kiểm thử đã chạy và kết quả

Máy: Windows 11, Node 26.13.1, pnpm 11.21.0, uv 0.13.10, `core.autocrlf=true`.

- `pnpm install`: chạy được.
- `pnpm --filter @refundguard/contracts test`: 228 passed.
- `pnpm --filter web test`: 242 passed (39 file).
- `pnpm --filter web lint`, `pnpm --filter web typecheck`: sạch.
- `pnpm --filter web build:mock` rồi `pnpm --filter web check:bundle`: chạy được, `ok: file input only in ProductsPage`.
- `pnpm --filter web dev --port 5199`: server lên, `/` và `/mockServiceWorker.js` trả 200 (đã tắt server sau khi kiểm).
- `cd services/ai && uv sync && LLM_PROVIDER=fake uv run pytest -q`: 1490 passed. `uv run ruff check .` sạch, `uv run mypy app` sạch.
- `cd services/mcp && uv sync && uv run pytest -q`: 18 passed.
- `cd services/api && uv sync && uv run pytest tests/test_config.py -q`: 25 passed. Không chạy toàn bộ (khoảng 15 phút), theo thẻ.
- `cd services/api && uv run pytest -q ../../infra/tests`: 44 passed, 1 failed (`test_policy_file_is_clean_json`, do CRLF của `core.autocrlf=true`). Đây là lý do README dặn đặt `core.autocrlf input` trước khi clone.
- `pnpm contracts:check`: báo "stale" trên máy này. Sinh lại file thì `git diff` rỗng, chỉ khác CRLF/LF; đã `git checkout -- contracts/generated`. README ghi lệnh này chạy trong CI.
- Không chạy: `pnpm --filter web e2e` (cần Chromium, theo thẻ cấm cài), `sam build`, `sam deploy`.
- `uv sync --group agentcore` trong `services/ai` chỉ để đọc giấy phép của `bedrock-agentcore`; không đổi file nào trong repo.

Kiểm bí mật và dữ liệu cá nhân (không có kết quả ngoài tên tham số SSM, tên secret và tên biến):

```bash
grep -nE '[0-9]{12}|arn:aws|AKIA|sk-ant|0[0-9]{9}|[A-Za-z0-9._-]+@[A-Za-z0-9.-]+\.[a-z]{2,}' README.md docs/licenses.md docs/18-huong-dan-1-trang.md tasks/C7a.report.md
grep -nEi 'password|mật khẩu' README.md docs/18-huong-dan-1-trang.md
```

Kiểm UTF-8 không BOM, LF, không ký tự thay thế, không `?` chen giữa chữ: script Python đọc từng file ở dạng byte (`README.md`, `docs/licenses.md`, `docs/18-huong-dan-1-trang.md`, `tasks/C7a.report.md`): không BOM, không CR, không ký tự thay thế U+FFFD. Kiểm đường dẫn tương đối trong README bằng script Python: mọi đường dẫn tồn tại.

## Tiêu chí nghiệm thu

- [x] README có đủ 13 mục; mục 6 chỉ ghi lệnh đã chạy được hoặc ghi rõ "chỉ chạy trong CI".
- [x] Không có khóa, mật khẩu, số điện thoại, số tài khoản AWS, ARN thật hay email thật (lệnh grep ở trên). README chỉ có tên tham số SSM, tên secret và tên biến.
- [x] Mọi tính năng nêu đều có trên `main`; con số khớp hợp đồng: trần chi phí 0,9 và 1,2 USD, 20 yêu cầu mỗi IP, 40 phiên mỗi shop, 30 câu trợ lý, 50 và 5 email, khóa tra mã 5 lần trong 10 phút, khóa đăng nhập 5 lần và 15 phút, phiên 30 phút, nhịp bổ sung 10 phút, ảnh 7 ngày. WebMCP ghi là đang làm vì `apps/web/src` chưa có mã đăng ký tool.
- [x] Giấy phép lấy từ metadata đã cài. Danh sách "chưa rõ": không có gói trực tiếp nào.
- [x] Đường dẫn tương đối trong README đúng. Chưa mở thử trên GitHub; sơ đồ Mermaid chưa render thử.
- [x] UTF-8 không BOM, LF, không hỏng dấu (kiểm ở trên). Git for Windows sẽ báo "LF will be replaced by CRLF" khi `git add`; blob lưu LF.

## Cần điều phối quyết định

1. **Lộ thông tin ở trang `/demo` của bản thật.** `apps/web/src/features/common/DemoPage.tsx` in cứng số điện thoại và mật khẩu của tài khoản mock trên nút "Đăng nhập người bán", và mã đơn mock (`DH-7K2Q9M`, ...). `HomePage.tsx` trỏ nút "Tôi là người mua (shop dùng thử)" tới shop cố định `/s/k7m4q2xa`. Hai chỗ này hiện trên cả bản build thật (`/demo` không bị ẩn khi có API thật). Với bản thật, các giá trị này không dùng được, làm giám khảo bối rối khi thử bằng tài khoản thật. Thẻ cấm sửa `apps/web`; đề xuất bạn làm web ẩn khối này khi build thật hoặc thay bằng link shop và tài khoản thử thật, hoặc Thái quyết định. Hướng dẫn 1 trang không dựa vào trang `/demo`.
2. **Tài khoản tự đăng ký không có sản phẩm mẫu.** Endpoint 11 trả `product_not_found` nếu shop chưa có sản phẩm mẫu, nên "Tạo đơn dùng thử" chỉ dùng được với tài khoản do workflow `seed` nạp. Hướng dẫn 1 trang vì vậy dùng tài khoản dùng thử; Thái cần chạy `seed` trước khi nộp.
3. **Ảnh gốc của sản phẩm mẫu** (`infra/seed/references/`) chưa có trong repo, nên `seed` sẽ dừng. Đã để TODO ở README mục 10. Đây là việc còn mở của C5.
4. **`core.autocrlf`.** Test `infra/tests::test_policy_file_is_clean_json` và (theo báo cáo E3) `eval_export::test_the_file_is_utf8_without_bom_and_lf` đỏ trên Windows có `core.autocrlf=true`. Cân nhắc thêm `.gitattributes` (`* text=auto eol=lf`) ở thẻ riêng; thẻ này không được sửa file ngoài danh sách.
5. **Python 3.12 tự tải.** Trên máy này 3.12 đã có sẵn trong thư mục của uv, nên chưa thử được cảnh "máy chưa có Python 3.12". README ghi theo hành vi chuẩn của uv (đọc `.python-version` và `requires-python`); nếu muốn chắc, thử trên một máy sạch hoặc máy ảo.
