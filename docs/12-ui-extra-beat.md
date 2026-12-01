# 12 — Thay đổi giao diện cho nhịp bổ sung (P1)

Tài liệu cho bạn làm web. Ngày 01/12/2026. Tài liệu này tập hợp mọi thay đổi `apps/web` cần làm cho nhịp bổ sung, đủ để làm ngay mà không phải đọc hết hợp đồng.

**Nguồn:**
- Khi tài liệu này và hợp đồng lệch nhau, hợp đồng thắng: `docs/10-web-guide.md` mục 4.4, 5.5, 5.6; `docs/contracts/api.md` mục 5 (13–16) và "Luồng chụp (21–26)"; schema trong `contracts/`.
- Thẻ việc gốc: `tasks/A7a4.md`.

## 0. Tình trạng

| Phần | Trạng thái |
|---|---|
| Hợp đồng (schema, kiểu TS sinh ra, ví dụ) | Đã ở `main` (A7a1). Kiểu TS có sẵn trong `@refundguard/contracts/types` |
| AI chọn và kiểm nhịp bổ sung | Đã ở `main` (A7a2) |
| API | Đang review vòng cuối (A7a3), sắp vào `main` |
| Cờ `EXTRA_BEAT_ENABLED` | Mặc định **tắt**. Tắt thì server không bao giờ trả các trạng thái và trường mới dưới đây, web chạy như hiện nay |
| Web | Việc của tài liệu này |

**Cách thử:**
- Trước khi API vào `main`: dùng mock MSW (mục 6).
- Sau khi API vào `main`: deploy với input `extra_beat_enabled = true` của workflow `deploy`.
- Muốn có ca "Cần thêm bằng chứng" trên link thật: chụp thiếu rõ chỗ hỏng, hoặc chụp món khác lời khiếu nại.

## 1. Nhịp bổ sung là gì

Khi một món có kết luận "Cần thêm bằng chứng", server (code, không phải mô hình) sinh **một** nhịp chụp thêm cho món đó, nhắm vào điểm yếu nhất của kết luận. Mỗi món có tối đa 1 nhịp bổ sung.

**Thời hạn:**
- Người mua có **10 phút**, tính từ lúc có kết luận, để chụp. Hạn này không vượt quá hạn 30 phút của phiên chụp.
- Hạn do server tính. Web chỉ hiển thị đồng hồ, không tự quyết hết hạn.

**Người bán:**
- Thấy yêu cầu và kết luận ngay khi có, không phải đợi người mua chụp thêm.
- Vẫn quyết định được bất cứ lúc nào. Người bán quyết định thì nhịp bổ sung bị hủy.

**Kết thúc:**
- Người mua chụp xong thì server thẩm định lại riêng món đó.
- Hết hạn mà chưa chụp thì món giữ kết luận cũ.

**Trạng thái:**

| | Trước | Mới (P1) |
|---|---|---|
| Phiên chụp (`BuyerSession.status`) | `open` → `complete` | `open` → `assessing` → `extra_pending` → `complete`, hoặc `open` → `assessing` → `complete` |
| Yêu cầu (`RequestDetail.status`) | `capturing` → `assessing` → `ready` | `capturing` → `assessing` → `awaiting_extra` → `assessing` (thẩm định lại) → `ready`. Hoặc `awaiting_extra` → `ready` khi hết hạn hay người bán quyết định |

## 2. Người mua

### 2.1 Trang chờ thẩm định (mới)

Trang này hiện sau khi (26) trả `next: done` ở nhịp **ban đầu** cuối cùng. Có thể là một component riêng, hoặc một trạng thái của trang chụp.

- Chữ: "Đang thẩm định, vui lòng chờ…".
- Gọi (21) `GET /api/buyer/session` mỗi **2 giây**, tối đa **90 giây**.

| `status` nhận được | Web làm |
|---|---|
| `assessing` | Chờ tiếp |
| `extra_pending` | Hiện "Cần chụp thêm 1 nhịp cho {tên món}" kèm đồng hồ, rồi vào màn chụp nhịp bổ sung (mục 2.2) |
| `complete` hoặc `expired` | Sang `/done` |
| Hết 90 giây, hoặc nhận `410` | Sang `/done` |

- **{tên món}** lấy từ `extra_items[].item_label`, thêm " x{quantity}" khi `quantity` > 1. Nhiều món thì nối bằng dấu phẩy.
- Cờ đang tắt thì (21) trả `complete` ngay sau nhịp cuối, nên trang chờ sang `/done` gần như tức thì. Không cần web tự biết cờ.

