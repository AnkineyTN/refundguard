# 10 — Hướng dẫn xây web app (vai B)

Cập nhật: 01/12/2026 (A7a1: nhịp bổ sung, mục 1.2, 2, 4.4, 5.5, 5.6). Dành cho người phụ trách B và coding agent của bạn ấy.

Tài liệu này mô tả luồng mà nhóm đã chốt và cách web gọi API để khớp với backend. Hợp đồng chi tiết vẫn là `docs/contracts/api.md` và `contracts/*.schema.json`. Khi tài liệu này và hợp đồng lệch nhau, **hợp đồng thắng**; báo cho Thái để sửa tài liệu này.

> **Cập nhật 01/12/2026:** số lượng theo dòng, sửa và xóa sản phẩm, đơn, và tab Yêu cầu hoàn hàng theo đơn: xem `docs/11-ui-changes.md`. Khi mục nào dưới đây lệch với tài liệu đó, tài liệu đó thắng.

> **Trạng thái:** 8 thay đổi hợp đồng ở mục 2 (CR-1 tới CR-8) đã vào `contracts/` và `docs/contracts/` trong PR `feat(contracts): order lines, prices and emails (T02)`. Dùng type sinh ra (`@refundguard/contracts/types`) và mock từ `contracts/examples/valid/`.

## 1. Luồng đã chốt

### 1.1 Người bán

1. **Đăng nhập hoặc tạo tài khoản.** Trang đầu có hai khung: đăng nhập và tạo tài khoản.
   - Tạo tài khoản: họ tên, số điện thoại, email, tên shop, mật khẩu.
   - Đăng nhập: số điện thoại và mật khẩu.
2. **4 tab** sau khi đăng nhập:

   | Tab | Nội dung | Người bán làm được |
   |---|---|---|
   | Sản phẩm | Các sản phẩm của shop. Mỗi sản phẩm có tên, giá và 1–3 ảnh chụp | Thêm sản phẩm mới bất kỳ lúc nào |
   | Đơn hàng | Các đơn đã bán. Mỗi đơn có mã đơn, giá đơn, các món trong đơn và giá từng món; 1–10 dòng, mỗi dòng một sản phẩm khác nhau kèm số lượng (1–99) | Thêm đơn mới; tạo đơn dùng thử |
   | Yêu cầu hoàn hàng | Các yêu cầu người mua gửi tới, mỗi món đã qua AI thẩm định | Xem căn cứ, quyết định từng món, mở lại, xóa ảnh |
   | Link và mã QR | Link cố định và mã QR của shop | Sao chép link, tải ảnh QR để in hoặc gắn vào trang shop |

3. **Trợ lý AI cho người bán (P2, chỉ làm khi còn thời gian):** chat hoặc giọng nói, thao tác thẳng trên trang qua WebMCP (mục 4.6).

### 1.2 Người mua

1. Mở link hoặc quét mã QR của shop trên điện thoại (hoặc thiết bị có camera).
2. Nhập mã đơn và bấm xác nhận. API tra mã đơn trong dữ liệu của shop. Sai hoặc không tồn tại thì báo lỗi và cho nhập lại.
3. Màn hình tiếp theo gồm:
   - họ tên và email người mua;
   - danh sách các món trong đơn để chọn (chọn nhiều). Chọn món nào thì ô khiếu nại của món đó hiện ngay bên dưới, bắt buộc nhập;
   - món đã gửi yêu cầu ở lần trước vẫn hiện nhưng mờ đi và không chọn được.
4. Gửi đi. API tạo yêu cầu, gọi Haiku 5.5 phân loại khiếu nại của **từng món** vào nhóm (a), (b) hoặc (c) và chọn mẫu nhịp. Món nhóm (c) vào thẳng hộp của người bán, không cần chụp. Mọi món đều nhóm (c) thì kết thúc ở đây.
5. Có món nhóm (a) hoặc (b): server chèn phần ngẫu nhiên, tạo phiên chụp, và chỉ phát nhịp đầu tiên khi camera đã chạy. Số nhịp tăng theo số món cần chụp (mục 5.4): 1 món là 3 nhịp, 10 món là 14 nhịp.
6. Sau mỗi nhịp, web tải 3 khung hình lên S3. API gọi AI kiểm tra nhịp (Haiku 5.5) và trả kết quả trong vài giây.
7. Chụp xong mọi nhịp, API thẩm định từng món cần chụp bằng Sonnet 5.5, dựa trên khung hình tốt nhất của các nhịp liên quan tới món đó, ảnh gốc, nhóm khiếu nại và kết quả từng nhịp. Code tính điểm từ 6 tín hiệu, ghi kết luận vào DynamoDB, và yêu cầu hiện trong hộp của người bán.
8. **(P1)** Món nào có kết luận "Cần thêm bằng chứng" thì code (không dùng mô hình) chọn một nhịp bổ sung nhắm vào tín hiệu yếu nhất, trừ khi luật cứng đã chặn món đó (trượt thử thách, camera ảo, màn hình). Người mua được mời chụp thêm ngay trong phiên, ở trang chờ hoặc ở `/done` (mục 5.5 và 5.6), trong 10 phút kể từ lúc có kết luận. Người bán thấy yêu cầu ngay, với kết luận và nhãn vòng đầu, và vẫn quyết định được; quyết định thì hủy nhịp bổ sung (mục 4.4). Người mua không chụp thì hết hạn, yêu cầu về trạng thái cuối với kết luận cũ.
9. Người bán xem căn cứ và quyết định từng món. Quyết định được ghi vào nhật ký.
10. Đơn còn món chưa gửi yêu cầu thì người mua nhập lại cùng mã đơn và chọn các món còn lại. Không có giới hạn "mỗi mã đơn một lần".

