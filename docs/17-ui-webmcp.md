# 17 — WebMCP trên console người bán (B6b, P2)

Tài liệu gửi bạn làm web. Ngày 02/12/2026. Làm **sau** `docs/16` và `docs/13`, `docs/14`.

**WebMCP là gì:**
- Trang web tự khai báo một số "tool" cho agent chạy trong trình duyệt (agent của Chrome, hoặc extension). Agent gọi tool thay vì bấm từng nút trên trang.
- Tool chạy **trong trang**, gọi API bằng chính cookie của người bán. Server không đổi gì.
- Với Thật Không?, người bán có thể nói với agent: "Mở các yêu cầu nghi giả hôm nay", "Hoàn tiền cho sản phẩm bị vỡ của yêu cầu này". Agent mở trang và chuẩn bị quyết định. **Người bán vẫn là người bấm xác nhận.**

Nguồn: [WebMCP Imperative API](https://developer.chrome.com/docs/ai/webmcp/imperative-api) (Chrome, cập nhật 26/11/2026), [tổng quan WebMCP](https://developer.chrome.com/docs/ai/webmcp).

## 1. API của trình duyệt

Phần này tóm tắt tài liệu của Chrome. Chỗ nào tài liệu chưa nói rõ thì có ghi.

- **Điểm vào:** `document.modelContext`. Không phải `navigator.modelContext` như `docs/10` ghi trước đây.
- **Kiểm có hỗ trợ không:** `"modelContext" in document`. Không có thì bỏ qua hết, trang chạy như cũ.
- **Đăng ký:** `document.modelContext.registerTool(tool, { signal })`, trả về promise.
  - Không có hàm `unregisterTool`. Muốn gỡ tool thì truyền `signal` của một `AbortController` rồi gọi `abort()`.
- **Một tool:**
  ```ts
  {
    name: "list_requests",
    description: "…",                       // tiếng Việt, nói rõ tool làm gì và trả gì
    inputSchema: { type: "object", properties: {…}, required: [...], additionalProperties: false },
    annotations: { readOnlyHint: true },     // tool chỉ đọc
    // annotations: { consequentialHint: true } cho tool đổi dữ liệu
    // annotations: { untrustedContentHint: true } khi kết quả có chữ người mua viết
    async execute(input, { signal }) { return "…"; }  // trả về chuỗi
  }
  ```
- **Bật để thử:**
  - Chrome 149 trở lên, mở `chrome://flags/#enable-webmcp-testing`, chọn Enabled, rồi khởi động lại Chrome;
  - cài extension **Model Context Tool Inspector** (Chrome Web Store) để xem danh sách tool và gọi thử từng tool bằng tay.
- **Trên link thật cho máy không bật flag:** cần token origin trial "WebMCP". Thái đăng ký, xem mục 6.
- **`consequentialHint`:**
  - Tài liệu nói hint này cho phép agent và trình duyệt bắt người dùng xác nhận, nhưng chưa nói trình duyệt nào làm thật.
  - Vì vậy **trang tự hỏi người bán** (mục 3). Không dựa vào trình duyệt.

## 2. Danh sách tool

8 tool, chỉ đăng ký trên console người bán (`/seller/*`) khi đã đăng nhập. Trang người mua **không** có tool nào.

| Tool | Endpoint | Loại | Input |
|---|---|---|---|
| `list_requests` | (13) | `readOnlyHint` | `label?`, `status?`, `order_code?` |
| `open_request` | (14) | `readOnlyHint`, `untrustedContentHint` | `request_id` |
| `set_decision` | (15) | `consequentialHint` | `request_id`, `decisions: [{item_id, decision, note?}]` |
| `list_orders` | (12) | `readOnlyHint` | không có |
| `create_order` | (9) nếu thiếu mã, rồi (10) | `consequentialHint` | `order_code?`, `items: [{product_id, quantity}]` |
| `create_trial_order` | (11) | `consequentialHint` | không có |
| `list_products` | (8) | `readOnlyHint` | không có |
| `get_shop_link` | (5) | `readOnlyHint` | không có |

**Bỏ so với `docs/10` cũ:**
- `draft_reply`: tin soạn sẵn đã bỏ, hệ thống tự gửi email khi quyết định (E1).
- `create_product`: sản phẩm bắt buộc có ảnh, agent không chụp được.

**Không làm tool cho các việc sau.** Chỉ người bán làm bằng tay:
- mở lại (16);
- xóa khung hình (17);
- sửa, xóa sản phẩm và đơn (28–31).

**Enum** lấy từ type sinh ra của hợp đồng (`contracts.ts`), không gõ tay:
- `decision`: `refund`, `reject`, `request_more_evidence`;
- `label`: `trusted`, `need_more_evidence`, `suspected_fake`, `not_photo_verified`;
- `status`: 7 trạng thái của `RequestStatus`.

`description` của mỗi tool viết tiếng Việt, ngắn, nói rõ:
- tool trả gì;
- với tool đổi dữ liệu: "Trang sẽ hỏi người bán xác nhận trước khi gửi".

### 2.1 Kết quả trả về

`execute` trả một chuỗi JSON (`JSON.stringify`) đã rút gọn. **Không trả nguyên response của API.**

- **Không bao giờ có:** `buyer` (họ tên, email), URL ảnh, `capture`, `log`, `body_text` của email. Lý do: agent có thể gửi kết quả cho mô hình bên ngoài.
- **`list_requests`:** mỗi yêu cầu có `request_id`, `created_at`, `order_code`, `status`, `label`, `trust_score`, `product_mismatch`. Thêm `items` với mỗi dòng: `item_id`, `product_name`, `quantity`, `line_value_vnd`, `label`, `trust_score`, `decision`. Tối đa 50 yêu cầu đầu tiên, kèm `total`.
- **`open_request`:**
  - chuyển trang sang `/seller/requests/:id`, để người bán thấy cùng thứ agent thấy;
  - trả `request_id`, `status`, `extra_deadline_at`;
  - mỗi dòng trả `item_id`, `product_name`, `quantity`, `line_value_vnd`, `label`, `trust_score`, `decision`, `extra_beat.status`, và từ `verdict`: `summary_vi`, `suggested_action`, `hard_rules[].message_vi`, `signals[]` gồm `key`, `status`, `explanation_vi`;
  - `complaint_text` (chữ người mua viết) đặt trong trường riêng `buyer_text_untrusted`. Tool có `untrustedContentHint` vì chữ này có thể chứa câu lừa agent.
  - `emails`: chỉ `status` và `item_ids` của từng bản ghi.
- **`set_decision`:** sau khi gửi, trả `status` mới của yêu cầu, quyết định từng dòng, dòng nào đã mở lại, và `status` của email mới nhất ("sent", "failed" kèm `error_vi`, "not_sent").
  - (F5) API trả `409 already_decided` sau khi người bán đã đồng ý (dòng vừa được quyết định bởi lần gọi khác) thì tool trả đúng lỗi đó (`error: already_decided`, `message_vi` của server) và trang đọc lại yêu cầu.
  - Người bán bấm Hủy thì trả `{"cancelled": true, "message_vi": "Người bán chưa đồng ý, chưa gửi quyết định."}`.
- **`create_order`, `create_trial_order`:** `order_code`, các dòng (tên, số lượng, giá trị dòng), `order_value_vnd`.
- **`list_orders`:** mỗi đơn có `order_code`, `created_at`, `is_trial`, `has_requests`, `order_value_vnd`, và các dòng (tên, số lượng). Tối đa 50 đơn.
- **`list_products`:** `product_id`, `name`, `price_vnd`, `in_use`.
- **`get_shop_link`:** `shop_url`.
- **Lỗi API:** trả `{"error": code, "message_vi": …}` lấy từ lỗi của server, không ném lỗi.
  - `401` thì ghi thêm "Người bán cần đăng nhập lại".

## 3. Người bán xác nhận (bắt buộc)

Ba tool có `consequentialHint` **không bao giờ** gọi API ghi dữ liệu trước khi người bán bấm đồng ý trên trang.

- **`set_decision`:**
  1. Chuyển trang sang `/seller/requests/:id`. Kiểm input với dữ liệu (14):
     - `item_id` không thuộc yêu cầu, hoặc trùng nhau: trả lỗi, không mở hộp thoại;
     - yêu cầu không ở trạng thái quyết định được (`ready`, `needs_human`, `awaiting_extra`): trả lỗi, không mở hộp thoại;
     - (F5) dòng nào đã có quyết định: trả `{"error": "already_decided", "message_vi": "Sản phẩm này đã có quyết định. Muốn đổi, hãy mở lại yêu cầu.", "item_ids": [...]}`, không mở hộp thoại, không POST. Mỗi dòng chỉ quyết định một lần; agent không có tool mở lại, người bán tự bấm "Mở lại yêu cầu".
  2. Mở hộp thoại xác nhận (dùng component dialog sẵn có, không dùng `window.confirm`):
     - tiêu đề: "Agent đề nghị gửi quyết định";
     - mỗi dòng: tên sản phẩm, số lượng, quyết định bằng chữ ("Hoàn tiền", "Từ chối", "Yêu cầu thêm bằng chứng"), ghi chú nếu có;
     - dòng nhãn `suspected_fake` mà agent đề nghị "Hoàn tiền" thì in đậm nhãn "Nghi giả" cạnh dòng đó;
     - dòng "Yêu cầu thêm bằng chứng" có câu của `docs/14`: sản phẩm sẽ được mở lại để người mua gửi yêu cầu mới;
     - một dòng cuối: "Hệ thống sẽ gửi email kết quả tới người mua sau khi bạn đồng ý."
     - Hai nút: "Đồng ý gửi" và "Hủy". Mặc định focus vào "Hủy".
  3. "Đồng ý gửi": gọi (15) **một lần** với đúng body đã hiện, rồi làm mới dữ liệu trang (invalidate `sellerKeys` như `useDecide`).
  4. Đóng hộp thoại bằng Esc, bấm ra ngoài, hay `signal` bị hủy đều tính là "Hủy".
- **`create_order`, `create_trial_order`:** hộp thoại tương tự, liệt kê mã đơn và các dòng.
- **Không có tham số nào** (ví dụ `confirm: true`) cho agent bỏ qua hộp thoại.
- Chỉ mở **một hộp thoại mỗi lúc**. Agent gọi tool đổi dữ liệu khi hộp thoại khác còn mở thì trả lỗi "Đang chờ người bán xác nhận việc trước".

Đây là quy tắc 11 của dự án: nghi giả luôn do người quyết định, API không tự hoàn tiền.

**Ghi chú sau khi làm (02/12):**
- `create_trial_order`: server mới chọn mã đơn khi tạo, nên hộp thoại không có mã đơn, chỉ liệt kê các sản phẩm mẫu. Chấp nhận.
- **Giới hạn:** hộp thoại chặn được agent gọi tool, nhưng không chặn được một agent tự bấm phần tử trên trang. Một agent trình duyệt có quyền bấm thì về lý thuyết có thể tự bấm "Đồng ý gửi". Trang không ngăn được việc này. Ghi vào phần rủi ro của slide và README.

## 4. Gợi ý cấu trúc mã

```
src/webmcp/
  types.d.ts        khai báo tối thiểu cho document.modelContext (lib.dom chưa có)
  originTrial.ts    chèn <meta http-equiv="origin-trial"> từ import.meta.env.VITE_WEBMCP_OT_TOKEN (nếu có)
  summaries.ts      hàm thuần: response API → kết quả rút gọn của mục 2.1 (test dễ)
  tools.ts          8 mô tả tool, execute gọi api() trong api/http.ts
  confirm.tsx       hộp thoại + hàm requestConfirm(...) trả Promise<boolean>
  useWebMcp.ts      hook: kiểm hỗ trợ, đăng ký tool với AbortController, abort khi unmount hoặc đăng xuất
```

- **Gọi hook ở `SellerLayout`**, chỉ khi `useSellerMe` đã có hồ sơ. Đăng xuất hoặc rời `/seller/*` thì `abort()`, tool biến mất.
- **Chuyển trang:** dùng `router.navigate` của data router để người bán thấy trang agent đang làm.
- **Chạy được với mock (MSW):** dùng `pnpm --filter web dev` với Chrome đã bật flag và extension Inspector để thử cả 8 tool trên dữ liệu mẫu.
- **Token origin trial:**
  - `originTrial.ts` chèn thẻ meta khi biến có giá trị, **trước** khi kiểm `"modelContext" in document`;
  - biến trống thì không chèn gì;
  - token không phải bí mật, nhưng chỉ dùng được cho đúng origin đã đăng ký.

## 5. Test (vitest, không cần trình duyệt thật)

- [ ] Giả `document.modelContext = { registerTool: vi.fn() }`: sau khi đăng nhập, đúng 8 tool được đăng ký, tên đúng bảng mục 2.
  - Tool chỉ đọc có `readOnlyHint: true`.
  - 3 tool đổi dữ liệu có `consequentialHint: true`.
  - `open_request` có `untrustedContentHint: true`.
- [ ] Mỗi `inputSchema` là `type: "object"`, `additionalProperties: false`, và enum khớp type của hợp đồng.
- [ ] Không có `document.modelContext`: `SellerLayout` và các trang chạy bình thường, không lỗi console.
- [ ] Trang người mua (`/s/:shopId`, `/capture`, `/done`): không đăng ký tool nào.
- [ ] Đăng xuất: `signal` đã truyền vào `registerTool` bị `abort`.
- [ ] Kết quả của `list_requests`, `open_request`:
  - không có họ tên, email người mua, URL ảnh;
  - với dữ liệu mock có email `…@…`, chuỗi trả về không chứa chuỗi đó.
- [ ] `set_decision`, bấm "Hủy": không có request POST tới (15), kết quả có `cancelled: true`.
- [ ] `set_decision`, bấm "Đồng ý gửi": đúng một POST tới (15) với body đã hiện. Kết quả có `status` của email.
- [ ] `set_decision` với `item_id` lạ: trả lỗi, không mở hộp thoại, không POST.
- [ ] (F5) `set_decision` cho dòng đã có quyết định: trả `already_decided` với câu tiếng Việt, không mở hộp thoại, không POST. Nếu API trả `409 already_decided` sau khi người bán đồng ý, tool trả đúng lỗi đó.
- [ ] Gọi `set_decision` lần hai khi hộp thoại đầu còn mở: lần hai trả lỗi.
- [ ] `create_order` không có `order_code`: gọi (9) lấy mã gợi ý, hộp thoại hiện mã đó.

E2E (Playwright) không bắt buộc cho thẻ này: Chromium của CI chưa có WebMCP.

## 6. Việc của Thái (không phải code)

1. **Máy demo:** Chrome bản 149 trở lên, bật `chrome://flags/#enable-webmcp-testing`, cài extension Model Context Tool Inspector.
2. **Link thật cho máy không bật flag:**
   - đăng ký origin trial "WebMCP" tại [trang đăng ký](https://developer.chrome.com/origintrials/#/register_trial/4163014905550602241), origin `https://d3bed9ugxzwag2.cloudfront.net`;
   - lưu token thành **biến** (không phải secret) của repo: `gh variable set WEBMCP_OT_TOKEN`;
   - workflow `deploy` truyền biến này vào bước build web dưới tên `VITE_WEBMCP_OT_TOKEN`; điều phối đã thêm dòng này;
   - deploy lại.
3. **Không thấy tool trên link thật mà local thấy:** báo điều phối. CloudFront đang gửi `Permissions-Policy: camera=(self)`. Tài liệu Chrome nói WebMCP chịu Permissions Policy `tools`, nên có thể phải thêm `tools=(self)`.

## 7. Phần khác với khung chat (P1)

- **Khung chat** (`docs/13`): chạy trên server qua endpoint 32, chỉ đọc, không quyết định.
- **WebMCP:** chạy trong trình duyệt, đổi được dữ liệu, nhưng luôn qua hộp thoại xác nhận của trang.
- Hai phần độc lập. Trình duyệt không có WebMCP thì khung chat vẫn dùng được.