### 2.2 Màn chụp nhịp bổ sung

Dùng lại **đúng** màn chụp hiện có (mục 5.4 của `docs/10`): mở camera sau, gọi (24) với `camera_ready`, đếm ngược theo `deadline_at` và `server_now`, tự lấy 3 khung, gọi (25), (26), và chụp lại khi `next: retry`.

- `BeatView.role` là `extra`. Cần **hình minh họa riêng** cho vai này, cùng kiểu với toàn cảnh, cận cảnh, đổi góc.
- `instruction_vi`, `item_labels`, `item_quantities` đọc như mọi nhịp. Mỗi nhịp bổ sung chỉ chụp một món.
- Thanh tiến độ: hiện "Chụp thêm i/k" thay cho "Nhịp i/B", với k là số món trong `extra_items` lúc bắt đầu.
- Đồng hồ hạn mời (tới `extra_expires_at`) có thể hiện nhỏ trên màn giới thiệu nhịp bổ sung. Đồng hồ 20 giây của nhịp vẫn như cũ.
- Nhiều món cần chụp thêm: server phát lần lượt, mỗi món một nhịp; web chỉ cần gọi (24) tiếp sau `next: next_beat`.
- (26) ở nhịp bổ sung cuối trả `next: done`: sang thẳng `/done`, không quay lại trang chờ.
- Nhận `409 session_complete` ở (24) hoặc (26): người bán vừa quyết định, hoặc hết hạn. Sang `/done` **không báo lỗi**.

### 2.3 Trang `/done`

Giữ nguyên câu "Đã gửi, người bán sẽ phản hồi qua email của bạn." và nút "Xóa ảnh của tôi ngay".

Phần thêm, **chỉ khi người mua tới từ phiên chụp**. Luồng chỉ có món nhóm (c) (`capture_required: false`) không có phiên, nên không gọi (21).

- Phiên còn `assessing` hoặc `extra_pending`: gọi (21) mỗi **5 giây**. Dừng khi:
  - phiên `complete` hoặc `expired`;
  - đã quá `capture_expires_at`;
  - nhận `410`.
- Khi `extra_pending`: hiện thẻ mời gồm:
  - "Người bán cần thêm 1 nhịp chụp cho {tên món}";
  - đồng hồ đếm ngược tới `extra_expires_at`;
  - nút **"Chụp thêm"**, đưa về `/capture` để chạy màn ở mục 2.2.
- Đồng hồ về 0, hoặc nhận `409 session_complete`: ẩn thẻ mời, giữ màn "Đã gửi".
- Lý do có phần này: thẩm định nhiều món có thể quá 90 giây, khi đó người mua đã rời trang chờ.

### 2.4 Đồng hồ theo giờ server

`BuyerSession` có `server_now`. Lấy độ lệch = `server_now` − giờ máy lúc nhận response, rồi đếm tới `extra_expires_at` theo giờ máy cộng độ lệch. Cách này giống đồng hồ nhịp ở mục 5.4 bước 4. Không dùng giờ máy làm mốc.

### 2.5 Người mua không bao giờ thấy

Người mua không thấy điểm, nhãn, tín hiệu, hay lý do mời chụp thêm. Màn hình chỉ có tên món và `instruction_vi`.

## 3. Người bán

### 3.1 Hộp yêu cầu (tab Yêu cầu hoàn hàng)

- Không đổi giao diện. Server đã xếp yêu cầu `awaiting_extra` theo nhãn của nó, như yêu cầu `ready`; web giữ nguyên thứ tự server trả.
- Cột trạng thái giữ chữ có sẵn "Chờ chụp bổ sung" (`REQUEST_STATUS_VI` trong `apps/web/src/lib/sellerLabels.ts`).
- Yêu cầu `awaiting_extra` có nhãn và điểm (của vòng đầu), nên hiện đủ như yêu cầu `ready`. Nó cũng có trong tab "Cần thêm bằng chứng".
- Sắp xếp phía web (`apps/web/src/lib/orderRisk.ts`) đã xếp theo nhãn trước trạng thái, nên không phải sửa. Chỉ sửa chú thích ở đầu file nếu muốn.

### 3.2 Trang kết luận (14)

**Khi `status` là `awaiting_extra`:**
- Dải thông báo ở đầu trang: "Đang chờ người mua chụp thêm", kèm thời gian còn lại tới `extra_deadline_at`.
  - Đồng hồ này đếm theo giờ máy, chỉ để hiển thị. Về 0 thì gọi lại (14) ngay, vì server đã đưa yêu cầu về trạng thái cuối.
