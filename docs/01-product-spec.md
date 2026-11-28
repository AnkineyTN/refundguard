# 01 — Đặc tả sản phẩm

Tài liệu này mô tả **hành vi** của hệ thống: luồng, màn hình, luật nghiệp vụ, tiêu chí chấp nhận. Chi tiết kỹ thuật nằm ở `02`–`06`.

> **Phạm vi MVP (D15):** người bán chỉ cần danh mục SKU + ảnh chuẩn. **Không có OTP, không có danh sách đơn.** Mã đơn và email do người mua nhập và chưa được xác minh. Các tính năng để phiên bản sau được đánh dấu *(sau MVP)*.

## 1. Người dùng

| Vai trò | Cách vào | Mục tiêu |
|---|---|---|
| Người bán | Đăng nhập email + mật khẩu (tài khoản demo seed sẵn) | Thiết lập một lần, duyệt hồ sơ nhanh và đúng |
| Người mua (khách) | QR/link của shop → nhập mã đơn + email; hoặc link theo dõi (hiện trên màn hình và gửi qua email) | Gửi bằng chứng nhanh, biết kết quả |
| Giám khảo | Trang `/demo` | Thử cả hai vai trong vài phút |

## 2. Luồng chính

### 2.1 Người bán thiết lập (một lần)

1. Đăng nhập → trang tổng quan.
2. **Sản phẩm:** tạo SKU (mã, tên, mô tả), up 3–5 ảnh chuẩn bằng file.
3. **QR của shop:** xem và tải QR trỏ tới `https://{domain}/s/{shopSlug}`.

*(sau MVP)* Danh sách đơn hàng: thêm tay, import CSV, đồng bộ từ sàn.

### 2.2 Người mua tạo hồ sơ và chụp

1. Mở `/s/{shopSlug}` (từ QR). Shop được xác định từ link. Nếu là máy tính không có camera → hiện QR của chính trang để mở tiếp trên điện thoại (BR-01).
2. **Form hồ sơ (một màn hình):**
   - Mã đơn (bắt buộc, chưa xác minh — BR-03).
   - Email liên hệ (bắt buộc, chưa xác minh — dùng để gửi link theo dõi và kết quả).
   - Chọn **một** sản phẩm từ danh mục của shop (có ô tìm theo tên/SKU, kèm ảnh thu nhỏ).
   - Chọn **lý do** (BR-05) và viết mô tả (≤ 500 ký tự).
3. Gửi form → hồ sơ được tạo ở trạng thái `draft`. Màn hình hiện **link theo dõi** (nút sao chép) và hệ thống gửi link đó qua email. Trình duyệt nhận phiên người mua cho hồ sơ này (BR-15).
4. Màn giới thiệu: số nhịp, chuẩn bị giấy + bút, cho phép camera. Bấm **"Bắt đầu chụp"**. Chỉ lúc này thử thách mới được sinh.
5. Với mỗi nhịp:
   - Hiện hướng dẫn + đồng hồ đếm ngược. Thời hạn tính từ lúc server phát nhịp (BR-07).
   - Người mua bấm **Chụp** → khung hình gửi lên → kết quả trong vài giây: **Đạt** (sang nhịp sau), **Chưa đạt / Chưa rõ** (hiện gợi ý, cho chụp lại lần 2 với tham số mới), **Quá hạn**.
   - Sau 2 lần mà không đạt, nhịp đó ghi **không đạt** và vẫn chuyển sang nhịp sau (BR-08).
6. Sau nhịp cuối: màn "Đã gửi" kèm link theo dõi. Hệ thống phân tích ở nền.

*(sau MVP)* Xác thực email bằng OTP; đối chiếu mã đơn + email với danh sách đơn; chỉ hiện các sản phẩm có trong đơn.

### 2.3 Người bán duyệt

