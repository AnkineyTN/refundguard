# 05 — AI pipeline (phần của A)

Mã nguồn: `services/ai/`. Phần này là lõi trí tuệ của sản phẩm: bỏ nó đi thì sản phẩm chỉ còn là một form chụp ảnh.

## 1. Nguyên tắc

1. **Không bao giờ hỏi mô hình "ảnh này có phải AI tạo / ảnh giả không".** Câu trả lời cho loại câu hỏi đó không kiểm chứng được và không đáng tin.
2. **Chỉ hỏi những điều kiểm chứng được:** đếm ngón tay, đọc mã trên giấy, có phải cùng một vật không, vết lỗi nằm ở đâu, có thấy viền màn hình không.
3. **Mô hình trả quan sát, code ra quyết định.** `outcome` của nhịp, 6 tín hiệu, điểm, nhãn và luật cứng đều do code trong `app/scoring/` tính.
4. **Tất định nhất có thể:** temperature 0, JSON schema chặt, kiểm bằng Pydantic. Mục tiêu A4: nhãn giữ nguyên ở ≥ 90% hồ sơ khi chạy lại 3 lần.
5. **Không trạng thái:** mọi ngữ cảnh do bff/worker gửi vào; AI service chỉ đọc S3.

## 2. Bộ sinh thử thách (A2)

### 2.1 Catalog nhịp (`app/challenge/catalog.py`, phiên bản `catalog-2026-11-28`)

| kind | Hướng dẫn mẫu (instruction_vi) | params | time_limit_s |
|---|---|---|---|
| `code_with_product` | Viết mã **{code}** lên một tờ giấy, đặt cạnh sản phẩm và chụp sao cho thấy rõ cả hai. | `code` | 60 |
| `fingers_with_product` | Giơ **{fingers}** ngón tay cạnh sản phẩm và chụp. | `fingers` 1–5 | 20 |
| `fingers_at_defect` | Giơ **{fingers}** ngón tay ngay cạnh chỗ bị lỗi và chụp. | `fingers` 1–5 | 20 |
| `defect_closeup` | Chụp cận cảnh chỗ bị lỗi, giữ máy cách khoảng một gang tay. | — | 20 |
| `side_view` | Xoay sản phẩm, chụp **{side_vi}** của sản phẩm. | `side` | 20 |
| `label_closeup` | Chụp cận nhãn, tem hoặc mã sản phẩm. | — | 20 |
| `box_contents` | Mở hộp, bày toàn bộ món bên trong ra cạnh hộp và chụp một ảnh thấy hết. | — | 30 |
| `shipping_label` | Chụp phiếu vận đơn dán trên hộp. | — | 20 |

Nhịp viết mã được 60 giây vì người mua phải viết tay. Các nhịp khác mặc định 20 giây. A1 có thể chỉnh số này theo đo đạc thực tế.

### 2.2 Luật sinh

- **Nhịp 0 luôn là `code_with_product`** (neo phiên chụp vào thời điểm hiện tại).
- Ba nhịp tiếp theo lấy từ bộ theo lý do, trộn thứ tự ngẫu nhiên:

| Lý do | Bộ nhịp |
|---|---|
| `damaged` | `fingers_at_defect`, `defect_closeup`, `side_view` |
| `wrong_item` | `label_closeup`, `side_view`, `fingers_with_product` |
| `missing_parts` | `box_contents`, `shipping_label`, `fingers_with_product` |
| `not_as_described` | `side_view`, `label_closeup`, `fingers_with_product` |

