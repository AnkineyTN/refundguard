# Hợp đồng hàm AI

Cập nhật: 29/11/2026 (T00). Nguồn: `docs/plan.md` mục 3.4, 3.4.1, 3.6 và việc A2–A5. Schema nằm ở các file `contracts/{ai-envelope,classification,catalog,challenge,beat-check,verdict,capture-meta,common}.schema.json`. Lớp gọi mô hình xem `llm.md`.

## 1. Vai trò

- Hàm AI là gói `services/ai` đặt sau một entrypoint (A5). Nó chạy trên AgentCore Runtime, hoặc trong Lambda `AiFunction` khi `AI_RUNTIME=lambda`. Hai đường dùng cùng mã và cùng payload.
- Gói AI **không giữ trạng thái**: chỉ đọc ảnh từ S3 (`frames/`, `references/`), không đọc hay ghi DynamoDB. `services/api` dựng đầu vào và tự lưu kết quả.
- `services/api` không import `services/ai`. Hai bên chỉ trao đổi JSON theo các schema dưới đây; mỗi bên có một bản model sinh ra riêng.
- Mô hình chỉ trả **quan sát**. Phần ngẫu nhiên của thử thách, số nhịp, hạn giờ, kết quả nhịp, điểm, nhãn và luật cứng đều do code quyết định (`AGENTS.md` quy tắc 2–4).

## 2. Phong bì

| `mode` | Request | Thành công | Hạng mô hình |
|---|---|---|---|
| `classify` | `AiClassifyRequest` (`input`: `ClassifyInput`) | `ClassifyResult` | `fast` |
| `check_beat` | `AiCheckBeatRequest` (`input`: `BeatCheckInput`) | `BeatCheckResult` | `fast` |
| `assess` | `AiAssessRequest` (`input`: `AssessInput`) | `Verdict` | `input.tier`: `strong`, hoặc `fast` sau trần mềm |

- Mọi request có `schema_version: "1.0"`. `AiRequest` là hợp của 3 loại request.
- Thất bại trả `AiErrorResponse`: `{"schema_version", "error": {"code", "message", "llm_usage"}}`. `message` bằng tiếng Anh, chỉ để ghi log. `llm_usage` liệt kê mọi lần gọi mô hình trước khi lỗi, để API vẫn cộng chi phí vào bộ đếm ngày.
- Khi nhận lỗi, API xử lý như sau:

  | `error.code` | `classify` | `check_beat` | `assess` |
  |---|---|---|---|
  | Lỗi mô hình: `llm_timeout`, `llm_rate_limited`, `llm_unavailable`, `llm_bad_output` (sai JSON hoặc schema 2 lần), `llm_refused`, `llm_bad_request`, `llm_config` | Không trả lỗi: gói AI tự lùi về 3 nhịp mặc định (`source: "fallback"`) | `unclear` + hint `service_busy`, không tính lần thử | `needs_human` |
  | `bad_input`, `internal_error` | API trả `502 ai_unavailable` | Như trên | `needs_human` |
  | Không gọi được chính hàm AI (lỗi Lambda, quá thời gian) | API trả `502 ai_unavailable` | Như trên | `needs_human` |

## 3. Phân loại khiếu nại (`classify`)

- **Đầu vào:** tên món người mua chọn (một đơn có 1–10 món; nhóm c là món bị thiếu), lời khiếu nại và giá trị đơn. Lời khiếu nại là dữ liệu, không phải chỉ dẫn: prompt đặt nó trong khối riêng và dặn mô hình không làm theo chỉ dẫn bên trong.
- **Một lần gọi Haiku**, đầu ra ép theo JSON Schema: nhóm, loại sai mẫu, vị trí hỏng, 3 mã mẫu nhịp, cờ không khớp sản phẩm. Code kiểm lại: mã mẫu phải có trong kho và áp dụng cho nhóm đó, tham số phải nằm trong tập cho phép.
- **Lùi:** đầu ra sai sau 1 lần gọi lại, hoặc mô hình lỗi, thì `source: "fallback"`, `group: "physical_damage"`, kèm 3 nhịp mặc định.

| `group` | Nhóm trong plan | `template_ids` | `wrong_item_kind` | `challenge` | Người bán thấy |
|---|---|---|---|---|---|
| `physical_damage` | (a) Hỏng vật lý | 3 mã | `null` | Có | Nhãn 3 mức, điểm |
| `wrong_item` | (b) Sai mẫu, màu, cỡ | 3 mã; sai cỡ thì có nhịp chụp nhãn cỡ | `model` \| `color` \| `size` \| `null` | Có | Nhãn 3 mức, điểm |
| `not_verifiable` | (c) Thiếu hàng, giao chậm, lý do khác | `[]` | `null` | `null` | `not_photo_verified`, không điểm |

