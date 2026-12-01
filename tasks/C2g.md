# C2g · Link shop trong tin soạn sẵn "Yêu cầu thêm bằng chứng"

- **Agent:** kiro
- **Làn:** API (kèm một dòng hợp đồng)
- **Phụ thuộc:** không (làm trên `main` hiện tại)
- **Ước lượng:** 1–2 giờ

## Mục tiêu

Tin soạn sẵn "Yêu cầu thêm bằng chứng" hiện bảo người mua "Bạn mở lại link của shop và chụp thêm giúp shop nhé." nhưng không kèm link, và người mua thường không giữ link đó. Thái quyết định ngày 02/12: tin này phải kèm link trang shop, để người bán chép là gửi được ngay.

## Đọc trước

- `docs/contracts/api.md` mục 5: ghi chú "Trang kết luận (14)" và "Quyết định (15)" (tin soạn sẵn nằm ở `items[].verdict.reply_drafts`); ghi chú "Đăng ký" (`shop_url` = `{PUBLIC_BASE_URL}/s/{shop_id}`).
- `services/api/app/inbox.py` (`_detail_of` dựng `RequestDetail`), `services/api/app/config.py` (`public_base_url`).
- `services/ai/app/assess/replies.py` (câu mẫu, chỉ để đọc).

## Được sửa (chỉ những đường dẫn này)

- `services/api/app/replies.py` (mới)
- `services/api/app/inbox.py`: chỉ chỗ dựng `reply_drafts` trong `RequestDetail`
- `services/api/tests/**`
- `docs/contracts/api.md`: một câu trong ghi chú "Trang kết luận (14)"
- `tasks/C2g.report.md`

## Giao diện phải tuân theo

- **Hàm dùng chung** `app/replies.py`, ví dụ `drafts_for_seller(reply_drafts, shop_id) -> dict`:
  - trả bản sao của `reply_drafts`;
  - riêng `request_more_evidence` được nối thêm `" Link: {PUBLIC_BASE_URL}/s/{shop_id}"` (một dấu cách rồi "Link: ");
  - `refund` và `reject` giữ nguyên;
  - **không nối hai lần**: tin đã chứa đúng URL đó thì giữ nguyên;
  - `reply_drafts` là null (món nhóm c, món chưa có kết luận) thì trả null.
- **Áp dụng khi đọc, không ghi lại DynamoDB:**
  - (14) và (15) (cùng dựng qua `_detail_of`) trả tin đã nối link;
  - kết luận lưu trong `requests` giữ nguyên, nên hàng cũ và dữ liệu mẫu (C5) cũng có link khi đọc.
- **B6a3 dùng lại đúng hàm này** cho `drafts[].text_vi` của trợ lý (điều phối đã ghi vào thẻ B6a3). Không chép logic.
- **Link chỉ có `shop_id`**, không có mã đơn hay dữ liệu người mua (quy tắc 9). Mã đơn đã nằm sẵn trong câu chữ.
- **`api.md`**, ghi chú (14), thêm câu: "API nối link trang shop (`{PUBLIC_BASE_URL}/s/{shop_id}`) vào cuối tin `request_more_evidence` khi trả (14) và (15); kết luận lưu trong DynamoDB không đổi."

## Tiêu chí nghiệm thu

- [ ] (14) của yêu cầu có kết luận: `request_more_evidence` kết thúc bằng ` Link: {PUBLIC_BASE_URL}/s/{shop_id}` đúng shop; `refund`, `reject` không đổi.
- [ ] (15) trả cùng nội dung như (14).
- [ ] Món nhóm (c) và món chưa thẩm định: `verdict` vẫn null, không lỗi.
- [ ] Hàm không nối hai lần; `PUBLIC_BASE_URL` có dấu `/` cuối vẫn ra đúng một `/`.
- [ ] Hàng `requests` trong DynamoDB không đổi sau khi gọi (14).
- [ ] Test `services/mcp` hiện có vẫn xanh (MCP đọc qua API nên tự có link).
- [ ] `uv run pytest -q`, `ruff`, `mypy app tests` sạch ở `services/api`.
- [ ] Mọi file đã sửa là UTF-8 không BOM, LF, không có chữ Việt hỏng dấu.

## Lệnh kiểm thử

```bash
cd services/api && uv sync && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests
cd ../mcp && uv sync && uv run pytest -q
```

## Cấm

- Sửa `services/ai/` (câu mẫu giữ nguyên), `contracts/`, `apps/`.
- Ghi đè kết luận đã lưu.
- Viết file bằng PowerShell (`Set-Content`, `Out-File`, `>`): chỉ UTF-8 không BOM.