- Kết luận, nhãn, điểm, tín hiệu, ảnh hiện **như yêu cầu `ready`**. Không hiện "Đang thẩm định…" như hiện nay. Hiện nay `DecisionPanel.tsx` và `VerdictPage.tsx` gộp `awaiting_extra` với `assessing`: cần tách ra.
- Nút quyết định **vẫn bật**, kèm dòng nhắc "Quyết định bây giờ sẽ hủy nhịp chụp thêm".
- Gọi lại (14) mỗi **5 giây** (hiện là 2 giây, trong `apps/web/src/queries/seller.ts`). `assessing` vẫn 2 giây.

**Khi `status` là `assessing`:** giữ "Đang thẩm định… trang tự cập nhật." Yêu cầu cũng quay lại `assessing` trong lúc thẩm định lại món đã chụp thêm, thường vài chục giây.

**Quyết định đụng lúc hết hạn:** (15) có thể trả `409 invalid_state`, vì yêu cầu vừa về `assessing` để thẩm định lại. Khi đó web:
- gọi lại (14);
- báo "Đang thẩm định lại, vui lòng quyết định sau";
- giữ nguyên ghi chú người bán đã nhập.

**Thẻ món** có `extra_beat` (khác null):
- Dòng "Đã mời chụp thêm để làm rõ: {tên tín hiệu}". Tên tín hiệu lấy từ `SIGNAL_VI[extra_beat.target_signal]`, ví dụ "Khớp lời khiếu nại".
- Trạng thái nhịp bổ sung:

  | `extra_beat.status` | Chữ |
  |---|---|
  | `pending` | Đang chờ |
  | `done` | Đã chụp |
  | `expired` | Hết hạn, người mua không chụp |
  | `cancelled` | Đã hủy vì bạn đã quyết định |

**Ảnh căn cứ:**
- Có thêm ảnh `extra` (`evidence_images[].slot`), tên hiển thị "Chụp thêm".
- Ảnh này có lưới 4 × 4 và được tô ô khi bấm tín hiệu, như các ảnh khác.
- Ảnh chỉ có sau khi món được thẩm định lại.

**Dòng thời gian nhịp** (`capture`): có thêm nhịp `role: extra`, đánh số tiếp sau các nhịp ban đầu, tên vai "Chụp thêm".

**Nhật ký:** có 3 hành động mới: `extra_beat_requested`, `extra_beat_expired`, `extra_beat_cancelled`. Server gửi sẵn câu tiếng Việt trong `detail_vi`, cứ hiện câu đó. Nếu web có bảng tên hành động riêng thì thêm:

| Hành động | Tên gợi ý |
|---|---|
| `extra_beat_requested` | Mời chụp thêm |
| `extra_beat_expired` | Hết hạn chụp thêm |
| `extra_beat_cancelled` | Hủy chụp thêm |

## 4. Các câu chữ mới

| Chỗ | Câu |
|---|---|
| Trang chờ | Đang thẩm định, vui lòng chờ… |
| Trang chờ, có nhịp bổ sung | Cần chụp thêm 1 nhịp cho {tên món} |
| Thanh tiến độ nhịp bổ sung | Chụp thêm i/k |
| Thẻ mời ở `/done` | Người bán cần thêm 1 nhịp chụp cho {tên món} |
| Nút ở `/done` | Chụp thêm |
| Dải ở trang kết luận | Đang chờ người mua chụp thêm |
| Nhắc cạnh nút quyết định | Quyết định bây giờ sẽ hủy nhịp chụp thêm |
| Lỗi 409 khi quyết định | Đang thẩm định lại, vui lòng quyết định sau |
| Thẻ món | Đã mời chụp thêm để làm rõ: {tên tín hiệu} |
| Trạng thái nhịp bổ sung | Đang chờ · Đã chụp · Hết hạn, người mua không chụp · Đã hủy vì bạn đã quyết định |
| Tên ảnh, tên vai | Chụp thêm |

## 5. Dữ liệu API mới

Mọi trường mới đều **không bắt buộc** trong schema: thiếu thì coi là null hoặc rỗng. Web không được vỡ khi server cũ (hoặc cờ tắt) không gửi.

