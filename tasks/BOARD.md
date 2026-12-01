# BOARD

Chỉ phiên điều phối sửa file này. Mã và tiêu chí nghiệm thu theo `docs/plan.md` mục 7; việc lớn được tách nhỏ (C2a, C2b...). Cách giao việc: `docs/09-agent-workflow.md`.

Trạng thái: `todo`, `doing`, `review`, `changes`, `merged`, `cut`.

| Mã | Việc | Làn | Giao cho | Trạng thái | Nhánh / PR | Phụ thuộc | Ghi chú |
|---|---|---|---|---|---|---|---|
| T00 | Chuyển repo sang thiết kế trong `docs/plan.md`; đơn có nhiều món; một yêu cầu nhiều món, chụp chung một phiên | Chung | điều phối (Opus) | merged | PR #3, #4 và #5 đã merge vào `main` | — |  |
| T02 | Hướng dẫn web (`docs/10`) và 8 thay đổi hợp đồng CR-1..CR-8: email, giá, đơn nhiều dòng được trùng sản phẩm, `item_id`, `buyer_email`, nhịp bổ sung P1 | Chung | điều phối (Opus) | merged | PR #6 và #7 đã merge vào `main` (`0371a8d`) | T00 | Nhánh tích hợp `feat/T02-integration` đã vào `main`. Từ 30/11 mọi thẻ vào `main` qua PR riêng |
| T03 | Hợp đồng: dòng đơn = sản phẩm × số lượng (1–99, không trùng sản phẩm); hoàn theo dòng, chụp 1 chiếc; sửa/xóa sản phẩm (28, 29) và đơn (30, 31); `has_requests`, `in_use`; lọc `order_code` ở 13 | Chung | sonnet-dev | merged | vào `main` qua PR #20 (`c9ddc96`) | — | 2 vòng review. Chốt sau lần chạy thử 30/11. UI ghi riêng ở `docs/11-ui-changes.md`, làm sau khi API xong |
| T00-ai | `services/ai/app/llm`: runner, `FakeLLMClient`, adapter Anthropic, smoke cho A1 | AI | sonnet-dev | merged | gộp vào `feat/T00-plan-architecture` | phần hợp đồng của T00 |  |
| T00-api | Khung `services/api`: router, lỗi, cấu hình, 9 bảng, handler mẫu + test `moto` | API | sonnet-dev | merged | gộp vào `feat/T00-plan-architecture` | phần hợp đồng của T00 |  |
| A1 | Chọn mô hình bằng số đo | AI | Thái | todo | — | C1a | Bản rút gọn ngày 30/11: smoke trên khoảng 5 ảnh, xác nhận model ID, ghi độ trễ và chi phí, chỉnh `COST_EST_*` nếu lệch |
| A2 | Phân loại mọi món một lần + bộ dựng thử thách 3–15 nhịp | AI | kiro | merged | vào `main` qua PR #4 (`3ce588c`) | hợp đồng nhiều món | Kiro: A2 + A4 dùng chung 71,30 credit (kể cả vòng sửa 1) |
| A3 | Kiểm tra từng nhịp (mã + prompt; đo 60 khung do người) | AI | kiro | merged | vào `main` qua PR #7 (`969c14d`) | A2 | Cần người đo: ≥90% trên 60 khung, trung vị < 3 giây. Việc nhỏ còn lại: thêm `types-jsonschema` cho `mypy tests` |
| A4 | Thẩm định từng món + công thức điểm | AI | kiro | merged | vào `main` qua PR #7 (`ab0b10d`, `9a81462`) | hợp đồng nhiều món |  |
| A5 | Entrypoint AgentCore, chạy được trong Lambda (deploy do người) | Hạ tầng | kiro | merged | vào `main` qua PR #9 (`4017900`) | A3, A4, C1b | Review vòng 2: APPROVE. Điều phối chốt: không thêm `kms:Decrypt` (C1a dùng `aws/ssm`); `botocore`, `boto3`, `urllib3` luôn ở WARNING; `MEDIA_BUCKET` chỉ bắt buộc khi `LLM_PROVIDER=anthropic` |
| A6 | Script đánh giá 4 lớp (chụp bộ kiểm thử: cả nhóm) | AI | kiro (script) | merged | vào `main` qua PR #8 (`fe98953`) | A4 | Script chạy tay nên review bằng `reviewer` model sonnet. Review vòng 2: APPROVE. Điều phối chốt mã thoát 0 khi mọi lớp đạt, 1 khi có lớp chưa đạt, 2 khi lỗi chạy. Còn mở: cách xuất `AssessInput` từ bản deploy (chốt sau C3b) |
| A6b1 | Workflow deploy nhận trần chi phí và giới hạn tần suất (4 input); `eval/data/` vào `.gitignore` | Hạ tầng | kiro | merged | vào `main` qua PR #23 | — | Review vòng 1: APPROVE. CI lần đầu đỏ vì câu `RATE_*` chèn vào dòng biến chung của `infra.md`; điều phối tách dòng (`d767ac1`). Ngày đo deploy với 3 / 4 / 100 / 100; **trước 04/12 deploy lại với 0.9 / 1.2 / 20 / 40** |
| A6b2 | Workflow `export-eval`, chi phí theo yêu cầu, tỷ lệ đúng theo template | AI, API | sonnet-dev | merged | vào `main` qua PR #26 (`38f3154`) | — | Review vòng 1: APPROVE; CI xanh cả 6 job. Xuất trong vòng 1 ngày sau khi chụp (TTL của `capture_sessions`). Chi phí theo yêu cầu chỉ có với yêu cầu tạo sau lần deploy này. Việc sau: tên riêng `pipeline._UnitError` và `media._client` dùng từ ngoài module; file tải dở khi lỗi giữa chừng; `TransactionConflict` hiếm khi cộng chi phí |
| A7a1 | Hợp đồng nhịp bổ sung (P1): chế độ AI `extra_beat`, trạng thái phiên và yêu cầu, hạn 10 phút, `docs/10` mục 5.5 và 5.6 | Chung | sonnet-dev | merged | vào `main` qua PR #27 (`4eb3d9d`) | T04, A6b2 | Thứ tự 3. Thiết kế đã duyệt: `tasks/P1-design.md`. Mọi trường mới không bắt buộc, không sửa `apps/web`. Review vòng 1: CHANGES (hằng số `EXTRA_BEAT_WINDOW_S`, xếp hạng `awaiting_extra` theo nhãn, thẩm định lại lỗi, mở lại khi `awaiting_extra`, câu chữ web). Vòng 2 chỉ sửa tài liệu, điều phối kiểm: đạt. CI xanh cả 6 job |
| A7a2 | AI: chọn tín hiệu yếu nhất, 4 mẫu `extra`, kiểm nhịp và thẩm định lại có nhịp bổ sung | AI | kiro | merged | vào `main` qua PR #28 (`5e360e0`) | A7a1 | Song song với A7a3, A7a4. Review vòng 1: APPROVE; điều phối cho sửa thêm trước khi merge: mẫu `extra_same_object` kiểm cả món và chỗ hỏng, câu của `extra_reference_view`, hai test yếu. Vòng 2 điều phối kiểm: đạt. CI xanh cả 6 job. Việc sau: `ai.md` chưa ghi `check-beat-v2`, `assess-v4`; ví dụ `extra_beat_result.ok` còn `catalog-2026-11-30` |
| A7a3 | API: pipeline sinh nhịp bổ sung, phiên chụp, hạn 10 phút, quyết định hủy nhịp, cờ `EXTRA_BEAT_ENABLED` (mặc định tắt) | API, Hạ tầng | kiro | doing | `feat/A7a3-kiro` | A7a1 | Song song với A7a2, A7a4 |
| A7a4 | Web: trang chờ và `/done` mời chụp thêm, console người bán khi `awaiting_extra` | Web | kiro | todo | thẻ `tasks/A7a4.md` | A7a1 | Báo Thái trước khi giao (dừng sửa `apps/web`). Khi A7a2–A7a4 đều merge, điều phối đổi mặc định `EXTRA_BEAT_ENABLED` sang bật bằng một PR nhỏ |
| A7b | Trợ lý hỏi đáp (gộp vào B6a) | AI | — | todo | — | A7a | Thứ tự 4, làm cùng B6a. Thiết kế đã duyệt: `tasks/P1-design.md` |
| A8 | Số liệu và 3 slide kỹ thuật | — | Thái | todo | — | A6 |  |
| B1 | Thử camera trên máy thật | Web | thành viên B | merged | — | link HTTPS | Xong 30/11: Thái và bạn làm web thử camera trên điện thoại thật qua link CloudFront |
| B2 | Trang người mua: tra mã đơn, chọn nhiều món, form, phiên chụp nhiều nhịp | Web | thành viên B | merged | vào `main` qua PR #19 (`d920322`) | T02 | Bạn B tự merge lúc 18:23 ngày 30/11, CI xanh; chưa qua `reviewer`. Bật lên link thật ở lần deploy kế tiếp (C1c tự build web) |
| B3 | Tài khoản, sản phẩm, đơn, link shop | Web | thành viên B | merged | vào `main` qua PR #19 (`d920322`) | T02 | Bạn B tự merge lúc 18:23 ngày 30/11, CI xanh; chưa qua `reviewer`. Bật lên link thật ở lần deploy kế tiếp (C1c tự build web) |
| B4 | Hộp "Yêu cầu hoàn hàng" + trang kết luận | Web | thành viên B | merged | vào `main` qua PR #19 (`d920322`) | T02, C3a | Bạn B tự merge lúc 18:23 ngày 30/11, CI xanh; chưa qua `reviewer`. Bật lên link thật ở lần deploy kế tiếp (C1c tự build web) |
| B5 | Chặn đường tắt: nhãn camera, chuyển phiên bằng QR | Web | thành viên B | merged | vào `main` qua PR #19 (`d920322`) | B2, C2d | Bạn B tự merge lúc 18:23 ngày 30/11, CI xanh; chưa qua `reviewer`. Bật lên link thật ở lần deploy kế tiếp (C1c tự build web) |
| B6a | Khung chat trợ lý (P1), gộp A7b | Web, AI, API | — | todo | — | A7a | Thứ tự 4. Thiết kế đã duyệt: `tasks/P1-design.md` |
| B6b | WebMCP (P2) | Web | — | todo | — | B6a | Thứ tự 5 |
| B7 | Video 3 phút | — | thành viên B | todo | — | P0 xong |  |
| C1a | Tài khoản AWS, Budgets, IAM user deploy, Anthropic Console, khóa trong SSM | Hạ tầng | Thái | merged | — | — | Xong 30/11. Deploy lần 1 và 2 bằng workflow `deploy` (`ap-southeast-2`). Đã kiểm trên link thật: health `ok`; đăng ký tạo được shop; tra mã sai trên Wi-Fi bị khóa đúng ở lần 6, qua 4G vẫn tra được, tức `CloudFront-Viewer-Address` tới được Lambda |
| C1b | Hạ tầng dạng mã: S3 + CloudFront, API Gateway + Lambda, DynamoDB | Hạ tầng | kiro | merged | vào `main` qua PR #4 | T00 | Kiro: 9,14 credit (2 vòng review) |
| C1c | Workflow deploy build `apps/web`, đồng bộ lên web bucket, xóa cache CloudFront | Hạ tầng | kiro | merged | vào `main` qua PR #11 (`63e78ca`) | C1b | 3 vòng review. Vòng 2 trượt vì Kiro thêm BOM và làm hỏng dấu tiếng Việt. Máy của Thái không cần khóa AWS |
| C1d | Chuyển sang `ap-southeast-2`; workflow dùng access key trong secret thay cho OIDC | Hạ tầng | sonnet-dev | merged | vào `main` qua PR #14 (`51b64c2`) | — | 3 vòng review (vòng 1 và 2 trượt vì policy IAM thiếu quyền). Policy ở `infra/iam/deploy-user-policy.json`, dùng wildcard theo dịch vụ, giới hạn theo ARN của stack. Giao `sonnet-dev` vì thẻ sửa nhiều tài liệu tiếng Việt. Khi gộp C2c sau C1d: đổi chuỗi region trong `tests/capture` |
| C2a | Bảng DynamoDB, đăng ký và đăng nhập, cookie phiên | API | sonnet-dev | merged | vào `main` qua PR #7 (`3b5f9a6`) | T00 | C5 phải ghi `email` vào `accounts` (dùng `accounts.create_seller`) |
| C2b | Sản phẩm, đơn, link shop, tra mã đơn + khóa tạm theo IP | API | kiro | merged | vào `main` qua PR #10 (`3dd50df`) | C2a | Review vòng 2: APPROVE. Giới hạn 500 đơn của (12) đã ghi vào `api.md` trong cùng PR |
| C2c | Gửi yêu cầu nhiều món, phiên chụp 3–15 nhịp (20, 21, 24–26), `AiClient` fake và lambda, gọi `PipelineFunction` | API | kiro | merged | vào `main` qua PR #15 (`7a44255`) | C2b | 3 vòng review (vòng 3 là ngoại lệ: điểm chặn đến từ `data.md` bổ sung sau lúc Kiro gộp main). Phiên Kiro đầu bị ngắt (server shut down). Khi gộp, điều phối đổi 4 chuỗi region trong `tests/capture` sang `ap-southeast-2` |
| C2d | Chuyển thiết bị (22, 23) và `session_moved` | API | kiro | merged | vào `main` qua PR #18 (`11f2df0`) | C2c | 2 vòng review. Vòng 1 trượt vì `session_moved` che mất `session_expired` của yêu cầu đã mở lại. Khi gộp, điều phối gỡ xung đột `routes/__init__.py` và `errors.py` với C4 |
| C2e | Sản phẩm và đơn: số lượng, sửa, xóa (28–31); tra mã đơn có số lượng | API | kiro | merged | gộp vào `feat/T03-integration` (`9c93d49`) | T03 | 2 vòng review. Vòng 1 trượt vì thứ tự lỗi 404/409/400, `line_value_vnd` chưa ghi vào hàng, fixture `rate_limit`. Việc sau: PATCH/PUT đọc hai lần (route và hàm cập nhật) |
| C2f | Gửi yêu cầu theo sản phẩm có số lượng; `item_label` = tên; đặt `has_requests` | API | kiro | merged | gộp vào `feat/T03-integration` (`d95cdfd`) | T03, C2e | Review vòng 1: APPROVE. Việc sau: chép `line_value_vnd` từ dòng đơn thay vì tính lại |
| C3a | Hộp yêu cầu, trang kết luận, quyết định, mở lại (13–16) | API | kiro | merged | vào `main` qua PR #12 (`cb73fd0`) | C2b | Đợt 2. Review vòng 2: APPROVE (976 test). Điều phối chốt: khung hình trong `requests.capture` lưu dạng `{frame_index, s3_key}` |
| C3b | `PipelineFunction`, `AiClient` agentcore, test đi hết luồng | API | kiro | merged | vào `main` qua PR #17 (`4cd96b2`) | C2c, C3a | 2 vòng review. Vòng 1 trượt vì `assess` bị cắt ở 25 giây; pipeline giờ dùng client riêng 150 giây. Khi gộp, điều phối gỡ xung đột `config.py` với C4. Cần người đo: trung vị từ khung cuối tới kết luận ≤ 12 giây trên 20 phiên 1 món |
| C3c | Hộp yêu cầu: `quantity`, `line_value_vnd`, lọc `order_code` | API | kiro | merged | gộp vào `feat/T03-integration` (`a8fe047`) | T03, C2e | Review vòng 1: APPROVE (reviewer sonnet). Cảnh báo chữ Việt hỏng trong review là báo nhầm (đã kiểm từng byte). Sau khi gộp, điều phối gỡ các `xfail` chờ C3c (`59a7762`): API 1422 test, AI 1158, web 169 đều xanh |
| C4 | Giới hạn tần suất, xóa khung hình (17, 27), chụp tiếp khi chạm trần cứng | API | kiro | merged | vào `main` qua PR #16 (`65a2e7e`) | C2c, C3a | Phiên Kiro đầu bị ngắt rồi hết giờ; phiên hai làm nốt. Review: mã đạt, điều phối sửa `data.md` (`frames_deleted`, ngoại lệ `rev`) và `api.md` (endpoint 20 có `rate_limited`). Việc sau: điều kiện khi ghi lại bản tóm tắt trong `cleanup`, `RATE_*` trong `.env.example`. Người kiểm: 8 × 1,2 USD nhỏ hơn số dư Anthropic |
| C5 | Tài khoản dùng thử (≥ 5), sản phẩm và đơn mẫu, yêu cầu mẫu, workflow nạp dữ liệu | Hạ tầng | kiro | merged | vào `main` qua PR #13 (`5da17ba`) | C2b | Đợt 2. Review vòng 2: APPROVE. Người còn làm: biến `TRIAL_PHONES`, secret `TRIAL_ACCOUNT_PASSWORD`, 3 ảnh trong `infra/seed/references/`, chạy workflow `seed`. Vòng 1: REQUEST_CHANGES (tiếng Việt trong yêu cầu mẫu bị thay bằng `?`, kết luận mẫu không khớp công thức, chưa chặn output rỗng của stack). Đã giao lại Kiro. Điều phối chốt theo quy tắc 9: log và summary chỉ in 3 số cuối của số điện thoại thử |
| C5b | Dữ liệu mẫu theo số lượng | Hạ tầng | kiro | merged | gộp vào `feat/T03-integration` | T03, C2e | Review vòng 1: APPROVE (reviewer sonnet). Test hộp yêu cầu của dữ liệu mẫu đang `xfail` chờ C3c; bỏ `xfail` khi gộp C3c |
| W03 | Web theo kịp hợp đồng T03: type, mock, test; chưa đổi giao diện | Web | sonnet-dev | merged | gộp vào `feat/T03-integration` (`106aee9`) | T03 | Review vòng 1: APPROVE (169 test web). Chưa chạy e2e (máy chưa có trình duyệt Playwright; CI không chạy e2e): phải chạy trước khi nhánh tích hợp vào `main`. Thẻ UI sau dọn `lib/items.ts`, `sellerLabels.ts`, `DemoPage.tsx`, README web, `docs/10-web-guide.md`, và `check:bundle` trên Windows |
| W04 | Giao diện theo `docs/11-ui-changes.md`, kèm job `web-e2e` (Playwright, Chromium) trong CI | Web | sonnet-dev | merged | vào `main` qua PR #21 (`b49b605`) | T03 | 2 vòng. Vòng 1: test e2e lọc thẻ theo chữ nên hết khớp sau khi bấm Sửa; tổng đơn dời xuống cuối thẻ. Job `web-e2e` xanh 11/11 (run 46554483862, artifact `e2e-screenshots`). Giới hạn: dòng nhắc "Chụp 1 chiếc" lấy số lượng từ router state, mất khi chuyển thiết bị (thẻ T04) |
| T04 | Số lượng trong view phiên chụp (`BeatView.item_quantities`, `BuyerSession.items`); hợp đồng, API, web một PR | Chung | sonnet-dev | merged | vào `main` qua PR #25 (`7e2ddbc`) | W04 | Review vòng 1: APPROVE; CI xanh cả 6 job kể cả `web-e2e`. Việc sau: `session_view` đọc hàng `requests` tới 3 lần mỗi lần gọi (21) |
| Q01 | Làm ổn định `test_n_concurrent_requests_from_one_ip_create_at_most_n` (C4) | API | kiro | merged | vào `main` qua PR #24 | — | Review vòng 1: APPROVE. Lỗi ở test: moto không nguyên tử khi nhiều luồng ghi có điều kiện; test khóa `update_item` và `transact_write_items`. 150/150 và 30/30 lần chạy liền đều qua |
| C6 | MCP tool (P1): `verify_claim`, `create_trial_order`, `get_verdict`, gói `services/mcp` | API | kiro → sonnet-dev | merged | vào `main` qua PR #22 | W04 | Thứ tự 2 (P1). 3 vòng review: Kiro trượt 2 lần (assert luôn đúng; assert nằm trong `pytest.raises`), `sonnet-dev` sửa vòng cuối, bật ruff `PT`. Job `mcp` xanh trên Linux. Người làm: chép `.kiro/settings/mcp.json.example` thành `mcp.json`, điền biến, gọi thử từ Kiro |
| C7 | README, hướng dẫn 1 trang, nộp bài | — | Thái | todo | — | P0 xong |  |
| C8 | Trực sản phẩm tới 11/12 | — | Thái | todo | — | C7 |  |
| S1 | Slide 10 trang | — | cả nhóm | todo | — | A8 |  |

