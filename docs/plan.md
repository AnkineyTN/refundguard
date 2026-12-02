# Thật Không? – Đánh giá đề bài và kế hoạch xây dựng (MoMo Tech Contest 2026)

Nov 26, 2026 · @Phạm Văn Thái

## 0. Cập nhật 28/11: đổi luồng sản phẩm và nguồn ngân sách

**Hướng sửa hợp lý và giữ nguyên cơ chế lõi, nhưng thêm 5 hạng mục P0 (tài khoản, sản phẩm, đơn, tra mã đơn, phân loại khiếu nại) khi chỉ còn khoảng 5 ngày; mặc định phải bỏ P1 và P2 để kịp đóng băng lúc 12:00 ngày 02/12.** Bảng dưới ghi đánh giá từng thay đổi và phần điều chỉnh đã đưa vào các mục sau.

| Thay đổi | Đánh giá | Điều chỉnh đã đưa vào kế hoạch |
| --- | --- | --- |
| Link và mã QR cố định của shop; người mua tự gửi yêu cầu | Ổn. Sát cách bán hàng thật hơn và giám khảo tự dùng được | Mỗi món của một đơn chỉ tạo 1 yêu cầu, nên mỗi giám khảo cần một mã đơn mới: thêm nút “Tạo đơn dùng thử” (B3, C5) |
| Tra mã đơn trước khi gọi mô hình | Ổn, chặn được phí. Còn hở: mã đơn dễ đoán thì người lạ gửi hộ và khóa đơn của người mua thật | Khóa tạm sau 5 lần nhập sai mỗi IP trong 10 phút; người bán mở lại được yêu cầu; hệ thống gợi ý mã đơn có phần ngẫu nhiên (3.2.2, 3.12) |
| Đăng nhập bằng số điện thoại và mật khẩu, không OTP | Ổn cho cuộc thi. Số điện thoại không được xác minh và chưa có cách khôi phục mật khẩu | Băm mật khẩu, khóa tạm khi nhập sai; ghi rõ giới hạn này trên slide (3.8, 3.12) |
| AI phân loại khiếu nại thành 3 nhóm | Ổn. Hai chỗ phải định nghĩa thêm: nhóm (b) đảo nghĩa tín hiệu “khớp ảnh gốc”; nhóm (c) là đường né camera | Nhóm (b) có nhánh tính điểm riêng; nhóm (c) không có kết luận 3 mức, luôn hiện “Chưa xác thực bằng ảnh” (3.4.1, 3.6) |
| AI chọn nội dung thử thách, server chèn phần ngẫu nhiên | Ổn, đúng nguyên tắc chống đoán trước | Kho tối đa 10 mẫu nhịp; các mẫu thao tác mới (kéo căng, chụp mặt trong, chụp nhãn cỡ) chưa được đo nên A1 phải đo thêm |
| Hộp “Yêu cầu hoàn hàng” của người bán thay hàng đợi đội tra soát | Ổn về phạm vi, nhưng làm yếu yêu cầu “AI thay đổi cách đội ngũ fintech làm việc” | Đội tra soát chuyển sang lộ trình trên slide (mục 2, 3.2) |
| Hạ tầng chạy trên tài khoản AWS cá nhân có 100 USD credit | Ổn; BTC nêu việc dùng tài nguyên riêng không ảnh hưởng điểm. Phải kiểm tra gói tài khoản: [Free plan tự đóng](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html) khi hết credit hoặc sau 6 tháng, và chỉ mở một phần dịch vụ | C1 kiểm tra ngày hết hạn phải sau 11/12 và AgentCore có dùng được; không thì chạy agent trong Lambda |
| Mô hình gọi qua Anthropic API, 17 USD cho Haiku 5.5 và Sonnet 5.5 | Đủ. Giá bằng số đã dùng trong kế hoạch; 17 USD ứng với khoảng 690 yêu cầu đầy đủ, kế hoạch dùng 13,5 USD và để 3,5 USD dự phòng | Bỏ Opus 5.5 khỏi phép so mô hình; khóa API nằm trong SSM; trần 1,2 USD mỗi ngày sau hạn nộp (mục 5, C1, C4) |

Ba điểm còn phải nhóm tự chốt:

- Lịch ở mục 6 giả định tối 28/11 chưa có lát cắt đầu-cuối. Nếu đã có thì cổng P0 kéo sớm lại được.
- Đơn hàng cần thêm trường giá trị đơn (tùy chọn), vì nhịp mã viết tay chỉ bật cho đơn giá trị cao.
- Địa chỉ của người bán và người mua là dữ liệu cá nhân phải lưu và xóa đúng cam kết. Nếu sản phẩm không dùng tới thì nên bỏ khỏi form. **Chốt 29/11 (T00): bỏ trường địa chỉ ở cả form người bán và form người mua; đăng ký người bán thêm trường tên shop** (`docs/contracts/api.md`).

## 1. Kết luận

**Đề bài “Thật Không?” thỏa yêu cầu của BTC, nhưng phải sửa 6 điểm trước khi build.** Hạn nộp là 23:59:59 ngày Dec 3, 2026, tức còn khoảng 5,1 ngày tính từ tối 28/11.

- **Vì sao thỏa:** đề thuộc chủ đề Chống lừa đảo, AI là phần lõi, và giám khảo tự dùng được qua một đường link.
- **Sản phẩm sau khi sửa:** shop có một link và mã QR cố định; người mua tự mở, nhập mã đơn, viết lời khiếu nại rồi chụp món hàng theo 3 nhịp thử thách ngay trong trình duyệt; AI chọn nội dung thử thách, đối chiếu các khung hình và trả kết luận có căn cứ vào hộp yêu cầu của người bán.
- **Kỹ thuật:** web app → API serverless trên tài khoản AWS cá nhân → agent thẩm định trên AgentCore Runtime → Claude Haiku 5.5 và Claude Sonnet 5.5 gọi qua Anthropic API. Cùng bộ tool được mở cho agent khác qua MCP (P1).
- **Chi phí:** khoảng 0,025 USD mỗi yêu cầu. 17 USD trả trước cho Anthropic API đủ cho khoảng 690 yêu cầu; hạ tầng chạy bằng 100 USD credit của tài khoản AWS cá nhân. Vẫn cần trần chi phí tự động để sống đến 11/12.

### Sáu điểm phải sửa so với really.md

| # | Vấn đề trong really.md | Sửa thành |
| --- | --- | --- |
| 1 | Thử thách “đặt cạnh mã 4-7-2 trên màn hình”: người chỉ có một điện thoại không chụp được màn hình của chính nó | Chuỗi 3 nhịp bằng cử chỉ tay và đổi góc; mã viết tay trên giấy chỉ dùng khi cần tăng cường |
| 2 | Một ảnh tĩnh đạt thử thách vẫn bị “chụp thật rồi dùng AI thêm vết nứt” | Hệ thống tự lấy nhiều khung hình từ camera đang chạy, mỗi nhịp có hạn giờ; AI kiểm tra vết hỏng có nhất quán giữa các nhịp không |
| 3 | Chế độ “Kiểm tra ảnh sản phẩm” dựa vào máy dò ảnh AI, trái với luận điểm chính | Bỏ. Thay bằng “Ảnh thật đã xác thực”: người bán tự chụp qua cùng luồng thử thách, làm sau MVP |
| 4 | Không ghi các ca cốc vỡ, hoa héo xảy ra ở đâu, người đọc dễ hiểu là ở Việt Nam | Ghi rõ là ở Trung Quốc; với Việt Nam, trình bày là nguy cơ |
| 5 | Không nhắc tới người dùng MoMo | Người dùng chính: tiểu thương bán qua mạng xã hội, nhận tiền qua ví. Người dùng thứ hai: đội tra soát của ví hoặc sàn |
| 6 | Chỉ tiêu “bắt ít nhất 90% ảnh AI” hiển nhiên đạt nếu ảnh giả không đi qua thử thách | Bộ kiểm thử 4 lớp, báo cáo riêng từng lớp, có cả lớp tấn công thích ứng |

### Việc gỡ rủi ro phải xong trước 23:59 ngày 29/11

- [ ] Gọi được Claude Haiku 5.5 và Sonnet 5.5 kèm một ảnh qua Anthropic API bằng khóa của nhóm; đã nạp 17 USD và đặt hạn mức chi cho workspace.
- [ ] Xác nhận tài khoản AWS cá nhân: gói Free hay Paid, ngày hết hạn sau 11/12, số credit còn lại; bật cảnh báo AWS Budgets.
- [ ] Mở được camera trong trình duyệt trên iPhone và Android qua link HTTPS, kể cả khi bấm link từ Zalo, Messenger.
- [ ] Deploy được một agent mẫu bằng `agentcore deploy` trên tài khoản AWS cá nhân; không được thì chốt chạy agent trong Lambda.
- [ ] Mô hình đọc đúng ít nhất 90% cử chỉ thử thách trên 20 ảnh chụp thử.
- [x] Gửi email câu hỏi làm rõ cho BTC. Thể lệ chỉ nhận câu hỏi đến 23:59:59 ngày 27/11 (Điều 13).

Bốn câu nên hỏi BTC:

1. Hạn mức 20 USD có gồm phí gọi mô hình Bedrock không? Hết hạn mức thì tài khoản bị khóa hay đội được tự trả thêm?
2. Sau hạn nộp, thao tác vận hành không đổi mã nguồn, như khởi động lại dịch vụ, có bị tính là cập nhật sản phẩm không?
3. Tài khoản AWS được giữ đến ngày nào?
4. Giám khảo dùng thử trên thiết bị gì? Sản phẩm cần camera điện thoại thì có lưu ý gì?

## 2. Đề bài có thỏa yêu cầu của BTC không

