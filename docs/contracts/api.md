# Hợp đồng HTTP API

Cập nhật: 02/12/2026 (E1: email quyết định gửi người mua; T03: số lượng theo dòng, sửa và xóa sản phẩm, đơn; A7a1: nhịp bổ sung P1; B6a1: trợ lý cho người bán P1). Nguồn: `docs/plan.md` mục 3, 4, việc C2 và `tasks/P1-design.md` mục A7a, B6a. Schema nằm ở `contracts/api-common.schema.json`, `contracts/api-seller.schema.json`, `contracts/api-buyer.schema.json` và (trợ lý) `contracts/assistant.schema.json`; ví dụ ở `contracts/examples/valid/`. Payload của hàm AI xem `ai.md`; bảng dữ liệu xem `data.md`.

## 1. Quy ước

- **Một tên miền:** web và API cùng chạy sau một tên miền CloudFront. Mọi endpoint có tiền tố `/api`. Web gọi đường dẫn tương đối (`fetch("/api/...")` qua client sinh từ type), nên không cần CORS và cookie là first-party.
- **JSON:** body là JSON, tên trường `snake_case`, giá trị enum `lower_snake_case`. Mọi request có body phải gửi header `Content-Type: application/json`; thiếu hoặc sai header thì `400 validation_failed`. Kiểu được kiểm chặt: `"5"` không được nhận thay cho số 5, và khóa lạ bị từ chối. Thời gian theo ISO 8601 UTC có `Z`, ví dụ `2026-11-29T08:02:00.000Z`. Tiền là số nguyên VND.
- **Kiểu dữ liệu:**
  - Web: `import type { BeatView } from "@refundguard/contracts/types"`.
  - `services/api`: `from app.schemas.generated import BeatView`.
  - Kiểm lúc chạy: nạp `@refundguard/contracts/bundle.schema.json` vào Ajv2020 (`strictTuples: false`) cùng `ajv-formats`, rồi lấy validator `bundle.schema.json#/$defs/<tên>`.
- **Mock:** mỗi request và response có ít nhất một ví dụ `contracts/examples/valid/<def>.<ca>.json`. B dựng mock từ các file này.
- **Định danh:**

  | Trường | Dạng | Ví dụ |
  |---|---|---|
  | `shop_id` | 8 ký tự `[a-hjkmnp-z2-9]`, nằm trong link shop | `k7m4q2xa` |
  | `request_id`, `product_id`, `image_id` | ULID 26 ký tự | `01KB2Y3J6Q8W4N5T7V9XAC0DEF` |
  | `item_id` | Một dòng của đơn: `i1`–`i10` theo thứ tự dòng. Một dòng là một sản phẩm kèm số lượng (`quantity`, 1–99); một đơn không có hai dòng cùng sản phẩm | `i2` |
  | Email | Chữ thường, tối đa 254 ký tự. Web cắt khoảng trắng và đổi về chữ thường trước khi gửi | `minh.tran@example.com` |
  | `order_code` | Viết hoa, 3–32 ký tự `[A-Z0-9_-]`. Mã gợi ý có dạng `DH-` + 6 ký tự ngẫu nhiên | `DH-7K2Q9M` |
  | Số điện thoại | 10 chữ số, bắt đầu bằng `0`. Web bỏ khoảng trắng và đổi `+84` thành `0` trước khi gửi | `0912345678` |

- **Dữ liệu cá nhân:** họ tên, số điện thoại và email của người bán, họ tên và email của người mua, không bao giờ nằm trong URL, query string, mã QR hay log. Form không có trường địa chỉ (`docs/plan.md` mục 0). Người mua không còn nhập số điện thoại.
- **Kiểm body:** body sai schema thì trả `400 validation_failed`, kèm `details.fields`.

## 2. Xác thực và chống lạm dụng

| Thành phần | Quy tắc |
|---|---|
| Cookie người bán | `tk_seller`. Giá trị là `base64url(payload).base64url(HMAC-SHA256)` (base64url không đệm `=`), với payload `{"v":1,"typ":"seller","shop_id","exp"}`; `exp` là epoch tính bằng giây, số nguyên. Ký bằng khóa trong SSM `/thatkhong/{stage}/session-signing-key`: API giải mã base64 và đòi đúng 32 byte, sai thì fail closed. Hạn 7 ngày. Thuộc tính `HttpOnly; Secure; SameSite=Lax; Path=/api/seller`. Hết hạn hoặc sai chữ ký thì `401 unauthenticated` |
| Đăng nhập sai | Mỗi số điện thoại sai 5 lần thì khóa 15 phút (`429 login_locked`, kèm `details.retry_after_s`); chính lần sai thứ 5 đã nhận `429`. Sai số điện thoại hay sai mật khẩu đều trả cùng một lỗi `invalid_credentials` |
| Mật khẩu | Chuẩn hóa NFKC, rồi băm bằng `hashlib.scrypt` (n=2^14, r=8, p=1, dklen=32), muối ngẫu nhiên 16 byte. Tài khoản dùng thử (C5) cũng tạo qua đúng hàm băm này |
| Cookie người mua | `tk_buyer`, cấp khi gửi yêu cầu xong. Payload `{"v":1,"typ":"buyer","shop_id","request_id","dev","exp"}`, trong đó `dev` là mã thiết bị ngẫu nhiên. Hạn 30 phút. `HttpOnly; Secure; SameSite=Lax; Path=/api/buyer` |
| Chuyển thiết bị | `POST /api/buyer/session/handoff` tạo token 32 byte (base64url, 43 ký tự), hạn 10 phút, dùng một lần. URL có dạng `https://<tên miền>/h#<token>`: token nằm sau `#` nên không bao giờ tới server hay log. Đổi token thì `dev` trong phiên được thay mới; cookie cũ trên máy tính nhận `409 session_moved` |
| Tra mã đơn sai | Mỗi IP được sai tối đa 5 lần trong 10 phút. Từ lần tra thứ 6 trở đi (đúng hay sai) trả `429 lookup_locked` cho tới hết cửa sổ 10 phút. Mã đơn sai không gọi mô hình nào |
| IP người mua | Lấy từ header `CloudFront-Viewer-Address`. CloudFront luôn gắn cổng nguồn ở cuối, kể cả với IPv6 không có ngoặc vuông (`2001:db8::1:443`); API bỏ phần cổng trước khi dùng. Khi đếm lần tra sai và giới hạn tần suất (C2b, C4), IPv6 tính theo prefix /64, vì một máy dễ đổi địa chỉ trong cùng /64. Lưu dạng HMAC-SHA256 rút gọn, không lưu IP thô |
| Giới hạn tần suất | Đếm theo ngày UTC bằng `ADD` nguyên tử có điều kiện, nên N lần gọi đồng thời không vượt quá N. Vượt giới hạn thì `429 rate_limited`, kèm `details.retry_after_s` là số giây tới 0 giờ UTC hôm sau, và không gọi hàm AI. Sáu giới hạn: (1) mỗi IP (IPv6 theo /64) gửi tối đa `RATE_REQUESTS_PER_IP_DAY` yêu cầu mỗi ngày, mặc định 20, kiểm ở endpoint 20 sau khi đơn và `items` hợp lệ, trước `classify`; (2) mỗi shop mở tối đa `RATE_SESSIONS_PER_SHOP_DAY` phiên chụp mỗi ngày, mặc định 40, đếm ở endpoint 20 chỉ khi yêu cầu có phiên chụp (nhịp bổ sung nằm trong cùng phiên nên không tính thêm); shop đã hết lượt thì bị chặn trước khi gọi `classify`; (3) mỗi shop xin tối đa `RATE_IMAGES_PER_SHOP_DAY` URL tải ảnh sản phẩm mỗi ngày, mặc định 60, ở endpoint 6; (4) (P1) mỗi shop hỏi trợ lý tối đa `RATE_ASSISTANT_PER_SHOP_DAY` câu mỗi ngày, mặc định 30, ở endpoint 32 (một câu hỏi là một lượt, dù chạy mấy vòng); (5) (E1) mỗi shop gửi tối đa `RATE_EMAILS_PER_SHOP_DAY` email quyết định mỗi ngày, mặc định 50; (6) (E1) mỗi địa chỉ nhận tối đa `RATE_EMAILS_PER_RECIPIENT_DAY` email mỗi ngày, mặc định 5, tính theo địa chỉ đã chuẩn hóa (chữ thường, bỏ `+tag`; với `gmail.com` và `googlemail.com` còn bỏ dấu chấm và coi là một tên miền; xem `data.md`); cả hai ở endpoint 15 (mục "Email quyết định cho người mua"), để không ai dùng hệ thống gửi thư rác tới địa chỉ người khác. Hai giới hạn (5), (6) khác bốn giới hạn trên: hết lượt **không** trả `429`; email thành `failed` còn quyết định vẫn lưu, và chỗ đã giữ không bao giờ được trả lại. Với bốn giới hạn đầu, bước sau thất bại (`503 daily_cap_reached`, `502 ai_unavailable`, ghi có điều kiện thất bại) thì chỗ đã giữ ở endpoint 20 được trả lại, để lỗi của hệ thống không ăn vào giới hạn của người mua. Mặc định nới vì giám khảo có thể dùng chung một Wi-Fi; trần chi phí theo ngày mới là giới hạn chính |
| Chặn gọi thẳng API Gateway | CloudFront gắn header `X-Origin-Verify` với giá trị bí mật trong SSM `/thatkhong/{stage}/origin-verify-secret`. Lambda trả `403 forbidden` nếu header sai. Chỉ stage `local` (chạy local, test) được để biến `ORIGIN_VERIFY_SECRET` rỗng để bỏ qua kiểm tra. Stage đã deploy mà biến rỗng thì mọi request trả `500 internal_error` (fail closed), thay vì để API mở |
| CSRF | Cookie `SameSite=Lax`, và API chỉ nhận body JSON |
| Bộ nhớ đệm | Mọi phản hồi API có `Cache-Control: no-store`, và web gọi API với `cache: "no-store"`. Safari giữ phản hồi `410` không có header bộ nhớ đệm tới 1 năm |
| Trần chi phí | Ở bước gửi yêu cầu (20): chi phí ngày đã chạm trần cứng thì `503 daily_cap_reached`, không gọi mô hình nào. Dưới trần thì API ước tính chi phí của yêu cầu trước khi mở camera; ngân sách còn lại tới trần mềm không đủ thì mọi món được thẩm định bằng hạng `fast` (Haiku). Phiên đang chụp dở vẫn chụp tiếp được (C4). (P1) Trợ lý (32): chạm trần cứng trước khi gọi mô hình thì `503 daily_cap_reached`; chạm giữa vòng lặp thì dừng và trả câu cố định (endpoint 32). Chi phí mọi vòng của trợ lý cộng vào `cost#<ngày>` |

