# Thay đổi giao diện sau lần chạy thử ngày 30/11 (T03)

> Ngày 01/12/2026. Thái và người phụ trách web chạy thử luồng hoàn hàng trên link thật, rồi chốt các thay đổi dưới đây. Tài liệu này chỉ nói về **giao diện** (`apps/web/`). Thay đổi hợp đồng và API đi trong thẻ `tasks/T03.md` và các thẻ C2e, C2f, C3c, C5b. **Làm UI sau khi các thẻ đó đã merge**, vì web cần các trường và endpoint mới.

## 1. Mô hình mới, nói ngắn

- **Một dòng đơn là một sản phẩm kèm số lượng**, ví dụ "Bánh x3". Một đơn có 1–10 sản phẩm khác nhau; không có hai dòng cùng một sản phẩm. Số lượng mỗi dòng là 1–99.
- **Hoàn hàng tính theo dòng.** Người mua chọn sản phẩm cần hoàn, viết khiếu nại cho sản phẩm đó, và chỉ chụp **một** chiếc bị hỏng. Kết luận áp cho cả dòng: hoàn thì hoàn toàn bộ số lượng của sản phẩm đó. Giá trị hoàn = đơn giá × số lượng.
- **Sản phẩm đang được dùng** (có trong ít nhất một đơn còn tồn tại) thì không sửa, không xóa được.
- **Đơn đã có yêu cầu hoàn hàng** (từng có ít nhất một yêu cầu, kể cả yêu cầu đã mở lại) thì không sửa, không xóa được, và đơn đó xuất hiện ở tab "Yêu cầu hoàn hàng".

## 2. API mà web dùng (chốt trong T03)

| Thay đổi | Chỗ dùng |
|---|---|
| `OrderCreateRequest.items[]` có thêm `quantity` (1–99, mặc định 1). `product_id` không được lặp trong một đơn (`400 validation_failed`) | Form tạo và sửa đơn |
| `Order.items[]` có thêm `quantity` và `line_value_vnd` (đơn giá × số lượng). `order_value_vnd` = tổng `line_value_vnd` | Tab Đơn hàng, tab Yêu cầu hoàn hàng |
| `Order` có thêm `has_requests` (boolean) | Khóa nút sửa/xóa; lọc đơn cho tab Yêu cầu hoàn hàng |
| `Product` có thêm `in_use` (boolean) | Khóa nút sửa/xóa sản phẩm |
| Mới: `PATCH /api/seller/products/{product_id}` (đổi tên, giá, ảnh) và `DELETE /api/seller/products/{product_id}`. Sản phẩm đang dùng thì `409 product_in_use` | Tab Sản phẩm |
| Mới: `PUT /api/seller/orders/{order_code}` (thay danh sách dòng, không đổi mã đơn) và `DELETE /api/seller/orders/{order_code}`. Đơn đã có yêu cầu thì `409 order_has_requests` | Tab Đơn hàng |
| `GET /api/seller/requests` nhận thêm `order_code=` | Mở rộng một đơn trong tab Yêu cầu hoàn hàng |
| `RequestSummary.items[]` và `RequestDetail.items[]` có thêm `quantity` và `line_value_vnd` | Tab Yêu cầu hoàn hàng, trang kết luận |
| `OrderLookupResult.items[]` (người mua) có thêm `quantity` | Trang shop của người mua |
| `item_labels` trong `BeatView` chỉ còn tên sản phẩm, không còn hậu tố "(món k/m)" | Màn hình chụp |

## 3. Phía người bán

### 3.1 Tab "Sản phẩm" (`ProductsPage.tsx`)

- Mỗi sản phẩm có thêm nút **Sửa** và **Xóa**.
- **Sửa** mở lại form như khi tạo (tên, giá, ảnh gốc), điền sẵn giá trị hiện tại; lưu bằng `PATCH`.
- **Xóa** hỏi xác nhận ("Xóa sản phẩm này? Không hoàn tác được."), rồi gọi `DELETE`.
- Sản phẩm có `in_use: true`: hai nút bị khóa, kèm dòng chú thích "Sản phẩm đã có trong đơn hàng nên không sửa hay xóa được." Nếu API vẫn trả `409 product_in_use` (ví dụ có người vừa tạo đơn), hiện đúng câu đó và tải lại danh sách.

### 3.2 Tab "Đơn hàng" (`OrdersPage.tsx`, `OrderForm.tsx`)

- **Bỏ** mọi ghi chú tình trạng hoàn hàng của từng sản phẩm (nhãn, trạng thái yêu cầu). Tab này chỉ còn là danh sách đơn.
- Mỗi dòng hiện **tên sản phẩm × số lượng**, ví dụ "Bánh x3", kèm thành tiền của dòng; cuối đơn là tổng giá trị đơn.
- **Form tạo và sửa đơn:**
  - mỗi sản phẩm chỉ chọn được một lần; sản phẩm đã có trong đơn thì không hiện lại trong danh sách chọn;
  - mỗi dòng có ô **số lượng** (1–99) kẹp giữa hai nút **−** và **+**; nút − khóa ở 1, nút + khóa ở 99; gõ tay ngoài khoảng thì đưa về giới hạn gần nhất;
  - ô giá giữ như hiện tại (mặc định giá sản phẩm, sửa được); thành tiền của dòng và tổng đơn cập nhật ngay khi đổi số lượng.
