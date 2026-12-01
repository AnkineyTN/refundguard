# C2h · Báo cáo

## Đã làm gì

- (15) `decide`: món có `decision: request_more_evidence` được mở lại. API đọc đơn, lấy các món còn khóa của yêu cầu này, rồi ghi quyết định và `REMOVE active_requests.<item_id>` trong cùng một `TransactWriteItems`. Mọi món gộp vào **một** Update trên item `orders`, mỗi món có điều kiện `= :rid`.
- Món mà khóa không còn thuộc yêu cầu này thì bỏ qua, không lỗi. Điều kiện thất bại do đua thì đọc lại và thử lại (`_DECIDE_ROUNDS`), nên không bao giờ gỡ khóa của yêu cầu khác.
- Trạng thái yêu cầu không đổi (vẫn `ready` hoặc `needs_human`). Đổi quyết định sau đó chỉ ghi quyết định, không khóa lại.
- Yêu cầu `awaiting_extra`: giao dịch lối (c) của A7a3 có thêm thao tác mở khóa, cùng một giao dịch (session, requests, orders).
- Nhật ký: dòng `decision_recorded` của món thực sự được mở có thêm câu "Món được mở lại để người mua gửi yêu cầu mới.".
- (16) `reopen`: đọc đơn, chỉ `REMOVE` các món còn trỏ vào yêu cầu này. Không món nào còn khóa thì chỉ chuyển `reopened`. Điều kiện đổi giữa chừng thì đọc lại và thử lại; yêu cầu đã `reopened` thì `409`.
- (12), (19), (20) không đổi mã.
- Hợp đồng: `api.md` (ghi chú 12, 15, 16, 19) và `data.md` (`active_requests`). Không đổi schema.

## File đã sửa

- `services/api/app/inbox.py`
- `services/api/tests/capture/test_decision_opens_item.py` (mới)
- `services/api/tests/extra_beat/test_extra_seller.py`
- `services/api/tests/inbox/test_reopen.py`
- `docs/contracts/api.md`
- `docs/contracts/data.md`
- `tasks/C2h.report.md`

## Lệnh kiểm thử đã chạy

- `uv run pytest -q`: `1 failed, 1603 passed, 2 skipped`. Test hỏng là `tests/eval_export/test_export_workflow.py::test_the_file_is_utf8_without_bom_and_lf`: file `.github/workflows/export-eval.yml` trong worktree có CRLF. File này không thuộc thẻ và không bị thẻ sửa.
- `uv run pytest -q tests/inbox tests/extra_beat tests/capture/test_decision_opens_item.py`: xanh.
- `uv run ruff check .`: `All checks passed!`
- `uv run ruff format --check .`: `145 files already formatted`
- `uv run mypy app tests`: `Success: no issues found in 144 source files`

## Tiêu chí nghiệm thu

- [x] 1 món, `request_more_evidence`: khóa gỡ, yêu cầu vẫn `ready`, (19) `has_active_request: false`, (20) gửi được và giữ khóa mới.
- [x] 2 món, `refund` cho A và `request_more_evidence` cho B: chỉ B mở; (20) cho A trả `409 request_exists`.
- [x] Quyết định lại B sang `refund` sau khi B có yêu cầu mới: chỉ ghi quyết định, khóa của yêu cầu mới giữ nguyên.
- [x] (16) sau khi B thuộc yêu cầu mới: yêu cầu cũ `reopened`, khóa A gỡ, khóa B của yêu cầu mới giữ, không `409`.
- [x] `awaiting_extra` nhận `request_more_evidence`: giai đoạn chụp thêm kết thúc và món được mở, trong một giao dịch (test đếm 3 thao tác trong một lần gọi).
- [x] Đua: hai quyết định cùng lúc (mở một lần, hai bên `200`); quyết định cùng lúc với (16) (không `500`, trạng thái cuối nhất quán); quyết định đọc khóa cũ trong khi yêu cầu mới đã giữ khóa (giao dịch bị hủy, đọc lại, khóa mới giữ nguyên). Dùng `SerialTransactions` như Q01.
- [x] Nhật ký có câu mở lại, đúng món.
- [x] Test có sẵn của (15), (16) xanh, trừ một assert đã sửa (xem dưới).
- [x] pytest, ruff, mypy sạch cho phần của thẻ (một test ngoài thẻ hỏng vì CRLF, xem trên).
- [x] File đã sửa là UTF-8 không BOM, LF.

## Assert cũ đã sửa

`tests/inbox/test_reopen.py`: `test_a_lock_that_now_belongs_to_another_request_cancels_the_whole_reopen` đòi `409` khi một món đã bị yêu cầu khác giữ. Điều đó mâu thuẫn trực tiếp với quyết định mới (món đã mở bởi (15) có thể bị yêu cầu mới giữ, và (16) phải bỏ qua, không `409`). Đổi tên thành `..._is_left_alone_and_the_rest_is_freed` và assert: `200`, yêu cầu `reopened`, khóa của yêu cầu khác giữ nguyên, món còn lại được gỡ.

## Cần điều phối quyết định

- Không có. Lưu ý: `export-eval.yml` có CRLF trong worktree này (test `eval_export` đỏ), nên kiểm lại trên `main`.

## Vòng 2

Đã sửa:
- `app/inbox.py`: dòng nhật ký của `reopen` đếm `len(freed)` (số món thực sự được gỡ khóa), không đếm `len(item_ids)`.
- `tests/extra_beat/helpers.py`: barrier của `SerialTransactions` chỉ chặn lần ghi đầu của mỗi luồng (lần thử lại sau khi giao dịch bị hủy không còn đối thủ để chờ). Thêm `delay_here(seconds)` để một luồng ngủ sau barrier, test chọn được luồng nào giữ khóa trước.
- `tests/capture/test_decision_opens_item.py`: `test_a_decision_and_a_reopen_at_once_end_in_one_consistent_state` tham số hóa cả hai thứ tự. Quyết định trước: `200` và `200`. Mở lại trước: quyết định `409 invalid_state`, mở lại `200`. Cả hai: yêu cầu `reopened`, không còn khóa.

Kết quả:
- `uv run pytest -q tests/capture/test_decision_opens_item.py tests/inbox tests/extra_beat`: 168 passed. Các test đua của A7a3 trong `tests/extra_beat` vẫn xanh.
- Test đua chạy 10 lần liền (`-k "reopen_at_once or at_once"`): 10/10 xanh (3 passed mỗi lần).
- `ruff check .`, `ruff format --check .`, `mypy app tests`: sạch. `tests/extra_beat/helpers.py` đã đổi về LF.
- Không chạy toàn bộ `pytest` (khoảng 20 phút; CI chạy).

Vì sao test đua giữa quyết định và (20) giả lập bằng cách thay `_still_locked`: (20) trả `409` ngay ở bước đọc, trước khi tới `transact_write_items`, nên không thể chạy hai luồng thật qua barrier.

Ghi chú của điều phối: đoạn "Vòng 2" do Kiro ghi bị hỏng dấu tiếng Việt (ghi qua PowerShell); điều phối viết lại nguyên nội dung. Mã không bị ảnh hưởng.
