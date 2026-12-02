# 13 — Giao diện trợ lý chat cho người bán (P1)

Tài liệu cho bạn làm web. Ngày 01/12/2026. Tài liệu gom mọi thay đổi `apps/web` cho khung chat trợ lý (B6a gộp A7b), đủ để làm ngay mà không phải đọc hết hợp đồng.

Khi lệch nhau thì hợp đồng thắng:
- `docs/10-web-guide.md` mục 4.6;
- `docs/contracts/api.md` endpoint 32;
- `contracts/assistant.schema.json` (`assistant_request`, `assistant_reply`).

## 0. Tình trạng

| Phần | Trạng thái |
|---|---|
| Hợp đồng (schema, kiểu TS, ví dụ) | B6a1, đã vào `main` (PR #32) |
| AI (prompt, Haiku) | B6a2, đã vào `main` (PR #35) |
| API (endpoint 32) | B6a3, đã vào `main` (PR #38) |
| Web | Đã làm với mock (`apps/web/src/features/assistant/`). Chưa thử trên link thật |

Chỗ web làm khác bản đầu của tài liệu này (không lệch hợp đồng):
- **Bố cục:** cột chat bên phải chỉ từ màn rộng **1280 px** trở lên (trang kết luận vốn đã có hai cột, nên mốc 768 px quá chật); dưới đó là một dòng nút "Hỏi trợ lý" dính dưới thanh tiêu đề, mở ngăn kéo.
- **Lịch sử:** nằm ở `SellerLayout`, nên còn nguyên khi chuyển giữa các tab; chỉ mất khi tải lại hoặc đăng xuất.
- **Tin soạn sẵn (`drafts`):** từ E1 hệ thống tự gửi email khi người bán gửi quyết định, nên thẻ tin có thêm dòng "Hệ thống tự gửi email khi bạn gửi quyết định; tin dưới đây chỉ để tham khảo."
- **Mock:** kết quả của câu hỏi kế tiếp chọn ở devpanel hoặc `?assistant=ok|slow|rate_limited|daily_cap|ai_unavailable|network` (không nằm trong `?scenario=`, vì kịch bản đó là cách xử lý yêu cầu của người mua).
- **Không làm:** nhập bằng giọng nói (tùy chọn).

## 1. Trợ lý làm gì

- Người bán hỏi bằng tiếng Việt về hồ sơ của shop mình. Ví dụ:
  - "Vì sao đơn DH-3P8XWA bị nghi?"
  - "Hôm nay có hồ sơ nào cần xem trước?"
  - "Soạn tin từ chối cho yêu cầu đó."
- Trợ lý **chỉ đọc**: tự xem danh sách và chi tiết yêu cầu qua tool phía server, rồi trả lời và dẫn mã yêu cầu. Nó không đổi nhãn, không quyết định, không gửi tin.
- Mỗi câu trả lời kèm:
  - những việc trợ lý đã làm (`steps`);
  - mã yêu cầu được dẫn (`cited_request_ids`);
  - tin nhắn soạn sẵn (`drafts`). Đây là tin đã lưu cùng kết luận, không do mô hình viết.
- Server không lưu hội thoại. Web giữ lịch sử trong bộ nhớ trang và gửi kèm mỗi câu hỏi.

## 2. Bố cục

- **Màn rộng (từ 1280 px):** khung chat nằm ở cạnh phải tab Yêu cầu hoàn hàng (`/seller/requests` và trang kết luận `/seller/requests/:id`). Rộng khoảng 360–400 px, cao bằng vùng nội dung, có nút thu gọn.
- **Màn hẹp hơn:** một dòng nút "Hỏi trợ lý" dính ngay dưới thanh tiêu đề (không nổi ở góc: nút nổi đè lên thanh "Gửi quyết định" dính đáy của trang kết luận, cao thấp thay đổi) mở khung chat dạng ngăn kéo toàn màn hình, có nút "Đóng"; bấm vào một mã yêu cầu trong khung thì ngăn kéo tự đóng để hiện trang kết luận (bấm kèm Ctrl/Cmd/Shift thì giữ nguyên). Không chiếm chỗ của danh sách yêu cầu.
- Khung chat giữ nguyên khi người bán chuyển giữa hộp yêu cầu và trang kết luận, vì lịch sử nằm trong bộ nhớ trang. Tải lại trang thì mất lịch sử, đúng hợp đồng.
- Các tab khác (Đơn hàng, Sản phẩm, Link shop) không có khung chat.

## 3. Khung chat

**Đầu khung:**
- Tiêu đề "Trợ lý".
- Dòng cố định: "Trợ lý chỉ đọc dữ liệu, không quyết định thay bạn."
- Khi `messages_left_today` < 5 thì hiện "Còn {n} câu hỏi hôm nay."

**Khung trống** (chưa hỏi gì): 3 câu gợi ý bấm được. Bấm thì điền vào ô nhập, chưa gửi:
- "Hồ sơ nào cần xem trước hôm nay?"
- "Vì sao hồ sơ mới nhất bị nghi giả?"
- "Tuần này có bao nhiêu hồ sơ cần thêm bằng chứng?"

**Ô nhập và gửi:**
- Ô nhập nhiều dòng, tối đa **500 ký tự**, có bộ đếm khi gần chạm giới hạn. Enter để gửi, Shift+Enter để xuống dòng.
- Cắt khoảng trắng hai đầu. Câu rỗng thì không gửi.
- Trong lúc chờ: khóa nút gửi, hiện "Trợ lý đang xem dữ liệu…" kèm hiệu ứng chờ. Một câu có thể mất tới **khoảng 25 giây**, nên không đặt timeout phía web dưới 30 giây.
- Nhập bằng giọng nói (Web Speech API, `lang = "vi-VN"`) là tùy chọn. Trình duyệt không hỗ trợ thì ẩn nút micro.

**Mỗi câu trả lời** (`AssistantReply`), hiện theo thứ tự:
1. **Việc trợ lý đã làm** (`steps`): danh sách nhỏ, chữ mờ, mỗi dòng là `summary_vi`, ví dụ "Xem 12 yêu cầu nhãn Nghi giả trong 7 ngày". Mặc định thu gọn thành một dòng "Đã xem {n} mục", bấm để mở. `steps` rỗng thì không hiện gì.
2. **Câu trả lời** (`answer_vi`):
   - Chữ thường, giữ xuống dòng. **Không render HTML hay Markdown thô** từ câu trả lời; nếu muốn in đậm thì chỉ hỗ trợ một tập rất hẹp và phải thoát ký tự.
   - Mỗi mã trong `cited_request_ids` xuất hiện trong chữ thì biến thành link tới `/seller/requests/{id}`.
   - Dưới câu trả lời có thêm hàng chip "Yêu cầu được dẫn" liệt kê các mã đó (rút gọn 8 ký tự cuối), bấm thì mở trang kết luận.
3. **Tin soạn sẵn** (`drafts`): mỗi phần tử là một thẻ nhỏ gồm:
   - tiêu đề "{tên quyết định theo `DECISION_VI`} · yêu cầu …{8 ký tự cuối} · sản phẩm {item_id}";
   - nội dung `text_vi`;
   - nút **"Sao chép"**.
   - Không có nút gửi hay nút quyết định trong khung chat.

**Câu hỏi của người bán:** bong bóng bên phải. **Câu trả lời:** bong bóng bên trái. Cuộn tự động xuống câu mới nhất.

## 4. Gọi API

`POST /api/seller/assistant`, cookie `tk_seller` như các endpoint người bán khác. Body:

```json
{
  "message": "Vì sao đơn DH-3P8XWA bị nghi?",
  "history": [
    { "role": "user", "text": "Hồ sơ nào cần xem trước?" },
    { "role": "assistant", "text": "Bạn nên xem 01KB2Y3J… trước: nhãn Nghi giả, điểm 35." }
  ]
}
```

- `history` lấy **10 lượt gần nhất** (một lượt là một câu hỏi hoặc một câu trả lời), theo thứ tự cũ tới mới, không gồm câu đang hỏi.
- Đưa vào `history`: câu hỏi của người bán và `answer_vi` của **mọi phản hồi 200**, kể cả hai câu cố định của server ("Trợ lý chưa trả lời kịp, bạn thử hỏi ngắn hơn.", "Hệ thống đã chạm giới hạn chi phí hôm nay…").
- **Không** đưa vào `history`: lỗi 429, 502, 503, và câu hỏi bị lỗi.
- `text` tối đa 2100 ký tự; nếu dài hơn thì cắt.

| Phản hồi | Web làm |
|---|---|
| 200 | Hiện câu trả lời (mục 3), cập nhật `messages_left_today` |
| 400 `validation_failed` | Không nên xảy ra nếu web kiểm độ dài. Hiện `message_vi`, giữ câu đã nhập |
| 401 | Như mọi trang người bán: về đăng nhập |
| 429 `rate_limited` | Hiện "Hôm nay bạn đã hỏi đủ 30 câu." (lấy `message_vi` của server), khóa ô nhập tới khi tải lại trang |
| 503 `daily_cap_reached` | Hiện `message_vi`, giữ câu đã nhập để gửi lại sau |
| 502 `ai_unavailable` | Hiện `message_vi` kèm nút "Thử lại", giữ câu đã nhập |
| Lỗi mạng / quá thời gian | "Không kết nối được, bạn thử lại.", giữ câu đã nhập |

Với 503, 502 và lỗi mạng, câu hỏi không bị tính vào giới hạn 30 câu: server đã trả lại chỗ.

## 5. Câu chữ mới

| Chỗ | Câu |
|---|---|
| Tiêu đề khung | Trợ lý |
| Dòng cố định | Trợ lý chỉ đọc dữ liệu, không quyết định thay bạn. |
| Nút mở trên điện thoại | Hỏi trợ lý |
| Ô nhập (placeholder) | Hỏi về các yêu cầu hoàn hàng của shop… |
| Đang chờ | Trợ lý đang xem dữ liệu… |
| Bước đã làm (thu gọn) | Đã xem {n} mục |
| Chip mã | Yêu cầu được dẫn |
| Nút tin soạn sẵn | Sao chép |
| Còn ít lượt | Còn {n} câu hỏi hôm nay. |
| Lỗi mạng | Không kết nối được, bạn thử lại. |
| Nút thử lại | Thử lại |

## 6. Mock (MSW)

Thêm handler cho `POST /api/seller/assistant`:
- Kiểm body theo schema `assistant_request`, như các handler hiện có. Trả lời theo schema `assistant_reply`.
- Trả lời dựa trên dữ liệu mock của shop đang đăng nhập:
  - lấy 1–3 yêu cầu thật trong store làm `cited_request_ids`;
  - `steps` mô tả việc "đã xem";
  - `drafts` lấy từ `reply_drafts` của kết luận có sẵn.

  Không cần hiểu câu hỏi: chọn câu trả lời theo vài từ khóa ("nghi", "soạn", "tuần") là đủ.
- Đếm `messages_left_today` từ 30, giảm mỗi lần 200.
- Kịch bản ở devpanel (hoặc `?scenario=`) để thử lỗi:
  - `assistant_slow`: trả sau 20 giây;
  - `assistant_429`, `assistant_502`, `assistant_503`.
- Ví dụ JSON có sẵn: `contracts/examples/valid/assistant_request*.json`, `assistant_reply*.json`.

## 7. Test

**Component (vitest, MSW):**
- gửi câu hỏi thì hiện `steps`, câu trả lời, link mã, thẻ tin soạn sẵn; bấm "Sao chép" thì chép đúng `text_vi`;
- `history` gửi đi đúng 10 lượt gần nhất, có câu cố định, không có lỗi;
- câu rỗng không gửi; quá 500 ký tự không gửi được;
- trong lúc chờ thì nút gửi bị khóa;
- 429, 502, 503, lỗi mạng hiện đúng chữ và giữ câu đã nhập (trừ 429);
- câu trả lời có chuỗi `<script>` hay thẻ HTML thì hiện như chữ, không chạy.

**E2e (Playwright, job `web-e2e` trong CI, với mock):** người bán đăng nhập, mở khung chat, hỏi một câu, bấm vào mã được dẫn và tới đúng trang kết luận.

**Phải sạch:** `typecheck`, `lint`, `test`, `build`, `check:bundle`.

## 8. Quy tắc phải giữ

- Khung chat **không có** nút gửi tin cho người mua, nút quyết định, hay nút đổi nhãn (quy tắc 11).
- Không lưu lịch sử chat vào `localStorage`/`sessionStorage`: câu trả lời có thể chứa lời khiếu nại của người mua.
- Không đưa câu hỏi hay câu trả lời vào URL (quy tắc 9).
- Chữ giao diện bằng tiếng Việt, mã bằng tiếng Anh (quy tắc 12).
- Không render HTML từ câu trả lời (mục 3).

## 9. Không đổi

Hộp yêu cầu, trang kết luận và mọi tab khác giữ nguyên, trừ chỗ dành cho khung chat.
