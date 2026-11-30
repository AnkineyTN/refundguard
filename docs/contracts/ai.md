# Hợp đồng hàm AI

Cập nhật: 01/12/2026 (T03). Nguồn: `docs/plan.md` mục 3.4, 3.4.1, 3.6 và việc A2–A5. Schema nằm ở các file `contracts/{ai-envelope,classification,catalog,challenge,beat-check,verdict,capture-meta,common}.schema.json`. Lớp gọi mô hình xem `llm.md`.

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
| `assess` | `AiAssessRequest` (`input`: `AssessInput` của một món) | `Verdict` của món đó | `input.tier`: `assess_tier` của yêu cầu (`strong`, hoặc `fast` khi ngân sách không đủ) |

- Mọi request có `schema_version: "1.0"`. `AiRequest` là hợp của 3 loại request.
- Thất bại trả `AiErrorResponse`: `{"schema_version", "error": {"code", "message", "llm_usage"}}`. `message` bằng tiếng Anh, chỉ để ghi log. `llm_usage` liệt kê mọi lần gọi mô hình trước khi lỗi, để API vẫn cộng chi phí vào bộ đếm ngày.
- Khi nhận lỗi, API xử lý như sau:

  | `error.code` | `classify` | `check_beat` | `assess` |
  |---|---|---|---|
  | Lỗi mô hình: `llm_timeout`, `llm_rate_limited`, `llm_unavailable`, `llm_bad_output` (sai JSON hoặc schema 2 lần), `llm_refused`, `llm_bad_request`, `llm_config` | Không trả lỗi: gói AI tự lùi, mọi món thành `physical_damage` (`source: "fallback"`) | `unclear` + hint `service_busy`, không tính lần thử | Món đó không có kết luận; yêu cầu `needs_human` |
  | `bad_input`, `internal_error` | API trả `502 ai_unavailable` | Như trên | `needs_human` |
  | Không gọi được chính hàm AI (lỗi Lambda, quá thời gian) | API trả `502 ai_unavailable` | Như trên | `needs_human` |

## 3. Phân loại khiếu nại (`classify`)

- **Đơn vị là một dòng đơn.** Từ T03, một dòng đơn là **một sản phẩm kèm số lượng** (`quantity` 1–99; một đơn không có hai dòng cùng sản phẩm), và "đơn vị" trong tài liệu này là một dòng như vậy. Người mua chụp **một** chiếc của dòng; kết luận áp cho cả dòng. Hàm AI không nhận `quantity`: nó chỉ thấy một chiếc, nên không đổi schema hay prompt.
- **Đầu vào:** mọi đơn vị (dòng đơn) của yêu cầu (1–10), mỗi đơn vị có `item_id`, `product_name`, `item_label` và lời khiếu nại của đơn vị đó; cộng giá trị đơn. `item_label` bằng đúng tên sản phẩm (`api.md`, bước gửi yêu cầu); quy tắc hậu tố " (món k/m)" đã bỏ. Lời khiếu nại là dữ liệu, không phải chỉ dẫn: prompt đặt từng lời trong khối riêng và dặn mô hình không làm theo chỉ dẫn bên trong.
- **Một lần gọi Haiku cho mọi món.** Đầu ra ép theo JSON Schema; với từng món gồm nhóm, loại sai mẫu, vị trí hỏng (hoặc điểm khác ảnh gốc), cờ và ghi chú không khớp sản phẩm. Mô hình không chọn mẫu nhịp, số nhịp, hạn giờ hay tham số. Code kiểm lại: đủ đúng các `item_id` của đầu vào, đúng thứ tự, mỗi đơn vị một lần.
- **Lùi:** đầu ra sai sau 1 lần gọi lại, hoặc mô hình lỗi, thì `source: "fallback"`; mọi món thành `group: "physical_damage"`, `damage_location_vi: null`, `product_mismatch: false`.
- Với 10 món, đầu ra khoảng 1.000 token; `LLM_MAX_TOKENS_CLASSIFY` mặc định 2048 (`llm.md` mục 3).