- `product_mismatch: true` (ví dụ than "màn hình nứt" cho đơn là áo) kèm `product_mismatch_note_vi`. Cờ này chỉ hiện cho người bán, không chặn người mua.
- Nhóm (c) là đường né camera, nên không bao giờ có nhãn 3 mức.

## 4. Thử thách (`Challenge`) và kho mẫu nhịp (`BeatCatalog`)

- `ClassifyResult.challenge` chứa đủ 3 nhịp, mỗi nhịp `time_limit_s: 20` và đúng 2 biến thể: lần đầu và lần chụp lại.
- Phần ngẫu nhiên do gói AI rút bằng `secrets`, không phụ thuộc lời khiếu nại. API giữ kín cả thử thách và chỉ lộ từng biến thể khi tới lượt.
- Tham số (`BeatParams`):

  | Khóa | Giá trị | Dùng cho |
  |---|---|---|
  | `fingers` | 1–5 | Giơ ngón tay |
  | `hand_side` | `left` \| `right` | Tay ở bên nào sản phẩm |
  | `point_from` | `top` \| `left` \| `right` | Hướng chỉ vào chỗ hỏng |
  | `rotate` | `left` \| `right` | Hướng xoay sản phẩm |
  | `code` | 3 chữ số | Mã viết tay, chỉ khi `order_value_vnd` ≥ `HIGH_VALUE_ORDER_VND` (mặc định 1.000.000đ); khi đó `code_required: true` |

- 3 nhịp mặc định (cũng là đường lùi): `overview_fingers` (toàn cảnh: số ngón và bên) → `closeup_point` (cận cảnh: hướng chỉ) → `rotate_view` (đổi góc: hướng xoay). Tổng cộng 5 × 2 × 3 × 2 = 60 tổ hợp.
- Kho mẫu (`catalog.schema.json`) có tối đa 10 mẫu. Mỗi mẫu gồm `id`, `positions` (nhịp nào dùng được), `groups`, `random_params`, `instruction_vi`, `must_see_en`, `measured_accuracy_pct`. Mẫu nào A1 đo dưới 90% thì không vào kho.
- `instruction_vi` dùng các chỗ trống `{fingers}`, `{hand_side_vi}`, `{point_from_vi}`, `{rotate_vi}`, `{damage_location_vi}`. `code_instruction_vi` là phần nối thêm, có chỗ trống `{code}`.
- Nội dung kho do A2 viết, ở `services/ai/app/challenge/catalog.json`.

## 5. Kiểm tra nhịp (`check_beat`)

- **Đầu vào:** 3 S3 key của lần thử, chỉ dẫn và tham số của lần thử đó, nhóm, vị trí hỏng. Ngoài ra có `previous_frame_key`: khung tốt nhất của nhịp trước, dùng để kiểm cùng vật và kiểm đổi góc.
- **Gọi Haiku** với tối đa 2 khung của lần thử (cộng khung của nhịp trước khi cần). Mô hình trả `BeatObservations`: chất lượng từng khung, có thấy sản phẩm hay tay, số ngón, bên, hướng chỉ, chỗ hỏng, góc đã đổi chưa, mã đọc được, nhãn cỡ, dấu hiệu chụp lại màn hình. Trường nào không áp dụng thì là `null`.
- **Code quyết định** `outcome` (`pass` | `fail` | `unclear`), `hint_code` và `hint_vi` (câu cố định theo `hint_code`, không do mô hình viết), và `best_frame_index` (chỉ số 0–2 của khung rõ nhất).
- `late` không bao giờ đến từ gói AI: API tự ghi khi quá giờ.

## 6. Thẩm định (`assess`) và kết luận (`Verdict`)

- **Đầu vào:**
  - Từng nhịp với mọi lần thử: tham số, kết quả, S3 key, kết quả kiểm tra nhịp, `capture_meta`, giờ phát và giờ xong theo server.
  - 1–3 ảnh gốc, lời khiếu nại, nhóm.