1. Nhận email "Có hồ sơ chờ duyệt" (khi kết luận đã sẵn sàng).
2. **Hàng đợi tra soát:** lọc theo trạng thái; mỗi dòng có mã hồ sơ, mã đơn (do người mua nhập), sản phẩm, lý do, điểm, nhãn gợi ý, cờ (lỗi theo lô, luật cứng, độ tin cậy thấp).
3. **Trang kết luận:**
   - Thông tin người mua nhập: mã đơn + email, kèm nhãn **"Chưa xác minh"**.
   - Ảnh của người mua theo từng nhịp, đặt cạnh ảnh chuẩn.
   - Thanh điểm cho 6 tín hiệu; tín hiệu yếu nhất được làm nổi bật.
   - Luật cứng đã kích hoạt; loại lỗi + vị trí lỗi; mô tả của người mua.
   - Lời nhắn soạn sẵn cho người mua (sửa được).
4. Hành động:
   - **Chấp nhận** → hồ sơ `accepted`, email cho người mua.
   - **Yêu cầu chụp lại** (còn lượt) → `reshoot_requested`, email cho người mua kèm link theo dõi.
   - **Từ chối** → `rejected`, email cho người mua.
   - Nếu phân tích lỗi: nút **"Phân tích lại"**.

Người bán tự đối chiếu mã đơn với hệ thống bán hàng của mình nếu cần. *(sau MVP)* nút "Xác nhận đơn".

### 2.4 Chụp lại

Người mua mở link theo dõi → trạng thái "Người bán yêu cầu chụp lại" → **"Bắt đầu chụp"** → thử thách mới (bộ nhịp và tham số mới). P1: nhịp được chọn để nhắm vào tín hiệu yếu nhất của lần trước.

### 2.5 Cảnh báo lỗi theo lô

Khi đủ điều kiện (BR-12), các hồ sơ liên quan có nhãn "Có thể lỗi theo lô · N hồ sơ/7 ngày", và trang tổng quan của người bán có thẻ cảnh báo. Người bán chọn **Xác nhận lỗi lô** hoặc **Bỏ qua**.

### 2.6 Giám khảo dùng thử (`/demo`)

Trang tĩnh, chỉ hiện khi `DEMO_MODE=true`, gồm:
- Tài khoản người bán demo và nút đăng nhập nhanh.
- QR/link shop demo.
- Hướng dẫn người mua: nhập mã đơn bất kỳ (ví dụ `DEMO-001`), email của bạn, chọn một sản phẩm trong danh mục demo.
- Kịch bản gợi ý: một lần chụp thật và một lần thử gian lận (ví dụ cố tình sai số ngón tay).
- Lưu ý: dùng điện thoại; chuẩn bị giấy và bút; link theo dõi hiện ngay trên màn hình, email có thể nằm trong thư mục Spam.

## 3. Danh sách màn hình

| Mã | Màn hình | Vai | Phụ trách |
|---|---|---|---|
| W-01 | Trang chủ giới thiệu ngắn + link `/demo` | Chung | B1 |
| W-02 | `/demo` — Dùng thử | Giám khảo | B1 |
| W-10 | `/s/:shopSlug` — Form hồ sơ: mã đơn, email, chọn sản phẩm, lý do, mô tả | Người mua | B2 |
| W-13 | Giới thiệu thử thách + xin quyền camera | Người mua | B5 |
| W-14 | Màn chụp nhịp (camera, hướng dẫn, đếm ngược, kết quả, gợi ý) | Người mua | B5 |
| W-15 | Đã gửi / theo dõi trạng thái (`/r/:requestCode`) | Người mua | B2 |
| W-16 | Chuyển sang điện thoại (QR) khi không có camera | Người mua | B2 |
| W-20 | Đăng nhập người bán | Người bán | B1 |
| W-21 | Tổng quan (số hồ sơ theo trạng thái, thẻ cảnh báo lô, QR shop) | Người bán | B4 |
| W-22 | Hàng đợi tra soát | Người bán | B4 |
| W-23 | Trang kết luận hồ sơ | Người bán | B3 |
| W-24 | Sản phẩm & ảnh chuẩn | Người bán | B4 |
| W-26 | Trợ lý tra soát (chat) — P1 | Người bán | B6 |

