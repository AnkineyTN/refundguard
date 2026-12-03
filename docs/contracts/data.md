# Dữ liệu: DynamoDB và S3

Cập nhật: 02/12/2026 (E1: bản ghi email quyết định, bộ đếm email; T03: số lượng theo dòng, sửa và xóa sản phẩm, đơn; A7a1: nhịp bổ sung; B6a1: bộ đếm của trợ lý). Nguồn: `docs/plan.md` mục 3.8, 4, việc C2, C4 và `tasks/P1-design.md` mục A7a. Endpoint xem `api.md`; payload AI xem `ai.md`.

## 1. Quy ước

- **Tên bảng:** `{TABLE_PREFIX}{bảng}`, ví dụ `tk-prod-orders`. `TABLE_PREFIX` lấy từ biến môi trường (`tk-prod-`, `tk-dev-`, `tk-local-`).
- **Cấu hình:** chế độ on-demand (`PAY_PER_REQUEST`), không có GSI. Hộp yêu cầu của một shop là một lần `Query` theo `shop_id`, rồi sắp xếp trong Lambda.
- **Tên thuộc tính:** `snake_case`, giống contract. Item lưu lại JSON của contract (`classification`, `verdict`, `challenge`) dưới dạng map.
- **Số:** chỉ dùng số nguyên. Tiền là VND, chi phí là micro-USD, điểm 0–100, trọng số là phần trăm. boto3 trả số dưới dạng `Decimal`, nên đổi về `int` trước khi dựng model. Không lưu số thực.
- **Thời gian:** các thuộc tính `*_at` là chuỗi ISO 8601 UTC có `Z`. Thuộc tính `ttl` là epoch tính bằng giây. DynamoDB có thể để tới 48 giờ mới xóa item hết hạn, nên code luôn tự so `expires_at` với giờ hiện tại.
- **Nguồn đặc tả trong code:** `services/api/app/tables.py`. Test dùng nó để tạo bảng `moto`; C1b đối chiếu template SAM với file này.

## 2. Các bảng

| Bảng | PK | SK | TTL |
|---|---|---|---|
| `shops` | `shop_id` | — | — |
| `accounts` | `phone` | — | — |
| `products` | `shop_id` | `product_id` | — |
| `orders` | `shop_id` | `order_code` | — |
| `requests` | `shop_id` | `request_id` | — |
| `capture_sessions` | `request_id` | — | `ttl` |
| `handoffs` | `token_hash` | — | `ttl` |
| `audit_log` | `request_id` | `at_event` | — |
| `counters` | `counter_key` | — | `ttl` |

Mọi khóa đều kiểu chuỗi (`S`).

### `shops`

`shop_id`, `shop_name`, `owner_phone`, `is_demo`, `created_at`.

- `shop_id` là 8 ký tự ngẫu nhiên từ `secrets`. Ghi bằng `attribute_not_exists(shop_id)`; nếu trùng thì sinh mã khác.

### `accounts`

`phone` (đã chuẩn hóa), `shop_id`, `full_name`, `email` (chữ thường), `password_hash`, `created_at`.

- `password_hash` có dạng `scrypt$16384$8$1$<salt base64>$<hash base64>`.
- Đăng ký là một `TransactWriteItems` gồm Put `accounts` với `attribute_not_exists(phone)` và Put `shops` với `attribute_not_exists(shop_id)`. Số điện thoại nhờ vậy là duy nhất.

### `products`

`shop_id`, `product_id`, `name`, `price_vnd`, `image_ids` (danh sách), `image_keys` (S3 key tương ứng), `created_at`, `is_sample`.

- **`in_use` không lưu.** `Product.in_use` (`api.md`) do API tính mỗi lần đọc: một `Query` bảng `orders` theo `shop_id`, đọc hết các trang (không giới hạn 500 như danh sách đơn, để không báo sai một sản phẩm chỉ có trong đơn cũ), rồi kiểm `product_id` có trong `items[]` của đơn nào không. Lý do: tránh một bộ đếm phải đồng bộ với mọi lần tạo, sửa, xóa đơn, và không phải chuyển dữ liệu cũ. Một lần `Query` dùng chung cho cả danh sách sản phẩm (8).
- **Sửa (28):** `UpdateItem` chỉ đặt các trường có trong body, điều kiện `attribute_exists(product_id)`; sản phẩm `in_use` bị chặn ở API bằng chính phép tính trên, trước khi ghi. `image_ids` mới thay `image_ids` và `image_keys`.
- **Xóa (29):** `DeleteItem` với điều kiện `attribute_exists(product_id)`, sau khi API kiểm sản phẩm không `in_use`. Ảnh gốc trên S3 (`references/{shop_id}/...`) **không** bị xóa; lifecycle hay một việc sau dọn.
- **Rủi ro chấp nhận ở MVP:** một đơn tạo đúng lúc đang xóa hay sửa sản phẩm có thể lọt, vì phép tính `in_use` và việc ghi không nằm trong một giao dịch. Hậu quả: một dòng đơn trỏ tới sản phẩm đã xóa hay vừa đổi. Tên và giá đã chép vào đơn, nên đơn vẫn đúng; chỉ ảnh gốc của dòng đó có thể mất, và lúc ấy tra mã đơn (19) trả `images: []` cho dòng đó thay vì lỗi.