## 3. Mã lỗi

Mọi phản hồi không phải 2xx có body `ApiErrorResponse`: `{"error": {"code", "message_vi", "details"}}`. `message_vi` là câu hiển thị được cho người dùng.

| HTTP | `code` | Khi nào |
|---|---|---|
| 400 | `validation_failed` | Body sai schema; `details.fields` liệt kê trường sai |
| 401 | `unauthenticated` | Thiếu cookie, cookie sai hoặc hết hạn |
| 401 | `invalid_credentials` | Sai số điện thoại hoặc mật khẩu |
| 403 | `forbidden` | Sai `X-Origin-Verify`, hoặc tài nguyên thuộc shop khác |
| 404 | `not_found`, `shop_not_found`, `product_not_found`, `order_not_found` | Không có tài nguyên |
| 409 | `phone_taken` | Số điện thoại đã đăng ký |
| 409 | `order_code_taken` | Mã đơn đã có trong shop |
| 409 | `product_in_use` | Sản phẩm đã có trong đơn hàng nên không sửa hay xóa được (`message_vi`: "Sản phẩm đã có trong đơn hàng nên không sửa hay xóa được") |
| 409 | `order_has_requests` | Đơn đã có yêu cầu hoàn hàng nên không sửa hay xóa được (`message_vi`: "Đơn đã có yêu cầu hoàn hàng nên không sửa hay xóa được") |
| 409 | `request_exists` | Khi gửi yêu cầu: có dòng (sản phẩm) đã nằm trong một yêu cầu đang mở ("Món này đã gửi yêu cầu"). Khi tra mã đơn (19): mọi dòng của đơn đều đã có yêu cầu ("Đơn này đã gửi yêu cầu") |
| 409 | `beat_not_ready` | Xin URL tải ảnh cho nhịp chưa được phát |
| 409 | `session_complete` | Phiên không còn nhịp nào để chụp: đã chụp xong, đang thẩm định (`assessing`), hoặc (P1) giai đoạn chụp thêm đã kết thúc |
| 409 | `session_moved` | Phiên đã chuyển sang thiết bị khác |
| 409 | `invalid_state` | Sai trạng thái, ví dụ báo xong sai lần thử |
| 409 | `already_decided` | (F5) Quyết định (15): có món trong body đã có quyết định. `message_vi`: "Sản phẩm này đã có quyết định. Muốn đổi, hãy mở lại yêu cầu." Không ghi gì, không gửi email |
| 410 | `session_expired` | Quá 30 phút kể từ lúc gửi yêu cầu |
| 410 | `beat_closed` | Đã quá hạn nhịp cộng 5 giây |
| 410 | `handoff_invalid` | Token chuyển thiết bị sai, đã dùng hoặc hết hạn |
| 413 | `frame_too_large` | Khung hình lớn hơn 1,5 MB |
| 422 | `item_not_in_order` | Khi gửi yêu cầu, có `item_id` không phải một dòng của đơn |
| 422 | `frames_missing` | Báo xong nhịp nhưng thiếu khung hình trên S3; không tính lần thử |
| 429 | `login_locked`, `lookup_locked`, `rate_limited` | Bị khóa tạm hoặc giới hạn tần suất; có `details.retry_after_s` |
| 502 | `ai_unavailable` | Không gọi được hàm AI khi tạo yêu cầu; người mua gửi lại được. (P1) Cũng khi hỏi trợ lý (32): không gọi được hàm AI, hoặc lỗi mô hình sau khi runner đã gọi lại; người bán hỏi lại được và chỗ trong giới hạn ngày được trả |
| 503 | `daily_cap_reached` | Vượt trần chi phí theo ngày |
| 500 | `internal_error` | Lỗi khác |

## 4. Endpoint hệ thống

| # | Method và path | Body | 2xx | Ghi chú |
|---|---|---|---|---|
| 0 | `GET /api/health` | — | 200 `Health` | Không cần cookie, không đọc DynamoDB. `version` lấy từ biến `APP_VERSION` (mặc định `0.1.0`, tối đa 40 ký tự) |

## 5. Endpoint người bán

Mọi endpoint trừ đăng ký và đăng nhập cần cookie `tk_seller`. Shop chỉ đọc và sửa được dữ liệu có `shop_id` của chính mình.

| # | Method và path | Body | 2xx | Lỗi riêng |
|---|---|---|---|---|
| 1 | `POST /api/seller/register` | `SellerRegisterRequest` | 201 `SellerProfile`, đặt cookie | `phone_taken` |
| 2 | `POST /api/seller/login` | `SellerLoginRequest` | 200 `SellerProfile`, đặt cookie | `invalid_credentials`, `login_locked` |
| 3 | `POST /api/seller/logout` | — | 204, xóa cookie | — |
| 4 | `GET /api/seller/me` | — | 200 `SellerProfile` | — |
| 5 | `GET /api/seller/shop-link` | — | 200 `ShopLink` | — |
| 6 | `POST /api/seller/product-images` | — | 201 `ProductImageUpload` | `rate_limited` |
| 7 | `POST /api/seller/products` | `ProductCreateRequest` (tên, `price_vnd`, ảnh) | 201 `Product` | `validation_failed` (ảnh chưa tải lên) |
| 8 | `GET /api/seller/products` | — | 200 `ProductList` (mỗi `Product` có `in_use`) | — |
| 9 | `GET /api/seller/order-code-suggestion` | — | 200 `OrderCodeSuggestion` | — |
| 10 | `POST /api/seller/orders` | `OrderCreateRequest` | 201 `Order` | `order_code_taken`, `product_not_found` |
| 11 | `POST /api/seller/orders/trial` | — | 201 `Order` (`is_trial: true`) | `product_not_found` (shop chưa có sản phẩm mẫu) |
| 12 | `GET /api/seller/orders` | — | 200 `OrderList` | — |
| 13 | `GET /api/seller/requests?label=&status=&order_code=` | — | 200 `RequestList` | — |
| 14 | `GET /api/seller/requests/{request_id}` | — | 200 `RequestDetail` | `not_found` |
| 15 | `POST /api/seller/requests/{request_id}/decision` | `DecisionRequest` | 200 `RequestDetail` | `invalid_state` khi `status` không phải `ready`, `needs_human` hoặc (P1) `awaiting_extra`; (F5) `already_decided` khi một món trong body đã có quyết định |
| 16 | `POST /api/seller/requests/{request_id}/reopen` | — | 200 `RequestDetail` | `invalid_state` (đã mở lại) |
| 17 | `DELETE /api/seller/requests/{request_id}/frames` | — | 200 `RequestDetail` (`frames_deleted: true`) | — |
| 28 | `PATCH /api/seller/products/{product_id}` | `ProductUpdateRequest` | 200 `Product` | `product_not_found`, `product_in_use`, `validation_failed` |
| 29 | `DELETE /api/seller/products/{product_id}` | — | 204 | `product_not_found`, `product_in_use` |
| 30 | `PUT /api/seller/orders/{order_code}` | `OrderUpdateRequest` | 200 `Order` | `order_not_found`, `order_has_requests`, `product_not_found`, `validation_failed` |
| 31 | `DELETE /api/seller/orders/{order_code}` | — | 204 | `order_not_found`, `order_has_requests` |
| 32 (P1) | `POST /api/seller/assistant` | `AssistantRequest` | 200 `AssistantReply` | `validation_failed`, `rate_limited`, `daily_cap_reached`, `ai_unavailable` |

Ghi chú:

- **Đăng ký:** tạo shop với `shop_id` ngẫu nhiên và tài khoản theo số điện thoại; `shop_url` = `{PUBLIC_BASE_URL}/s/{shop_id}`. Đăng ký có `email` (bắt buộc, chữ thường, tối đa 254 ký tự): đây là thông tin liên hệ, không dùng để đăng nhập; đăng nhập vẫn bằng số điện thoại. Họ tên và tên shop được cắt khoảng trắng hai đầu; chỉ có khoảng trắng thì `400 validation_failed`, nên form web cũng cắt như vậy. Trang người mua chỉ hiện `shop_name`, không hiện họ tên người bán.
- **Đăng xuất (3):** cần cookie hợp lệ như mọi endpoint người bán khác; không có phiên thì `401`, và không xóa gì. Nhờ vậy một trang lạ không ép người bán đăng xuất được.
- **Ảnh gốc:** gọi (6) tối đa 3 lần, `PUT` từng file JPEG lên `upload_url` với header `Content-Type: image/jpeg`, rồi gọi (7) với các `image_id`. API kiểm từng ảnh có trên S3 và nằm dưới `references/{shop_id}/`. Sửa sản phẩm (28) dùng cùng quy trình khi đổi ảnh: `image_ids` thay toàn bộ danh sách ảnh, và chỉ id chưa có trong sản phẩm mới phải kiểm trên S3.
- **Tạo đơn (10):** một đơn có 1–10 dòng; mỗi dòng là một sản phẩm **khác nhau** của shop, kèm `quantity` 1–99 (thiếu thì 1).
  - `product_id` lặp lại trong đơn thì `400 validation_failed` ở `items.<n>.product_id` (`<n>` là chỉ số của dòng lặp, tính từ 0). Schema không diễn tả được luật này, nên route tự kiểm. `quantity` ngoài 1–99, hay không phải số nguyên, cũng là `400 validation_failed`.
  - Dòng không có `price_vnd` thì lấy giá hiện tại của sản phẩm; có thì dùng giá đó (giá của **một** chiếc), ví dụ khi giảm giá.
  - `product_id` không có trong shop thì `404 product_not_found`.
  - `line_value_vnd` = `price_vnd` × `quantity`; `order_value_vnd` = tổng `line_value_vnd`. Body không có hai trường này.
  - `item_id` vẫn gán `i1`…`i10` theo thứ tự dòng; API chép tên sản phẩm (`items[].product_name`), đặt `has_requests: false` và tạo sẵn `active_requests: {}` (`data.md`, bảng `orders`).