*(sau MVP)* W-11 Nhập OTP · W-25 Đơn hàng (danh sách, thêm, import CSV).

## 4. Luật nghiệp vụ

| Mã | Luật |
|---|---|
| BR-01 | Luồng chụp yêu cầu `navigator.mediaDevices.getUserMedia`. Nếu không có thiết bị `videoinput`, hoặc người dùng từ chối quyền, hiện W-16 (QR của URL hiện tại + hướng dẫn cấp quyền). Có camera ngoài trên máy tính thì cho dùng. |
| BR-02 | Chống tạo hồ sơ hàng loạt (vì MVP không có OTP): tối đa `REQUEST_RATE_PER_IP_HOUR` hồ sơ/giờ/IP (mặc định 30, đủ cho nhiều giám khảo dùng chung một mạng) và `REQUEST_RATE_PER_EMAIL_HOUR` hồ sơ/giờ/email (mặc định 5); vượt → `RATE_LIMITED`. |
| BR-03 | Mã đơn: 3–40 ký tự, được chuẩn hóa (bỏ khoảng trắng hai đầu, viết hoa) rồi lưu vào `order_code`. Email: kiểm tra định dạng, lưu chữ thường. Cả hai **không** được đối chiếu với dữ liệu nào trong MVP. |
| BR-04 | Mọi hồ sơ trong MVP đều hiển thị cho người bán là "Mã đơn do người mua nhập, chưa xác minh". |
| BR-05 | Lý do: `damaged` (hàng lỗi/hư hỏng), `wrong_item` (giao sai hàng), `missing_parts` (thiếu hàng/phụ kiện), `not_as_described` (không đúng mô tả). |
| BR-06 | Mỗi hồ sơ = một sản phẩm. Mỗi bộ (shop, mã đơn đã chuẩn hóa, sản phẩm) chỉ có một hồ sơ đang mở; tạo trùng → `REQUEST_ALREADY_OPEN` kèm mã hồ sơ đang mở. |
| BR-07 | Mỗi nhịp có `time_limit_s` do AI service quy định (mặc định 20 giây; nhịp viết mã 60 giây). Server chấp nhận khung hình nếu `received_at ≤ deadline_at + UPLOAD_GRACE_S` (mặc định 3 giây). Trễ hơn → lần thử bị ghi `late` và không gửi cho AI. |
| BR-08 | Tối đa 2 lần thử mỗi nhịp. Lần thử 2 được phát với **tham số mới** (mã mới, số ngón mới). Hết 2 lần mà không đạt → nhịp `failed`, chuyển sang nhịp sau. Không được nhảy cóc: chỉ phát nhịp sau khi nhịp hiện tại đã `passed` hoặc `failed`. |
| BR-09 | Thử thách hết hạn nếu 15 phút không có hoạt động → `expired`. Người mua được bắt đầu thử thách mới. Tối đa 3 thử thách mỗi hồ sơ, tính cả lần chụp lại do người bán yêu cầu. |
| BR-10 | Khi nhịp cuối kết thúc, thử thách `completed` và hồ sơ chuyển `analyzing`; job kết luận vào hàng đợi. Lỗi sau 3 lần thử lại → `analysis_failed`. |
| BR-11 | Nhãn gợi ý: điểm ≥ 80 → `accept`; 50–79 → `review`; < 50 → `reject`; sau đó áp luật cứng (xem `05`). Quyết định cuối thuộc người bán. |
| BR-12 | Cảnh báo lỗi theo lô: cùng người bán + SKU + `defect_type`; ≥ 3 hồ sơ trong 7 ngày; ≥ 3 **mã đơn khác nhau**; không có ảnh trùng giữa các hồ sơ đó; không hồ sơ nào dính luật cứng. Cảnh báo **không** thay đổi điểm. |
| BR-13 | "Yêu cầu chụp lại" chỉ hiện khi hồ sơ còn lượt thử thách (BR-09). |
| BR-14 | Ảnh chuẩn: nếu SKU chưa có ảnh chuẩn khi phân tích, tín hiệu `reference_match` bị bỏ và kết luận mang cờ `low_confidence`. Ảnh chuẩn up sau khi đã có hồ sơ cho SKU đó được đánh dấu `post_claim`. Danh mục cho người mua chọn chỉ gồm SKU đang bật (`is_active`). |
| BR-15 | Người mua chỉ truy cập được hồ sơ mình tạo: bằng phiên cấp lúc tạo hồ sơ (cookie), hoặc bằng token trong link theo dõi. Không có cách liệt kê hồ sơ theo email. |
| BR-16 | Ảnh lưu trong bucket private; trình duyệt chỉ xem qua presigned URL hết hạn sau 10 phút. |