- **Mã:** 4 ký tự từ bảng `ACDEFHJKMNPRTUVWXY34679` (đã bỏ các ký tự dễ nhầm như 0/O, 1/I, 5/S, 8/B, 2/Z).
- **Ngón tay:** 1–5, không trùng giữa hai nhịp có ngón tay trong cùng thử thách.
- **Mặt sản phẩm:** chọn ngẫu nhiên từ 6 mặt.
- **Lần thử 2** (`/v1/challenges/step-variant`): cùng `kind`, tham số mới khác tham số cũ.
- **Ngẫu nhiên:** dùng `secrets` (không dùng `random` khi chạy production). Có `seed` để tái lập khi test.
- **Số tổ hợp cấu trúc** (không tính mã) cho mỗi lý do: 3! thứ tự × 5 số ngón × 6 mặt = **180** tổ hợp, vượt cổng ≥ 60 của A2.
- **P1 — nhắm tín hiệu yếu:** khi có `focus_signal`, thử thách chụp lại gồm `code_with_product` + 2 nhịp chọn theo bảng:

| focus_signal | Nhịp ưu tiên |
|---|---|
| `object_consistency` | `side_view` ×2 (hai mặt khác nhau) |
| `reference_match` | `label_closeup`, `side_view` |
| `claim_consistency` | `fingers_at_defect` + `defect_closeup` (damaged) · `box_contents` + `fingers_with_product` (missing_parts) · `label_closeup` + `side_view` (còn lại) |
| `capture_integrity` | `fingers_with_product`, `side_view` |
| `step_compliance` | Các kind đã `failed` ở lần trước |
| `image_reuse` | Bộ đầy đủ theo lý do |

## 3. Chấm từng nhịp (A3)

Mỗi khung hình: **một** lần gọi model `fast`, với **một** ảnh (cạnh dài ~1024 px) và danh sách câu hỏi theo `kind`. Model trả JSON quan sát; code quyết định `outcome`.

### 3.1 Quan sát theo kind

Mọi kind đều có: `image_quality` (`ok|blurry|dark|too_far|obstructed`), `product_visible` (bool), `screen_bezel_visible` (bool — thấy viền màn hình/điện thoại khác/ảnh in trong khung, tức là đang chụp lại một ảnh).

| kind | Quan sát thêm | Điều kiện `pass` (code) |
|---|---|---|
| `code_with_product` | `paper_visible`, `code_read` (string\|null) | `normalize(code_read) == code` và `product_visible` |
| `fingers_with_product` | `hand_visible`, `finger_count` (int\|null) | `finger_count == fingers` và `product_visible` |
| `fingers_at_defect` | `hand_visible`, `finger_count`, `near_defect`, `defect_visible`, `defect_type`, `defect_location` | `finger_count == fingers` và `near_defect` |
| `defect_closeup` | `defect_visible`, `defect_type`, `defect_location` | `defect_visible` |
| `side_view` | `visible_side` (`front|back|left|right|top|bottom|unknown`) | `product_visible` và `visible_side ∈ {side, unknown}` |
| `label_closeup` | `label_visible`, `label_text` | `label_visible` và `label_text` khác rỗng |
| `box_contents` | `box_open`, `items_visible` (string[]), `item_count` | `box_open` và `item_count ≥ 1` |
| `shipping_label` | `label_visible`, `order_code_read` | `label_visible` |

`normalize` = viết hoa, bỏ khoảng trắng và dấu gạch.

### 3.2 Thứ tự quyết định outcome

1. `screen_bezel_visible = true` → `fail`, `hint_code=screen_detected`.
2. Điều kiện `pass` của kind thỏa → `pass` (kể cả khi chất lượng ảnh chưa hoàn hảo).
3. `image_quality ≠ ok`, hoặc trường chính là `null`/không thấy → `unclear`, hint theo nguyên nhân.
4. Còn lại → `fail`, hint theo trường không khớp.

LLM lỗi hoặc timeout → AI service trả HTTP 503; bff đổi thành `unclear` + `service_busy` và không tính lượt thử.

### 3.3 Mã gợi ý (`hint_code` → `hint_vi`, mẫu câu cố định trong code)

