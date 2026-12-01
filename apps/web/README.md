# apps/web

Web app của "Thật Không?": trang người mua (tra mã đơn, chọn một hoặc nhiều sản phẩm với khiếu nại cho từng sản phẩm, chụp ⌈n/4⌉ + n + 1 nhịp do server phát, chuyển thiết bị) và console người bán (tài khoản, sản phẩm có sửa và xóa, đơn có số lượng, sửa và xóa, link shop, tab Yêu cầu hoàn hàng quản lý theo đơn, trang kết luận). Một dòng đơn là một sản phẩm kèm số lượng; hoàn hàng tính theo cả dòng. Đặc tả giao diện: `docs/11-ui-changes.md`. React 19, Vite 8, TanStack Query, Tailwind 4, MSW 3.

## Lệnh

```bash
pnpm --filter web dev          # mọi nhóm API chạy bằng mock MSW
pnpm --filter web test         # vitest, offline
pnpm --filter web e2e          # Playwright, camera giả, build --mode mock; chạy trong CI (job web-e2e), không cần cài Chromium trên máy
pnpm --filter web build        # bản deploy: gọi API thật cho mọi nhóm
pnpm --filter web build:mock   # bản demo: API giả lập ngay trong trình duyệt
pnpm --filter web check:bundle # sau build: chỉ ProductsPage có <input type="file"> (AGENTS.md quy tắc 8)
```

## Hợp đồng

- Type lấy từ `@refundguard/contracts/types`; không tự đặt trường ngoài `contracts/`.
- Mọi lời gọi đi qua `api(id, opts)` trong `src/api/http.ts`, theo bảng `src/api/endpoints.ts` (số endpoint khớp `docs/contracts/api.md`).
- Ở chế độ dev, mỗi phản hồi 2xx được kiểm bằng Ajv theo `bundle.schema.json` (`src/api/devValidate.ts`); lệch hợp đồng thì in `[contract]` ra console.
- Mock (`src/mocks/`) trả đúng hình dạng và mã lỗi của API thật. `src/mocks/handlers/*.test.ts` chạy luồng qua MSW và fail nếu có `[contract]`.

## Nối với API thật

Chọn nhóm chạy thật bằng `VITE_API_REAL`, ví dụ `buyer`, `seller` hoặc `public,buyer,seller`. Nhóm nào không có tên thì chạy mock. `GET /api/health` luôn gọi thật. Không trộn mock và API thật theo từng endpoint: hai bên không dùng chung dữ liệu, nên đơn tạo ở API thật thì mock không thấy.

| Endpoint | Thẻ phía API | Web dùng ở |
|---|---|---|
| 0, 18 | T00 (đã có) | `ShopPage` |
| 1–5 | C2a | `LoginPage`, `RegisterPage`, `SellerLayout`, `ShopLinkPage` |
| 6–12, 19, 28–31 | C2b, C2e, C2f | `ProductsPage`, `OrdersPage`, `OrderForm`, `ShopPage` |
| 20–27 | C2c (cần A2) | `ShopPage`, `CapturePage`, `HandoffQr`, `HandoffRedeemPage` |
| 13–17 | C2c tạo yêu cầu; C3 (cần A3, A4) ghi kết luận | `InboxPage` (ghép 12 và 13), `VerdictPage`, `DecisionPanel` |

Thứ tự gợi ý khi deploy: bật `seller` sau C2b, bật `buyer` sau C2c; tới C3 thì dùng `pnpm --filter web build` (mọi nhóm thật).

Những gì API thật phải giữ để web chạy không cần sửa:

- Cùng một tên miền CloudFront; web gọi `/api/...` bằng đường dẫn tương đối, cookie `tk_seller` (Path `/api/seller`) và `tk_buyer` (Path `/api/buyer`).
- Ảnh tải lên bằng `PUT` thẳng vào URL ký sẵn của S3 với `Content-Type: image/jpeg`, nên bucket media phải bật CORS cho `PUT` từ `PUBLIC_BASE_URL` (`docs/contracts/data.md` mục 3). Ảnh hiển thị bằng `<img>` với URL GET ký sẵn, không cần CORS.
- Lời chỉ dẫn của từng nhịp lấy từ `BeatView.instruction_vi` do server trả; web không giữ kho mẫu nhịp. Kho trong `src/mocks/store/catalog.ts` chỉ phục vụ mock. Khi A2 chốt `services/ai/app/challenge/catalog.json` thì cập nhật file mock này cho khớp.
- Lỗi luôn theo `ApiErrorResponse`; web hiện `message_vi` của server. Mã web xử lý riêng: `validation_failed` (lỗi theo trường), `item_not_in_order` (quay lại bước tra mã), `request_exists` (tra lại đơn rồi cho chọn lại món), `daily_cap_reached`, `ai_unavailable`, `phone_taken`, `order_code_taken`, `unauthenticated`, `login_locked`, `lookup_locked`, `session_moved`, `session_expired`, `session_complete`, `beat_closed`. Các mã khác chỉ hiện `message_vi`.
- Trang kết luận gọi lại (14) mỗi 2 giây khi `status` là `assessing`; tab Yêu cầu hoàn hàng làm mới danh sách đơn (12) và yêu cầu (13) mỗi 5 giây; lần gửi của một đơn mở ra bằng (13) với `order_code=`.

## Kịch bản demo (chỉ bản mock)

`?scenario=` hoặc bảng dev (góc màn hình): `all_pass`, `wrong_gesture_twice`, `late_frame`, `service_busy_once`, `not_verifiable`, `wrong_item`, `virtual_camera`, `assess_failed`. Tài khoản dùng thử: `0912345678` / `demo1234`. Mã đơn mẫu: `DH-7K2Q9M`, `DH-3P8XWA`, `DH-CUP2X2` (cốc x2 và tai nghe x1), `DH-TRIAL2` (đã có yêu cầu nên bị khóa sửa và xóa). Sản phẩm "Đĩa gốm men ngọc" không có trong đơn nào nên sửa và xóa được.