### 1.3 Quyết định cho những chỗ luồng chưa nói rõ

| Chỗ | Quyết định | Lý do |
|---|---|---|
| Đăng nhập người bán | Bằng số điện thoại và mật khẩu. Email là thông tin liên hệ, không dùng để đăng nhập | API đăng nhập (C2a) đã viết và qua review theo số điện thoại |
| Mật khẩu | Bắt buộc khi tạo tài khoản, tối thiểu 8 ký tự | Không có mật khẩu thì không đăng nhập được |
| Giá đơn | Server tự tính bằng tổng giá các món. Form không có ô nhập giá đơn | Tránh giá đơn lệch với giá món |
| Giá từng món | Mặc định lấy giá hiện tại của sản phẩm; người bán sửa được trong form tạo đơn (ví dụ giảm giá) | Giá bán thực tế có thể khác giá niêm yết |
| Số lượng | Một dòng đơn là một sản phẩm kèm số lượng (1–99); một đơn không có hai dòng cùng sản phẩm. Hoàn hàng tính theo cả dòng: người mua chụp một chiếc, kết luận áp cho toàn bộ số lượng (`docs/11-ui-changes.md` mục 1) | Bỏ cách cũ "mỗi chiếc một dòng" |
| Nhập sai mã đơn | Cho nhập lại. Sai 5 lần trong 10 phút từ một IP thì khóa tạm, hiện thời gian chờ | Chặn dò mã đơn (`docs/plan.md` mục 3.12) |
| Liên hệ người mua | Họ tên và email. Không còn số điện thoại người mua | Theo luồng đã chốt |
| Ô đồng ý | Vẫn bắt buộc: dữ liệu và camera dùng để làm gì, ảnh tự xóa sau 7 ngày | Cam kết dữ liệu cá nhân (`AGENTS.md` quy tắc 9) |
| Nhịp bổ sung | P1: hợp đồng có sẵn, server chỉ bật khi P0 đã xong | `docs/plan.md` mục 3.7 (F11) |
| Trợ lý AI | P2 | `docs/plan.md` mục 3.7 (F13, F15) |

## 2. Thay đổi hợp đồng (so với PR #4)

Phiên điều phối làm các thay đổi này trong một PR hợp đồng, sửa đồng thời schema, file sinh ra, ví dụ, `docs/contracts/` và backend.

| # | Chỗ | Hiện tại (PR #4) | Đích |
|---|---|---|---|
| CR-1 | Tài khoản người bán | `SellerRegisterRequest`: `full_name`, `phone`, `shop_name`, `password` | Thêm `email` (bắt buộc, chữ thường, tối đa 254 ký tự). `SellerProfile` cũng có `email`. Đăng nhập giữ nguyên |
| CR-2 | Sản phẩm | `name`, `image_ids` | Thêm `price_vnd` (số nguyên VND, 1 – 1.000.000.000) vào `ProductCreateRequest` và `Product` |
| CR-3 | Tạo đơn | `product_ids` không trùng; `order_value_vnd` người bán nhập, tùy chọn | `items`: 1–10 dòng `{product_id, quantity?, price_vnd?}`; `product_id` **không** được lặp (đổi ở T03, xem `docs/11-ui-changes.md`); thiếu `price_vnd` thì lấy giá sản phẩm. Bỏ `order_value_vnd` khỏi body |
| CR-3 | Đơn | `items[]`: `product_id`, `product_name`; khóa theo `product_id` | `items[]`: `item_id`, `product_id`, `product_name`, `price_vnd`. `item_id` là `i1`–`i10` theo thứ tự dòng. `order_value_vnd` bắt buộc, bằng tổng `price_vnd`. `active_requests` khóa theo `item_id` |
| CR-4 | Tra mã đơn | Món có `product_id`, `product_name`, `images`, `has_active_request` | Thêm `item_id` và `price_vnd` cho mỗi dòng |
| CR-5 | Gửi yêu cầu | `buyer_phone`; `items[]`: `product_id`, `complaint_text`; lỗi `product_not_in_order` | `buyer_email` thay `buyer_phone`. `items[]`: `item_id`, `complaint_text`, không trùng `item_id`. Lỗi đổi thành `item_not_in_order` |
| CR-6 | Yêu cầu và quyết định | Món trong `RequestDetail`, `RequestSummary`, `DecisionRequest` theo `product_id`; `buyer` gồm `full_name`, `phone` | Theo `item_id` (vẫn kèm `product_id`, `product_name`, thêm `price_vnd`). `buyer` gồm `full_name`, `email` |
| CR-7 | Payload AI và nhịp | Món trong phân loại, thử thách, thẩm định theo `product_id`; `BeatView.product_names` | Theo `item_id`; payload AI có thêm `item_label` cho mỗi đơn vị (cùng cách đặt tên với `item_labels`). `BeatView` thêm `item_labels`: tên sản phẩm của từng dòng cần chụp (sau T03 không còn hậu tố theo đơn vị) |
| CR-8 | Nhịp bổ sung (P1) | Chưa có | `beat_role` thêm `extra`; `capture_session_status` thêm `assessing` và `extra_pending`; `request_status` thêm `awaiting_extra`; `image_slot` thêm `extra`; `LogAction` thêm `extra_beat_requested`, `extra_beat_expired`, `extra_beat_cancelled`. Thẻ A7a1 thêm: `BuyerSession.extra_expires_at`, `extra_items`, `server_now`; `RequestDetail.extra_deadline_at`; `RequestItemView.extra_beat`. Tất cả không bắt buộc, chỉ xuất hiện khi P1 bật (`EXTRA_BEAT_ENABLED`). Hạn chụp thêm 10 phút theo đồng hồ server. Chi tiết ở mục 4.4, 5.5 và 5.6; `docs/contracts/api.md` mục 6 |

