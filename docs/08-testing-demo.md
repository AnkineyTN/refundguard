# 08 — Kiểm thử & Demo

## 1. Chiến lược kiểm thử

| Tầng | Công cụ | Phạm vi bắt buộc |
|---|---|---|
| Unit — AI | pytest | `generator` (luật sinh, tổ hợp, tham số lần thử 2, seed), `decide_outcome` theo từng kind, `signals`, `hard_rules`, tính điểm và nhãn. Không gọi LLM (dùng fixture quan sát) |
| Unit — BFF | Jest | Máy trạng thái hồ sơ/thử thách/nhịp, kiểm hạn giờ (đồng hồ giả), rate limit tạo hồ sơ, chuẩn hóa mã đơn, object của `contracts/` đi qua nguyên vẹn (snake_case), phân loại ảnh trùng |
| Tích hợp — BFF | Jest + Testcontainers (Postgres, Redis) + AI service giả | Toàn bộ API người mua; job `verdict` với AI giả; `analysis_failed` → phân tích lại |
| Hợp đồng | Kiểm JSON Schema | Ví dụ trong `docs/04` qua được schema; response thật của AI service qua schema (chạy trong CI với fixture) |
| Web | Vitest + Testing Library | Đồng hồ đếm ngược theo `serverNow`, xử lý `next`, phát hiện thiết bị không có camera |
| E2E | Playwright (máy tính, camera giả bằng `--use-fake-device-for-media-stream`) | Luồng khách đến "Đã gửi"; luồng người bán duyệt |
| Thiết bị thật | Thủ công | Bảng thiết bị ở mục 3 |
| Chất lượng AI | `eval/` (A6) | `05` mục 7 |

## 2. Kịch bản E2E chính

| Mã | Kịch bản | Kỳ vọng |
|---|---|---|
| E-01 | Mở link shop demo → nhập mã đơn + email → chọn SKU → tạo hồ sơ `damaged` → 4 nhịp đều đạt | `analyzing` → `awaiting_review` trong ≤ 60 giây; người bán thấy nhãn `accept` |
| E-02 | Nhịp 0 sai mã cả 2 lần | Nhịp `failed`, vẫn sang nhịp 1; kết luận có `code_step_failed`, nhãn không phải `accept` |
| E-03 | Nộp khung hình sau hạn + 4 giây | HTTP 422 `STEP_DEADLINE_EXCEEDED`, frame `late`, phát lại nhịp với tham số mới |
| E-04 | Gọi `next-step` hai lần liên tiếp | Lần 2 trả lại đúng nhịp đó, `attempts` không tăng |
| E-05 | Bỏ dở 16 phút rồi quay lại | Thử thách `expired`; bắt đầu thử thách mới được; `challengesUsed` tăng |
| E-06 | Người bán "Yêu cầu chụp lại" 2 lần | Lần thứ 3 không còn nút (BR-13); người mua nhận email kèm link |
| E-07 | Hai hồ sơ khác nhau (cùng hoặc khác email) nộp cùng một khung hình | Hồ sơ sau có `duplicate_across_requests`, nhãn `reject` |
| E-08 | 3 người mua, cùng SKU, cùng loại lỗi, ảnh khác nhau | Tạo cảnh báo lô; điểm từng hồ sơ không đổi |
| E-09 | Tạo lại hồ sơ cùng mã đơn + cùng SKU khi hồ sơ cũ còn mở; rồi vượt ngưỡng rate limit | `REQUEST_ALREADY_OPEN` kèm mã hồ sơ cũ; sau đó `RATE_LIMITED` |
| E-10 | AI service bị tắt khi đang chấm nhịp | Người mua thấy `service_busy`, không mất lượt; bật lại thì chấm tiếp được |
| E-11 | SKU không có ảnh chuẩn | `reference_match` là `skipped`, `low_confidence=true` |
| E-12 | Mở `/s/demo-shop` trên máy tính không có camera | Hiện QR để mở trên điện thoại |

## 3. Thiết bị cần thử

| Thiết bị | Trình duyệt | Ghi chú |
|---|---|---|
| iPhone (iOS 17+) | Safari | Nhãn camera có thể rỗng; kiểm tra lời nhắc cấp quyền; chụp bằng camera sau |
| iPhone | Mở link trong app Gmail (trình duyệt nhúng) | Nếu camera không chạy → hướng dẫn "Mở bằng Safari" |
| Android (tầm trung) | Chrome | Thời gian upload trên 4G |
| Laptop không có webcam | Chrome | QR chuyển sang điện thoại |
| Laptop có webcam | Chrome | Cho phép dùng; `deviceIsMobile=false` |
| Laptop + OBS Virtual Camera | Chrome | Phải kích hoạt `virtual_camera` |

