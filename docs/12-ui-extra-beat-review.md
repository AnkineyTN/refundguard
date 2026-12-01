# 12 — Kết quả kiểm thử giao diện nhịp bổ sung (PR #30)

Tài liệu gửi bạn làm web. Ngày 01/12/2026. Kiểm `main` tại `2c6289f`, khi đó `apps/web` giống hệt merge commit `5ff066d` của PR #30. Đối chiếu với `docs/12-ui-extra-beat.md`.

**Kết luận:** phần lớn làm đúng đặc tả. Còn **1 lỗi cần sửa**: trang chờ gặp lỗi thì người mua thấy màn lỗi, đáng ra phải sang `/done` (mục 2). Thêm 4 việc nên sửa (mục 3).

## 1. Đã kiểm và đạt

### Thử tay trên bản chạy với mock

Thử trong trình duyệt, kịch bản `?scenario=extra_beat`, giao diện điện thoại cho phía người mua:

1. Người mua gửi yêu cầu cho đơn `DH-3P8XWA`, đi hết 3 nhịp ban đầu. Phiên chuyển `assessing`, rồi `extra_pending` với hạn 10 phút.
2. Mở lại `/capture` trên điện thoại: màn "Cần chụp thêm 1 nhịp cho Áo thun cotton xanh", đồng hồ "Còn lại để chụp thêm" đếm đúng, nút "Chụp thêm".
3. Người bán mở yêu cầu:
   - hộp yêu cầu hiện "Cần thêm bằng chứng · 55" và "Chờ chụp bổ sung";
   - trang kết luận có dải "Đang chờ người mua chụp thêm · còn lại 09:15";
   - thẻ món có dòng "Đã mời chụp thêm để làm rõ: Vết hỏng nhất quán · Đang chờ";
   - có dòng nhắc "Quyết định bây giờ sẽ hủy nhịp chụp thêm" và nút quyết định vẫn bật;
   - dòng thời gian có "Nhịp 4 · Chụp thêm";
   - nhật ký có "mời người mua chụp thêm 1 nhịp".
4. Người bán gửi "Yêu cầu thêm bằng chứng" khi đang chờ: trạng thái thành "Đã có kết luận", nhịp bổ sung thành "Đã hủy vì bạn đã quyết định".
5. Sau đó người mua mở `/capture`: (24) trả `409 session_complete`, trang sang `/done` và không báo lỗi.

Chưa thử bằng camera thật: các nhịp ban đầu được gửi qua API giả, không mở webcam.

### Đọc mã

`typecheck`, `lint`, `test` (232/232), `build`, `check:bundle` đều sạch. Các phần sau khớp đặc tả:

- **Chu kỳ gọi:**
  - trang chờ gọi mỗi 2 giây, tối đa 90 giây;
  - `/done` gọi mỗi 5 giây và dừng đúng điều kiện;
  - người bán gọi lại mỗi 2 giây khi `assessing`, 5 giây khi `awaiting_extra`.
- **Đồng hồ:** phía người mua đếm theo `server_now`.
- **Lỗi 409:**
  - `409 session_complete` sang `/done` không báo lỗi;
  - `409 invalid_state` hiện đúng câu và giữ ghi chú;
  - nhóm (c) không gọi (21).
- **Không lộ thông tin cho người mua:** không thấy điểm, nhãn, tín hiệu, `target_signal`.
- **Response kiểu cũ:** server cũ chưa gửi trường mới thì trang vẫn hiện đúng.
- **Camera:** tắt sau nhịp cuối, mở lại trong cú bấm "Chụp thêm" (hợp với iOS), dừng khi rời trang.
- **Mock:** đi đúng các bước của hợp đồng; `catalog.ts` khớp kho mẫu nhịp mới.
- **Quy tắc 8, 9, 12:** đều giữ.
- **E2e:** `extra-beat.spec.ts` có assert thật, không assert luôn đúng.

## 2. Lỗi cần sửa

**Trang chờ gặp lỗi (21) thì hiện màn lỗi, không sang `/done`.**

