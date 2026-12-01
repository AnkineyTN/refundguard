# C2h · "Yêu cầu thêm bằng chứng" tự mở lại món cho người mua gửi lại

- **Agent:** kiro
- **Làn:** API (kèm hợp đồng `api.md`, `data.md`)
- **Phụ thuộc:** C2g (cùng sửa `services/api/app/inbox.py`; giao sau khi C2g merge)
- **Ước lượng:** nửa ngày

## Mục tiêu

Hiện người bán chọn "Yêu cầu thêm bằng chứng" thì chỉ ghi quyết định. Món vẫn bị khóa, nên người mua mở link shop và nhập mã đơn sẽ gặp "Món này đã gửi yêu cầu", trừ khi người bán nhớ bấm thêm "Mở lại yêu cầu".

Thái quyết định ngày 02/12: **chọn "Yêu cầu thêm bằng chứng" thì hệ thống tự mở lại món đó**, để người mua gửi yêu cầu mới bằng cùng mã đơn. Đi cùng C2g (tin soạn sẵn có link trang shop).

## Đọc trước

- `docs/contracts/api.md` mục 5: bảng endpoint (12), (15), (16), (19), ghi chú "Danh sách đơn (12)", "Quyết định (15)", "Mở lại (16)"; mục 6 "Tra mã đơn (19)", "Gửi yêu cầu (20)" bước 7.
- `docs/contracts/data.md` bảng `orders` (`active_requests`, `has_requests`).
- `services/api/app/inbox.py`: `decide`, `_decide_while_awaiting` (A7a3), `reopen`.

## Được sửa (chỉ những đường dẫn này)

- `services/api/app/inbox.py`
- `services/api/tests/**`
- `docs/contracts/api.md`: ghi chú (12), (15), (16), (19)
- `docs/contracts/data.md`: đoạn về `active_requests`
- `tasks/C2h.report.md`

## Giao diện phải tuân theo

**Mở lại theo món, không theo cả yêu cầu.** Một yêu cầu có thể có món được hoàn tiền và món cần thêm bằng chứng. Chỉ món được quyết định `request_more_evidence` được mở lại; món đã hoàn hay từ chối giữ khóa.

**(15) Quyết định:**
- Với mỗi món trong body có `decision: request_more_evidence`: trong **cùng `TransactWriteItems`** ghi quyết định, `REMOVE active_requests.<item_id>` trên item `orders`, chỉ khi khóa đó còn trỏ vào yêu cầu này.
  - Đọc đơn trước để biết món nào còn khóa của yêu cầu này.
  - Gộp mọi món vào **một** thao tác Update trên item `orders`: `TransactWriteItems` không cho hai thao tác trên cùng một item.
  - Mỗi món có điều kiện `active_requests.#iN = :rid`.
  - Đua làm điều kiện thất bại thì đọc lại và thử lại, như các vòng `_DECIDE_ROUNDS` hiện có.
- Món mà khóa đã không còn thuộc yêu cầu này (đã mở lại trước đó, hoặc một yêu cầu mới đã giữ khóa) thì bỏ qua phần mở khóa, không lỗi.
- **Trạng thái yêu cầu không đổi** (vẫn `ready` hoặc `needs_human`), không thành `reopened`. Yêu cầu cũ vẫn nằm trong hộp yêu cầu với quyết định "Yêu cầu thêm bằng chứng".
- Đổi quyết định sau đó (từ `request_more_evidence` sang `refund` hay `reject`): chỉ ghi quyết định, **không khóa lại** món. Ghi rõ điều này trong `api.md`.
- Khi yêu cầu đang `awaiting_extra` (P1): vẫn kết thúc giai đoạn chụp thêm theo lối (c) như A7a3, cộng mở khóa như trên, tất cả trong cùng giao dịch.
- Nhật ký: dòng `decision_recorded` của món đó có thêm câu "Món được mở lại để người mua gửi yêu cầu mới." trong `detail_vi`. Không thêm giá trị enum.

**(16) Mở lại:**
- Hiện tại điều kiện đòi **mọi** món của yêu cầu còn khóa của nó. Sau thẻ này, một món có thể đã được mở bởi (15) và đã bị yêu cầu mới giữ.
- Sửa thành: đọc đơn, chỉ `REMOVE` các món còn trỏ vào yêu cầu này (mỗi món có điều kiện `= :rid`). Không món nào còn khóa thì chỉ chuyển yêu cầu sang `reopened`.
- Không bao giờ gỡ khóa của yêu cầu khác.

**(12), (19), (20)** không đổi mã: chúng đã đọc `active_requests`. Món được mở lại không còn trong `active_requests` của (12), có `has_active_request: false` ở (19), và gửi được ở (20).

**`has_requests`** của đơn vẫn `true`.

**Hợp đồng:** ghi các điểm trên vào `api.md` (ghi chú 12, 15, 16, 19) và `data.md` (`active_requests`). Không đổi schema.

## Tiêu chí nghiệm thu

- [ ] Yêu cầu 1 món, quyết định `request_more_evidence`: khóa món được gỡ; yêu cầu vẫn `ready`; (19) thấy món chọn được; (20) gửi yêu cầu mới cho món đó thành công và giữ khóa mới.
- [ ] Yêu cầu 2 món, quyết định `refund` cho món A và `request_more_evidence` cho món B trong một lần gọi: chỉ B được mở; A vẫn khóa; (20) cho A trả `409 request_exists`.
- [ ] Quyết định lại món B sang `refund` sau khi B đã được mở và đã có yêu cầu mới: chỉ ghi quyết định; khóa của yêu cầu mới giữ nguyên.
- [ ] (16) Mở lại yêu cầu cũ sau khi B đã thuộc yêu cầu mới: yêu cầu cũ `reopened`; khóa A được gỡ; khóa B của yêu cầu mới **giữ nguyên**; không `409`.
- [ ] Yêu cầu `awaiting_extra` nhận `request_more_evidence`: giai đoạn chụp thêm kết thúc như lối (c) **và** món được mở, trong một giao dịch.
- [ ] Đua: hai lần quyết định đồng thời, hoặc quyết định cùng lúc với (20) của yêu cầu mới (khóa quanh `transact_write_items` của moto như Q01). Trạng thái cuối nhất quán, không `500`, không khóa nào bị gỡ nhầm.
- [ ] Nhật ký có câu "Món được mở lại để người mua gửi yêu cầu mới." đúng món.
- [ ] Test có sẵn của (15), (16) vẫn xanh. Nếu một assert cũ mâu thuẫn trực tiếp với quyết định mới, sửa đúng assert đó và ghi lý do trong report.
- [ ] `uv run pytest -q`, `ruff`, `mypy app tests` sạch.
- [ ] Mọi file đã sửa là UTF-8 không BOM, LF, không có chữ Việt hỏng dấu.

## Lệnh kiểm thử

```bash
cd services/api && uv sync && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests
```

## Cấm

- Chuyển yêu cầu sang `reopened` khi chỉ có quyết định `request_more_evidence`.
- Gỡ khóa của yêu cầu khác.
- Sửa `contracts/`, `services/ai/`, `apps/`.
- Viết file bằng PowerShell (`Set-Content`, `Out-File`, `>`): chỉ UTF-8 không BOM.