## 4. Kịch bản gian lận cần demo được

| Kịch bản | Cơ chế chặn | Kết quả mong đợi |
|---|---|---|
| Đưa ảnh có sẵn lên màn hình máy khác rồi chụp lại | `screen_bezel_visible` khi chấm nhịp; giảm `capture_integrity` | Nhịp `fail` kèm gợi ý; nhãn không phải `accept` |
| Chuẩn bị sẵn ảnh có mã giả | Mã do server sinh lúc phát nhịp, có hạn | `code_mismatch` → `code_step_failed` |
| Đổi sang sản phẩm khác giữa các nhịp | Q1 `same_object=no` | `object_mismatch`, chặn ở `review` |
| Dùng lại khung hình của một hồ sơ khác | pHash + SQL tìm ảnh trùng | `duplicate_across_requests` → `reject` |
| Camera ảo phát video có sẵn | Nhãn camera khớp regex + nhịp ngón tay/mã cần phản hồi trực tiếp | `virtual_camera`, chặn ở `review` |
| Khai "hỏng" nhưng ảnh không thấy lỗi | Q3 + quan sát lúc chấm nhịp | `no_defect_visible`, chặn ở `review` |

## 5. Kịch bản demo (5–7 phút)

1. **Bài toán (30 giây):** gian lận ảnh hoàn tiền; vì sao "phát hiện ảnh AI" không phải là lời giải.
2. **Người bán thiết lập (30 giây):** tổng quan, sản phẩm có ảnh chuẩn, QR của shop.
3. **Khiếu nại thật (2 phút, điện thoại chiếu lên màn hình):** quét QR → nhập mã đơn + email → chọn sản phẩm và "Hàng lỗi" → 4 nhịp, trong đó cố ý giơ sai số ngón tay một lần để thấy phản hồi tức thì và lần thử thứ 2 với tham số mới.
4. **Người bán duyệt (1 phút):** hàng đợi → trang kết luận: ảnh theo nhịp cạnh ảnh chuẩn, 6 tín hiệu, tín hiệu yếu nhất, lời nhắn soạn sẵn → Chấp nhận.
5. **Thử gian lận (1 phút):** một hồ sơ chuẩn bị trước, chụp lại ảnh trên màn hình (hoặc dùng lại khung hình) → luật cứng + nhãn `reject`.
6. **Lỗi theo lô (30 giây):** thẻ cảnh báo với 3 hồ sơ cùng loại lỗi — hệ thống bảo vệ cả khách thật.
7. **Số liệu (1 phút, slide 6–8):** kết quả 4 lớp trên holdout, độ trễ, chi phí cho một hồ sơ, kèm `run_id`.

Chuẩn bị sẵn: video quay toàn bộ kịch bản (phòng mạng hỏng), 2 điện thoại đã sạc, dữ liệu seed mới, hai hồ sơ gian lận và cảnh báo lô đã tạo trước.

## 6. Nội dung trang `/demo` cho giám khảo

- Một đoạn giới thiệu sản phẩm.
- **Thử vai người mua:** mở link/QR shop demo trên điện thoại; nhập mã đơn bất kỳ (ví dụ `DEMO-001`) và email của bạn; chọn một sản phẩm trong danh mục demo; chuẩn bị giấy và bút. Link theo dõi hiện ngay trên màn hình.
- **Thử vai người bán:** tài khoản demo + nút "Đăng nhập nhanh".
- **Gợi ý thử gian lận:** giơ sai số ngón tay; chụp ảnh sản phẩm hiển thị trên màn hình máy khác.
- **Lưu ý:** dùng điện thoại; cho phép camera; email thông báo có thể nằm trong thư mục Spam, nhưng link theo dõi luôn hiện trên màn hình.

## 7. Danh sách kiểm tra trước buổi chấm

- [ ] `DEMO_MODE=true`; đã chạy `seed --reset`; hồ sơ demo gian lận và cảnh báo lô đã tạo trước.
- [ ] Luồng E-01 chạy được trên iPhone và Android ngay trên link public.
- [ ] API key LLM của production còn hạn mức; đã đặt giới hạn chi tiêu.
- [ ] AWS Billing: credit còn đủ; Budgets đang bật.
- [ ] Backup DB mới nhất đã nằm trên S3.
- [ ] Chứng chỉ HTTPS hợp lệ; `/api/health` trả `ok`.
- [ ] Video dự phòng và slide có số liệu kèm `run_id`.