- Mỗi đơn có thêm nút **Sửa** và **Xóa**:
  - **Sửa** mở form trên với các dòng hiện tại; mã đơn hiện ra nhưng không sửa được; lưu bằng `PUT`;
  - **Xóa** hỏi xác nhận rồi gọi `DELETE`;
  - đơn có `has_requests: true`: hai nút bị khóa, kèm chú thích "Đơn đã có yêu cầu hoàn hàng nên không sửa hay xóa được."; nếu API trả `409 order_has_requests`, hiện đúng câu đó và tải lại.
- "Tạo đơn dùng thử" giữ nguyên; đơn dùng thử giờ có thể có số lượng lớn hơn 1.

### 3.3 Tab "Yêu cầu hoàn hàng" (`InboxPage.tsx`, `VerdictPage.tsx`)

Tab này chuyển sang **quản lý theo đơn hàng**.

- **Danh sách:** chỉ gồm các đơn có `has_requests: true` (lấy từ danh sách đơn, endpoint 12). Đơn chưa có yêu cầu nào thì không xuất hiện.
- **Mỗi đơn** hiện giống thẻ đơn hiện tại của tab Đơn hàng, **kèm ghi chú tình trạng hoàn hàng cho từng sản phẩm**: dời nguyên phần ghi chú đang có ở tab Đơn hàng sang đây (nhãn kết luận, trạng thái yêu cầu). Sản phẩm không có yêu cầu thì không có ghi chú.
- **Thứ tự đơn:** đơn có yêu cầu rủi ro cao hơn đứng trước, theo đúng thứ tự rủi ro của hộp yêu cầu hiện tại (`api.md` mục 5); cùng mức thì đơn có yêu cầu mới hơn đứng trước. Bộ lọc nhãn hiện có (tab "Chưa xác thực bằng ảnh"...) áp lên các đơn: đơn hiện ra nếu có ít nhất một yêu cầu khớp.
- **Bấm vào một đơn:** mở ra ngay bên dưới đơn đó danh sách **các lần người mua gửi yêu cầu** cho đơn (gọi `GET /api/seller/requests?order_code=<mã>`), mới nhất trước. Mỗi lần gửi hiện thời điểm, các sản phẩm của lần đó và nhãn. Bấm vào một lần gửi thì hiện **đánh giá chi tiết của hệ thống AI**, giữ nguyên nội dung và hành động của trang kết luận hiện tại (căn cứ, ảnh, quyết định từng sản phẩm, mở lại, xóa ảnh). Có thể hiện ngay bên dưới hoặc mở trang kết luận như hiện tại; chọn cách nào dễ dùng hơn trên điện thoại.
- Trên trang kết luận, mỗi sản phẩm hiện "Tên × số lượng" và **giá trị hoàn của dòng** (`line_value_vnd`), không chỉ đơn giá.
- Hỏi kết quả mỗi 2 giây khi yêu cầu đang `assessing`: giữ như hiện tại.

## 4. Phía người mua

### 4.1 Trang shop, sau khi nhập đúng mã đơn (`ShopPage.tsx`, `ItemPicker.tsx`)

- Hiện toàn bộ đơn như cũ, nhưng **gom theo sản phẩm**: mỗi sản phẩm một dòng, có số lượng bên cạnh, ví dụ "Bánh x3".
- Người mua **chọn theo sản phẩm**, rồi viết lời khiếu nại cho từng sản phẩm đã chọn.
- Ngay dưới sản phẩm đã chọn có số lượng lớn hơn 1, hiện chú thích: "Bạn chỉ cần chụp 1 chiếc bị lỗi. Nếu được chấp nhận, cả 3 chiếc Bánh sẽ được hoàn." (thay số lượng và tên thật).
- Sản phẩm đã có yêu cầu đang mở (`has_active_request`) giữ hành vi hiện tại: không chọn được, ghi "Món này đã gửi yêu cầu".

### 4.2 Màn hình chụp (`CapturePage.tsx`, `CaptureIntro.tsx`)

- Nhịp cận cảnh và nhịp đổi góc của một sản phẩm có số lượng lớn hơn 1: thêm một dòng nhắc trên khung hình, "Chụp 1 chiếc [tên] bị lỗi". Phần hướng dẫn của nhịp (`instruction_vi`) giữ nguyên.
- `item_labels` giờ chỉ còn tên sản phẩm; bỏ mọi xử lý riêng cho hậu tố "(món k/m)".
- Màn hình giới thiệu trước khi chụp: nếu đơn có sản phẩm số lượng lớn hơn 1, thêm câu "Mỗi sản phẩm chỉ cần chụp một chiếc."

### 4.3 Trang đã gửi (`SubmittedPage.tsx`)

- Danh sách sản phẩm đã gửi hiện "Tên × số lượng".

## 5. Mock và test của web

- Mock (`src/mocks/`) theo hợp đồng mới: số lượng, `line_value_vnd`, `has_requests`, `in_use`, 4 endpoint sửa/xóa, `order_code=` của endpoint 13, hai lỗi `409` mới.
- Test Ajv qua MSW (`src/mocks/handlers/seller.test.ts`) kiểm theo `bundle.schema.json` mới.
- Thêm test cho form đơn: không chọn trùng sản phẩm, nút +/− và giới hạn 1–99, tổng tiền.
- E2E: một luồng có sản phẩm số lượng 3, người mua chọn sản phẩm đó, chụp, rồi người bán thấy đơn trong tab Yêu cầu hoàn hàng.

## 6. Chưa làm trong lượt này

- Chọn hoàn **một phần** số lượng của một dòng (ví dụ hoàn 1 trong 3 chiếc): không làm; hoàn theo cả dòng.
- Gộp các đơn cũ đã có dòng trùng sản phẩm: dữ liệu trên bản deploy trước T03 là dữ liệu thử, xóa đi rồi tạo lại.