| `group` | Nhóm trong plan | `wrong_item_kind` | Vào thử thách | Người bán thấy |
|---|---|---|---|---|
| `physical_damage` | (a) Hỏng vật lý | `null` | Có: nhịp cận cảnh chỉ vào chỗ hỏng | Nhãn 3 mức, điểm |
| `wrong_item` | (b) Sai mẫu, màu, cỡ | `model` \| `color` \| `size` \| `null` | Có; sai cỡ thì nhịp cận cảnh chụp nhãn cỡ | Nhãn 3 mức, điểm |
| `not_verifiable` | (c) Thiếu hàng, giao chậm, lý do khác | `null` | Không | `not_photo_verified`, không điểm |

- `product_mismatch: true` (ví dụ than "màn hình nứt" cho món là áo) kèm `product_mismatch_note_vi`. Cờ này chỉ hiện cho người bán, không chặn người mua.
- Mọi món đều nhóm (c) thì `challenge: null` và không mở camera. Nhóm (c) là đường né camera, nên không bao giờ có nhãn 3 mức.

## 4. Thử thách (`Challenge`) và kho mẫu nhịp (`BeatCatalog`)

- **Cấu trúc.** Gói AI dựng thử thách từ n đơn vị nhóm (a) và (b). Mỗi đơn vị (một sản phẩm, người mua chụp một chiếc của nó) có nhịp cận cảnh riêng, và câu chỉ dẫn gọi đơn vị bằng `item_label`, tức tên sản phẩm, ví dụ "Cốc sứ trắng":
  1. Chia các món thành ⌈n/4⌉ nhóm theo thứ tự trong yêu cầu, mỗi nhóm tối đa 4 món, số món giữa các nhóm chênh nhau tối đa 1 (ví dụ 5 món thành 3 + 2).
  2. Mỗi nhóm có 1 nhịp toàn cảnh (`role: overview`: mọi món của nhóm trong một khung, cộng cử chỉ ngón tay), rồi 1 nhịp cận cảnh (`closeup`) cho từng món của nhóm.
  3. Nhịp cuối là nhịp đổi góc (`rotate`) cho một món do gói AI chọn ngẫu nhiên bằng `secrets` trong n món. API chỉ lộ món này khi tới nhịp đó.

  Số nhịp = ⌈n/4⌉ + n + 1: 1 món là 3 nhịp, 4 món là 6, 5 món là 8, 10 món là 14. Schema cho phép 3–15 nhịp.
- Mỗi nhịp có `time_limit_s: 20` và đúng 2 biến thể: lần đầu và lần chụp lại. Mỗi biến thể rút tham số riêng; `item_ids` của nhịp là các đơn vị nó chụp.
- Phần ngẫu nhiên do gói AI rút bằng `secrets`, không phụ thuộc lời khiếu nại. API giữ kín cả thử thách và chỉ lộ từng biến thể khi tới lượt.
- Tham số (`BeatParams`):

  | Khóa | Giá trị | Dùng cho |
  |---|---|---|
  | `fingers` | 1–5 | Giơ ngón tay ở nhịp toàn cảnh |
  | `hand_side` | `left` \| `right` | Tay ở bên trái hay bên phải của các món, nhìn từ camera (bên trái của ảnh là bên trái) |
  | `point_from` | `top` \| `left` \| `right` | Hướng chỉ vào chỗ hỏng hoặc nhãn cỡ |
  | `rotate` | `left` \| `right` | Hướng xoay món ở nhịp đổi góc |
  | `code` | 3 chữ số | Mã viết tay, chỉ ở nhịp toàn cảnh đầu tiên, khi `order_value_vnd` ≥ `HIGH_VALUE_ORDER_VND` (mặc định 1.000.000đ); khi đó `code_required: true` |