- **Chỗ:** `apps/web/src/features/buyer/CapturePage.tsx` (khoảng dòng 245–260) và `AssessmentWait.tsx` (khoảng dòng 86–88).
- **Vì sao:** `CaptureScreen` kiểm `session.isError` **trước** khi render `AssessmentWait`. Khi (21) lỗi, trang cha chuyển sang nhánh báo lỗi và gỡ `AssessmentWait`, nên `useEffect(() => { if (session.isError) onGiveUp() })` trong `AssessmentWait` không bao giờ chạy.
- **Tái hiện** (test theo khung của `ExtraBeat.test.tsx`):
  1. gọi `firstBeatsDone({ settled: false })`;
  2. render `/capture`, chờ "Đang thẩm định, vui lòng chờ…";
  3. cho (21) trả `410 session_expired`.

  Kết quả: trang hiện "Phiên chụp đã hết hạn (30 phút). Liên hệ shop…" thay vì `/done`. Nếu (21) trả `500` thì trang hiện "Lỗi. Về trang chủ" và đứng yên, vì `retry: false`.
- **Ảnh hưởng:**
  - **Cả khi tắt nhịp bổ sung:** trước PR, `next: done` sang thẳng `/done`. Nay trang chờ (21) trả lời trước, nên chỉ một lần mạng chập ngay sau nhịp cuối là người mua đã gửi xong vẫn thấy màn lỗi.
  - **Đồng hồ ở `ExtraIntro` về 0** thì gọi lại (21). Nếu hạn mời trùng hạn phiên (hạn mời bị cắt theo hạn 30 phút), lần gọi đó nhận `410`, và người mua thấy "Phiên chụp đã hết hạn…" dù yêu cầu đã gửi.
- **Cách sửa:** trong `CaptureScreen`, khi các nhịp ban đầu đã xong (đang ở trạng thái chờ, hoặc lần đọc trước là `assessing`/`extra_pending`) mà `session.isError`, thì `<Navigate to="/done" replace state={doneState} />` (hoặc gọi `toDone`) thay cho nhánh báo lỗi.
- **Test cần thêm** (tích hợp trên `CapturePage`, không render `AssessmentWait` đứng riêng):
  - trang chờ gặp `410` → `/done`;
  - trang chờ gặp `500` → `/done`;
  - màn `extra_pending` gặp `410` khi đồng hồ về 0 → `/done`.

## 3. Nên sửa

1. **Khóa nút gửi khi `assessing`.** Sau `409 invalid_state`, trang gọi lại (14) và nhận `assessing`. Khi đó `DecisionPanel` ẩn, nhưng nút "Gửi quyết định cho N món" ở thanh dưới vẫn bật, bấm lại chỉ nhận 409. Nên khóa nút khi `d.status === "assessing"` (`VerdictPage.tsx`, thanh quyết định). Ghi chú hiện đã được giữ đúng.
2. **Hai test chưa kiểm đúng nhánh mới:**
   - `ExtraBeat.test.tsx`, test "gives up at once on 410": render `AssessmentWait` đứng riêng, nên đạt dù trang thật hỏng. Thay bằng các test tích hợp ở mục 2.
   - `ExtraBeat.test.tsx`, test "P1 off": mở `/capture` khi phiên đã `complete` sẵn, nên không đi qua nhánh mới (nhịp cuối → `RESET` → chờ → (21) `complete` → `/done`). Thêm một test: kịch bản `all_pass`, chụp tới nhịp cuối, bấm "Hoàn tất", phải tới `/done`.
3. **Test chu kỳ 5 giây** (`VerdictExtraBeat.test.tsx`): hiện chỉ kiểm hàm thuần `detailRefetchMs`. Nên có một test đếm số lần gọi (14) bằng fake timers.
4. **Test chập chờn khi máy chậm:** trên máy chạy song song nặng, vài test (cả cũ lẫn mới, ví dụ `findByTestId("awaiting-extra-banner")`) trượt vì `findBy` chỉ chờ 1 giây. Nên tăng timeout mặc định của `findBy` trong setup test, hoặc đặt `maxWorkers` cho vitest.

## 4. Chấp nhận, không cần sửa

- **Icon nhỏ (lucide) cho cả 4 vai**, gồm 3 vai ban đầu. Khác ý "không đổi các nhịp ban đầu" của `docs/12` mục 9, nhưng vô hại và làm giao diện đồng bộ. Chấp nhận.
- **Đồng hồ dùng giờ máy khi thiếu `server_now`**: chỉ là đường dự phòng, vì server luôn gửi `server_now` khi `extra_pending`. Chấp nhận.
- **Trên máy tính**, khi phiên đang `assessing`, mở `/capture` hiện mã QR chuyển sang điện thoại thay cho trang chờ. Người mua chụp trên điện thoại nên không ảnh hưởng luồng chính. Chấp nhận.