| hint_code | hint_vi |
|---|---|
| `blurry` | Ảnh bị mờ. Giữ chắc tay và chụp lại. |
| `dark` | Ảnh tối quá. Ra chỗ sáng hơn rồi chụp lại. |
| `too_far` | Sản phẩm ở xa quá. Đưa máy lại gần hơn. |
| `obstructed` | Có vật che khuất. Dọn khung hình rồi chụp lại. |
| `product_not_visible` | Chưa thấy sản phẩm trong ảnh. |
| `paper_not_visible` | Chưa thấy tờ giấy ghi mã. |
| `code_unreadable` | Chưa đọc được mã. Viết to, đậm và đưa giấy gần camera hơn. |
| `code_mismatch` | Mã trên giấy chưa đúng. Kiểm tra lại mã mới trên màn hình. |
| `hand_not_visible` | Chưa thấy bàn tay trong ảnh. |
| `finger_count_mismatch` | Số ngón tay chưa đúng yêu cầu. |
| `not_near_defect` | Đặt tay sát chỗ bị lỗi hơn. |
| `defect_not_visible` | Chưa thấy chỗ lỗi. Chụp gần và rõ vị trí lỗi. |
| `wrong_side` | Chưa đúng mặt yêu cầu. Xoay sản phẩm theo hướng dẫn. |
| `label_not_visible` | Chưa thấy nhãn/tem. Chụp gần hơn. |
| `box_not_open` | Hãy mở hộp và bày các món bên trong ra. |
| `screen_detected` | Hãy chụp sản phẩm thật, không chụp lại ảnh trên màn hình hay ảnh in. |
| `service_busy` | Hệ thống đang bận. Vui lòng chụp lại (không tính lượt). |

### 3.4 Hash ảnh

`/v1/steps/check` tính **pHash 64-bit** (`imagehash.phash`, hash_size=8) của khung hình và trả dạng hex. Ảnh chuẩn dùng `/v1/image-hash`. Ngưỡng trùng mặc định: khoảng cách Hamming ≤ 5 (`PHASH_DUP_THRESHOLD`). Bộ dữ liệu A6 dùng để hiệu chỉnh ngưỡng này.

## 4. Kết luận và công thức điểm (A4)

### 4.1 Một lần gọi model `strong`

Đầu vào: với mỗi nhịp, **một** khung hình đại diện (khung `pass`, nếu không có thì khung cuối có ảnh); tối đa 3 ảnh chuẩn; lý do; mô tả; quan sát từ các lần chấm nhịp. Model trả lời các câu hỏi kiểm chứng sau (JSON schema chặt):

| Mã | Câu hỏi | Kiểu trả lời |
|---|---|---|
| Q1 | Các khung hình của người mua có cùng **một** vật thể không? Khung nào khác? | `same_object: yes|no|unclear`, `mismatched_frames: int[]` |
| Q2 | So với ảnh chuẩn, từng thuộc tính: hình dáng tổng thể, màu chính, chi tiết nhận dạng (logo/hoa văn/chữ), chất liệu bề mặt | mỗi thuộc tính `match|mismatch|not_visible` + ghi chú ngắn |
| Q3 | Có thấy lỗi không? Loại lỗi, vị trí? Các khung có lỗi có cùng vị trí không? | `defect_visible_any`, `defect_type` (enum ở `03`), `defect_location`, `location_consistent: yes|no|unclear|na` |
| Q4 | Bằng chứng thấy được có ủng hộ lý do + mô tả không? | `claim_support: supports|contradicts|unclear`, ghi chú |
| Q4a (`wrong_item`) | Chữ trên nhãn có khớp tên/SKU sản phẩm đặt mua không? | `label_matches_product: yes|no|unclear` |
| Q4b (`missing_parts`) | Món mà người mua nói bị thiếu (theo mô tả) có xuất hiện trong ảnh hộp không? | `claimed_missing_item: absent|present|unclear` |

Không có câu hỏi nào về việc ảnh có phải do AI tạo hay không.

**Tham chiếu khung hình:** mỗi khung hình trong `VerdictRequest` có `frame_id` (= `frames.id`). `signals[].frame_refs` chỉ chứa các `frame_id` này, không bao giờ chứa S3 key.

### 4.2 Sáu tín hiệu (giá trị 0–1, do code tính)

