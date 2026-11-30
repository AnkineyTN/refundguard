# C2a · Báo cáo

Nhánh: `worktree-agent-a2fc8b902814db500` (nhánh của worktree được giao; không đổi tên, không push).

## Review vòng 1 (REQUEST_CHANGES): đã sửa

1. **Đăng xuất cần phiên hợp lệ** (`api.md` mục 5: "mọi endpoint trừ đăng ký và đăng nhập cần cookie"). `logout` gọi `require_seller(request)` trước khi xóa cookie; thiếu cookie, cookie hỏng, hết hạn, ký sai hay loại `buyer` thì `401 unauthenticated` và không có `Set-Cookie`. Nhờ vậy một trang ở site khác không đăng xuất cưỡng bức được: form POST chéo site không mang cookie `SameSite=Lax`, nên nhận 401 và cookie vẫn nguyên. Test sửa: `test_seller_session.py` (test "xóa cookie cả khi không có phiên" thành `test_logout_without_a_valid_session_is_401_and_clears_nothing`, thêm `test_a_cross_site_form_post_cannot_log_a_seller_out`; test `Path` dùng cookie hợp lệ), `test_seller_privacy.py` (thiếu cookie thì 401 không cần khóa; có cookie mà không có khóa thì 500), `test_seller_validation.py` (401 mà không gọi AWS).
2. **Khóa ký là 32 byte giải mã từ base64** (`infra.md` mục 6: "32 byte ngẫu nhiên, base64"). Giá trị SSM được cắt khoảng trắng hai đầu, giải mã bằng `base64.b64decode(..., validate=True)` và phải ra đúng 32 byte; khóa HMAC của cookie, `phone_hash` và `ip_hash` là 32 byte đó. Sai base64, sai độ dài, dạng URL-safe hay thiếu đệm `=`, hoặc một cụm từ dài thì `SigningKeyError` (`500 internal_error`); thông báo chỉ nói "cần base64 của đúng 32 byte", không nhắc giá trị hay độ dài đã thấy, và không có `__cause__`. `TEST_SESSION_KEY` trong `conftest.py` là base64 của 32 byte; fixture `session_key` trả 32 byte đã giải mã. Test mới: chuỗi không phải base64, giải mã ra 16, 31, 33 và 64 byte, URL-safe, thiếu đệm, có dấu cách ở giữa, ký tự thừa sau đệm, không phải ASCII, cụm từ 46 ký tự (15 ca), cùng test HMAC dùng đúng 32 byte chứ không phải chuỗi trong SSM.

## CR-1: email người bán (sau khi hợp đồng T02 vào `main`)