## Phạm vi và thứ tự (Thái chốt lúc 05:10 ngày 01/12)

- **Không cắt tính năng nào.** Bỏ mọi mốc giờ và điều kiện cắt trước đây. Khi hết thời gian, Thái báo dừng; lúc đó bản trên `main` là bản nộp.
- **Thứ tự, từ cơ bản tới nâng cao:**
  0. **Từ 09:15 ngày 01/12:** A6b → Q01 và T04 → A7a → B6a gộp A7b → B6b. Thiết kế P1 ở `tasks/P1-design.md`.
  1. **W04 (xong):** thẻ UI theo `docs/11-ui-changes.md`, giao ngay sau khi T03 vào `main`, kèm job e2e (Playwright, Chromium) trong CI. Thẻ chỉ xong khi job này xanh. Không cài Chromium trên máy của Thái. Trước khi giao, điều phối báo Thái để Thái nhắn bạn làm web dừng sửa `apps/web`.
  2. **P1:** A7a (nhịp bổ sung), B6a (khung chat trợ lý), C6 (MCP tool).
  3. **P2:** A7b (trợ lý hỏi đáp), B6b (WebMCP).
- **`main` lúc nào cũng deploy được:** mỗi thẻ vào `main` qua PR riêng, merge khi CI xanh.
- **Đăng ký tự do:** giữ, vì dùng chung một tài khoản thử thì một người gõ sai mật khẩu 5 lần là khóa mọi giám khảo. Các tài khoản thử riêng của C5 vẫn nạp bằng workflow `seed`.
- **Hàm AI:** chạy trong Lambda (`ai_runtime=lambda`). AgentCore chưa xếp vào thứ tự.
- **Dữ liệu cũ:** hàng cũ thiếu `quantity` được đọc là 1, nên không lỗi. Sau deploy T03, Thái chạy lại workflow `seed`.