### `orders`

`shop_id`, `order_code` (viết hoa), `items`, `order_value_vnd` (tổng `line_value_vnd` của các dòng), `created_at`, `is_trial`, `has_requests`, `active_requests`.

- `items`: danh sách 1–10 map `{item_id, product_id, product_name, price_vnd, quantity, line_value_vnd}` theo thứ tự người bán nhập. `item_id` là `i1`–`i10` theo thứ tự dòng. Một dòng là một sản phẩm kèm `quantity` (1–99); **một đơn không có hai dòng cùng `product_id`**, và mỗi dòng có khóa riêng. `line_value_vnd` = `price_vnd` × `quantity`. Tên và giá được chép lúc tạo đơn. Ảnh vẫn đọc từ `products`; sản phẩm đang nằm trong một đơn thì không xóa được (`in_use`), nên dòng trỏ tới một sản phẩm còn tồn tại, trừ khoảng hở của rủi ro ghi ở bảng `products`.
- `has_requests`: `true` khi đơn đã từng có ít nhất một yêu cầu, kể cả yêu cầu đã mở lại. Đặt `true` trong giao dịch tạo yêu cầu (cùng Update khóa dòng) và **không bao giờ đặt lại `false`**. Tạo đơn ghi `false`; đơn cũ không có thuộc tính này thì API coi là `false`.
- **Sửa đơn (30):** `UpdateItem SET items = :items, order_value_vnd = :v`, điều kiện `attribute_exists(order_code) AND (attribute_not_exists(has_requests) OR has_requests = :false)`. Không chạm `order_code`, `created_at`, `is_trial`, `active_requests`. Điều kiện thất bại thì API đọc lại item để phân biệt `order_not_found` với `order_has_requests`.
- **Xóa đơn (31):** `DeleteItem` với cùng điều kiện `attribute_exists(order_code) AND (attribute_not_exists(has_requests) OR has_requests = :false)`; thất bại thì phân biệt lỗi như trên.
- **Rủi ro chấp nhận ở MVP:** người mua gửi yêu cầu đúng lúc người bán sửa đơn. Nếu lần sửa ghi trước, yêu cầu có thể chép dòng của bản đơn cũ (tên, giá, số lượng) vào `requests`; yêu cầu vẫn tự nhất quán, nhưng đơn đã đổi. Không dùng bộ đếm phiên bản cho đơn.
- `active_requests`: map `item_id → request_id` của các yêu cầu đang giữ khóa, mỗi dòng tối đa 1. Tạo sẵn `{}` lúc tạo đơn, vì DynamoDB chỉ cho `SET` một đường dẫn lồng khi map cha đã có.
- Tạo đơn: Put với `attribute_not_exists(order_code)`. Mã đơn nhờ vậy là duy nhất trong shop; hai shop vẫn có thể dùng trùng mã.
- **Mỗi dòng một yêu cầu đang mở:** khi gửi yêu cầu, khóa mọi dòng của yêu cầu bằng **một** `UPDATE SET has_requests = :true, active_requests.#i0 = :rid, active_requests.#i1 = :rid, ...`, điều kiện `attribute_exists(order_code) AND attribute_not_exists(active_requests.#i0) AND attribute_not_exists(active_requests.#i1) ...`, với `ExpressionAttributeNames` `{"#i0": <item_id>, ...}`. Phải là một thao tác, vì `TransactWriteItems` không cho hai thao tác trên cùng một item. Dòng thuộc đơn hay không thì code kiểm trên `items` trước khi ghi; `items` chỉ đổi khi đơn chưa có yêu cầu nào (sửa đơn ở trên).
- Hết hạn chụp 30 phút (F3): cùng dạng `REMOVE` có điều kiện như Mở lại (16), nằm trong `TransactWriteItems` kết thúc phiên (xem "Hạn chụp 30 phút" ở mục `requests`): yêu cầu chuyển `capture_expired` thì các dòng còn trỏ vào nó được gỡ khóa.
- Mở lại (16): một `REMOVE active_requests.#i0, active_requests.#i1, ...` cho các dòng của yêu cầu **còn trỏ vào yêu cầu này** (đọc đơn trước), điều kiện `active_requests.#i0 = :rid AND ...`. Không dòng nào còn khóa thì không có thao tác trên `orders`. Dòng của các yêu cầu khác giữ nguyên. `has_requests` giữ nguyên `true`.
- Quyết định `request_more_evidence` (15, C2h): cùng dạng `REMOVE` và điều kiện như trên, chỉ cho các dòng được quyết định đó và còn trỏ vào yêu cầu này, trong cùng `TransactWriteItems` với việc ghi quyết định lên `requests`. Trạng thái yêu cầu không đổi. Dòng đã có quyết định thì không quyết định lại được (F5: `409 already_decided`), nên không có chuyện đổi quyết định rồi khóa lại dòng; chỉ (20) mới đặt khóa.

