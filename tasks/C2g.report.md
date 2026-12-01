# C2g · Báo cáo

## Đã làm gì

- Thêm `services/api/app/replies.py` với `drafts_for_seller(reply_drafts, shop_id)`: trả bản sao, nối ` Link: {PUBLIC_BASE_URL}/s/{shop_id}` vào `request_more_evidence`, giữ nguyên `refund` và `reject`, không nối hai lần, null thì trả null. Dùng lại `accounts.shop_url` nên dấu `/` cuối của `PUBLIC_BASE_URL` đã được bỏ sẵn.
- `inbox._detail_of` dựng verdict qua `_verdict_for_seller`, nên (14) và (15) đều trả tin đã nối link. Không ghi lại DynamoDB.
- `docs/contracts/api.md`: thêm một câu vào ghi chú "Trang kết luận (14)".
- Test mới `tests/inbox/test_reply_drafts.py` (hàm, dấu `/` cuối, không nối hai lần, (14) và (15), món nhóm c có verdict null, hàng `requests` không đổi).
- B6a3 gọi `app.replies.drafts_for_seller` cho `drafts[].text_vi`.

## File đã sửa

- `services/api/app/replies.py` (mới)
- `services/api/app/inbox.py`
- `services/api/tests/inbox/test_reply_drafts.py` (mới)
- `docs/contracts/api.md`
- `tasks/C2g.report.md`

## Lệnh kiểm thử

- `services/api`: `pytest -q`: 1571 passed, 2 skipped, 2 failed (xem dưới); `ruff check`: sạch; `ruff format --check`: 144 files already formatted; `mypy app tests`: no issues in 143 files.
- `services/mcp`: `pytest -q`: 18 passed.
- Hai test lỗi trong lần chạy đầy đủ: `test_the_file_is_utf8_without_bom_and_lf` (tests/eval_export) và một test của chính thẻ này, đã sửa rồi chạy lại `tests/inbox`: 79 passed. Test eval_export lỗi vì `.github/workflows/export-eval.yml` trong working tree là CRLF (`core.autocrlf=true` trên máy này; trong index là LF). Không liên quan thẻ này, không sửa file đó.

## Tiêu chí nghiệm thu

- [x] (14) có kết luận: `request_more_evidence` kết thúc bằng ` Link: {PUBLIC_BASE_URL}/s/{shop_id}`; `refund`, `reject` không đổi.
- [x] (15) trả cùng nội dung như (14).
- [x] Món nhóm (c) và món chưa thẩm định: `verdict` vẫn null, không lỗi.
- [x] Không nối hai lần; `PUBLIC_BASE_URL` có `/` cuối vẫn ra đúng một `/`.
- [x] Hàng `requests` không đổi sau (14) và (15).
- [x] Test `services/mcp` xanh.
- [x] `pytest`, `ruff`, `mypy` ở `services/api`: sạch, trừ test eval_export nêu trên.
- [x] File đã sửa là UTF-8 không BOM, LF.

## Cần điều phối quyết định

- Không có.
