# 07 — Roadmap

Khung thời gian: **28/11 → 02/12/2026**. Đóng băng code **12:00 ngày 02/12**. Mỗi việc có mã, người phụ trách, mức ưu tiên (P0 bắt buộc, P1 nếu kịp) và cổng nghiệm thu đo được.

## 1. Mốc

| Mốc | Ngày | Điều kiện đạt |
|---|---|---|
| M0 Nền móng | 28/11 | Link public có HTTPS; điện thoại mở được camera; 3 hợp đồng (Challenge, CheckStep, Verdict) đã chốt trong `contracts/` |
| M1 Luồng người mua | 29/11 | Một hồ sơ chụp xong trên điện thoại thật, mỗi nhịp có kết quả đạt/không đạt từ AI thật |
| M2 Trọn luồng | 30/11 | Một hồ sơ đi từ QR đến lúc người bán duyệt trên link public; đã chụp xong dữ liệu A6 |
| M3 Ổn định | 01/12 | Chạy tốt trên iOS + Android; 5 phiên đồng thời; đổi hãng LLM bằng biến môi trường vẫn chạy; có kết quả đánh giá A6 |
| M4 Nộp bài | 02/12 | Code đóng băng lúc 12:00; dữ liệu demo đã seed; slide + video xong |

## 2. Danh sách việc

### Chung

| Mã | Việc | Người | Ngày | Mức | Cổng |
|---|---|---|---|---|---|
| X0 | Chốt 3 hợp đồng JSON + sinh type TS/Pydantic | A+B+C | 28/11 | P0 | Schema nằm trong `contracts/`, `pnpm contracts:gen` chạy được, cả hai phía import được |
| X1 | Buổi chụp dữ liệu A6 (70 hồ sơ, 4 lớp) bằng app đã deploy | Cả nhóm | Sáng 30/11 | P0 | Đủ số hồ sơ mỗi lớp (`05` mục 7.1) |
| X2 | Tổng duyệt demo | Cả nhóm | Sáng 02/12 | P0 | Chạy hết kịch bản trong `08` không lỗi |

### A — Lõi AI

| Mã | Việc | Ngày | Mức | Kết quả chính | Cổng |
|---|---|---|---|---|---|
| A1 | Chọn hãng/model bằng số đo (OpenAI và Anthropic, bậc fast/strong) | 26–28/11 | P0 | Model đã chọn, độ trễ, chi phí thật cho một hồ sơ | Mỗi loại cử chỉ (số ngón, đọc mã) đúng ≥ 90% trên 20 ảnh |
| A2 | Bộ sinh thử thách + step-variant | 27–28/11 | P0 | Catalog nhịp, ≥ 60 tổ hợp, test | Unit test: tham số lần thử 2 khác lần 1; seed tái lập được |
| A3 | Chấm từng nhịp (`/v1/steps/check`) | 27–29/11 | P0 | Prompt + schema quan sát + `decide_outcome` + bảng gợi ý + pHash | ≥ 90% đúng trên 60 khung hình; trung vị < 3 giây |
| A4 | Kết luận + công thức điểm (`/v1/verdicts`) | 28–29/11 | P0 | 6 tín hiệu, luật cứng, nhãn, lời nhắn | 100% response qua schema; ≥ 90% giữ nhãn qua 3 lần chạy |
| A5 | Đóng gói AI service vào compose (cùng C) | 29/11 | P0 | Dockerfile arm64, healthcheck, `.env.example` | Chạy trên EC2; đổi `LLM_PROVIDER` rồi restart vẫn chạy |
| A6 | Bộ đánh giá + script | 28–30/11 | P0 | `eval/` với export, chia tập, chạy, báo cáo | Một lệnh ra bảng; holdout 1/3 không dùng khi chỉnh prompt |
| A7 | Nhịp bổ sung theo tín hiệu yếu + trợ lý tra soát | 30/11–01/12 | P1 | `focus_signal` trong generator; `/v1/assistant/answer` | 5/5 thử thách chụp lại nhắm đúng tín hiệu yếu nhất; 10/10 câu trả lời dẫn mã hồ sơ |
| A8 | Số liệu và slide 6–8 | 01–02/12 | P0 | Kiến trúc AI, mô hình đe dọa, kết quả 4 lớp | Mọi con số có `run_id` và log |

### B — Web app

| Mã | Việc | Ngày | Mức | Cổng |
|---|---|---|---|---|
| B1 | Khung app (router, layout, API client sinh từ type), đăng nhập người bán, trang chủ, trang `/demo` | 28–30/11 | P0 | Đăng nhập demo được; `/demo` hiện đủ thông tin khi `DEMO_MODE` |
| B2 | Luồng khách: W-10 (form hồ sơ: mã đơn, email, chọn SKU có tìm kiếm, lý do, mô tả), W-15 (theo dõi + hiện link theo dõi), W-16 (QR chuyển sang điện thoại) | 29/11 | P0 | Từ QR tới lúc tạo hồ sơ trên điện thoại thật; máy tính không có camera thì hiện QR |
| B5 | Màn chụp nhịp W-13, W-14: `getUserMedia` camera sau, đếm ngược theo `serverNow`, chụp từ canvas (JPEG ≤ 1280 px), gửi `CaptureMeta`, hiện kết quả/gợi ý, lần thử 2, nhịp kế tiếp | 29–30/11 | P0 | Xong 4 nhịp trên iPhone Safari và Android Chrome; không có đường nào chọn ảnh từ thư viện; `hiddenCount` đếm đúng |
| B3 | Trang kết luận W-23: ảnh theo nhịp cạnh ảnh chuẩn, 6 thanh tín hiệu, luật cứng, lời nhắn sửa được, 3 nút hành động, nhãn "mã đơn/email chưa xác minh", phân tích lại | 30/11 | P0 | Duyệt được hồ sơ đến trạng thái cuối; hiện đúng `canReshoot` |
| B4 | Người bán: W-21 tổng quan + thẻ cảnh báo lô, W-22 hàng đợi, W-24 sản phẩm & ảnh chuẩn (bật/tắt SKU) | 30/11–01/12 | P0 | Tạo SKU + up ảnh chuẩn; lọc hàng đợi theo trạng thái |
| B6 | Khung chat trợ lý W-26 | 01/12 | P1 | Hỏi đáp được; mã hồ sơ trong câu trả lời là link sang W-23 |