- **Chọn mẫu nhịp do code làm, không phải mô hình.** Mỗi nhịp lấy mẫu có đúng `role`. Nhịp cận cảnh của món có `wrong_item_kind` thì lấy mẫu khớp loại đó nếu kho có (ví dụ `size_label` cho `size`); còn lại lấy mẫu mặc định của `role` (`wrong_item_kind: null`): `overview_fingers` (số ngón và bên), `closeup_point` (hướng chỉ), `rotate_view` (hướng xoay).
- Với 1 món, phần ngẫu nhiên cho 5 × 2 × 3 × 2 = 60 tổ hợp. Mỗi món thêm nhân 3 (hướng chỉ), mỗi nhóm toàn cảnh thêm nhân 10, và việc chọn món đổi góc nhân thêm n.
- Kho mẫu (`catalog.schema.json`) có tối đa 10 mẫu. Mỗi mẫu gồm `id`, `role`, `wrong_item_kind`, `random_params`, `instruction_vi`, `must_see_en`, `measured_accuracy_pct`. Mẫu nào A1 đo dưới 90% thì không vào kho.
- `instruction_vi` dùng các chỗ trống `{fingers}`, `{hand_side_vi}`, `{point_from_vi}`, `{rotate_vi}`, `{damage_location_vi}`, `{product_name}` (cận cảnh, đổi góc) và `{product_names}` (toàn cảnh); hai chỗ trống này nhận `item_label` của đơn vị, nay bằng tên sản phẩm. `code_instruction_vi` là phần nối thêm, có chỗ trống `{code}`.
- Bộ sinh (A2) bảo đảm thứ tự: nhịp toàn cảnh của một nhóm đứng ngay trước các nhịp cận cảnh của nhóm đó, và nhịp đổi góc đứng cuối. Luật ajv ở mục 8 chỉ kiểm được một phần.
- `beat_role: extra` là nhịp bổ sung (P1), không nằm trong thử thách ban đầu; kho chưa có mẫu cho vai này.
- Nội dung kho do A2 viết, ở `services/ai/app/challenge/catalog.json`.

## 5. Kiểm tra nhịp (`check_beat`)

- **Đầu vào:**
  - `role`, 3 S3 key của lần thử, chỉ dẫn và tham số của lần thử đó;
  - `items`: mọi đơn vị của nhóm với nhịp toàn cảnh (tối đa 4), hoặc đúng một đơn vị với nhịp cận cảnh và đổi góc; mỗi đơn vị kèm `item_id`, `product_name`, `item_label`, nhóm, loại sai mẫu, vị trí hỏng. Nhịp toàn cảnh phải thấy một chiếc của mỗi sản phẩm trong nhóm (không đòi thấy mọi chiếc của dòng có `quantity` lớn hơn 1);
  - `compare_frame_key`: với nhịp cận cảnh là khung tốt nhất của nhịp toàn cảnh cùng nhóm; với nhịp đổi góc là khung tốt nhất của nhịp cận cảnh của món đó; với nhịp toàn cảnh là `null`.
- **Gọi Haiku** với tối đa 2 khung của lần thử, cộng khung để so khi có. Mô hình trả `BeatObservations`: chất lượng từng khung, có thấy mọi món không, có thấy tay, số ngón, bên, hướng chỉ, chỗ hỏng, góc đã đổi chưa, có cùng vật với khung để so không (`same_object_as_compare`), mã đọc được, nhãn cỡ, dấu hiệu chụp lại màn hình. Trường nào không áp dụng thì là `null`.
- **Code quyết định** `outcome` (`pass` | `fail` | `unclear`), `hint_code` và `hint_vi` (câu cố định theo `hint_code`, không do mô hình viết), và `best_frame_index` (chỉ số 0–2 của khung rõ nhất).
- `late` không bao giờ đến từ gói AI: API tự ghi khi quá giờ.