### `requests`

| Thuộc tính | Nội dung |
|---|---|
| `shop_id`, `request_id` | Khóa; `request_id` là ULID nên tự xếp theo thời gian |
| `order_code` | Mã đơn |
| `buyer_name`, `buyer_email` | Dữ liệu cá nhân, chỉ shop này đọc |
| `client_ip_hash` | IP đã băm |
| `items` | Danh sách 1–10 map, mỗi dòng đơn: `item_id`, `product_id`, `product_name`, `price_vnd`, `quantity`, `line_value_vnd` (chép lúc gửi), `complaint_text`, `classification` (JSON `ClassificationItem`), `verdict` (JSON `Verdict`, chỉ đơn vị nhóm a, b sau khi thẩm định), `label`, `trust_score`, `decision` (`{decision, note, decided_at}`, null hoặc thiếu khi chưa quyết định; (F5) ghi **một lần**, không bao giờ bị ghi đè, chỉ Mở lại (16) rồi yêu cầu mới mới có quyết định mới), và (P1) `extra` (JSON `ExtraBeatView`: `{status, target_signal, beat_index}`; xem "Nhịp bổ sung" dưới bảng `capture_sessions`) |
| `classification_source`, `prompt_version` | Nguồn (`model` \| `fallback`) và phiên bản prompt của lần phân loại |
| `status`, `label`, `trust_score` | Trạng thái (`RequestStatus`; `awaiting_extra` chỉ có khi P1 bật); nhãn tệ nhất và điểm thấp nhất trong các món, dùng để xếp hộp yêu cầu. Khi `awaiting_extra`, nhãn và điểm là của kết luận vòng đầu |
| `assess_tier`, `cost_estimate_micros` | Hạng thẩm định và ước tính chi phí, chốt lúc gửi yêu cầu (`api.md`, bước gửi yêu cầu) |
| `llm_cost_micros`, `llm_calls` | Chi phí thật (micro-USD) và số lần gọi mô hình của riêng yêu cầu này, cộng dồn mọi lần gọi hàm AI: `classify`, `check_beat` (kể cả lần thử không được tính) và `assess`, kể cả lần gọi lỗi có `llm_usage`. Xem bên dưới bảng |
| `capture` | Bản tóm tắt các nhịp (3–15, cộng nhịp bổ sung khi P1 bật: tối đa 24) cho trang kết luận (14), dạng `CaptureBeatView`, với khung hình `{frame_index, s3_key}` thay cho `{frame_index, url}`. Không phải nguồn: xem "Dữ liệu chụp" dưới bảng `capture_sessions` |
| `frames_deleted`, `is_sample` | Cờ |
| `created_at`, `updated_at`, `capture_expires_at`, `assessed_at` | Thời điểm |
| `extra_deadline_at` | (P1) Hạn của lời mời chụp thêm, cùng giá trị với `capture_sessions.extra_deadline_at`. Chỉ có khi yêu cầu từng vào `awaiting_extra` |
| `decision_rounds` | (E1) Số lần người bán đã gửi quyết định, kiểu số nguyên. Tăng 1 trong **cùng giao dịch** ghi quyết định của (15). Hàng cũ không có thuộc tính này: coi là 0 |
| `emails` | (E1) Danh sách bản ghi email quyết định, mới nhất cuối, tối đa 20; xem "Email quyết định" dưới bảng |

- Tạo yêu cầu: một `TransactWriteItems` gồm 3 thao tác:
  1. Update `orders` để khóa mọi món của yêu cầu trong một thao tác, như mô tả ở trên.
  2. Put `requests` với `attribute_not_exists(request_id)`.
  3. Put `capture_sessions`, chỉ khi có món nhóm (a) hoặc (b).