- **Đơn dùng thử (C5):** tạo đơn có mã gợi ý ngẫu nhiên, gồm 1 hoặc 2 dòng, mỗi dòng một sản phẩm mẫu (`is_sample`) **khác nhau** chọn ngẫu nhiên trong shop, giá lấy từ sản phẩm, `quantity` ngẫu nhiên 1–3. Shop chỉ có 1 sản phẩm mẫu thì đơn có 1 dòng; chưa có sản phẩm mẫu nào thì `product_not_found`. Tài khoản dùng thử dùng nút này để mỗi giám khảo có một mã đơn riêng.
- **Danh sách đơn (12):** `active_requests` của mỗi đơn liệt kê từng dòng (`item_id`) đang bị khóa, kèm yêu cầu giữ khóa (một yêu cầu có thể giữ nhiều dòng), trạng thái của yêu cầu và nhãn của dòng. Yêu cầu đã mở lại không nằm trong đó. Món được mở lại bởi quyết định `request_more_evidence` (15) cũng không nằm trong đó, dù yêu cầu cũ vẫn `ready`. `has_requests` khác `active_requests`: nó là `true` từ lần đầu đơn có một yêu cầu và giữ nguyên `true` kể cả khi mọi yêu cầu đã mở lại; web dùng nó để khóa nút sửa, xóa và để lọc đơn cho tab "Yêu cầu hoàn hàng". MVP không phân trang; trả tối đa 500 đơn mới nhất (theo `created_at`), giống hộp yêu cầu.
- **Hộp yêu cầu (13):**
  - Nhãn của yêu cầu là nhãn tệ nhất trong các món, xếp từ tệ tới tốt: `suspected_fake` → `need_more_evidence` → `not_photo_verified` → `trusted`. `trust_score` của yêu cầu là điểm thấp nhất trong các món có điểm. Cả hai là null cho tới khi mọi món đều có nhãn.
  - Không truyền `label` thì trả mọi yêu cầu có ít nhất một món nhóm (a) hoặc (b). `label=<nhãn>` trả các yêu cầu có ít nhất một món mang nhãn đó; `label=not_photo_verified` là tab "Chưa xác thực bằng ảnh". `status=` lọc thêm theo trạng thái.
  - Thứ tự xếp theo rủi ro: `needs_human` → `suspected_fake` → `need_more_evidence` → `not_photo_verified` → `trusted` → `assessing` → `awaiting_extra` → `capturing` → `capture_expired` → `reopened`. Cùng hạng thì `trust_score` thấp đứng trước, rồi mới tới yêu cầu mới hơn.
  - (P1) Yêu cầu `awaiting_extra` đã có kết luận vòng đầu của mọi món, nên đã có nhãn và điểm của yêu cầu (nhãn tệ nhất trong các món, có thể là `suspected_fake` nếu có món khác như vậy). Nó xếp theo nhãn đó như yêu cầu `ready`; hạng `awaiting_extra` trong chuỗi trên chỉ dùng khi yêu cầu chưa có nhãn. Yêu cầu hiện ngay khi có kết luận, và ở tab "Cần thêm bằng chứng" khi có món mang nhãn đó (tab lọc theo nhãn từng món). `status=awaiting_extra` lọc được riêng.
  - (P1) Đường đọc này cũng kiểm hạn chụp thêm trước khi trả (`data.md`, "Hạn 10 phút"): không hàng nào còn `awaiting_extra` sau hạn.
  - (F3) Và kiểm hạn chụp 30 phút (`data.md`, "Hạn chụp 30 phút"): yêu cầu `capturing` đã quá `capture_expires_at` được kết thúc thành `capture_expired` (kèm gỡ khóa dòng đơn) trước khi trả, cả khi lọc `order_code=`. Người bán không bao giờ thấy `capturing` sau `capture_expires_at`.
  - `order_code=<mã>` chỉ trả các yêu cầu của đúng đơn đó, xếp mới nhất trước (không xếp theo rủi ro). Mã được chuẩn hóa như mã đơn (bỏ khoảng trắng, viết hoa); không có đơn nào khớp thì trả danh sách rỗng, không phải `order_not_found`. Khi có `order_code=`, danh sách gồm **mọi** yêu cầu của đơn, kể cả yêu cầu chỉ có món nhóm (c): bộ lọc mặc định "có ít nhất một món nhóm (a) hoặc (b)" không áp; `label=` và `status=` vẫn áp nếu truyền. Web dùng nó để mở các lần gửi yêu cầu của một đơn.
  - Mỗi `items[]` của `RequestSummary` có `quantity` và `line_value_vnd` (chép từ dòng đơn lúc gửi yêu cầu).
  - MVP không phân trang; trả tối đa 500 yêu cầu mới nhất.
- **Trang kết luận (14):** URL ảnh là presigned GET hạn 15 phút, sinh lại mỗi lần gọi. Khi `status` là `assessing`, web gọi lại endpoint này mỗi 2 giây; khi là `awaiting_extra` (P1), mỗi **5 giây** (không phải 2), vì chỉ chờ người mua chụp hoặc hết hạn. Mỗi món là một dòng của đơn (`item_id`, kèm `product_id`, `product_name`, `price_vnd`, `quantity`, `line_value_vnd`) và có kết luận riêng (`items[].verdict`); kết luận và quyết định "hoàn" áp cho cả dòng, tức toàn bộ số lượng, với giá trị hoàn là `line_value_vnd`; `verdict` là null với món nhóm (c), và cho tới khi món đó thẩm định xong. `buyer` gồm họ tên và email. Ảnh căn cứ của mỗi món đặt tên theo vai trò nhịp: `overview`, `closeup`, `rotate` (khi server chọn món đó cho nhịp đổi góc), `reference_1`–`reference_3`, và `sibling_1`–`sibling_3`. Ba tên sau giữ trong hợp đồng nhưng server không còn trả, vì một đơn không có hai dòng cùng sản phẩm. API nối link trang shop (`{PUBLIC_BASE_URL}/s/{shop_id}`) vào cuối tin `request_more_evidence` khi trả (14) và (15); kết luận lưu trong DynamoDB không đổi. (E1) `RequestDetail.emails` (không bắt buộc, có thể `null`) liệt kê các email quyết định đã soạn cho yêu cầu này, mới nhất cuối: xem "Email quyết định cho người mua" dưới đây.
  - (P1) `RequestDetail` thêm `extra_deadline_at` (không bắt buộc; chuỗi thời gian hoặc null): hạn của lời mời chụp thêm, có giá trị khi `awaiting_extra`. `RequestItemView` thêm `extra_beat` (không bắt buộc): `{status, target_signal, beat_index}` hoặc null (`status`: `pending` \| `done` \| `expired` \| `cancelled`, `data.md`). `target_signal` chỉ người bán thấy. `capture` có thêm nhịp `role: extra` (cùng `CaptureBeatView`, đánh số tiếp sau các nhịp ban đầu); `evidence_images` của món có thêm ảnh `extra` sau khi nhịp bổ sung đã được chụp.
  - (P1) Đọc yêu cầu `awaiting_extra` đã quá `extra_deadline_at` thì kiểm hạn trước khi trả (`data.md`, "Hạn 10 phút"): người bán không bao giờ thấy `awaiting_extra` sau hạn.
  - (F3) Đọc yêu cầu `capturing` đã quá `capture_expires_at` thì kết thúc thành `capture_expired` trước khi trả (`data.md`, "Hạn chụp 30 phút"). Danh sách đơn (12) cũng làm vậy với các yêu cầu đang giữ khóa dòng: dòng của yêu cầu đã hết hạn chụp không còn trong `active_requests` của đơn.
- **Quyết định (15):** body liệt kê quyết định của một hoặc nhiều món (dòng); quyết định áp cho cả dòng, kể cả khi `quantity` lớn hơn 1. Món không có trong body giữ quyết định của nó. (F5) **Mỗi món chỉ quyết định một lần** (xem mục dưới). `item_id` lặp lại hoặc không thuộc yêu cầu thì `400 validation_failed`. Mỗi món ghi thêm một dòng nhật ký `decision_recorded`. Tin nhắn soạn sẵn nằm trong kết luận của từng món (`items[].verdict.reply_drafts`). Nghi giả luôn do người quyết định; API không tự hoàn tiền. (E1) Web không còn hiện ô "Tin nhắn soạn sẵn" ở trang kết luận; `reply_drafts` vẫn trả cho trợ lý và MCP. Thay vào đó, mỗi lần gọi (15) thành công, API soạn **một** email theo đúng các quyết định trong body và gửi tới `buyer_email` của yêu cầu, **sau khi** quyết định đã lưu; xem "Email quyết định cho người mua" dưới đây. (15) vẫn trả `200` dù email gửi lỗi.
  - **Xin thêm bằng chứng tự mở lại món (C2h):** món có `decision: request_more_evidence` được mở lại để người mua gửi yêu cầu mới bằng cùng mã đơn. Trong cùng `TransactWriteItems` với việc ghi quyết định, API gộp mọi món cần mở vào **một** Update trên item `orders`: `REMOVE active_requests.<item_id>`, mỗi món có điều kiện `= request_id` của yêu cầu này (API đọc đơn trước để biết món nào còn khóa của yêu cầu này; điều kiện thất bại do đua thì đọc lại và thử lại). Chỉ món có quyết định đó được mở; món `refund` hay `reject` trong cùng lần gọi giữ khóa. Món mà khóa không còn thuộc yêu cầu này (đã mở trước đó, hoặc một yêu cầu mới đang giữ) thì bỏ qua phần mở khóa, không lỗi, và không gỡ khóa của yêu cầu khác. **Trạng thái yêu cầu không đổi** (vẫn `ready` hoặc `needs_human`, không thành `reopened`); yêu cầu cũ vẫn nằm trong hộp với quyết định "Xin thêm bằng chứng". Món đã có quyết định thì không quyết định lại được (`already_decided`), nên không có chuyện đổi quyết định rồi khóa lại món; chỉ (20) mới đặt khóa. Dòng nhật ký `decision_recorded` của món được mở có thêm câu "Món được mở lại để người mua gửi yêu cầu mới." (không thêm giá trị enum). `has_requests` của đơn vẫn `true`.
  - (P1) Endpoint này nhận quyết định cả khi yêu cầu `awaiting_extra` (quy tắc 11 của `AGENTS.md`). Quyết định kết thúc giai đoạn chụp thêm theo lối (c) của `data.md`: các món `pending` thành `cancelled`, phiên thành `complete`, yêu cầu về `ready` (giữ kết luận vòng đầu, kể cả món `done` chưa thẩm định lại), nhật ký `extra_beat_cancelled` cho từng món bị hủy, trong cùng một `TransactWriteItems` với việc ghi quyết định (và, với món `request_more_evidence`, với việc mở khóa món ở trên). Người mua đang chụp nhịp bổ sung sẽ nhận `409 session_complete` ở lần gọi (26) kế tiếp.
  - **(F5) Mỗi món chỉ quyết định một lần.** Món có `decision` khác null (thiếu hoặc null đều là chưa quyết định) không nhận quyết định thứ hai. Muốn làm lại, người bán dùng Mở lại (16); người mua gửi yêu cầu mới. Cách làm, áp cho cả đường thường (`ready`, `needs_human`) lẫn đường `awaiting_extra`:
    - Một lần gọi có **bất kỳ** món nào đã có `decision` thì trả `409 already_decided` cho cả lần gọi: không ghi gì, không tăng `decision_rounds`, không soạn và không gửi email, không ghi nhật ký. Kiểm này đứng sau kiểm trạng thái: yêu cầu `reopened` hay `assessing` vẫn trả `invalid_state`.
    - Ghi có điều kiện cho **từng** món của body, trong cùng `UpdateItem` hoặc `TransactWriteItems` hiện có: `attribute_not_exists(items[n].decision) OR attribute_type(items[n].decision, :null)` (dòng do (20) tạo ra có `decision: NULL` chứ không thiếu thuộc tính, nên NULL cũng tính là chưa quyết định). Hai lần gọi đua nhau cho cùng một món thì chỉ một lần thắng.
    - Điều kiện thất bại thì đọc lại hàng: món đã có quyết định thì `409 already_decided`; trạng thái đã đổi thì `409 invalid_state`; còn lại (chỉ `decision_rounds` đổi) thì soạn lại email và thử lại như E2, tối đa `_DECIDE_ROUNDS` lần.
    - Mỗi lần gọi thành công vẫn đúng một email như E1. Vì món không bao giờ được quyết định hai lần, không còn lượt "đã cập nhật quyết định" qua (15).
  - (P1) Nếu hạn chụp thêm vừa hết và có món `done` cần thẩm định lại, yêu cầu đã về `assessing` trước khi quyết định tới, nên quyết định nhận `invalid_state`; web gọi lại (14) rồi quyết định khi yêu cầu `ready`.