### C — Backend & hạ tầng

| Mã | Việc | Ngày | Mức | Cổng |
|---|---|---|---|---|
| C1 | EC2, Elastic IP, DNS, SG, IAM role, S3, Budgets, Caddy HTTPS, compose, GHCR, CI/CD, DNS cho Resend | 28/11 | P0 | `https://{domain}` mở được trên điện thoại và xin được quyền camera; push lên `main` thì tự deploy |
| C2 | BFF: Prisma schema + migration + seed; auth người bán; catalog SKU (người bán + danh mục công khai cho người mua); tạo hồ sơ + rate limit (BR-02) + token theo dõi; **phiên thử thách** (next-step, hạn giờ, lượt thử, hết hạn); upload frame lên S3; presigned URL | 28–30/11 | P0 | Test e2e: nộp sau hạn + 3 giây bị từ chối; không nhảy cóc nhịp; BR-06, BR-08, BR-09 đúng |
| C3 | Pipeline AI: client gọi AI service (token, timeout, `service_busy`); chấm nhịp đồng bộ; job `verdict` (gom ngữ cảnh, tìm ảnh trùng, lưu, chuyển trạng thái); `llm_calls`; job `batch-alert`; job `email` | 29–30/11 | P0 | Hồ sơ có kết luận trong ≤ 60 giây; AI lỗi → `analysis_failed` rồi phân tích lại được; ảnh trùng giữa hai người mua → `reject` |
| C4 | Demo & vận hành: seed dữ liệu demo, `DEMO_MODE`, `/api/public/demo`, test tải 5 phiên, backup, script export cho A6 | 30/11–02/12 | P0 | `seed --reset` chạy được; 5 phiên đồng thời không lỗi; backup lưu lên S3 |

## 3. Phụ thuộc

```mermaid
flowchart LR
  X0[X0 Hợp đồng] --> A2 & A3 & A4 & B5 & C2 & C3
  C1[C1 Hạ tầng] --> A5 & B5test[B5 test trên điện thoại] & X1
  A2 --> C2
  A3 --> C3
  A4 --> C3
  C2 --> B2 & B5
  C3 --> B3 & B4
  B5 --> X1[X1 Chụp dữ liệu]
  X1 --> A6 --> A8
  A7 --> B6
```

Để không phải chờ nhau:
- B dựng giao diện bằng **mock** sinh từ ví dụ trong `docs/04` (MSW hoặc fixture) trước khi API thật có.
- C dùng **AI service giả** (trả `pass` hoặc kết luận cố định) cho tới khi A5 xong.
- A test bằng ảnh tĩnh + script, không cần bff.

## 4. Kế hoạch theo ngày

| Ngày | A | B | C | Cuối ngày phải có |
|---|---|---|---|---|
| 28/11 | A1 chốt model, A2, X0 | B1 khung app + mock, X0 | C1 toàn bộ, bắt đầu C2 (schema, seed, auth) | M0 |
| 29/11 | A3, A4, A5 | B2, B5 | C2 (tạo hồ sơ, phiên thử thách, upload), C3 (chấm nhịp đồng bộ) | M1 |
| 30/11 | X1 buổi sáng; A6, bắt đầu A7 | B3, B4, B1 trang `/demo` | C3 (verdict, batch alert, email), C4 seed + export A6 | M2 |
| 01/12 | Chạy A6 trên holdout, A7, A8 | Test iOS/Android, sửa UI, B6 nếu kịp | Test tải, thử đổi hãng LLM, backup, sửa lỗi | M3 |
| 02/12 | Hoàn thiện A8 | X2, quay video | X2, đóng băng 12:00, `seed --reset`, kiểm tra chi phí | M4 |

Họp nhanh 15 phút mỗi sáng 9:00 và mỗi tối 21:00: việc đã xong theo cổng, việc đang vướng, quyết định cần chốt.

## 5. Nếu chậm tiến độ — thứ tự cắt giảm

1. B6 + phần trợ lý của A7.
2. Nhịp bổ sung nhắm tín hiệu yếu (A7). Chụp lại dùng bộ nhịp ngẫu nhiên đầy đủ.
3. UI cảnh báo lô (giữ phần tính ở backend, hiện một nhãn đơn giản trên hồ sơ).
4. Toàn bộ email (link theo dõi vẫn hiện trên màn hình; người bán xem hàng đợi).

**Không bao giờ cắt:** HTTPS + deploy public, màn chụp nhịp, chấm nhịp, kết luận + 6 tín hiệu + luật cứng, trang kết luận + 3 hành động, trang `/demo`, số liệu đánh giá A6.