- Item lớn nhất (10 món, 14 nhịp) khoảng 150 KB, dưới giới hạn 400 KB của DynamoDB. Khi P1 bật, mỗi món có thể thêm một nhịp bổ sung (tối đa 24 nhịp) và một kết luận thẩm định lại; A7a3 phải kiểm bằng test với 10 món để item vẫn dưới giới hạn.
- **Email quyết định (E1):** mỗi lần người bán bấm "Gửi quyết định" (endpoint 15) soạn một email, lưu thành một bản ghi trong `emails`. Thứ tự ghi rồi gửi và template: `api.md`, mục "Email quyết định cho người mua".
  - Mỗi bản ghi gồm:
    - `email_id` = `{request_id}-{round}`: khóa chống gửi trùng, mỗi lượt quyết định đúng một bản ghi;
    - `round` (số nguyên, bằng `decision_rounds` lúc ghi), `created_at`, `item_ids` (các dòng có trong lượt quyết định đó);
    - `subject`, `body_text`;
    - `status`: `pending` \| `sent` \| `failed` \| `not_sent`. `not_sent` dùng cho stage `local`, hoặc khi `EMAIL_SENDING_ENABLED` tắt;
    - `error_code`: `rate_limited_shop` \| `rate_limited_recipient` \| `smtp_auth` \| `smtp_unavailable` \| `smtp_rejected` \| null (null khi `status` không phải `failed`);
    - `attempts` (0–2: số lần đã thử gửi), `sent_at` (null cho tới khi `sent`).
  - **Không lưu địa chỉ nhận** trong bản ghi: địa chỉ là `buyer_email` của hàng.
  - **Ghi:** trong giao dịch của (15), mỗi dòng của body có thêm điều kiện (F5) `attribute_not_exists(items[n].decision) OR attribute_type(items[n].decision, :null)`: một dòng chỉ được quyết định một lần, và điều kiện thua thì đọc lại hàng để phân biệt `already_decided` với `invalid_state`. Điều kiện `decision_rounds` còn đúng giá trị đã đọc (hoặc `attribute_not_exists(decision_rounds)` khi hàng chưa có), để hai lần gửi quyết định cùng lúc không cùng nhận một `round`. Thêm bản ghi bằng `list_append`. Điều kiện thất bại thì đọc lại hàng; trạng thái vẫn còn quyết định được thì soạn lại email với `round` mới và thử lại, tối đa `_DECIDE_ROUNDS` lần, hết lượt thì `409 invalid_state`. Việc này áp cho **mọi** đường của (15), kể cả đường thường (`_write_decisions`), không chỉ đường `awaiting_extra`. Lời gọi thua cuộc vẫn ra email riêng của nó.
  - **Khi đã đủ 20 bản ghi:** bỏ bản ghi cũ nhất, và vì phải ghi lại cả danh sách nên thêm điều kiện cho **mọi** bản ghi còn `pending` lúc đọc: `emails[i].email_id` và `emails[i].status = :pending` cho từng bản ghi đó (không chỉ bản ghi cuối), để không ghi đè một kết quả gửi đang về.
  - **Vì sao tối đa 20:** giữ item `requests` dưới giới hạn 400 KB. Tính theo **byte**, không theo ký tự: tiếng Việt có dấu tốn 2–3 byte mỗi chữ có dấu. Thân thư thật tối đa khoảng 3.200 ký tự (10 dòng), tệ nhất khoảng 130 KB cho 20 bản ghi; nếu `body_text` đầy 4.000 ký tự (giới hạn schema) thì khoảng 250 KB. Cộng hàng lớn nhất đo được, khoảng 68 KB với 10 dòng và 24 nhịp (con số 150 KB ở trên là ước tính thận trọng cũ), vẫn dưới 400 KB.
  - **Cập nhật kết quả:** sau khi gửi, đặt `status`, `error_code`, `attempts`, `sent_at` của đúng bản ghi, điều kiện `emails[i].email_id = :email_id AND emails[i].status = :pending` (`i` là chỉ số bản ghi sau khi đọc lại hàng). Bản ghi còn `pending` quá 2 phút được **đọc** như `failed` (`smtp_unavailable`), không ghi lại; có thể thực ra thư đã gửi (Lambda chết sau khi gửi xong), chấp nhận ở MVP.
  - `body_text` là dữ liệu cá nhân ở mức như `buyer_email`: chỉ shop này đọc (mục 4). Log không ghi địa chỉ hay nội dung thư.
- **Chi phí theo yêu cầu (A6b2):** mỗi lần gọi hàm AI, ngoài `ADD` vào `cost#<ngày>` (bảng `counters`), API còn `ADD llm_cost_micros :c, llm_calls :n` vào hàng `requests` của yêu cầu, với điều kiện `attribute_exists(request_id)` để không tạo hàng nửa vời.
  - `classify` chạy trước khi có hàng, nên chi phí của nó là giá trị ban đầu của `llm_cost_micros` và `llm_calls` trong Put của giao dịch tạo yêu cầu. Lần `classify` lỗi không tạo yêu cầu nên chỉ vào bộ đếm ngày.
  - Lỗi khi ghi chi phí theo yêu cầu chỉ được ghi log `cost_per_request_failed`, không làm hỏng luồng chính. Hàng cũ (và hàng mẫu của C5) không có hai thuộc tính này: coi là 0.
  - Dùng cho `services/api/scripts/export_eval.py` (cột `llm_cost_usd`, `llm_calls` của `timing.csv`); không thuộc `contracts/` và không trả ra qua API.

### `capture_sessions`