- **Mở lại (16):** yêu cầu chuyển `reopened`, và khóa của các món còn trỏ vào yêu cầu này được xóa (`active_requests.<item_id>` trong bảng `orders`; API đọc đơn trước, mỗi món có điều kiện `= request_id` của yêu cầu). Món của các yêu cầu khác giữ nguyên, kể cả món đã được mở bởi quyết định `request_more_evidence` (15) rồi bị một yêu cầu mới giữ: khóa đó không bao giờ bị gỡ và không gây `409`. Không món nào còn khóa thì chỉ chuyển yêu cầu sang `reopened`. Điều kiện hoặc trạng thái đổi giữa lúc đọc và lúc ghi thì API đọc lại và thử lại; yêu cầu đã `reopened` thì `409 invalid_state`. Người mua gửi được yêu cầu mới cho các món đó bằng cùng mã đơn. Dùng khi người lạ gửi hộ, hoặc khi cần người mua chụp lại. `has_requests` của đơn vẫn là `true`: đơn không bao giờ sửa hay xóa được nữa.
  - (P1) Mở lại khi yêu cầu `awaiting_extra` kết thúc giai đoạn chụp thêm như lối (c) của `data.md`, trong cùng `TransactWriteItems` với việc mở lại: các món `pending` thành `cancelled`, phiên thành `complete`, nhật ký `extra_beat_cancelled` cho từng món. Kết quả thẩm định lại (nếu đang chạy) chỉ được ghi với điều kiện `status = assessing`; yêu cầu đã `reopened` thì bỏ kết quả. Phía người mua, phiên đang `complete` rồi thành `expired` ở lần gọi kế tiếp, và (21)–(26) trả `410 session_expired` (mục 6, bullet "Hạn").
- **Sửa và xóa (28–31):**
  - sản phẩm `in_use` (có trong ít nhất một đơn còn tồn tại) thì (28) và (29) trả `409 product_in_use`; đơn có `has_requests` thì (30) và (31) trả `409 order_has_requests`. Thứ tự kiểm: tài nguyên có tồn tại và thuộc shop (404) → điều kiện 409 → body (400);
  - (28) `PATCH`: chỉ đổi các trường có trong body (tên, `price_vnd`, `image_ids`); body rỗng `{}` thì `400 validation_failed`. Ảnh mới kiểm như ở (7). `in_use` của sản phẩm trả về là `false`, vì sản phẩm không dùng mới sửa được;
  - (30) `PUT` thay **toàn bộ** danh sách dòng bằng `items` mới, theo đúng luật của "Tạo đơn (10)" (1–10 dòng, sản phẩm khác nhau, `quantity` 1–99, giá mặc định lấy từ sản phẩm lúc sửa). API gán lại `item_id` `i1`…`i10` theo thứ tự mới, tính lại `line_value_vnd` và `order_value_vnd`, và **không đổi** mã đơn, `created_at`, `is_trial`. Trường lạ như `order_code` trong body thì `400 validation_failed`;
  - (29) và (31) trả `204`, không body. Xóa sản phẩm không xóa ảnh gốc trên S3 (để lifecycle hay việc sau dọn); xóa đơn xóa luôn item `orders`;
  - hai việc kiểm `in_use` và `has_requests` có điều kiện ghi trong `data.md`; một đơn tạo đúng lúc đang xóa sản phẩm có thể lọt, chấp nhận ở MVP.

### Email quyết định cho người mua (15, E1)

Chốt ngày 02/12. Phần này là hợp đồng; mã gửi là việc của E2. Dữ liệu: `data.md` (bảng `requests`, `counters`); hạ tầng: `infra.md`; web: `docs/10-web-guide.md` mục 4.4.

**Thứ tự: ghi quyết định rồi mới gửi.**

1. Ghi quyết định như hiện nay. Trong **cùng giao dịch** ghi quyết định (cùng `UpdateItem` hay `TransactWriteItems`, tùy đường mà (15) đi): tăng `decision_rounds` thêm 1 và thêm vào `emails` một bản ghi `status: pending` đã soạn sẵn `subject` và `body_text`. `email_id` = `{request_id}-{round}` với `round` là giá trị `decision_rounds` mới: đây là khóa chống gửi trùng. Điều kiện ghi gồm `decision_rounds` còn đúng giá trị đã đọc (hoặc `attribute_not_exists(decision_rounds)` khi hàng chưa có) và trạng thái còn quyết định được. Điều kiện `decision_rounds` thua (một lần gọi (15) khác vừa ghi trước) thì đọc lại hàng: nếu trạng thái vẫn còn quyết định được thì soạn lại email với `round` mới rồi ghi lại, tối đa `_DECIDE_ROUNDS` lần (mọi đường của (15), kể cả đường thường `_write_decisions` mà nay chưa thử lại); hết lượt hoặc trạng thái đã đổi thì `409 invalid_state`. Lời gọi thua cuộc vẫn ra email riêng của nó, với `round` kế tiếp. Mỗi lần gọi (15) thành công là đúng một lượt và đúng một bản ghi; web giữ nút "Gửi quyết định" vô hiệu cho tới khi (15) trả lời để không bấm đúp.
2. Sau khi giao dịch thành công, nếu stage là `local` hoặc `EMAIL_SENDING_ENABLED` tắt thì bản ghi thành `not_sent` và dừng. Nếu không, giữ chỗ hai giới hạn theo thứ tự shop rồi người nhận (mục 2, `data.md` bảng `counters`), rồi gửi qua `smtp.gmail.com`, cổng 587, STARTTLS, bằng tài khoản Gmail riêng của sản phẩm.
   - Hết lượt thì không gửi: bản ghi thành `failed` với `error_code` là `rate_limited_shop` hoặc `rate_limited_recipient`. Chỗ đã giữ không được trả lại.
   - Lỗi tạm thời (mất kết nối, timeout, SMTP 4xx) xảy ra **trước** lúc gửi xong thân thư thì thử lại đúng 1 lần, nên một email có tối đa 2 lần thử (`attempts`). "Trước" nghĩa là trước dấu "." kết thúc lệnh DATA đã được gửi đi. Lỗi từ lúc đó trở đi (kể cả timeout khi chờ phản hồi sau DATA) ghi `smtp_unavailable` và **không** thử lại, vì thư có thể đã tới người mua và thử lại sẽ gửi hai thư. Lỗi đăng nhập (`smtp_auth`) và bị từ chối (SMTP 5xx, `smtp_rejected`) không thử lại. Hết lần thử mà vẫn lỗi tạm thời trước DATA thì `smtp_unavailable`.
   - 6 giây là **hạn tổng theo đồng hồ** cho cả một lần thử (kết nối, EHLO, STARTTLS, AUTH, MAIL, RCPT, DATA), không phải `timeout=` của từng thao tác socket: bộ đếm giờ bắt đầu khi mở kết nối và mọi thao tác dùng phần thời gian còn lại. Không mở lần thử 2 nếu thời gian còn lại của request không đủ cho một lần thử đầy đủ (6 giây) cộng phần ghi kết quả và nhật ký (đề nghị dự phòng 3 giây, tính từ thời gian còn lại của Lambda), để (15) luôn dưới 29 giây. Cả bước gửi dưới 15 giây.
3. Cập nhật bản ghi thành `sent` (kèm `sent_at`) hoặc `failed`, **có điều kiện** `status = pending` và đúng `email_id`: bản ghi đã kết thúc thì không bị ghi đè.
4. Ghi nhật ký `email_sent` hoặc `email_failed`; không ghi gì cho `not_sent`. Rồi trả `RequestDetail` như hiện nay, đã có bản ghi email mới nhất.

**Quy tắc.**

- Gửi lỗi **không** đổi mã HTTP và không hoàn tác quyết định: (15) vẫn `200`. Google có thể chặn đăng nhập từ IP của AWS (`smtp_auth`); khi đó người bán vẫn thấy nội dung email để tự gửi.
- Không có endpoint gửi lại thủ công và không có gửi lại tự động. (F5) Món chỉ quyết định một lần, nên mỗi lần gọi (15) thành công là một email mới cho các món **mới** quyết định; lần gọi bị `409 already_decided` không ra email và không có bản ghi.
- Bản ghi còn `pending` quá 2 phút (Lambda chết giữa chừng) thì mọi lần đọc coi như `failed` với `error_code: smtp_unavailable`. Đây là cách đọc, không ghi lại vào DynamoDB; không gửi lại. Cách đọc này có thể sai: Lambda chết **sau** khi gửi xong thì thư đã tới người mua mà người bán thấy "Chưa gửi được email". Chấp nhận ở MVP. Nếu lần chạy chậm đó sau cùng còn ghi được `sent` (điều kiện `status = pending` vẫn đúng), bản ghi trở lại `sent`.
- Không lưu và không trả địa chỉ nhận trong bản ghi: địa chỉ lấy từ `buyer_email` của yêu cầu. Không trả địa chỉ gửi, mật khẩu, `error_code` hay `attempts`.
- Log ứng dụng và nhật ký không ghi địa chỉ email hay nội dung thư (quy tắc 9 của `AGENTS.md`). `detail_vi` của nhật ký không có địa chỉ, ví dụ "Đã gửi email quyết định cho 2 sản phẩm." (`email_sent`) và "Chưa gửi được email quyết định cho 2 sản phẩm." (`email_failed`); `actor` là `system`.
- **Log ứng dụng của bước gửi** chỉ có `request_id`, `shop_id`, `error_code` và `attempts`. Cấm ghi nguyên văn exception hay câu trả lời của máy chủ SMTP (`str(exception)`, `smtplib` response): Gmail có thể trích lại địa chỉ nhận trong câu báo lỗi. Ánh xạ lỗi sang `error_code` rồi bỏ nội dung gốc.
- Test chạy offline với SMTP giả. Stage `local` chỉ lưu bản ghi, không gửi.