Ghi chú về sản phẩm có nhiều chiếc: từ T03 mỗi dòng đơn là một sản phẩm kèm số lượng, người mua chụp một chiếc và kết luận áp cho cả dòng, nên không còn thẩm định "đơn vị cùng loại". Các tên `AssessInput.sibling_closeup_keys`, ảnh căn cứ `sibling_1`–`sibling_3` và luật cứng `duplicate_unit` còn trong hợp đồng nhưng server không dùng; web không có xử lý riêng cho chúng.

## 3. Trang và route

| Route | Trang | Endpoint |
|---|---|---|
| `/seller/login`, `/seller/register` | Đăng nhập, tạo tài khoản | 2, 1 |
| `/seller/products` | Tab Sản phẩm | 6, 7, 8 |
| `/seller/orders` | Tab Đơn hàng | 9, 10, 11, 12 |
| `/seller/requests`, `/seller/requests/:id` | Tab Yêu cầu hoàn hàng, trang kết luận | 13, 14, 15, 16, 17 |
| `/seller/link` | Tab Link và mã QR | 5 |
| `/s/:shopId` | Trang shop: nhập mã đơn, rồi chọn món và gửi yêu cầu (cùng một route) | 18, 19, 20 |
| `/capture` | Phiên chụp | 21, 24, 25, 26 |
| `/h` | Điện thoại nhận phiên từ máy tính (token sau dấu `#`) | 23 |
| `/done` | Đã gửi | 27 |

Số endpoint theo bảng ở `docs/contracts/api.md`.

**Không đưa mã đơn vào URL.** Bản hiện tại trên `feat/T02-web` có route `/s/:shopId/o/:orderCode/p/:productId`. Mã đơn là thứ người mua dùng để chứng minh mình mua hàng, nên không để nó nằm trong lịch sử trình duyệt, ảnh chụp màn hình hay log. Giữ mã đơn và các món đã chọn trong state (hoặc `sessionStorage`), và gộp bước chọn món với bước khiếu nại vào một trang.

## 4. Người bán

### 4.1 Đăng ký và đăng nhập

- **Tạo tài khoản (1):** họ tên, số điện thoại, email, tên shop, mật khẩu.
  - Cắt khoảng trắng hai đầu. Số điện thoại bỏ khoảng trắng và đổi `+84` thành `0`.
  - Lỗi `phone_taken`: "Số điện thoại này đã đăng ký".
- **Đăng nhập (2):** số điện thoại và mật khẩu.
  - Lỗi `invalid_credentials`: hiện một câu chung, không nói rõ sai số hay sai mật khẩu.
  - Lỗi `login_locked`: hiện thời gian chờ từ `details.retry_after_s`.
- **Phiên:** cookie `tk_seller` là HttpOnly, nên web không đọc được. Kiểm phiên bằng `GET /api/seller/me` (4); nhận `401` thì chuyển về `/seller/login`. Đăng xuất bằng (3).

### 4.2 Tab Sản phẩm

- **Danh sách (8):** ảnh đầu tiên, tên, giá (định dạng `1.250.000 ₫`).
- **Thêm sản phẩm:**
  1. Người bán chọn 1–3 ảnh. Bên người bán được dùng `<input type="file">`; chỉ luồng người mua mới cấm.
  2. Mỗi ảnh: gọi (6) để lấy `upload_url`, rồi `PUT` file JPEG lên đó với header `Content-Type: image/jpeg`. Ảnh không phải JPEG thì đổi sang JPEG ở trình duyệt trước.
  3. Gọi (7) với tên, `price_vnd` và các `image_id`.

### 4.3 Tab Đơn hàng

- **Danh sách (12):** mã đơn, ngày tạo, giá đơn, các món (tên và giá), và thành tiền từng dòng. Gắn nhãn "Dùng thử" cho đơn có `is_trial`. Từ T03, ghi chú trạng thái yêu cầu của từng món (lấy từ `active_requests`) nằm ở tab Yêu cầu hoàn hàng, không ở đây: xem `docs/11-ui-changes.md` mục 3.2 và 3.3.
- **Form tạo đơn (10):**
  - Mã đơn: nút "Gợi ý mã" gọi (9).
  - Danh sách dòng: mỗi dòng chọn một sản phẩm; giá tự điền theo giá sản phẩm và sửa được. Có nút thêm dòng và xóa dòng. Tối thiểu 1, tối đa 10 dòng; mỗi sản phẩm chỉ chọn một lần, kèm số lượng 1–99 (nút − và +). Chi tiết giao diện, kể cả sửa và xóa đơn: `docs/11-ui-changes.md` mục 3.2.
  - Giá đơn hiện là tổng các dòng, chỉ để xem; server tự tính lại.
  - Lỗi `order_code_taken`: "Mã đơn đã có trong shop".
- **Nút "Tạo đơn dùng thử" (11):** tạo một đơn từ sản phẩm mẫu. Sau khi tạo, hiện mã đơn to, có nút sao chép, kèm link shop, để giám khảo thử ngay.

### 4.4 Tab Yêu cầu hoàn hàng

**Hộp yêu cầu (13).** Từ T03 tab này quản lý theo đơn hàng (ghép 12 và 13, mở các lần gửi bằng `order_code=`): `docs/11-ui-changes.md` mục 3.3 thắng phần dưới đây.
- Mỗi dòng là một yêu cầu: thời gian, mã đơn, các món (tên kèm nhãn của từng món), trạng thái, nhãn và điểm của yêu cầu.
- Server đã xếp sẵn theo rủi ro, nên web giữ nguyên thứ tự.
- Bộ lọc dạng tab:

  | Tab | Tham số |
  |---|---|
  | Tất cả | không có `label` |
  | Nghi giả | `label=suspected_fake` |
  | Cần thêm bằng chứng | `label=need_more_evidence` |
  | Đáng tin | `label=trusted` |
  | Chưa xác thực bằng ảnh | `label=not_photo_verified` |
  | Cần người xem | `status=needs_human` |