| Thuộc tính | Nội dung |
|---|---|
| `request_id`, `shop_id` | Khóa và shop |
| `challenge` | JSON `Challenge`: 3–15 nhịp, mỗi nhịp 2 biến thể. **Bí mật**: chỉ API đọc |
| `beats` | **Nguồn** của dữ liệu chụp. (P1: mỗi nhịp bổ sung thêm một phần tử, đánh số tiếp sau các nhịp ban đầu theo thứ tự `extra`.) Mỗi nhịp gồm `{index, status, attempts[]}`; lần thử đang mở và hạn giờ của nhịp lấy từ lần thử cuối. Mỗi lần thử gồm `attempt`, `params`, `instruction_vi`, `outcome`, `hint_vi`, `frame_keys`, `best_frame_index`, `check`, `capture_meta`, `issued_at`, `deadline_at`, `completed_at` |
| `current_index` | Nhịp đang chụp |
| `started` | Đã ghi `capture_started` vào nhật ký hay chưa, để dòng này chỉ ghi một lần |
| `device_nonce` | Khớp với `dev` trong cookie `tk_buyer` |
| `status` | `open` \| `assessing` \| `extra_pending` \| `complete` \| `expired`; hai giá trị giữa chỉ có khi P1 bật. Chuyển trạng thái xem "Nhịp bổ sung" dưới bảng |
| `rev` | Số phiên bản để khóa lạc quan |
| `extra` | (P1) Danh sách `{item_id, target_signal, beat}`, mỗi món có nhịp bổ sung một phần tử; `beat` là `ChallengeBeat` vai `extra`. **Bí mật** như `challenge`: chỉ API đọc. Không có thuộc tính này khi không có nhịp bổ sung |
| `extra_deadline_at` | (P1) Hạn của lời mời chụp thêm: min(lúc ghi kết luận vòng đầu + `EXTRA_BEAT_WINDOW_S` (600 giây, hằng số trong code), `expires_at`). Theo đồng hồ server |
| `expires_at` | 30 phút sau khi gửi yêu cầu |
| `ttl` | `expires_at` + 1 ngày |
| `frames_deleted` | Cờ do "Xóa ngay" (17, 27) đặt. Khi cờ bật, mọi lần ghi bản tóm tắt sau đó để `frames: []` cho **mọi** lần thử, kể cả lần thử chụp sau lúc xóa; khung hình mới đó vẫn nằm trên S3 tới khi gọi xóa lại hoặc lifecycle 7 ngày xóa |

- Mọi cập nhật kèm điều kiện `rev = :rev` rồi tăng `rev`. Nhờ vậy hai lần báo xong cùng lúc chỉ có một lần được ghi.
- **Ngoại lệ duy nhất:** endpoint 17 và 27 đặt `frames_deleted` và tăng `rev` (`ADD rev :one`) **không** kèm điều kiện `rev`; điều kiện duy nhất là `attribute_exists(request_id)`, nên yêu cầu không có phiên chụp thì bỏ qua. Nhờ vậy mọi lần ghi của luồng chụp đã chuẩn bị trước lúc xóa đều thua điều kiện `rev`, và không lần ghi nào đưa `s3_key` đã xóa trở lại.

#### Dữ liệu chụp: nguồn và bản tóm tắt

Chốt ngày 30/11, sau review C3a và C2c.

- **Nguồn:** `capture_sessions.beats[].attempts[]`. Chỉ luồng chụp (C2c, C2d) ghi, luôn có điều kiện `rev`. "Xóa ngay" (C4) chỉ đặt cờ `frames_deleted` và tăng `rev`, xem ngoại lệ ở trên.
- **Bản tóm tắt:** `requests.capture[]`, mỗi nhịp là một `CaptureBeatView`, gồm `{index, role, template_id, item_ids, status, attempts}`. Mỗi lần thử **chỉ** gồm các trường của `AttemptView`: `{attempt, instruction_vi, outcome, hint_vi, frames, issued_at, completed_at}`.
  - `frames` là danh sách `{frame_index, s3_key}`: 3 khung khi lần thử có ảnh, rỗng khi `late` hoặc sau khi đã xóa khung hình.
  - Không có trường nào khác, vì `AttemptView` đặt `additionalProperties: false`.
  - Luồng chụp ghi lại bản tóm tắt mỗi khi một lần thử xong.
  - Trang kết luận (14) đọc bản này, rồi thay `s3_key` bằng URL ký sẵn hạn 15 phút.
- **Pipeline (C3b)** đọc nguồn (`frame_keys`, `best_frame_index`, `check`, `capture_meta`, `params`) để dựng `AssessInput`. Pipeline không ghi vào `requests.capture`.
- **Hạn của nguồn:** `capture_sessions` hết TTL lúc `expires_at` + 1 ngày; sau đó chỉ còn bản tóm tắt. Việc nào cần dữ liệu gốc của lần thử (ví dụ xuất `AssessInput` cho A6) phải chạy trong khoảng đó.

#### Nhịp bổ sung (P1)