**`RequestDetail.emails`** (endpoint 14 và 15; (16) và (17) cũng trả vì cùng trả `RequestDetail`): mỗi phần tử là `DecisionEmailView` = `{email_id, created_at, item_ids, status, error_vi, subject, body_text, sent_at}`, mới nhất cuối, tối đa 20. `item_ids` là các dòng của lượt quyết định đó. `error_vi` là câu cố định:

| Bản ghi | `error_vi` |
|---|---|
| `error_code` là `rate_limited_shop` hoặc `rate_limited_recipient` | "Đã chạm giới hạn email hôm nay." |
| `error_code` là `smtp_auth`, `smtp_unavailable` hoặc `smtp_rejected` | "Chưa gửi được email. Nội dung vẫn lưu ở đây." |
| `status: not_sent` | "Chế độ thử: email không được gửi." |
| `status: pending` hoặc `sent` | `null` |

**Template email** (E2 viết mã; nội dung soạn bằng template trong code, tiếng Việt, không gọi mô hình):

- **Người gửi:** From `"{shop_name} qua Thật Không?" <{địa chỉ trong SSM smtp-sender}>`; Reply-To là email của tài khoản người bán (`SellerProfile.email`). `shop_name` được bỏ ký tự điều khiển và xuống dòng (chống chèn header), rồi mã hóa UTF-8 theo RFC 2047 ở **mọi** phần đầu thư có tên shop: From, Subject. Giá trị đã làm sạch đó cũng dùng cho chân thư.
- **Người nhận:** `buyer_email` của yêu cầu.
- **Tiêu đề:** (F5: từ khi món chỉ quyết định một lần, (15) không còn tạo tiêu đề này; mô tả dưới đây giữ lại cho hàng cũ và cho hàm soạn thư.) "{shop_name} đã cập nhật quyết định cho yêu cầu hoàn hàng của bạn" **chỉ khi** trong lượt có ít nhất một sản phẩm đã có quyết định trước đó (xét trên hàng vừa đọc, cùng lần đọc với điều kiện `decision_rounds`; nên cũng đúng với hàng cũ đã có quyết định mà chưa có `decision_rounds`). Còn lại là "{shop_name} đã xử lý yêu cầu hoàn hàng của bạn", kể cả lượt thứ hai trở đi nếu chỉ quyết định lần đầu cho các sản phẩm khác.
- **Thân thư:** văn bản thuần, các đoạn cách nhau một dòng trống.
  - Mở đầu "Chào bạn,". Không có họ tên, mã đơn hay số điện thoại.
  - Mỗi dòng của lượt quyết định một đoạn, theo thứ tự `item_id`:
    - `refund`: "{tên sản phẩm} (số lượng {quantity}): shop đồng ý hoàn tiền {line_value_vnd} ₫.";
    - `reject`: "{tên sản phẩm}: shop chưa đủ căn cứ để hoàn tiền. Bạn có thể trả lời email này để trao đổi với shop.";
    - `request_more_evidence`: "{tên sản phẩm}: shop cần thêm ảnh. Bạn mở {shop_url}, nhập lại mã đơn của bạn và chụp lại sản phẩm này." (khớp tin soạn sẵn của C2g và việc tự mở lại món của C2h; `shop_url` = `{PUBLIC_BASE_URL}/s/{shop_id}`).
  - Có ít nhất một dòng `refund` thì thêm dòng "Tổng tiền hoàn: {tổng} ₫." với tổng là cộng `line_value_vnd` của các dòng `refund` trong lượt.
  - Chân thư: "Email này được gửi tự động theo quyết định của shop {shop_name}."
  - Số tiền theo kiểu Việt Nam: dấu chấm ngăn nghìn, ví dụ `950.000 ₫`.
- **Không bao giờ có trong email:** mã đơn, số điện thoại, họ tên người mua, ghi chú nội bộ (`note`) của người bán, nhãn hay điểm tin cậy. Lý do: người mua gõ nhầm địa chỉ thì người lạ sẽ có mã đơn của người khác. Thân thư chỉ gồm các phần liệt kê ở trên.

### Trợ lý cho người bán (32, P1)

`POST /api/seller/assistant`, cần cookie `tk_seller`. Người bán hỏi về hồ sơ của shop mình; trợ lý đọc dữ liệu qua tool chỉ đọc rồi trả lời, luôn dẫn mã yêu cầu. Mô hình, prompt, tool và schema của từng bước: `ai.md` mục 6b. Phần này là phía API. Web: `docs/10-web-guide.md` mục 4.6.

- **Body** `AssistantRequest` = `{message, history}`: `message` 1–500 ký tự, `history` 0–10 lượt `{role, text}` (web gửi tối đa 10 lượt gần nhất), cùng ràng buộc như `AssistantTurnInput`. `message` được cắt khoảng trắng hai đầu; rỗng thì `400 validation_failed`. `history` gồm câu hỏi của người bán và `answer_vi` của mọi phản hồi 200 (kể cả hai câu cố định); web không đưa lỗi 429, 502, 503 vào `history`. `text` tối đa 2100 ký tự, bằng giới hạn của `answer_vi`. Server không lưu hội thoại và coi `history` là dữ liệu, không phải chỉ dẫn.
- **Thứ tự kiểm:** cookie (401) → body (400) → giữ chỗ giới hạn ngày (429) → trần chi phí cứng (503, trả chỗ) → vòng lặp.
- **Vòng lặp** (API chạy, mô hình ở gói AI): bắt đầu với `steps` rỗng và `rounds_left: 4`. Mỗi vòng API gọi hàm AI ở chế độ `assistant` một lần.
  - `kind: tools`: API chạy từng lời gọi trong `calls` (tối đa 3), nối `{call, result}` vào `steps`, giảm `rounds_left` đi 1, rồi gọi vòng sau.
  - `kind: answer`: kiểm mã dẫn (bên dưới) rồi trả `AssistantReply`.
  - Tối đa **4 vòng gọi tool**; lời gọi hàm AI kế tiếp có `rounds_left: 0` và mô hình bắt buộc trả lời. Quá 18 giây cũng buộc vòng trả lời (xem "Thời gian"). Một câu hỏi có tối đa 6 lời gọi hàm AI (`ai.md` mục 6b).
- **Tool** (code của API, không có tool nào ghi):
  - `shop_id` luôn lấy từ cookie và gắn vào mọi truy vấn; không tham số nào của tool mang `shop_id`. Có test chứng minh chat của shop A không đọc được yêu cầu của shop B: `get_request` với mã yêu cầu của shop B trả `found: false` (giống mã không tồn tại), và `list_requests` không bao giờ có yêu cầu của shop B.
  - Tham số sai (ví dụ `get_request` thiếu `request_id`) thì kết quả là `ok: false`, `error_code: bad_arguments`, không phải lỗi HTTP: mô hình thấy lỗi và sửa ở vòng sau.
  - `list_requests` dùng cùng nguồn và cùng nghĩa của `label=`, `status=`, `order_code=` như (13), kể cả cách chuẩn hóa mã đơn và bộ lọc mặc định "có ít nhất một món nhóm (a) hoặc (b)" khi không có `order_code`; thêm `days`: chỉ lấy yêu cầu có `created_at` trong `days` × 24 giờ gần nhất, `null` thì không lọc theo thời gian. Xếp mới nhất trước (không xếp theo rủi ro), lấy tối đa 20; `total_matching` đếm trước khi cắt.
  - `get_request` đọc đúng `(shop_id của cookie, request_id)`. `get_stats` thống kê mọi yêu cầu của shop có `created_at` trong `days` ngày gần nhất (mặc định 7), kể cả yêu cầu chỉ có món nhóm (c).
  - Cắt kết quả theo `AssistantToolResult`: không có họ tên, email hay số điện thoại người mua, không có ảnh hay URL ảnh.
- **Che dữ liệu cá nhân.** Bộ che chạy trên ba trường chữ tự do của kết quả tool: `complaint_text`, `decision.note` và `signals[].explanation_vi`. Trước khi đưa cho mô hình, API thay bằng `[đã ẩn]` mọi chuỗi trong ba trường đó mà (a) trông như email (`\S+@\S+\.\S+`) hoặc (b) trông như số điện thoại: chữ số có thể xen dấu cách, `.`, `-`, `(` và `)`, có thể mở đầu bằng `+`, tổng cộng từ 9 chữ số trở lên (ví dụ `0912345678`, `0912 345 678`, `+84 912.345.678`). Che xong thì cắt chuỗi về `maxLength` của trường (1000, 1000 và 300 ký tự), vì `[đã ẩn]` có thể dài hơn chuỗi bị thay. Che thừa (một dãy 9 chữ số không phải số điện thoại) thì chấp nhận. Bộ che chạy trên bản sao; dữ liệu đã lưu không đổi. Có test với lời khiếu nại, ghi chú và giải thích tín hiệu chứa số điện thoại và email, và với lời khiếu nại chèn chỉ dẫn (`ai.md` mục 6b, prompt).
- **200 `AssistantReply`:**
  - `answer_vi`: câu trả lời của mô hình (hoặc một trong hai câu cố định bên dưới).
  - `cited_request_ids`: chỉ gồm mã **đã có trong kết quả tool của chính câu hỏi này** (mã trong `requests[]` của `list_requests`, hoặc `request.request_id` của `get_request` khi `found: true`), nên chắc chắn thuộc shop. API kiểm bằng code. Có mã không đạt thì API gọi thêm đúng một vòng sửa: `rejected_request_ids` là các mã đó, `rounds_left: 0`, chỉ mở khi chưa quá 18 giây kể từ lúc nhận request. Vẫn còn mã không đạt thì API bỏ các mã đó (cùng các `drafts` mang mã đó) và thêm vào cuối `answer_vi` câu "(Một số mã yêu cầu không kiểm được nên đã bỏ.)".
  - `drafts`: mỗi phần tử `{request_id, item_id, decision, text_vi}`. Mô hình chỉ nêu `{request_id, item_id, decision}`; `text_vi` là **tin soạn sẵn đã lưu** `items[].verdict.reply_drafts[decision]` của món đó, do API đọc từ yêu cầu của shop rồi điền, không phải chữ mô hình viết. Món không có kết luận (nhóm (c), hoặc chưa thẩm định xong), hoặc `request_id` không thuộc mã đã thấy trong kết quả tool, thì bỏ phần tử đó. Nghi giả vẫn do người bán quyết định: tin soạn sẵn chỉ để chép (quy tắc 11).
  - `steps`: mỗi tool đã chạy một phần tử `{tool, request_id, summary_vi}` (`request_id` chỉ có với `get_request`), để web hiện việc trợ lý đã làm. `summary_vi` do code viết, ví dụ "Xem 12 yêu cầu nhãn Nghi giả", "Mở yêu cầu 01J…", "Xem thống kê 7 ngày"; không chứa lời khiếu nại hay dữ liệu người mua.
  - `messages_left_today`: số câu còn được hỏi hôm nay, bằng giới hạn trừ số đã giữ chỗ (không âm).