## 6. Thẩm định (`assess`) và kết luận (`Verdict`)

- **Mỗi đơn vị nhóm (a) hoặc (b) có một lần gọi `assess` riêng**, với `AssessInput` của đơn vị đó. Đơn vị là một dòng đơn (một sản phẩm); ảnh chụp là một chiếc của sản phẩm, và `Verdict` áp cho cả dòng, tức cả `quantity`:
  - đơn vị: `item_id`, `product_name`, `item_label`, nhóm, loại sai mẫu, vị trí hỏng, lời khiếu nại; cộng mã đơn, để soạn tin nhắn;
  - 2–3 nhịp của món: nhịp toàn cảnh của nhóm chứa món, nhịp cận cảnh của món, và nhịp đổi góc nếu server chọn món đó. Mỗi nhịp có mọi lần thử: tham số, kết quả, S3 key, kết quả kiểm tra nhịp, `capture_meta`, giờ phát và giờ xong theo server;
  - 1–3 ảnh gốc của sản phẩm;
  - `sibling_closeup_keys`: khung cận cảnh tốt nhất của tối đa 3 đơn vị khác cùng sản phẩm trong yêu cầu. Trường này **giữ trong hợp đồng nhưng từ T03 luôn là `[]`**, vì một đơn không còn hai dòng cùng sản phẩm; người mua chỉ chụp một chiếc cho cả dòng, nên không còn trường hợp chụp một vật hai lần để đòi hoàn hai chiếc. Khi `sibling_closeup_keys` rỗng, ảnh `sibling_*` không có và luật `duplicate_unit` không bao giờ bật.
- Gói AI chọn khung tốt nhất của mỗi nhịp, phủ lưới 4×4, rồi gọi Sonnet với các ảnh có tên `overview`, `closeup`, `rotate` (khi có), `reference_1`–`reference_3` và `sibling_1`–`sibling_3` (khi có). `evidence_images` ghi tên ảnh nào ứng với S3 key nào.
- Kết quả là một `Verdict` cho đơn vị đó (có `item_id`); mọi đơn vị dùng cùng schema. Món nhóm (c) không có `Verdict`: API ghi thẳng nhãn `not_photo_verified` cho món.
- **6 tín hiệu.** Mỗi tín hiệu có `status`, `weight_pct` (6 trọng số cộng lại bằng 100), `explanation_vi` tối đa 2 câu, và `grid_refs` (ảnh + ô `A1`–`D4`; cột A–D từ trái sang, hàng 1–4 từ trên xuống):

  | `key` | Tín hiệu | Nguồn |
  |---|---|---|
  | `challenge_compliance` | Đáp ứng thử thách | Code, từ kết quả các nhịp của món |
  | `same_object` | Cùng một vật giữa các nhịp | Mô hình quan sát |
  | `damage_consistency` | Vết hỏng nhất quán và hợp lý | Mô hình quan sát |
  | `reference_match` | Khớp ảnh gốc | Mô hình quan sát. Nhóm (b) đọc ngược: khác ảnh gốc ở đúng điểm người mua nêu thì ủng hộ khiếu nại |
  | `claim_match` | Khớp lời khiếu nại | Mô hình quan sát |
  | `capture_integrity` | Toàn vẹn phiên chụp | Code: lần thử quá giờ, nhãn camera ảo, `hidden_count`, `camera_restarted`, lệch giờ máy và server; cộng quan sát `screen_or_print_visible` |

  `status` gồm `pass` | `fail` | `unclear` | `not_applicable`. Tín hiệu `not_applicable` không tính vào điểm.