Chỉ có khi `EXTRA_BEAT_ENABLED` bật (`api.md` mục 6). Tắt thì phiên đi `open` → `complete` và yêu cầu `assessing` → `ready` hoặc `needs_human` như trước, và không thuộc tính nào ở đây xuất hiện. Cách chọn nhịp: `ai.md` mục 6a. Thứ tự dịch vụ: `api.md` mục 7.

**Trạng thái.**

- Phiên: `open` → `assessing` (đã xong mọi nhịp ban đầu, chờ thẩm định) → `extra_pending` (có nhịp bổ sung chờ chụp) → `complete`, hoặc `assessing` → `complete` (không có nhịp bổ sung nào). `expired` chỉ áp cho phiên còn `open`: phiên đã xong mọi nhịp ban đầu luôn kết thúc ở `complete`, kể cả khi hết hạn chụp thêm. Ngoại lệ: yêu cầu đã bị người bán mở lại (16) thì phiên của nó, kể cả phiên `complete`, được ghi `expired` ở lần đọc kế tiếp của người mua (`api.md` mục 6, "Hạn").
- Yêu cầu: `capturing` → `capture_expired` (hết hạn chụp 30 phút, người mua chưa chụp xong; xem "Hạn chụp 30 phút" dưới đây), hoặc `capturing` → `assessing` (thẩm định vòng đầu) → `awaiting_extra` (kèm kết luận, nhãn và điểm vòng đầu) → `assessing` (thẩm định lại) → `ready` hoặc `needs_human`. `awaiting_extra` còn có lối ra thẳng về `ready` (ba lối ra dưới đây).
- `requests.items[].extra.status`: `pending` (chờ chụp) \| `done` (nhịp đã đóng, đạt hay trượt) \| `expired` (hết hạn chưa chụp) \| `cancelled` (người bán đã quyết định). Món không có nhịp bổ sung thì không có `extra`.

**Hạn chụp 30 phút theo đồng hồ server (F3).** Yêu cầu `capturing` có `capture_expires_at` (= `expires_at` của phiên). Không có job chạy nền, nên **mọi** đường đọc của yêu cầu, đơn hay phiên (13, 14, 15, 16, danh sách đơn 12, 19, 20, 21–26) kiểm hạn trước khi trả: quá hạn thì kết thúc bằng **một** `TransactWriteItems`: (1) `requests`: `SET status = capture_expired, updated_at` (và `capture` lấy từ hàng phiên nếu còn), điều kiện `status = capturing`; (2) `capture_sessions`: `SET status = expired, rev = rev + 1`, điều kiện `rev` đã đọc và `status = open`, bỏ qua khi hàng phiên đã mất (TTL = `expires_at` + 1 ngày); (3) `orders`: `REMOVE active_requests.<item_id>` cho các dòng **còn trỏ vào yêu cầu này**, điều kiện `= request_id`, bỏ qua khi không dòng nào còn khóa. Thua cuộc đua (điều kiện thất bại) thì đọc lại và dùng kết quả của bên thắng; chỉ bên thắng ghi nhật ký `capture_expired`. Hệ quả: dòng đơn không bị khóa mãi khi người mua bỏ đi, và người mua gửi lại được từ link shop mà không cần người bán mở lại. Yêu cầu `capture_expired` ghi trước F3 có thể còn giữ khóa tới khi người bán "Mở lại" (16).

**Hạn 10 phút theo đồng hồ server.** `extra_deadline_at` = min(lúc ghi kết luận vòng đầu + `EXTRA_BEAT_WINDOW_S` (600 giây, hằng số trong code), `expires_at` của phiên), nên lời mời không bao giờ dài hơn hạn 30 phút của phiên. Không có job chạy nền. **Mọi** đường đọc của yêu cầu hoặc phiên (13, 14, 15, 21–26) kiểm hạn trước khi trả: quá hạn thì ghi kết thúc (có điều kiện, như `_mark_expired` hiện có, nên chỉ một đường đọc thắng), rồi mới trả kết quả. Không người đọc nào thấy `awaiting_extra` hay `extra_pending` sau hạn. Lý do: cùng cách phiên 30 phút đang hết hạn, không thêm hạ tầng và không dựa vào việc trang còn mở.

**Ba lối ra.** Giai đoạn chụp thêm kết thúc khi không còn món `pending`; một yêu cầu không bao giờ kẹt ở `awaiting_extra`:

| Lối ra | Món `pending` thành | Khi nào |
|---|---|---|
| (a) Nhịp bổ sung cuối cùng đóng | — (nhịp cuối vừa thành `done`) | Người mua chụp đạt, hoặc trượt cả 2 lần (nhịp vẫn đóng, `done`) |
| (b) Hết hạn | `expired` | `now` ≥ `extra_deadline_at`, phát hiện ở bất kỳ đường đọc nào |
| (c) Người bán quyết định | `cancelled` | Endpoint 15 nhận quyết định, hoặc endpoint 16 mở lại, khi yêu cầu còn `awaiting_extra`; việc kết thúc nằm trong cùng giao dịch với việc ghi quyết định hoặc mở lại |