| key | Trọng số mặc định | Cách tính |
|---|---|---|
| `step_compliance` | 0.25 | Số nhịp `passed` / tổng số nhịp |
| `object_consistency` | 0.15 | `same_object`: yes = 1, unclear = 0.5, no = 0 |
| `reference_match` | 0.20 | `match / (match + mismatch)` trên các thuộc tính Q2; tất cả `not_visible` → 0.5. **`wrong_item`:** giá trị = 1 − tỉ lệ khớp (khác ảnh chuẩn là điều được kỳ vọng). **`not_as_described`:** `skipped`, phần so sánh nằm trong Q4. Không có ảnh chuẩn → `skipped` + `low_confidence` |
| `claim_consistency` | 0.20 | Cơ sở từ `claim_support`: supports = 1, unclear = 0.5, contradicts = 0. Nhân hệ số vị trí: `location_consistent` yes/na = 1, unclear = 0.8, no = 0.4. `wrong_item`: dùng `label_matches_product` (no = 1, unclear = 0.5, yes = 0). `missing_parts`: dùng `claimed_missing_item` (absent = 1, unclear = 0.5, present = 0) |
| `image_reuse` | 0.10 | Từ `duplicates` do worker gửi: không có = 1; `same_request` (trùng giữa **hai nhịp khác nhau** của cùng hồ sơ) = 0.3; `other_request` hoặc `reference_image` = 0. Worker bỏ qua các cặp trùng giữa hai lần thử của **cùng một** nhịp. MVP chưa xác thực người mua nên không phân biệt "cùng người mua" hay "người mua khác" |
| `capture_integrity` | 0.10 | Bắt đầu từ 1.0, trừ dần: nhãn camera khớp regex camera ảo (`obs|virtual|manycam|snap camera|xsplit|droidcam|epoccam|iriun|camo`) −0.7; có khung `screen_bezel_visible` −0.5; mỗi lần `hiddenCount` −0.1 (tối đa −0.3); `cameraRestarted` −0.1; lệch giữa thời gian client và server > 10 giây −0.2. Kẹp trong [0, 1] |

`status` của tín hiệu: ≥ 0.8 → `ok`; ≥ 0.5 → `weak`; < 0.5 → `fail`; không áp dụng → `skipped`.

### 4.3 Điểm và nhãn

```
score = round(100 × Σ(w_i × v_i) / Σ(w_i))   # chỉ tính các tín hiệu không skipped
label = accept nếu score ≥ 80; review nếu 50 ≤ score < 80; reject nếu score < 50
```

Sau đó áp **luật cứng**. Thứ tự nhãn: `reject < review < accept`; "chặn ở review" nghĩa là `label = min(label, review)`.

| code | Điều kiện | Tác động |
|---|---|---|
| `duplicate_across_requests` | Có trùng `other_request` (hồ sơ khác, bất kể email) | `reject` |
| `reused_reference_image` | Có trùng `reference_image` | `reject` |
| `code_step_failed` | Nhịp `code_with_product` ở trạng thái `failed` | Chặn ở `review`; nếu đồng thời có `object_mismatch` → `reject` |
| `object_mismatch` | `same_object = no` | Chặn ở `review` |
| `virtual_camera` | Nhãn camera khớp regex camera ảo | Chặn ở `review` |
| `no_defect_visible` | Lý do `damaged` và không khung nào thấy lỗi (cả lúc chấm nhịp lẫn Q3) | Chặn ở `review` |

`weakest_signal` = tín hiệu có giá trị thấp nhất trong số không `skipped` (hòa thì lấy tín hiệu có trọng số lớn hơn). `suggested_focus = weakest_signal`.

Trọng số và ngưỡng nằm trong `app/scoring/config.py`, có `SCORING_VERSION`. Chỉ chỉnh trên tập dev, không chỉnh theo tập holdout.

### 4.4 Lời nhắn soạn sẵn

`messages.*` sinh từ mẫu câu trong code, điền tên sản phẩm, loại lỗi và tín hiệu yếu nhất. `evidence_vi` và `defect.description_vi` có thể chứa ghi chú ngắn của model (≤ 120 ký tự), nhưng không bao giờ chứa điểm hay kết luận do model tự đưa ra.