- Yêu cầu dữ liệu mẫu (`is_sample`) có nhãn "Mẫu".
- (P1) Bên phải tab này là khung chat với trợ lý, xem 4.6.
- (P1) Yêu cầu `awaiting_extra` đã có kết luận, nhãn và điểm của vòng đầu, nên hiện ngay và xếp theo nhãn như yêu cầu `ready` (hiện ở tab "Cần thêm bằng chứng" khi có món mang nhãn đó). Cột trạng thái giữ chữ có sẵn "Chờ chụp bổ sung" (`REQUEST_STATUS_VI`).

**Trang kết luận (14).**
- **Đầu trang:** mã đơn, thông tin người mua (họ tên, email), trạng thái.
  - Khi `capturing`: gọi lại (14) mỗi 4 giây, để người bán mở trang lúc người mua còn đang chụp vẫn thấy kết luận và 3 nút ngay khi có.
  - Khi `status` là `assessing`: hiện "Đang thẩm định" và gọi lại (14) mỗi 2 giây. Yêu cầu cũng về `assessing` khi đang thẩm định lại sau nhịp bổ sung.
  - (P1) Khi là `awaiting_extra`: hiện dải "Đang chờ người mua chụp thêm", kèm thời gian còn lại tới `extra_deadline_at` (đếm theo đồng hồ máy chỉ để hiển thị; về 0 thì gọi lại (14) ngay, vì server kiểm hạn và đã đưa yêu cầu về trạng thái cuối), kết luận, nhãn và điểm của vòng đầu. Gọi lại (14) mỗi **5 giây** (không phải 2). Người bán **vẫn quyết định được** (quy tắc 11 của `AGENTS.md`); nút quyết định có dòng nhắc "Quyết định bây giờ sẽ hủy nhịp chụp thêm".
  - (P1) Quyết định đụng lúc hết hạn có thể nhận `409 invalid_state` (yêu cầu vừa về `assessing` để thẩm định lại món đã chụp). Web gọi lại (14), báo "Đang thẩm định lại, vui lòng quyết định sau" và giữ nguyên ghi chú đã nhập, không mất.
  - Khi là `needs_human`: hiện "Cần người xem" và cho quyết định tay.
  - Khi là `reopened`: thẻ sản phẩm hiện "Yêu cầu này đã được mở lại. Người mua sẽ gửi yêu cầu mới; bạn quyết định ở lần gửi mới." và không có nút.
  - Khi là `capture_expired`: thẻ sản phẩm hiện "Người mua không chụp xong trong 30 phút nên không có kết luận." và không có nút.
- **Mỗi món một thẻ**, gồm:
  - tên, giá, ảnh gốc, lời khiếu nại;
  - nhóm khiếu nại; cờ `product_mismatch` hiện như cảnh báo nhẹ;
  - nhãn: Đáng tin, Cần thêm bằng chứng, Nghi giả, hoặc Chưa xác thực bằng ảnh (với món nhóm c);
  - điểm 0–100;
  - dòng lý do nhỏ dưới nhãn (`data-testid="label-reason"`), chỉ khi nhãn khác "Đáng tin" mà điểm ≥ 80 (hằng `TRUSTED_MIN_SCORE` trong `sellerLabels.ts`, cùng giá trị với `scoring.py`), để người bán không thấy "Cần thêm bằng chứng · 83" mà không hiểu vì sao. Chỉ hiện dòng đầu tiên khớp: (1) `claim_match` là `unclear`: "Chưa xác nhận được lời khiếu nại qua ảnh, nên chưa thể đánh giá là đáng tin."; (2) `claim_match` là `fail`: "Ảnh không khớp với lời khiếu nại."; (3) nhóm "Sai mẫu, màu, cỡ" và `reference_match` khác `pass`: "Chưa xác nhận được sản phẩm khác với ảnh gốc, nên chưa thể đánh giá là đáng tin." Các trường hợp còn lại (luật cứng, tín hiệu khác trượt) không có dòng, vì danh sách luật cứng đã hiện. Danh sách yêu cầu và dòng tóm tắt đầu trang không đổi;
  - (P1) khi món có `extra_beat`: dòng "Đã mời chụp thêm để làm rõ: {tên tín hiệu}" (`extra_beat.target_signal`, hiện bằng tên tín hiệu) và trạng thái nhịp bổ sung: `pending` "Đang chờ", `done` "Đã chụp", `expired` "Hết hạn, người mua không chụp", `cancelled` "Đã hủy vì bạn đã quyết định". Tín hiệu này chỉ người bán thấy;
  - bảng 6 tín hiệu: trạng thái, câu giải thích, và ô lưới liên quan;
  - ảnh căn cứ (`overview`, `closeup`, `rotate`, `extra` khi có, `reference_1..3`), phủ lưới 4 × 4 (A1–D4) và tô các ô trong `grid_refs` khi người bán bấm vào một tín hiệu;
  - hành động đề xuất;
  - (E1) **không còn** ô "Tin nhắn soạn sẵn": hệ thống tự gửi email cho người mua (dưới đây). `reply_drafts` vẫn có trong dữ liệu cho trợ lý và MCP, web không hiện;
  - 3 nút quyết định: Hoàn tiền, Từ chối, Yêu cầu thêm bằng chứng, kèm ô ghi chú. (F5) **Mỗi món chỉ quyết định một lần:** món đã có `decision` không còn 3 nút và không còn ô ghi chú; thẻ chỉ hiện "Đã quyết định: {quyết định} lúc {giờ}", trạng thái email, và với "Yêu cầu thêm bằng chứng" thì dòng "Người mua đã gửi lại được sản phẩm này. Email gửi người mua có kèm link shop." Muốn làm lại, người bán dùng "Mở lại yêu cầu".