Khi kết thúc, phiên thành `complete` (cùng một ghi có điều kiện `rev`), rồi:

- có món `done` (trường hợp a, và b khi người mua đã chụp xong một số món): yêu cầu về `assessing` và API giao `PipelineFunction` thẩm định lại đúng các món đó (`reassess_item_ids`, `api.md` mục 7);
- không có món `done` (b), hoặc lối (c) dù có món `done` hay không: yêu cầu về `ready`, giữ nguyên kết luận vòng đầu. Với (c) thì quyết định của người bán (hoặc việc mở lại) được ghi trong cùng giao dịch; món `done` chưa thẩm định lại cũng giữ kết luận cũ. Với mở lại (16), yêu cầu thành `reopened` thay vì `ready`.
- **Thẩm định lại:** kết quả chỉ được ghi với điều kiện `status = assessing`; yêu cầu đã `reopened` thì bỏ kết quả. Dòng thẩm định lại bị lỗi thì giữ kết luận vòng đầu của dòng đó, ghi `assessment_failed`, và yêu cầu về `ready`; cả lần chạy hỏng (đường `_hand_to_seller` của `pipeline.py`) thì `needs_human` như hiện nay.

Ghi nhật ký (`audit_log`): `extra_beat_requested` cho từng món khi mời chụp, `extra_beat_expired` khi hết hạn, `extra_beat_cancelled` khi người bán quyết định.

### `handoffs`

`token_hash` (SHA-256 hex của token), `request_id`, `shop_id`, `expires_at` (10 phút), `used_at`, `ttl`.

- Đổi token: `UPDATE SET used_at = :now`, điều kiện `attribute_exists(token_hash) AND attribute_not_exists(used_at) AND expires_at > :now`. Token nhờ vậy chỉ dùng được một lần.

### `audit_log`

`request_id`, `at_event` (`<at>#<ULID>`), `shop_id`, `at`, `actor` (`buyer` | `seller` | `system` | `agent`), `action` (enum `LogAction`), `detail_vi`.

- `detail_vi` không chứa họ tên hay số điện thoại. Trang kết luận `Query` theo `request_id`, xếp tăng dần.

### `counters`

Một bảng cho mọi bộ đếm, cộng dồn bằng `ADD` nguyên tử.

| `counter_key` | Thuộc tính | TTL |
|---|---|---|
| `cost#<YYYY-MM-DD>` (ngày UTC) | `cost_usd_micros`, `llm_calls` | 35 ngày |
| `lookup_fail#<ip_hash>#<floor(epoch/600)>` | `count`: số lần tra mã sai trong cửa sổ 10 phút | 20 phút |
| `login_fail#<phone_hash>` | `count`, `locked_until` (epoch giây, số nguyên: lúc hết cửa sổ 15 phút; chỉ là khóa khi `count` đã tới 5) | 15 phút kể từ lần sai cuối |
| `sessions#<shop_id>#<YYYY-MM-DD>` | `count`: số phiên chụp của shop trong ngày (C4) | 2 ngày |
| `requests#<ip_hash>#<YYYY-MM-DD>` | `count`: số yêu cầu của một IP trong ngày (C4) | 2 ngày |
| `images#<shop_id>#<YYYY-MM-DD>` | `count`: số URL tải ảnh sản phẩm shop đã xin trong ngày (endpoint 6, C4) | 2 ngày |
| `assistant#<shop_id>#<YYYY-MM-DD>` (P1) | `count`: số câu shop đã hỏi trợ lý trong ngày (endpoint 32, giới hạn `RATE_ASSISTANT_PER_SHOP_DAY`, mặc định 30). Giữ chỗ bằng `ADD` có điều kiện trước khi gọi mô hình; trả chỗ khi `502` hay `503` | 2 ngày |
| `emails#<shop_id>#<YYYY-MM-DD>` (E1) | `count`: số email quyết định shop đã gửi trong ngày (endpoint 15, giới hạn `RATE_EMAILS_PER_SHOP_DAY`, mặc định 50). Giữ chỗ bằng `ADD` có điều kiện trước khi gửi; **không** trả chỗ, kể cả khi gửi lỗi | 2 ngày |
| `email_to#<recipient_hash>#<YYYY-MM-DD>` (E1) | `count`: số email gửi tới một địa chỉ nhận trong ngày (endpoint 15, giới hạn `RATE_EMAILS_PER_RECIPIENT_DAY`, mặc định 5). Giữ chỗ sau bộ đếm shop; không trả chỗ | 2 ngày |