- **Giới hạn:** `RATE_ASSISTANT_PER_SHOP_DAY` (mặc định 30) theo cơ chế giới hạn tần suất có sẵn (mục 2): bộ đếm `assistant#<shop_id>#<ngày UTC>` (`data.md`), phạm vi shop, đếm ở mỗi câu hỏi. Giữ chỗ trước khi gọi mô hình; vượt giới hạn thì `429 rate_limited` kèm `details.retry_after_s`, với `message_vi` "Hôm nay bạn đã hỏi đủ 30 câu." (số lấy theo biến). `502` hay `503` thì trả chỗ, như endpoint 20. Câu trả lời cố định trong các mục dưới vẫn tính là một câu.
- **Trần chi phí:** chạm trần cứng `DAILY_COST_HARD_USD` thì `503 daily_cap_reached` trước khi gọi mô hình. Chi phí của mọi vòng (`llm_usage` của từng `AssistantStep`, kể cả lần lỗi) cộng vào `cost#<ngày>` như mọi lời gọi AI. Đang giữa vòng lặp mà chạm trần cứng (API đọc bộ đếm trước mỗi vòng) thì dừng, không gọi thêm, và trả 200 với `answer_vi` là câu cố định "Hệ thống đã chạm giới hạn chi phí hôm nay, bạn thử lại ngày mai.", `steps` giữ những gì đã làm, `cited_request_ids` và `drafts` rỗng.
- **Thời gian:** API Gateway cắt ở 29 giây; API đo từ lúc nhận request.
  - Sau mốc 18 giây API không mở vòng tool mới và không mở vòng sửa mã dẫn. Nếu lúc đó chưa có câu trả lời, API gọi hàm AI đúng một lần với `rounds_left: 0` (vòng bắt buộc trả lời).
  - Một bước `tools` trả về trước mốc 18 giây thì các tool trong đó vẫn được chạy (chúng chỉ đọc DynamoDB, nhanh), rồi vòng kế tiếp theo quy tắc trên. Bước `tools` trả về sau mốc 18 giây thì không chạy tool; API gọi ngay vòng bắt buộc trả lời với những `steps` đã có.
  - API gọi hàm AI với thời gian chờ không quá phần còn lại tới mốc 24 giây. Quá 24 giây mà chưa có câu trả lời thì trả 200 với `answer_vi` là câu cố định "Trợ lý chưa trả lời kịp, bạn thử hỏi ngắn hơn.", `steps` giữ những gì đã làm, `cited_request_ids` và `drafts` rỗng.
  - Chi phí của lời gọi bị bỏ ở mốc 24 giây không biết được nên **không cộng** vào bộ đếm; tối đa một lời gọi như vậy mỗi câu hỏi (sau mốc 24 giây API không gọi thêm); chấp nhận ở MVP (Haiku rẻ).
- **Lỗi:** không gọi được hàm AI, hoặc lỗi mô hình sau khi runner đã gọi lại (`ai.md` mục 2): `502 ai_unavailable`.
- **Nghiệm thu:** bộ 10 câu hỏi mẫu về hồ sơ ở `eval/assistant/questions.json` và script `services/api/scripts/eval_assistant.py` (B6a3) chạy trên stage đã deploy; câu trả lời nào cũng có `cited_request_ids` khác rỗng và mỗi mã mở được bằng (14) của chính shop. Câu thống kê thuần (chỉ `get_stats`) được phép, không bắt buộc dẫn mã, và không nằm trong 10 câu (`ai.md` mục 6b, "Nghiệm thu").
- **Log:** không ghi `message`, `history`, `answer_vi`, lời khiếu nại hay kết quả tool. Chỉ ghi số vòng, tên tool, token, độ trễ, mã lỗi.
- **Không ghi gì vào DynamoDB** ngoài hai bộ đếm: tần suất và chi phí. Không có tool hay đường nào đổi nhãn, quyết định, hay gửi tin cho người mua (quy tắc 11 của `AGENTS.md`).

## 6. Endpoint người mua

Người mua không có tài khoản. Bước (20) cấp cookie `tk_buyer`; các bước sau dùng cookie đó.

| # | Method và path | Body | 2xx | Lỗi riêng |
|---|---|---|---|---|
| 18 | `GET /api/buyer/shops/{shop_id}` | — | 200 `ShopPublic` | `shop_not_found` |
| 19 | `POST /api/buyer/shops/{shop_id}/order-lookup` | `OrderLookupRequest` | 200 `OrderLookupResult` | `order_not_found`, `request_exists` (mọi món đều đã có yêu cầu), `lookup_locked` |
| 20 | `POST /api/buyer/shops/{shop_id}/requests` | `BuyerRequestCreate` | 201 `BuyerRequestCreated`, đặt cookie | `order_not_found`, `item_not_in_order`, `request_exists`, `lookup_locked`, `rate_limited`, `daily_cap_reached`, `ai_unavailable` |
| 21 | `GET /api/buyer/session` | — | 200 `BuyerSession` | `unauthenticated`, `session_expired`, `session_moved` |
| 22 | `POST /api/buyer/session/handoff` | — | 201 `HandoffCreated` | `session_complete`, `session_expired` |
| 23 | `POST /api/buyer/handoff/redeem` | `HandoffRedeemRequest` | 200 `BuyerSession`, đặt cookie | `handoff_invalid` |
| 24 | `POST /api/buyer/session/beats/next` | `NextBeatRequest` | 200 `BeatView` | `session_complete`, `session_expired`, `session_moved` |
| 25 | `POST /api/buyer/session/beats/{index}/upload-urls` | — | 200 `BeatUploadUrls` | `beat_not_ready`, `beat_closed` |
| 26 | `POST /api/buyer/session/beats/{index}/complete` | `BeatCompleteRequest` | 200 `BeatCompleteResult` | `invalid_state`, `frames_missing`, `frame_too_large`, `session_complete` (P1: nhịp bổ sung đã bị hủy hoặc hết hạn) |
| 27 | `DELETE /api/buyer/session/frames` | — | 204 | — |

### Tra mã đơn (19)

1. Chuẩn hóa mã đơn (bỏ khoảng trắng, viết hoa) rồi kiểm khóa IP. Không có đơn thì `order_not_found` và tính một lần tra sai.
2. Trả mọi dòng của đơn theo thứ tự người bán nhập. Mỗi dòng là một sản phẩm gồm `item_id`, tên, giá một chiếc (`price_vnd`), `quantity`, ảnh gốc (URL GET ký sẵn, hạn 15 phút) và `has_active_request` (dòng đã có trong `active_requests` của đơn). Một đơn không có hai dòng cùng sản phẩm. Ảnh đọc từ bảng `products` bằng một `BatchGetItem`.
3. Mọi dòng đều đã có yêu cầu thì trả `409 request_exists`, thay cho danh sách.
   (F3) Trước bước 2, dòng đang bị khóa bởi yêu cầu `capturing` đã quá `capture_expires_at` thì kết thúc yêu cầu đó thành `capture_expired` (`data.md`, "Hạn chụp 30 phút"), rồi coi dòng là trống (`has_active_request: false`). Chỉ đọc thêm hàng `requests` của các khóa đang có, không quét bảng.
4. Web hiện các dòng để người mua chọn một hoặc nhiều dòng, mỗi dòng một lời khiếu nại. Dòng có `quantity` lớn hơn 1 hiện "Tên x3" cùng chú thích "Bạn chỉ cần chụp 1 chiếc bị lỗi. Nếu được chấp nhận, cả 3 chiếc Tên sẽ được hoàn." (hoàn theo cả dòng; chọn hoàn một phần số lượng chưa làm). Dòng có `has_active_request: true` hiện mờ, kèm dòng chữ "Món này đã gửi yêu cầu", và không chọn được. Món mà người bán đã chọn "Xin thêm bằng chứng" (15) có `has_active_request: false` và chọn được, dù yêu cầu cũ vẫn ở hộp yêu cầu.

### Gửi yêu cầu (20)

1. Chuẩn hóa mã đơn (bỏ khoảng trắng, viết hoa) rồi kiểm khóa IP. Không có đơn thì `order_not_found` và tính một lần tra sai.
2. Kiểm `items`. Một `item_id` là một dòng, tức một sản phẩm với toàn bộ số lượng của nó; người mua chụp **một** chiếc, và kết luận áp cho cả dòng. Một yêu cầu có từ 1 dòng tới mọi dòng chưa có yêu cầu của đơn (tối đa 10), và cùng mã đơn gửi được nhiều lần, mỗi lần cho các dòng còn lại.
   - `item_id` lặp lại: `400 validation_failed`. Schema không diễn tả được luật này, nên route tự kiểm.
   - `item_id` không phải dòng của đơn: `422 item_not_in_order`, không tính là lần tra sai.
   - Có dòng đã nằm trong `active_requests`: `409 request_exists`. (F3) Trước khi kiểm, dòng bị khóa bởi yêu cầu `capturing` đã quá `capture_expires_at` được giải phóng như ở (19): người mua gửi lại được ngay, không cần người bán "Mở lại".
