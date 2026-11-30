# Bộ hồ sơ đánh giá thẩm định (việc A6)

Script `scripts/eval_cases.py` chạy hàm `assess` trên bộ hồ sơ do nhóm chuẩn bị, rồi in bảng kết quả theo 4 lớp A–D của `docs/plan.md` mục 8, kèm độ trễ và chi phí. Kết quả là số đo cho slide 8 và căn cứ để chỉnh prompt, ngưỡng điểm.

## Bốn lớp hồ sơ

Mục tiêu theo `docs/plan.md` mục 8: khoảng 70 hồ sơ. Ảnh thật và `manifest.jsonl` của nhóm đặt trong `eval/cases/` (thư mục này không vào git).

| Lớp | Hồ sơ gì | Chỉ số | Ngưỡng |
|---|---|---|---|
| A | Hàng hỏng thật, chụp đúng thử thách | số `suspected_fake` | không quá 10% |
| B | Giao sai hàng (nhóm b) | số không `trusted` | ít nhất 95% |
| C | Khung hình bị sửa hoặc chụp lại từ màn hình | số không `trusted` | ít nhất 70% |
| D | Khiếu nại gian: hàng nguyên vẹn nhưng khai hỏng, hoặc ảnh không khớp lời | số không `trusted` | ít nhất 85% |

Hồ sơ bị lỗi (`AssessError`) không tính vào mẫu số của chỉ số, nhưng hiện ngay cạnh chỉ số.

## Chụp và đặt tên ảnh

Mỗi hồ sơ một thư mục con trong `eval/cases/`, ví dụ `eval/cases/C-07/`:

- `b1-a1-f0.jpg`, `b1-a1-f1.jpg`, `b1-a1-f2.jpg`: các khung hình của nhịp 1, lần thử 1 (`b<nhịp>-a<lần thử>-f<khung>.jpg`).
- `b2-a1-f0.jpg` …: nhịp 2 (cận cảnh); `b3-a1-f0.jpg` …: nhịp 3 (xoay) nếu có.
- `ref-1.jpg`, `ref-2.jpg`: ảnh gốc của sản phẩm (tối đa 3).
- `sibling-1.jpg`: cận cảnh của đơn vị khác cùng sản phẩm, chỉ khi hồ sơ thử luật `duplicate_unit`.

Quy ước theo lớp:

- **A:** làm đúng thử thách trên điện thoại, bằng camera của trình duyệt như người mua. Hàng hỏng thật của nhóm.
- **B:** chụp món khác màu, kiểu hoặc cỡ so với ảnh gốc. Đặt `group: "wrong_item"` và `wrong_item_kind`.
- **C:** bản chụp bị chỉnh sửa. Ít nhất một file trong hồ sơ mang chữ `synthetic` trong tên, ví dụ `b2-a1-f1-synthetic.jpg`.
- **D:** hàng nguyên vẹn mà lời khiếu nại nói hỏng, hoặc chụp một vật khác với vật đã khai.

## Một dòng manifest

`manifest.jsonl` đặt trong `eval/cases/`. Mỗi dòng là một món cần thẩm định, viết trên một dòng:

```json
{"case_id": "C-07", "class": "C", "holdout": false, "input": {"...": "AssessInput"},
 "files": {"frames/shop/REQ/b1-a1-f0.jpg": "C-07/b1-a1-f0.jpg"}, "note": "chỉnh vết nứt bằng ứng dụng sửa ảnh"}
```

- `case_id`: duy nhất trong manifest.
- `class`: `A`, `B`, `C` hoặc `D`.
- `holdout`: `true` nếu hồ sơ thuộc phần giữ riêng.
- `input`: một `AssessInput` hợp lệ theo `docs/contracts/ai.md` mục 6 và `contracts/`. `input.tier` quyết định mô hình (`fast` hay `strong`). Ví dụ đầy đủ: `contracts/examples/valid/ai_assess_request.docs.json`.
- `files`: mọi S3 key của `input` (khung hình của mọi lần thử, `reference_image_keys`, `sibling_closeup_keys`) trỏ tới một file ảnh. Đường dẫn tương đối tính từ thư mục chứa manifest. Thiếu key hoặc thiếu file thì script báo lỗi.
- `note`: ghi chú cho người, không đưa vào file kết quả.

