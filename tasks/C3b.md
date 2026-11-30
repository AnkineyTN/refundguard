# C3b · Pipeline thẩm định và AiClient AgentCore

- **Agent:** kiro (trượt review 2 lần thì chuyển `sonnet-dev`)
- **Làn:** API, chạy sau khi C2c và C3a đã merge; song song với C2d và C4
- **Phụ thuộc:** C2c (`AiClient`, `PipelineTrigger`, `cost.py`, `audit.py`), C3a (hộp yêu cầu). A4 và A5 chỉ cần khi chạy thật; test dùng `AI_RUNTIME=fake`.
- **Ước lượng:** tối đa nửa ngày

## Mục tiêu

Nối bước thẩm định: `PipelineFunction` gọi `assess` cho từng món nhóm (a) và (b) rồi ghi kết luận, để hộp yêu cầu của C3a có nội dung. Thêm bản `agentcore` của `AiClient`, và một test đi hết luồng từ gửi yêu cầu tới hộp yêu cầu. Phục vụ mốc đủ P0 (12:00 ngày 01/12).

## Đọc trước

- `docs/plan.md` mục 3.2.1 bước 5, 3.4.1, 3.6 và việc C3 ở mục 7.
- `docs/contracts/api.md`: mục 5 (ghi chú "Hộp yêu cầu" về nhãn và điểm); mục 7 (`PipelineFunction`).
- `docs/contracts/data.md`: bảng `requests`, `capture_sessions`, `counters`, `audit_log`; mục 3 (S3).
- `docs/contracts/ai.md` mục 2 và 6 (`AssessInput`, `sibling_closeup_keys`).
- `docs/contracts/infra.md` mục 3: `PipelineFunction`, `AI_RUNTIME`, `AI_AGENT_RUNTIME_ARN`, `ASSESS_CONCURRENCY`, timeout 900 giây.
- Mã của C2c (`ai_client.py`, `pipeline_trigger.py`, `cost.py`, `audit.py`, `capture_session.py`) và C3a (`inbox.py`).

## Được sửa (chỉ những đường dẫn này)

- `services/api/app/pipeline.py` (mới): `handler(event, context)`
- `services/api/app/agentcore_client.py` (mới): `AgentCoreAiClient`
- `services/api/app/ai_client.py`: chỉ thay nhánh `agentcore` trong `get_ai_client`
- `services/api/app/inbox.py`: chỉ thay `_record_audit` bằng `app/audit.py`
- `services/api/app/config.py`: chỉ thêm `ASSESS_CONCURRENCY` (mặc định 3) ở cuối, nếu chưa có
- `services/api/tests/pipeline/**`, `services/api/tests/e2e/**`
- `tasks/C3b.report.md`

## Giao diện phải tuân theo

- **`app/pipeline.handler`** nhận `{"shop_id", "request_id"}` (`api.md` mục 7):
  - với mỗi đơn vị nhóm (a) và (b), dựng `AssessInput` đúng `ai.md` mục 6:
    - nhịp toàn cảnh của nhóm chứa đơn vị, nhịp cận cảnh của đơn vị, nhịp đổi góc nếu server chọn đơn vị đó;
    - ảnh gốc của sản phẩm;
    - `sibling_closeup_keys`: khung cận cảnh tốt nhất (theo `best_frame_index` của lần thử đạt) của tối đa 3 đơn vị khác cùng `product_id`; rỗng khi sản phẩm chỉ có một đơn vị;
  - gọi `assess` tối đa `ASSESS_CONCURRENCY` lời gọi cùng lúc, với `assess_tier` đã lưu. Lúc thẩm định mà chi phí ngày đã vượt trần mềm (`cost.py`) thì hạ xuống `fast`;
  - mỗi đơn vị xong thì ghi `items[].verdict`, `label`, `trust_score` bằng Update có điều kiện, không ghi đè cả item;
  - xong hết thì ghi nhãn tệ nhất, điểm thấp nhất, `assessed_at` và `status: ready`;
  - đơn vị nào lỗi hoặc quá thời gian thì không có kết luận; yêu cầu chuyển `needs_human`, các đơn vị khác giữ kết luận;
  - cộng chi phí của mọi lần gọi, kể cả `error.llm_usage`, bằng `cost.add_usage`; ghi `assessment_ready` hoặc `assessment_failed` bằng `audit.record`;
  - gọi lại cho yêu cầu đã `ready`, `needs_human` hay `reopened` thì không làm gì (Lambda có thể gọi lại một sự kiện `Event`);
  - mọi lần ghi của pipeline lên `requests` có điều kiện `#s = :assessing`. Người bán có thể mở lại (16) khi yêu cầu đang thẩm định (ghi chú từ review C3a); khi đó pipeline dừng, không ghi đè `reopened`. Có test cho ca này;
  - đọc dữ liệu của từng lần thử (`frame_keys`, `best_frame_index`, `check`, `capture_meta`, `params`) từ `capture_sessions.beats[].attempts[]`. `requests.capture` chỉ là bản tóm tắt cho trang kết luận, dạng `CaptureBeatView`, với khung hình `{frame_index, s3_key}` (điều phối chốt sau review C3a và C2c). Pipeline không ghi vào `requests.capture`;
  - không bao giờ ném lỗi ra ngoài làm yêu cầu treo ở `assessing`.