3. Chi phí ngày (`cost#<hôm nay>`) đã chạm `DAILY_COST_HARD_USD` thì trả `503 daily_cap_reached`, chưa gọi mô hình nào.
4. Gọi hàm AI ở chế độ `classify` một lần cho mọi dòng. Mỗi dòng gửi `item_id`, `product_name`, `item_label` và lời khiếu nại. `item_label` bằng đúng `product_name`; quy tắc hậu tố " (món k/m)" cho dòng trùng sản phẩm đã bỏ từ T03, vì một đơn không còn hai dòng cùng sản phẩm. Khi mô hình lỗi, gói AI tự lùi: mọi món thành `physical_damage`. Chỉ khi không gọi được chính hàm AI thì trả `ai_unavailable`, và chưa khóa dòng nào.
5. Mọi món đều nhóm (c): yêu cầu ở trạng thái `ready`, mọi món mang nhãn `not_photo_verified`; trả `capture_required: false`, web hiện "Đã gửi, người bán sẽ phản hồi" và không mở camera.
6. Còn lại thì ước tính chi phí trước khi mở camera. Gọi n là số món nhóm (a) và (b), số nhịp B = ⌈n/4⌉ + n + 1:
   - ước tính = 2 × B × `COST_EST_CHECK_BEAT_MICROS` + n × chi phí một lần thẩm định của hạng đó (`COST_EST_ASSESS_STRONG_MICROS` hoặc `COST_EST_ASSESS_FAST_MICROS`); hệ số 2 tính cả lần chụp lại;
   - khi P1 bật (`EXTRA_BEAT_ENABLED`), ước tính = 2 × (B + n) × `COST_EST_CHECK_BEAT_MICROS` + 2 × n × chi phí một lần thẩm định của hạng đó. Tức là tính sẵn, cho mỗi món, một nhịp bổ sung (2 lần thử, nên n nhịp thêm) và một lần thẩm định lại, dù thực tế chỉ món `need_more_evidence` mới dùng tới. Chọn nhịp bổ sung (`extra_beat`) không gọi mô hình nên không có khoản nào. P1 tắt thì giữ công thức ở dòng trên;
   - chi phí ngày cộng ước tính hạng `strong` không vượt `DAILY_COST_SOFT_USD` thì `assess_tier: strong`; vượt thì `assess_tier: fast` (Haiku);
   - yêu cầu lưu `assess_tier` và ước tính; `PipelineFunction` dùng đúng hạng đó.
7. Ghi trong một `TransactWriteItems`:
   - khóa mọi dòng bằng **một** thao tác Update trên item `orders` (`TransactWriteItems` không cho hai thao tác trên cùng một item): `SET has_requests = :true, active_requests.#i0 = :rid, active_requests.#i1 = :rid, ...` (đặt `has_requests` trong cùng biểu thức, nên không cần thao tác thứ hai trên item này), điều kiện `attribute_exists(order_code) AND attribute_not_exists(active_requests.#i0) AND attribute_not_exists(active_requests.#i1) ...` (`#i0` là `item_id`);
   - tạo yêu cầu, lưu `buyer_email`; hàng `requests` chép `quantity` và `line_value_vnd` của từng dòng lúc gửi (cùng `price_vnd`, `product_name`);
   - tạo phiên chụp nếu có món nhóm (a) hoặc (b).

   Hai người gửi cùng lúc có chung một dòng thì chỉ một người thành công; người kia nhận `request_exists`. Hai yêu cầu không chung dòng nào của cùng một đơn thì cả hai đều thành công.
8. Cả bước này phải xong dưới 29 giây (giới hạn của API Gateway), kể cả lần gọi `classify`.

### Luồng chụp (21–26)

Số nhịp B = ⌈n/4⌉ + n + 1, với n là số dòng nhóm (a) và (b). Mỗi dòng là một sản phẩm; người mua chụp một chiếc của dòng, dù `quantity` là bao nhiêu. Server chia các dòng thành nhóm tối đa 4, theo thứ tự trong yêu cầu. Mỗi nhóm có 1 nhịp toàn cảnh, rồi 1 nhịp cận cảnh cho từng dòng của nhóm. Nhịp cuối là nhịp đổi góc cho một dòng server chọn ngẫu nhiên; dòng này chỉ lộ khi tới nhịp đó. 1 món = 3 nhịp, 4 món = 6 nhịp, 10 món = 14 nhịp. Mỗi nhịp hạn 20 giây và được chụp lại 1 lần.

1. Web mở camera và xin quyền. Chỉ khi luồng video đã chạy mới gọi (24) với `{"camera_ready": true}`. Server lộ nhịp kế tiếp, bắt đầu tính giờ và trả `BeatView`, ví dụ:

   ```json
   { "index": 3, "role": "closeup", "attempt": 1, "max_attempts": 2, "template_id": "closeup_point",
     "product_names": ["Cốc sứ trắng"], "item_labels": ["Cốc sứ trắng"], "item_quantities": [3],
     "instruction_vi": "Đưa máy lại gần Cốc sứ trắng, dùng ngón trỏ chỉ vào quai cốc từ bên trái.",
     "time_limit_s": 20, "issued_at": "2026-11-29T09:46:00.000Z",
     "deadline_at": "2026-11-29T09:46:20.000Z", "server_now": "2026-11-29T09:46:00.040Z" }
   ```

   Gọi lại khi nhịp đang chạy thì nhận đúng nhịp đó. Nhịp sau chỉ lộ khi nhịp trước đã xong (đạt, hoặc trượt sau 2 lần). `item_labels` cho biết nhịp này chụp dòng nào, theo cùng cách đặt tên với `item_label` ở bước gửi yêu cầu (đúng tên sản phẩm, không hậu tố): mọi dòng của nhóm với nhịp toàn cảnh, một dòng với nhịp cận cảnh và đổi góc. `product_names` giống `item_labels` về nội dung. `item_quantities` là số lượng của từng dòng đó, cùng thứ tự và cùng độ dài với `item_labels` (mỗi phần tử 1 đến 99; hàng `requests` cũ thiếu `quantity` thì là 1). Web nhắc "Chụp 1 chiếc [tên] bị lỗi" khi phần tử tương ứng của `item_quantities` lớn hơn 1, nên dòng nhắc vẫn đúng khi người mua chuyển sang điện thoại hoặc mở lại tab.

   `BuyerSession` (21 và 23) có thêm `items`: mỗi dòng nhóm (a) hoặc (b) của yêu cầu một phần tử `{item_label, quantity}`, theo thứ tự trong yêu cầu, giống nhau trong cả phiên. Web lấy câu "Mỗi sản phẩm chỉ cần chụp một chiếc." ở màn giới thiệu từ danh sách này (có ít nhất một dòng `quantity` lớn hơn 1). Danh sách liệt kê mọi dòng cần chụp chứ không riêng dòng nào, nên không lộ dòng có nhịp đổi góc. Số lượng lấy từ `requests.items[]`.
2. Gọi (25) để lấy 3 URL `PUT`. Các URL hết hạn ở `deadline_at` + 5 giây.
3. Web tự lấy 3 khung hình từ camera qua canvas. Khung hình thu nhỏ để cạnh dài ≤ 1024 px và cạnh ngắn ≤ 768 px, JPEG ≤ 1,5 MB. Mỗi khung `PUT` lên URL của nó với header `Content-Type: image/jpeg`. Luồng người mua không có `<input type="file">`.
4. Gọi (26) với `attempt` và `capture_meta`. Server kiểm đủ 3 khung trên S3 và kiểm giờ:
   - Quá `deadline_at` + 5 giây: `outcome: "late"`, tính một lần thử, không gọi mô hình.
   - Đúng giờ: gọi hàm AI ở chế độ `check_beat` rồi trả `pass`, `fail` hoặc `unclear`, kèm `hint_vi` khi không đạt.
   - Hàm AI lỗi hoặc quá thời gian: `outcome: "unclear"`, hint "Hệ thống đang bận", không tính lần thử; lần gọi (24) tiếp theo phát lại đúng lần thử đó với hạn giờ mới.
5. `next` trong kết quả cho biết bước tiếp theo:
   - `retry`: gọi lại (24) để nhận lần thử 2. Lần thử 2 có tham số ngẫu nhiên mới.
   - `next_beat`: sang nhịp tiếp theo.
   - `done`: đã xong mọi nhịp của giai đoạn hiện tại. Khi P1 tắt: yêu cầu chuyển `assessing`, API giao việc thẩm định cho `PipelineFunction`, phiên chuyển `complete`, và web hiện "Đã gửi, người bán sẽ phản hồi". Khi P1 bật: xem "Nhịp bổ sung (P1)" dưới đây.
6. Nếu người mua bỏ dở nhịp đang chạy, lần gọi (24) tiếp theo ghi nhịp đó là `late` rồi xử lý như bước 5.
7. Người mua không bao giờ thấy điểm, nhãn hay tín hiệu.

### Nhịp bổ sung (P1)

Chỉ có khi `EXTRA_BEAT_ENABLED` bật (mặc định tắt). Tắt thì mọi thứ như mô tả ở trên: phiên đi thẳng từ `open` sang `complete`, yêu cầu từ `assessing` sang `ready` hoặc `needs_human`, và server không trả `beat_role: extra`, `capture_session_status: assessing` hay `extra_pending`, `request_status: awaiting_extra`, cũng không trả ba trường mới của `BuyerSession`. `EXTRA_BEAT_ENABLED` được A7a3 thêm vào `infra.md`, `config.py` và template; `EXTRA_BEAT_WINDOW_S` = 600 là hằng số trong code, không phải biến môi trường; thẻ hợp đồng không sửa `infra.md` vì test đối chiếu danh sách biến với `config.py`. Cách chọn nhịp: `ai.md` mục 6a. Trạng thái, hạn và ba lối ra: `data.md`, "Nhịp bổ sung (P1)".

Ý chính: món nào có kết luận vòng đầu "Cần thêm bằng chứng" thì có thể được mời chụp **một** nhịp nữa, nhắm vào tín hiệu yếu nhất, ngay trong phiên đang mở và trong **10 phút** kể từ lúc có kết luận (luôn nằm trong hạn 30 phút của phiên). Chụp xong thì chỉ thẩm định lại món đó. Hạn chạy theo đồng hồ server, không dựa vào việc trang còn mở.