- **Quyết định (15):** gửi quyết định của một hoặc nhiều món trong một lần gọi. Nhãn "Nghi giả" không bao giờ tự quyết; luôn chờ người bán bấm.
  - (F5) **Hộp xác nhận trước khi gửi.** Nút "Gửi quyết định cho n sản phẩm" chỉ mở hộp "Gửi quyết định?" với câu "Quyết định sẽ được gửi email cho người mua và không thay đổi được.", danh sách món kèm quyết định, và hai nút "Gửi" và "Quay lại" (tiêu điểm nằm ở "Quay lại"; Esc và bấm ra ngoài cũng là "Quay lại"). Chỉ "Gửi" mới gọi (15); "Quay lại" không gọi gì và giữ nguyên các lựa chọn và ghi chú.
  - (F5) `409 already_decided` (món vừa được quyết định bởi lần gọi khác): web gọi lại (14), hiện `message_vi` của server ("Sản phẩm này đã có quyết định. Muốn đổi, hãy mở lại yêu cầu."), ẩn nút của món đã quyết định và giữ ghi chú của các món còn lại.
- **Email gửi người mua (E1).** Mỗi lần bấm "Gửi quyết định", API lưu quyết định **trước**, rồi soạn và gửi **một** email tới email người mua đã nhập cho yêu cầu đó (hợp đồng đầy đủ: `docs/contracts/api.md`, "Email quyết định cho người mua").
  - **Thứ tự và độ tin cậy:** quyết định đã lưu rồi mới gửi. Gửi lỗi **không** làm hỏng quyết định và (15) vẫn trả `200`; không có nút gửi lại. Mỗi lần gọi là đúng một email, khóa theo `request_id` và lượt quyết định (`emails[].email_id`). Bước gửi có thể mất vài giây (dưới 15 giây): giữ nút "Gửi quyết định" vô hiệu và hiện "Đang gửi" cho tới khi (15) trả lời, để không bấm đúp ra hai email.
  - **Trạng thái dưới quyết định:** `RequestDetail.emails` (không bắt buộc, mới nhất cuối; thiếu hoặc `null` thì coi là rỗng). Dưới quyết định của mỗi món, hiện trạng thái của email **mới nhất có món đó** trong `item_ids`:
    - `sent`: "Đã gửi email";
    - `failed`: "Chưa gửi được email" kèm `error_vi`;
    - `not_sent`: `error_vi` ("Chế độ thử: email không được gửi.");
    - `pending`: "Đang gửi email" (server tự coi là `failed` sau 2 phút).
  - Bấm vào trạng thái thì mở xem `subject` và `body_text` (chỉ đọc). Khi `failed` vì chạm giới hạn hoặc Google chặn, người bán vẫn đọc được nội dung để tự gửi.
  - **Nội dung thư** do server soạn bằng template, tiếng Việt, **không** có mã đơn, số điện thoại, họ tên người mua hay ghi chú nội bộ của người bán. Người mua gõ nhầm địa chỉ thì người lạ không có mã đơn. Món "Yêu cầu thêm bằng chứng" kèm link trang shop và dặn người mua nhập lại mã đơn của mình.
  - **Giới hạn:** mỗi shop 50 email mỗi ngày, mỗi địa chỉ nhận 5 email mỗi ngày. Hết lượt thì email `failed` (`error_vi`: "Đã chạm giới hạn email hôm nay."), không phải lỗi HTTP.
  - **Mock:** dùng `contracts/examples/valid/request_detail.with-emails.json` (một email `sent`, một `failed`).
- **Nút khác:**
  - "Mở lại yêu cầu" (16): xác nhận trước khi gọi. Sau khi mở lại, người mua gửi lại được các món đó.
  - "Xóa ảnh ngay" (17): xác nhận trước khi gọi.
- **Nhật ký:** ai làm gì, lúc nào.

### 4.5 Tab Link và mã QR

- Gọi (5) để lấy `shop_url`. Sinh mã QR ở trình duyệt bằng thư viện `qrcode` (đã có trong dự án).
- Nút sao chép link và nút tải ảnh QR (PNG, đủ lớn để in).
- Một dòng hướng dẫn: "In mã này lên gói hàng hoặc gắn vào trang shop. Người mua quét để gửi yêu cầu hoàn hàng."

### 4.6 Trợ lý AI cho người bán

Hai phần: (P1) khung chat nối với endpoint 32, và (P2) WebMCP. Hợp đồng của phần P1: `docs/contracts/api.md` endpoint 32 và `docs/contracts/ai.md` mục 6b; giao diện chi tiết do `docs/13-ui-assistant.md` mô tả.