- **`AgentCoreAiClient`:** `InvokeAgentRuntime` tới `AI_AGENT_RUNTIME_ARN` với cùng phong bì của `ai.md` mục 2. Lỗi gọi thì ném `AiUnavailable`. Test bằng `botocore.stub.Stubber` hoặc client giả.
- **Test đi hết luồng** (`tests/e2e/`): trên moto với `FakeAiClient`, gửi yêu cầu (20) → phát và báo xong từng nhịp (24–26) → gọi thẳng `pipeline.handler` với đúng payload mà `RecordingPipelineTrigger` ghi lại → hộp yêu cầu (13) và trang kết luận (14) thấy kết luận của từng món. Test này bắt chỗ lệch giữa hàng do C2c ghi và hàng do C3a đọc.

## Tiêu chí nghiệm thu

Kiểm bằng test `moto` và `AI_RUNTIME=fake`, chạy offline:

- [ ] Pipeline với 1, 3 và 10 món nhóm (a) hoặc (b):
  - đúng số lời gọi `assess`;
  - mỗi `AssessInput` hợp lệ theo `bundle.schema.json` và đúng nhịp của món;
  - đúng `tier`;
  - nhãn và điểm của yêu cầu đúng luật.
- [ ] Đơn có 2 dòng cùng sản phẩm: `sibling_closeup_keys` của mỗi dòng trỏ tới khung cận cảnh của dòng kia.
- [ ] Không bao giờ quá `ASSESS_CONCURRENCY` lời gọi cùng lúc (đo bằng `FakeAiClient`).
- [ ] Mô hình lỗi hoặc quá thời gian ở một món: yêu cầu chuyển `needs_human`, không treo, các món khác giữ kết luận, chi phí của lần lỗi vẫn được cộng.
- [ ] Chi phí ngày đã vượt trần mềm lúc thẩm định thì mọi lời gọi dùng `fast`.
- [ ] Gọi lại pipeline cho yêu cầu đã xong thì không gọi `assess` lần nào.
- [ ] Test đi hết luồng qua, và trang kết luận hợp lệ theo `request_detail`.
- [ ] `AgentCoreAiClient` có test; `get_ai_client` trả đúng bản theo `AI_RUNTIME`.
- [ ] Báo cáo ghi rõ ý cần người đo sau khi deploy: trung vị từ khung hình cuối tới kết luận không quá 12 giây trên 20 phiên 1 món, và thời gian với 10 món.

## Lệnh kiểm thử

```bash
cd services/api && uv sync && uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy app tests
```

## Cấm

- Gọi AWS hay Anthropic thật; chạy `aws` hay `sam`.
- Đổi luồng người mua của C2c hay endpoint của C3a, ngoài 2 chỗ ghi trong "Được sửa"; viết endpoint 17, 27 hay giới hạn tần suất (C4).
- Bật nhịp bổ sung (P1): không trả `awaiting_extra`.
- Sửa `contracts/`, `docs/`, `services/ai/`, `app/schemas/generated.py`.