- **`done` ở nhịp ban đầu cuối cùng:** phiên thành `assessing` (không còn `complete` ngay) và yêu cầu `assessing`; API giao `PipelineFunction` như thường (mục 7). Pipeline quyết định phiên đi tiếp sang `extra_pending` hay `complete`.
- **(21) và (23)** trả `status` của phiên. `BuyerSession` thêm ba trường **không bắt buộc**, có mặt khi P1 bật:
  - `extra_expires_at`: chuỗi thời gian, là `extra_deadline_at`, khi phiên `extra_pending`; ngược lại null hoặc vắng;
  - `extra_items`: các món đang `pending`, dạng `{item_label, quantity}` như `items`; ngược lại rỗng hoặc vắng;
  - `server_now`: giờ server lúc trả, để web đếm ngược tới `extra_expires_at` bằng độ lệch với đồng hồ máy (như `BeatView.server_now`).

  Khi `extra_pending`, `beats` có thêm một phần tử cho mỗi nhịp bổ sung (đánh số tiếp sau các nhịp ban đầu, `status: pending` cho tới lúc phát). **Không bao giờ lộ** `target_signal`, nhãn hay điểm (quy tắc 7 ở trên: người mua không thấy điểm, nhãn, tín hiệu); `extra_items` chỉ có tên và số lượng.
- **(24) khi `extra_pending`:** phát nhịp bổ sung kế tiếp theo `index`, `role: extra`, `BeatView` như mọi nhịp, 2 lần thử như mọi nhịp. Chỉ phát một lần thử khi `lúc phát + time_limit_s + 5 giây` không quá `extra_deadline_at`; như vậy lần thử nào đã phát thì (26) của nó luôn tới kịp trước hạn. Không còn đủ thời gian thì kết thúc giai đoạn như hết hạn (lối (b) của `data.md`) và trả `409 session_complete`. Gọi lại khi nhịp đang chạy thì nhận đúng nhịp đó. **(24) khi `assessing` hoặc `complete`:** `409 session_complete`.
- **(25) và (26)** chạy như mọi nhịp: URL ký sẵn hết hạn ở `deadline_at` + 5 giây, `check_beat` với `items` là đúng một món (`ai.md` mục 5). (26) ở nhịp bổ sung cuối cùng trả `next: done`: giai đoạn kết thúc theo lối (a) của `data.md`, phiên thành `complete` (web sang `/done`), yêu cầu về `assessing` và API giao `PipelineFunction` thẩm định lại các món `done` (`reassess_item_ids`). Còn nhịp bổ sung khác chưa xong thì `next: next_beat`. (26) cho nhịp bổ sung đã bị hủy hoặc hết hạn (người bán vừa quyết định, hoặc quá hạn): `409 session_complete`, trừ hai chỗ biên ở mục "Hạn" dưới đây (mở lại (16), và hạn bằng `expires_at`) trả `410 session_expired`.
- **(22) chuyển thiết bị** được khi phiên `open` hoặc `extra_pending`; phiên `assessing` hoặc `complete` thì `409 session_complete`.
- **Hạn:** mọi endpoint 21–26 kiểm `extra_deadline_at` trước khi trả (`data.md`, "Hạn 10 phút"). Quá hạn thì ghi kết thúc theo lối (b) rồi trả kết quả như phiên `complete` (21 trả `status: complete`; 22, 24, 26 trả `409 session_complete`): không người mua nào thấy `extra_pending` sau hạn. Hai chỗ biên, ghi đúng mã hiện tại (`capture_session.load_session`, `handoff.redeem`, `extra_beat.invite`):
  - **`extra_deadline_at` bằng đúng `expires_at`** (phiên còn dưới 10 phút khi mời chụp thêm, nên hạn bị cắt về `expires_at`): `load_session` kiểm `extra_deadline_at` **trước** `expires_at`. Tới hạn, lần gọi đầu vẫn kết thúc giai đoạn theo lối (b) (phiên thành `complete`, sản phẩm đã `done` vẫn được thẩm định lại), nhưng cùng lần gọi đó thấy phiên quá `expires_at` nên người mua nhận `410 session_expired`, không phải kết quả như phiên `complete`; các lần sau của (21), (22), (24), (25), (26) cũng `410 session_expired`. Riêng (23) lần đầu trả `409 session_complete`, vì `handoff.redeem` kiểm trạng thái `complete` trước hạn `expires_at`.
  - **Người bán mở lại (16) khi yêu cầu `awaiting_extra`:** trong cùng giao dịch, yêu cầu thành `reopened` và phiên đi `extra_pending` → `complete` (không phải `expired`). Lần gọi kế tiếp của người mua ở (21), (22), (24), (25), (26) thấy yêu cầu `reopened`, ghi phiên thành `expired` rồi trả `410 session_expired`, kể cả (26) cho nhịp bổ sung (khác với quyết định (15), vốn trả `409 session_complete`). (23) lần đầu, khi phiên còn `complete`, trả `409 session_complete`; sau khi phiên đã `expired` thì `410 session_expired`.
- **Giới hạn và chi phí:** nhịp bổ sung không tính thêm phiên vào `RATE_SESSIONS_PER_SHOP_DAY`. Chi phí `check_beat` và thẩm định lại cộng vào trần ngày như mọi lần gọi, và ước tính ở bước (20) đã gồm khoản này (bước 6).
- **Web** làm theo `docs/10-web-guide.md` mục 5.5 và 5.6.

## 7. Nội bộ

- **Hàm AI:** API gọi qua `AI_RUNTIME` (`agentcore` | `lambda` | `fake`). Payload xem `ai.md`. Trong test của `services/api`, `AI_RUNTIME=fake` trả nội dung từ `contracts/examples/valid/`. Với `extra_beat` (P1), bản fake trả `extra_beat_result.ok.json` (một món `i1`, nhịp số 4, tín hiệu `damage_consistency`, mẫu `extra_damage_angle`); test một món dùng thẳng ví dụ này, test nhiều món để fake đổi `item_id`, `beat.index` và `beat.item_ids` theo đầu vào. Với `assistant` (P1), bản fake trả `assistant_step.tools.json` khi `steps` rỗng và `rounds_left` lớn hơn 0, còn lại trả `assistant_step.answer.json` (`ai.md` mục 6b); mã yêu cầu trong ví dụ không nằm trong kết quả tool của test, nên ca này cũng thử luôn bước kiểm mã dẫn.
- **`PipelineFunction`:** API gọi bất đồng bộ (`InvocationType=Event`) với `{"shop_id", "request_id"}`, và (P1) `reassess_item_ids` không bắt buộc (xem "Thẩm định lại" dưới). Với từng dòng nhóm (a) và (b) (`item_id`), hàm này dựng một `AssessInput`: nhịp toàn cảnh của nhóm chứa dòng, nhịp cận cảnh của dòng, nhịp đổi góc nếu server chọn dòng đó, ảnh gốc của sản phẩm, và `sibling_closeup_keys`. Trường này giữ trong hợp đồng nhưng từ T03 luôn là `[]`, vì một yêu cầu không có hai dòng cùng sản phẩm. Rồi nó gọi hàm AI ở chế độ `assess`. Tối đa `ASSESS_CONCURRENCY` (mặc định 3) lời gọi chạy cùng lúc, với hạng `assess_tier` đã lưu; lúc thẩm định mà chi phí ngày đã vượt trần mềm thì hạ xuống `fast`. Mỗi dòng xong thì ghi `items[].verdict`, `label`, `trust_score`. Xong hết thì ghi nhãn và điểm của yêu cầu (nhãn tệ nhất, điểm thấp nhất) và `status: ready`. Dòng nào lỗi hoặc quá thời gian thì không có kết luận, và yêu cầu chuyển `status: needs_human`; các dòng khác giữ kết luận. Chi phí của mọi lần gọi, kể cả lần lỗi (`error.llm_usage`), đều cộng vào bộ đếm ngày.

**Nhịp bổ sung trong pipeline (P1, `EXTRA_BEAT_ENABLED` bật).**

- **Sau vòng đầu:** khi mọi dòng nhóm (a), (b) đều có kết luận (không dòng nào lỗi), chi phí ngày chưa chạm `DAILY_COST_HARD_USD` và phiên còn ít nhất 60 giây tới `expires_at`, pipeline gọi `extra_beat` (`ai.md` mục 6a) cho từng dòng có nhãn `need_more_evidence`, theo thứ tự dòng, gán `index` liên tiếp ngay sau nhịp cuối của phiên (B + 1, B + 2, ...). Thiếu một trong các điều kiện thì không gọi và đi theo nhánh "không có nhịp bổ sung" dưới đây. Lời gọi lỗi, hoặc `reason` khác `ok`, thì dòng đó không có nhịp bổ sung; các dòng khác vẫn xét.
- **Có ít nhất một nhịp bổ sung:** trong một `TransactWriteItems`, phiên `assessing` → `extra_pending` (ghi `extra`, thêm vào `beats`, ghi `extra_deadline_at` = min(lúc ghi + `EXTRA_BEAT_WINDOW_S` (hằng số trong code), `expires_at`); điều kiện `rev`), và yêu cầu `assessing` → `awaiting_extra` cùng kết luận, nhãn và điểm của vòng đầu (ghi như khi `ready`), `items[].extra` = `{status: pending, target_signal, beat_index}` cho từng dòng có nhịp, `extra_deadline_at` và các nhịp bổ sung vào `capture` (`status: pending`). Ghi nhật ký `extra_beat_requested` cho từng dòng.
- **Không có nhịp bổ sung:** như hiện nay (yêu cầu `ready` hoặc `needs_human`), và phiên `assessing` → `complete`.
- **Thẩm định lại** (`reassess_item_ids` có trong payload): API giao việc này khi giai đoạn chụp thêm kết thúc có món `done` (lối (a) hoặc (b) của `data.md`). Pipeline chỉ thẩm định lại các dòng đó: `AssessInput` gồm cả nhịp bổ sung (`beats` tối đa 4), chạy với `assess_tier` đã lưu (hạ xuống `fast` khi chi phí ngày vượt trần mềm, như vòng đầu). Xong thì ghi kết luận mới của từng dòng (có điều kiện `status = assessing`; yêu cầu đã `reopened` thì bỏ kết quả), tính lại nhãn và điểm của yêu cầu từ **mọi** dòng (dòng không được thẩm định lại giữ kết luận cũ), rồi yêu cầu về `ready`. **Không bao giờ sinh nhịp bổ sung lần hai**, kể cả khi kết luận mới vẫn là `need_more_evidence`. Dòng thẩm định lại bị lỗi thì giữ kết luận vòng đầu của dòng đó, ghi `assessment_failed`, và yêu cầu về `ready`; cả lần chạy hỏng (đường `_hand_to_seller` của `pipeline.py`) thì yêu cầu `needs_human` như hiện nay. Trần chi phí cứng không chặn bước này, như phiên đang chụp dở vẫn chụp tiếp (mục 2).
- **Chi phí:** `extra_beat` không có `llm_usage`; `check_beat` của nhịp bổ sung và thẩm định lại cộng vào bộ đếm ngày và vào `llm_cost_micros` của yêu cầu như mọi lần gọi.