| Chỗ | Trường | Kiểu | Ghi chú |
|---|---|---|---|
| `BuyerSession` (21, 23) | `status` | thêm `assessing`, `extra_pending` | |
| | `extra_expires_at` | chuỗi thời gian hoặc null | Hạn của lời mời |
| | `extra_items` | `[{item_label, quantity}]` | Các món còn chờ chụp thêm |
| | `server_now` | chuỗi thời gian | Giờ server lúc trả |
| `BeatView` (24) | `role` | thêm `extra` | |
| `RequestDetail` (14) | `status` | `awaiting_extra` (đã có trong enum) | |
| | `extra_deadline_at` | chuỗi thời gian hoặc null | |
| `RequestItemView` | `extra_beat` | `{status, target_signal, beat_index}` hoặc null | Chỉ người bán thấy |
| `evidence_images[].slot` | | thêm `extra` | |
| `capture[].role` | | thêm `extra` | |
| `LogEntry.action` | | thêm 3 giá trị ở mục 3.2 | |

Lỗi web cần xử lý:
- `409 session_complete` ở (24) hoặc (26): sang `/done` không báo lỗi;
- `409 invalid_state` ở (15): xem mục 3.2;
- `410` ở (21): dừng gọi.

Ví dụ JSON có sẵn:
- `contracts/examples/valid/buyer_session.extra-pending.json`;
- `contracts/examples/valid/request_detail.awaiting-extra.json`.

## 6. Mock (MSW)

- **Phiên:**
  - Phiên mock đi đúng các bước `open` → `assessing` → `extra_pending` → `complete`. Ví dụ: sau nhịp cuối thì `assessing` vài lần gọi rồi sang `extra_pending`.
  - Phát nhịp `role: extra`; chụp xong thì yêu cầu có kết luận mới.
  - Hết 10 phút thì `complete`.
- **Yêu cầu phía người bán:**
  - `awaiting_extra` có `extra_deadline_at` và `items[].extra_beat`.
  - Người bán quyết định thì món `pending` thành `cancelled` và phiên `complete`. Khi đó (24) và (26) của người mua trả `409 session_complete`.
- **Kho mẫu nhịp:** `apps/web/src/mocks/store/catalog.ts` đang chép kho cũ (`catalog-2026-11-30`, 4 mẫu). Chép lại theo `services/ai/app/challenge/catalog.json` ở `main` (8 mẫu, `catalog-2026-12-01`), để nhịp `extra` của mock có `instruction_vi` thật.
- **Devpanel:** thêm kịch bản "Cần thêm bằng chứng, mời chụp thêm".
- **Kiểm schema:** mock kiểm response theo schema như các handler hiện có.

## 7. Test

- **Component (vitest, MSW):**
  - trang chờ: `assessing` → `extra_pending` thì vào màn chụp nhịp `extra`; `complete` thì sang `/done`; hết 90 giây thì sang `/done`;
  - `/done`: thẻ mời hiện khi `extra_pending`, đồng hồ theo `server_now`, ẩn khi hết hạn; dừng gọi khi `complete`; không gọi (21) ở luồng nhóm (c);
  - trang kết luận `awaiting_extra`: dải thông báo, nút quyết định bật, dòng nhắc; quyết định xong thì trạng thái đổi; gọi lại mỗi 5 giây; `409 invalid_state` giữ ghi chú;
  - response kiểu cũ (thiếu mọi trường mới): trang vẫn hiện đúng.
- **E2e (Playwright, job `web-e2e` trong CI, chạy với mock):**
  - người mua đi hết nhịp ban đầu, được mời, chụp nhịp bổ sung, tới `/done`;
  - người bán mở yêu cầu `awaiting_extra` và quyết định.
- **Phải sạch:** `typecheck`, `lint`, `test`, `build`, `check:bundle`.

## 8. Quy tắc phải giữ

- Không có `<input type="file">` trong luồng người mua (quy tắc 8).
- Không đưa dữ liệu cá nhân vào URL (quy tắc 9).
- Chữ giao diện bằng tiếng Việt, mã bằng tiếng Anh (quy tắc 12).
- Người mua không thấy điểm, nhãn, tín hiệu (mục 2.5).
- Nhãn "Nghi giả" không bao giờ tự quyết; người bán luôn bấm.

## 9. Không đổi

- Mọi màn không liên quan tới nhịp bổ sung.
- Luồng khi cờ tắt.
- Các nhịp ban đầu.

## 10. Bản làm dở có thể tham khảo

Kiro đã làm dở việc này trước khi Thái dừng (21:10 ngày 01/12). Bản đó:
- nằm trong worktree `.claude/worktrees/kiro-A7a4` trên máy của Thái;
- chưa commit, chưa test xong, chưa review;
- có mock phiên mới, bản chép kho mẫu nhịp, trang chờ (`AssessmentWait.tsx`) và thẻ mời ở `/done`.

Chỉ dùng để tham khảo; không có nghĩa vụ dùng lại.