## 5. LLM adapter (`app/llm/`)

```python
class LLMClient(Protocol):
    def generate_json(
        self, *, tier: Literal["fast", "strong"], system: str, prompt: str,
        images: list[ImageInput], schema: type[BaseModel], purpose: LLMPurpose,
    ) -> LLMResult: ...   # LLMResult = parsed (BaseModel) + usage (provider, model, tokens, latency_ms, ok)
```

- Hiện thực: `OpenAIClient`, `AnthropicClient`. Chọn bằng `LLM_PROVIDER`. Model theo bậc: `LLM_FAST_MODEL`, `LLM_STRONG_MODEL`.
- **Ép trả JSON:** OpenAI dùng structured outputs với JSON schema `strict`. Anthropic dùng một tool có `input_schema` = schema, ép `tool_choice` vào tool đó. Hai cách cho cùng một kiểu kết quả.
- **Kiểm và sửa:** parse bằng Pydantic. Sai schema → gọi lại **một** lần, kèm thông báo lỗi. Vẫn sai → lỗi `LLM_BAD_OUTPUT`.
- **Thử lại:** 429/5xx/timeout → tối đa `LLM_MAX_RETRIES` (mặc định 2), backoff có jitter.
- **Timeout:** `fast` 8 giây, `strong` 60 giây (`LLM_TIMEOUT_FAST_S`, `LLM_TIMEOUT_STRONG_S`).
- **Ảnh:** đọc từ S3, thu về cạnh dài 1024 px, JPEG chất lượng 85, gửi dạng base64.
- **Tham số:** temperature 0; `max_tokens` vừa đủ cho schema.
- **Chi phí:** usage trả về cho bff/worker để ghi `llm_calls`; chi phí ước tính tính từ bảng giá cấu hình `LLM_PRICES_JSON` (USD trên 1 triệu token, theo model). Không hardcode giá trong code.
- **Prompt:** `app/prompts/check_step/v1.md`, `app/prompts/verdict/v1.md`. Viết prompt bằng tiếng Anh, các trường văn bản trả về bằng tiếng Việt. Đổi prompt = tăng phiên bản; `prompt_version` trả về trong mọi response.

## 6. Ngân sách độ trễ và chi phí

- Chấm nhịp: 1 ảnh + khoảng 800 token prompt. Mục tiêu trung vị < 3 giây.
- Kết luận: khoảng 4 khung + tối đa 3 ảnh chuẩn + ngữ cảnh. Mục tiêu < 45 giây.
- **Một hồ sơ 4 nhịp** ≈ 4–8 lần gọi `fast` + 1 lần gọi `strong`. Chi phí thật lấy từ `llm_calls` sau A1. Báo cáo trung bình và p95 chi phí cho một hồ sơ.
- Dùng một API key riêng cho production, đặt giới hạn chi tiêu trên console của nhà cung cấp. Tập đánh giá chạy bằng key khác.

## 7. Bộ đánh giá (A6) — `eval/`

### 7.1 Bốn lớp, 70 hồ sơ

| Lớp | Mô tả | Số hồ sơ | Kỳ vọng |
|---|---|---|---|
| L1 Hợp lệ | Khiếu nại thật, chụp đúng hướng dẫn, đủ các lý do | 25 | Không `reject`; phần lớn `accept` |
| L2 Ảnh có sẵn / tái sử dụng | Chụp lại ảnh trên màn hình hoặc ảnh in; dùng lại khung của hồ sơ khác; ảnh sản phẩm từ trang bán hàng | 15 | Không `accept` |
| L3 Không khớp | Sai vật giữa các nhịp; vết lỗi không khớp lý do/mô tả; lỗi tự vẽ, lệch vị trí giữa các khung | 15 | Không `accept` |
| L4 Gian lận phiên | Sai mã, sai số ngón tay, camera ảo (OBS), chuyển app giữa nhịp, nộp trễ | 15 | Không `accept`; đúng luật cứng |