- Gói AI chọn khung tốt nhất của mỗi nhịp, phủ lưới 4×4, rồi gọi Sonnet với các ảnh có tên `beat_1`–`beat_3` và `reference_1`–`reference_3`. `evidence_images` ghi tên ảnh nào ứng với S3 key nào.
- **6 tín hiệu.** Mỗi tín hiệu có `status`, `weight_pct` (6 trọng số cộng lại bằng 100), `explanation_vi` tối đa 2 câu, và `grid_refs` (ảnh + ô `A1`–`D4`; cột A–D từ trái sang, hàng 1–4 từ trên xuống):

  | `key` | Tín hiệu | Nguồn |
  |---|---|---|
  | `challenge_compliance` | Đáp ứng thử thách | Code, từ kết quả các nhịp |
  | `same_object` | Cùng một vật giữa các nhịp | Mô hình quan sát |
  | `damage_consistency` | Vết hỏng nhất quán và hợp lý | Mô hình quan sát |
  | `reference_match` | Khớp ảnh gốc | Mô hình quan sát. Nhóm (b) đọc ngược: khác ảnh gốc ở đúng điểm người mua nêu thì ủng hộ khiếu nại |
  | `claim_match` | Khớp lời khiếu nại | Mô hình quan sát |
  | `capture_integrity` | Toàn vẹn phiên chụp | Code: lần thử quá giờ, nhãn camera ảo, `hidden_count`, `camera_restarted`, lệch giờ máy và server; cộng quan sát `screen_or_print_visible` |

  `status` gồm `pass` | `fail` | `unclear` | `not_applicable`. Tín hiệu `not_applicable` không tính vào điểm.
- **Điểm:** `trust_score` 0–100 do code tính từ trạng thái và trọng số. A4 chốt trọng số, ngưỡng nhãn và `scoring_version`, rồi ghi công thức vào tài liệu này.
- **Luật cứng (`hard_rules`):**

  | `code` | Điều kiện | Tác động |
  |---|---|---|
  | `challenge_failed` | Có nhịp `failed` (trượt cả 2 lần, kể cả quá giờ) | Không thể `trusted` |
  | `virtual_camera` | Nhãn camera khớp danh sách camera ảo (OBS, ManyCam, ...) | Không thể `trusted` |
  | `screen_detected` | Có dấu hiệu chụp lại màn hình hoặc ảnh in | A4 quyết định mức chặn |

  Schema có luật chỉ ajv kiểm: `hard_rules` chứa `challenge_failed` hoặc `virtual_camera` thì `label` không thể là `trusted`.
- **Hành động đề xuất:** `trusted` → `refund`; `need_more_evidence` → `request_more_evidence`; `suspected_fake` → `human_review`.
- **Tin nhắn trả lời:** `reply_drafts` có sẵn 3 câu theo 3 quyết định (`refund`, `reject`, `request_more_evidence`). Code soạn từ mẫu cố định, điền mã đơn và tên sản phẩm.
- Nhóm (c) không có `Verdict`: API ghi thẳng nhãn `not_photo_verified` vào yêu cầu.

## 7. Bảng đối chiếu nhãn

| Giá trị gửi đi | Trong `docs/plan.md` | Hiển thị cho người bán |
|---|---|---|
| `trusted` | `TRUSTED` | Đáng tin |
| `need_more_evidence` | `NEED_MORE_EVIDENCE` | Cần thêm bằng chứng |
| `suspected_fake` | `SUSPECTED_FAKE` | Nghi giả |
| `not_photo_verified` | Nhãn riêng của nhóm (c) | Chưa xác thực bằng ảnh |
| `status: needs_human` (không phải nhãn) | "Cần người xem" (C3) | Cần người xem |

`verdict_label` chỉ có 3 giá trị đầu. `request_label` (dùng trong hộp yêu cầu) có thêm `not_photo_verified`.

## 8. Luật chỉ ajv kiểm

TS và Pydantic không biểu diễn được 4 luật dưới đây, nên code sinh dữ liệu phải tự bảo đảm. Mỗi luật có một ví dụ không hợp lệ trong `contracts/examples/invalid/`.

| Luật (`$defs`) | Nội dung | Ai bảo đảm |
|---|---|---|
| `classification_group_rule` | (c) không có mẫu nhịp và không có `wrong_item_kind`; (a) và (b) có đúng 3 mẫu; chỉ (b) có `wrong_item_kind` | A2 |
| `challenge_beats_rule` | Nhịp đánh số 1, 2, 3 theo thứ tự; biến thể 1 rồi biến thể 2 | A2 |
| `verdict_signals_rule` | Đủ 6 tín hiệu, mỗi key đúng một lần | A4 |
| `verdict_hard_rules_rule` | Có `challenge_failed` hoặc `virtual_camera` thì không `trusted` | A4 |