**(P1) Khung chat.**
- Khung chat ở cạnh phải của tab Yêu cầu hoàn hàng (4.4). Mỗi câu hỏi gọi `POST /api/seller/assistant` (32) với `{message, history}`; `message` tối đa 500 ký tự (web cắt khoảng trắng hai đầu và không gửi câu rỗng).
- Lịch sử chỉ nằm trong bộ nhớ trang và mất khi tải lại. Web gửi tối đa **10 lượt gần nhất** trong `history`; server không lưu gì. `history` gồm câu hỏi của người bán và `answer_vi` của mọi phản hồi 200 (kể cả các câu cố định như "Trợ lý chưa trả lời kịp, bạn thử hỏi ngắn hơn."); lỗi 429, 502, 503 không đưa vào `history`. `text` tối đa 2100 ký tự.
- Mỗi câu trả lời hiện:
  - `steps`: những việc trợ lý đã làm (`summary_vi` của từng phần tử), để người bán thấy nó đã xem gì;
  - `answer_vi`, với mỗi mã trong `cited_request_ids` hiện thành link tới trang kết luận (14), `/seller/requests/:id`;
  - `drafts`: mỗi tin soạn sẵn kèm nút sao chép, ghi rõ mã yêu cầu, món và quyết định (`text_vi` là tin đã lưu của kết luận, không phải chữ mô hình viết). Web không gửi tin đi và không có nút quyết định trong khung chat.
- Một dòng cố định trong khung: "Trợ lý chỉ đọc dữ liệu, không quyết định thay bạn."
- Lỗi và giới hạn: `429 rate_limited` hiện "Hôm nay bạn đã hỏi đủ 30 câu." (lấy `message_vi` của server); `503 daily_cap_reached` và `502 ai_unavailable` hiện `message_vi` tương ứng và giữ nguyên câu người bán đã nhập. Hiện `messages_left_today` khi còn ít (ví dụ dưới 5). Một câu hỏi có thể mất tới khoảng 25 giây, nên khung hiện trạng thái đang trả lời và khóa nút gửi trong lúc chờ.
- Nhập bằng giọng nói (Web Speech API của trình duyệt) là tùy chọn; trình duyệt không hỗ trợ thì ẩn nút.

**(P2) WebMCP.** Chi tiết ở `docs/17-ui-webmcp.md`.
- Đăng ký tool bằng `document.modelContext.registerTool(tool, { signal })`, chỉ trên console người bán khi đã đăng nhập. 8 tool:
  - chỉ đọc: `list_requests`, `open_request`, `list_orders`, `list_products`, `get_shop_link`;
  - đổi dữ liệu, gắn `consequentialHint`: `set_decision`, `create_order`, `create_trial_order`.
- Tool đổi dữ liệu luôn mở hộp thoại xác nhận của trang trước khi gọi API; người bán bấm Hủy thì không gửi gì.
- Bỏ `draft_reply` (đã thay bằng email tự gửi, E1) và `create_product` (sản phẩm cần ảnh).
- Kết quả tool không có họ tên, email người mua hay URL ảnh.
- Trình duyệt không hỗ trợ WebMCP thì trang vẫn chạy bình thường.
- Đây là việc khác với khung chat (P1): tool WebMCP chạy ở trình duyệt, gọi các endpoint của người bán bằng cookie của người dùng; khung chat chỉ đọc, qua endpoint 32.

## 5. Người mua

### 5.1 Trang shop và tra mã đơn

1. Gọi (18) để lấy tên shop. Lỗi `shop_not_found`: "Không tìm thấy shop".
2. Ô nhập mã đơn và nút "Xác nhận". Web bỏ khoảng trắng và viết hoa trước khi gửi (19).
3. Kết quả:
   - **Đúng:** sang bước chọn món (5.2).
   - **`order_not_found`:** "Không tìm thấy mã đơn này. Kiểm tra lại mã trên gói hàng hoặc tin nhắn của shop." Giữ nguyên ô nhập để người mua sửa.
   - **`lookup_locked`:** "Bạn đã nhập sai nhiều lần. Thử lại sau X phút" (X lấy từ `details.retry_after_s`). Khóa nút trong thời gian đó.
   - **`request_exists`:** "Mọi món trong đơn này đã được gửi yêu cầu hoàn hàng."

### 5.2 Chọn món, khiếu nại và thông tin người mua

Tất cả trên một trang:

- **Danh sách món** theo thứ tự trong đơn: ảnh, tên kèm số lượng (ví dụ "Cốc gốm men lam x2"), giá. Chọn theo sản phẩm; sản phẩm có số lượng lớn hơn 1 hiện chú thích "chỉ cần chụp 1 chiếc" (`docs/11-ui-changes.md` mục 4.1).
- **Món có `has_active_request: true`:** mờ đi, checkbox bị khóa, kèm dòng "Món này đã gửi yêu cầu".
- **Tích chọn một món:** ô khiếu nại của món đó hiện ngay bên dưới; bỏ tích thì ô ẩn đi. Khiếu nại dài 5–1000 ký tự. Gợi ý: "Mô tả lỗi: vỡ, rách, sai màu, sai cỡ, thiếu món…".
- **Thông tin người mua:** họ tên, email.
- **Ô đồng ý (bắt buộc):** "Tôi đồng ý cho shop dùng camera và lưu ảnh chụp để xử lý yêu cầu. Ảnh tự xóa sau 7 ngày."
- **Nút "Gửi yêu cầu" (20):** gửi `order_code`, `buyer_name`, `buyer_email`, `consent`, và `items[{item_id, complaint_text}]`.
- **Kết quả:**
  - `capture_required: false`: mọi món đều nhóm (c), sang `/done`.
  - `capture_required: true`: sang bước chụp. Hiện hạn `capture_expires_at` (30 phút).
  - `request_exists`: có món vừa bị người khác gửi trước. Gọi lại (19) để cập nhật danh sách, rồi báo người mua chọn lại.
  - `item_not_in_order`: tra lại mã đơn.
  - `daily_cap_reached`: "Hệ thống đã nhận đủ yêu cầu hôm nay. Vui lòng thử lại vào ngày mai."
  - `ai_unavailable`: "Hệ thống đang bận, vui lòng gửi lại". Giữ nguyên dữ liệu đã nhập.

### 5.3 Máy tính sang điện thoại