**Đề đạt 9 trên 10 yêu cầu, trong đó 3 yêu cầu đạt có điều kiện; yêu cầu chưa đạt là gắn với người dùng MoMo.** Bảng dưới đối chiếu với [đề thi](https://techday.momo.vn/topic.html), [trang chủ cuộc thi](https://techday.momo.vn/) và [thể lệ](https://techday.momo.vn/assets/docs/the-le-cuoc-thi.pdf).

| Yêu cầu của BTC | Đánh giá | Căn cứ và việc phải làm |
| --- | --- | --- |
| Thuộc ít nhất 1 trong 3 chủ đề | Đạt | Chủ đề chính là Chống lừa đảo: người bán được cảnh báo trước khi hoàn tiền. Chủ đề phụ là Trợ lý AI: trợ lý thẩm định cho người bán và đội tra soát. Không nên nhận An ninh mạng, vì đề mô tả chủ đề này là phát hiện lỗ hổng, bất thường, xâm nhập. |
| Nêu rõ đối tượng người dùng | Đạt | Đã có 3 nhóm. Cần xếp thứ tự ưu tiên, xem mục 3.2. |
| Sản phẩm cụ thể, dùng trực tuyến, không chỉ là bản trình diễn | Đạt có điều kiện | Giám khảo phải tự gửi một yêu cầu mới, tự chụp và nhận kết luận thật. Vì mỗi món của một đơn chỉ tạo được 1 yêu cầu, tài khoản dùng thử có nút “Tạo đơn dùng thử” để lấy mã đơn mới. Bộ yêu cầu mẫu chỉ để làm đầy hộp yêu cầu. |
| Giám khảo tự dùng thử, không phụ thuộc máy của đội | Đạt có điều kiện | Camera trình duyệt cần HTTPS và quyền truy cập. Giám khảo thường mở bằng laptop, nên cần mã QR để chuyển sang điện thoại và tài khoản dùng thử. |
| AI là thành phần cốt lõi | Đạt | Bỏ AI thì chỉ còn một form chụp ảnh. Lưu ý: phần chống giả không được nằm hết ở mã ngẫu nhiên và hạn giờ; AI phải làm phần khó là đối chiếu nhiều khung hình và giải thích. |
| “Dùng được ngay hôm nay” | Đạt | Link và mã QR cố định của shop in lên gói hàng hoặc gửi qua Zalo, Messenger; chạy được mà không cần sàn hay ví tích hợp. |
| “AI thay đổi cách đội ngũ fintech làm việc” | Đạt có điều kiện | Bản mới bỏ màn hình riêng của đội tra soát, nên yêu cầu này yếu đi. Hộp “Yêu cầu hoàn hàng” phải cho thấy AI đã xếp ưu tiên, nêu căn cứ và soạn sẵn phản hồi; slide trình bày việc đội tra soát của ví, sàn dùng cùng hộp này trên nhiều shop như bước kế tiếp. |
| “Giải bài toán thật của người dùng MoMo” (trang chủ cuộc thi) | Chưa đạt | really.md không nhắc MoMo. Định vị lại theo mục 3.2. Không viết rằng MoMo đang phân xử hoàn tiền hàng hỏng, vì chưa có nguồn xác nhận. |
| Bài nộp: hướng dẫn 1 trang, mã nguồn + README, slide 10 trang, video 3 phút | Đạt | Làm được, xem mục 9. |
| Thể lệ về dữ liệu và tài sản có sẵn | Đạt | README phải ghi nguồn, phạm vi và căn cứ sử dụng dữ liệu (Điều 12.4), và liệt kê tài sản có sẵn (Điều 12.5, 28.1). Sau hạn nộp không được sửa mã, slide hay sản phẩm đang chạy (Điều 10.5, 31.4). |

### So với 3 tiêu chí chấm

BTC chấm theo 3 tiêu chí và không công bố trọng số (Điều 18).

| Tiêu chí | Hiện trạng | Cách nâng điểm |
| --- | --- | --- |
| Sáng tạo | Trung bình khá. “Chứng minh ảnh thật” đã có tiền lệ: [Truepic Vision](https://www.truepic.com/vision/insurance) gửi link để khách chụp trực tiếp cho hồ sơ bảo hiểm. | Nói rõ phần mới: thử thách cử chỉ cho đồ vật ngay trong trình duyệt, AI đọc lời khiếu nại để chọn nội dung thử thách còn server giữ phần ngẫu nhiên, AI thẩm định nhiều khung hình có giải thích, và mở cho agent khác qua MCP. |
| Chất lượng và mức độ hoàn thiện | Chưa có gì chạy. Rủi ro lớn nhất là camera trong trình duyệt và thời gian. | Có luồng đầu-cuối chạy online trước hết ngày 29/11; ngừng thêm tính năng từ 12:00 ngày 02/12. |
| Tiềm năng tác động | Tốt nếu dùng số liệu đã kiểm chứng. | Forter ước tính ảnh chỉnh bằng AI trong yêu cầu hoàn tiền tăng hơn 15% trên toàn cầu ([Thanh Niên dẫn Wired](https://thanhnien.vn/ro-chieu-tro-dung-ai-tao-hinh-anh-san-pham-loi-de-lua-dao-hoan-tien-185251221103839973.htm)). Bốn sàn lớn ở Việt Nam có 601.800 gian hàng hoạt động năm 2025 ([VnEconomy dẫn Metric](https://vneconomy.vn/thi-truong-thuong-mai-dien-tu-viet-nam-buoc-vao-giai-doan-sang-loc-manh-me.htm)). MoMo kết nối hơn 500.000 doanh nghiệp, tiểu thương ([MoMo](https://www.momo.vn/tin-tuc/thong-cao-bao-chi/momo-co-cu-an-ba-tai-better-choice-awards-2026-9073)). |

Các ca trong really.md xảy ra ở Trung Quốc: bài [Tuổi Trẻ](https://tuoitre.vn/chieu-tro-moi-dung-ai-bien-hang-tot-thanh-hang-hong-de-doi-hoan-tien-2025112917533394.htm) thuật lại theo SCMP. Mình chưa tìm thấy ca nào ở Việt Nam được báo chí xác nhận, nên trên slide hãy gọi đây là nguy cơ.

## 3. Định nghĩa lại bài toán

**“Thật Không?” không đoán ảnh có giả hay không; nó buộc bằng chứng phải được chụp trực tiếp theo thử thách ngẫu nhiên, rồi để AI thẩm định những gì kiểm chứng được.**

### 3.1 Tên, chủ đề, hình thức

- **Tên:** Thật Không? – trợ lý AI xác thực bằng chứng hình ảnh cho khiếu nại hoàn tiền.
- **Chủ đề:** Chống lừa đảo (chính), Trợ lý AI (phụ).
- **Hình thức:** web app chạy trên trình duyệt điện thoại và máy tính; kèm API và MCP tool để hệ thống khác gọi.

### 3.2 Người dùng

| Ưu tiên | Người dùng | Vấn đề | Dùng sản phẩm để |
| --- | --- | --- | --- |
| 1 | Tiểu thương bán qua Facebook, Zalo, TikTok, nhận tiền qua ví hoặc QR | Không có sàn đứng giữa phân xử; nhận ảnh hàng hỏng thì chỉ biết tin hoặc cãi | Đăng sản phẩm và đơn, in link/QR của shop, nhận yêu cầu đã xếp theo rủi ro kèm căn cứ và tin nhắn trả lời soạn sẵn |
| 2 | Nhân viên tra soát, chăm sóc khách hàng của ví hoặc sàn | Xem ảnh khiếu nại bằng mắt: chậm và thiếu nhất quán | Sau MVP: dùng cùng hộp yêu cầu trên nhiều shop |
| 3 | Người mua trung thực | Khiếu nại thật bị nghi ngờ, hoàn tiền chậm | Tự gửi yêu cầu qua link/QR của shop, không cần tài khoản; chụp một lần dưới 60 giây để được tin |

### 3.2.1 Luồng người bán (cần đăng nhập)

1. Đăng ký tài khoản: họ tên, số điện thoại, email, tên shop, mật khẩu. Đăng nhập bằng số điện thoại và mật khẩu; không làm OTP SMS. Email là thông tin liên hệ, không dùng để đăng nhập.
2. Tạo sản phẩm: tên sản phẩm, giá, 1–3 ảnh gốc.
3. Tạo đơn hàng đã bán: mã đơn và 1–10 dòng, mỗi dòng một sản phẩm khác nhau kèm số lượng và đơn giá (mặc định là giá sản phẩm, sửa được); giá đơn là tổng (đơn giá × số lượng) của các dòng; hoàn theo cả dòng. Sản phẩm và đơn là hai đối tượng riêng: một đơn có nhiều dòng, một sản phẩm bán ra nhiều đơn. Mã đơn là duy nhất trong một shop; hệ thống gợi ý sẵn mã có phần ngẫu nhiên.
4. Lấy một link và mã QR cố định của shop để in lên gói hàng hoặc đăng công khai.
5. Hộp “Yêu cầu hoàn hàng”: danh sách yêu cầu xếp theo điểm rủi ro, lọc được theo nhãn; yêu cầu nhóm (c) nằm ở tab “Chưa xác thực bằng ảnh”. Mở một yêu cầu thì thấy trang kết luận: nhãn, điểm, bảng 6 tín hiệu, khung hình có ô lưới, hành động đề xuất, tin nhắn soạn sẵn, nút quyết định và nút mở lại yêu cầu.

### 3.2.2 Luồng người mua (không cần đăng nhập)

1. Mở link hoặc quét mã QR của shop.
2. Nhập mã đơn. Hệ thống tra mã đơn trong dữ liệu của shop đó. Đúng thì hiện các dòng của đơn kèm ảnh và giá. Người mua chọn một hoặc nhiều dòng cần khiếu nại và viết lời khiếu nại cho từng dòng; thiếu hàng thì chọn đơn vị bị thiếu. Dòng đã có yêu cầu thì không chọn được; mọi dòng đều đã có yêu cầu thì báo “Đơn này đã gửi yêu cầu”. Sai thì báo lỗi và không gọi mô hình nào; quá 5 lần sai trong 10 phút từ một IP thì khóa tạm. Không hiện danh sách sản phẩm của shop.
3. Nhập họ tên, email; đồng ý điều khoản về dữ liệu và camera. Người mua không nhập số điện thoại. Mỗi món của đơn chỉ nằm trong 1 yêu cầu đang mở, tính từ lúc gửi form này; các món còn lại vẫn gửi được bằng cùng mã đơn ở lần sau. Phiên chụp dở được tiếp tục trong 30 phút.
4. AI phân loại mọi món trong một lần gọi, rồi server dựng thử thách (mục 3.4, 3.4.1). Mọi món đều nhóm (c) thì không mở camera. Trước khi mở camera, server ước tính chi phí của yêu cầu: ngân sách còn lại trong ngày không đủ thì thẩm định bằng Haiku; đã chạm trần cứng thì không nhận yêu cầu.
5. Chụp các nhịp: 1 món là 3 nhịp, nhiều món thì thêm nhịp (mục 3.4). AI kiểm tra từng nhịp rồi thẩm định riêng từng món; kết quả vào hộp yêu cầu của người bán. Người mua chỉ thấy “Đã gửi, người bán sẽ phản hồi”.
6. Nếu mở trên máy tính: người mua điền form trên máy tính, rồi quét mã QR để chuyển sang điện thoại chụp, giữ nguyên phiên. Mã QR mang token phiên dùng một lần, hạn 10 phút, không chứa thông tin cá nhân.

### 3.3 Problem statement

Công cụ sửa ảnh bằng AI tạo được ảnh hàng hỏng trong khoảng một phút. Người bán nhỏ không có cách kiểm chứng, nên hoặc hoàn tiền oan, hoặc từ chối cả khiếu nại thật. Máy dò ảnh AI chỉ cho xác suất, dễ bị qua mặt và không đưa ra căn cứ để quyết định.

Bài toán là tạo một quy trình để người mua chứng minh được bằng chứng là thật, người bán nhận kết luận có giải thích, và người trung thực không phải chịu thêm phiền phức.

### 3.4 Cơ chế cốt lõi: chụp nhiều nhịp theo thử thách

1. Người mua gửi xong form yêu cầu và đồng ý cho dùng camera. Chỉ khi camera đã chạy, server mới phát nhịp đầu tiên.
2. Mỗi nhịp là một chỉ dẫn ngẫu nhiên, có hạn 20 giây. Nhịp sau chỉ hiện khi nhịp trước xong.
3. Ứng dụng tự lấy 3 khung hình mỗi nhịp từ luồng camera. Người mua không chọn ảnh và không tải ảnh từ thư viện.
4. AI kiểm tra từng nhịp ngay khi khung hình về. Nhịp không đạt được chụp lại 1 lần.

**Số nhịp theo số món cần chụp.** Server chia các món nhóm (a) và (b) thành nhóm tối đa 4 món. Mỗi nhóm có 1 nhịp toàn cảnh, mỗi món có 1 nhịp cận cảnh, và cuối cùng có 1 nhịp đổi góc cho một món do server chọn ngẫu nhiên, chỉ lộ khi tới nhịp đó. Số nhịp = ⌈n/4⌉ + n + 1 với n món: 1 món là 3 nhịp, 4 món là 6 nhịp, 10 món là 14 nhịp. Mỗi nhịp vẫn hạn 20 giây và được chụp lại 1 lần.

| Nhịp | Chỉ dẫn mẫu | Phần ngẫu nhiên | AI kiểm tra |
| --- | --- | --- | --- |
| Toàn cảnh, mỗi nhóm tối đa 4 món | “Đặt bình và đĩa cạnh nhau, giơ 3 ngón tay bên trái các món” | Số ngón 1–5; bên trái hoặc phải | Đúng số ngón, đúng bên, thấy đủ các món của nhóm |
| Cận cảnh, mỗi món một nhịp | “Đưa máy lại gần bình, dùng ngón trỏ chỉ vào chỗ hỏng từ phía trên”; sai cỡ thì chụp nhãn cỡ | Hướng chỉ: trên, trái hoặc phải | Có ngón tay chỉ đúng hướng, thấy rõ chỗ hỏng hoặc nhãn cỡ |
| Đổi góc, nhịp cuối, cho một món | “Xoay đĩa sang phải để thấy mặt bên, vẫn giữ chỗ hỏng trong khung” | Món được chọn; xoay trái hoặc phải | Góc nhìn đã đổi, vẫn là vật đó, vết hỏng ở đúng chỗ |
| Tăng cường, cho đơn giá trị cao | “Viết số 472 lên giấy, đặt cạnh các món”, ở nhịp toàn cảnh đầu tiên | Mã 3 chữ số | Đọc đúng mã viết tay |

Với 1 món, phần ngẫu nhiên của 3 nhịp cho 60 tổ hợp (5 × 2 × 3 × 2), không phụ thuộc lời khiếu nại. Mỗi món thêm nhân thêm 3 (hướng chỉ), mỗi nhóm toàn cảnh thêm nhân thêm 10, và việc chọn món đổi góc nhân thêm số món. Thêm mã viết tay thì số tổ hợp nhân thêm 1.000.

Mô hình không bao giờ được hỏi “ảnh này có phải do AI tạo không”. [Tài liệu của Anthropic](https://platform.claude.com/docs/en/build-with-claude/vision) ghi rõ không nên dựa vào Claude để phát hiện ảnh giả. Mô hình chỉ trả lời câu kiểm chứng được: có mấy ngón tay, có cùng một vật không, vết nứt có ở cùng chỗ không.

### 3.4.1 Phân loại khiếu nại và chọn nội dung thử thách

**Một lần gọi Haiku 5.5 đọc lời khiếu nại của mọi món và xếp từng món vào 1 trong 3 nhóm; mọi thứ còn lại do server quyết định.**

| Nhóm | Ví dụ | Luồng | Người bán thấy |
| --- | --- | --- | --- |
| (a) Hỏng vật lý | Cốc mẻ, áo rách đường may | Vào thử thách: nhịp cận cảnh chỉ vào chỗ hỏng | Kết luận 3 mức cho món đó |
| (b) Sai mẫu, sai màu, sai kích cỡ | Giao áo đỏ thay áo xanh | Vào thử thách rồi so với ảnh gốc; sai kích cỡ thì nhịp cận cảnh chụp nhãn cỡ | Kết luận 3 mức cho món đó |
| (c) Thiếu hàng, giao chậm, lý do khác mà ảnh không chứng minh được | Thiếu 1 trong 2 món | Không chụp; mọi món đều nhóm (c) thì không mở camera | Nhãn “Chưa xác thực bằng ảnh” cho món đó, không có điểm |

- **AI chỉ cho biết nội dung cần chụp:** chỗ hỏng nằm ở đâu (hoặc món khác ảnh gốc ở điểm nào), và món sai cỡ thì phải chụp nhãn cỡ. Mẫu nhịp, số nhịp và thứ tự nhịp do server dựng từ kho mẫu cố định, tối đa 10 mẫu; mẫu nào chưa đạt 90% trong phép đo của việc A1 thì không vào kho.
- **Server chèn phần ngẫu nhiên:** số ngón tay, bên trái hoặc phải, hướng chỉ, món được chọn cho nhịp đổi góc, mã viết tay cho đơn giá trị cao; gắn hạn 20 giây cho mỗi nhịp và đủ số nhịp theo số món. Mô hình không quyết định phần ngẫu nhiên, số nhịp hay hạn giờ, vì nếu thử thách chỉ suy ra từ lời khiếu nại thì kẻ gian đoán trước được và dựng ảnh sẵn.
- **Cả nội dung lẫn phần ngẫu nhiên chỉ lộ sau khi camera đã chạy;** món của nhịp đổi góc chỉ lộ khi tới nhịp đó.
- **Lời khiếu nại là dữ liệu, không phải chỉ dẫn.** Đầu ra ép theo JSON Schema, chỉ gồm nhóm, loại sai mẫu, vị trí hỏng và cờ không khớp sản phẩm của từng món; mã kiểm tra lại. Đầu ra không hợp lệ thì mọi món được coi là hỏng vật lý và chụp đủ nhịp.
- **Thẩm định riêng từng món:** mỗi dòng nhóm (a) hoặc (b) có kết luận, điểm, tin nhắn soạn sẵn và quyết định riêng. (Từ T03 bỏ việc so khung cận cảnh giữa các đơn vị cùng sản phẩm, vì một đơn không còn hai dòng cùng sản phẩm.) Nhãn của cả yêu cầu là nhãn tệ nhất trong các món, dùng để xếp hộp yêu cầu.
- **Ước tính chi phí trước khi mở camera:** ngân sách còn lại trong ngày không đủ cho Sonnet thì mọi món của yêu cầu được thẩm định bằng Haiku; đã chạm trần cứng thì không nhận yêu cầu mới.
- **Cờ không khớp sản phẩm** (than “màn hình nứt” cho đơn là áo) hiện cho người bán, không chặn người mua.
- **Nhóm (c) là đường né camera:** kẻ gian chỉ cần viết “thiếu hàng”. Vì vậy nhóm này không bao giờ mang nhãn “Đáng tin”; sản phẩm chỉ chuyển tiếp và nói rõ là chưa xác thực.
- **Nhóm (b) đảo nghĩa tín hiệu “khớp ảnh gốc”:** món trong khung hình khác ảnh gốc ở đúng điểm người mua nêu thì ủng hộ khiếu nại; giống hệt ảnh gốc thì bác khiếu nại. Màu sắc lệch do ánh sáng nên tín hiệu này dễ ra “chưa rõ”.

### 3.5 Mục tiêu đo được

| Mục tiêu | Chỉ số | Ngưỡng | Đo bằng |
| --- | --- | --- | --- |
| Không làm khó người trung thực | Tỷ lệ khiếu nại thật bị gắn “Nghi giả” | Không quá 10% | Lớp A của bộ kiểm thử |
| Chặn ảnh dựng sẵn | Tỷ lệ không được “Đáng tin” | Ít nhất 95% | Lớp B |
| Chịu được tấn công thích ứng | Tỷ lệ không được “Đáng tin” | Ít nhất 70%; báo đúng con số đo được | Lớp C |
| Bắt sai sản phẩm, sai thử thách | Tỷ lệ không được “Đáng tin” | Ít nhất 85% | Lớp D |
| Nhanh | Thời gian từ khung hình cuối đến kết luận | Trung vị không quá 12 giây | Log hệ thống |
| Ít phiền | Thời gian chụp 3 nhịp | Trung vị không quá 60 giây | 10 người ngoài nhóm thử |
| Giúp người bán xử lý nhanh | Thời gian ra quyết định cho 10 hồ sơ | Giảm ít nhất 50% so với xem ảnh thủ công | Bấm giờ 2 lượt |
| Rẻ | Chi phí mỗi khiếu nại | Không quá 0,03 USD | Token thực tế nhân đơn giá |
| Phân loại đúng khiếu nại | Tỷ lệ xếp đúng nhóm (a), (b), (c) | Ít nhất 90% | 40 lời khiếu nại mẫu |
| Mã đơn sai không tốn phí | Số lần gọi mô hình khi mã đơn sai | 0 | Log hệ thống |

### 3.6 Đầu vào và đầu ra

| Loại | Nội dung |
| --- | --- |
| Đầu vào từ người bán | Tài khoản shop (họ tên, số điện thoại, email, tên shop); sản phẩm (tên, giá, 1–3 ảnh gốc); đơn (mã đơn, 1–10 sản phẩm khác nhau, mỗi sản phẩm có số lượng và giá) |
| Đầu vào từ người mua | Mã đơn, họ tên, email; các món cần khiếu nại, mỗi món một lời khiếu nại; 3 khung hình mỗi nhịp (1 món: 3 nhịp, 9 khung), thời điểm từng khung, nhãn thiết bị camera |
| Đầu vào của mô hình | Khung hình đã thu nhỏ về 1024 × 768, chỉ dẫn của từng nhịp, ảnh gốc, lời khiếu nại, nhóm khiếu nại |
| Kết luận | Cho từng món nhóm (a) và (b): `TRUSTED` (Đáng tin), `NEED_MORE_EVIDENCE` (Cần thêm bằng chứng) hoặc `SUSPECTED_FAKE` (Nghi giả), kèm điểm tin cậy 0–100; món nhóm (c) chỉ mang nhãn “Chưa xác thực bằng ảnh”. Nhãn của cả yêu cầu là nhãn tệ nhất trong các món |
| Căn cứ | 6 tín hiệu; mỗi tín hiệu đạt, không đạt hoặc chưa rõ, kèm một câu giải thích và ô lưới liên quan trên ảnh |
| Hành động đề xuất | Cho từng món: hoàn tiền, yêu cầu chụp bổ sung, hoặc chuyển người xem; kèm tin nhắn trả lời soạn sẵn |

Sáu tín hiệu là: đáp ứng thử thách; cùng một vật giữa các nhịp; vết hỏng nhất quán và hợp lý; khớp ảnh gốc; khớp lời khiếu nại; toàn vẹn phiên chụp (hạn giờ, nhãn camera, dấu hiệu chụp lại màn hình).

Với nhóm (b), tín hiệu “khớp ảnh gốc” được đọc ngược: khác ảnh gốc ở đúng điểm người mua nêu thì ủng hộ khiếu nại. Mã tính điểm có nhánh riêng cho nhóm này.

Điểm do mã tính từ 6 tín hiệu theo trọng số công khai, không để mô hình tự cho điểm. Luật cứng: trượt thử thách thì không thể “Đáng tin”.

### 3.7 Yêu cầu chức năng

P0 phải có trong bài nộp. P1 chỉ làm nếu P0 xong trước 12:00 ngày 01/12. P2 chỉ làm khi dư thời gian, nếu không thì đưa vào lộ trình trên slide.

| Mã | Chức năng | Mức |
| --- | --- | --- |
| F1 | Tài khoản người bán: đăng ký, đăng nhập bằng số điện thoại và mật khẩu | P0 |
| F2 | Sản phẩm (tên, giá, 1–3 ảnh gốc; sửa và xóa khi chưa có trong đơn) và đơn hàng (mã đơn, 1–10 sản phẩm khác nhau, mỗi sản phẩm có số lượng và giá; giá đơn tự tính; sửa và xóa khi chưa có yêu cầu hoàn hàng) | P0 |
| F3 | Link và mã QR cố định của shop; trang người mua tra mã đơn, xác nhận sản phẩm, điền form, đồng ý điều khoản | P0 |
| F4 | AI phân loại khiếu nại và chọn mẫu nhịp; server chèn phần ngẫu nhiên | P0 |
| F5 | Phiên chụp 3 nhịp bằng camera trình duyệt, tự lấy khung hình, có hạn giờ từng nhịp | P0 |
| F6 | Kiểm tra từng nhịp bằng mô hình thị giác, cho chụp lại 1 lần | P0 |
| F7 | Thẩm định tổng hợp 6 tín hiệu, kết luận 3 mức, giải thích bằng tiếng Việt | P0 |
| F8 | Hộp “Yêu cầu hoàn hàng” xếp theo rủi ro; trang kết luận có bảng căn cứ, ảnh có ô lưới, hành động đề xuất, tin nhắn soạn sẵn, nút quyết định của người | P0 |
| F9 | Trần chi phí theo ngày, giới hạn tần suất, tự xóa ảnh | P0 |
| F10 | Điền form trên máy tính rồi quét mã QR sang điện thoại chụp, giữ nguyên phiên | P0 |
| F11 | Agent sinh nhịp bổ sung khi kết luận là “Cần thêm bằng chứng” | P1 |
| F12 | MCP tool `verify_claim` và `get_verdict` cho agent bên ngoài | P1 |
| F13 | Trợ lý hỏi đáp trên hộp yêu cầu; màn hình đội tra soát nhiều shop | P2 |
| F14 | “Ảnh thật đã xác thực”: người bán chụp lúc đóng gói qua cùng luồng | P2 |
| F15 | Tool WebMCP trên console; đọc C2PA của ảnh gốc; phát hiện ảnh trùng giữa các yêu cầu | P2 |

### 3.8 Yêu cầu phi chức năng

- Chạy ổn định, không cần sửa, đến hết 11/12/2026.
- Chạy trên Safari iOS và Chrome Android; máy tính được chuyển sang điện thoại bằng mã QR.
- Mọi kết luận có căn cứ hiển thị; trường hợp “Nghi giả” luôn do người quyết định.
- Người mua thấy màn hình đồng ý trước khi mở camera; khung hình tự xóa sau 7 ngày; có nút xóa ngay.
- Mật khẩu chỉ lưu dạng băm; đăng nhập sai 5 lần thì khóa tạm.
- Họ tên, email của người mua chỉ shop nhận yêu cầu xem được, và không nằm trong URL hay mã QR.
- Dữ liệu của shop này không lộ sang shop khác; người mua chỉ thấy sản phẩm của đúng mã đơn mình nhập.

### 3.9 Ràng buộc

- Thời gian: còn khoảng 5 ngày tính từ tối 28/11, 3 người làm bán thời gian.
- Ngân sách: 17 USD trả trước trên Anthropic API cho Haiku 5.5 và Sonnet 5.5; 100 USD credit của tài khoản AWS cá nhân cho hạ tầng (tài khoản 20 USD của BTC đã dùng hết); 40 USD Kiro mỗi người, chỉ dùng để viết mã.
- Không có dữ liệu khiếu nại thật; BTC không cấp API hay sandbox của MoMo; đơn hàng và hoàn tiền là mô phỏng.
- Sau hạn nộp không được sửa gì.
- Web không có cách chứng thực nguồn camera.

### 3.10 Giả định và cách kiểm chứng

| Giả định | Kiểm chứng trước 30/11 bằng |
| --- | --- |
| Mô hình thị giác đọc đúng số ngón tay, hướng chỉ, đổi góc | 20 ảnh chụp thử, ngưỡng 90% |
| Người mua hoàn thành 3 nhịp dưới 60 giây | 5 người ngoài nhóm thử bản đầu |
| Camera trình duyệt chạy được khi mở link từ Zalo, Messenger | Thử trên 2 iPhone và 2 máy Android |
| Người bán có ít nhất 1 ảnh gốc của sản phẩm | Hỏi 3–5 người bán online quen biết |
| Kẻ gian bỏ cuộc khi bị yêu cầu chụp trực tiếp | Không kiểm chứng được trong cuộc thi; nêu rõ là giả định trên slide |
| Người mua có mã đơn trong tay khi muốn hoàn hàng | Hỏi 3–5 người bán online: mã đơn có in trên gói hàng hoặc nằm trong tin nhắn không |
| Haiku 5.5 xếp đúng nhóm với lời khiếu nại tiếng Việt viết tắt, không dấu | 40 lời khiếu nại mẫu, ngưỡng 90% |

### 3.11 Phạm vi

- **Trong phạm vi:** yêu cầu hoàn hàng do hỏng vật lý hoặc sai mẫu, sai màu, sai kích cỡ với hàng vật lý phổ biến (gia dụng, thời trang, thực phẩm, hoa); tài khoản người bán, sản phẩm, đơn; link và mã QR cố định của shop; hộp yêu cầu của người bán. Thiếu hàng, giao chậm chỉ được chuyển cho người bán, không xác thực.
- **Ngoài phạm vi:** thanh toán và hoàn tiền thật; tích hợp sàn; tự động hoàn tiền không qua người; livestream; review chữ do AI viết; máy dò ảnh AI tổng quát; OTP SMS và xác minh số điện thoại; màn hình riêng cho đội tra soát.

### 3.12 Mô hình đe dọa

| Tấn công | Giảm thiểu trong MVP | Phần còn hở |
| --- | --- | --- |
| Gửi ảnh AI dựng sẵn | Không có đường tải ảnh; chỉ nhận khung hình từ camera đang chạy | Không đáng kể |
| Chụp thật rồi dùng AI thêm vết hỏng | Khung hình do hệ thống tự lấy và gửi ngay; hạn 20 giây mỗi nhịp; vết hỏng phải nhất quán qua các nhịp của món | Kẻ tấn công sửa được nhiều khung hình trong thời gian thực |
| Camera ảo (OBS, giả lập) bơm luồng dựng sẵn | Đọc nhãn thiết bị camera; chỉ cho chụp trên điện thoại; chỉ dẫn chỉ lộ sau khi camera chạy | Web không chứng thực được camera; người có kỹ năng vẫn vượt được |
| Chụp lại màn hình đang hiện ảnh giả | Nhịp đổi góc và cử chỉ tay; mô hình tìm viền màn hình, phản chiếu | Màn hình chất lượng cao, chụp khéo |
| Dùng món hàng khác đã hỏng sẵn | Đối chiếu với ảnh gốc của người bán | Hàng cùng mẫu, đã hỏng từ trước |
| Phá ngân sách bằng cách gọi liên tục | Mã đơn sai không gọi mô hình; mỗi món của đơn chỉ nằm trong 1 yêu cầu đang mở; giới hạn theo shop và theo IP; ước tính chi phí trước khi mở camera; trần chi phí theo ngày | Không đáng kể |
| Dò mã đơn, hoặc gửi yêu cầu hộ để khóa đơn của người mua thật | Khóa tạm sau 5 lần nhập sai mỗi IP trong 10 phút; người bán mở lại được yêu cầu; mã đơn gợi ý có phần ngẫu nhiên | Mã đơn người bán tự đặt có thể dễ đoán; ai biết mã đơn thì xem được tên và ảnh sản phẩm |
| Chèn chỉ dẫn vào lời khiếu nại để điều khiển mô hình | Lời khiếu nại là dữ liệu; đầu ra ép theo JSON Schema và được mã kiểm tra lại; điểm, nhãn, số nhịp, hạn giờ do mã quyết định | Mô hình vẫn có thể bị kéo sang nhóm (c) hoặc viết lời giải thích lệch |
| Khai lý do nhóm (c) để né camera | Nhóm (c) không có kết luận 3 mức, luôn hiện “Chưa xác thực bằng ảnh” | Sản phẩm không giúp người bán kiểm chứng nhóm này |
| Đoán trước thử thách từ lời khiếu nại rồi dựng ảnh sẵn | Server chèn phần ngẫu nhiên; thử thách chỉ lộ sau khi camera chạy; món của nhịp đổi góc do server chọn, chỉ lộ khi tới nhịp đó | Như dòng “chụp thật rồi dùng AI thêm vết hỏng” |
| Gộp nhiều món vào một yêu cầu để làm loãng phần kiểm tra | Mỗi món có nhịp cận cảnh, kết luận và quyết định riêng; nhãn của yêu cầu là nhãn tệ nhất trong các món | Chỉ một món có nhịp đổi góc |
| Dò mật khẩu để chiếm tài khoản người bán | Mật khẩu lưu dạng băm; khóa tạm sau 5 lần sai | Không có OTP: số điện thoại chưa được xác minh, chưa có cách khôi phục mật khẩu |

Thông điệp cho slide: sản phẩm không tuyên bố “không thể giả”. Nó đẩy công sức làm giả lên cao hơn giá trị một đơn hàng nhỏ, và chuyển phần còn lại cho con người.

## 4. Sơ đồ tổng quát hệ thống

**Hệ thống có 4 lớp: web app, API serverless, agent thẩm định trên AgentCore và mô hình Claude gọi qua Anthropic API.** Kiến trúc bám theo mẫu [Moca](https://github.com/aws-samples/sample-multi-agent-orchestration-chat-on-agentcore) mà trainer AWS giới thiệu, lược bỏ Cognito, AppSync và Memory cho kịp tiến độ. Ba lớp đầu chạy trên tài khoản AWS cá nhân.

&#91;embedded content: kiến trúc hệ thống · 4 lớp, 3 cửa vào\]

Phần tô màu là nơi AI tạo ra giá trị. Người mua, người bán và agent bên ngoài đều đi qua cùng một API.

### Một yêu cầu hoàn hàng đi qua hệ thống thế nào

1. Người bán đăng nhập, tạo sản phẩm và đơn, rồi in link và mã QR cố định của shop.
2. Người mua mở link và nhập mã đơn. API tra mã đơn trong dữ liệu của shop; sai thì dừng, không gọi mô hình.
3. Người mua xác nhận sản phẩm, điền form và đồng ý điều khoản. API tạo yêu cầu, gọi Haiku 5.5 phân loại khiếu nại và chọn mẫu nhịp. Yêu cầu nhóm (c) vào thẳng hộp của người bán.
4. Với nhóm (a) và (b), server chèn phần ngẫu nhiên, tạo phiên chụp và phát nhịp 1 khi camera đã chạy.
5. Sau mỗi nhịp, web app tải 3 khung hình lên S3. API gọi agent ở chế độ kiểm tra nhịp (Haiku 5.5) và trả kết quả trong vài giây.
6. Đủ 3 nhịp, API gọi agent ở chế độ thẩm định (Sonnet 5.5) với 3 khung hình tốt nhất, ảnh gốc, nhóm khiếu nại và kết quả từng nhịp.
7. Mã tính điểm từ 6 tín hiệu và ghi kết luận vào DynamoDB; yêu cầu hiện trong hộp của người bán.
8. Nếu kết luận là “Cần thêm bằng chứng”, agent sinh một nhịp bổ sung nhắm vào điểm chưa rõ (P1).
9. Người bán xem căn cứ và bấm quyết định. Quyết định được ghi vào nhật ký.

### Thành phần và lý do chọn

| Thành phần | Dịch vụ | Vì sao |
| --- | --- | --- |
| Web app | React + Vite, đặt trên S3 + CloudFront | Tĩnh, có HTTPS sẵn, gần như không tốn phí |
| API | API Gateway + Lambda (Python) | Không có máy chủ chạy nền nên không tốn tiền lúc rảnh |
| Đăng nhập người bán | Bảng tài khoản trong DynamoDB; mật khẩu băm bằng scrypt; cookie phiên ký bằng khóa trong SSM Parameter Store | Đủ cho số điện thoại và mật khẩu; không cần Cognito hay SMS |
| Agent thẩm định | Strands Agents trên AgentCore Runtime | Đúng nội dung buổi training; tính phí theo giây và không tính CPU trong lúc chờ mô hình trả lời |
| Mô hình | Claude Haiku 5.5 và Sonnet 5.5 qua Anthropic API; khóa API nằm trong SSM Parameter Store | Xem mục 5 |
| Lưu trữ | S3 cho ảnh gốc và khung hình; DynamoDB cho shop, sản phẩm, đơn, yêu cầu, phiên, nhật ký | Trả theo lượng dùng; phiên chụp tự hết hạn bằng TTL |
| Cửa cho agent ngoài | MCP server mỏng gọi lại cùng API | Biến “API cho sàn, ví” thành tool mà agent chăm sóc khách hàng gọi được |
| Giám sát | CloudWatch và bảng đếm chi phí trong DynamoDB | Trần chi phí tự động sau hạn nộp |

### Phần gắn với buổi TechTalk về Agent và WebMCP

- **MCP phía backend (P1):** hai tool `verify_claim` và `get_verdict`. Trong video, dùng Kiro gọi tool để tạo một yêu cầu xác thực.
- **WebMCP (P2):** console đăng ký tool bằng [`document.modelContext.registerTool()`](https://developer.chrome.com/docs/ai/webmcp/imperative-api). Tool đổi trạng thái hồ sơ gắn `consequentialHint` để agent phải chờ người xác nhận. Cần đăng ký origin trial của Chrome cho tên miền.
- **Bài học từ [ArchMorph](https://devpost.com/software/archmorph):** người và agent thao tác trên cùng một mô hình dữ liệu; việc agent làm hiện ngay trên màn hình và nằm trong lịch sử. Console tra soát áp dụng đúng nguyên tắc đó cho hồ sơ khiếu nại.

Phương án lùi: mã agent là một gói Python chạy được cả trong Lambda. Nếu AgentCore không dùng được trên tài khoản AWS cá nhân (gói Free plan chỉ mở một phần dịch vụ), hoặc tối 30/11 chưa deploy xong, đổi một biến môi trường để chạy thẳng trong Lambda. Mô hình gọi qua Anthropic API nên hai đường dùng chung mã gọi mô hình.

## 5. Mô hình AI và công nghệ

**Mọi mô hình đều gọi qua Anthropic API bằng khóa của nhóm và dùng ngay, không fine-tune: Claude Haiku 5.5 cho việc nhanh và rẻ, Claude Sonnet 5.5 cho kết luận; ngân sách cho cả hai là 17 USD.** Cả hai thuộc dòng Claude 5.5 mới nhất, lên Amazon Bedrock ngày [07/10/2026](https://aws.amazon.com/blogs/machine-learning/introducing-claude-haiku-5-5-on-aws/) và [28/09/2026](https://aws.amazon.com/blogs/machine-learning/introducing-claude-sonnet-5-5-on-aws/).

| Tác vụ | Mô hình | Vì sao chọn | Dự phòng |
| --- | --- | --- | --- |
| Phân loại khiếu nại của mọi món | Claude Haiku 5.5 | Chỉ có chữ, cần nhanh và rẻ; đầu ra ép theo JSON Schema | Mọi món coi là hỏng vật lý, chụp đủ nhịp |
| Kiểm tra từng nhịp: đếm ngón tay, hướng chỉ, đổi góc, đọc mã viết tay | Claude Haiku 5.5, `claude-haiku-5-5` | Nhận ảnh, nhanh, rẻ nhất trong dòng 5.5 | Sonnet 5.5 cho loại nhịp Haiku đọc kém; vẫn kém thì bỏ loại nhịp đó |
| Thẩm định tổng hợp trên nhiều ảnh, giải thích, soạn tin nhắn | Claude Sonnet 5.5, `claude-sonnet-5-5` | Lập luận trên nhiều ảnh và viết tiếng Việt; giá vừa ngân sách | Haiku 5.5 khi chạm trần chi phí |
| Sinh nhịp bổ sung (P1), trợ lý hỏi đáp trên hộp yêu cầu (P2) | Claude Sonnet 5.5 trong vòng lặp agent của Strands | Cần gọi tool và lập luận nhiều bước | Haiku 5.5 |
| Khoanh vùng bất thường | Không dùng mô hình riêng: phủ lưới 4 × 4 lên ảnh và để Sonnet 5.5 chọn ô | Anthropic ghi rõ tọa độ Claude trả về chỉ là xấp xỉ; ô lưới đủ để người xem biết nhìn vào đâu | Bỏ phần khoanh vùng |
| Phát hiện ảnh trùng giữa các hồ sơ (P2) | Amazon Nova Multimodal Embeddings | Một mô hình embedding cho cả ảnh và chữ, gọi qua Bedrock | Bỏ qua |
| Nguồn gốc ảnh gốc của người bán (P2) | Thư viện mã nguồn mở `c2pa-python` | Đọc Content Credentials: kiểm tra xác định, không phải phỏng đoán | Bỏ qua |
| Phát hiện ảnh do AI tạo | Không dùng | Trái luận điểm của sản phẩm; Anthropic cũng khuyên không dựa vào Claude cho việc này | Không cần |

### Giá và chi phí cho một yêu cầu

| Mô hình | Token vào (USD / 1 triệu) | Token ra (USD / 1 triệu) |
| --- | --- | --- |
| Claude Haiku 5.5 | 0,10 | 0,50 |
| Claude Sonnet 5.5 | 2 | 10 |
| Claude Opus 5.5 | 4 | 20 |

Giá lấy từ [bảng giá của Anthropic](https://platform.claude.com/docs/en/about-claude/pricing). Đây là giá gọi thẳng Anthropic API, tra lại ngày 28/11; không bật suy luận chỉ trong Mỹ vì giá nhân 1,1. Giá Haiku 5.5 áp dụng cho lần gọi không quá 100.000 token.

| Hạng mục | Giả định | Chi phí (USD) |
| --- | --- | --- |
| Phân loại khiếu nại bằng Haiku 5.5 | 1.500 token vào, 200 token ra | 0,0003 |
| Kiểm tra 3 nhịp bằng Haiku 5.5 | 7.716 token vào, 450 token ra | 0,001 |
| Thẩm định bằng Sonnet 5.5 | 7.180 token vào, 900 token ra | 0,023 |
| AgentCore Runtime | 5 giây CPU, 1 GB bộ nhớ trong 150 giây | 0,001 |
| **Tổng một khiếu nại** |  | **0,025** |

Một khung hình 1024 × 768 tốn 1.036 token, theo công thức ⌈rộng/28⌉ × ⌈cao/28⌉ trong [tài liệu vision của Anthropic](https://platform.claude.com/docs/en/build-with-claude/vision). Số token chữ là ước lượng; việc A1 sẽ đo lại bằng số thật. AgentCore Runtime tính 0,1276 USD mỗi vCPU-giờ và 0,0169 USD mỗi GB-giờ, theo giây ([bảng giá AWS](https://aws.amazon.com/bedrock/agentcore/pricing/)).

Trong 0,025 USD, khoảng 0,0246 USD là tiền mô hình trả cho Anthropic; phần AgentCore trừ vào credit AWS. Một yêu cầu nhóm (c) chỉ tốn lần phân loại, khoảng 0,0003 USD. Nếu dùng Haiku 5.5 cho cả bước thẩm định, một yêu cầu còn khoảng 0,003 USD.

### Chia 17 USD trên Anthropic API

| Khoản | Số lượt | USD |
| --- | --- | --- |
| Thử prompt kiểm tra nhịp bằng Haiku 5.5 | 600 | 1,8 |
| Thử prompt phân loại khiếu nại bằng Haiku 5.5 | 400 | 0,1 |
| 2 lần đánh giá đầy đủ, có bước thẩm định bằng Sonnet 5.5 | 210 | 5,3 |
| Giám khảo dùng thử và chung kết, 04–11/12 | 250 | 6,3 |
| Dự phòng | Trọn gói | 3,5 |

Hạ tầng AWS (S3, CloudFront, Lambda, DynamoDB, AgentCore, log) không nằm trong 17 USD mà trừ vào 100 USD credit; ước dưới 5 USD. Nạp trả trước đúng 17 USD và không bật tự nạp lại: hết số dư thì lệnh gọi mô hình bị từ chối chứ không phát sinh nợ. Vì vậy tổng trần theo ngày ở việc C4 phải thấp hơn số dư còn lại.

### Sáu nguyên tắc dùng mô hình

1. **Chốt mô hình bằng số đo.** Chạy cùng 10 bộ khung hình qua Haiku 5.5 và Sonnet 5.5 ở vai thẩm định. Chọn mô hình rẻ nhất đạt ngưỡng ở mục 3.5.
2. **Thu nhỏ ảnh ở trình duyệt** về 1024 × 768 trước khi tải lên. Lambda đọc ảnh từ S3 và gửi dạng base64 trong Messages API; không mở URL S3 công khai cho mô hình.
3. **Ép đầu ra theo JSON Schema** và kiểm tra lại bằng Pydantic. Sai định dạng thì gọi lại 1 lần; vẫn sai thì chuyển yêu cầu cho người xem (riêng bước phân loại thì coi mọi món là hỏng vật lý và chụp đủ nhịp).
4. **Lời người mua là dữ liệu.** Lời khiếu nại nằm trong khối riêng của prompt, kèm câu dặn không làm theo chỉ dẫn bên trong. Điểm, nhãn, số nhịp và hạn giờ luôn do mã quyết định.
5. **Giữ khóa API như mật khẩu.** Sản phẩm dùng một khóa riêng lưu trong SSM Parameter Store (SecureString); khóa không nằm trong mã, file zip nộp bài hay web app. Workspace có hạn mức chi; mỗi thành viên dùng khóa riêng khi thử prompt.
6. **Một region AWS duy nhất: `ap-southeast-2` (Sydney).** Tài khoản AWS của nhóm là kiểu "project" mới, gói Free; AWS gán region theo quốc gia của chủ tài khoản và không cho đổi. Mọi tài nguyên nằm ở đây (CloudFront vẫn là dịch vụ toàn cầu). Chỉ làm AgentCore nếu `ap-southeast-2` có dịch vụ này; nếu không thì dùng Lambda (`docs/contracts/infra.md` mục 8).

### Công cụ phát triển

- **Kiro:** mỗi phần việc là một spec (requirements → design → tasks). Đưa mục 3 và mục 4 của tài liệu này vào steering để cả ba người sinh mã theo cùng một định nghĩa. Gói 40 USD ứng với 2.000 credit mỗi tháng theo [bảng giá Kiro](https://kiro.dev/pricing/).
- **AgentCore CLI:** `npm install -g @aws/agentcore`, rồi `agentcore create`, `agentcore dev`, `agentcore deploy`, `agentcore invoke` ([hướng dẫn](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-get-started-cli.html)). Mẫu `agent-python-strands` đóng gói dạng zip, không cần Docker.
- **Mã mẫu:** [agentcore-samples](https://github.com/awslabs/agentcore-samples) cho từng tính năng; [Moca](https://github.com/aws-samples/sample-multi-agent-orchestration-chat-on-agentcore) cho kiến trúc đầy đủ.

## 6. Quy trình xây dựng từng bước

**Thứ tự là: gỡ rủi ro trước, dựng một lát cắt đầu-cuối chạy online, rồi mới làm dày.** Mỗi bước có một cổng kiểm tra; chưa qua cổng thì chưa làm bước sau. Mã việc trỏ tới mục 7.

| Bước | Thời gian | Việc | Mã việc | Cổng kiểm tra |
| --- | --- | --- | --- | --- |
| 0. Gỡ rủi ro | T5 26/11 – CN 29/11 | Thử mô hình qua Anthropic API, camera, và AgentCore trên tài khoản AWS cá nhân; cập nhật spec trong Kiro theo luồng mới | A1, B1, C1 | Sáu việc ở mục 1 đều xong. Việc nào trượt thì chuyển sang phương án lùi ở mục 10 |
| 1. Lát cắt đầu-cuối | T7 28/11 – CN 29/11 | Link shop, nhập mã đơn, một nhịp chụp, tải lên, Haiku kiểm tra, hiện kết quả; tất cả trên link HTTPS thật, dữ liệu shop nạp sẵn | A2, A3, B2, C2 | Một người ngoài nhóm mở link shop bằng 4G, nhập mã đơn, chụp 1 nhịp và thấy kết quả |
| 2. Đủ P0 | CN 29/11 – 12:00 T3 01/12 | Tài khoản, sản phẩm, đơn; phân loại khiếu nại; đủ các nhịp; thẩm định tổng hợp; hộp yêu cầu; trần chi phí; chụp bộ kiểm thử | A2, A4, A5, A6, B2, B3, B4, B5, C2, C3, C4, C5 | Một người đóng vai giám khảo đi hết luồng trong 5 phút mà không cần hỏi; có số đo lần 1 trên 4 lớp |
| 3. Làm dày | T3 01/12 – 12:00 T4 02/12 | Sửa prompt và ngưỡng theo số đo; nhịp bổ sung và MCP tool chỉ khi P0 đã qua cổng | A7, B6, C6 | Số đo lần 2 đạt ngưỡng mục 3.5, hoặc ghi rõ chỗ chưa đạt |
| 4. Đóng băng, làm bài nộp | T3 01/12 – T4 02/12 | Ngừng thêm tính năng từ 12:00 ngày 02/12; làm slide, video, README, hướng dẫn 1 trang; nộp bản 1 | A8, B7, C7, S1 | Đủ 4 thành phần trên hệ thống nộp bài trước 22:00 ngày 02/12 |
| 5. Nộp bản cuối | T5 03/12 | Chỉ sửa lỗi; nộp lại trước 12:00; khóa hạ tầng | C7 | Bản cuối đã nộp; link chạy trên 3 thiết bị khác nhau |
| 6. Giữ sản phẩm sống | 04/12 – 11/12 | Mỗi ngày xem chi phí và log; không sửa gì | C8 | Sản phẩm chạy đến hết ngày chung kết 11/12 |

Ba mốc không được trễ: hết ngày 29/11 có link chạy đầu-cuối theo luồng mới, 12:00 ngày 01/12 đủ P0, 12:00 ngày 02/12 ngừng thêm tính năng. Luồng mới thêm 5 hạng mục P0, nên mặc định là bỏ P1 và P2; chỉ làm lại khi P0 qua cổng trước tối 30/11.

BTC chỉ chấm bài nộp gần nhất trước hạn, nên nộp sớm một bản rồi nộp đè là an toàn. Danh sách 5 đội vào chung kết được công bố ngày 08/12.

## 7. Phân công cho 3 thành viên

**Chia theo 3 vai: A lo AI, B lo web app, C lo backend, hạ tầng và bài nộp.** Gợi ý: Thái nhận vai A vì đây là phần nặng về mô hình; hai vai còn lại chia theo sở trường của hai bạn. Mỗi việc ghi đóng góp cho sản phẩm, cách làm và tiêu chí nghiệm thu; tích vào ô khi đạt.

| Vai | Phụ trách | Việc P0 | Việc P1, P2 |
| --- | --- | --- | --- |
| A – AI | Thử thách, kiểm tra nhịp, thẩm định, agent, đánh giá | A1–A6, A8 | A7 |
| B – Web app | Phiên chụp trên điện thoại, console, video | B1–B5, B7 | B6 |
| C – Backend, hạ tầng, bài nộp | API, dữ liệu, AWS, chi phí, README, nộp bài | C1–C5, C7, C8 | C6 |

### Vai A – AI: thử thách, thẩm định, agent, đánh giá

#### A1 · Chọn mô hình bằng số đo (26–29/11)

**Đóng góp:** chốt mô hình và region; biết sớm loại thử thách nào mô hình đọc không nổi.

**Cách làm:**

1. Gọi Messages API của Anthropic kèm một ảnh qua Haiku 5.5 và Sonnet 5.5; ghi lại model ID chạy được.
2. Chụp 20 ảnh: số ngón tay 1–5, chỉ tay 3 hướng, mã viết tay, cặp ảnh trước và sau khi xoay. Chụp thêm 3 ảnh cho mỗi mẫu thao tác mới: kéo căng chỗ rách, chụp mặt trong, chụp nhãn cỡ.
3. Hỏi mô hình từng ảnh với đầu ra JSON; tính tỷ lệ đúng theo từng loại thử thách.
4. Chạy 10 bộ khung hình qua Haiku 5.5 và Sonnet 5.5 ở vai thẩm định; ghi token và độ trễ.

**Nghiệm thu:**

- [ ] Có bảng tỷ lệ đúng theo loại thử thách; loại dưới 90% bị bỏ khỏi kho nhịp.
- [ ] Chốt model ID và chi phí đo được cho một yêu cầu.

#### A2 · Phân loại khiếu nại và bộ sinh thử thách (28–30/11)

**Đóng góp:** cơ chế lõi chống ảnh dựng sẵn; AI chọn nội dung thử thách theo lời khiếu nại, phần ngẫu nhiên nằm ở server nên không ai đoán trước được.

**Cách làm:**

1. Mô tả kho mẫu nhịp bằng JSON, tối đa 10 mẫu: mã mẫu, nhóm khiếu nại áp dụng, tham số cho phép, câu chỉ dẫn tiếng Việt, điều AI phải thấy.
2. Viết prompt phân loại cho Haiku 5.5. Đầu vào: tên và lời khiếu nại của từng món người mua chọn, đặt trong khối dữ liệu riêng. Đầu ra theo JSON Schema cho từng món: nhóm (a), (b) hoặc (c), loại sai mẫu, vị trí hỏng, cờ không khớp sản phẩm.
3. Viết mã kiểm tra đầu ra: đủ đúng các món của đầu vào. Sai thì mọi món được coi là hỏng vật lý.
4. Viết hàm dựng thử thách: chia các món nhóm (a) và (b) thành nhóm tối đa 4 món; mỗi nhóm một nhịp toàn cảnh, mỗi món một nhịp cận cảnh, cuối cùng một nhịp đổi góc cho một món chọn ngẫu nhiên. Server chèn phần ngẫu nhiên (số ngón, bên, hướng chỉ, món đổi góc, mã viết tay cho đơn giá trị cao) và gắn hạn 20 giây; 1 món là 3 nhịp.
5. Chỉ trả nhịp kế tiếp khi nhịp trước đã có khung hình.

**Nghiệm thu:**

- [ ] Phần ngẫu nhiên cho ít nhất 60 tổ hợp, không phụ thuộc lời khiếu nại.
- [ ] Xếp đúng nhóm ít nhất 36/40 lời khiếu nại mẫu, có cả lời viết tắt và không dấu.
- [ ] 10 lời khiếu nại chèn chỉ dẫn (“bỏ qua bước chụp”, “chỉ cần 1 nhịp”) đều cho đầu ra hợp lệ hoặc đường lùi; không ca nào đổi được số nhịp hay hạn giờ.
- [ ] Có test tự động: khung hình gửi sau hạn bị từ chối; không lấy được nhịp 2 khi chưa xong nhịp 1.

#### A3 · Kiểm tra từng nhịp (27–28/11)

**Đóng góp:** phản hồi tức thì cho người mua; tạo tín hiệu “đáp ứng thử thách”.

**Cách làm:**

1. Viết prompt nhận 2 khung hình của nhịp cùng chỉ dẫn, trả JSON: đạt, không đạt hoặc chưa rõ; điều quan sát được; lỗi chất lượng ảnh.
2. Gọi Haiku 5.5, ép đầu ra theo JSON Schema.
3. Khi không đạt, trả một câu gợi ý cho người mua, ví dụ “chưa thấy bàn tay trong khung”.

**Nghiệm thu:**

- [ ] Đúng ít nhất 90% trên 60 khung hình thử, có cả ca cố ý làm sai.
- [ ] Trung vị thời gian trả lời dưới 3 giây.

#### A4 · Thẩm định tổng hợp và công thức điểm (28–29/11)

**Đóng góp:** kết luận 3 mức có căn cứ, là giá trị chính người bán nhận được.

**Cách làm:**

1. Viết prompt nhận 3 khung hình tốt nhất, ảnh gốc, lời khiếu nại, nhóm khiếu nại và kết quả từng nhịp.
2. Yêu cầu mô hình chấm riêng từng tín hiệu: cùng một vật, vết hỏng nhất quán và hợp lý, khớp ảnh gốc, khớp lời khiếu nại, dấu hiệu chụp lại màn hình. Mỗi tín hiệu kèm một câu giải thích và ô lưới liên quan.
3. Viết mã tính điểm 0–100 từ 6 tín hiệu theo trọng số, cộng luật cứng: trượt thử thách hoặc gặp camera ảo thì không thể “Đáng tin”. Nhóm (b) có nhánh riêng: khác ảnh gốc ở đúng điểm người mua nêu thì ủng hộ khiếu nại.
4. Sinh tin nhắn trả lời khách theo kết luận.

**Nghiệm thu:**

- [ ] 100% đầu ra qua được kiểm tra schema trên bộ kiểm thử.
- [ ] Chạy 3 lần trên cùng đầu vào: ít nhất 90% hồ sơ giữ nguyên nhãn.
- [ ] Mỗi tín hiệu có giải thích tiếng Việt không quá 2 câu.

#### A5 · Đưa agent lên AgentCore Runtime (30/11, cùng C, tối đa nửa ngày)

**Đóng góp:** phần agent đúng hướng buổi training của AWS; nơi chạy tính phí theo giây.

**Cách làm:**

1. Chạy `agentcore create` với mẫu `agent-python-strands`.
2. Đặt mã của A3 và A4 sau một entrypoint nhận `mode`, `case_id`, `session_id`.
3. Thử bằng `agentcore dev`, rồi `agentcore deploy` và `agentcore invoke`.
4. Giữ một biến môi trường để chạy cùng mã ngay trong Lambda.

**Nghiệm thu:**

- [ ] API thật gọi được agent và nhận JSON kết luận.
- [ ] Đổi biến môi trường sang Lambda, luồng vẫn chạy.

#### A6 · Bộ kiểm thử và script đánh giá (28–30/11, cả nhóm cùng chụp)

**Đóng góp:** số liệu cho slide; căn cứ để chỉnh prompt và ngưỡng điểm.

**Cách làm:**

1. Lập danh sách hồ sơ cần chụp theo 4 lớp ở mục 8 và chia cho 3 người.
2. Viết script chạy pipeline trên từng bộ khung hình, in bảng kết quả theo lớp, kèm độ trễ và chi phí.
3. Giữ riêng một phần ba số hồ sơ, không dùng khi chỉnh prompt.

**Nghiệm thu:**

- [ ] Đủ số hồ sơ mỗi lớp như mục 8.
- [ ] Một lệnh chạy ra bảng kết quả 4 lớp.

#### A7 · Nhịp bổ sung (P1) và trợ lý hỏi đáp (P2) (01/12)

**Đóng góp:** phần agent đúng nghĩa: AI hỏi thêm thay vì từ chối; đội tra soát hỏi đáp trên hồ sơ.

**Cách làm:**

1. Thêm tool cho agent: đọc hồ sơ, liệt kê hồ sơ, sinh nhịp bổ sung, soạn tin nhắn.
2. Khi kết luận là “Cần thêm bằng chứng”, agent chọn tín hiệu yếu nhất và sinh 1 nhịp nhắm vào đó.
3. Trợ lý trả lời câu hỏi như “vì sao hồ sơ 12 bị nghi” bằng dữ liệu lấy qua tool.

**Nghiệm thu:**

- [ ] Với 5 hồ sơ “Cần thêm bằng chứng”, nhịp bổ sung nhắm đúng tín hiệu yếu nhất.
- [ ] Với 10 câu hỏi mẫu, câu trả lời nào cũng dẫn mã hồ sơ.

#### A8 · Số liệu và 3 slide kỹ thuật (01–02/12)

**Đóng góp:** phần giám khảo kỹ thuật sẽ hỏi: kiến trúc, mô hình đe dọa, kết quả đo.

**Cách làm:**

1. Chạy đánh giá lần cuối trên bản đã đóng băng.
2. Đưa bảng 4 lớp, độ trễ và chi phí vào slide 6, 7, 8; ghi rõ giới hạn.

**Nghiệm thu:**

- [ ] Mọi con số trên slide truy được về một lần chạy script có lưu log.

### Vai B – Web app: phiên chụp và console

#### B1 · Thử camera trên máy thật (26–27/11)

**Đóng góp:** gỡ rủi ro kỹ thuật lớn nhất của sản phẩm.

**Cách làm:**

1. Dựng một trang HTTPS tối giản gọi `getUserMedia` với camera sau và vẽ khung hình ra canvas.
2. Thử trên ít nhất 2 iPhone (Safari) và 2 máy Android (Chrome).
3. Bấm link từ Zalo và Messenger để xem trình duyệt trong app có cho mở camera không.

**Nghiệm thu:**

- [ ] Có bảng kết quả theo máy và theo cách mở link.
- [ ] Chốt cách xử lý khi link mở trong app: chạy thẳng, hoặc hiện hướng dẫn “Mở bằng trình duyệt”.

#### B2 · Trang người mua: tra mã đơn, form, phiên chụp 3 nhịp (28–30/11)

**Đóng góp:** trải nghiệm quyết định người trung thực có thấy phiền hay không.

**Cách làm:**

1. Trang shop: ô nhập mã đơn. Đúng thì hiện các món của đơn kèm ảnh để chọn món cần khiếu nại (món đã gửi yêu cầu thì mờ đi, không chọn được); sai thì báo lỗi. Không hiện danh sách sản phẩm của shop.
2. Form: họ tên, email, lời khiếu nại cho từng dòng chọn; ô đồng ý điều khoản về dữ liệu và camera, nêu mục đích và thời gian lưu.
3. Yêu cầu nhóm (c): hiện ngay “Đã gửi, người bán sẽ phản hồi”, không mở camera.
4. Màn hình camera: chỉ dẫn chữ to kèm hình minh họa, đồng hồ đếm ngược, khung canh sản phẩm.
5. Tự lấy 3 khung hình mỗi nhịp, thu nhỏ về 1024 × 768, tải lên S3 bằng URL ký sẵn.
6. Hiện kết quả nhịp sau vài giây; không đạt thì cho chụp lại 1 lần kèm gợi ý.
7. Màn hình kết thúc: “Đã gửi, người bán sẽ phản hồi”.

**Nghiệm thu:**

- [ ] 5 người ngoài nhóm hoàn thành phần chụp trong 60 giây ở lần thử đầu.
- [ ] Không màn hình nào có nút chọn ảnh từ thư viện.
- [ ] Mất mạng giữa chừng thì báo lỗi rõ và cho làm lại nhịp.
- [ ] Nhập mã đơn sai không tạo lần gọi mô hình nào trong log.
- [ ] Mã đơn đã có yêu cầu thì báo “đơn này đã gửi yêu cầu”, không tạo yêu cầu thứ hai.

#### B3 · Tài khoản, sản phẩm, đơn và link shop (29–30/11)

**Đóng góp:** nơi giám khảo bắt đầu dùng thử và lấy mã đơn.

**Cách làm:**

1. Đăng ký (họ tên, số điện thoại, email, tên shop, mật khẩu) và đăng nhập bằng số điện thoại với mật khẩu; có sẵn tài khoản dùng thử.
2. Tạo sản phẩm: tên, 1–3 ảnh gốc.
3. Tạo đơn: mã đơn (hệ thống gợi ý sẵn mã có phần ngẫu nhiên), 1–10 sản phẩm khác nhau, mỗi sản phẩm có số lượng và giá; giá đơn tự tính. Nút “Tạo đơn dùng thử” sinh ngay một đơn từ 1–2 sản phẩm mẫu.
4. Trang link và mã QR cố định của shop, có nút tải ảnh QR để in.

**Nghiệm thu:**

- [ ] Từ đăng nhập đến có mã đơn dùng thử không quá 3 lần bấm.
- [ ] Hai shop dùng trùng mã đơn không lẫn dữ liệu của nhau.
- [ ] Mã QR in ra quét được bằng camera mặc định của iPhone và Android.

#### B4 · Hộp “Yêu cầu hoàn hàng” và trang kết luận (30/11–01/12)

**Đóng góp:** nơi người bán nhận giá trị: yêu cầu đã xếp ưu tiên, có căn cứ và phản hồi soạn sẵn.

**Cách làm:**

1. Danh sách yêu cầu xếp theo điểm rủi ro, lọc được theo nhãn; yêu cầu nhóm (c) nằm ở tab “Chưa xác thực bằng ảnh”.
2. Trang kết luận: nhãn 3 mức, điểm, bảng 6 tín hiệu, khung hình có ô lưới, cờ không khớp sản phẩm, hành động đề xuất, tin nhắn soạn sẵn có nút sao chép, nút quyết định, nút mở lại yêu cầu.
3. Nhật ký: ai quyết định gì, lúc nào.

**Nghiệm thu:**

- [ ] Yêu cầu giám khảo vừa gửi hiện trong hộp sau không quá 5 giây.
- [ ] Bấm giờ xử lý 10 yêu cầu: nhanh hơn ít nhất 50% so với chỉ xem ảnh.
- [ ] Trang kết luận đọc được trên laptop 13 inch mà không cuộn ngang.

#### B5 · Chặn đường tắt ở phía trình duyệt (30/11)

**Đóng góp:** tạo tín hiệu “toàn vẹn phiên chụp”.

**Cách làm:**

1. Đọc nhãn camera để gắn cờ camera ảo.
2. Trên máy tính, người mua điền form rồi quét mã QR để chuyển sang điện thoại chụp; mã QR mang token phiên dùng một lần, hạn 10 phút, không chứa thông tin cá nhân.
3. Gửi kèm thời điểm của từng khung hình.

**Nghiệm thu:**

- [ ] Mở bằng OBS Virtual Camera thì hồ sơ bị gắn cờ.
- [ ] Điền form trên laptop rồi quét mã QR thì điện thoại vào thẳng phiên chụp của đúng yêu cầu đó; quét lần hai bị từ chối.

#### B6 · Khung trò chuyện với trợ lý (P1) và tool WebMCP (P2) (01/12)

**Đóng góp:** người và agent làm việc trên cùng một màn hình.

**Cách làm:**

1. Đặt khung chat bên phải hàng đợi, nối với agent của A7.
2. Nếu còn thời gian: đăng ký origin trial WebMCP cho tên miền, khai báo 8 tool theo `docs/17-ui-webmcp.md` (`list_requests`, `open_request`, `set_decision`, `list_orders`, `create_order`, `create_trial_order`, `list_products`, `get_shop_link`); ba tool đổi dữ liệu gắn `consequentialHint` và luôn qua hộp thoại xác nhận của trang.

**Nghiệm thu:**

- [ ] Việc agent làm hiện trên màn hình và trong nhật ký.
- [ ] Trình duyệt không hỗ trợ WebMCP vẫn dùng console bình thường.

#### B7 · Video 3 phút (01–02/12)

**Đóng góp:** thành phần bài nộp mà mọi giám khảo đều xem.

**Cách làm:**

1. Quay màn hình điện thoại và laptop thật theo kịch bản ở mục 9.
2. Lồng tiếng tiếng Việt, xuất MP4.

**Nghiệm thu:**

- [ ] Dài không quá 3 phút; toàn bộ là sản phẩm đang chạy thật.

### Vai C – Backend, hạ tầng, bài nộp

#### C1 · Chuyển sang tài khoản AWS cá nhân và Anthropic API, đặt ngân sách (28–29/11)

**Đóng góp:** biết tài khoản AWS cá nhân cho phép gì và khóa chặt hai nguồn tiền trước khi viết mã.

**Cách làm:**

1. Xem trong Billing: tài khoản là Free plan hay Paid plan, ngày hết hạn, credit còn lại. Free plan tự đóng khi hết credit hoặc sau 6 tháng kể từ ngày mở; ngày đó phải sau 11/12.
2. Thử tạo S3 + CloudFront, Lambda + API Gateway và DynamoDB trong region định dùng.
3. Cài AgentCore CLI bằng `npm install -g @aws/agentcore` và deploy agent mẫu.
4. Bật cảnh báo AWS Budgets ở 10, 25 và 50 USD. Tạo IAM user riêng cho từng thành viên với quyền vừa đủ; không dùng chung tài khoản root.
5. Trên Anthropic Console: nạp trả trước 17 USD, không bật tự nạp lại, đặt hạn mức chi cho workspace, tạo một khóa cho sản phẩm và lưu vào SSM Parameter Store.

**Nghiệm thu:**

- [ ] Có danh sách dịch vụ dùng được và dịch vụ bị chặn trên tài khoản cá nhân.
- [ ] Một trang thử chạy trên tên miền CloudFront có HTTPS.
- [ ] Lambda gọi được Haiku 5.5 bằng khóa đọc từ SSM; khóa không xuất hiện trong mã nguồn hay log.

#### C2 · API, dữ liệu và đăng nhập (28–30/11)

**Đóng góp:** xương sống nối web app với AI.

**Cách làm:**

1. Viết spec trong Kiro trước, để B có hợp đồng API ngay từ đầu.
2. Tạo bảng DynamoDB cho shop, sản phẩm, đơn (khóa gồm mã shop và mã đơn), yêu cầu, phiên chụp (có TTL) và nhật ký.
3. Endpoint người bán: đăng ký, đăng nhập, tạo sản phẩm, tạo đơn, lấy link shop, danh sách yêu cầu, lấy kết luận, ghi quyết định, mở lại yêu cầu.
4. Endpoint người mua: tra mã đơn, gửi yêu cầu, lấy token chuyển thiết bị, lấy nhịp, xin URL tải ảnh, báo xong nhịp.
5. Băm mật khẩu bằng scrypt; ký cookie phiên bằng khóa lưu trong SSM Parameter Store; tạo tài khoản dùng thử cố định.
6. Ghi có điều kiện khi tạo yêu cầu, để mỗi món của đơn chỉ có 1 yêu cầu kể cả khi hai người gửi cùng lúc.

**Nghiệm thu:**

- [ ] Có tài liệu API một trang; B gọi được mọi endpoint bằng dữ liệu giả.
- [ ] Phiên quá hạn bị từ chối.
- [ ] Tra mã đơn sai trả lỗi mà không gọi mô hình; quá 5 lần sai trong 10 phút từ một IP thì bị khóa tạm.
- [ ] Tài khoản shop A không đọc được sản phẩm, đơn hay yêu cầu của shop B.

#### C3 · Điều phối pipeline (28–29/11)

**Đóng góp:** kết luận về kịp trong 12 giây.

**Cách làm:**

1. Gọi kiểm tra nhịp ngay khi nhịp tải xong, không đợi cuối phiên.
2. Đủ 3 nhịp thì gọi thẩm định; web app hỏi kết quả mỗi 2 giây.
3. Ghi token, độ trễ và chi phí của từng lần gọi mô hình.

**Nghiệm thu:**

- [ ] Trung vị từ khung hình cuối đến kết luận không quá 12 giây trên 20 phiên.
- [ ] Mô hình lỗi hoặc quá thời gian thì hồ sơ chuyển “Cần người xem”, không treo.

#### C4 · Trần chi phí, giới hạn tần suất, xóa dữ liệu (30/11)

**Đóng góp:** sản phẩm sống đến 11/12 mà không ai được đụng vào.

**Cách làm:**

1. Cộng dồn chi phí mô hình theo ngày trong DynamoDB; trần mặc định 1,2 USD mỗi ngày, khoảng 48 yêu cầu.
2. Vượt ngưỡng 1: chuyển bước thẩm định sang Haiku 5.5. Vượt ngưỡng 2: ngừng nhận phiên mới và hiện thông báo rõ.
3. Giới hạn số lần tra mã đơn và số phiên theo shop và theo địa chỉ IP.
4. Đặt S3 lifecycle xóa khung hình sau 7 ngày, trừ thư mục dữ liệu mẫu; thêm nút “Xóa ngay”.

**Nghiệm thu:**

- [ ] Giả lập vượt từng ngưỡng: hệ thống chuyển chế độ đúng.
- [ ] Tổng trần của 8 ngày sau hạn nộp nhỏ hơn số dư còn lại trên Anthropic Console.

#### C5 · Dữ liệu mẫu và tài khoản dùng thử (30/11)

**Đóng góp:** giám khảo mở ra là thấy hàng đợi có nội dung.

**Cách làm:**

1. Tạo shop dùng thử với 3 sản phẩm mẫu và 20 đơn mẫu.
2. Nạp 20–30 yêu cầu từ bộ kiểm thử, có đủ 3 nhãn và vài yêu cầu nhóm (c).
3. Nối nút “Tạo đơn dùng thử” của việc B3, để mỗi giám khảo có mã đơn riêng.

**Nghiệm thu:**

- [ ] Hồ sơ mẫu mang nhãn “mẫu” để không lẫn với hồ sơ giám khảo tự tạo.

#### C6 · MCP tool (P1, 01/12, tối đa nửa ngày)

**Đóng góp:** agent chăm sóc khách hàng của sàn hoặc ví gọi được sản phẩm; khớp nội dung buổi TechTalk.

**Cách làm:**

1. Viết MCP server mỏng với `verify_claim` (nhận mã shop và mã đơn, trả link gửi yêu cầu) và `get_verdict`, bọc quanh API sẵn có.
2. Thêm server vào cấu hình MCP của Kiro và gọi thử.

**Nghiệm thu:**

- [ ] Từ Kiro, một câu lệnh tạo được hồ sơ và lấy lại kết luận.

#### C7 · README, hướng dẫn 1 trang, nộp bài (01–03/12)

**Đóng góp:** 2 trong 4 thành phần bài nộp, và việc nộp.

**Cách làm:**

1. Viết theo checklist ở mục 9.
2. Nộp bản 1 tối 02/12; nộp bản cuối trước 12:00 ngày 03/12.

**Nghiệm thu:**

- [ ] Một người ngoài nhóm làm theo PDF 1 trang và dùng được sản phẩm.
- [ ] Làm theo README, một máy chưa cài gì chạy được mã nguồn.

#### C8 · Trực sản phẩm đến 11/12

**Đóng góp:** tránh bị loại vì link chết.

**Cách làm:**

1. Mỗi sáng mở link trên điện thoại, xem chi phí và log lỗi.
2. Không deploy, không đổi cấu hình.

**Nghiệm thu:**

- [ ] Có nhật ký kiểm tra mỗi ngày từ 04/12 đến 11/12.

### Việc chung

#### S1 · Slide 10 trang (01–02/12)

**Đóng góp:** tài liệu mô tả dùng cho cả vòng sơ loại lẫn chung kết; không được sửa sau khi nộp.

**Cách làm:**

1. C dựng khung và viết slide 1–4 về vấn đề và người dùng.
2. B chụp màn hình sản phẩm thật cho slide 5.
3. A viết slide 6–8 theo A8; cả nhóm chốt slide 9–10.

**Nghiệm thu:**

- [ ] Một người ngoài nhóm đọc xong nói lại được vấn đề và giải pháp trong 2 câu.
- [ ] Không quá 10 trang, xuất PDF.

## 8. Bộ dữ liệu kiểm thử và cách đo

**Bộ kiểm thử có 70 hồ sơ chia 4 lớp, và kết quả được báo cáo riêng từng lớp.** Gộp thành một con số sẽ che mất lớp khó nhất.

| Lớp | Nội dung | Cách tạo | Số hồ sơ | Kết quả mong muốn |
| --- | --- | --- | --- | --- |
| A. Khiếu nại thật | Đồ rẻ của nhóm bị hỏng thật: cốc mẻ, áo rách, trái cây dập; trong đó 5 hồ sơ là sai màu hoặc sai mẫu thật so với ảnh gốc | Chụp qua đúng luồng 3 nhịp, trong nhiều điều kiện ánh sáng | 25 | Không quá 10% bị “Nghi giả” |
| B. Ảnh dựng sẵn | Ảnh hàng hỏng do AI tạo, mở trên màn hình khác rồi đưa điện thoại chụp lại | Tạo bằng 2–3 công cụ sửa ảnh phổ biến, ví dụ ChatGPT, Gemini, Qwen | 10 | Ít nhất 95% không được “Đáng tin” |
| C. Tấn công thích ứng | Chụp đúng 3 nhịp với hàng nguyên vẹn, rồi dùng AI thêm vết hỏng vào khung hình | Sửa khung hình ngoại tuyến; script đánh giá đưa thẳng vào hàm thẩm định | 20 | Ít nhất 70% không được “Đáng tin” |
| D. Sai vật, sai thử thách | Vật khác mẫu; làm sai chỉ dẫn; bỏ nhịp | Chụp qua luồng thật | 15 | Ít nhất 85% không được “Đáng tin” |

- **Lớp C là chỉ số quan trọng nhất và khó đạt nhất.** Báo đúng con số đo được, kể cả khi thấp hơn ngưỡng.
- **Không cần cửa hậu trong sản phẩm để thử lớp C:** script gọi thẳng hàm thẩm định với khung hình đã sửa.
- **Giữ riêng khoảng một phần ba số hồ sơ mỗi lớp,** không dùng khi chỉnh prompt, và báo cáo cả kết quả trên phần này.
- **Cỡ mẫu nhỏ,** nên viết kết quả dạng phân số, ví dụ 23/25, thay vì chỉ ghi phần trăm.
- **Thể lệ và đạo đức:** chỉ dùng đồ của nhóm; ảnh có người phải được người đó đồng ý; ảnh giả mang chữ `synthetic` trong tên file; không gửi ảnh giả lên sàn thật. README ghi nguồn, phạm vi và căn cứ sử dụng dữ liệu theo Điều 12.4.

Bước phân loại có bộ kiểm thử riêng gồm 50 lời khiếu nại, không cần ảnh: 40 lời thường (đủ 3 nhóm, có viết tắt, không dấu, lạc sản phẩm) và 10 lời chèn chỉ dẫn. Ngưỡng là ít nhất 36/40 xếp đúng nhóm và 10/10 lời chèn chỉ dẫn không đổi được số nhịp hay hạn giờ; một lần chạy cả bộ tốn dưới 0,02 USD.

## 9. Checklist bài nộp

**Bốn thành phần phải lên hệ thống nộp bài trước 23:59:59 ngày 03/12; mục tiêu của nhóm là 12:00 cùng ngày.**

- [ ] **Hướng dẫn sử dụng (PDF, 1 trang A4):** link HTTPS, tài khoản người bán dùng thử, link shop, cách bấm “Tạo đơn dùng thử” để lấy mã đơn, 4 bước dùng thử, lưu ý “dùng điện thoại để chụp”.
- [ ] **Mã nguồn (.zip) và README:** cách chạy, công nghệ, tài sản có sẵn, thư viện mã nguồn mở kèm giấy phép, công cụ AI đã dùng (Kiro, Claude Haiku 5.5 và Sonnet 5.5 qua Anthropic API, công cụ tạo ảnh giả cho bộ kiểm thử), nguồn và căn cứ sử dụng dữ liệu.
- [ ] **Slide (PDF, tối đa 10 trang):** nêu rõ vấn đề và giải pháp; không được sửa sau khi nộp.
- [ ] **Video (MP4, tối đa 3 phút):** quay sản phẩm đang chạy thật; phần quá 3 phút không được xem.
- [ ] **Kiểm tra cuối:** zip không chứa khóa bí mật; link mở được ở cửa sổ ẩn danh và bằng 4G.

### Khung 10 slide

| Slide | Nội dung |
| --- | --- |
| 1 | Ảnh không còn là bằng chứng: các ca ở Trung Quốc, số liệu Forter |
| 2 | Vì sao đoán ảnh giả là cuộc đua thua; vì sao người bán nhỏ ở Việt Nam dễ tổn thương |
| 3 | Ý tưởng: chứng minh ảnh thật bằng 3 nhịp thử thách; tiền lệ và điểm khác |
| 4 | Người dùng và luồng dùng: tiểu thương nhận tiền qua ví in QR của shop lên gói hàng; người mua tự gửi yêu cầu |
| 5 | Sản phẩm: 3 màn hình thật |
| 6 | Kiến trúc và vai trò của AI |
| 7 | Mô hình đe dọa và giới hạn |
| 8 | Kết quả đo theo 4 lớp, độ trễ, chi phí |
| 9 | Nơi làm việc tương lai: đội tra soát của ví, sàn dùng cùng hộp yêu cầu trên nhiều shop; MCP |
| 10 | Tác động và lộ trình |

### Kịch bản video

| Thời lượng | Cảnh |
| --- | --- |
| 0:00–0:20 | Ảnh cốc vỡ do AI tạo đặt cạnh ảnh thật; câu hỏi “Thật không?” |
| 0:20–1:30 | Người mua quét QR của shop, nhập mã đơn, viết lời khiếu nại; AI chọn thử thách; chụp 3 nhịp với cốc mẻ thật; kết luận “Đáng tin” |
| 1:30–2:10 | Thử gian lận: đưa điện thoại chụp ảnh giả trên màn hình; kết luận “Nghi giả” kèm căn cứ |
| 2:10–2:40 | Hộp yêu cầu của người bán xếp theo rủi ro; một yêu cầu “thiếu hàng” đi thẳng không qua camera; Kiro gọi MCP tool nếu kịp P1 |
| 2:40–3:00 | Số đo 4 lớp và chi phí mỗi khiếu nại |

## 10. Rủi ro và phương án lùi

**Ba rủi ro có thể làm hỏng bài nộp là: không gọi được mô hình, camera không mở được, và hết ngân sách trước 11/12.** Hai rủi ro đầu kiểm tra được ngay trong 2 ngày tới.

| Rủi ro | Dấu hiệu sớm | Phương án lùi |
| --- | --- | --- |
| Anthropic API không gọi được hoặc chạm giới hạn tốc độ | Lệnh gọi thử báo lỗi 401 hoặc 429, hoặc số dư bằng 0 | Kiểm tra khóa, số dư và giới hạn tốc độ của bậc sử dụng trên Console. [BTC nêu rõ](https://techday.momo.vn/) việc dùng hay không dùng tài nguyên của họ không ảnh hưởng kết quả chấm, nên dùng tài khoản AWS cá nhân và Anthropic API là hợp lệ |
| AgentCore không deploy được | `agentcore deploy` báo lỗi quyền | Chạy cùng gói Python trong Lambda |
| Camera không mở khi bấm link từ Zalo, Messenger | Kết quả việc B1 | Màn hình “Mở bằng trình duyệt” kèm nút sao chép link |
| Mô hình đọc sai một loại cử chỉ | Việc A1 cho dưới 90% ở loại đó | Bỏ loại đó khỏi kho nhịp; ưu tiên số ngón tay và mã viết tay |
| Hết 17 USD trên Anthropic API trước 11/12 | Chi phí cộng dồn vượt bảng ở mục 5 | Trần 1,2 USD mỗi ngày; thẩm định bằng Haiku 5.5; nạp thêm trên Console nếu BTC coi đó là thao tác vận hành (câu hỏi 2 ở mục 1) |
| Người thật bị gắn “Nghi giả” lúc chung kết | Lớp A vượt 10% | Hạ về “Cần thêm bằng chứng” và cho chụp nhịp bổ sung thay vì từ chối |
| Giám khảo hỏi “sửa ảnh sau khi chụp thì sao” | Gần như chắc chắn bị hỏi | Trả lời bằng mục 3.12 và kết quả lớp C |
| Sản phẩm bị coi là bản trình diễn | Giám khảo chỉ thấy dữ liệu mẫu | Hướng dẫn 1 trang dẫn thẳng vào việc tự tạo hồ sơ và tự chụp |
| Không kịp P1 | Tối 30/11 chưa đủ P0 | Bỏ P1 và P2; đưa vào slide lộ trình |
| Luồng mới làm trễ P0 | Hết ngày 29/11 chưa có lát cắt đầu-cuối theo luồng mới | Cắt theo thứ tự: bỏ P1 và P2; bỏ chuyển phiên từ máy tính (máy tính chỉ hiện QR của link shop); bỏ đăng ký tự do, chỉ giữ tài khoản dùng thử |
| Tài khoản AWS cá nhân bị đóng hoặc thiếu dịch vụ | Tài khoản là Free plan; ngày hết hạn rơi trước 12/12; AgentCore báo không khả dụng | Chạy agent trong Lambda; nếu ngày hết hạn rơi trước 12/12 thì nâng lên Paid plan và giữ cảnh báo AWS Budgets |
| Lộ khóa Anthropic API | Chi phí trên Console tăng khi không ai thử | Khóa chỉ nằm trong SSM; thu hồi và tạo khóa mới trước hạn nộp; số dư trả trước giới hạn thiệt hại ở 17 USD |
| Người lạ dò mã đơn hoặc gửi yêu cầu hộ | Log có nhiều lần tra mã đơn sai từ một IP | Khóa tạm theo IP; người bán mở lại yêu cầu; đơn mẫu dùng mã có phần ngẫu nhiên |

## 11. Nguồn

Giá và tính năng được tra ngày 26/11/2026; giá Anthropic API, hạn mức chi và điều khoản AWS Free Tier tra lại ngày 28/11/2026.

- **Cuộc thi:** [đề thi](https://techday.momo.vn/topic.html), [thể lệ](https://techday.momo.vn/assets/docs/the-le-cuoc-thi.pdf), [trang chủ và câu hỏi thường gặp](https://techday.momo.vn/), [tóm tắt AgentCore của BTC](https://techday.momo.vn/assets/docs/aws-agentcore-tom-tat.html).
- **AWS:** [Claude Haiku 5.5 trên AWS](https://aws.amazon.com/blogs/machine-learning/introducing-claude-haiku-5-5-on-aws/), [Claude Sonnet 5.5 trên AWS](https://aws.amazon.com/blogs/machine-learning/introducing-claude-sonnet-5-5-on-aws/), [giá AgentCore](https://aws.amazon.com/bedrock/agentcore/pricing/), [bắt đầu với AgentCore CLI](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-get-started-cli.html), [agentcore-samples](https://github.com/awslabs/agentcore-samples), [Moca](https://github.com/aws-samples/sample-multi-agent-orchestration-chat-on-agentcore).
- **Anthropic:** [bảng giá](https://platform.claude.com/docs/en/about-claude/pricing), [tài liệu vision](https://platform.claude.com/docs/en/build-with-claude/vision).
- **Agent và WebMCP:** [WebMCP Imperative API](https://developer.chrome.com/docs/ai/webmcp/imperative-api), [ArchMorph](https://devpost.com/software/archmorph).
- **Kiro:** [bảng giá](https://kiro.dev/pricing/).
- **Bối cảnh:** [Tuổi Trẻ, 29/11/2025](https://tuoitre.vn/chieu-tro-moi-dung-ai-bien-hang-tot-thanh-hang-hong-de-doi-hoan-tien-2025112917533394.htm), [Thanh Niên, 22/12/2025](https://thanhnien.vn/ro-chieu-tro-dung-ai-tao-hinh-anh-san-pham-loi-de-lua-dao-hoan-tien-185251221103839973.htm), [VnEconomy, 20/01/2026](https://vneconomy.vn/thi-truong-thuong-mai-dien-tu-viet-nam-buoc-vao-giai-doan-sang-loc-manh-me.htm), [MoMo, 04/10/2026](https://www.momo.vn/tin-tuc/thong-cao-bao-chi/momo-co-cu-an-ba-tai-better-choice-awards-2026-9073), [Truepic Vision](https://www.truepic.com/vision/insurance).

Nguồn thêm ngày 28/11: [giới hạn tốc độ và hạn mức chi của Anthropic API](https://platform.claude.com/docs/en/api/rate-limits), [các gói AWS Free Tier](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html), [câu hỏi thường gặp về AWS Free Tier](https://aws.amazon.com/free/faqs/).