- **Điểm** (`scoring_version` = `scoring-v3`): `trust_score` 0–100 là hàm thuần của 6 trạng thái tín hiệu, do `services/ai/app/assess/scoring.py` tính. Các luật cứng chỉ tác động lên nhãn, không lên điểm. Mô hình không cho điểm và không chọn nhãn.

  | `key` | Trọng số (`weight_pct`) |
  |---|---|
  | `challenge_compliance` | 25 |
  | `same_object` | 15 |
  | `damage_consistency` | 15 |
  | `reference_match` | 15 |
  | `claim_match` | 20 |
  | `capture_integrity` | 10 |

  - Mỗi tín hiệu được tính theo tỷ lệ trọng số: `pass` 100%, `unclear` 50%, `fail` 0%. Tín hiệu `not_applicable` bỏ khỏi cả tử số lẫn mẫu số, nên các trọng số còn lại tự quy về 100; `weight_pct` vẫn ghi trọng số công khai của nó.
  - `trust_score` = tổng (trọng số × tỷ lệ) / tổng trọng số của các tín hiệu được tính, làm tròn nửa lên. Không có tín hiệu nào được tính thì điểm là 0.
  - `challenge_compliance` (code): `pass` khi mọi nhịp của món có ít nhất một lần thử `pass`; ngược lại `fail`. Không có `unclear`.
  - `capture_integrity` (code): `fail` khi nhãn camera khớp danh sách camera ảo (`VIRTUAL_CAMERA_PATTERNS`, so khớp không phân biệt hoa thường: `obs`, `manycam`, `xsplit`, `splitcam`, `snap camera`, `camo`, `ndi`, `droidcam`, `iriun`, `epoccam`, `vcam`, `mmhmm`, `streamlabs`, `webcamoid`, `v4l2loopback`, `unity video capture`, `virtual cam`, `virtual camera`, `virtual webcam`; mỗi mẫu khớp theo từ nguyên vẹn, nên "Virtual Reality Headset" không khớp), hoặc có dấu hiệu chụp lại màn hình hay ảnh in (quan sát `screen_or_print_visible` của lời gọi `assess`, hoặc của kiểm tra nhịp ở lần thử có khung hình). Còn lại là `unclear` khi có một trong: từ 2 lần thử quá giờ trở lên, tổng `hidden_count` từ 2 trở lên, `camera_restarted`, giờ máy lệch giờ server quá 60 giây (so `beat_shown_at_client` với `issued_at`), lần thử có khung hình mà thiếu `capture_meta`. Không có điều nào thì `pass`.
  - `same_object` là `not_applicable` khi món có đúng 1 ảnh chụp. `damage_consistency` là `not_applicable` với nhóm (b). Không có ảnh chụp nào thì không gọi mô hình: `same_object`, `reference_match`, `claim_match` và (nhóm (a)) `damage_consistency` là `unclear`, với lời giải thích "Chưa có ảnh chụp nào để đối chiếu".
  - Nhóm (b) đọc ngược `reference_match`: mô hình trả "giống ảnh gốc ở điểm người mua nêu" (`yes`) thì tín hiệu là `fail`, "khác" (`no`) thì là `pass`. Nhóm (a) đọc xuôi.
  - **Nhãn**, xét theo thứ tự:
    1. Có luật cứng `virtual_camera`: `suspected_fake`.
    2. Không có khung hình nào được chụp: tối đa `need_more_evidence`. Không có ảnh chưa phải căn cứ là giả.
    3. Điểm dưới 45: `suspected_fake`.
    4. Có luật cứng `challenge_failed`, `screen_detected` hoặc `duplicate_unit`, hoặc có tín hiệu `fail`, hoặc điểm dưới 80: `need_more_evidence`.
    5. Nhóm (b) mà `reference_match` khác `pass`: tối đa `need_more_evidence`. Ảnh gốc là căn cứ riêng duy nhất cho khiếu nại nhóm (b), và màu dễ ra "chưa rõ" vì ánh sáng, nên chưa đủ để "Đáng tin". Luật này chỉ đổi nhãn, điểm vẫn tính như cũ.
    6. Còn lại: `trusted`.

  Vì vậy `trusted` đòi hỏi điểm từ 80, không tín hiệu `fail`, không luật cứng nào, và với nhóm (b) thì `reference_match` là `pass`. `screen_detected` và `duplicate_unit` chặn `trusted` như hai luật kia nhưng không tự đẩy nhãn xuống `suspected_fake`; nhãn đó chỉ do điểm hoặc camera ảo quyết định. `duplicate_unit` không đẩy xuống `suspected_fake` vì quan sát "cùng một vật" của mô hình chưa đủ chắc để kết luận gian lận (người mua có thể chụp nhầm cùng một đơn vị hai lần), nên để người bán xem lại. Luật chỉ bật khi mô hình trả `yes`; `no` hoặc `unclear` thì không bật, và món không có `sibling_*` thì không hỏi mô hình câu này (từ T03 mọi món đều không có). Đổi trọng số, ngưỡng hay luật nhãn thì đổi `scoring_version`.