- **Trước khi vào phiên chụp:** kiểm có camera sau và có `getUserMedia`.
- **Máy tính hoặc máy không có camera:** gọi (22), hiện mã QR của `handoff_url` kèm đồng hồ 10 phút. Điện thoại quét mã, mở `/h#<token>`. Trang `/h` đọc token từ `location.hash`, gọi (23), xóa hash khỏi thanh địa chỉ, rồi vào `/capture`.
- **Trên máy tính, phiên đã chuyển đi** (`session_moved`): hiện "Phiên chụp đã chuyển sang điện thoại."
- **Mở link trong ứng dụng Zalo hoặc Messenger mà camera không chạy:** hiện "Mở bằng trình duyệt", kèm nút sao chép link (theo kết quả việc B1).

### 5.4 Phiên chụp

Số nhịp B = ⌈n/4⌉ + n + 1, với n là số món nhóm (a) và (b). Thứ tự gồm:
- mỗi nhóm tối đa 4 món có 1 nhịp toàn cảnh, rồi 1 nhịp cận cảnh cho từng món trong nhóm;
- cuối cùng 1 nhịp đổi góc cho một món do server chọn.

Ví dụ: 1 món = 3 nhịp, 4 món = 6 nhịp, 10 món = 14 nhịp. Web **không tự tính** danh sách nhịp; luôn hỏi server.

1. **Vào trang:** gọi (21) để lấy trạng thái phiên. Có nhịp đang chạy thì tiếp tục nhịp đó (người mua tải lại trang trong 30 phút vẫn chụp tiếp được).
2. **Màn hình giới thiệu:** "Bạn sẽ chụp B nhịp, mỗi nhịp 20 giây. Hệ thống tự chụp, bạn chỉ cần làm theo hướng dẫn." Có thanh tiến độ "Nhịp i/B".
3. **Mở camera sau.** Chỉ khi luồng video đã chạy mới gọi (24) với `{"camera_ready": true}`. Nhận về `BeatView`.
4. **Hiện nhịp:**
   - `instruction_vi` chữ to;
   - `item_labels` (món nào cần chụp);
   - hình minh họa theo `role` (toàn cảnh, cận cảnh, đổi góc; P1 thêm nhịp bổ sung);
   - đồng hồ đếm ngược tính bằng `deadline_at` và độ lệch giữa `server_now` với đồng hồ máy. Không dùng đồng hồ máy làm mốc.
5. **Gọi (25)** để lấy 3 URL `PUT`.
6. **Tự lấy 3 khung hình** từ luồng video qua canvas, cách nhau khoảng 1 giây.
   - Thu nhỏ để cạnh dài ≤ 1024 px, cạnh ngắn ≤ 768 px, JPEG ≤ 1,5 MB.
   - `PUT` từng khung với header `Content-Type: image/jpeg`.
   - Không có nút chọn ảnh từ thư viện, không có `<input type="file">`.
7. **Gọi (26)** với `attempt` và `capture_meta` (theo `contracts/capture-meta.schema.json`). Kết quả:
   - `pass`: sang nhịp kế (`next: next_beat`) hoặc kết thúc (`next: done`);
   - `fail` hoặc `unclear`: hiện `hint_vi`. Còn lượt (`next: retry`) thì nút "Chụp lại" gọi lại (24); lần thử 2 có tham số ngẫu nhiên mới, nên phải đọc lại `instruction_vi`;
   - `late`: hết giờ, xử lý như trượt.
8. **Lỗi mạng giữa chừng:** báo rõ và cho làm lại đúng nhịp đó.
9. **Ẩn ứng dụng giữa chừng** (chuyển app, khóa màn hình): ghi vào `capture_meta` qua bộ đếm có sẵn. iOS có thể tắt camera khi ứng dụng bị ẩn, nên mở lại camera khi quay về.
10. **Không bao giờ** hiện điểm, nhãn hay tín hiệu cho người mua.

### 5.5 Chờ thẩm định và nhịp bổ sung (P1)

Sau `next: done` của nhịp ban đầu cuối cùng:

- **Khi P1 chưa bật:** sang `/done` ngay.
- **Khi P1 đã bật:**
  - Hiện "Đang thẩm định, vui lòng chờ…" và gọi lại (21) mỗi 2 giây, tối đa 90 giây.
    - `status: assessing`: chờ tiếp.
    - `status: extra_pending`: hiện "Cần chụp thêm 1 nhịp cho {extra_items}" (tên món lấy từ `extra_items[].item_label`, kèm "x{quantity}" khi `quantity` lớn hơn 1), rồi chạy lại đúng các bước 3–7 ở mục 5.4 với nhịp `role: extra`: mỗi món một nhịp, lần lượt. Có đồng hồ đếm tới `extra_expires_at`, tính bằng độ lệch giữa `server_now` của `BuyerSession` và đồng hồ máy (như mục 5.4 bước 4).
    - `status: complete` hoặc `expired`, hoặc hết 90 giây: sang `/done`.
  - Nhận `409 session_complete` ở (24) hoặc (26) (hết hạn, hoặc người bán vừa quyết định): sang `/done`, không báo lỗi.
  - Lời mời chỉ còn hiệu lực **10 phút** kể từ lúc có kết luận (và không quá hạn 30 phút của phiên); hạn do server tính. Người mua bỏ qua hoặc để hết hạn thì người bán vẫn thấy kết luận cũ.
  - Không bao giờ hiện cho người mua tín hiệu mà nhịp bổ sung nhắm tới, nhãn hay điểm: chỉ tên món và `instruction_vi`.

### 5.6 Đã gửi