## Phân việc (từ 10:30 ngày 30/11)

- **Kiro là worker chính cho mọi thẻ.** Lệnh: `bash scripts/dispatch.sh kiro <MÃ>`. Kiro trượt review 2 lần ở thẻ nào thì thẻ đó chuyển cho `sonnet-dev`.
- **Opus** chỉ điều phối và review. `reviewer` chạy model sonnet cho script chạy tay (A6), Opus cho mọi thẻ khác.
- **Merge:** thẻ qua review thì mở PR riêng vào `main`, merge khi CI xanh.
- Tối đa 3 việc chạy cùng lúc trên máy.
- **Đợt 1:** review C2b, A5, A6, cùng các vòng sửa; C1c. **Đợt 2:** C2c, C3a, C5. **Đợt 3:** C3b, C4, C2d.
- **Tách làn API:** mỗi thẻ có file riêng, ghi trong mục "Được sửa" của thẻ. File dùng chung (`routes/__init__.py`, `errors.py`, `config.py`) chỉ được thêm vào; điều phối gỡ xung đột khi gộp.
- **Deploy:** bằng workflow `deploy` trên GitHub Actions từ `main`, `ai_runtime=lambda`, `deploy_web` bật. Thái chạy sau mỗi lần điều phối báo đã merge. Không build trên máy cá nhân.
- **Credit Kiro:** sau mỗi đợt, Thái đọc số credit rồi ghi vào đây. Còn dưới 450 thì báo trước khi giao đợt 2; còn dưới 200 thì dừng giao thêm cho Kiro.
  - Đã dùng tới 18:55 ngày 29/11: C1b 9,14; A2 + A4 (kể cả vòng sửa 1) 71,30. Tổng 80,44/1.000.
  - 10:55 ngày 30/11, trước đợt 2: đã dùng 161,61/1.000, còn 838,39 (gồm A3 2 lần, A4 theo T02, C2b 2 lần, A5 2 lần, A6 2 lần, C1c 2 lần).
  - 02:40 ngày 01/12, trước T03: đã dùng 332,89/1.500 (được nạp thêm 500), còn 1.167,11 (gồm đợt 2, đợt 3 và các vòng sửa, kể cả 2 lần Kiro sập ở C2c, C4).