- `ip_hash` và `phone_hash` là HMAC-SHA256 rút gọn 32 ký tự hex, ký bằng khóa phiên. (E1) `recipient_hash` cũng vậy, cùng khóa với `ip_hash`, tính trên địa chỉ nhận **đã chuẩn hóa**: chữ thường, bỏ phần `+tag` ở phần trước `@`; với `gmail.com` và `googlemail.com` còn bỏ dấu chấm ở phần trước `@` và coi hai tên miền là một (`googlemail.com` thành `gmail.com`). Nhờ vậy `a.b+x@gmail.com` và `ab@googlemail.com` dùng chung một bộ đếm, và người bán không vượt giới hạn 5 bằng cách đổi biến thể của cùng một hộp thư. Bản chuẩn hóa chỉ dùng để băm; thư vẫn gửi tới `buyer_email` nguyên văn. Khóa bộ đếm không bao giờ chứa địa chỉ thô.
- Trần chi phí (C4) đọc `cost#<hôm nay>`:
  - lúc gửi yêu cầu: đã chạm `DAILY_COST_HARD_USD` (mặc định 1,2) thì không nhận yêu cầu mới. Chi phí ngày cộng ước tính hạng `strong` vượt `DAILY_COST_SOFT_USD` (mặc định 0,9) thì yêu cầu được thẩm định bằng hạng `fast` (`api.md`, bước gửi yêu cầu);
  - lúc thẩm định: chi phí ngày đã vượt trần mềm thì cũng hạ xuống `fast`;
  - (P1) trợ lý (endpoint 32): chạm trần cứng thì không gọi mô hình (`503`), hoặc dừng giữa vòng lặp với câu trả lời cố định. Chi phí của mọi vòng cộng vào `cost#<hôm nay>` và `llm_calls`; trợ lý luôn dùng hạng `fast`, không có trần mềm riêng.
- Ước tính không ghi vào bộ đếm; bộ đếm chỉ cộng chi phí thật của từng lần gọi.

## 3. S3

Bucket media riêng tư `tk-{stage}-media-{account_id}`: bật Block Public Access và mã hóa SSE-S3.

| Tiền tố | Nội dung | Ai ghi | Hết hạn |
|---|---|---|---|
| `references/{shop_id}/{image_id}.jpg` | Ảnh gốc của sản phẩm | Người bán, qua URL PUT ký sẵn | Không |
| `frames/{shop_id}/{request_id}/b{index}-a{attempt}-f{frame}.jpg` | Khung hình người mua | Web của người mua, qua URL PUT ký sẵn hết hạn ở hạn nhịp + 5 giây | Lifecycle xóa sau 7 ngày; nút "Xóa ngay" xóa sớm |
| `samples/...` | Dữ liệu mẫu (C5) | Script nạp dữ liệu | Không |

- **CORS:** chỉ cho `PUT` từ `PUBLIC_BASE_URL` (thêm `http://localhost:5173` ở stage dev), header `Content-Type`.
- **Kiểm tra:** URL ký sẵn gắn `Content-Type: image/jpeg`. Khi báo xong nhịp, API gọi `HeadObject` từng khung: phải tồn tại, ≤ 1,5 MB, đúng `image/jpeg`.
- Mô hình không bao giờ nhận URL S3. Gói AI đọc ảnh rồi gửi dạng base64.
- Web app nằm ở một bucket riêng (`tk-{stage}-web-{account_id}`), chỉ CloudFront đọc được, qua OAC.

## 4. Dữ liệu cá nhân

- Dữ liệu cá nhân chỉ gồm họ tên, số điện thoại và email: của người mua là họ tên và email (`requests`), của người bán là họ tên, số điện thoại và email (`accounts`, `shops.owner_phone`). Không thu địa chỉ, không thu số điện thoại người mua.
- (E1) `requests.emails[].body_text` là dữ liệu cá nhân ở mức như `buyer_email`: chỉ shop này đọc, qua endpoint (14), (15). Thân thư không có mã đơn, số điện thoại hay họ tên người mua. Địa chỉ người mua rời hệ thống đúng một lần cho mỗi email, tới máy chủ SMTP `smtp.gmail.com`; log và nhật ký không ghi địa chỉ hay nội dung thư.
- Log và nhật ký chỉ dùng `request_id` và `shop_id`. IP chỉ lưu dạng băm.
- Shop A không đọc được dữ liệu shop B: endpoint người bán lấy `shop_id` từ cookie, không bao giờ từ body hay URL. Endpoint người mua dùng `shop_id` trong URL chỉ để tra đúng một mã đơn.
- (P1) Trợ lý cho người bán (endpoint 32) không lưu gì: không có bảng hay item cho hội thoại, câu hỏi hay câu trả lời; web giữ lịch sử trong bộ nhớ trang. Kết quả tool của trợ lý (`AssistantToolResult`) không có họ tên, email hay số điện thoại người mua; lời khiếu nại, ghi chú quyết định và giải thích tín hiệu đi qua bộ che trước khi tới mô hình (`api.md` endpoint 32). Log không ghi nội dung chat. Ngoài hai bộ đếm (`assistant#...` và `cost#...`), trợ lý không ghi gì.
- "Xóa ngay" xóa mọi object dưới `frames/{shop_id}/{request_id}/` và đặt `frames_deleted: true`.