- "Đã gửi, người bán sẽ phản hồi qua email của bạn." Không hiện kết luận.
- Nút "Xóa ảnh của tôi ngay" gọi (27), xác nhận trước khi gọi.
- **(P1) Lời mời chụp thêm tới muộn.** Thẩm định nhiều món có thể quá 90 giây, nên lời mời phải tới được người mua ở `/done`. Khi người mua tới `/done` từ phiên chụp (không phải trường hợp `capture_required: false`, vì khi đó không có phiên):
  - phiên còn `assessing` hoặc `extra_pending` thì gọi (21) mỗi **5 giây**; dừng khi phiên `complete` hoặc `expired`, khi quá `capture_expires_at`, hoặc khi nhận `410`;
  - khi `extra_pending`: hiện lời mời "Người bán cần thêm 1 nhịp chụp cho {extra_items}" với đồng hồ đếm tới `extra_expires_at` (cùng cách tính bằng `server_now` ở mục 5.5) và nút "Chụp thêm", đưa người mua về `/capture` để chạy các bước 3–7 của mục 5.4 với nhịp `role: extra`. Hết đồng hồ hoặc nhận `409 session_complete` thì ẩn lời mời và giữ nguyên màn "Đã gửi".

## 6. Quy tắc web phải giữ

Các quy tắc này lấy từ `AGENTS.md`. Reviewer chặn merge nếu vi phạm.

1. Luồng người mua không có `<input type="file">` và không có cách chọn ảnh từ thư viện. CI web đã có bước kiểm điều này; giữ nguyên bước đó.
2. Hạn giờ do server tính. Đồng hồ ở client chỉ để hiển thị.
3. Họ tên, email, số điện thoại không nằm trong URL, query string, mã QR hay log. Không ghi chúng vào `console`.
4. Gọi API bằng đường dẫn tương đối `/api/...` qua client sinh từ type; không gọi `fetch` rải rác. Cookie do server đặt; web không tự lưu token phiên.
5. Mọi lỗi đọc từ `{"error": {"code", "message_vi", "details"}}`. Có câu riêng cho mã lỗi nào thì dùng câu đó, không có thì hiện `message_vi`.
6. Chữ hiển thị bằng tiếng Việt có dấu. Code, tên biến, commit bằng tiếng Anh.
7. Nhãn hiển thị cho người bán: Đáng tin, Cần thêm bằng chứng, Nghi giả, Chưa xác thực bằng ảnh. AI chỉ gợi ý; người bán quyết định.

## 7. Type và mock

- **Type:** `import type { ... } from "@refundguard/contracts/types"`. Không tự định nghĩa lại type của API.
- **Mock:** MSW dựng từ `contracts/examples/valid/`. Khi PR hợp đồng merge, cập nhật store mock (`apps/web/src/mocks/store/`) theo `item_id`, `price_vnd`, `email`.
- **Kiểm lúc dev:** `api/devValidate.ts` kiểm mọi response mock theo bundle schema. Giữ bước này để bắt sớm chỗ lệch hợp đồng.

## 8. Quy trình và thứ tự làm

1. Kéo `main` mới nhất sau khi PR hợp đồng (CR-1 tới CR-8) merge, rồi đổi nhánh `feat/T02-web` theo hợp đồng mới.
2. Thứ tự ưu tiên cho lát cắt đầu-cuối:
   1. 5.1 và 5.2: tra mã, chọn món, gửi yêu cầu.
   2. 5.4: phiên chụp.
   3. 4.4: hộp yêu cầu và trang kết luận.
   4. 4.2 và 4.3: sản phẩm và đơn.
   5. 4.1 và 4.5: tài khoản, link và QR.
   6. 5.3: chuyển máy.
   7. 5.5 và 4.6 (P1, P2).
3. Mỗi việc một nhánh `feat/B<số>-<mô tả>`, mở PR vào `main`. CI phải xanh; phiên điều phối chạy reviewer trước khi merge.
4. Cần đổi hợp đồng thì không tự sửa `contracts/`: ghi vào PR hoặc nhắn Thái để phiên điều phối sửa cả hai phía cùng lúc.
5. Mốc: 12:00 ngày 01/12 đủ P0; 12:00 ngày 02/12 đóng băng tính năng.

## 9. Checklist nghiệm thu phần web

- [ ] Tạo tài khoản, đăng nhập, đăng xuất chạy với API thật.
- [ ] Tạo sản phẩm có giá và 1–3 ảnh; tạo đơn 1–10 dòng, mỗi dòng một sản phẩm khác nhau kèm số lượng; giá đơn bằng tổng thành tiền các dòng.
- [ ] "Tạo đơn dùng thử" ra mã đơn mới, sao chép được.
- [ ] Link và QR quét được bằng camera mặc định của iPhone và Android.
- [ ] Người mua: mã sai báo lỗi và cho nhập lại; sai 5 lần thì hiện thời gian chờ.
- [ ] Chọn nhiều món, mỗi món một ô khiếu nại; món đã gửi hiện mờ và không chọn được.
- [ ] Gửi lần 2 cùng mã đơn cho các món còn lại thành công.
- [ ] Yêu cầu chỉ gồm món nhóm (c) thì không mở camera.
- [ ] Phiên chụp 3 nhịp (1 món) và 6 nhịp (4 món) chạy hết trên Safari iOS và Chrome Android; tải lại trang giữa chừng vẫn chụp tiếp được.
- [ ] Máy tính → QR → điện thoại vào đúng phiên; quét lần hai bị từ chối.
- [ ] Hộp yêu cầu đúng thứ tự và đúng bộ lọc; trang kết luận đọc được trên laptop 13 inch mà không cuộn ngang; quyết định từng món được ghi vào nhật ký.
- [ ] Không màn hình nào của người mua có chỗ chọn ảnh từ thư viện.