Nhánh đã có `main` (PR #6), nên `app/schemas/generated.py` có `email` ở `SellerRegisterRequest` và `SellerProfile`. Chỉ làm đúng phần email; các thay đổi khác của T02 (giá, `item_id`, `buyer_email`...) thuộc C2b và C2c, không đụng.

1. **Đăng ký nhận `email`** (bắt buộc), theo `common.schema.json#/$defs/email`: chữ thường, 6 đến 254 ký tự, một `@`, miền có dấu chấm. Model sinh ra kiểm; thiếu, chữ hoa, sai dạng, quá ngắn hoặc quá dài, không phải chuỗi thì `400 validation_failed` với `details.fields` có `email`, không nhắc lại giá trị. API không tự hạ chữ thường hộ người gọi. API không cắt khoảng trắng ở email: schema không cho dấu cách trong địa chỉ và web cắt trước khi gửi (`api.md` mục 1), nên `" a@b.vn "` là 400 như mọi body sai schema. *(Điều phối sửa khi gộp, theo review vòng 2: bản của thẻ cắt khoảng trắng trước khi kiểm schema; đã bỏ lớp `RegisterBody`, `register` dùng thẳng `SellerRegisterRequest`.)*
2. **Lưu** ở bảng `accounts`, thuộc tính `email` (`data.md`), không ở `shops`, `counters` hay payload cookie. Không duy nhất (một người có thể có hai shop cùng địa chỉ) và không dùng để đăng nhập: đăng nhập vẫn bằng số điện thoại; body đăng nhập có `email`, hoặc đưa email vào ô `phone`, đều `400`.
3. **`SellerProfile.email`** có ở đăng ký (từ body), đăng nhập và `me` (từ hàng `accounts`); `shop-link` không có dữ liệu cá nhân nào. Shop A không thấy email của shop B.
4. **Dữ liệu cá nhân:** email không vào log hay body lỗi (có test với email hợp lệ, email bị từ chối, lỗi bất ngờ trong route có email trong thông điệp). Hàng `accounts` thiếu `email` (dữ liệu cũ) thì cả `login` lẫn `me` báo lỗi `500`, vì `SellerProfile.email` là bắt buộc (có test ở `test_seller_login.py` và `test_seller_session.py`); chưa có hàng nào như vậy ngoài test. Nếu sau này có thì backfill dữ liệu, không thêm nhánh dự phòng trong code.
5. **Test:** helper `register_body` và `make_seller` có `email` (mỗi số điện thoại quen dùng một địa chỉ riêng, để hai người bán trong một test không trùng email); `test_seller_validation.py` thêm 22 ca email sai và 3 ca đăng nhập; `test_seller_register.py` thêm kiểm lưu đúng chỗ, khoảng trắng quanh email bị từ chối (3 ca), email dài 6 và 254 ký tự được nhận, không duy nhất, không đổi khi trùng số điện thoại, không nằm ở nơi khác; `test_seller_login.py` và `test_seller_session.py` kiểm email trong hồ sơ; `test_seller_privacy.py` thêm email vào danh sách thứ không được lộ.

## Đã làm gì

1. `app/session.py`: cookie phiên ký HMAC viết dạng chung, `issue(typ, claims, ...)` và `read(value, typ=...)` với `typ` là `seller` hoặc `buyer` (C2c dùng lại cho `tk_buyer`). Sai chữ ký, sai `typ` hoặc `v`, hết hạn, hỏng định dạng, base64 không chuẩn: cùng một `401 unauthenticated`. `require_seller(request)` lấy `shop_id` từ cookie; mọi route người bán trừ đăng ký và đăng nhập (kể cả đăng xuất) bắt đầu bằng nó, không route nào đọc `shop_id` từ body hay URL.
2. `app/signing_key.py`: khóa ký đọc từ SSM (`GetParameter`, `WithDecryption=True`, tên theo `SESSION_KEY_PARAM`), là base64 của đúng 32 byte, giữ trong bộ nhớ cả vòng đời container. Thiếu, sai base64, không ra đúng 32 byte hoặc lỗi AWS thì `500 internal_error`; không có khóa mặc định; khóa không vào log.
3. `app/crypto.py`: scrypt (n=2^14, r=8, p=1, dklen=32, muối 16 byte) lưu dạng `scrypt$16384$8$1$<salt>$<hash>`; chỉ nhận đúng các tham số đó khi kiểm; hash giả cho số chưa đăng ký; `keyed_hash` là HMAC-SHA256 rút gọn 32 hex.
4. `app/accounts.py`: đăng ký là một `TransactWriteItems` (Put `accounts` và Put `shops`, đều `attribute_not_exists`); `shop_id` 8 ký tự từ `secrets`, trùng thì sinh lại; trùng số điện thoại thì `409 phone_taken`, không để lại `shops` mồ côi; hàng `accounts` có `email`.
5. `app/login_guard.py`: bộ đếm `login_fail#<phone_hash>` (`count`, `locked_until`, `ttl`), cộng bằng `ADD` nguyên tử, đếm trước khi kiểm mật khẩu để các yêu cầu chồng nhau không vượt 5 lần kiểm; lần sai thứ 5 là `429 login_locked` kèm `retry_after_s`, kéo dài 15 phút; số chưa đăng ký bị đếm y hệt; item hết hạn mà DynamoDB chưa xóa bị bỏ qua.
6. `app/routes/seller.py`: 5 endpoint của `api.md` mục 5 (đăng ký, đăng nhập, đăng xuất, `me`, `shop-link`); `shop_url` là `{PUBLIC_BASE_URL}/s/{shop_id}`; hồ sơ có `email`.
7. `app/clock.py` (đồng hồ test thay được), thêm 4 hàm lỗi vào `errors.py` và `new_shop_id()` vào `ids.py`.
8. Hạ tầng test cho C2b và C2c dùng lại: fixture `session_key` (khóa trong SSM của moto) và `fake_clock`, helper `make_seller()` (dựng người bán đã đăng nhập mà không chạy scrypt), kết quả scrypt được nhớ trong test.

## File đã sửa

Tất cả nằm trong `services/api/` (không đụng `app/schemas/generated.py`), cộng báo cáo này:

- Cấu hình: `pyproject.toml` (thêm extra `ssm` cho `moto` và `boto3-stubs`), `uv.lock` (chỉ thêm `mypy-boto3-ssm` và các extra).
- Mã mới: `app/{accounts,clock,crypto,login_guard,session,signing_key}.py`, `app/routes/seller.py`.
- Mã sửa: `app/errors.py` (thêm `unauthenticated`, `invalid_credentials`, `login_locked`, `phone_taken`), `app/ids.py` (`SHOP_ID_ALPHABET`, `new_shop_id`), `app/routes/__init__.py` (nạp router người bán).
- Test mới: `tests/{fake_clock,seller_helpers}.py` và `tests/test_{clock,crypto,session,signing_key,seller_validation,seller_register,seller_login,seller_session,seller_privacy}.py`.
- Test sửa: `tests/conftest.py` (fixture `session_key`, `fake_clock`; xóa bộ nhớ đệm khóa ký giữa các test; nhớ kết quả scrypt), `tests/test_ids.py` (thêm test `new_shop_id`).
- `tasks/C2a.report.md`

Không sửa `contracts/`, `docs/`, `services/ai/`, `AGENTS.md`, `tasks/BOARD.md`.

## Lệnh kiểm thử đã chạy và kết quả

Lệnh của thẻ:

```
cd services/api && uv sync && uv run pytest -q && uv run ruff check . && uv run mypy app
762 passed in 77.82s (0:01:17)
All checks passed!
Success: no issues found in 22 source files
```

762 test = 711 của lần chạy trước CR-1, cộng 39 test mới của CR-1, cộng 12 test sinh từ các ví dụ hợp đồng mới của T02 (ví dụ hợp lệ từ 44 lên 50, các test ví dụ chạy trên từng file). Không sửa test nào của T00 ngoài `conftest.py` và `test_ids.py`. Thời gian chạy: 72 đến 90 giây khi máy rảnh, tới 179 giây khi máy chạy các việc khác song song.

Chạy thêm: `uv run ruff format --check .` (53 file đã đúng định dạng), `uv run mypy app tests` (54 file, sạch), `uv sync --locked` (lock khớp `pyproject.toml`; CI dùng `uv sync --frozen`).

Kiểm độ nhạy của test: 24 đột biến có chủ đích trong `app/`, mỗi lần một lỗi, chạy các test liên quan: so chữ ký cookie bằng `!=`; bỏ kiểm `typ`; bỏ kiểm `v`; bỏ kiểm `exp`; `exp == now` vẫn hợp lệ; bỏ kiểm chữ ký; nhận base64 không chuẩn; so mật khẩu bằng `==`; bỏ NFKC; tin tham số scrypt lưu sẵn; khóa ký chỉ cần 1 byte; số chưa đăng ký không chạy scrypt; bỏ cổng `count < 5`; không bỏ qua bộ đếm cũ; khóa ở lần sai thứ 6; đăng nhập đúng không xóa bộ đếm; khóa 10 phút; đọc khóa ký sau khi đã ghi `accounts`; lưu mật khẩu thô; trùng số điện thoại bị thử lại thay vì `409`; bỏ bảo vệ trùng `shop_id`; `me` tin `shop_id` trong query; đăng xuất xóa cookie ở `Path` khác; phiên 30 ngày. Cả 24 bị test bắt. Sau review, thêm 9 đột biến cho hai thay đổi (đăng xuất không cần phiên; đăng xuất chỉ kiểm khi có cookie; đăng xuất kiểm rồi vẫn xóa cookie khi 401; giải mã base64 không `validate`; nhận khóa từ 16 byte; coi 16 byte là đúng cỡ; dùng chuỗi trong SSM làm khóa HMAC; thông báo lỗi kèm giá trị; không cắt khoảng trắng): cả 9 bị bắt. Với CR-1, thêm 7 đột biến (không ghi `email` vào `accounts`; ghi cả vào `shops`; hồ sơ trả một địa chỉ cố định; không cắt khoảng trắng; tự hạ chữ thường thay vì từ chối chữ hoa; đăng ký ghi email vào log; trả địa chỉ cố định ở phản hồi đăng ký): cả 7 bị bắt. Mã được khôi phục sau mỗi đột biến và đối chiếu từng byte với bản sao lưu.

## Tiêu chí nghiệm thu

- [x] **Đăng ký:** 201 và body khớp `bundle.schema.json#/$defs/seller_profile` (jsonschema, có `email`); `Set-Cookie: tk_seller` có `HttpOnly; Secure; SameSite=Lax; Path=/api/seller; Max-Age=604800`; giá trị cookie được tính lại trong test bằng HMAC viết riêng, không gọi mã của app; `accounts` (kèm `email`) và `shops` có đúng các cột của `data.md`; `password_hash` khớp `scrypt$16384$8$1$...` và tính lại được bằng `hashlib.scrypt`, không phải mật khẩu thô (`tests/test_seller_register.py`).
- [x] **Đăng ký trùng số điện thoại:** `409 phone_taken`, không cookie, `shops` và `accounts` vẫn một dòng, mật khẩu của tài khoản đầu không đổi; khi cả `shop_id` cũng trùng vẫn báo `phone_taken`; lỗi giao dịch không phải điều kiện (xung đột) được thử lại, không bị báo nhầm là trùng.
- [x] **Đăng nhập** (`tests/test_seller_login.py`): đúng thì 200 kèm cookie; sai số và sai mật khẩu cho cùng một body 401 `invalid_credentials`, từng byte; lần sai thứ 5 là `429 login_locked` với `retry_after_s` 900, đếm lùi đúng; đúng mật khẩu trong lúc khóa vẫn 429; đồng hồ giả tiến 15 phút (900 s, không phải 899) thì đăng nhập lại được; số chưa đăng ký chạy scrypt đúng một lần; số chưa đăng ký cũng bị khóa y hệt; đăng nhập đúng xóa bộ đếm.
- [x] **Email (CR-1):** đăng ký có `email` bắt buộc, chữ thường, tối đa 254 ký tự theo pattern của `common.schema.json`; thiếu, chữ hoa, sai dạng, quá ngắn hoặc dài, sai kiểu, hoặc có khoảng trắng hai đầu thì `400 validation_failed`; lưu ở `accounts.email`; `SellerProfile.email` có ở đăng ký, đăng nhập và `me` và đúng của tài khoản đó; không dùng để đăng nhập; không vào log hay body lỗi (`tests/test_seller_validation.py`, `test_seller_register.py`, `test_seller_login.py`, `test_seller_session.py`, `test_seller_privacy.py`).
- [x] **`GET /api/seller/me` và `GET /api/seller/shop-link`:** 200 với cookie đúng, khớp `seller_profile` (kèm `email`) và `shop_link`. `401 unauthenticated` khi thiếu cookie, hết hạn (đúng tại `exp`), đổi `shop_id` trong payload giữ chữ ký cũ, sai chữ ký (5 kiểu), cookie loại `buyer` ký đúng, payload sai `v` hoặc thiếu `exp` hoặc `shop_id` sai dạng, rác, và cookie của shop không còn trong bảng (`tests/test_seller_session.py`, `tests/test_session.py`).
- [x] **Shop A không đọc được shop B:** mỗi cookie chỉ ra đúng hồ sơ và link của shop mình; `shop_id` trong query, header hay body bị bỏ qua; không route `/api/seller/...` nào có tham số đường dẫn nhắc tới shop; hai model request không có trường `shop_id`.
- [x] **Đăng xuất:** có phiên hợp lệ thì 204, body rỗng, `Set-Cookie: tk_seller=; Max-Age=0; ...; Path=/api/seller` cùng thuộc tính và cùng `Path` với lúc cấp. Không có phiên hợp lệ (thiếu, rác, ký sai, hết hạn, loại `buyer`, form POST chéo site không mang cookie) thì `401 unauthenticated` và không có `Set-Cookie`.
- [x] **Log và body lỗi không chứa mật khẩu, số điện thoại, email, khóa ký hay giá trị cookie:** test chạy đủ luồng (đăng ký, trùng số, sai mật khẩu, khóa, mở khóa, `me`, đăng xuất, body sai, lỗi bất ngờ trong route, lỗi DynamoDB) với `caplog` ở DEBUG cho logger `app` và WARNING cho gốc, rồi tìm từng giá trị nhạy cảm trong log và trong mọi body lỗi.
- [x] **Không đọc được khóa ký từ SSM:** khi không có tham số, đăng ký, đăng nhập, `me` và `logout` kèm cookie đều `500 internal_error`; `AccessDenied`, giá trị rỗng, giá trị không phải base64 của đúng 32 byte cũng cho 500. Không cookie nào được ký; đăng ký không tạo `accounts` hay `shops`; đăng nhập không đếm lần thử và không kiểm mật khẩu; lần đọc lỗi không bị nhớ lại, lần sau đọc lại SSM; log ghi `SigningKeyError` kèm mã lỗi AWS và không có khóa. Không có cookie thì `me` vẫn trả 401 mà không cần khóa.

Ý chưa đạt: không có. Chưa chạy trên bản deploy (người deploy, thuộc C1b).

## Cần điều phối quyết định

1. **Các chỗ hợp đồng chưa nói rõ, tôi chọn như sau** (`docs/` ngoài phạm vi thẻ nên chưa sửa; nên ghi vào `api.md`, `data.md`, `infra.md`):
   - `exp` của cookie là epoch giây, số nguyên. `locked_until` là epoch giây, số nguyên, cùng đơn vị với `ttl`. base64url không đệm `=`.
   - **"Từ lần sai thứ 5: 429"** tôi hiểu là chính lần sai thứ 5 đã nhận 429 (bốn lần đầu 401). Lần thứ 5 mà đúng mật khẩu thì vẫn đăng nhập được.
2. **Bộ đếm đếm lần thử trước khi kiểm mật khẩu** (đặt chỗ bằng `ADD` có điều kiện `count < 5`), đúng mật khẩu thì xóa bộ đếm. Trạng thái nhìn từ ngoài giống mô tả của thẻ; điểm khác là lúc một lần thử đang được kiểm thì `count` đã tính nó. Lý do: scrypt mất 100 ms trở lên, đếm sau khi kiểm thì một loạt đoán song song đều chạy xong trước khi lần sai đầu được ghi; đếm trước thì tối đa 5 mật khẩu được kiểm mỗi cửa sổ, dù yêu cầu chồng nhau (có test). Nếu muốn đúng nghĩa đen "đếm lần sai" thì phải bỏ đặc tính này.
3. **Giới hạn của phiên không trạng thái:** đăng xuất chỉ xóa cookie ở trình duyệt; cookie bị lấy cắp vẫn dùng được tới hết 7 ngày, và đổi khóa trong SSM sẽ đăng xuất mọi người (kể cả phiên người mua). Chấp nhận được cho MVP; slide hoặc README đừng nói là "thu hồi phiên".
4. **Ba chỗ tôi chặt hơn hợp đồng**, đều không đổi dữ liệu trao đổi: mật khẩu được chuẩn hóa NFKC trước khi băm (cùng một mật khẩu tiếng Việt gõ ở điện thoại và ở laptop có thể ra hai dạng ký tự khác nhau; nếu không chuẩn hóa thì lần gõ đúng bị tính là sai và dẫn tới khóa 15 phút); họ tên và tên shop bị cắt khoảng trắng hai đầu, và chỉ toàn khoảng trắng thì `400 validation_failed` (trang người mua chỉ hiện `shop_name`); `me` và `shop-link` trả 401 khi cookie ký đúng nhưng shop không còn trong bảng.
5. **[Đã xử lý khi gộp: bỏ việc cắt khoảng trắng, theo cách thứ hai dưới đây.]** Email được cắt khoảng trắng hai đầu trước khi kiểm schema, theo lời giao ("như các trường tên"). Schema không cho dấu cách trong địa chỉ và `api.md` mục 1 nói web cắt trước khi gửi, nên API nhận cả `" a@b.vn "` là rộng hơn schema một chút (chữ hoa vẫn bị từ chối, không tự hạ chữ thường). Muốn đúng schema tuyệt đối thì bỏ lớp `RegisterBody` trong `app/routes/seller.py` (dùng thẳng `SellerRegisterRequest`) và đổi `test_surrounding_whitespace_on_the_email_is_trimmed_like_the_names` thành kỳ vọng `400`.
6. **`phone_taken` cho biết một số đã đăng ký chưa** (hợp đồng yêu cầu như vậy) và `register` chưa có giới hạn tần suất. Nếu muốn chặn dò số thì thêm vào C4.
7. **Cả bộ test chạy từ khoảng 70 đến 90 giây (máy rảnh) tới khoảng 180 giây (máy đang chạy việc khác)**, chủ yếu vì mỗi test dùng `moto` dựng lại client boto3 (`db.reset_cache()` trong `conftest.py` của T00, khoảng 0,3 đến 0,5 giây mỗi test; có khoảng 130 test như vậy). Reviewer chạy `pytest` nên đặt timeout trên 3 phút hoặc chạy nền. Các test không cần AWS chạy trong vài giây (`tests/test_seller_validation.py` chặn mọi lời gọi AWS). scrypt thật mất khoảng 170 ms mỗi lần ở máy này; trong test kết quả được nhớ, còn các test đếm số lần gọi vẫn thấy đủ mọi lần gọi.
8. **C2b và C2c dùng lại:** `session.require_seller(request)`, `session.issue/read` (buyer), `signing_key.get_signing_key()` (32 byte), `crypto.keyed_hash(key, ip)` cho `ip_hash`, `clock.now()/epoch_s()/iso_utc()` (test thay `clock.now`), và trong test `make_seller()` cùng fixture `tables`, `session_key` (32 byte giải mã), `fake_clock`.
9. **Lưu ý cho C1a và C1b:** tham số `/thatkhong/{stage}/session-signing-key` phải đúng dạng `infra.md` mục 6 nói, ví dụ `openssl rand -base64 32` (44 ký tự, có `=` ở cuối); một cụm từ, base64url, thiếu đệm hay độ dài khác 32 byte đều làm mọi endpoint người bán trả `500 internal_error` (nhật ký ghi `SigningKeyError`, không ghi giá trị). `ApiFunction` đã có `ssm:GetParameter` (đúng `infra.md` mục 3); nếu SecureString không dùng khóa KMS mặc định của AWS (`alias/aws/ssm`) thì còn cần `kms:Decrypt`.