## 5. Email

| Sự kiện | Người nhận | Nội dung chính |
|---|---|---|
| Đã tạo hồ sơ | Email người mua nhập | Mã hồ sơ + link theo dõi `/r/{code}?t={token}` |
| Kết luận sẵn sàng | Người bán | Mã hồ sơ, nhãn gợi ý, link tới W-23 |
| Đã duyệt / yêu cầu chụp lại | Email người mua nhập | Kết quả + lời nhắn của người bán + link theo dõi |

Vì email chưa được xác minh, mọi email gửi cho người mua chỉ chứa mã hồ sơ, trạng thái và link theo dõi, **không** chứa ảnh hay điểm. Link theo dõi luôn hiện trên màn hình nên người mua không phụ thuộc vào email.

## 6. Trường hợp biên

- **Mất mạng giữa chừng:** khi người mua quay lại, nhịp đang dở mà đã quá hạn → coi như một lần thử `late`; nhịp được phát lại nếu còn lượt.
- **Đóng tab rồi mở lại:** phiên người mua (cookie) còn trong 2 giờ, nên trở lại đúng nhịp tiếp theo. Mất cookie thì mở lại bằng link theo dõi.
- **Mở link từ app mail (trình duyệt nhúng):** nếu camera không chạy, hiện hướng dẫn "Mở bằng Safari/Chrome".
- **Gõ sai email:** người mua vẫn dùng được link theo dõi trên màn hình; chỉ không nhận được email.
- **Lỗi chức năng** (không bật nguồn…): ảnh không chứng minh được, nên AI cho tín hiệu `claim_consistency` ở mức "chưa rõ". Ghi rõ đây là giới hạn đã biết.
- **AI service lỗi khi chấm nhịp:** trả `unclear` với gợi ý "Hệ thống bận, vui lòng chụp lại", và **không** tính lần thử đó (không tăng `attempts`).

## 7. Tiêu chí chấp nhận (luồng chính)

- [ ] Trên iPhone (Safari) và Android (Chrome), từ quét QR đến màn "Đã gửi" không quá 4 phút với một hồ sơ 4 nhịp.
- [ ] Không có cách nào nộp ảnh từ thư viện trong luồng người mua.
- [ ] Gửi khung hình sau hạn + 3 giây → bị từ chối với mã lỗi `STEP_DEADLINE_EXCEEDED`.
- [ ] Sai mã trong nhịp viết mã ở cả hai lần thử → kết luận không bao giờ là `accept`.
- [ ] Hai hồ sơ khác nhau nộp cùng một khung hình (pHash khoảng cách ≤ 5) → kết luận là `reject`, luật cứng `duplicate_across_requests`.
- [ ] Người bán thấy kết luận trong vòng 60 giây sau nhịp cuối.
- [ ] Đủ điều kiện BR-12 → thẻ cảnh báo lô xuất hiện; điểm từng hồ sơ không đổi.
- [ ] Vượt ngưỡng tạo hồ sơ theo IP hoặc theo email trong một giờ → `RATE_LIMITED`.
- [ ] Giám khảo đi hết hai vai chỉ với trang `/demo`.