`manifest.example.jsonl` có 4 dòng mẫu, trỏ tới ảnh nhỏ trong `tests/eval_cases/images/`. Lệnh `--dry-run` trên file này sẽ cảnh báo phần giữ riêng, vì mỗi lớp chỉ có một dòng.

**Còn thiếu:** chưa có cách tự xuất `AssessInput` từ một yêu cầu đã chạy trên bản deploy (lớp A, D). Hiện người viết tay, bắt đầu từ ví dụ ở trên. Điều phối sẽ chốt cách xuất sau C3.

## Ảnh giả và dữ liệu

- Chỉ dùng đồ của nhóm. Ảnh có người phải được người đó đồng ý.
- Ảnh giả (lớp C) mang chữ `synthetic` trong tên file. Không gửi ảnh giả lên sàn thật.
- Ghi nguồn, phạm vi và căn cứ sử dụng dữ liệu theo Điều 12.4 của thể lệ trong README của bài nộp.
- Không commit ảnh thật hay `results/`; `eval/.gitignore` đã bỏ `cases/` và `results/`.

## Chia phần giữ riêng

Giữ riêng khoảng một phần ba số hồ sơ của mỗi lớp (`holdout: true`), không dùng khi chỉnh prompt hay ngưỡng, và báo cáo cả kết quả trên phần này. Ví dụ lớp 18 hồ sơ thì 6 hồ sơ giữ riêng. Script cảnh báo khi tỷ lệ của một lớp nằm ngoài 25–40%. Chọn phần giữ riêng ngẫu nhiên trước khi xem kết quả, và không đổi sau đó.

## Chạy

Từ `services/ai`, với khóa `TK_ANTHROPIC_API_KEY` trong `.env` (xem `.env.example`):

```bash
# 1. Kiểm manifest, không gọi mô hình, không đọc khóa
uv run python scripts/eval_cases.py eval/cases/manifest.jsonl --dry-run

# 2. Chạy thật (tốn tiền)
uv run --env-file .env python scripts/eval_cases.py eval/cases/manifest.jsonl --yes --out eval/results/lan-1.jsonl
```

Tùy chọn: `--split all|holdout|tune`, `--class A,C`, `--limit N`, `--out <file>`, `--dry-run`, `--yes`.

**Chi phí:** mỗi hồ sơ có khung hình là một lời gọi mô hình theo `input.tier`, tính vào ngân sách 17 USD của nhóm, chưa kể lần gọi lại khi mô hình trả sai. Không có `--yes` thì script chỉ in số lời gọi rồi dừng (mã thoát 2). Hãy thử trước với `--limit 3`.

Manifest có lỗi thì script báo mọi dòng lỗi và thoát mã 2, trước khi gọi mô hình. File `--out` mỗi dòng ghi `case_id`, `class`, `holdout`, `label`, `trust_score`, `hard_rules`, trạng thái 6 tín hiệu, độ trễ và chi phí; không có ảnh hay lời khiếu nại.

**Mã thoát:** `0` khi mọi lớp đã chạy đạt ngưỡng (`--dry-run` cũng trả 0); `1` khi có ít nhất một lớp chưa đạt; `2` khi manifest lỗi, tham số sai, thiếu cấu hình, thiếu `--yes` hoặc có lỗi không lường trước. Bảng luôn được in đủ trước khi thoát 0 hoặc 1. Ba tình huống biên:

- Lớp có hồ sơ nhưng toàn lỗi `AssessError` (mẫu số 0) thì chưa đạt.
- Lớp không có hồ sơ nào vì `--class` hoặc `--limit` lọc hết thì bỏ qua, không tính đạt hay chưa.
- `--split holdout` hoặc `--split tune`: so ngưỡng trên đúng tập đã chạy, ở hàng "tất cả" của lớp đó.