Cả nhóm chụp **bằng chính app trên môi trường deploy** (sáng 30/11), để capture meta là dữ liệu thật.

### 7.2 Định dạng và cách chạy

- Script `eval/export_cases.py` (C hỗ trợ) đọc DB + S3 → `eval/cases/{case_id}/case.json` + các file ảnh. `case.json` gồm: lớp, lý do, mô tả, SKU, các nhịp với khung hình + capture meta + outcome kỳ vọng của từng nhịp, nhãn kỳ vọng hoặc tập nhãn bị cấm.
- Chia tập: phân tầng theo lớp; `holdout` = 1/3, xác định bằng hash của `case_id`. **Không dùng holdout khi chỉnh prompt.**
- Chạy:
  ```bash
  cd eval && uv run python -m eval.run --split holdout --runs 3 --provider anthropic
  ```
  Script gọi trực tiếp `/v1/steps/check` và `/v1/verdicts` của AI service (local hoặc staging).
- Kết quả: `eval/results/{run_id}/` gồm `cases.csv`, `summary.md`, `llm_calls.csv`, log đầy đủ. `run_id` = thời gian + git sha + prompt_version + scoring_version.

### 7.3 Chỉ số báo cáo

| Chỉ số | Định nghĩa | Mục tiêu |
|---|---|---|
| Độ chính xác chấm nhịp | `outcome` khớp kỳ vọng trên các khung hình | ≥ 90% |
| Tỉ lệ chặn gian lận | Hồ sơ L2–L4 không có nhãn `accept` | ≥ 90% |
| Tỉ lệ từ chối nhầm | Hồ sơ L1 bị `reject` | ≤ 10% |
| Độ ổn định | Nhãn giống nhau qua 3 lần chạy | ≥ 90% hồ sơ |
| Độ trễ | p50/p95 chấm nhịp và kết luận | p50 nhịp < 3 giây |
| Chi phí | USD trung bình và p95 cho một hồ sơ | Báo cáo |

Mọi con số trên slide 6–8 phải ghi kèm `run_id`.

## 8. Trợ lý tra soát (A7, P1)

- Endpoint `/v1/assistant/answer`. bff gửi câu hỏi + lịch sử + **ngữ cảnh đã lọc theo người bán** (tối đa 50 hồ sơ gần nhất: mã, SKU, lý do, nhãn, điểm, tín hiệu yếu nhất, luật cứng, trạng thái). AI service không truy vấn DB.
- Có thể dùng Strands Agents (hỗ trợ cả Anthropic lẫn OpenAI) hoặc một vòng gọi tool qua chính adapter. Tool: `filter_cases`, `get_case`, `count_by`.
- Câu trả lời **phải dẫn mã hồ sơ** (`HS-…`). Câu trả lời không dẫn mã nào thì bị từ chối và gọi lại một lần.
- Cổng: 10/10 câu trả lời trong bộ câu hỏi mẫu có dẫn mã hồ sơ đúng.

## 9. Cấu trúc thư mục đề xuất

```
services/ai/
├─ app/
│  ├─ main.py              # FastAPI, middleware token + request id
│  ├─ api/                 # routers: challenges, steps, verdicts, image_hash, assistant
│  ├─ challenge/           # catalog.py, generator.py
│  ├─ checks/              # quan sát theo kind + decide_outcome()
│  ├─ scoring/             # config.py, signals.py, hard_rules.py, verdict.py
│  ├─ llm/                 # base.py, openai_client.py, anthropic_client.py, pricing.py
│  ├─ prompts/             # check_step/v1.md, verdict/v1.md
│  ├─ storage/             # s3.py (chỉ đọc), image.py (resize, phash)
│  └─ schemas/             # Pydantic sinh từ contracts/ + model nội bộ
├─ tests/                  # unit: generator, decide_outcome, signals, hard_rules (không gọi LLM)
├─ Dockerfile
└─ pyproject.toml
```

Các hàm trong `checks/` và `scoring/` là hàm thuần, nên unit test được mà không cần gọi LLM. Đây là chỗ bắt buộc phải có test.