- **Luật cứng (`hard_rules`):**

  | `code` | Điều kiện | Tác động |
  |---|---|---|
  | `challenge_failed` | Có nhịp của món `failed` (trượt cả 2 lần, kể cả quá giờ) | Không thể `trusted` |
  | `virtual_camera` | Nhãn camera khớp danh sách camera ảo (OBS, ManyCam, ...) | Luôn `suspected_fake` |
  | `duplicate_unit` | Khung cận cảnh của đơn vị này cho thấy cùng một vật với một đơn vị khác cùng sản phẩm (`sibling_*`); từ T03 không bao giờ bật, vì `sibling_*` luôn rỗng | Không thể `trusted`, không tự đẩy xuống `suspected_fake` (xem mục **Điểm**) |
  | `screen_detected` | Có dấu hiệu chụp lại màn hình hoặc ảnh in | Không thể `trusted`, không tự đẩy xuống `suspected_fake` |

  Schema có luật chỉ ajv kiểm: `hard_rules` chứa bất kỳ luật nào trong bảng thì `label` không thể là `trusted`.
- **Hành động đề xuất:** `trusted` → `refund`; `need_more_evidence` → `request_more_evidence`; `suspected_fake` → `human_review`.
- **Tin nhắn trả lời:** `reply_drafts` của từng món có sẵn 3 câu theo 3 quyết định (`refund`, `reject`, `request_more_evidence`). Code soạn từ mẫu cố định, điền mã đơn và tên món.
- Nhãn của cả yêu cầu là nhãn tệ nhất trong các món, do API tính (`api.md` mục 5).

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

TS và Pydantic không biểu diễn được các luật dưới đây, nên code sinh hoặc nhận dữ liệu phải tự bảo đảm. Mỗi luật có một ví dụ không hợp lệ trong `contracts/examples/invalid/`.

| Luật | Nội dung | Ai bảo đảm |
|---|---|---|
| `classification_item_rule` | Chỉ món nhóm (b) có `wrong_item_kind` | A2 |
| `challenge_beats_rule` | Nhịp đánh số 1..n theo thứ tự; nhịp 1 là toàn cảnh; đúng một nhịp đổi góc; nhịp cận cảnh và đổi góc chỉ có một món; biến thể 1 rồi biến thể 2 | A2 |
| `verdict_signals_rule` | Đủ 6 tín hiệu, mỗi key đúng một lần | A4 |
| `verdict_hard_rules_rule` | Có `challenge_failed`, `virtual_camera`, `screen_detected` hoặc `duplicate_unit` thì không `trusted` | A4 |

Có các luật mà cả schema cũng không diễn tả được, nên chỉ code bảo đảm:

- Nhịp đổi góc là nhịp cuối; các nhịp cận cảnh của một nhóm đứng ngay sau nhịp toàn cảnh của nhóm đó (A2).
- `classification.items` khớp `item_id` và thứ tự của đầu vào (A2).
- `items` của `BuyerRequestCreate` và của `DecisionRequest` không lặp `item_id` (C2c, C3).
