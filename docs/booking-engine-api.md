# API booking engine, đặt online, đăng nhập, hội viên, mã đơn (T-005, T-006, T-008, T-012, T-013, T-015, T-016, T-019, T-020, T-021, T-017, T-018, T-023, T-025, T-026, T-027, T-029, T-030, T-046, T-047, T-048, T-049, T-051, T-052, T-053, T-054, T-057, T-058, T-061, T-063, T-064, T-065, T-066, T-068, T-069, T-070, T-071, T-072, T-075, T-076, T-077)

Tài liệu này dành cho người viết code gọi API đặt sân: cần gửi gì, nhận lỗi gì, ai được gọi gì.
Nguồn: code `dev` (T-005, T-006, T-008, T-012, T-013, quản trị hội viên PR #21 `c288d08`, PR #23 `993b27c` gồm khu hội viên T-016, mã chung T-019, chỉnh hội viên T-020, và PR #24 gồm đăng ký là thành hội viên T-021); mục **(T-021)** đã đối chiếu với code `dev` (`backend/app/modules/auth/`, `web_booking/schemas.py`, `audit_log/catalog.py`); giao diện chưa kiểm; spec `board/tasks/`; ADR-001, ADR-003, ADR-004, ADR-007, ADR-008, ADR-009, ADR-010.
Nếu code và tài liệu lệch nhau, code đúng – báo DOCS-STEWARD sửa. OpenAPI sống: `/docs` của API (tắt ở link dev và production).

> Phạm vi: cấu hình sân và bảng giá (T-005); lịch, đặt sân tại quầy, sự kiện và vé, thu tiền mặt, Không thu được, Lịch sử giao dịch (T-006);
> **khách đặt online, thanh toán QR SePay, tra cứu booking, tiền về không khớp chỉ ghi vào DB, không có màn xử lý (T-008, bỏ màn ngày 02/11), Admin tự cài tài khoản nhận tiền và khóa SePay (T-012) – mục 10**.
> **Đăng nhập, nhiều tài khoản nhân viên, OTP, tài khoản khách (T-013) – mục 11; xác minh SĐT bằng OTP khi đặt online – mục 10.2.**
> **Màn Hội viên quản trị, tài khoản hội viên, danh mục vợt (PR #21, chỉnh ở T-020) và khu hội viên trên web (T-016) – mục 12. Đăng ký bằng OTP và "SĐT đã xác minh = hội viên" (T-021, đã vào `dev`) – mục 11.2 và 12.11.**
> **Thu cả đơn bằng QR tại quầy và sổ tiền vào (T-058, T-057, đã vào `dev`):** mục 5.3. (Thu QR **từng buổi** và **từng vé quầy**: T-065, T-068, cũng mục 5.3.) Bán vé sự kiện online và giá từng ô trên lịch admin (T-023, T-025) mới có ở nhánh backend, đã vào `dev` (mục 10.8 và mục Lịch). Báo cáo (PR #26) và các màn khu hội viên T-017, T-018 đã có trong `dev` nhưng chưa được mô tả ở tài liệu này.
> **Tổng quan, Lịch sử thanh toán, phòng chơi, thông báo của khu hội viên (T-017, T-018, đã vào `dev`) – mục 13. Mua vé sự kiện online (T-023) – mục 10.8. Lịch sử chơi (T-029) và Bảng xếp hạng tốc độ (T-030), đã vào `dev` – mục 13.5, 13.6. Video kỷ lục (T-046) và số đo nhập tay / chờ duyệt (T-047), đã vào `dev` – mục 13.7. Dòng thời gian phá kỷ lục (T-048, đã vào `dev`) – mục 13.8.**
> **Mã chung cho một lượt đặt (T-019, ADR-010) – mục 5.1; đổi contract đặt quầy, tra cứu, tìm mã (đã vào `dev`).**
> **Luồng đặt sân cũ đã bị gỡ** trong T-006, xem mục 8.
> Mục 5.1, 10, 11 và 12 (kể cả phần đánh dấu **(T-021)** và mục 12.11) đã có trong `dev`. Chưa có gì trong `main`/production.

## 1. Quy tắc chung cho mọi request ghi

| Quy tắc | Chi tiết |
|---|---|
| Xác thực | Cookie. **(T-013)** `/auth/login` đã bị gỡ: Admin/nhân viên dùng cookie `admin_session` (phiên phía server, trượt 30 ngày – T-077), khách dùng JWT; cả hai đăng nhập qua `POST /api/v1/auth/sign-in` – mục 11 |
| `Origin` | Request `POST/PUT/PATCH/DELETE` mang cookie phải có `Origin` (hoặc `Referer`) thuộc `ALLOWED_ORIGINS`, nếu không → 403 `E-SEC-1`. Thiếu cả hai cũng bị chặn. Trình duyệt tự gửi; code phía server Next gọi API phải tự thêm header `Origin` |
| Body | JSON, tối đa 64 KB (`MAX_BODY_BYTES`) → quá thì 413 `E-SEC-6`. Trường lạ bị từ chối (422): server tự tính giá, tiền, mã, trạng thái thanh toán, tên khách, người thao tác, nên **đừng gửi** `amount`, `price`, `code`, `payment_status`, `customer_name`, `created_by` |
| `Idempotency-Key` | Bắt buộc cho mọi `POST/PUT/PATCH/DELETE` của booking engine và `/front-desk/**`, **trừ `POST /booking/quote`** |
| Rate limit | Toàn API `RATE_LIMIT_IP_PER_MINUTE` (mặc định 1200) lượt/phút/IP, và `RATE_LIMIT_PER_MINUTE` (120) lượt/phút cho mỗi khách / hội viên đã đăng nhập. Webhook SePay có mức riêng `RATE_LIMIT_WEBHOOK_PER_MINUTE` (6000). Riêng 60 lượt/phút/người cho `POST /booking/quote`, `GET /booking/search`, `GET /members/search`. Vượt → 429 `E-SEC-5` + header `Retry-After` (giây) |
| Nhật ký | Mọi lệnh ghi thành công ghi đúng 1 dòng `audit_log` (chỉ thêm, không sửa; xóa chỉ dòng quá 12 tháng). Ngoại lệ: đặt quầy kèm hồ sơ tạm **mới** ghi 2 dòng (`member.temp.create` và `booking.counter.create`). Thao tác bị chặn không ghi |
| Dữ liệu cá nhân | Không response nào trả `id` nội bộ hay `customer_ref`. API quản trị/nhân viên (lịch, chi tiết đơn, vé, giao dịch, hội viên) trả SĐT **đầy đủ** (`phone`) cho cả Admin lẫn nhân viên. Trang khách (`/web/booking/**`) vẫn che dạng `0987 xxx 321` (`phone_masked`); log và Zalo luôn che |
| Id số trong đường dẫn (T-070) | Mọi tham số đường dẫn là id số (40 route, theo handoff BACKEND T-070) phải nằm trong `1 … 2^63−1` (`SMALLINT` thì `1 … 32767`). **Ngoài khoảng, kể cả 0, âm hoặc quá lớn, trả 404 giống bản ghi không tồn tại** (mã `E-NOT-FOUND` hoặc lỗi 404 riêng của module), **không** 422 và không 500: không lộ khác biệt giữa "không có" và "không hợp lệ" (T-054, SEC6). Trước đây id vượt int64 gây 500 ở 21 route. Kiểm id chạy **trước** kiểm quyền và body: người chưa đăng nhập gửi id ngoài khoảng nhận 404 thay vì 401. Ví dụ đổi hành vi: `GET /member-area/avatars/0` trước trả 422, nay 404. Helper chung `app/core/params.path_id`; `tests/test_path_ids.py` quét mọi route |

### Idempotency-Key

Chống bấm hai lần hoặc gửi lại khi mạng chập chờn.

- Giá trị: UUID v4, sinh **mỗi lần người dùng bấm nút**; **giữ nguyên khi tự thử lại** cùng thao tác đó. Thiếu hoặc sai dạng → 400 `E-SEC-2`.
- Gửi lại cùng key và cùng nội dung → nhận đúng kết quả cũ (cùng mã HTTP), kèm header `Idempotent-Replayed: true`.
- Cùng key nhưng nội dung khác → 422 `E-SEC-4`.
- Cùng key đang được xử lý ở request khác → 409 `E-SEC-3`; thử lại sau giây lát sẽ nhận kết quả cũ.
- Request **lỗi** (4xx nghiệp vụ) không được lưu: gửi lại cùng key sẽ chạy lại từ đầu.
- Key được giữ 24 giờ, tính riêng cho từng người thao tác.

## 2. Định dạng lỗi

Lỗi nghiệp vụ trả `{"detail": {"code": "E-CFG-7", "message": "…"}}`. Giao diện phải map theo `code`, không dựa vào câu chữ.
Một số lỗi có thêm trường phụ trong `detail` (xem bảng). Lỗi sai định dạng (giờ không phải `HH:00`/`HH:30`, trường lạ…)
vẫn là 422 mặc định của FastAPI, khi đó `detail` là **mảng**.

### Bảo mật và quyền

| Code | HTTP | Khi nào |
|---|---|---|
| E-AUTH-1 | 401 | Chưa đăng nhập. **(T-013)** Với phiên Admin/nhân viên có thêm `detail.reason` ∈ `unauthenticated` · `expired` · `password_changed` · `account_disabled` |
| E-AUTH-2 | 403 | Đăng nhập rồi nhưng thiếu quyền. Cũng dùng khi đặt tại quầy cho ngày khác hôm nay (kể cả Admin: ngày sau chỉ qua Đặt sự kiện) |
| E-SEC-1 | 403 | `Origin`/`Referer` không thuộc `ALLOWED_ORIGINS` |
| E-SEC-2 | 400 | Thiếu hoặc sai dạng `Idempotency-Key` |
| E-SEC-3 | 409 | Key đang được xử lý ở request khác |
| E-SEC-4 | 422 | Key đã dùng với nội dung khác |
| E-SEC-5 | 429 | Vượt rate limit (có `Retry-After`) |
| E-SEC-6 | 413 | Body lớn hơn 64 KB |
| E-NOT-FOUND | 404 | Mã sân, sự kiện, booking/vé hoặc id Lễ/Tết không có |

### Cấu hình sân và bảng giá

| Code | HTTP | Khi nào |
|---|---|---|
| E-CFG-1 | 422 / 409 | Tên sân trống hoặc quá 50 ký tự (422); trùng tên, không phân biệt hoa thường (409) |
| E-CFG-2 | 422 | Giờ đóng cửa chưa cách giờ mở ít nhất 60 phút |
| E-CFG-3 | 409 | Đổi giờ mà còn chỗ đã đặt từ ngày mai nằm ngoài giờ mới. Thêm `items:[{code,date,start_time,end_time}]` (tối đa 6) và `more` (số khung còn lại) |
| E-CFG-4 | 409 | Ngừng sân mà còn chỗ đã đặt từ hôm nay. Có `items` và `more` như trên |
| E-CFG-5 | 422 | Khung cao điểm ngắn hơn 30 phút, ngoài giờ mở cửa hoặc chồng nhau |
| E-CFG-6 | 422 | Bảng giá: ô ≤ 0, thiếu ô hoặc trùng ô |
| E-CFG-7 | 409 | `version` cũ (sân hoặc bảng giá đã bị máy khác sửa) – tải lại rồi sửa tiếp |
| E-CFG-8 | 409 | Khoảng Lễ/Tết trùng ngày đã có: "Ngày dd/mm đã nằm trong {tên}." |
| E-CFG-9 | 422 | `resource_type_code` không tồn tại |
| E-CFG-10 | 422 | Khung không bán được: ngoài giờ mở của sân, sân đang ngừng, hoặc giờ kết thúc ≤ giờ bắt đầu (báo giá và đặt sân) |
| E-019 | 422 | Thiếu giá cho khung |

### Đặt sân, sự kiện, thu tiền (số mã theo SRS v0.2)

| Code | HTTP | Khi nào |
|---|---|---|
| E-001 | 422 | Thiếu ô bắt buộc (tên ô nằm trong `message`) |
| E-002 | 422 | SĐT sai định dạng (cần `0` + 9 chữ số) |
| E-003 | 409 | Khung vừa có người khác đặt (chống trùng lịch ở DB). **(T-019)** Đặt quầy nhiều khối kèm `detail.conflicts: [{resource_code, start_hour}]`, không tạo khối nào |
| E-004 | 422 | Khung hoặc buổi đã qua (khung đã qua = giờ kết thúc ≤ bây giờ; khung đang diễn ra vẫn đặt được). Đặt quầy trong hôm nay nêu rõ sân và phần đã qua: "Không thể đặt khung giờ đã qua: S04 16:00–17:00, S05 16:00–17:00." |
| E-009 | 422 | Số chỗ ngoài 1–99 |
| E-010 | 409 | Sự kiện vướng khung đã có người đặt: "Khung HH:MM–HH:MM ở {Tên sân} đã có người đặt…" |
| E-012 | 409 | Dữ liệu vừa được cập nhật ở máy khác (`version` cũ, hoặc booking/vé không còn Chưa thanh toán) – tải lại |
| E-013 | 422 | Giá vé không hợp lệ (số nguyên ≥ 0) |
| E-014 | 422 | Không tìm thấy hội viên |
| E-016 | 422 | Khoảng ngày sai (từ > đến) |
| E-018 | 409 | SĐT này là của hội viên – chọn hội viên thay vì tạo hồ sơ tạm |
| E-020 | 422 | Khoảng ngày quá 92 ngày |
| E-021 | 404 | Không thấy mã khi tìm |
| E-023 | 409 | Xóa buổi nhưng đã có vé hoặc chỗ đang giữ |
| E-024 | 409 | Sự kiện đã đủ chỗ. **(T-071)** Đăng ký nhiều vé: "Chỉ còn n chỗ." kèm `detail.remaining = n` (hết sạch: "Sự kiện đã đủ chỗ.", `remaining = 0`) |
| E-BOOK-1 | 422 | Ngày sau "hết tháng sau" – **T-008 bỏ giới hạn này** (người dùng chốt 28/10): backend không còn trả mã này |
| E-BOOK-2 | 422 | Sân của sự kiện không liền nhau |
| E-BOOK-3 | 404 | **(T-019)** "Không tìm thấy mã đặt." (thu cả đơn với mã đơn không có) |
| E-BOOK-4 | 409 | **(T-019)** "Đơn không còn khối nào chưa thanh toán." (thu cả đơn; T-064: Không thu được cả đơn khi không còn khối chưa thu; QR cả đơn không còn trả mã này, xem mục 5.3) |
| E-PAY-0 | 422 | Thu chuyển khoản tại quầy – chưa hỗ trợ (chờ T-007); cả với thu cả đơn |
| E-PAY-1 | 422 | Đánh dấu Không thu được với booking online, hoặc chưa tới giờ chơi |
| E-PAY-5 | 422 | **(T-051, đổi ở T-052)** Hủy khoản **chưa thu** của buổi đang chơi (dùng Không thu được); buổi đã kết thúc → `E-PAY-10` |
| E-PAY-6 | 409 | **(T-051)** Mục đã Đã hủy / Không thu được: không hủy được; `collect` hoặc `uncollectible` lên mục đã hủy |
| E-PAY-7 | 422 | **(T-051)** Hủy khoản đã thu mà chưa xác nhận hoàn tiền (`refund_confirmed`) |
| E-PAY-8 | 422 | **(T-051; đã bỏ ở T-052)** Không còn trả ở hủy từng mục. Mã giữ chỗ, không dùng lại |
| E-PAY-9 | 409 | **(T-058)** Chưa cài đặt nhận tiền chuyển khoản (`GET /front-desk/orders/{code}/collect-qr`, `GET /front-desk/items/{code}/collect-qr`) |
| E-PAY-10 | 422 | Hủy booking hoặc vé của buổi **đã kết thúc** (đúng giờ kết thúc trở đi), dù đã thu hay chưa |

Thông báo thành công (E-005, E-006, E-008, E-011, E-022, E-026) không có trong API: giao diện tự dựng từ response.

## 3. Quyền

Quyền khai báo tập trung ở `backend/app/core/permissions.py`. Router dùng `Depends(require(Perm.X))`,
**không so vai trực tiếp**. Vai hiện có: `admin` = Admin (chủ sân, có mọi quyền), `staff` = Tài khoản tại máy (dùng chung), `member` = khách có tài khoản web (chưa có quyền booking nào; trước PR #21 vai này tên `customer`).
**(T-013)** `staff` đổi thành **mỗi nhân viên một tài khoản** (mã `NV001`…); quyền của `staff` giữ nguyên như cột `staff` dưới đây. Thêm quyền `staff.manage` (`Perm.STAFF_MANAGE`) chỉ Admin có; `content.manage` (`Perm.CONTENT_MANAGE`, tin tức / trang nội dung, chỉ Admin) thay cho kiểm vai trực tiếp trước đây. Quyền vẫn tính từ `principal_of`, nhưng người dùng giờ đến từ hai nguồn: cookie `admin_session` (Admin/nhân viên) hoặc JWT (khách).

| Quyền | admin | staff | Dùng cho |
|---|:-:|:-:|---|
| `booking.resources.view` | ✔ | ✔ | `GET /booking/resources` |
| `booking.config.manage` | ✔ | | Sửa sân, giờ, bảng giá, Lễ/Tết; xem bảng giá đầy đủ và Lễ/Tết |
| `booking.quote` | ✔ | ✔ | `POST /booking/quote` |
| `booking.calendar.view` | ✔ | ✔ | `GET /booking/calendar` |
| `booking.search` | ✔ | ✔ | `GET /booking/search` |
| `booking.counter.create` | ✔ | ✔ | `POST /front-desk/bookings` |
| `booking.ticket.create` | ✔ | ✔ | `POST /front-desk/sessions/{code}/tickets`, `…/tickets/batch` (T-071) |
| `booking.item.view` | ✔ | ✔ | `GET /booking/items/{code}` |
| `booking.session.view` | ✔ | ✔ | `GET /booking/sessions/{code}` |
| `booking.session.manage` | ✔ | | Tạo và xóa sự kiện |
| `booking.collect` | ✔ | ✔ | Thu tiền, kèm QR cả đơn, từng buổi, từng vé (`GET /front-desk/orders/{code}/collect-qr`, `/items/{code}/collect-qr`; T-065) |
| `booking.uncollectible` | ✔ | ✔ | Đánh dấu Không thu được |
| `booking.cancel` (T-051) | ✔ | | Hủy booking, vé, đơn (khoản đã thu: trước giờ kết thúc; chưa thu: trước giờ bắt đầu; hủy cả đơn: chỉ buổi chưa bắt đầu) (`/front-desk/items/{code}/cancel`, `/front-desk/orders/{order_code}/cancel-preview` và `/cancel`). Chỉ Admin, không gán được; ẩn ở tab Phân quyền |
| `booking.transactions.view` | ✔ | ✔ (mặc định) | Lịch sử giao dịch (T-057). Admin tắt được cho Nhân viên ở tab Phân quyền. **Ngoại lệ ADR-004 S12 (T-061):** người có quyền này thấy SĐT khách **đầy đủ** ở màn này, mọi chỗ khác vẫn che |
| `play_rooms.monitor` (T-069) | ✔ | | Theo dõi sân: xem mọi phòng chơi theo ngày (mục 13.9). Nhân viên **mặc định không có**, Admin bật được ở tab Phân quyền (nhóm "Theo dõi sân"); không thuộc nhóm chỉ Admin |
| `play_rooms.manage` (mục 335) | ✔ | | Thêm người chơi và điều khiển phòng thay Host (mục 13.10). Nhân viên **mặc định không có**, Admin bật được ở tab Phân quyền (nhóm "Theo dõi sân"). Thêm khách mới cần thêm `member.manage` vì tạo hồ sơ hội viên |
| `member.search` | ✔ | ✔ | `GET /members/search` |
| `member.manage` (PR #21) | ✔ | ✔ | Màn Hội viên: danh sách, chi tiết, thêm, sửa, hồ sơ tạm; đọc danh mục vợt (mục 12) |
| `member.status` (PR #21) | ✔ | | Đổi Trạng thái Hoạt động / Ngừng của hội viên |
| `racket.manage` (PR #21) | ✔ | | Thêm, sửa, ẩn, xóa vợt trong danh mục |
| `payments.simulate` | ✔ | | `POST /payments/dev/simulate` (chỉ link dev) |
| `payments.settings` | ✔ | | `GET/PUT /payments/settings`, `GET /payments/banks` (T-012) |
| `staff.manage` (T-013) | ✔ | | `/admin/staff*`: danh sách, tạo, khóa, đặt lại mật khẩu, phiên của nhân viên (mục 11.3) |
| `content.manage` (T-013) | ✔ | | Quản lý tin tức / trang nội dung |

API **công khai** của T-008 (`/web/booking/**`, webhook `POST /payments/sepay/webhook`) không dùng quyền: khách không đăng nhập (mục 10). **(T-013)** Các route `/auth/sign-in`, `/auth/google`, `/auth/register/*` (T-021; `/auth/register` cũ trả 410), `/auth/password-reset/*` cũng công khai (mục 11).

Chưa đăng nhập → 401 `E-AUTH-1`; thiếu quyền → 403 `E-AUTH-2`. Thêm route mới phải khai báo quyền; `tests/test_permissions.py` quét mọi route quản trị.

## 4. Cấu hình sân và bảng giá – tiền tố `/api/v1/booking`

| Method | Path | Quyền | Ghi chú |
|---|---|---|---|
| GET | `/resources` | `booking.resources.view` | Danh sách sân, loại sân, lịch hiện hành (`schedule`) và lịch chờ áp dụng (`pending_schedule`) |
| POST | `/resources` | `booking.config.manage` | Thêm sân → 201. Body `{name, resource_type_code, open_time, close_time, peak_bands}`. Mã `S07…` hệ thống cấp; giờ áp dụng **ngay hôm nay** |
| PATCH | `/resources/{code}` | `booking.config.manage` | Body có `version`, chỉ gửi trường muốn đổi (`name`, `resource_type_code`, `is_active`, `open_time`, `close_time`, `peak_bands`). Đổi giờ/cao điểm có hiệu lực từ **ngày mai** (hiện ở `pending_schedule`) |
| GET | `/prices` | `booking.config.manage` | Cả bảng giá + `version` |
| PUT | `/prices` | `booking.config.manage` | Body `{version, prices}`, phải gửi **đủ 12 ô** (2 loại sân × 3 loại ngày × 2 band) |
| GET | `/special-days?year=2026` | `booking.config.manage` | Danh sách ngày Lễ/Tết |
| POST | `/special-days` | `booking.config.manage` | Body `{date_from, date_to?, name}` → 201; bỏ `date_to` = một ngày |
| PATCH | `/special-days/{id}` **(T-063)** | `booking.config.manage` | Sửa ngày Lễ/Tết. Cần `Idempotency-Key`, kiểm `Origin`. Body `SpecialDayIn {date_from, date_to?, name}`, kiểm như POST → 200 `SpecialDayOut`. Kiểm chồng **bỏ qua chính mục đang sửa**; khóa dòng `FOR UPDATE`, hai lần sửa cùng lúc mà chồng nhau thì exclusion constraint chặn và trả `E-CFG-8`. Lỗi: 409 `E-CFG-8` ("Ngày dd/mm đã nằm trong {tên}."), 404 như DELETE, 422 vắt qua năm ("Từ ngày và Đến ngày phải trong cùng một năm."), ngày ngược, tên rỗng hoặc quá 100 ký tự. **Chuyển năm được** miễn cả khoảng nằm trong một năm; sửa được mục của ngày đã qua. Booking và vé đã có **giữ giá**; báo giá mới theo khoảng mới. Chỉ ghi khi có thay đổi thật: audit `config.special_day.update` (`changes`: Từ ngày / Đến ngày / Tên, trước → sau), outbox `config.special_day.updated {id, before, after}`; gửi lên không đổi gì → 200, không ghi gì. Lịch sử thao tác nhóm "Sân & bảng giá" có nhãn Thêm / Sửa / Xóa ngày Lễ/Tết (trước đây create và delete chưa có nhãn) |
| DELETE | `/special-days/{id}` | `booking.config.manage` | → 204 |
| POST | `/quote` | `booking.quote` | Body `{resource_code, date, start_hour, end_hour}` → giá từng khung + `total_amount`. Không cần `Idempotency-Key` |
| GET | `/prices/public` | **không cần đăng nhập** | Bảng giá rút gọn cho trang chủ (mục 4.1) |

Quy ước dữ liệu:

- Giờ dạng `"HH:MM"` (phút là `00` hoặc `30`); đóng cửa được phép `"24:00"`.
- `peak_bands`: danh sách cặp giờ, ví dụ `[["05:00","07:00"],["17:00","21:00"]]`.
- `day_type`: `weekday` | `weekend` | `holiday` (ngày thuộc danh mục Lễ/Tết → `holiday`; thứ Bảy, Chủ nhật → `weekend`).
- `band` của bảng giá: `offpeak` | `peak`. Trong báo giá, mỗi khung 1 giờ có thể là `offpeak` | `partial` (một nửa cao điểm) | `peak`.
- Tiền là số nguyên VND. Khung nửa cao điểm có tổng lẻ thì làm tròn lên.
- Giá mới chỉ áp cho khung **chưa đặt**; booking chốt giá lúc đặt.
- `version` chống ghi đè: gửi lại đúng `version` đã đọc; lệch → 409 `E-CFG-7`.

### 4.1 Bảng giá công khai (trang chủ)

`GET /api/v1/booking/prices/public?date=YYYY-MM-DD` – không cần đăng nhập, header `Cache-Control: public, max-age=300`. Không lộ `version`, người sửa hay id nội bộ. `date` tùy chọn, mặc định hôm nay; sai dạng → 422.
Trả `{currency, unit, updated_at, resource_types[], prices[], opening_hours, peak_bands[], special_days[], day_type}`:

| Trường | Ý nghĩa |
|---|---|
| `resource_types[]` | `{code, name, resource_count, open_time, close_time, hours_vary}` – chỉ loại có sân đang hoạt động. `open_time` / `close_time`: giờ mở sớm nhất, đóng muộn nhất của loại đó trong ngày (`null` khi chưa có lịch giờ); `hours_vary`: các sân cùng loại khác giờ mở, giờ đóng hoặc cao điểm |
| `prices[]` | `{resource_type_code, day_type, band, price_per_hour}` |
| `opening_hours` | `{earliest_open, latest_close}` theo lịch hiệu lực ngày `date` của sân đang hoạt động; từng trường có thể `null` khi chưa có sân hoạt động |
| `peak_bands[]` | `{resource_type_code, bands}` – hợp các khung cao điểm ngày `date` theo loại |
| `special_days[]` | `{date_from, date_to, name}` – Lễ/Tết từ hôm nay đến hết năm (không theo `date`) |
| `day_type` | Loại ngày của `date`: `weekday`, `weekend`, `holiday`; đúng cả với Lễ của năm sau |

## 5. Lịch, đặt tại quầy, sự kiện, thu tiền (T-006)

Quyền theo bảng mục 3. "Hôm nay" tính theo `Asia/Ho_Chi_Minh`.

| Method | Path | Ghi chú |
|---|---|---|
| GET | `/api/v1/booking/calendar?date=YYYY-MM-DD` | Lịch một ngày: `{date, now, is_past, columns[], resources[], blocks[], unpaid_count, can}` |
| GET | `/api/v1/booking/search?code=` | Tìm **chính xác** theo mã (bỏ khoảng trắng, không phân biệt hoa thường) → `{kind, code, order_code, play_date, codes[]}`. **(T-019)** nhận **mã đơn hoặc mã con**: mã con → `kind: "booking"`, `codes: []`; mã đơn → `kind: "order"`, `codes` là các mã con của đơn; vé / sự kiện như cũ (`order_code: null`, `codes: []`). Không thấy → 404 `E-021` |
| GET | `/api/v1/members/search?q=` | Tối đa 20 hội viên `{ref, member_code, name, phone, tier, is_active}`; tìm theo mã, tên hoặc SĐT (≥ 3 chữ số), gồm cả hội viên Ngừng |
| POST | `/api/v1/front-desk/bookings` → 201 | Đặt sân tại quầy. **(T-019)** Body `{date, blocks: [{resource_code, start_hour, end_hour}], customer}` (1–20 khối) → `{order_code, bookings: [ItemOut…]}`. Vẫn nhận dạng một khối cũ `{resource_code, date, start_hour, end_hour, customer}` (cũng trả cấu trúc mới); gửi cả hai dạng → 422 |
| GET | `/api/v1/booking/items/{code}` | Thông tin booking hoặc vé → `ItemOut`. **(T-019)** `code` là mã con (mã đơn chỉ có một khối cũng được, trả khối đó) |
| POST | `/api/v1/booking/sessions` → 201 | Tạo sự kiện (Admin). Body `{resource_codes[], date, start_hour, end_hour, name, capacity, ticket_price}` → `SessionOut` |
| GET | `/api/v1/booking/sessions/{code}` | Chi tiết sự kiện → `SessionOut` |
| DELETE | `/api/v1/booking/sessions/{code}` | Xóa sự kiện (Admin). Body `{version}` → 200 `SessionOut` với `status: "deleted"` |
| POST | `/api/v1/front-desk/sessions/{code}/tickets` → 201 | Đăng ký vé tại quầy. Body `{customer}` → `ItemOut` (`kind: "ticket"`) |
| POST | `/api/v1/front-desk/sessions/{code}/tickets/batch` **(T-071)** → 201 | Đăng ký vé cho nhiều người một lần (xem dưới bảng) |
| POST | `/api/v1/booking/items/{code}/collect` | Thu tiền. Body `{method: "cash", version}` → `ItemOut`; `"transfer"` → 422 `E-PAY-0` |
| POST | `/api/v1/booking/orders/{order_code}/collect` **(T-019)** | Thu cả đơn bằng tiền mặt (xem 5.1) |
| POST | `/api/v1/booking/items/{code}/uncollectible` | Không thu được. Body `{reason, version}` (lý do 1–200 ký tự) → `ItemOut` |
| POST | `/api/v1/booking/orders/{order_code}/uncollectible` **(T-064)** | Không thu được cả đơn (mục 5.1) |
| GET | `/api/v1/booking/transactions?from&to&resource&method&kind&q&page` | Lịch sử giao dịch = sổ tiền vào (quyền `booking.transactions.view`). **Đổi phá vỡ ở T-057 (đã vào `dev`)**: mục 5.3 |

### Khách đặt (`customer`)

Client chỉ gửi **một** trong hai dạng; snapshot tên/SĐT do server dựng, client không bao giờ gửi:

- Hội viên: `{"member_code": "HV0031"}`.
- Hồ sơ tạm: `{"temp": {"full_name": "…", "phone": "0987654321", "note": "…"}}` – họ tên 1–100 ký tự, SĐT `0` + 9 chữ số, ghi chú tùy chọn (lưu vào booking).
  SĐT trùng hồ sơ tạm cũ → dùng lại hồ sơ cũ và **giữ tên cũ**; trùng SĐT hội viên → 409 `E-018`.

### Lịch (`/booking/calendar`)

- `columns[]`: các giờ bắt đầu (số nguyên) từ giờ mở sớm nhất đến đóng muộn nhất của các sân; tự nới khi có khối ngoài giờ.
- `resources[]`: `{code, name, type, is_active, off_hours[], hour_prices}`; `off_hours` là các giờ ô Xám (ngoài giờ mở hoặc sân Ngừng). Sân ngừng chỉ hiện khi còn chỗ chiếm trong ngày.
  - **`hour_prices` (T-025, đã vào `dev`):** `{"<giờ bắt đầu>": giá VND}`, khóa là chuỗi số giờ (`"6"`…`"21"`, do JSON; giao diện đổi sang số). Có giá cho **mọi ô bán được trong ngày** của sân đang hoạt động, kể cả ô đã đặt hoặc đã qua; ô nào chọn được vẫn do `blocks` / `off_hours` / `can` quyết. **Không có khóa** khi ô ngoài giờ mở cửa, sân ngừng hoạt động, hoặc bảng giá thiếu band cho ô đó (trang khách cũng coi ô này là không bán). Cách tính giống lịch khách (loại ngày × thấp điểm / cao điểm / một phần cao điểm; hàm dùng chung `pricing.prices_for_day`, `pricing.hour_price`). Chỉ để xem trước tổng tiền; giá cuối do engine chốt lúc đặt. Không migration, không quyền mới.
- `blocks[]`: `{type: booking|session|hold, code, resource_codes[], start_time, end_time, start_hour, end_hour}` (**T-019:** booking thêm `order_code`; `code` vẫn là mã con, dùng để mở chi tiết), thêm:
  booking → `payment_status, customer_name, phone, source`; sự kiện → `name, taken, capacity, is_full, unpaid_tickets`; giữ chỗ → `expires_at` (`code` là `null`).
- `unpaid_count`: số booking + vé Chưa thanh toán của **ngày đang xem**.
- `can`: `{counter_book, create_session}` – theo quyền của người đang đăng nhập.
- Xem được ngày đã qua (chỉ xem) và **mọi ngày tương lai** (từ T-008: booking online đặt xa vẫn phải hiện). Từ T-008, Admin tạo sự kiện cho **mọi ngày tương lai** (`can.create_session` = Admin và ngày ≥ hôm nay; ngày đã qua → 422 `E-004`). `can.counter_book` chỉ `true` cho hôm nay.

### Booking và vé (`ItemOut`)

`{kind: booking|ticket, code, order_code, version, source, customer, schedule, payment, note?, created_by, created_at, actions[], price_breakdown[]}`:

- `customer`: `{name, phone, profile_label, kind, member_code, tier}`.
- `schedule`: `{resource_codes[], resource_names[], play_date, start_time, end_time, session?}`.
- `payment`: `{amount, payment_status, payment_method?, paid_at?, collected_by?, uncollectible_reason?, marked_by?, marked_at?, cancel_reason?, cancelled_at?, cancelled_by_label?, refund_amount? (T-051)}`.
- `payment_status`: `unpaid` → `paid` hoặc `unpaid` → `uncollectible`. Hai trạng thái cuối **không đổi**. **(T-051)** Có thêm `unpaid` hoặc `paid` → `cancelled` (Admin, trước giờ bắt đầu), cũng là trạng thái cuối; xem mục 5.2.
- `actions[]`: chỉ gồm thao tác được phép **lúc này** và người đang đăng nhập có quyền (`collect`, `uncollectible`, và `cancel` cho Admin, T-051).
- `price_breakdown[]`: `{start_time, end_time, band, label, price}` – giá từng khung chốt lúc đặt (vé: mảng rỗng).
- Gửi `collect`/`uncollectible` với `version` cũ hoặc khi đã đổi trạng thái → 409 `E-012`, không ghi đè.

### Sự kiện (`SessionOut`)

`{code, name, play_date, start_time, end_time, resources[], ticket_price, capacity, taken, is_full, status, created_by, created_at, version, tickets[], active_holds[], can}`:

- `tickets[]` (mới nhất trước): `{code, customer_name, phone, source, payment_status, amount, created_at}`. Mã vé `{mã sự kiện}-Vnn`.
- **Đăng ký vé cho nhiều người (T-071, đã vào `dev`)** `POST /front-desk/sessions/{code}/tickets/batch`: quyền `booking.ticket.create` (Admin và nhân viên), cần `Idempotency-Key`. Body `{customers: CustomerIn[] (1..50), note?: str (≤ 200)}`; `CustomerIn` giống `customer` của endpoint một vé: `{member_code}` hoặc `{temp: {full_name, phone, note?}}` (hội viên và hồ sơ tạm lẫn nhau). Ghi chú riêng của hồ sơ tạm được ưu tiên hơn `note` chung. Trả 201 `{tickets: ItemOut[]}` theo thứ tự gửi, **số vé liên tiếp**; mỗi vé một dòng audit `ticket.create` và một outbox `ticket.created`; giá và trạng thái Chưa thanh toán như một vé.
  - **Tất cả hoặc không ai:** một transaction, khóa dòng sự kiện, đếm chỗ **một lần** (gồm ghế đang giữ online). Thiếu chỗ → không tạo vé nào. Hai máy đăng ký sát số chỗ: một bên 201, bên kia 409; gửi lại cùng `Idempotency-Key` → replay, không tạo thêm.
  - Lỗi: 409 `E-024` "Chỉ còn n chỗ." kèm `detail.remaining` (hết sạch: "Sự kiện đã đủ chỗ.", `remaining = 0`); 422 `E-004` như một vé (đã qua, chưa tới ngày, đã kết thúc); 422 `E-001` khi danh sách rỗng ("Vui lòng chọn ít nhất một người."), quá 50 người ("Mỗi lần đăng ký tối đa 50 người."), **cùng một người hai lần** ("{tên} có hai lần trong danh sách."; so theo hồ sơ nên hai hồ sơ tạm cùng SĐT cũng là trùng) hoặc hồ sơ tạm thiếu tên / SĐT.
  - Endpoint một vé `POST …/tickets` **giữ nguyên** (cùng body, cùng lỗi, không có `remaining`); hai endpoint dùng chung lõi.
  - **Nhãn "Đã có vé":** mỗi dòng `tickets[]` của `GET /booking/sessions/{code}` thêm `customer_kind` (`member` | `temp`) và `member_code` (mã HV khi là hội viên, `null` với hồ sơ tạm). Giao diện so hội viên theo `member_code`, hồ sơ tạm theo `phone` có sẵn; không thêm SĐT mới. Người đã có vé **không bị chặn**, chỉ cảnh báo.
  - Đối chiếu code backend `be/T-071-batch-tickets` @ `1d2ac8d`; không migration. Giao diện chưa kiểm.
- `taken` = số vé (mọi trạng thái) + chỗ giữ online còn hạn. Đăng ký vé khóa dòng sự kiện nên 20 request tranh chỗ cuối chỉ 1 thành công, còn lại `E-024`.
- `active_holds[]`: `{seats, expires_at}`. `can`: `{register, delete}`.
- **(T-023, đã vào `dev`) Vé bán online:** mỗi lượt mua giữ **một Hold `seat`** (`seats = n`, mã = mã đơn, tiền chốt = n × giá vé) gắn với `checkout` có `kind = 'ticket'`. Ghế của lượt còn `pending` tính vào `taken` **cho tới khi `expire_holds` nhả**, kể cả trong ân hạn 60 giây; nhờ vậy tiền về hợp lệ luôn còn ghế. Đăng ký vé tại quầy nhả trước ghế của lượt đã quá hạn **của chính sự kiện đó** (`release_seats`) và không lấy được ghế đang giữ (`E-024`). Vé sinh ra khi tiền về mang `source = online`, `payment_method = online_transfer`, đã thanh toán, và cột `ticket.checkout_id`. Xem mục 10.8.
- Xóa sự kiện chỉ khi chưa có vé và chưa có chỗ giữ (xóa mềm, nhả khung); ngược lại 409 `E-023`.

### Quy tắc cần nhớ

- Đặt tại quầy: **hôm nay, cho cả Admin và nhân viên**; ngày khác → 403 ngay cả khi giao diện bị sửa (**T-019:** một lần đặt được nhiều khối, nhiều sân, cùng ngày hôm nay). Ngày sau chỉ qua "Tạo sự kiện" (Admin), và từ T-008 sự kiện không còn giới hạn "hết tháng sau".
- Server tự tính tiền từ bảng giá lúc lưu; thiếu giá → `E-019`. Đổi bảng giá sau đó không đổi `amount` đã lưu.
- Không thu được: chỉ booking/vé `source=counter`, đang Chưa thanh toán và **đã tới giờ chơi** (`E-PAY-1` nếu không). Khung **không** bán lại.
- Vé tại quầy chỉ cho buổi **hôm nay, chưa kết thúc** (ngược lại `E-004`).
- Chống trùng lịch bằng exclusion constraint Postgres, không bằng code: hai máy cùng đặt một khung → đúng một thành công, máy kia nhận `E-003` (hoặc `E-010` với sự kiện).
- Mã đơn và mã sự kiện `BK-YYYYMMDD-NNN` theo **ngày chơi**, tuần tự, chung một dãy số; mã đã lưu không cấp lại. **(T-019)** Booking mang mã con `{mã đơn}-NN` (mục 5.1); trước T-019 mỗi booking có một mã `BK-…` riêng.

### 5.1 Mã chung cho một lượt đặt (T-019, ADR-010)

> Đã vào `dev` (PR #23), đối chiếu với `be/T-019-ma-chung` @ `f0a1471`. **Đổi contract**: BE và FE lên cùng đợt. Giao diện chưa đối chiếu.

Một lượt đặt (một checkout online, hoặc một lần bấm Đặt sân ở quầy) tạo **một đơn**:

| | |
|---|---|
| Mã đơn | `BK-YYYYMMDD-NNN`, theo ngày chơi, **chung dãy số với sự kiện**, không dùng lại. Một đơn chỉ thuộc một ngày chơi |
| Khối | Một sân × khoảng giờ liền nhau = một booking, mã con `{mã đơn}-NN` (`BK-20261030-003-01`, NN từ 01 đến 99). Đánh số theo sân (thứ tự sân, mã sân) rồi theo giờ bắt đầu. Đơn một khối vẫn có `-01` |
| Giữ nguyên theo khối | Chống trùng lịch (exclusion constraint **không đổi**), giá, trạng thái thanh toán, thu tiền, Không thu được |
| Sự kiện, vé | Không đổi: sự kiện `BK-YYYYMMDD-NNN`, vé `{mã sự kiện}-Vnn` |
| Khách thấy | Chỉ **mã đơn** (trang thanh toán, thành công, tra cứu, khu hội viên). Quầy thấy mã đơn trên khối và mã con trong chi tiết |
| Online | `pay_ref` = mã đơn bỏ dấu gạch (`BK` + 11 số): định dạng không đổi nên cấu hình SePay giữ nguyên. Mã đơn cấp lúc giữ chỗ; lượt hết hạn thì mã **bỏ luôn**. Đơn chỉ tạo khi tiền về đủ; thiếu / trễ / thừa xử lý như mục 10 |

**Đặt quầy nhiều khối** `POST /front-desk/bookings`: 1–20 khối cùng `date`. Hai khối cùng sân, giờ liền nhau → **gộp** làm một; hai khối chồng giờ → 422 `E-001`. All-or-nothing: có khối trùng lịch → 409 `E-003` kèm `conflicts: [{resource_code, start_hour}]`, không tạo khối nào. Response `{order_code, bookings: [ItemOut…]}`.

**Thu cả đơn** `POST /booking/orders/{order_code}/collect`: quyền `booking.collect` (Admin và nhân viên), cần `Idempotency-Key`, body `{method: "cash"}`. Thu mọi khối **Chưa thanh toán** của đơn; khối đã thu hoặc Không thu được giữ nguyên. Trả `{order_code, collected: [mã con], amount, bookings: [ItemOut…]}`. Lỗi: 404 `E-BOOK-3`, 409 `E-BOOK-4` (không còn khối chưa thanh toán), 422 `E-PAY-0` (`transfer`). Ghi `payment.collect_order`. Thu / Không thu được từng khối vẫn dùng `/booking/items/{mã con}/…`.

**Không thu được cả đơn (T-064, đã vào `dev`)** `POST /booking/orders/{order_code}/uncollectible`: quyền `booking.uncollectible` (Admin và nhân viên), cần `Idempotency-Key`, kiểm `Origin`. Body `{reason: str = ""}`. Trả 200 `OrderUncollectibleOut {order_code, marked[], remaining_unpaid[], bookings: ItemOut[]}`.

- Đánh dấu **Không thu được** mọi khối **Chưa thanh toán đã tới giờ** (`start_at ≤ now`), cùng quy tắc với đánh dấu từng khối (dùng chung hàm `apply_uncollectible`; `actions[]` của từng khối chứa `uncollectible` đúng khi `now ≥ start_at`). Khung **không** trống lại (allocation vẫn hiệu lực). Khối chưa tới giờ giữ Chưa thanh toán và nằm trong `remaining_unpaid`.
- Một transaction, khóa dòng mọi khối. **Mỗi khối một dòng audit** `payment.uncollectible` và một outbox `payment.uncollectible`.
- **Lý do không bắt buộc**: để trống thì lưu chuỗi rỗng và audit không có ô "Lý do"; có nhập thì ghi vào từng dòng. Tối đa **200** ký tự (cột DB dài 200); 201 đến 500 ký tự → 422 `E-001` "Lý do tối đa 200 ký tự." (DTO nhận tới 500 như `UncollectibleIn`).
- Lỗi, kiểm theo thứ tự: 404 `E-BOOK-3` (không có đơn) → 422 `E-PAY-1` "Booking đặt online đã trả trước, không đánh dấu Không thu được." (đơn online) → 409 `E-BOOK-4` (không còn khối chưa thu) → 422 `E-PAY-1` "Chưa có buổi nào tới giờ chơi, chưa thể đánh dấu Không thu được."
- **Hai máy bấm cùng lúc:** một bên 200; bên kia nhận 422 `E-PAY-1` nếu đơn còn buổi chưa tới giờ, hoặc 409 `E-BOOK-4` nếu đơn đã hết khối chưa thu. Giao diện coi `E-BOOK-4` là "đã xong"; `E-PAY-1` trường hợp này hiện banner.
- Tiền QR về sau khi đánh dấu: số chưa thu đã đổi nên ra `refund_needed` (mục 5.3).
- Đối chiếu code backend `be/T-064-order-uncollectible` @ `7f582ce`; không migration, không cấu hình mới. BACKEND không có test QA nào đỏ. Giao diện chưa kiểm.

**Nhật ký và sự kiện:** `booking.counter.create` (mỗi khối) ghi thêm `order_code`; `checkout.created` và `booking.online_paid` mang `order_code` và danh sách mã con; `booking.created` phát **cho từng khối** (online và quầy): `{code, order_code, source, play_date}`, không mang tham chiếu khách hay SĐT.

**Field `order_code` thêm vào:** `ItemOut`, khối booking của lịch, dòng Lịch sử giao dịch, `CheckoutOut` / `CheckoutCreatedOut`, và `MemberBooking` (lịch sử đặt sân của hội viên).

**Dữ liệu cũ (migration `5b98d354dd77`, nối sau `a3d81f5c2b6e`):** mỗi booking cũ thành một đơn, mã đơn = mã cũ, booking nhận `-01`; hold và allocation mang mã đó đổi theo; `checkout.order_code` = mã đã dùng làm `pay_ref`; checkout còn `pending` bị cho hết hạn và nhả khung. Downgrade trả mã cũ, **dừng kèm thông báo nếu đã có đơn từ 2 khối trở lên**. T-016 (`dad220bfc992`) cũng nối sau `a3d81f5c2b6e`: gộp cả hai thì Alembic có **2 head**, phải sửa `down_revision` hoặc thêm migration merge trước khi deploy.

### Lịch sử giao dịch (`/booking/transactions`, quyền `booking.transactions.view`)

> **Đã thay bởi sổ tiền vào ở T-057 (đã vào `dev`): xem mục 5.3.** Đoạn dưới là hợp đồng cũ, **không còn đúng** trên `dev`; giữ lại để so sánh.

- Bộ lọc: `from`, `to` (ngày chơi; mặc định hôm nay trừ 6 ngày đến hôm nay, tối đa 92 ngày → `E-020`, từ > đến → `E-016`), `resource`, `status`, `method`
  (chọn phương thức ⇒ chỉ lấy `paid`; "Chuyển khoản" gồm cả online), `q` (mã booking/vé, tên, SĐT), `page` (8 dòng/trang).
- Trả `{date_from, date_to, rows[], page, page_size: 8, total, cards:{paid, unpaid, uncollectible}}`, mỗi thẻ có `{amount, count}`, tính đúng theo bộ lọc.
- Sắp xếp: giờ chơi mới nhất → mã sân → mã. **(T-019)** Mỗi dòng thêm `order_code` (mã đơn + mã con).

### 5.2 Hủy booking, vé và đơn (T-051, T-052, ADR-013)

> **T-051 đã vào `dev`** (migration `c7e2a91f4d36`). **T-052 cũng đã vào `dev`** (PR #53): đối chiếu ban đầu với code backend `be/T-052-cancel-started` @ `f9c10ab`; T-052 **đổi quy tắc** của T-051 (mục dưới là quy tắc mới). Không migration, không cấu hình mới. BACKEND ghi 298 test xanh; **1 test QA đỏ đúng dự kiến** (`test_qa_T-051.py::test_ac9_…` còn chờ `E-PAY-8` đã bỏ, QA sửa theo spec) nên CI đỏ tới khi QA sửa; chưa chạy cả bộ test. Giao diện chưa kiểm. Spec: `board/tasks/T-051-huy-booking-va-ve.md`, `T-052-huy-buoi-da-bat-dau.md`; quyết định: `board/decisions/ADR-013-huy-thanh-toan.md` (kèm phụ lục T-052).

**Quy tắc thay đổi.** Trước đây `payment_status` chỉ có `unpaid → paid` hoặc `unpaid → uncollectible`, hai trạng thái cuối. Từ T-051 có thêm trạng thái cuối thứ ba **`cancelled` (Đã hủy)**:

| Từ | Sang | Điều kiện |
|---|---|---|
| `unpaid` | `cancelled` | **Chỉ trước giờ bắt đầu.** Sau đó dùng Không thu được (hủy lúc đang chơi → `E-PAY-5`, từ giờ kết thúc → `E-PAY-10`) |
| `paid` | `cancelled` | **Trước giờ kết thúc**: trước giờ chơi hoặc đang chơi. Từ giờ kết thúc → `E-PAY-10` |
| `uncollectible` | | **Không hủy được** (`E-PAY-6`) |
| `cancelled` | | Trạng thái cuối, **không khôi phục** |

- **Hủy từng booking hoặc vé (`/items/{code}/cancel`):** khoản **đã thu** hủy được tới trước giờ kết thúc, kể cả buổi đang chơi; khoản **chưa thu** chỉ hủy trước giờ bắt đầu. **Đúng giờ kết thúc trở đi không hủy được nữa**, dù đã thu hay chưa (chủ dự án chốt 29/12/2026, bỏ phần "đã qua" của T-052); mốc này trùng với Đổi sân, áp cho booking, từng buổi của đơn định kỳ và vé. Thu tiền và Không thu được của buổi đã qua vẫn làm được. **Không còn chặn theo trận** trong phòng chơi (T-052 bỏ `E-PAY-8`).
- **Hủy cả đơn (`/orders/{order_code}/cancel`) không đổi:** vẫn chỉ gồm khối **chưa bắt đầu và chưa có trận**; khối khác vào `skipped` (`started`, `played`).
- `ItemOut.cancel_phase` (T-052): `before` (trước giờ bắt đầu) · `playing` (đang chơi) · `null`. Chỉ khác `null` khi người xem có quyền hủy và `actions[]` có `cancel`. Giao diện chọn câu cảnh báo của hộp thoại theo trường này.
- **Chỉ Admin.** Quyền mới `booking.cancel` thuộc nhóm chỉ Admin: không gán được cho Nhân viên hay Tài khoản tại máy, và ẩn khỏi tab Phân quyền. Nhân viên không thấy `cancel` trong `actions[]`.
- **Nhả chỗ ngay:** `allocation.active = false` cùng transaction. Exclusion constraint `ex_allocation_no_overlap` **không đổi** (có test so định nghĩa trước và sau); khung trống lại nhờ điều kiện `WHERE active` sẵn có. Mã booking và vé **không dùng lại**.
- **Tiền: chỉ trừ số liệu, không tự hoàn.** Với khoản đã thu, `refund_amount` = toàn bộ `amount`; `paid_at` và `payment_method` giữ nguyên. Hệ thống **không hoàn qua SePay**: Admin tự trả tiền cho khách ngoài hệ thống, và `refund_amount` chỉ là ghi nhận theo xác nhận của Admin, không phải bằng chứng đã chuyển tiền. Không hoàn một phần. Mọi lần hủy đều nhả chỗ nên công suất của ngày chơi giảm theo. **Doanh thu:** T-052 trừ vào ngày chơi; **ADR-014 (T-057, đã vào `dev`) thay quy tắc đó**: hoàn tiền là một dòng sổ `refund` và trừ vào **ngày hủy**, số liệu các ngày cũ không đổi (mục 5.3).

#### Endpoint (tiền tố `/api/v1/front-desk`, quyền `booking.cancel`, lệnh ghi cần `Idempotency-Key` và `Origin`)

| Method | Path | Ghi chú |
|---|---|---|
| POST | `/items/{code}/cancel` | Hủy **một** booking hoặc vé. Body `{reason, version, refund_confirmed}` → `ItemOut` |
| GET | `/orders/{order_code}/cancel-preview` | Xem trước hủy cả đơn: `{cancellable: [{code, play_date, start_at, resource_name, amount, payment_status}], skipped: [{code, reason}], refund_total, unpaid_total}`. `refund_total` = tổng các khối **đã thu** sẽ hủy (trừ khỏi doanh thu); `unpaid_total` = tổng các khối chưa thu sẽ hủy. 404 `E-BOOK-3` nếu không có đơn |
| POST | `/orders/{order_code}/cancel` | Hủy các khối `codes` của đơn. Body `{reason, refund_confirmed, codes}` (`codes` lấy từ xem trước, tối đa 99). Trả `{cancelled: [mã], skipped: [{code, reason}], refund_total}` |

- `reason`: **bắt buộc**, tối đa 200 ký tự sau khi cắt khoảng trắng. Trống hoặc quá dài → 422 `E-001`.
- `refund_confirmed` (mặc định `false`): Admin xác nhận đã hoặc sẽ tự hoàn tiền. **Bắt buộc `true` khi hủy khoản đã thu**, nếu không → 422 `E-PAY-7`.
- `version`: số phiên bản của `ItemOut`; lệch → 409 `E-012`.
- `skipped[].reason`: `started` (đã tới giờ bắt đầu) · `played` (đã có trận trong phòng) · `cancelled` (đã hủy) · `uncollectible` (Không thu được).
- **Hủy cả đơn kiểm lại từng khối lúc hủy:** khối đã bắt đầu hoặc có trận sau lúc xem trước vào `skipped`. Nếu có khối đã thu mà chưa tick `refund_confirmed` thì **chặn cả lệnh** (`E-PAY-7`), không hủy một phần. `codes` rỗng hoặc có mã ngoài đơn → 422 `E-001`.
- Khối hủy ở `ItemOut`: `payment.payment_status = "cancelled"` và các trường `payment.cancel_reason`, `cancelled_at`, `cancelled_by_label`, `refund_amount` (cạnh `uncollectible_reason`, không ở cấp ngoài cùng). `actions[]` có `cancel` khi `cancel_phase` khác `null`.
- `collect` hoặc `uncollectible` lên mục đã hủy → 409 `E-PAY-6`.

| Mã lỗi | HTTP | Khi nào |
|---|---|---|
| `E-PAY-5` | 422 | "Buổi đã bắt đầu và chưa thu tiền, hãy dùng Không thu được." (buổi đang chơi) |
| `E-PAY-6` | 409 | "Đã ở trạng thái Đã hủy hoặc Không thu được, không thể hủy." (cũng khi `collect` / `uncollectible` mục đã hủy) |
| `E-PAY-7` | 422 | "Vui lòng xác nhận việc hoàn tiền cho khách." (khoản đã thu mà `refund_confirmed = false`; hủy cả đơn thì chặn cả lệnh) |
| `E-PAY-10` | 422 | "Buổi đã kết thúc, không hủy được nữa." (đã thu hay chưa; kiểm lúc bấm xác nhận, nên hộp hủy mở trước giờ kết thúc cũng bị chặn) |
| `E-001` | 422 | Lý do trống hoặc quá 200 ký tự; `codes` rỗng hoặc có mã ngoài đơn |
| `E-012` | 409 | `version` lệch |
| `E-BOOK-3` | 404 | Không có đơn |

#### Chỗ khác đọc trạng thái `cancelled`

| Nơi | Hành vi |
|---|---|
| Lịch quầy, lịch public, lịch hội viên | Không hiện buổi đã hủy; khung đặt được ngay |
| Sự kiện: `session_counts` | Không đếm vé hủy (trả chỗ, không cản xóa sự kiện); mã vé mới vẫn tăng tiếp. Popup sự kiện của Admin vẫn liệt kê vé hủy với `payment_status: cancelled` |
| `my_tickets`, `my_ticket_count` | Ẩn vé đã hủy |
| Lịch sử giao dịch | T-051 / T-052: thẻ `cards.cancelled`, lọc `status=cancelled`. **T-057 thay bằng sổ tiền vào:** khoản hoàn là dòng `refund` (mục 5.3) |
| Báo cáo doanh thu, chi tiết sân | Không đổi code; có test khóa doanh thu và công suất. Hủy có hoàn tính theo ngày hủy từ T-057 (mục 5.3) |
| Màn Đơn đặt sân / Đơn định kỳ | Tổng, số khối, giảm giá tính theo khối **chưa hủy**; `status` và `counts` có thêm `cancelled`. Đơn hủy hết: `total`, `sessions`, `blocks` bằng 0, ngày / giờ / sân vẫn lấy theo mọi khối để dòng còn đọc được |
| Tra cứu (`/web/booking/lookup`) | Bỏ qua khối hủy; hủy hết → `status = cancelled`, `amount` và `hours` = 0, từng khối vẫn hiện số gốc; **không lộ lý do** |
| Trang thanh toán `/thanh-toan/{token}` | Lượt giữ vẫn `paid`; đánh dấu từng khối (`items[].cancelled`) và vé (`event.cancelled_ticket_codes`) |
| Lịch sử thanh toán hội viên | Có `cancelled` + `refund_amount`; **không cộng** vào `summary`; chưa thu rồi hủy thì không hiện |
| Hồ sơ hội viên | `MemberBooking.is_cancelled`; thống kê không đếm buổi hủy; `GET /me/member/bookings` có `total` gồm cả dòng hủy để phân trang đúng |
| Buổi sắp tới (Tổng quan) | Loại buổi hủy |
| Phòng chơi | Luôn loại khỏi Danh sách sân và Phòng của tôi. Phòng **không có trận `finished`** → 404 ngay sau commit hủy. Phòng **có trận `finished`** vẫn ở Lịch sử chơi và thống kê tháng, mở được `/rooms/{id}` và `/matches` ở chế độ **chỉ đọc** nếu mình là người trong phòng (T-054: người ngoài nhận 404) |
| Tiền về trễ cho lượt đã `paid` | `outcome = refund_needed`, không tạo booking, không chiếm chỗ |

#### Sự kiện và thông báo

- Outbox **`booking.cancelled`**, payload `{code, order_code, kind, play_date, start_at, end_at, resource_name, was_paid, refund_amount}`; **không có** `customer_ref`.
- Payload `booking.cancelled` có thêm `past: bool` (T-052): buổi đã qua lúc hủy. Nay luôn `false` vì buổi đã kết thúc không hủy được; giữ trường cho sự kiện cũ.
- **Phòng chơi** (`play_rooms`), buổi **chưa qua** lúc hủy: đóng phòng; yêu cầu xin vào và lời mời → `cancelled`; trận `drawn` hoặc `playing` → `abandoned`, trận `finished` giữ nguyên; thông báo `room.cancelled` cho thành viên, người xin vào và người được mời, **trừ chủ đơn**. Phát lại không báo hai lần. Có thêm job mỗi phút đóng phòng còn mở mà booking đã hủy, phòng khi lỡ sự kiện.
- **Buổi đã qua lúc hủy (`past = true`):** phòng **không** đóng và **không** báo thành viên; phòng tự đóng theo `close_expired` như thường. Chủ đơn vẫn nhận một thông báo. Job mỗi phút không đụng tới. Giới hạn nhỏ: với buổi đang chơi mà sự kiện hủy bị lỡ tới sau giờ kết thúc thì job không đóng hộ, phòng tự đóng theo `close_expired` và không gửi thông báo đóng phòng.
- **Phòng của booking đã hủy:** mọi thao tác **ghi** trên phòng trả 409 `E-ROOM-1` ngay sau commit hủy, nên không lưu được kết quả trận sau khi đã hủy. Riêng dữ liệu cũ hủy từ giờ kết thúc trở đi (nay không hủy được nữa): người trong phòng vẫn ghi được tới hết ân hạn. Hủy cùng lúc lưu kết quả: hoặc trận đã lưu được giữ nguyên, hoặc bị từ chối và thành `abandoned`.
- **Chủ đơn** (`member_area/handlers.py`, mới; đã đăng ký ở `main.py` và `worker.py`): nếu là hội viên có tài khoản liên kết thì nhận thông báo `booking.cancelled` (dùng mã đơn, có số tiền hoàn khi đã thu, không có lý do). Hai kind mới `booking.cancelled`, `room.cancelled` đều không có `link`.
- **Nhật ký:** `payment.cancelled`, mỗi khối một dòng (người làm: Admin).

#### Migration `c7e2a91f4d36` (nối sau `a4c91e7d2f58`, **production phải chạy**)

- Bảng `booking` và `ticket` thêm `cancel_reason`, `cancelled_at`, `cancelled_by_type`, `cancelled_by_id`, `cancelled_by_label`, `refund_amount` (mặc định 0).
- Check: `payment_status` thêm giá trị `cancelled`; đã hủy phải có lý do và thời điểm; `refund_amount` trong khoảng 0 đến `amount`.
- **Downgrade từ chối chạy khi đã có dòng `cancelled`** (không có trạng thái cũ nào đúng để trả về). RELEASE kiểm lại chỉ còn một head trước khi gộp.
- Không biến môi trường mới.

### 5.3 Sổ tiền vào, Lịch sử giao dịch, Báo cáo doanh thu và Thu cả đơn bằng QR (T-057, T-058, ADR-014, đã vào `dev`)

> **Đã vào `dev`** (PR #58, merge `a7ca754`, 09/11; lần đưa lên đầu, PR #56, làm CD đỏ và dev 502 vì backfill, đã revert ở PR #57 rồi đưa lại sau khi sửa migration). Đối chiếu code backend `be/T-057-payment-ledger` @ `bb1c10d`, `be/T-058-counter-qr` @ `c649a4f` và bản sửa backfill `be/T-057-fix-backfill-ref` @ `2f2fab6`. 8 test QA đỏ ở bản đầu đã được QA sửa trong PR #58. Giao diện chưa kiểm ở đây (QA kiểm trên link dev). Quyết định: `board/decisions/ADR-014-so-tien-vao.md`.

**Quy tắc thay đổi (ADR-014, thay phụ lục T-052 của ADR-013).** Doanh thu không còn tính theo ngày chơi mà theo **ngày tiền về / ngày hoàn** (`occurred_at`, giờ `Asia/Ho_Chi_Minh`). Hủy có hoàn tiền thì **trừ vào ngày hủy**, không sửa ngày cũ. Lịch sử giao dịch chỉ hiện **tiền vào**, mỗi dòng là **một lần nhận hoặc trả tiền**. Thu tiền, Không thu được, Hủy làm ở màn Đơn đặt sân (Lịch sử giao dịch chỉ xem).

#### Sổ tiền vào (schema `booking`)

- Bảng `payment_entry` (một dòng = một lần nhận hoặc trả tiền) và `payment_entry_item` (các mục booking hoặc vé của dòng). `kind` = `in` hoặc `refund`; `amount > 0`; tổng các mục = số tiền của dòng. Thêm `member_code` và `created_at`; `order_code` dài 30 như mã đơn. `payment_entry_item` có `tenant_id` (luật của engine). Khóa ngoại mục → booking hoặc vé là `RESTRICT`, mục → dòng là `CASCADE`.
- **Sổ chỉ thêm, không sửa, không xóa.** Ghi cùng transaction với việc thu hoặc hoàn, trong booking engine (module `payments` không ghi sổ):

| Sự kiện | Ghi vào sổ |
|---|---|
| Thu quầy từng mục (tiền mặt) | Một dòng `in` |
| Thu cả đơn (tiền mặt hoặc QR quầy) | **Một** dòng `in` |
| Tiền về online (đặt sân hoặc vé) | Một dòng `in`, `reference = sepay:{id}` |
| Hủy có hoàn: từng mục, cả đơn | Một dòng `refund` cho **mỗi phương thức gốc** (thường là một) |
| Không thu được; hủy khoản chưa thu | **Không ghi** |
| Dữ liệu mẫu | Tạo và dọn cùng dữ liệu mẫu |

- `source`: `counter` (tiền mặt quầy) · `counter_qr` (QR thu cả đơn tại quầy) · `online`.

#### `GET /api/v1/booking/transactions` – **đổi phá vỡ** (quyền `booking.transactions.view`: **Admin và Nhân viên mặc định có**, Admin tắt được ở tab Phân quyền; Tài khoản tại máy và người không có quyền nhận 403)

| Tham số | Ý nghĩa |
|---|---|
| `from`, `to` | **Ngày tiền về** (không còn ngày chơi). Mặc định hôm nay trừ 6 ngày đến hôm nay. Từ > đến → 422 `E-016`; quá 92 ngày → 422 `E-020` (giữ mã và thông điệp cũ; spec ghi `E-001` nhưng test hiện có dùng `E-016` / `E-020`) |
| `resource` | Dòng có mục ở sân đó |
| `method` | `cash` hoặc `transfer` |
| `kind` | `in` hoặc `refund` |
| `q` | Mã đơn, mã con, mã vé, tên, SĐT (chữ số, bỏ khoảng trắng và dấu chấm) |
| `page` | 8 dòng mỗi trang (`size = 8`) |

**Đã bỏ** tham số `status` (không còn "chưa thanh toán" ở màn này).

Trả `{date_from, date_to, cards: {net, cash, transfer, refund}, items: [TransactionEntry], total, page, size}`, mới nhất trước theo `(occurred_at, id)`:

- **`cards`** (VND) chỉ theo bộ lọc **ngày + sân**, **không** theo phương thức, loại hay tìm kiếm: `net = cash + transfer − refund`. Lọc sân: dòng có mục ở sân đó, thẻ cộng cả số tiền của dòng.
- **`TransactionEntry`:** `{kind, method, source, amount, occurred_at, order_code, customer_name, customer_phone, member_code, actor_label, items[]}`.
  - `amount` luôn dương; giao diện hiện dấu − cho `refund`. `method` là `cash` hoặc `transfer` (chuyển khoản online gộp vào `transfer`; `source` cho biết `online` hay `counter_qr`).
  - `order_code`: mã đơn; vé thì mã sự kiện. `actor_label`: người thu hoặc hủy; tiền về qua cổng là "Hệ thống".
  - **SĐT đầy đủ** (`customer_phone`, T-061, đã vào `dev`): số như đã lưu, kiểu `string | null` (thực tế luôn có số vì cột DB NOT NULL). T-057 từng trả bản che `customer_phone_masked`; **trường này không còn**. Ai có `booking.transactions.view` (Admin, và Nhân viên mặc định) đều thấy đầy đủ, không rẽ nhánh theo vai; không có quyền → 403 `E-AUTH-2`. **Đây là ngoại lệ có chủ đích của ADR-004 S12 / BR-021, chỉ cho màn này.** Các API khác (khách, hội viên, Tài khoản tại máy) vẫn che hoặc không trả SĐT; log không chứa SĐT; tìm theo SĐT (`q`) không đổi.
  - `items[]`: `{code, kind (booking | ticket), resource_name, play_date, start_at, end_at, amount}`; vé: `resource_name` là các sân của sự kiện, cách nhau bằng dấu phẩy.
  - **Không có `id` số** (giữ quy tắc T-006 SEC4): giao diện dùng vị trí dòng trong trang làm khóa.
- Các trường cũ `rows`, `page_size`, `cards.paid/unpaid/uncollectible/cancelled` **không còn**.
- Popup sự kiện trên Lịch vẫn mở được `ItemFlow` của từng vé nên vẫn có Thu tiền, Không thu được, Hủy vé. Chỉ mất việc tìm vé theo mã hoặc SĐT xuyên nhiều ngày ở Lịch sử giao dịch.

#### Báo cáo doanh thu

Hình dạng phản hồi **không đổi**; thay cách tính:

- Doanh thu tổng, theo ngày, theo sân = **Σ `in` − Σ `refund` theo ngày `occurred_at`** (giờ VN). "So cùng mốc" dùng `occurred_at < until`. **Ngày có thể âm** (hoàn nhiều hơn thu).
- Theo sân: mục booking tính vào sân của khối; mục vé chia theo giờ dùng từng sân; hoàn trừ vào sân của mục gốc. Sân đã ngừng hoạt động vẫn hiện khi tiền ≠ 0.
- **Lượt đặt, công suất, giờ cao điểm vẫn theo ngày chơi** (đo dùng sân, không phải tiền).
- Hủy có hoàn tiền trừ vào **ngày hủy**; số liệu các ngày cũ **không đổi** (thay quy tắc "trừ vào ngày chơi" của T-052).

#### `GET /api/v1/front-desk/orders/{code}/collect-qr` – Thu cả đơn bằng QR (T-058, sửa ở T-065)

Quyền: **`booking.collect`** (Admin và nhân viên có quyền thu tiền; gỡ quyền → 403). T-065 bỏ yêu cầu `booking.orders.view` mà T-058 từng đặt. `Cache-Control: no-store`. Popup gọi lại mỗi 3 giây tới khi `status` khác `unpaid`.

```json
{ "order_code": "BK-20261106-001", "pay_ref": "BK20261106001", "amount": 360000,
  "status": "unpaid", "blocks": 3,
  "bank": { "bank_name": "…", "account_number": "…", "account_name": "…", "qr_url": "…" } }
```

- `pay_ref` = mã đơn bỏ gạch = **nội dung chuyển khoản**. `amount` = tổng các khối Chưa thanh toán (cùng tập với `POST /booking/orders/{code}/collect` tiền mặt). `bank` như trang thanh toán online.
- **`status` có 3 giá trị** (T-065, áp cho cả QR đơn và QR buổi / vé):

| `status` | Khi nào |
|---|---|
| `unpaid` | Còn khối Chưa thanh toán |
| `paid` | Hết khối chưa thu, **không có** khối Không thu được, và có ít nhất một khối Đã thanh toán. Khối đã hủy không chặn `paid` (đơn định kỳ hủy một buổi, các buổi còn lại trả QR → `paid`) |
| `closed` | Hết khối chưa thu nhưng có khối Không thu được, hoặc không có khối nào Đã thanh toán (hủy hết). Hiểu là đã xử lý ở máy khác, **không có tiền về**; popup không báo nhận tiền |

- Hết khối chưa thu: `amount = 0`, `blocks = 0`.
- **`since` và `qr_paid` (T-072, đã vào `dev`).** Lỗi cũ: đơn đã có khối Không thu được, mở QR cả đơn cho phần còn lại, tiền về đúng số thì tiền được áp đúng nhưng `status = closed` nên popup báo "xử lý ở máy khác". Cách sửa, **áp cho cả QR đơn lẫn QR buổi / vé** (`GET …/collect-qr?since=<ISO>`):
  - `since` = lúc mở popup, ISO 8601 **có múi giờ** (`2026-11-12T03:00:00Z` hoặc `…+07:00`). **Nhớ URL-encode dấu `+` (`%2B`)**, nếu không `+` thành khoảng trắng và bị coi là sai. Sai định dạng hoặc thiếu múi giờ → 422 `E-001`. "Tạo lại mã QR" giữ nguyên mốc đầu. Không gửi `since` → `qr_paid = false`.
  - Response thêm `qr_paid: bool` (mặc định `false`): **QR buổi / vé:** có dòng sổ `counter_qr` (tiền QR) chứa đúng khối hoặc vé đó với `occurred_at ≥ since`. **QR cả đơn:** **không còn khối chưa thu** và có dòng sổ `counter_qr` cho khối của đơn với `occurred_at ≥ since` (để một buổi trả bằng QR từng buổi, đơn còn buổi chưa thu, không làm popup cả đơn báo đã nhận tiền).
  - `status` **giữ nguyên nghĩa**, không đổi phá vỡ. Giao diện: `qr_paid = true` → "Đã nhận tiền chuyển khoản" (ưu tiên hơn `status`); `paid` hoặc `closed` mà `qr_paid = false` → "Đơn đã được xử lý ở máy khác" (`paid` mà không có tiền QR nghĩa là máy khác thu tiền mặt).
  - Đối chiếu code backend `be/T-072-qr-paid-since` @ `cf5ae1b`; không migration. Giao diện chưa kiểm.
- **Đã bỏ 409 `E-BOOK-4`** của QR đơn (đơn hủy hết nay trả 200 `closed`). Đơn có cả khối Đã thanh toán lẫn Không thu được → `closed` (ARCHITECT chốt).
- **Popup (T-058 sửa 10/11, chỉ giao diện, không đổi máy chủ):** chờ **5 phút**, đếm ngược "Còn m:ss"; hết giờ thì QR mờ, có nút "Tạo lại mã QR" (chờ thêm 5 phút) và kiểm lần cuối ngay lúc hết giờ. Bỏ dòng ghi chú "Chuyển thiếu hoặc thừa…". **Tiền về sau 5 phút vẫn được nhận nếu đúng số** và khối còn Chưa thanh toán: 5 phút chỉ là thời gian popup chờ, không có `expires_at`.

| Mã lỗi | HTTP | Khi nào |
|---|---|---|
| `E-BOOK-3` | 404 | Không có đơn (spec ghi `E-NOT-FOUND`, code dùng mã sẵn có) |
| `E-PAY-9` | 409 | "Chưa cài đặt nhận tiền chuyển khoản. Vào Cài đặt thanh toán hoặc thu tiền mặt." |

#### `GET /api/v1/front-desk/items/{code}/collect-qr` – QR từng buổi (T-065) và từng vé quầy (T-068)

Quyền `booking.collect` (không quyền → 403). `Cache-Control: no-store`. `{code}` là **mã con** của buổi (`BK-20261110-006-01`) hoặc **mã vé quầy** (`BK-20261110-002-V05`). Trả `CollectQrOut` như trên:

- `order_code` = mã của khối hoặc vé, `pay_ref` = mã đó bỏ gạch: mã con `BK2026111000601` (bắt đầu bằng mã đơn chung), mã vé `BK20261110002V05` (bắt đầu bằng mã sự kiện). `amount` = tiền của khối hoặc vé, `blocks = 1`, kèm `bank`.
- `status`: `unpaid` · `paid` (đã thu, QR hoặc tiền mặt; `amount = 0`) · `closed` (đã hủy hoặc Không thu được; `amount = 0`).
- **Không có 409 cho "khối không còn Chưa thanh toán"**: trả 200 với `status` để popup đang hỏi lại biết ngay.

| Mã lỗi | HTTP | Khi nào |
|---|---|---|
| `E-BOOK-3` | 404 | Không có mã đó |
| `E-PAY-1` | 422 | Booking hoặc vé **đặt online** ("Booking đặt online đã trả trước, không cần thu tiền." / "Vé đặt online đã trả trước, không cần thu tiền."). Trước T-068, vé trả "Vé sự kiện chưa hỗ trợ thu bằng QR." |
| `E-PAY-9` | 409 | Chưa cài nhận chuyển khoản |

#### Webhook SePay: cách đọc mã (T-065, T-068)

Đường dẫn không đổi. **Cách lấy mã thanh toán** (`payments.service.extract_code`), theo thứ tự:

1. Trong **nội dung** chuyển khoản: **mã vé** `BK\d{11}V\d{2}` (T-068), rồi **mã con** `BK\d{13}` (T-065), **trước** trường `code`. Nhiều mã khác nhau cùng loại → **không khớp** (không đoán).
2. Trường `code` dạng mã đơn.
3. `BK\d{11}` trong nội dung, chỉ khi đúng một mã khác nhau; không khớp khi còn chữ số theo sau nên mã con không bị đọc thành mã đơn. Ký tự đứng trước "BK" không bị chặn (ngân hàng có thể dính mã giao dịch của họ).

**Vì sao:** SePay tách `code` theo mẫu "BK + 11 số", nên nội dung `BK2026111000601` cho `code = BK20261110006` (mã đơn) và mã vé `…V05` bị cắt thành mã sự kiện. Không sửa thì tiền một buổi hoặc một vé bị áp vào cả đơn hoặc cả sự kiện. **Không cần đổi cấu hình SePay**: giữ mẫu "BK + 11 số" vẫn đúng, vì mã con và mã vé đọc từ nội dung.

Nếu **không có lượt online** cùng `pay_ref`, tìm theo loại mã:

| Mã | Tình huống | `outcome` |
|---|---|---|
| Mã đơn (`BK20261106001` → `BK-20261106-001`) | Số tiền **đúng bằng** tổng chưa thu | `applied`: mọi khối đó chuyển Đã thanh toán, `payment_method = transfer`, người thu "Hệ thống", `paid_at` = giờ giao dịch; một dòng sổ `in` / `transfer` / `counter_qr`, `reference = sepay:{id}`; audit `booking.counter_qr.paid` (loại "Thu tiền", "Thanh toán → Đã thanh toán, Phương thức QR") |
| Mã con (T-065) | Khối còn Chưa thanh toán và đúng số tiền của khối | `applied`: **chỉ khối đó** Đã thanh toán; một dòng sổ `in` / `transfer` / `counter_qr`; audit `booking.counter_qr.paid` (entity `booking`) |
| Mã vé (T-068) | Vé quầy còn Chưa thanh toán và đúng số tiền vé | `applied`: **chỉ vé đó** Đã thanh toán; một dòng sổ mục là vé; audit `booking.counter_qr.paid` (entity `ticket`); outbox `payment.collected` (kind `ticket`) |
| Bất kỳ | Lệch số, hoặc khối / vé đã thu, đã hủy, Không thu được | `refund_needed`: hoàn đủ, **không đụng** khối hay vé khác (không có màn xử lý tay; chủ sân hoàn ngoài hệ thống) |
| Bất kỳ | Mã không tồn tại, hoặc booking / vé online | `unmatched` |
| Mã sự kiện (không kèm `-Vnn`) | | `unmatched` như trước, không tự áp cho vé nào. Mã vé không tồn tại (`…V99`) cũng `unmatched` |

Khóa dòng booking hoặc vé như thu tiền mặt, nên tiền về cùng lúc với bấm tiền mặt thì chỉ một bên thu. Thu tiền mặt rồi mới chuyển khoản → `refund_needed`.

- Đối chiếu code backend `be/T-065-item-collect-qr` @ `4a23dbb` và `be/T-068-ticket-collect-qr` @ `8c93123` (nay đã vào `dev`). Không migration, không cấu hình mới. Hai ca QA cũ đỏ đã được QA sửa (`test_ac8_permissions`: nhân viên có `booking.collect` nay mở được QR đơn; đơn hủy hết nay là `closed`). Giao diện chưa kiểm.

#### `GET /api/v1/front-desk/orders`: còn phải thu (T-066, đã vào `dev`)

Mỗi `OrderOut` thêm hai trường, tính lúc đọc trong cùng truy vấn tổng hợp của danh sách, dùng đúng điều kiện `payment_status = 'unpaid'` mà "Thu cả đơn" tiền mặt và QR cả đơn dùng, nên **ba số luôn trùng nhau**:

- `unpaid_amount: int` (VND): tổng tiền các khối **Chưa thanh toán**, đã giảm % (là `amount` đã lưu trên khối).
- `unpaid_blocks: int`: số khối đó.
- Không tính khối đã thu, đã hủy, Không thu được. `total` giữ nghĩa cũ: tổng đơn sau giảm, bỏ khối đã hủy. `GET /front-desk/recurring` (màn Đơn định kỳ cũ) không đổi.

**Thử trên link dev hoặc local:** đơn Chưa thanh toán → `GET /front-desk/orders/{code}/collect-qr` → `POST /api/v1/payments/dev/simulate {pay_ref, amount}` → gọi lại `collect-qr` thấy `status = paid` → Lịch sử giao dịch có một dòng Chuyển khoản / Hệ thống / `counter_qr`.

#### Migration `e3a17c9b5d24` (backfill) – **production phải backup và thử trên bản sao dữ liệu thật trước**

Nối sau `bb86440fad96`. Tạo hai bảng sổ và **điền dữ liệu cũ** từ `booking` / `ticket`.

> **Lỗi lần đưa lên dev đầu (PR #56):** migration T-019 (`5b98d354dd77`) từng tách mỗi booking cũ thành một đơn riêng, nên một giao dịch SePay cũ trả 2 khối thành ra phủ 2 đơn. Khóa gộp cũ có `order_id` sinh 2 dòng sổ cùng `reference`, vi phạm `uq_payment_entry_tenant_reference` → CD đỏ, dev 502. Đã sửa **ngay trong migration** (không thêm revision) ở `2f2fab6`.

- **Dòng `in` có `gateway_ref`** (booking và vé): gộp theo `(tenant, gateway_ref bỏ đuôi :n)`: **một giao dịch SePay = một dòng sổ**, `reference` = `gateway_ref` bỏ đuôi `:n`. Dòng phủ nhiều đơn lấy `order_code` = **mã đơn nhỏ nhất** (so theo `COLLATE "C"`). Hai giao dịch SePay khác nhau cùng đơn, cùng giây vẫn ra 2 dòng.
- **Dòng `in` không có `gateway_ref`** (tiền mặt, QR quầy cũ): gộp theo `(order_id, paid_at, payment_method, collected_by_type/id/label)` với booking; với vé là `(session_id, checkout_id, customer_ref, paid_at, payment_method, collected_by…)`. Điều kiện chung: `paid_at` có, trạng thái `paid` hoặc `cancelled`, `amount > 0`.
- **`refund`:** không đổi, gộp theo `(đơn, cancelled_at, phương thức gốc, cancelled_by_*)`, `reference` để trống; tiền = `refund_amount`.
- `source` = `online` khi `online_transfer`, còn lại `counter`. SePay: người thu "Hệ thống". Mục 0 đ bỏ qua.
- Test migration kiểm: Σ `in` − Σ `refund` = Σ đã thu − Σ `refund_amount` trên booking và vé (gồm ca "một reference, hai đơn" và "một reference, hai vé, hai khách"); up / down / up; `alembic check` sạch. Downgrade xóa hai bảng.
- **Dev:** RELEASE chạy thử trên bản sao DB dev trước khi đẩy: Σ sổ `in` = Σ nguồn = 13.704.000 đ; `sepay:42637` = 1 dòng 600.000 đ, 2 mục.
- **Trước production,** chạy truy vấn đọc này để biết có bao nhiêu giao dịch phủ nhiều đơn (với bản sửa thì kết quả nào cũng chạy được):

```sql
SELECT regexp_replace(gateway_ref, ':[0-9]+$', ''), count(DISTINCT order_id)
FROM booking.booking WHERE gateway_ref IS NOT NULL
GROUP BY 1 HAVING count(DISTINCT order_id) > 1;
```

- Không biến cấu hình mới.

## 6. Biến môi trường

Khai báo trong `backend/app/core/config.py`, mẫu ở `backend/.env.example`.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `ALLOWED_ORIGINS` | `["http://localhost:3000"]` | Origin được gửi request ghi kèm cookie (chống CSRF). Production: `["https://chienthang.superbai.vip"]`; dev: `["https://chienthang-dev.superbai.vip"]`. Worktree FRONTEND chạy cổng 3102 phải thêm `http://localhost:3102` |
| `TRUSTED_PROXY_COUNT` | `0` | Số proxy tin cậy đứng trước API để lấy IP thật từ `X-Forwarded-For`. **Trên server dev và production đặt `1`**: Caddy ghi `X-Forwarded-For` = IP client, Next chuyển nguyên và không nối thêm. Đặt `2` sẽ lấy nhầm IP container web (đo trên dev: `172.19.0.6`) → mọi người dùng chung một bộ đếm, dễ dính 429. `0` (mặc định, dùng khi chạy cục bộ không qua proxy) = dùng IP kết nối trực tiếp; nếu đặt `0` trên server thì cũng chung một bộ đếm |
| `RATE_LIMIT_ENABLED` | `true` | Bật/tắt rate limit |
| `RATE_LIMIT_PER_MINUTE` | `120` | Giới hạn mỗi khách / hội viên đã đăng nhập |
| `RATE_LIMIT_IP_PER_MINUTE` | `1200` | Giới hạn mỗi IP (cả sân chung WiFi ra một IP) |
| `RATE_LIMIT_WEBHOOK_PER_MINUTE` | `6000` | Webhook báo tiền, mỗi IP |
| `MAX_BODY_BYTES` | `65536` | Kích thước body tối đa |
| `TENANT_ID` | `1` | Tenant của bản chạy này (mỗi dự án một bản chạy) |
| `ENV` | `development` | Chỉ nhận `development` (máy dev) · `staging` (link dev công khai) · `production`. Giá trị khác → API không khởi động. `staging` và `production` bắt buộc `SECRET_KEY` ≥ 32 ký tự và **tắt `/docs`, `/api/v1/openapi.json`** |
| `PAYMENTS_ENCRYPTION_KEY` | trống | Khóa Fernet (44 ký tự base64 urlsafe = 32 byte) mã hóa khóa webhook lưu trong DB (T-012). **Secret. Bắt buộc khi `ENV=staging`/`production`** (thiếu hoặc sai dạng → API không khởi động). `development` thiếu → khóa tạm + log cảnh báo. Đổi hoặc mất khóa này thì khóa webhook đã lưu không đọc được (webhook 503, đặt online tự tắt) cho tới khi Admin nhập lại |
| `SEPAY_BANK_CODE` | trống | **Dự phòng** (chỉ dùng khi chưa có cài đặt lưu trên trang, mục 10.7). Mã ngân hàng cho `qr.sepay.vn` (ví dụ `Vietcombank`) |
| `SEPAY_BANK_NAME` | trống | Tên ngân hàng hiển thị cho khách |
| `SEPAY_ACCOUNT_NUMBER` | trống | Số tài khoản nhận tiền. Webhook báo tiền vào tài khoản khác sẽ bị bỏ qua (`ignored`) |
| `SEPAY_ACCOUNT_NAME` | trống | Tên chủ tài khoản hiển thị cho khách |
| `SEPAY_WEBHOOK_SECRET` | trống | Khóa ký webhook (HMAC). **Secret – không ghi vào repo, board hay tin nhắn** |
| `SEPAY_TIMESTAMP_TOLERANCE_SECONDS` | `0` | `0` = không chặn theo tuổi của timestamp; `> 0` = lệch quá số giây này → 401 |
| `ONLINE_HOLD_MINUTES` | `5` | Thời gian giữ chỗ online |
| `ONLINE_HOLD_GRACE_SECONDS` | `60` | Ân hạn **chỉ để nhận tiền báo trễ** sau khi hết giữ chỗ. **Từ 13/11 khung mở lại ngay tại `expires_at`**, không còn bị chiếm trong ân hạn (mục 10.9) |
| `PAYMENTS_SIMULATE` | `false` | Bật `POST /payments/dev/simulate` (giả lập tiền về). `ENV=production` mà bật → API **không khởi động** |
| `FIRST_ADMIN_PHONE` **(T-013)** | `0912345678` | Thay `FIRST_ADMIN_EMAIL`. SĐT Admin đầu tiên. Migration T-013 cũng dùng biến này để gán SĐT cho Admin cũ chưa có; **thiếu hoặc sai → migration dừng**. Production: SĐT thật, phải có trong `.env` **trước** khi deploy |
| `FIRST_ADMIN_PASSWORD` | `Admin@12345` (mẫu, `.env.example`) | Chỉ dùng khi **chưa có Admin**; không bao giờ ghi đè mật khẩu Admin đã có. Production từ chối mật khẩu mẫu hoặc yếu |
| `REFRESH_TOKEN_DAYS` **(T-077)** | `30` | Hạn refresh token của khách (trước đây 14); mỗi lần làm mới cấp token mới nên chỉ đăng xuất khi 30 ngày không mở. Cookie `refresh_token` nay `Path=/` |
| `ADMIN_SESSION_IDLE_DAYS` **(T-077)** | `30` | Phiên Admin/nhân viên hết hạn sau N ngày không dùng; đang dùng tự gia hạn (tối đa 1 lần/giờ). Thay `ADMIN_SESSION_HOURS` (12 giờ cứng, T-013) |
| `LOGIN_MAX_ATTEMPTS` · `LOGIN_LOCK_MINUTES` | `5` · `15` | Số lần sai liên tiếp và thời gian khóa tài khoản |
| `LOGIN_IP_MAX_ATTEMPTS` · `LOGIN_IP_WINDOW_MINUTES` | `20` · `15` | Giới hạn lần sai theo IP |
| `REGISTER_IP_MAX_PER_HOUR` | `10` | Đăng ký tài khoản khách theo IP |
| `OTP_TTL_MINUTES` · `OTP_MAX_ATTEMPTS` · `OTP_RESEND_SECONDS` | `5` · `5` · `60` | Hạn mã, số lần nhập sai, giãn cách gửi lại |
| `OTP_MAX_PER_HOUR` · `OTP_IP_MAX_PER_HOUR` | `5` · `100` | Số mã tối đa mỗi giờ theo SĐT và theo IP |
| `OTP_RESET_TOKEN_MINUTES` · `BOOKING_PHONE_TOKEN_MINUTES` | `10` · `30` | Hạn `reset_token` (quên mật khẩu) và `phone_token` (đặt online) |
| `OTP_TEST_MODE` | `false` | Chế độ thử OTP, mục 11.5. `true` cùng `ENV=production` → API **không khởi động** |
| `ZALO_APP_ID` · `ZALO_SECRET_KEY` · `ZALO_REFRESH_TOKEN` · `ZALO_TEMPLATE_OTP` | trống | Gửi OTP qua Zalo ZNS. **Chưa dùng được** (client còn `TODO`). Secret – không ghi vào repo |
| `SMTP_USER` · `SMTP_PASSWORD` · `SMTP_FROM_NAME` | trống | Gửi mã quên mật khẩu và xác minh email từ Gmail (mục 11.4). `SMTP_PASSWORD` là **mật khẩu ứng dụng**, secret – không ghi vào repo. Thiếu user hoặc mật khẩu → coi như chưa có kênh email |
| `SMTP_HOST` · `SMTP_PORT` | `smtp.gmail.com` · `587` | 587 = STARTTLS bắt buộc; 465 = TLS ngay từ đầu |
| `EMAIL_OTP_TTL_MINUTES` · `EMAIL_MAX_PER_DAY` · `OTP_MAX_PER_DAY` | `10` · `400` · `10` | Hạn mã qua email; trần thư mỗi 24 giờ của cả web; trần mã mỗi 24 giờ của một SĐT (chỉ khi có kênh email) |
| `GOOGLE_CLIENT_ID` | trống | Đăng nhập Google (backend kiểm `aud`). Frontend dùng `NEXT_PUBLIC_GOOGLE_CLIENT_ID` (công khai, truyền lúc build qua biến repo `GOOGLE_CLIENT_ID`) |

**Biến đánh dấu (T-013)** có trong `dev`; giá trị mặc định khớp `backend/.env.example`.

**Bật đặt online**: từ T-012 Admin cài trên trang (mục 10.7); các biến `SEPAY_*` chỉ là dự phòng khi **chưa có dòng cài đặt trong DB**. Khi dùng `.env`, đặt online bật khi đủ 5 biến `SEPAY_*` đầu (mã NH, tên NH, số TK, tên chủ TK, secret). Thiếu thì `online_enabled=false`:
khách vẫn xem lịch nhưng không đặt được (`E-WEB-5`, giao diện hiện "gọi hotline").
**(T-013)** Ngoài SePay, đặt online còn cần **kênh OTP**: đủ 4 biến `ZALO_*` **hoặc** `OTP_TEST_MODE=true`. Thiếu kênh OTP thì xử lý như thiếu SePay (`online_enabled=false`, `E-WEB-5`). Vì Zalo chưa làm, production chỉ đặt tại quầy cho tới khi có Zalo.

Rate limit dùng Redis. Redis lỗi thì cho qua và ghi log (không chặn người dùng).

**Đã bỏ** (T-006): `OPEN_TIME`, `CLOSE_TIME`, `SLOT_MINUTES`, `MIN_BOOKING_MINUTES`, `MAX_ADVANCE_DAYS`, `HOLD_MINUTES`.
Giờ mở cửa, cao điểm, giá theo từng sân trong booking engine; thời gian giữ chỗ nằm trong `tenant.settings`. Còn dòng cũ trong `.env` thì vô hại (bị bỏ qua).

## 7. Worker (ARQ)

Chạy bằng `arq app.workers.worker.WorkerSettings`.

| Job | Chu kỳ | Việc |
|---|---|---|
| `publish_booking_outbox` | mỗi 2 giây | Đọc outbox của engine, phát sự kiện nội bộ (vd. `booking.created`) |
| `expire_holds` | mỗi 30 giây | Giữ chỗ quá `expires_at` → hết hạn, nhả khung. Giữ chỗ quá hạn không hiện trên lịch và không chặn đặt dù job chưa chạy. Từ T-008 cũng đóng lượt thanh toán online `pending` quá `expires_at` + ân hạn (→ `expired`; **thao tác đặt mới đóng ngay lượt đã quá `expires_at` đang chiếm đúng chỗ muốn đặt, không chờ ân hạn**; lượt quá hạn ở chỗ khác vẫn chờ hết ân hạn, mục 10.9) và phát `checkout.expired` nếu lượt đó đã nhận một phần tiền |
| `send_play_reminders` **(T-076)** | mỗi 5 phút (giây 0) | Nhắc "Sắp đến giờ chơi" cho hội viên có tài khoản: hộp thông báo và Web Push, mỗi khối hoặc vé một lần (mục 14.4). Cùng `push_test`, `push_member_notification`, `push_staff` là job xếp từ handler |
| `purge_audit_log` | hằng ngày 03:15 | Xóa dòng nhật ký quá 12 tháng |
| `purge_idempotency_keys` | mỗi giờ (phút 5) | Xóa key quá 24 giờ |
| `purge_otp_codes` (T-013) | mỗi giờ (phút 35) | Xóa mã OTP quá 24 giờ |
| `play_rooms_tick` (T-017) | mỗi phút (giây thứ 10) | Tạo phòng chơi còn thiếu cho booking hôm nay và ngày mai chưa kết thúc, và cho lượt `phone:` (đặt online lúc chưa có hồ sơ) của mọi ngày tới mà số đó nay đã là hội viên (backfill lúc deploy, lưới an toàn khi lỡ sự kiện; idempotent theo mã booking); đóng phòng quá giờ. Mục 13.2 |
| `purge_member_notifications` (T-017) | hằng ngày 03:40 | Xóa thông báo hội viên quá 90 ngày |
| `send_zalo_otp` (T-013) | theo yêu cầu | Gửi OTP qua Zalo ZNS. **Hiện là stub, chưa gửi thật** |
| `send_email_otp` | theo yêu cầu | Gửi mã qua email (SMTP). Lỗi tạm thời thử lại 2 lần; sai mật khẩu ứng dụng thì không thử lại, log rõ. Log không có mã, địa chỉ, mật khẩu |

Job `expire_pending_bookings` của luồng cũ đã bỏ.

## 8. Luồng đặt sân cũ đã gỡ (T-006)

Các route sau **trả 404**: `/bookings*`, `/admin/bookings*` (kể cả `/payments`), `/courts`, `/admin/courts*`, `/venue/config`, `/price-rules`, `/admin/price-rules*`.
Module `bookings`, `courts`, `payments` đã xóa khỏi code. Còn giữ: `auth`, `content`, `notifications`.

- Bảng cũ `courts`, `price_rules`, `bookings`, `booking_slots`, `payments` được **đổi tên** thành `legacy_*` bằng migration (**không xóa dữ liệu**, downgrade đổi lại). `alembic check` bỏ qua các bảng `legacy_*`. Xóa hẳn ở một task sau khi người dùng xác nhận.
- Trước khi lên production cần đếm đơn cũ còn hiệu lực (RELEASE báo người dùng).
- `GET /admin/users` đã đổi thành `GET /admin/staff` (mục 11); danh sách nhân viên không có trường SĐT.
- Trang chủ lấy bảng giá từ `GET /booking/prices/public`; khu đặt online tạm thay bằng thông tin đặt tại quầy cho tới khi có Web khách hàng (T-008).

## 9. Chạy thử cục bộ

```powershell
cd backend
.venv\Scripts\alembic upgrade head        # tạo schema booking, audit_log, idempotency_keys, bảng booking/session/ticket
.venv\Scripts\python -m app.scripts.seed  # admin đầu tiên; khi ENV khác production: sân S01–S06, bảng giá, Lễ/Tết 2026, 10 hội viên, 4 hồ sơ tạm
.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

Hoặc cả DB + API + web bằng một lệnh ở gốc repo: xem README mục "Chạy dev". Compose của dev/production đặt `ENV=production` nên seed bỏ qua dữ liệu demo;
muốn nạp demo trên server dev thì chạy một lần với `ENV=development` (việc của RELEASE).
Migration quay lui được (`alembic downgrade`), không xóa dữ liệu bảng cũ.

## 10. Đặt online, thanh toán QR SePay, tra cứu (T-008)

> Đã có trong `dev` (PR #16). Đối chiếu code: `backend/app/modules/web_booking/`, `payments/`, `booking_engine/online_service.py`.

### 10.1 Luồng

1. Khách xem lịch: `GET /web/booking/calendar` (không cần đăng nhập).
2. Chọn ô, nhập họ tên + SĐT. **(T-013)** Khách bấm "Gửi mã" (`POST /web/booking/phone/request`), nhập OTP (`POST /web/booking/phone/verify` → `phone_token`); khách đã đăng nhập với SĐT đã xác minh thì bỏ qua bước này. Rồi `POST /web/booking/checkouts` → server giữ chỗ **5 phút**, cấp **một mã đơn** `BK-YYYYMMDD-NNN` (T-019; trước đó mỗi dải giờ liền nhau của từng sân một mã) và mã con `{mã đơn}-NN` cho từng dải giờ liền nhau của từng sân, trả `token` (chỉ trả **một lần**) và thông tin chuyển khoản.
3. Khách quét QR, chuyển khoản với **nội dung = `pay_ref`**. Trang hỏi `GET /web/booking/checkouts/{token}` (mỗi 3 giây).
4. SePay báo tiền về qua webhook → server đủ tiền thì **trong cùng transaction** tạo booking (`source=online`, cùng mã đã cấp, gắn vào đơn, `payment_status=paid`, `payment_method=online_transfer`) và đóng lượt thanh toán `paid`.
5. Quá `expires_at` mà chưa đủ tiền → **khung mở lại ngay** (từ 13/11, mục 10.9); worker đóng lượt `expired` sau `expires_at` + 60 giây (ân hạn chỉ để nhận tiền báo trễ). Tiền về sau đó **không** tạo booking: giao dịch ghi `outcome = refund_needed` vào `payments.bank_transaction`; không có màn xử lý, chủ sân đối soát và hoàn tiền ngoài hệ thống (SePay hoặc ngân hàng).

`pay_ref` = **mã đơn** bỏ gạch (`BK-20261020-023` → `BK20261020023`; T-019, trước đó là mã booking đầu tiên). Booking online hiện trên lịch quầy như T-006 (Đỏ, nguồn Online).

### 10.2 API công khai – tiền tố `/api/v1/web/booking`

| Method | Path | Rate limit | Ghi chú |
|---|---|---|---|
| GET | `/calendar?date=YYYY-MM-DD` | 300/phút/IP | `Cache-Control: no-store`. Ngày đã qua → 422 `E-WEB-2` |
| POST | `/checkouts` → 201 | 6 lần/10 phút/IP (tính cả lần lỗi) | Cần `Origin` hợp lệ và `Idempotency-Key`. Thiếu cấu hình SePay → 503 `E-WEB-5` |
| POST | `/phone/request` → 202 **(T-013)** | theo mục 11.4 | Body `{phone}` → `{resend_after}`; chế độ thử thêm `test_otp`. Cần `Origin`, không cần đăng nhập |
| POST | `/phone/verify` **(T-013)** | theo mục 11.4 | Body `{phone, otp}` → `{phone_token, expires_at, account_verified}`. Khách đang đăng nhập có SĐT tài khoản trùng SĐT vừa xác minh → `account_verified: true` và tài khoản được đánh dấu đã xác minh, lần đặt sau bỏ qua OTP. Không gắn SĐT cho tài khoản chưa có SĐT, không gộp (việc đó qua `/auth/phone/*`). **(T-021)** Có đổi: xem mục 12.11 (khách đăng nhập xác minh xong là hội viên; thêm `became_member`, `member_code`, `account_merged`, `reason` vào phản hồi; tài khoản Google chưa có SĐT được gắn SĐT) |
| GET | `/checkouts/{token}` | 600/phút/IP | `no-store`. Token sai → 404 `E-WEB-6`. **(T-023)** Thêm `kind` và `event`, xem mục 10.8 |
| GET | `/events/{code}` **(T-023)** | 300/phút/IP (chung nhóm với `/calendar`) | Chi tiết sự kiện công khai, `no-store`. Mục 10.8 |
| POST | `/event-checkouts` → 201 **(T-023)** | 6 lần/10 phút/IP (chung với `/checkouts`) | Mua vé sự kiện. Cần `Origin` và `Idempotency-Key`. Mục 10.8 |
| POST | `/lookup` | 10/phút/IP | Cần `Origin`; **không** cần `Idempotency-Key` |

Vượt rate limit → 429 `E-SEC-5`. Không cần cookie.

**`GET /calendar`** → `{date, server_now, online_enabled, hold_minutes, columns[], resources[]}`;
`resources[]` = `{code, name, slots[]}`, mỗi ô `{start_hour, state, price, band, taken, capacity}`.

| `state` | Ý nghĩa | Trường kèm theo |
|---|---|---|
| `free` | Trống, bán được | `price` (VND), `band` (`offpeak`/`peak`) |
| `booked` | Đã có booking **hoặc** người khác đang giữ chỗ | – |
| `event` | Sự kiện | `taken`, `capacity`, **(T-023)** `event_code` (mở chi tiết và mua vé, mục 10.8); ô khác có `event_code = null` |
| `closed` | Không bán: khung đã bắt đầu/đã qua, hoặc ngoài giờ mở của sân | – |

Trường không dùng có giá trị `null`. Response **không** chứa tên, SĐT, mã hay ghi chú của ai. Sân ngừng hoạt động không có trong danh sách.

**`POST /checkouts`** – body (trường lạ bị từ chối):

```json
{ "date": "2026-10-20",
  "slots": [{ "resource_code": "S01", "start_hour": 19 }, { "resource_code": "S01", "start_hour": 20 }],
  "full_name": "Phạm Quang Minh", "phone": "0935 240 123", "note": "cần mượn vợt",
  "phone_token": "…từ /phone/verify (T-013)…" }
```

- Tối đa **16** ô/lần, trong **một ngày**, nhiều sân được. Không giới hạn số ngày đặt trước. `note` ≤ 200 ký tự, họ tên 1–100 ký tự.
- SĐT chuẩn hóa như quầy (bỏ khoảng trắng/chấm/gạch, `+84` → `0`), phải là `0` + 9 chữ số.
- **Không gửi giá hay tổng tiền**: server tự tính từ bảng giá hiện hành và chốt lúc đặt.
- Một SĐT chỉ có **1 lượt đang chờ** thanh toán (lượt thứ hai → 409 `E-WEB-4`, kèm đơn cũ để thanh toán hoặc hủy: mục 10.9).
- **(T-013) Phải xác minh SĐT bằng OTP trước khi giữ chỗ.** Body thêm `phone_token`, lấy từ `POST /phone/verify`. Thiếu, sai, hết hạn (30 phút) hoặc khác SĐT trong body → 403 `E-WEB-8`. Một `phone_token` dùng được cho nhiều lượt checkout của **cùng SĐT** trong hạn. **Ngoại lệ:** khách đã đăng nhập, SĐT đã xác minh và trùng body thì không cần `phone_token`. `/tra-cuu` (mã + SĐT) và đặt tại quầy **không** cần OTP.
- Trùng khung do exclusion constraint → 409 `E-WEB-3`, không tạo gì. Hai máy bấm cùng lúc: đúng một bên thành công.

→ 201:

```json
{ "token": "…43 ký tự…", "status": "pending", "expires_at": "…+07:00", "server_now": "…+07:00",
  "amount": 288000, "paid_amount": 0, "paid_at": null, "order_code": "BK-20261020-023", "pay_ref": "BK20261020023",
  "bank": { "bank_name": "…", "account_number": "…", "account_name": "…", "qr_url": "https://qr.sepay.vn/img?…" },
  "customer": { "full_name": "Phạm Quang Minh", "phone_masked": "0935 xxx 123" },
  "items": [{ "code": "BK-20261020-023-01", "resource_code": "S01", "resource_name": "Sân 1", "play_date": "2026-10-20",
              "start_hour": 19, "start_time": "19:00", "end_time": "21:00", "hours": 2, "amount": 288000 }] }
```

- **(T-019)** `order_code` là mã khách thấy; `items[].code` là mã con, giao diện **không hiện** cho khách.
- `token` chỉ có ở lần tạo; server chỉ lưu hash (SHA-256) và không đưa token vào log. Client giữ token để mở `/thanh-toan/{token}`, **không** đặt vào query string.
- `status`: `pending` → `paid` hoặc `expired`. `bank` chỉ có khi `pending` (các trạng thái khác là `null`).
- Đếm ngược theo `expires_at` và `server_now` (bù lệch giờ máy khách), không theo đồng hồ máy.

**`GET /checkouts/{token}`** → cùng dạng, không có `token`.

**`POST /lookup`** – body `{"code": "bk20261020023", "phone": "0935240123"}`. Mã nhận có/không gạch, hoa/thường, khoảng trắng thừa.

→ 200 `{order_code, status, play_date, hours, customer_name, phone_masked, amount, payment_method_label, paid_at, items[], pending}`. **(T-019)** Nhận mã đơn **hoặc** mã con (kể cả viết liền `bk2026103000302`) kèm SĐT và trả **cả đơn**: `amount`, `hours` là tổng của đơn; `items[]` = `{code, resource_name, start_time, end_time, hours, amount, status}` (mã con, không hiện cho khách). Đã **bỏ** các trường cấp trên cùng `code`, `resource_name`, `start_time`, `end_time`. `status` của đơn: còn khối chưa thu → `unpaid`; mọi khối đã thu → `paid`; còn lại → `uncollectible`; lượt chưa thành đơn → `pending` / `expired`.

| `status` | Ý nghĩa |
|---|---|
| `paid` | Đã thanh toán |
| `unpaid` | Chưa thanh toán (booking quầy) |
| `uncollectible` | Không thu được |
| `pending` | Giữ chỗ còn hạn; có `pending: {expires_at, server_now, pay_ref, amount, bank}` (`amount` là tổng cả lượt) |
| `expired` | Giữ chỗ hết hạn |

Sai mã, mã con không thuộc SĐT, **hay** sai SĐT đều trả cùng 404 `E-WEB-7`. SĐT luôn che. **(T-023)** Mã đơn vé (`BK-…` của lượt mua vé) và mã vé `{mã sự kiện}-Vnn` cũng tra được, xem mục 10.8.

### 10.3 Mã lỗi

| Code | HTTP | Thông điệp / khi nào |
|---|---|---|
| E-WEB-1 | 422 | Theo trường: "Vui lòng nhập họ tên." · "Số điện thoại không hợp lệ — cần đủ 10 số." · "Ghi chú tối đa 200 ký tự." · "Chọn ít nhất 1 khung giờ." · "Mỗi lần đặt tối đa 16 khung giờ." |
| E-WEB-2 | 422 | "Không đặt được ngày đã qua." hoặc khung đã qua, ngoài giờ mở cửa, sân ngừng hoạt động |
| E-WEB-3 | 409 | "Khung giờ vừa có người đặt. Vui lòng chọn khung khác." Kèm `detail.conflicts: [{resource_code, start_hour}]` |
| E-WEB-4 | 409 | "Bạn còn đơn chưa thanh toán. Hãy thanh toán hoặc hủy đơn đó để đặt đơn mới." (**T-023:** chung cho đặt sân và mua vé, ràng buộc `uq_checkout_pending_phone`). Kèm `detail.pending` (mục 10.9) |
| E-WEB-12 | 409 | **(PR ngoài nhóm, mục 10.9)** Không hủy được giữ chỗ: `detail.reason` = `paid` / `partially_paid` / `expired` |
| E-WEB-5 | 503 | Đặt online đang tạm ngưng (chưa đủ cấu hình SePay; từ T-013 còn thiếu cả kênh OTP). Gọi hotline |
| E-WEB-6 | 404 | "Không tìm thấy lượt thanh toán." (token sai hoặc không có) |
| E-WEB-7 | 404 | "Không tìm thấy booking. Kiểm tra lại mã và số điện thoại." |
| E-WEB-8 | 403 | **(T-013)** "Vui lòng xác minh số điện thoại trước khi thanh toán." (T-023 đổi câu, dùng chung cho đặt sân và mua vé). Thiếu/sai/hết hạn `phone_token`, hoặc token của SĐT khác |
| E-WEB-9 | 409 | **(T-023)** Sự kiện đã bắt đầu ("…đã bắt đầu, không mua vé online được.") hoặc đã hủy ("Sự kiện đã bị hủy.") |
| E-WEB-10 | 409 | **(T-023)** "Sự kiện đã hết chỗ." hoặc "Sự kiện chỉ còn n chỗ.", kèm `detail.remaining` |
| E-WEB-11 | 409 | **(T-023)** Giá vé 0: "…không bán vé online. Vui lòng đăng ký tại quầy." |
| E-019 | 422 | Thiếu giá cho một khung |
| E-SEC-1 | 403 | Thiếu hoặc sai `Origin`/`Referer` (`POST /checkouts`, `POST /lookup`) |

`E-PAY-1` vẫn là lỗi Không thu được của T-006 (mục 5), không phải lỗi thanh toán online.

### 10.4 Webhook SePay – `POST /api/v1/payments/sepay/webhook`

Ngoại lệ có chủ đích của ADR-004: **không** cookie, **không** `Origin`, **không** `Idempotency-Key`. Xác thực bằng HMAC (ADR-001); chống trùng bằng khóa duy nhất (`provider`, `id` của SePay). Route không có trong OpenAPI.

| Mục | Quy tắc |
|---|---|
| Header | `X-SePay-Timestamp` (chuỗi số) và `X-SePay-Signature` **dạng `sha256=<hex>`** – thiếu tiền tố `sha256=` → 401 |
| Chữ ký | `HMAC-SHA256(khóa webhook, "{timestamp}.{raw_body}")` (khóa Admin lưu ở trang Cài đặt thanh toán, hoặc `SEPAY_WEBHOOK_SECRET` khi chưa lưu – mục 10.7), so sánh hằng thời gian, tính trên **body gốc** (đừng parse lại). Next rewrite và Caddy phải giữ nguyên body và header `X-SePay-*` |
| Trả về | Luôn `{"success": true\|false}`. Chưa cấu hình secret → 503; thiếu/sai chữ ký hoặc timestamp → 401; body sai (không phải JSON object, thiếu `id`, `transferType` ∉ `in`/`out`, `transferAmount` không phải số nguyên > 0) → 400; lỗi DB → 500 (SePay sẽ gửi lại) |
| Trùng | Cùng `id` đã ghi → 200 `{"success": true}`, không cộng tiền lần hai |
| Bỏ qua | `transferType=out`, hoặc `accountNumber` khác `SEPAY_ACCOUNT_NUMBER` → ghi lại với `outcome=ignored` |
| Lấy mã | Trường `code`; nếu `null` thì tìm `BK` + 11 chữ số trong `content` (không phân biệt hoa thường), chỉ dùng khi tìm thấy đúng **một** mã khác nhau |

Kết quả ghi vào `payments.bank_transaction.outcome`:

| `outcome` | Khi nào | `refund_amount` |
|---|---|---|
| `applied` | Đủ tiền, đã tạo booking | Phần trả thừa (nếu có) |
| `partial` | Chuyển thiếu; lượt vẫn chờ, lần sau cộng dồn | 0 |
| `refund_needed` | Lượt đã `paid`, đã `expired` hoặc tiền về sau ân hạn; **không** tạo booking | Cả giao dịch (lượt hết hạn: cộng cả các lần `partial` trước, mỗi giao dịch đúng số của nó) |
| `unmatched` | Không có mã, hoặc không có lượt mang `pay_ref` đó | 0 |
| `ignored` | Tiền ra hoặc sai tài khoản | 0 |

Hạn nhận tiền: giờ giao dịch (`transactionDate`, giờ VN) ≤ `expires_at` + 60 giây. Trả đủ tiền ở hai webhook gần nhau cho cùng lượt → chỉ tạo booking một lần.
Khi booking online được tạo, module `members` tạo hồ sơ tạm theo SĐT nếu chưa có (giữ tên cũ nếu đã có); lỗi bước này không làm mất booking.

### 10.5 Giả lập tiền về (chỉ link dev)

Màn "Tiền về cần xử lý" (`/admin/tien-ve`, `GET /payments/bank-transactions`, `POST …/resolve`) **đã gỡ** theo yêu cầu chủ sân (02/11/2026): hai route trả 404. Webhook vẫn ghi mọi giao dịch vào `payments.bank_transaction` (kể cả không khớp mã, trả thừa, cần hoàn); tiền cần hoàn đối soát trên SePay hoặc ngân hàng.

| Method | Path | Quyền | Ghi chú |
|---|---|---|---|
| POST | `/payments/dev/simulate` | `payments.simulate` + `PAYMENTS_SIMULATE=true` | Body `{"pay_ref": "BK20261020023", "amount": 288000}`; `Idempotency-Key`. Cờ tắt → **404 với mọi người**. Đi đúng đường xử lý của webhook (id giả `sim-<uuid>`, bỏ qua kiểm chữ ký) |

`BankTransactionOut`: `{id, provider, provider_txn_id, received_at, transaction_at, amount, content, code, outcome, refund_amount, booking_codes[]}`.
Staff gọi → 403 `E-AUTH-2`; khách → 401/403.

### 10.6 Thử trên máy dev (không cần tài khoản SePay)

Xem README mục "Đặt online và SePay" – có sẵn các biến giả và các bước giả lập tiền về. Từ T-012, có thể nhập tài khoản và khóa giả ngay trên trang Cài đặt thanh toán thay cho `.env` (mục 10.7).

### 10.7 Cài đặt thanh toán do Admin tự nhập (T-012)

> Đã có trong `dev` (PR #16). Đối chiếu code: `backend/app/modules/payments/settings_service.py`, `config.py`, `banks.py`. Hướng dẫn cho chủ sân: README mục "Hướng dẫn chủ sân cài SePay".

Admin nhập ngân hàng, số tài khoản, tên chủ, khóa webhook và công tắc **Nhận đặt online** trên `/admin/cai-dat/thanh-toan` thay vì ghi `SEPAY_*` vào `.env` server.

| Method | Path | Quyền | Ghi chú |
|---|---|---|---|
| GET | `/payments/settings` | `payments.settings` | Cấu hình đang hiệu lực + trạng thái |
| PUT | `/payments/settings` | `payments.settings` | `Idempotency-Key` + `Origin`. Mỗi lần lưu bắt buộc `current_password` |
| GET | `/payments/banks` | `payments.settings` | `[{code, short_name, name}]`, 30 ngân hàng, mã VietQR (`VCB`, `BIDV`, `ICB`, `MB`, `TCB`, `ACB`…) |

`GET /payments/settings` → `{bank_code, bank_name, account_number, account_name, online_toggle, online_enabled, missing[], secret_set, secret_last4, webhook_url, pay_code_hint, last_webhook_at, updated_at, updated_by_label, pending_checkouts, simulate_enabled}`:

- `missing[]` ⊂ `bank`, `account_number`, `account_name`, `webhook_secret` (chỉ tính theo nguồn đang dùng). `online_enabled` = `online_toggle` **và** `missing` rỗng.
- Khóa webhook **không bao giờ** có trong response, log hay nhật ký; chỉ có `secret_set` và `secret_last4` (4 ký tự cuối).
- `webhook_url` = `ALLOWED_ORIGINS[0]` + `/api/v1/payments/sepay/webhook`. `pay_code_hint` = "BK + 11 chữ số".
- `last_webhook_at`: cập nhật mỗi webhook có **chữ ký hợp lệ** (kể cả "Gửi thử" của SePay), **chỉ khi đã có dòng cài đặt** (đang dùng `.env` thì không có mốc này).
- `pending_checkouts`: số lượt đặt online đang chờ thanh toán. `simulate_enabled` = `PAYMENTS_SIMULATE` bật và không phải production.

`PUT /payments/settings` – body (trường lạ bị từ chối):

```json
{ "bank_code": "VCB", "account_number": "0123456789", "account_name": "Nguyễn Văn Đạt",
  "online_toggle": true, "webhook_secret": "…16–128 ký tự…", "current_password": "…" }
```

- `webhook_secret` bỏ qua hoặc `null` = giữ khóa cũ. Dòng cài đặt mới **không** kế thừa khóa từ `.env`.
- Tên chủ tài khoản được chuẩn hóa: viết hoa, bỏ dấu, gộp khoảng trắng (`"  Nguyễn  Văn Đạt "` → `NGUYEN VAN DAT`), rồi kiểm 2–50 ký tự A–Z và khoảng trắng.
- → 200 cùng dạng `GET`. Xóa cache cấu hình ngay khi lưu (cache bình thường ≤ 10 giây).
- Ghi nhật ký `payments.settings.update`: các trường đổi; số tài khoản chỉ 4 số cuối cũ → mới; khóa ghi "đã đổi"; lần lưu đầu từ `.env` ghi thêm nguồn chuyển sang trang.

| Code | HTTP | Khi nào |
|---|---|---|
| E-AUTH-7 | 400 | "Mật khẩu không đúng." |
| E-SEC-5 | 429 | 5 lần sai mật khẩu / 15 phút / tài khoản; trong thời gian khóa, nhập đúng cũng bị 429 (có `Retry-After`) |
| E-PAY-3 | 409 | Đổi ngân hàng hoặc số tài khoản (so với cấu hình đang hiệu lực, kể cả lần lưu đầu từ `.env`) khi còn lượt chờ thanh toán: "Đang có {n} lượt chờ thanh toán. Tắt Nhận đặt online, đợi các lượt hết hạn (tối đa 6 phút) rồi đổi tài khoản." Đổi tên chủ, khóa, công tắc thì không chặn |
| E-PAY-4 | 422 | Theo trường: "Chọn ngân hàng." · "Số tài khoản gồm 6–20 chữ số." · "Tên chủ tài khoản 2–50 ký tự, không dấu." · "Khóa bí mật 16–128 ký tự." · "Chưa đủ thông tin để bật đặt online." |

Thiếu trường bắt buộc hoặc trường lạ → 422 định dạng mặc định của FastAPI. Staff gọi → 403, khách → 401/403.

**Nguồn cấu hình** (mọi chỗ đọc `SEPAY_*` ở T-008 đã chuyển sang đây: QR, `online_enabled` của lịch khách, kiểm chữ ký webhook, bỏ qua giao dịch sai số tài khoản):

- Chưa có dòng `payments.settings` → dùng `SEPAY_*` trong `.env` (công tắc coi như bật nếu đủ biến).
- **Đã có dòng → DB là nguồn duy nhất**, không trộn từng trường với `.env`.
- Tham số `bank` trong `qr_url` là `short_name` của ngân hàng (ví dụ `Vietcombank`).
- Khóa webhook lưu bằng Fernet với `PAYMENTS_ENCRYPTION_KEY`. Không giải mã được (đổi/mất khóa) → coi như chưa có khóa: webhook 503, `online_enabled=false`, `missing` có `webhook_secret`.

### 10.8 Mua vé sự kiện online (T-023, đã vào `dev`)

> Đối chiếu với code backend `be/T-023-ve-online` @ `f711b8c` (nay đã vào `dev`). Giao diện chưa kiểm. Mua vé dùng cùng luồng QR SePay, `Hold`, `checkout` và `expire_holds` như đặt sân (mục 10.1). Exclusion constraint `ex_allocation_no_overlap` **không đổi**: ghế không chiếm allocation, sự kiện đã chiếm sân.

**Luồng:** `GET /web/booking/events/{code}` xem sự kiện → (OTP như đặt sân, hoặc `as_member`) → `POST /web/booking/event-checkouts` → trang `/thanh-toan/{token}` (cùng `GET /checkouts/{token}`, `kind = "ticket"`) → tiền về đủ thì sinh vé.

**Chi tiết sự kiện** `GET /web/booking/events/{code}` (công khai, `no-store`; không có sự kiện → 404 `E-NOT-FOUND`):

`{code, name, play_date, start_time, end_time, resource_names[], ticket_price, capacity, taken, max_seats, can_buy, reason, my_tickets, hold_minutes}`

- `taken` = vé đã có + ghế đang giữ online. `max_seats` = min(còn lại, 10), bằng 0 khi `can_buy = false`.
- `reason` (khi `can_buy = false`), theo thứ tự ưu tiên: `deleted` > `started` > `free` (giá vé 0, đăng ký tại quầy) > `full` > `online_off`.
- `my_tickets`: `null` khi không có cookie hội viên liên kết; có cookie thì `[{code, pay_status}]` (có thể rỗng).
- **Không** trả tên hay SĐT người mua.

**Mua vé** `POST /web/booking/event-checkouts` → 201. Cần `Origin` và `Idempotency-Key`. Body (trường lạ bị từ chối):

```json
{ "event_code": "BK-20261105-001", "seats": 2,
  "full_name": "Phạm Quang Minh", "phone": "0935 240 123",
  "phone_token": "…từ /phone/verify…", "as_member": false }
```

- `seats` từ 1 đến 10 và không quá số chỗ còn lại; sai → 422 `E-WEB-1`.
- `as_member = true` (khu hội viên): họ tên và SĐT lấy từ hồ sơ, bỏ qua `full_name` và `phone`, không cần `phone_token`. Không phải hội viên liên kết đang Hoạt động → 403 `E-HV-8`.
- Khách thường: cần `phone_token` như đặt sân (thiếu hoặc của SĐT khác → 403 `E-WEB-8`). Mỗi SĐT chỉ **một** lượt chờ thanh toán, chung với đặt sân (409 `E-WEB-4`).
- Mua online được cho **ngày tương lai**, miễn sự kiện chưa bắt đầu. Quầy vẫn chỉ đăng ký vé trong ngày hôm nay.
- Phản hồi như `CheckoutCreatedOut` (có `token`) với `kind = "ticket"`, `items = []`, `event` như bên dưới; `amount` = n × giá vé, chốt lúc giữ ghế.
- Mã đơn `BK-YYYYMMDD-NNN` cấp theo **ngày diễn ra sự kiện**, cùng dãy số với booking và sự kiện (ADR-010). `pay_ref` = mã đơn bỏ gạch. Giữ ghế `hold_minutes` (5 phút) + 60 giây ân hạn.

| Lỗi | HTTP | Khi nào |
|---|---|---|
| `E-WEB-1` | 422 | Số vé ngoài 1..10, họ tên hoặc SĐT sai |
| `E-WEB-4` | 409 | SĐT đang có lượt chờ thanh toán |
| `E-WEB-5` | 503 | Đặt online tạm ngưng |
| `E-WEB-8` | 403 | Thiếu hoặc sai `phone_token` |
| `E-WEB-9` | 409 | Sự kiện đã bắt đầu hoặc đã hủy |
| `E-WEB-10` | 409 | Hết chỗ hoặc không đủ chỗ (`detail.remaining`) |
| `E-WEB-11` | 409 | Giá vé 0 |
| `E-HV-8` | 403 | `as_member` nhưng không phải hội viên liên kết đang Hoạt động |
| `E-NOT-FOUND` | 404 | Không có sự kiện |

**`CheckoutOut` (T-023)** thêm hai trường: `kind` (`court` hoặc `ticket`) và `event` (`null` khi `kind = court`). Khi `kind = ticket`: `items = []` và `event = {code, name, play_date, start_time, end_time, resource_names[], seats, ticket_price, ticket_codes[]}`; `ticket_codes` rỗng tới khi đã thanh toán. Giao diện dựa vào `kind` để vẽ trang thanh toán.

**Tra cứu `POST /web/booking/lookup`:** nhận thêm mã đơn vé (`BK-…` của lượt mua vé) hoặc mã vé `{mã sự kiện}-Vnn` (viết liền cũng được), kèm SĐT. Phản hồi thêm `kind` (`court` hoặc `ticket`) và, khi `kind = ticket`, `event = {code, name, start_time, end_time, resource_names[], seats, ticket_price, tickets:[{code, pay_status}]}`. Khối `event` **không** có `play_date`; lấy `play_date` ở cấp ngoài. `status` như đơn sân (`pending` / `expired` / `paid` / `unpaid` / `uncollectible`), `items = []`, `hours = 0`. Vé đăng ký tại quầy tra bằng mã vé: trả một vé, `order_code` = mã vé, `seats = 1`. Sai mã hoặc sai SĐT → 404 `E-WEB-7`.

**Tiền về:**

| Tình huống | Kết quả |
|---|---|
| Đủ tiền | Trong cùng transaction: sinh n vé `{mã sự kiện}-Vnn` (`source = online`, `online_transfer`, đã thanh toán, `checkout_id`); checkout `paid`; hold `converted`. Outbox `ticket.online_paid` → `members` tạo hồ sơ tạm theo SĐT nếu chưa có (như booking online) |
| Thiếu, trễ, thừa, hết hạn | Cùng đường với checkout sân (mục 10.4). Hết hạn thì nhả ghế; tiền về sau hạn → `refund_needed`, không sinh vé. Không có màn xử lý tay |

Khóa dòng `session` `FOR UPDATE` khi giữ ghế và khi tiền về, nên hai người mua song song chỗ cuối: đúng một người giữ được, người kia nhận 409 `E-WEB-10`.

**Nhật ký và sự kiện:** audit `ticket.online.paid` (người làm: Hệ thống; nằm trong loại "Thu tiền" của Lịch sử thao tác) mang mã đơn và mã vé; outbox `ticket.online_paid` và `ticket.created` cho từng vé. Vé online hiện ở màn sự kiện quản trị như vé thường (nguồn Online), trong Lịch sử giao dịch, Báo cáo doanh thu và Lịch sử thanh toán của hội viên (có hóa đơn).

**Migration `9f73fd765c58`** (nối sau `0cbf30ad5193`): thêm `booking.checkout.kind` (`court` / `ticket`, dữ liệu cũ = `court`) và `booking.ticket.checkout_id`. Có downgrade; `alembic check` sạch. Không biến môi trường hay job mới.

**Khu hội viên (`/api/v1/member-area`, cần đăng nhập, `no-store`):**

| Method | Path | Ghi chú |
|---|---|---|
| GET | `/member-area/booking-calendar?date=` | Như `GET /web/booking/calendar` (có `online_enabled`, `hold_minutes`), mỗi ô thêm `mine` (ô thuộc booking của mình, theo hồ sơ), `order_code` (**chỉ** khi `mine`), `has_ticket` (ô sự kiện mình đã có vé, mọi trạng thái thanh toán), `event_code`. Ô của người khác vẫn chỉ `state = booked`, không lộ gì. 401 chưa đăng nhập · 403 `E-HV-8` chưa là hội viên · 422 `E-WEB-2` ngày đã qua |
| GET | `/member-area/bookings/{order_code}` | Đơn của mình: `{order_code, play_date, source: online hoặc counter, pay_status, amount, items:[{code, resource_name, start_time, end_time, hours, amount, pay_status}]}`. Không có SĐT. `items[].code` là mã con, dùng gọi `GET /member-area/payments/{code}` lấy hóa đơn khi đã thanh toán. Không có hoặc của người khác → 404 `E-NOT-FOUND` |

Endpoint công khai `/web/booking/calendar` **không bao giờ** trả `order_code` của ai. Không có `/member-area/events/...`: hội viên xem sự kiện và mua vé qua `/web/booking/events/{code}` và `/web/booking/event-checkouts` với `as_member`.

### 10.9 Ô đang giữ trên lịch (T-075), hủy giữ chỗ và đơn chờ thanh toán (PR ngoài nhóm, đã vào `dev`)

> Đã vào `dev`. **Phần hủy giữ chỗ và đơn chờ không có spec hay handoff** (commit ngoài nhóm `51f0080`, `b3b0771`, `32f7eee`, `b8808ae`, ngày 13/11); tôi ghi theo code `dev` và các docstring trong `checkout_cancel.py`, `checkout_pending.py`, `holds.py`. Phần lịch `held` theo spec `board/tasks/T-075-giu-cho-ro-rang-quay-lai-qr.md` và handoff `be/T-075-held-slot` @ `102a7e6`, **nhưng một quy tắc đã đổi sau đó** (xem "Khung mở lại ngay"). Giao diện chưa kiểm.

#### Lịch công khai và lịch hội viên: ô `held` (T-075, đổi phá vỡ)

`GET /api/v1/web/booking/calendar` và `GET /api/v1/member-area/booking-calendar` (`MemberSlot` kế thừa `PublicSlot`):

- `state` thêm giá trị **`held`**: khung đang có người giữ chỗ chờ thanh toán. FE cũ không biết `held` nên **BE và FE phải lên cùng lượt**.
- `expires_at` (mới, `datetime | null`): **chỉ có khi `state = held`**, bằng `Hold.expires_at` (hạn thanh toán, không cộng ân hạn). Các ô khác `null`.
- Ô `held` có `price`, `band`, `taken`, `capacity`, `event_code` = `null`. **Không** có tên, SĐT, mã đơn, `pay_ref` hay token. Lịch hội viên: ô `held` luôn `mine = false`, `order_code = null` (server không biết lượt nào của trình duyệt nào). `server_now` có sẵn để đếm ngược. Lịch admin không đổi.
- Trùng ô: sự kiện > booking > held (hạng rõ ràng, không phụ thuộc thứ tự khối). Lượt đã thanh toán → ô thành `booked`.
- **Khung mở lại ngay (người dùng 13/11, thay quy tắc ân hạn của bản T-075 đầu):** ô `held` chỉ còn tới đúng `expires_at`; hết hạn là ô **trống ngay**, bỏ trạng thái "Sắp mở lại". Vì vậy `expires_at` của ô `held` luôn ở tương lai. **Ân hạn 60 giây chỉ còn để nhận tiền báo trễ** (webhook), không giữ khung. Tiền về trong ân hạn mà khung đã bị người khác lấy → lượt đã `expired` → `refund_needed` như tiền về trễ (mục 10.4).
- Thao tác đặt mới (đặt online, đặt quầy, đặt định kỳ, tạo sự kiện, đổi sân) gặp lượt đã quá `expires_at` mà worker chưa đóng và **khung chồng lên khung muốn đặt** (cùng sân, `[start, end)` giao nhau) → **đóng ngay** cả lượt đó (như worker: lượt + hold → `expired`, tắt allocation) rồi cho đặt. Mua hoặc đăng ký vé: đóng lượt mua vé quá hạn của **cùng sự kiện**. SĐT đặt lại: đóng lượt quá hạn của chính SĐT đó.
- Lượt quá hạn ở **chỗ khác không bị đụng tới**: tiền về trong ân hạn vẫn thành booking / vé.

#### Một SĐT một đơn chờ: `E-WEB-4` kèm đơn cũ

Ràng buộc `uq_checkout_pending_phone` (một lượt `pending` mỗi SĐT, chung sân và vé) giữ nguyên. Khác trước: **409 `E-WEB-4` kèm `detail.pending`** để khách thanh toán hoặc hủy đơn đó thay vì kẹt tới khi hết giờ. `detail.pending` là `PendingCheckout` (`null` nếu lượt vừa hết hạn):

```json
{ "order_code": "BK-20261113-004", "kind": "court", "title": "Sân 1, Sân 2",
  "play_date": "2026-11-13", "start_time": "18:00", "end_time": "20:00",
  "expires_at": "…", "server_now": "…", "amount": 360000, "paid_amount": 0,
  "pay_token": "…", "slots": [ { "resource_name": "Sân 1", "start_time": "18:00", "end_time": "19:00" } ] }
```

- `kind` = `court` hoặc `ticket`; `title` = tên các sân nối dấu phẩy hoặc tên sự kiện; `start_time` / `end_time` = giờ sớm nhất / muộn nhất (HH:MM, giờ VN); `slots[]` theo thứ tự mã con, **rỗng với vé**.
- `paid_amount > 0` nghĩa là đã ghi nhận một phần tiền: **không hủy được**.
- **`pay_token`** = token trang `/thanh-toan/{token}`. Token nay **tính lại được** (`HMAC(SECRET_KEY, id lượt)`, DB vẫn chỉ lưu `token_hash`) để trả cho chủ đơn; lượt tạo trước tính năng này, hoặc sau khi đổi `SECRET_KEY`, thì `pay_token = null`. **Đổi `SECRET_KEY` làm các lượt đang chờ mất đường quay lại bằng token** (vẫn tra cứu được bằng mã đơn + SĐT).
- Lượt chỉ tính là đang chờ khi `expires_at > now`; quá hạn không còn chặn.

#### `POST /api/v1/web/booking/checkouts/{token}/cancel` – hủy giữ chỗ

Công khai (khách) hoặc đã đăng nhập (hội viên); cần `Origin`; giới hạn **40 lượt / 10 phút** / IP; `no-store`. Hủy lượt **chưa trả đồng nào**, cả đặt sân lẫn mua vé. Trả `CheckoutOut` (`status = "cancelled"`).

- Một transaction, khóa dòng checkout (như lúc nhận tiền hoặc hết hạn, nên không đua với webhook hay worker): lượt → `cancelled`, mọi hold `active` → `released`, tắt allocation (**khung mở lại ngay**; ghế sự kiện không còn được đếm). Audit `checkout.cancel` (người làm "Khách hủy giữ chỗ" hoặc "Hội viên hủy giữ chỗ"), outbox `checkout.cancelled {pay_ref, order_code, kind}`.
- **Gọi lại khi đã hủy → 200 như cũ.** Hết hạn mà worker chưa đóng vẫn hủy được.
- Lượt của hội viên: phải đăng nhập **đúng hội viên đó**; người khác nhận 404 như token sai.
- Tiền về sau khi hủy đi đường của lượt đã đóng: `refund_needed`, lượt **không sống lại** (theo docstring `checkout_cancel.py`).

| Mã lỗi | HTTP | Khi nào |
|---|---|---|
| `E-WEB-6` | 404 | Token sai, không phải lượt của mình |
| `E-WEB-12` | 409 | `reason = paid` "Đơn đã thanh toán, không thể hủy." · `partially_paid` "Đơn đã ghi nhận tiền chuyển khoản, không thể hủy. Vui lòng liên hệ sân." · `expired` "Đơn đã hết hạn giữ chỗ." |

- `GET /web/booking/checkouts/{token}` và các `CheckoutOut` khác: `status` thêm giá trị **`cancelled`** (`pending | paid | expired | cancelled`). Lượt hủy không có `bank`.
- **Giới hạn tạo đơn nâng lên 30 lượt / 10 phút** (`POST /web/booking/checkouts` và `/event-checkouts`).

#### `GET /api/v1/member-area/pending-payment` – đơn chờ của hội viên

Điều kiện chung của mục 13, chưa là hội viên → 403 `E-HV-8`. Giới hạn 120 / phút, `no-store`. Trả `PendingCheckout | null`: đơn online đang chờ của hội viên (theo SĐT hồ sơ, đúng cái chặn đặt mới `E-WEB-4`), `null` nếu không có. Dùng cho thẻ "Chờ thanh toán" và thanh nhắc ở khu hội viên.

#### Migration `f1c4b7e2a9d3` (nối sau `a3d9cdb7c461`, **production phải chạy**)

Đổi check `ck_checkout_status` của `booking.checkout` thành `status IN ('pending','paid','expired','cancelled')`. **Downgrade** đổi mọi dòng `cancelled` thành `expired` rồi trả check cũ (mất phân biệt hủy tay và hết hạn). Không biến cấu hình mới.

#### Điểm lệch spec T-075 (ghi cho ARCHITECT)

- Spec T-075 nói "token chỉ lưu hash nên server không trả lại token được" và chọn nhận "ô của tôi" bằng `localStorage` ở FE; code nay trả `pay_token` tính lại được ở `E-WEB-4` và `pending-payment`, và có thêm nút hủy giữ chỗ. Đây là thay đổi ngoài spec (ngoài nhóm, có "ADR-013 riêng" như spec nhắc nhưng **chưa có trong `board/decisions/ADR-013-huy-thanh-toan.md`**, file đó chỉ nói về hủy booking và vé).


## 11. Đăng nhập, nhân viên, OTP, tài khoản khách (T-013)

> Đã vào `dev` (PR #18, #19), chưa vào `main`. Spec: `board/tasks/T-013-dang-nhap-nhan-vien.md`, ADR-008. Nếu code lệch, code đúng.
> Phá vỡ tương thích: `/auth/login` → `/auth/sign-in`; `/admin/users` → `/admin/staff`; Admin/nhân viên không còn JWT; `UserOut` bỏ `email`. Backend và frontend phải lên cùng một đợt.

### 11.1 Ai đăng nhập bằng gì

| Vai | Đăng nhập bằng | Phiên | Vào |
|---|---|---|---|
| Admin (chủ sân) | Số điện thoại + mật khẩu | `admin_session` (server, trượt 30 ngày không dùng – T-077, thu hồi được) | `/admin` |
| Nhân viên | Tên đăng nhập + mật khẩu (mỗi người một tài khoản, mã `NV001`…) | như Admin | `/admin` |
| Khách | SĐT hoặc tên đăng nhập + mật khẩu, hoặc Google | JWT cookie (như cũ) + `token_version` | `/tai-khoan` |

- Một ô nhập chung "Số điện thoại hoặc tên đăng nhập". Chuỗi giống SĐT (nhận `+84`, khoảng trắng, dấu chấm, gạch) được chuẩn hóa thành `0xxxxxxxxx` rồi tìm theo SĐT; còn lại tìm theo `username`, không phân biệt hoa thường.
- Mỗi trình duyệt chỉ giữ **một** loại phiên: đăng nhập khách xóa `admin_session`, đăng nhập Admin/nhân viên xóa cookie JWT.
- Cookie `admin_session`: `httpOnly`, `secure` theo `COOKIE_SECURE`, `samesite=lax`, path `/`. Server chỉ lưu SHA-256 của token.
- Quyền của nhân viên **giữ nguyên** so với "Tài khoản tại máy" (cột `staff` ở mục 3). Nhãn người thao tác trong nhật ký và Lịch sử giao dịch: `NV007 · Nguyễn Văn An`; bản ghi cũ vẫn nhãn "Tài khoản tại máy".
- Đặt sân tại quầy **không** cần OTP.

### 11.2 API đăng nhập – tiền tố `/api/v1`

Lỗi dạng `{detail:{code,message,…}}`. Mọi POST cần `Origin` hợp lệ; `Idempotency-Key` **không bắt buộc** cho nhóm auth.

| Method | Path | Ai gọi | Ghi chú |
|---|---|---|---|
| POST | `/auth/sign-in` `{login 1–50, password 1–128}` | công khai | Khách → `{kind:"member", account:UserOut}`. Admin/nhân viên → `{kind:"admin", account:{kind:"admin"\|"staff", display_name, role_label, staff_code?, must_change_password}, expires_at}` |
| POST | `/auth/google` `{credential}` | công khai | ID token Google (≤ 4096 ký tự). Kết quả như khách |
| POST | `/auth/register/request` `{full_name 1–100, phone, password}` → 202 **(T-021)** | công khai | Bước 1 của đăng ký: gửi mã OTP, **chưa** tạo tài khoản. Trả `{resend_after, test_otp?}` (`test_otp` chỉ khi `OTP_TEST_MODE`). Họ tên và mật khẩu (đã băm) giữ ở bảng `registration_requests`, gắn với mã. Không tra SĐT đã có tài khoản hay chưa: mọi SĐT nhận cùng trả lời. Lỗi: 422 mật khẩu yếu hoặc trùng SĐT (`E-AUTH-26`) · 429 `E-SEC-5` (quá 10 lần/giờ/IP) hoặc `E-AUTH-13` · 503 `E-AUTH-23` (không có kênh OTP) |
| POST | `/auth/register/verify` `{phone, otp}` → 201 **(T-021)** | công khai | Bước 2: mã đúng thì trong **một transaction** tạo tài khoản (SĐT đã xác minh) và hồ sơ hội viên, rồi đăng nhập luôn (cookie JWT). Trả `{account: UserOut, member_code, upgraded_from_temp}`. Lỗi: 400 `E-AUTH-14` / `E-AUTH-15` · 409 `E-AUTH-22` (kèm `phone`; chỉ báo sau khi nhập đúng mã) · 403 `E-AUTH-31` (hội viên cùng SĐT đang Ngừng) |
| POST | `/auth/register` → **410** `E-AUTH-32` **(T-021)** | công khai | Đăng ký không OTP đã đóng. Trước T-021 route này nhận `{full_name, phone, password}` và tạo tài khoản luôn |
| POST | `/auth/refresh` · `/auth/logout` · GET `/auth/me` | khách | Như cũ; JWT mang thêm claim `ver` |
| GET | `/admin/auth/me` | Admin/nhân viên | `{account, expires_at}`; gọi được cả khi còn phải đổi mật khẩu |
| POST | `/admin/account/first-password` `{new_password}` → 204 | Admin/nhân viên đang bị bắt đổi | Thay mật khẩu được giao, không hỏi mật khẩu hiện tại; giữ phiên này, đăng xuất nơi khác. Lỗi: 403 `E-AUTH-2` (không bị yêu cầu đổi) · 401 `E-AUTH-1` `password_changed` (Admin vừa đặt lại) · 422 `weak_password` / `E-AUTH-26` / `E-AUTH-40` · 429 `E-SEC-5` (> 5 lần / 10 phút) |
| POST | `/admin/auth/logout` | Admin/nhân viên | Thu hồi phiên hiện tại |
| GET | `/auth/password-reset/channels` | công khai | `{email: bool, phone: bool}`: web đang gửi được mã qua đâu (cả web, không theo SĐT). Giao diện hiện bước chọn khi có cả hai |
| POST | `/auth/password-reset/request` `{phone, channel?}` → 202 | công khai | `channel`: `email` \| `phone`, chỉ gửi đúng đường đó. Không gửi `channel` = email trước, không có thì SĐT. `{resend_after}`; chế độ thử thêm `test_otp` (mục 11.5). Đường đang không gửi được → 503 `E-AUTH-23`, giống nhau cho mọi số |
| POST | `/auth/password-reset/verify` `{phone, otp}` | công khai | `otp` đúng 6 chữ số → `{reset_token}` (hạn 10 phút) |
| POST | `/auth/password-reset/confirm` `{reset_token, password}` → 204 | công khai | Đổi mật khẩu, thu hồi mọi phiên Admin/nhân viên, xóa khóa. Mã gửi tới SĐT thì SĐT coi là đã xác minh; **mã gửi qua email thì không** (mục 11.4). `reset_token` dùng một lần; mật khẩu bị từ chối (422, vd `E-AUTH-26`, `E-AUTH-40`) thì chưa tính là đã dùng |
| POST | `/auth/phone/request` `{phone}` → 202 · `/auth/phone/verify` `{phone, otp}` | khách đã đăng nhập | Gắn và xác minh SĐT. Mã gắn với tài khoản yêu cầu: khách B không dùng được mã gửi cho khách A. Verify → `{merged, password_cleared, account}` và đặt lại cookie JWT (gộp: JWT của chủ SĐT). Không có kênh OTP → 503 `E-AUTH-24`. **(T-021)** Verify thêm `became_member` và `member_code` (SĐT đã xác minh là hội viên, mục 12.11); hội viên Ngừng → 403 `E-AUTH-31` |
| POST | `/auth/email/request` `{current_password, email}` → 202 | hội viên đã đăng nhập | Gửi mã tới email **đang lưu** trong hồ sơ. `email` = địa chỉ đang hiện trên màn hình, khác địa chỉ đang lưu → 409 `E-AUTH-39`, không gửi. Trả `{resend_after, test_otp?}`. Lỗi: `E-AUTH-28`, `E-HV-8`, `E-AUTH-35…39`, `E-SEC-5`, `E-AUTH-13` |
| POST | `/auth/email/verify` `{otp}` → 204 | hội viên đã đăng nhập | Email hồ sơ thành đã xác minh. Mã gắn với tài khoản và địa chỉ lúc gửi: email đã đổi → `E-AUTH-15` |

`UserOut` = `{id, phone, phone_verified, username, full_name, google_email, role, is_active, must_change_password}` (**không còn `email`**; `role` là `member` với khách; T-016 thêm `is_member`, mục 12.6; `phone_otp_ready`: web có kênh gửi mã tới SĐT, `false` thì không xác minh SĐT online được). `phone` là SĐT đầy đủ vì API chỉ trả cho chính chủ. `/auth/register/verify` (T-021; trước đó `/auth/register`) đăng nhập luôn (cookie JWT). `/auth/me` chỉ dành cho khách: phiên Admin/nhân viên gọi vào → 401.

**Origin.** Mọi `POST` auth thiếu hoặc sai `Origin` → 403 `E-SEC-1`, kể cả khi chưa có cookie. `GET` (như `/auth/me`, `/admin/auth/me`) không cần `Origin`.

**Phiên và hạn đăng nhập (T-077, đã vào `dev`; không migration, không endpoint mới).**

- **Admin và nhân viên (`admin_session`): phiên trượt 30 ngày** (`ADMIN_SESSION_IDLE_DAYS`, thay 12 giờ cứng của T-013). Đăng nhập: `expires_at = now + 30 ngày`, cookie `Max-Age = 2592000`. **Không có hạn tuyệt đối.** Hết hạn, đổi mật khẩu, khóa tài khoản, thu hồi, đăng xuất giữ nguyên như cũ (lý do `expired`, `password_changed`, `account_disabled`).
- **Gia hạn:** mỗi request quản trị có phiên hợp lệ, nếu lần gia hạn trước (`expires_at − 30 ngày`) đã **hơn 1 giờ** thì đặt `expires_at = now + 30 ngày` bằng một câu `UPDATE … WHERE id AND expires_at < now + 30 ngày − 1 giờ AND chưa thu hồi` (trên phiên DB của request, không mở phiên lồng; nhiều request cùng lúc chỉ một câu thắng). Mọi request quản trị có phiên hợp lệ còn gửi lại `Set-Cookie: admin_session=…; Max-Age=<hạn còn lại trong DB>; HttpOnly; SameSite=Lax`; response tự đặt hoặc xóa cookie này (đăng nhập, đăng xuất) thì không bị chen: **đăng xuất luôn thắng**. Phiên 12 giờ còn hạn lúc triển khai được gia hạn ngay ở request đầu. `GET /admin/auth/me` → `expires_at` khoảng 30 ngày sau.
- **Proxy `/admin` (frontend):** gia hạn tối đa mỗi giờ từ `proxy.ts`, để cookie được kéo dài cả khi người dùng chỉ mở trang render phía server. Proxy hoặc RSC gọi API thay trình duyệt thì phải chuyển tiếp `Set-Cookie`; không chuyển thì phiên DB vẫn được gia hạn nhưng cookie trình duyệt hết sau 30 ngày kể từ lần nhận gần nhất.
- **Khách (JWT):** `REFRESH_TOKEN_DAYS = 30` (trước 14); access vẫn 30 phút. Cookie `refresh_token` nay **`Path=/`** (vẫn `HttpOnly`, `SameSite=Lax`, `Secure` theo `COOKIE_SECURE`) để proxy của Next đọc được. Mỗi lần đặt cookie (đăng nhập, refresh) và khi đăng xuất đều **xóa bản cũ ở `Path=/api/v1/auth`**, nên phản hồi có **hai `Set-Cookie` cho `refresh_token`** (bản mới path `/`, bản xóa path cũ). `POST /auth/refresh` vẫn nhận cookie ở path cũ. Refresh thất bại → 401 `E-AUTH-1` lý do `expired`.
- **Không có cửa sổ ân hạn 30 giây khi xoay vòng.** Refresh token là **JWT không trạng thái**: cấp token mới không vô hiệu token cũ; token chỉ hết hiệu lực khi hết hạn hoặc `token_version` tăng (đổi mật khẩu, đặt lại, khóa). Nên proxy và trình duyệt cùng làm mới bằng một token thì **cả hai đều 200** (có test). **Rủi ro đã ghi nhận (ARCHITECT, backlog bảo mật):** refresh token sống 30 ngày và không dùng một lần, token bị lộ còn dùng được tới khi hết hạn hoặc đổi mật khẩu; dùng một lần kèm phát hiện dùng lại cần bảng mới, sẽ làm khi người dùng muốn.
- **Khi lên:** xóa `ADMIN_SESSION_HOURS` khỏi `.env` (bị bỏ qua), đổi `REFRESH_TOKEN_DAYS` nếu đang đặt 14. Đối chiếu code `be/T-077-giu-dang-nhap` @ `12f70a5` và các sửa sau (`89a6186`, `40a0216`). Test QA `test_qa_T-013::test_ac4_admin_cookie_attributes_and_hashed_token` phải theo quy tắc mới (12 giờ → 30 ngày).

**Khóa tài khoản.** Sai mật khẩu 5 lần liên tiếp → khóa 15 phút (`E-AUTH-11`, 423, có `retry_after`). Hết khóa thì đếm lại từ 0; đăng nhập đúng đưa về 0. Tài khoản không tồn tại và tài khoản sai mật khẩu trả **cùng** `E-AUTH-10`. Theo IP: từ 20 lần sai trong 15 phút → `E-AUTH-12` (429, `retry_after`), tính cả lần Google token sai.

**Phiên hết hạn / bị thu hồi.** API quản trị trả 401 `E-AUTH-1` kèm `detail.reason`; giao diện chuyển về `/dang-nhap?ly-do=het-han|doi-mat-khau|tai-khoan-khoa` và hiện lời giải thích.

**Mật khẩu mới** (đăng ký, tạo nhân viên, đặt lại, lệnh server): ≥ 8 ký tự, có 1 chữ in hoa và 1 chữ số hoặc ký tự đặc biệt; sai → 422 với câu "Mật khẩu cần … .". Mật khẩu cũ yếu vẫn đăng nhập được.

**Google.** Server kiểm ID token (RS256, `aud`, `iss`, `exp`; khóa JWKS cache 1 giờ), tìm theo `google_sub`, chưa có thì tạo khách không mật khẩu và không SĐT. **Không bao giờ nối tài khoản theo email.** Chưa đặt `GOOGLE_CLIENT_ID` → `E-AUTH-19`. Token Google sai cộng vào bộ đếm sai theo IP của đăng nhập (`E-AUTH-12`); JWKS không kết nối được thì không cộng (`E-AUTH-21`).

**Xác minh SĐT của khách (`/auth/phone/*`).**

| Tình huống | Kết quả |
|---|---|
| SĐT chưa ai dùng | Gắn vào tài khoản, `phone_verified_at = now` |
| SĐT thuộc tài khoản khách khác **và** tài khoản hiện tại là tài khoản Google chưa có SĐT | **Gộp**: xóa tài khoản Google, chuyển `google_sub`/`google_email` sang chủ SĐT, **xóa mật khẩu của chủ SĐT** (`password_cleared=true`; từ nay đăng nhập bằng Google hoặc Quên mật khẩu), cấp lại JWT cho chủ SĐT |
| Chủ SĐT là Admin/nhân viên, bị khóa, hoặc đã có Google khác | `E-AUTH-18` |
| Tài khoản hiện tại đã có SĐT | `E-AUTH-17` |

### 11.3 Quản lý nhân viên – chỉ Admin (`Perm.STAFF_MANAGE`)

Trang `/admin/nhan-vien` (menu "Nhân viên"). Nhân viên gọi các route này → 403 `E-AUTH-2`. Các lệnh ghi này **không** bắt buộc `Idempotency-Key`. Phản hồi `StaffOut` = `{id, staff_code, full_name, username, is_active, created_at, last_login_at, active_sessions}`; phiên = `{id, created_at, expires_at, user_agent, ip_masked}`.

| Method | Path | Ghi chú |
|---|---|---|
| GET | `/admin/staff` | Mã, họ tên, tên đăng nhập, trạng thái, lần đăng nhập gần nhất, số phiên đang mở |
| POST | `/admin/staff` `{full_name, password}` | Chỉ gửi họ tên và mật khẩu. Server sinh mã `NV%03d` (theo sequence, **không dùng lại**) và tên đăng nhập (tên cuối bỏ dấu + `.` + mã thường, ≤ 30 ký tự; `Nguyễn Văn An` → `an.nv007`). Client không gửi được `username` hay mã |
| PATCH | `/admin/staff/{id}` `{full_name?, is_active?}` | Khóa (`is_active=false`) thu hồi mọi phiên của nhân viên (`account_disabled`) |
| POST | `/admin/staff/{id}/password` `{password}` → 204 | Đặt lại mật khẩu: thu hồi mọi phiên (`password_changed`), xóa trạng thái khóa do nhập sai |
| GET | `/admin/staff/{id}/sessions` | Thời điểm, hạn, trình duyệt, IP (đã che) |
| DELETE | `/admin/staff/{id}/sessions/{sid}` | Đăng xuất từ xa một phiên (`revoked_by_admin`) |

Giao diện: nút **Tạo mật khẩu ngẫu nhiên**; sau khi tạo hiện mã + tên đăng nhập với nút **Sao chép tên đăng nhập** / **Sao chép cả mật khẩu** (mật khẩu không hiện lại sau khi rời trang); **Khóa** cần bấm hai lần ("Bấm lần nữa để khóa"), rồi **Mở khóa**; **Phiên đang mở (n)** liệt kê phiên với nút **Đăng xuất** từng phiên. Mọi thao tác ghi nhật ký (`staff.create`, `staff.update`, `staff.disable`, `staff.enable`, `staff.password_reset`, `auth.session_revoked`).

**Mật khẩu được giao.** Tạo nhân viên, đặt lại mật khẩu nhân viên và seed Admin đầu tiên bật `must_change_password`. Phiên quản trị còn cờ này nhận 403 `E-AUTH-25` ở mọi API quản trị và `/push/*` cần đăng nhập; chỉ `GET /admin/auth/me`, `POST /admin/account/first-password` và `POST /admin/auth/logout` dùng được. Giao diện chuyển sang `/doi-mat-khau`. Cờ tắt khi đặt mật khẩu mới, Quên mật khẩu hoặc lệnh `reset_admin_password`. Đường công khai (`/web/booking/*`, `/tv/*`) và việc đếm lượt gọi chạy như thường. Ba websocket chỉ nhận token hội viên hoặc mã màn hình TV. Phiên bị thu hồi trong lúc request đang chờ (Admin vừa đặt lại mật khẩu) thì mọi thao tác ở Hồ sơ của tôi trả 401 `password_changed`, không ghi gì.

### 11.4 OTP và quên mật khẩu

- Luồng giao diện: `/quen-mat-khau` (nhập SĐT) → `/quen-mat-khau/chon-cach` (chọn email hoặc SĐT, nút **Gửi mã**; chỉ có khi web gửi được qua cả hai, một kênh thì bỏ bước này) → `/quen-mat-khau/xac-minh` (6 ô, dán được; **Xác nhận**, **Gửi lại mã** sau 60 giây, **Đổi số**) → `/quen-mat-khau/dat-lai` (mật khẩu mới + nhập lại, **Đổi mật khẩu**; lỗi phiên hết hạn có nút **Làm lại từ đầu**) → `/dang-nhap`. Dùng cho mọi vai.
- **(T-021)** Mã OTP có thêm mục đích `register` (đăng ký tài khoản). Bước `/auth/register/request` dùng chung giới hạn mã theo SĐT và IP bên dưới, cộng thêm giới hạn 10 lần/giờ/IP của riêng nó (`REGISTER_IP_MAX_PER_HOUR`).
- Mã OTP: 6 số, server chỉ lưu `HMAC-SHA256` với `SECRET_KEY`, hạn **5 phút**, sai **5 lần** thì mã chết (`E-AUTH-15`), gửi mã mới thì mã cũ hết hiệu lực. Gửi lại sau **60 giây**; tối đa **5 mã/giờ/SĐT** và **20 mã/giờ/IP** (`E-AUTH-13`, 429, `retry_after` = thời gian chờ dài nhất).
- **Chống dò tài khoản:** SĐT chưa có tài khoản vẫn nhận 202 y hệt; xác minh với SĐT đó trả lỗi y hệt "mã sai/hết hạn".
- Đặt lại thành công: đổi mật khẩu, `token_version += 1` (JWT khách cũ hết hiệu lực), thu hồi mọi phiên Admin/nhân viên, xóa khóa, ghi `auth.password_reset_done`. `reset_token` sai hoặc hết hạn → `E-AUTH-16`.
- Mỗi lần yêu cầu mã ghi một dòng `otp_codes` (kể cả SĐT không có tài khoản, để trả y hệt); có khóa theo SĐT nên yêu cầu đồng thời chỉ phát một mã. Mã quá 24 giờ bị worker xóa.
- **Quên mật khẩu qua email** (khi có `SMTP_USER` + `SMTP_PASSWORD`): khách vẫn nhập SĐT, web có cả hai kênh thì chọn nhận mã qua **email** hay **số điện thoại**. Mã qua email gửi tới email hồ sơ **đã xác minh**, không có thì tới email Google đang liên kết. Khách chọn kênh nào thì chỉ gửi kênh đó; tài khoản không nhận được mã ở kênh đã chọn → dòng mồi, không tự chuyển kênh. Chế độ thử tính là có cả hai kênh. Trong cùng một kênh, mọi SĐT nhận cùng trạng thái, thân, hạn mã (10 phút cho mọi mã quên mật khẩu) và cùng số lượt. Admin/nhân viên không nhận mã qua email.
  - Mã qua email **không** ghi SĐT đã xác minh, **không** nâng thành hội viên. Email nhận mã bị đổi hoặc gỡ sau khi gửi → bước đặt mật khẩu mới trả `E-AUTH-16`.
  - Có email **không** mở đăng ký, `/auth/phone/*`, đặt online: các đường đó vẫn cần Zalo hoặc chế độ thử.
  - Trần 24 giờ: cả web `EMAIL_MAX_PER_DAY` thư; mỗi SĐT `OTP_MAX_PER_DAY` mã quên mật khẩu, đếm cả dòng mồi. Mã xác minh email không tính vào giới hạn (60 giây, giờ, ngày) của các loại mã khác, còn xác minh email thì đếm cả mã quên mật khẩu: một SĐT tối đa 20 mã mỗi 24 giờ. Hai kênh quên mật khẩu dùng chung mọi giới hạn: đổi kênh trong 60 giây → 429, mã trước vẫn dùng được ở kênh cũ.
- **Xác minh email hồ sơ:** nhập mật khẩu hiện tại (5 lần / 10 phút / tài khoản, **chung** với `/auth/password/change`), rồi nhập mã. Đổi hoặc xóa email (kể cả đổi hoa/thường), hoặc Admin đặt lại mật khẩu hội viên → phải xác minh lại.
- Gửi mã qua Zalo ZNS (job ARQ `send_zalo_otp`): **chưa làm**, client để `TODO(zalo-zns)`. Production thiếu cả email lẫn Zalo → quên mật khẩu trả `E-AUTH-23` (503); thiếu Zalo thì **(T-021)** đăng ký (`/auth/register/request`) trả `E-AUTH-23` với câu "Đăng ký tài khoản đang tạm ngưng. Vui lòng liên hệ quầy.", và đặt online tạm ngưng (như thiếu SePay).

### 11.5 Chế độ thử OTP (`OTP_TEST_MODE`)

Chỉ cho máy dev và link dev, khi chưa có Zalo.

| `OTP_TEST_MODE` | Mã OTP của **khách** (`booking_phone`, `phone_verify`, `password_reset`, và `register` từ T-021) | Mã `password_reset` của **Admin/nhân viên** |
|---|---|---|
| `true` | Có trong response (`test_otp`); giao diện hiện hộp vàng "Mã thử (chỉ link dev): 123456". SĐT không có tài khoản: `test_otp: null` | Có trong response và trên màn hình như khách (quyết định 02/12, vì chưa có Zalo); còn ghi log server mức cảnh báo (SĐT đã che; xem bằng `docker logs`) |
| `false` (mặc định) | Không bao giờ có trong response hay log | Như khách |

Mã đi **email** (`email_verify`, `password_reset` gửi tới email): đã cấu hình `SMTP_*` thì `test_otp` luôn `null` kể cả khi `true`, nên quên mật khẩu với `channel=email` trả lời giống hệt cho mọi số. Chưa cấu hình `SMTP_*` thì có `test_otp` như bảng trên.

`OTP_TEST_MODE=true` cùng `ENV=production` → API **không khởi động**.

### 11.6 Mã lỗi (T-013)

| Code | HTTP | Thông điệp / khi nào |
|---|---|---|
| E-AUTH-10 | 401 | "Số điện thoại, tên đăng nhập hoặc mật khẩu không đúng." (cả khi không có tài khoản) |
| E-AUTH-11 | 423 | "Bạn đã nhập sai 5 lần. Vui lòng thử lại sau 15 phút." + `retry_after` (số lấy từ cấu hình) |
| E-AUTH-12 | 429 | "Có quá nhiều lần đăng nhập sai từ mạng này…" + `retry_after` |
| E-AUTH-13 | 429 | "Bạn đã yêu cầu gửi mã quá nhiều lần. Vui lòng thử lại sau." + `retry_after` |
| E-AUTH-14 | 400 | "Mã xác minh không đúng." + `attempts_left` |
| E-AUTH-15 | 400 | "Mã xác minh đã hết hạn hoặc không còn hiệu lực. Vui lòng gửi lại mã." |
| E-AUTH-16 | 400 | "Phiên đặt lại mật khẩu đã hết hạn. Vui lòng làm lại từ đầu." |
| E-AUTH-17 | 409 | "Tài khoản đã có số điện thoại." |
| E-AUTH-18 | 409 | "Số điện thoại không dùng được." |
| E-AUTH-19 | 404 | "Chưa bật đăng nhập bằng Google." |
| E-AUTH-20 | 401 | "Không đăng nhập được bằng Google. Vui lòng thử lại." (token sai, hoặc tài khoản Google của Admin/nhân viên) |
| E-AUTH-21 | 503 | "Chưa kết nối được Google. Vui lòng thử lại sau." |
| E-AUTH-22 | 409 | "Số điện thoại đã có tài khoản. Vui lòng đăng nhập hoặc dùng Quên mật khẩu." + `phone` (đăng ký; **T-021:** chỉ báo sau khi nhập đúng mã OTP) |
| E-AUTH-23 | 503 | Không có kênh gửi OTP. Quên mật khẩu: "Chức năng quên mật khẩu đang tạm ngưng. Vui lòng liên hệ chủ sân." **(T-021)** Đăng ký: "Đăng ký tài khoản đang tạm ngưng. Vui lòng liên hệ quầy." |
| E-AUTH-24 | 503 | "Chức năng xác minh số điện thoại đang tạm ngưng. Vui lòng liên hệ chủ sân." (`/auth/phone/request` khi không có kênh OTP; quên mật khẩu dùng `E-AUTH-23`) |
| E-AUTH-31 | 403 | **(T-021)** "Tài khoản hội viên đang tạm ngừng. Vui lòng liên hệ quầy." Hồ sơ hội viên cùng SĐT đang Ngừng: tài khoản bị khóa. Gặp ở `/auth/register/verify`, `/auth/phone/verify`, và cuối Quên mật khẩu (mật khẩu đã được đổi nhưng tài khoản bị khóa) |
| E-AUTH-32 | 410 | **(T-021)** "Đăng ký cần xác minh số điện thoại. Vui lòng tải lại trang và đăng ký lại." (`POST /auth/register` cũ) |
| E-AUTH-35 | 409 | Tài khoản không có mật khẩu (chỉ Google): dùng luôn email Google, không cần xác minh email hồ sơ |
| E-AUTH-36 | 409 | "Vui lòng thêm email vào hồ sơ trước khi xác minh." |
| E-AUTH-37 | 409 | "Email này đã được xác minh." |
| E-AUTH-38 | 503 | "Chưa gửi được mã qua email. Vui lòng thử lại sau hoặc liên hệ sân." Chưa có kênh email, hoặc hết trần thư trong ngày |
| E-AUTH-39 | 409 | "Email trong hồ sơ vừa được đổi ở nơi khác. Vui lòng xem lại email rồi xác minh lại." |
| E-AUTH-40 | 422 | "Mật khẩu mới phải khác mật khẩu cũ." Người dùng tự đặt mật khẩu: `/auth/password/change`, `/admin/account/password`, `/admin/account/first-password` (so với mật khẩu được giao), `/auth/password-reset/confirm` (ở đây `reset_token` vẫn dùng được để nhập lại). Không áp khi sân hoặc Admin đặt mật khẩu cho người khác |
| E-STAFF-1 | 404 | "Không tìm thấy nhân viên." (id không phải nhân viên cũng báo vậy) |
| E-STAFF-2 | 404 | "Không tìm thấy phiên đăng nhập." |
| E-WEB-8 | 403 | "Vui lòng xác minh số điện thoại trước khi thanh toán." (mục 10.3; T-023 đổi từ "…trước khi đặt sân.") |

Mật khẩu yếu → 422 `weak_password` với đúng câu "Mật khẩu cần … ." (không có tiền tố "Value error"; dạng `detail` mảng mặc định của FastAPI). Gửi mã đăng ký hàng loạt (T-021; trước đó là đăng ký): quá 10 lần/giờ/IP → `E-SEC-5`. `E-AUTH-3…6` để dành cho T-010; `E-AUTH-7` dùng ở T-012 (mục 10.7).

### 11.7 Nhật ký (T-013)

Dùng `audit_log` sẵn có. Action mới: `auth.login_success`, `auth.login_locked`, `auth.logout`, `auth.session_revoked`, `auth.password_reset_requested`, `auth.password_reset_done`, `auth.password_reset_cli`, `auth.phone_verified`, `auth.account_merged`, `staff.create`, `staff.update`, `staff.disable`, `staff.enable`, `staff.password_reset`. **(T-021)** thêm `auth.register`, `member.self_register`, `member.auto_upgrade_temp`, `auth.phone_released` (mục 12.8). Mã OTP, token đặt lại, token phiên không bao giờ ở dạng rõ trong DB, log, nhật ký hay response (ngoại lệ duy nhất: mục 11.5).

### 11.8 Lệnh cứu Admin trên server

Khi Admin quên mật khẩu và chưa có Zalo, chạy trên VPS, trong thư mục compose của môi trường đó (`/opt/caulong-dev` hoặc `/opt/caulong`):

```bash
docker compose -p caulong-dev exec api python -m app.scripts.reset_admin_password   # link dev
docker compose -p caulong     exec api python -m app.scripts.reset_admin_password   # production
```

Lệnh hỏi mật khẩu mới hai lần bằng `getpass` (không hiện trên màn hình, **không** nhận qua tham số dòng lệnh), áp quy tắc mật khẩu ở mục 11.2. Có đúng một Admin thì dùng luôn; nhiều Admin thì hỏi SĐT. Sau đó `token_version += 1`, thu hồi mọi phiên, xóa khóa, ghi `auth.password_reset_cli` (`actor_type=system`). Lệnh in SĐT đã che, không bao giờ in mật khẩu. Chưa có Admin nào thì báo chạy `python -m app.scripts.seed` trước.

### 11.9 Chuyển dữ liệu khi lên T-013 (migration)

Một migration (`3c30569e12af`) nối sau `cc9af0a8c694`. Các bước, theo thứ tự:

1. Chuẩn hóa `users.phone` (không hợp lệ → NULL; trùng → giữ id nhỏ nhất, còn lại NULL).
2. Admin chưa có SĐT → gán `FIRST_ADMIN_PHONE`. Nếu SĐT đó đã thuộc **một Admin** (chạy lên lại sau downgrade) thì bỏ qua bước gán. **Thiếu biến, sai định dạng, hoặc SĐT thuộc người không phải Admin → migration dừng với thông báo nêu tên biến (không in giá trị), không đổi gì**, API không lên. Nhiều Admin chưa có SĐT: chỉ Admin id nhỏ nhất được gán.
3. Khách không có SĐT được sinh `username`.
4. Nhân viên hiện có nhận `staff_code` `NV001`…; "Tài khoản tại máy" hiện tại thành **`NV001` / `nv001`**, mật khẩu giữ nguyên.
5. `users.email` thành nullable, **giữ dữ liệu, không xóa cột**.
6. `phone_verified_at` để NULL cho SĐT đã có của khách (Admin/nhân viên coi như đã xác minh).

Mật khẩu và SĐT đã có của Admin **không bao giờ bị ghi đè** bởi migration hay seed. Downgrade xóa bảng/cột mới và trả `email` NOT NULL (dòng thiếu email → `user{id}@khong-co-email.invalid`).

## 12. Hội viên, tài khoản hội viên, khu hội viên (T-015, T-016, T-020, T-021)

> **Nguồn:** code `dev` sau PR #24 (gồm PR #23 `993b27c`): quản trị và tài khoản hội viên (PR #21, chỉnh theo quyết định 31/10 ở T-020), khu hội viên (T-016). Người dùng chốt 30/10: "cứ bám theo PR mới" (ADR-009 mục "Sửa đổi 30/10"). Mục 12.11 (T-021) đối chiếu với code backend `dev`. Giao diện khu hội viên và đăng ký chưa đối chiếu. Nếu code lệch tài liệu này, code đúng.
> Chỗ PR #21 khác SRS Hội viên v0.2 được liệt kê ở `board/ref/lech-SRS-hoi-vien.md` (để BA sửa SRS), không sửa code.

### 12.1 Khái niệm

| Khái niệm | Nghĩa trong code |
|---|---|
| Hồ sơ khách (`customer`) | Một bảng, hai loại (`kind`): `member` (hội viên, có Mã HV) và `temp` (hồ sơ tạm). SĐT duy nhất trong cả bảng |
| Mã HV | `HV` + 4 số (`HV0031`), tuần tự, không dùng lại. Quá `HV9999` → 409 `E-MEM-4` |
| Hồ sơ tạm | Họ tên, giới tính, SĐT. Sửa được **họ tên và giới tính**; SĐT và các ô khác không. SĐT đã có hồ sơ tạm thì quầy **không thêm hội viên được** (409 `E-MEM-1`, T-020); hồ sơ tạm thành hội viên khi chính chủ SĐT xác minh OTP (T-021, mục 12.11) hoặc qua phòng chơi (13.10, 13.11) |
| Hạng (= Trình độ) | 8 bậc, thấp → cao: `Yếu · Trung bình yếu · Trung bình - · Trung bình · Trung bình + · Khá · Bán chuyên · Chuyên nghiệp`. Có thể **chưa xếp hạng** (`null`) |
| Trạng thái | `Hoạt động` / `Ngừng`. Ngừng **khóa tài khoản web** cùng SĐT (xem 12.5). Hội viên Ngừng **vẫn đặt được** tại quầy, đăng ký vé và đặt online, chỉ có nhãn Ngừng ở popup Chọn hội viên (T-020) |
| Nguồn (`source`, T-021) | `counter` = quầy / Admin tạo; `self_register` = hội viên tự thành nhờ xác minh OTP (giao diện ghi "Tự đăng ký online"). Hồ sơ tạm luôn `counter`. Hồ sơ tạm được nâng lên hội viên thì nguồn đổi thành `self_register` |
| Vợt đang dùng | **Chuỗi** (tên vợt), không phải khóa ngoại. Lấy từ danh mục vợt (12.4); tên chưa có thì tự thêm vào danh mục |
| `version` | Số phiên bản của hồ sơ (T-016, T-020). Tăng mỗi lần hồ sơ đổi; dùng chung giữa màn quản trị và khu hội viên làm khóa lạc quan |
| `ref` | Mã định danh hồ sơ trong URL: Mã HV với hội viên, mã UUID (`public_id`) với hồ sơ tạm. Không lộ `id` nội bộ |
| Số lần đặt | Số **booking** (quầy + online, mọi trạng thái thanh toán, kể cả Không thu được) của hồ sơ. **Chưa tính vé sự kiện.** Booking online đặt trước khi có hồ sơ lưu theo `phone:<SĐT>` và vẫn được tính |

### 12.2 Quyền

| Quyền | Admin | Nhân viên | Dùng cho |
|---|:-:|:-:|---|
| `member.search` (`Perm.MEMBER_SEARCH`) | ✔ | ✔ | `GET /members/search` (ô Chọn hội viên khi đặt quầy) |
| `member.manage` (`Perm.MEMBER_MANAGE`) | ✔ | ✔ | Màn Hội viên: xem danh sách, chi tiết, thêm, sửa, tạo hồ sơ tạm; đọc danh mục vợt |
| `member.status` (`Perm.MEMBER_STATUS`) | ✔ | | Đổi **Trạng thái** Hoạt động / Ngừng |
| `racket.manage` (`Perm.RACKET_MANAGE`) | ✔ | | Thêm, sửa tên, ẩn / hiện, xóa vợt trong danh mục |

- Nhân viên đổi Trạng thái → 403 `E-AUTH-2`. **Chỉ Trạng thái bị khóa với nhân viên; nhân viên vẫn đổi được Hạng** (người dùng chốt 31/10, T-020; lệch spec T-015, xem `board/ref/lech-SRS-hoi-vien.md`).
- Khách hoặc chưa đăng nhập → 401 `E-AUTH-1` / 403 `E-AUTH-2`.

### 12.3 API quản trị – tiền tố `/api/v1/members`

Lệnh ghi cần `Origin` đúng. **(T-020)** `POST /members` và `POST /members/temp` **bắt buộc** `Idempotency-Key` (thiếu → 400 `E-SEC-2`); gửi lại cùng key → 201 với **đúng kết quả cũ** và header `Idempotent-Replayed: true`. `PATCH /members/{ref}` **bắt buộc** `version` (không dùng `Idempotency-Key`). Lỗi dạng `{detail:{code, message, ...}}`. **SĐT trả đầy đủ** (`phone`), không che.

| Method | Đường dẫn | Quyền | Ghi chú |
|---|---|---|---|
| GET | `/members/search?q=` | `member.search` | Tối đa 20 hội viên `{ref, member_code, name, phone, tier, is_active}`; `q` 1–50 ký tự, tìm theo mã / tên / SĐT (≥ 3 chữ số), gồm cả Ngừng. Rate limit 60/phút/người |
| GET | `/members?q=&kind=&status=&tier=&racket=&sort=&page=1&size=20` | `member.manage` | Danh sách |
| GET | `/members/next-code` | `member.manage` | `{member_code}` Mã HV dự kiến (chỉ để hiển thị; mã thật cấp lúc lưu) |
| POST | `/members` → 201 | `member.manage` | Thêm hội viên. **(T-026, đã vào `dev`)** Phản hồi là `MemberRow` thêm `account_created` (`true`: SĐT chưa có tài khoản nên vừa tạo, mật khẩu ban đầu = SĐT; `false`: SĐT đã có tài khoản, mật khẩu hiện có giữ nguyên) và `initial_password_expires_at` (lúc tạo + `MEMBER_INITIAL_PASSWORD_DAYS` = 3 ngày; chỉ có khi `account_created`; quá hạn → `E-AUTH-30`, dùng Quên mật khẩu). Gửi lại cùng `Idempotency-Key` trả đúng body lần đầu, gồm cả hai trường. Mật khẩu **không** nằm trong response, log, nhật ký hay outbox: giao diện tự ghép "Mật khẩu ban đầu: {SĐT}" từ SĐT vừa nhập. Hạn là UTC có múi giờ, giao diện đổi sang giờ Việt Nam |
| POST | `/members/temp` → 201 | `member.manage` | Tạo hồ sơ tạm |
| GET | `/members/{ref}` | `member.manage` | Chi tiết; **ghi nhật ký `member.view`** mỗi lần xem |
| PATCH | `/members/{ref}` | `member.manage` | Sửa hội viên hoặc hồ sơ tạm |

**Danh sách** `GET /members`:

- `kind`: `member` \| `temp` (bỏ trống = cả hai). `status`: `active` \| `inactive`. `tier`: một trong 8 bậc, hoặc `none` (= chưa xếp hạng). `racket`: tên vợt (không phân biệt hoa thường). `q` tối đa 50 ký tự.
- `sort`: bỏ trống = **hồ sơ thêm mới nhất trước** (hội viên và hồ sơ tạm xếp chung; hồ sơ tạm được nâng lên hội viên (T-021) tính theo ngày nâng). `bookings` hoặc `bookings_desc` = Số lần đặt giảm dần; `bookings_asc` = tăng dần; bằng nhau thì theo thứ tự mặc định.
- `size` 1–100 (mặc định 20).
- Trả `{items[], total, page, size, counts:{all, member, temp}, can:{edit_status, manage_rackets}}`. `counts` áp **mọi bộ lọc trừ `kind`**; `total` theo `kind`. `can` cho giao diện khóa ô theo quyền.
- Mỗi `items[]`: `{ref, kind, member_code, full_name, phone, gender: "male"|"female"|null, tier, racket, is_active, bookings, created_at, version}` (**T-021** thêm `source`: `counter` \| `self_register`). Hồ sơ tạm: `member_code`, `tier`, `racket` là `null`.

**Chi tiết** `GET /members/{ref}`: như một dòng, thêm `birth_date` (`null` = chưa nhập), `note`, `total_minutes` (tổng **phút** đã đặt), `recent_bookings[]` (5 booking gần nhất theo giờ chơi: `{code, play_date, start_time, end_time, resource_name, amount}`) và `can`. Không tìm thấy → 404 `E-NOT-FOUND`.

**Thêm** `POST /members` body `{full_name, phone, gender?, tier?, birth_date?, racket?}` (trường lạ → 422; T-020 gỡ `upgrade_temp`):

- `tier` bỏ trống = chưa xếp hạng. `racket` là tên vợt.
- **`birth_date` (ngày sinh, đã vào `dev`, PR ngoài nhóm `fix/ui-ux`)**: `YYYY-MM-DD`, **tùy chọn**; **thông tin riêng tư như SĐT**: chỉ chính hội viên (`GET/PUT /member-area/me`) và người có `member.manage` (`GET /members/{ref}`, `POST/PATCH /members`) xem hoặc sửa; **không** có ở danh sách hội viên, trang công khai, phòng chơi, kỷ lục, lịch. **Chưa có** tuổi tối thiểu, hạng theo tuổi hay thông báo sinh nhật (chưa phải quy tắc). Nhật ký thao tác ghi ô "Ngày sinh" (`dd/mm/yyyy`) khi đổi, như các ô hồ sơ khác. Mã lỗi **khác nhau theo API, đúng như từng API vốn báo lỗi**: quầy `/members` → 422 `E-001`; hội viên `PUT /member-area/me` → `fields[].code = E-HV-1`; `null` hoặc bỏ trống = chưa nhập. Phải từ `1900-01-01` đến hôm nay (giờ VN), sai → 422 `E-001` "Ngày sinh không hợp lệ.". Hồ sơ tạm (`POST /members/temp`) **không có** ngày sinh.
- Hội viên mới ở trạng thái Hoạt động; **tạo luôn tài khoản web** cho SĐT đó nếu chưa có (12.5).
- SĐT đã thuộc hội viên → 409 `E-018`.
- SĐT đang là hồ sơ tạm → 409 `E-MEM-1` "Số điện thoại đã có hồ sơ tạm: {Họ tên} (tạo dd/mm/yyyy)" (kèm `ref`, `full_name`). **Không** nâng hồ sơ tạm, không tạo hội viên (người dùng chốt 31/10; T-020 gỡ `upgrade_temp` và nhật ký `member.promote`).

**Sửa** `PATCH /members/{ref}`: **bắt buộc `version`** (lấy từ danh sách hoặc chi tiết); chỉ gửi thêm ô muốn đổi, trong `full_name, gender, birth_date, tier, racket, is_active`. **Không đổi được SĐT.** `birth_date: null` = xóa ngày sinh; không gửi = giữ nguyên; sai → 422 `E-001`. `tier: null` = bỏ xếp hạng. Hồ sơ tạm chỉ nhận `full_name`, `gender` (ô khác, kể cả `birth_date` → 422 `E-MEM-6`). Đổi `is_active` khi không có `member.status` → 403 `E-AUTH-2`. Hội viên Ngừng → khóa tài khoản web; Hoạt động lại → mở.
Khóa lạc quan (T-020): `version` lệch → 409 `E-MEM-9` "Hội viên này vừa được cập nhật ở máy khác. Tải lại để xem bản mới nhất.", không ghi đè. Có ô đổi thì `version + 1`; không đổi gì thì giữ nguyên. Hội viên tự sửa ở khu hội viên (12.6) cũng dùng chính `version` này, nên hai bên chặn lẫn nhau.

**Hồ sơ tạm** `POST /members/temp` body `{full_name, phone, gender?}`. SĐT trùng hội viên → 409 `E-018`; trùng hồ sơ tạm → 409 `E-MEM-1`. Cần `Idempotency-Key`.

Kiểm đầu vào: Họ tên 1–100 ký tự (gộp khoảng trắng), thiếu → 422 `E-001`; SĐT sai → 422 `E-002`. Hai máy lưu cùng lúc đụng ràng buộc → 409 `E-012`.

### 12.4 Danh mục vợt – tiền tố `/api/v1/rackets`

| Method | Đường dẫn | Quyền | Ghi chú |
|---|---|---|---|
| GET | `/rackets?all=` | `member.manage` (**T-016:** thêm hội viên có hồ sơ) | Danh sách **phẳng** `{id, name, is_active, sort_order, member_count}`, theo `sort_order` rồi tên. Mặc định chỉ vợt đang dùng; `all=1` (chỉ Admin) gồm cả vợt ẩn |
| POST | `/rackets` → 201 | `racket.manage` | Body `{name, sort_order?}`. Trùng tên (không phân biệt hoa thường, gộp khoảng trắng) → 409 `E-MEM-5`. Ghi `racket.create` |
| PATCH | `/rackets/{id}` | `racket.manage` | Sửa `name`, `is_active` (ẩn / hiện), `sort_order`. Hồ sơ đang dùng vợt giữ tên cũ. Ghi `racket.update` |
| DELETE | `/rackets/{id}` → 204 | `racket.manage` | Xóa hẳn; hồ sơ đang ghi vợt này giữ nguyên tên |

Lưu hội viên với một tên vợt chưa có trong danh mục thì tên đó **tự thêm vào danh mục**. Không gom theo hãng.

### 12.5 Tài khoản hội viên do sân tạo

Quầy / Admin thêm hội viên thì hệ thống tạo luôn **tài khoản web** vai `member` cho SĐT đó, nếu SĐT chưa có tài khoản (đã có thì **không đụng**, không đổi mật khẩu).

| | |
|---|---|
| Vai | `member` (trước là `customer`). Tên cũ vẫn được ghi ở `audit_log.actor_type` (`customer`) để giữ dữ liệu nhật ký |
| Đăng nhập | SĐT + mật khẩu ban đầu **= chính SĐT** |
| Bắt đổi mật khẩu | Cờ `must_change_password`. Trước khi đổi, mọi API khách trả 403 `E-AUTH-25`; chỉ `GET /auth/me` và `POST /auth/password/change` dùng được. Giao diện chuyển sang `/doi-mat-khau` |
| Hạn | `MEMBER_INITIAL_PASSWORD_DAYS` (mặc định **3 ngày**) từ lúc sân tạo tài khoản. Quá hạn mà chưa đổi → đăng nhập đúng mật khẩu vẫn **không** cấp phiên, 403 `E-AUTH-30`; phải bấm Quên mật khẩu (OTP). Đặt lại xong thì bỏ cờ |
| Ngừng | Hội viên Ngừng → tài khoản bị khóa và JWT cũ hết hiệu lực; Hoạt động lại → mở |

`POST /auth/password/change` (khách đăng nhập, cần Origin): body `{new_password, current_password?}`. Đang bị bắt đổi lần đầu thì **không cần** `current_password`. Xong: bỏ cờ, JWT cũ hết hiệu lực, cấp cookie mới. Lỗi: 400 `E-AUTH-28` (mật khẩu hiện tại sai), 422 `weak_password`, 422 `E-AUTH-26` (mật khẩu trùng SĐT; chỉ mật khẩu ban đầu mới được trùng SĐT), 422 `E-AUTH-40` (trùng mật khẩu cũ, kể cả khi đổi lần đầu).

Khác với T-013: `E-AUTH-22` dùng chung một lỗi cho **mọi** SĐT đã có tài khoản (kể cả tài khoản hội viên sân tạo), kèm `phone` để điền link Quên mật khẩu. Khách tự đăng ký đi qua 2 bước OTP (mục 11.2 và 12.11).
`UserOut` thêm `must_change_password`; `kind` của kết quả đăng nhập khách là `"member"` (không còn `"customer"`).

**Thẻ hội viên của chính khách:** `GET /me/member` (SĐT lấy từ tài khoản, không nhận tham số) → `{member_code, full_name, tier, is_active, gender, racket, created_at, bookings, total_minutes}`; `GET /me/member/bookings?page=` → `{items[], total, page, size:10}`, mới nhất trước. Lỗi: 401, 403 `E-AUTH-25`, 403 `E-AUTH-29` (SĐT chưa xác minh OTP), 404 (không có hồ sơ **hội viên** cùng SĐT; hồ sơ tạm không tính).
Điều kiện xem (`can_view_member_card`): tài khoản do sân tạo, **hoặc** SĐT đã xác minh bằng OTP. Tài khoản đời cũ tự đăng ký không OTP bằng SĐT của hội viên phải xác minh SĐT trước. Gọi `POST /auth/phone/verify` đúng SĐT đang gắn vào tài khoản (chưa xác minh) thì xác minh tại chỗ. **(T-021)** Từ nay mọi tài khoản đã xác minh SĐT đều tự có hồ sơ hội viên (12.11), nên `E-AUTH-29` và `E-HV-8` chỉ còn gặp với tài khoản chưa xác minh SĐT.

### 12.6 Khu hội viên trên web – `/api/v1/member-area` (T-016)

Dành cho khách đã đăng nhập **và là hội viên**: hồ sơ của tài khoản là hồ sơ `kind=member` **cùng SĐT**, với điều kiện `can_view_member_card` (12.5). Không có cột liên kết riêng. Mọi API lấy hồ sơ **theo phiên**, không nhận id trên URL (trừ ảnh). Phiên Admin / nhân viên → 401 `E-AUTH-1`. `GET /auth/me` và các kết quả đăng nhập thêm `is_member: bool`.

| Method | Đường dẫn | Ghi chú |
|---|---|---|
| GET | `/member-area/me` | Hồ sơ của tôi. `Cache-Control: no-store` |
| PUT | `/member-area/me` | Lưu thay đổi. Cần Origin. Trả như GET |
| PUT | `/member-area/me/avatar` | Multipart: `file` (JPG / PNG / WebP ≤ `AVATAR_MAX_BYTES`), `crop_x`, `crop_y`, `crop_size` → `{avatar_url}`. 20 lần/phút/người. **Không** tăng `version` |
| DELETE | `/member-area/me/avatar` → 204 | Chưa có ảnh vẫn 204 |
| GET | `/member-area/avatars/{customer_id}?v=` | Ảnh, công khai. `image/webp`, `ETag`, `Cache-Control: public, max-age=31536000, immutable`, `nosniff`, CSP `default-src 'none'; sandbox`; 304 theo `If-None-Match` |

`GET /member-area/me` → `{member_code, full_name, short_name, nickname, email, email_verified, recovery_email_ready, has_password, email_code_ready, phone, joined_at, tier, birth_date, racket, show_on_records, avatar_url, record_kmh, version}`:

- `phone` và `email` đầy đủ (chỉ chính chủ thấy). `short_name` = từ cuối của Họ tên. `joined_at` = ngày tạo hồ sơ hội viên (giờ VN).
- `email_verified`: email hồ sơ đã xác minh. `recovery_email_ready`: đã có email nhận mã quên mật khẩu (tính cả Google). `has_password`: `false` = chỉ đăng nhập Google, không xác minh email hồ sơ được. `email_code_ready`: web gửi được mã xác minh email (đã cấu hình SMTP hoặc `OTP_TEST_MODE`); `false` thì giao diện ẩn dải nhắc và nút Xác minh.
- `tier`: một trong 8 bậc hoặc `null` (chưa xếp hạng). `racket`: tên vợt hoặc `null`. `avatar_url` đã có `?v=`, `null` nếu chưa có ảnh. `record_kmh` luôn `null` ở đợt 1; **T-030 (đã vào `dev`)** trả kỷ lục thật, xem mục 13.6.

`PUT /member-area/me` body `{full_name, nickname, email, tier, birth_date?, racket, show_on_records, version}` (chuỗi rỗng = `null`; trường lạ → 422):

| Ô | Quy tắc |
|---|---|
| `full_name` | 1–100 ký tự (E-HV-1) |
| `nickname` | ≤ 20 ký tự (E-HV-1). Được trùng người khác |
| `email` | Tùy chọn, đúng định dạng (E-HV-10), không trùng hội viên khác, không phân biệt hoa thường (E-HV-11). **Không** dùng để đăng nhập hay khớp Google. Đã xác minh (mục 11.4) thì nhận mã quên mật khẩu; đổi hoặc xóa → mất dấu xác minh |
| `tier` | Bắt buộc là một trong 8 bậc (E-HV-1). Đang `null` thì được gửi `null` để giữ; đã có hạng thì **không** đổi về `null` |
| `birth_date` | **(đã vào `dev`, PR ngoài nhóm `fix/ui-ux`)** Ngày sinh `YYYY-MM-DD`, từ 1900 đến hôm nay (giờ VN). **Không gửi = giữ nguyên; gửi `null` = xóa.** Sai → `fields` có `birth_date` mã `E-HV-1` "Ngày sinh không hợp lệ." |
| `racket` | Tên vợt; chưa có trong danh mục thì tự thêm; rỗng = bỏ chọn. Lỗi tên vợt nằm trong `fields` |
| `show_on_records` | Mặc định `true` (từ migration `9a3c7e1f5b20`); hội viên tự tắt nếu không muốn hiện tên |
| `version` | Lấy từ GET, gửi lại. Hồ sơ đã được sửa nơi khác → 409 `E-HV-12`, không ghi đè |

Lỗi nhiều ô cùng lúc → 422 với `detail.fields[{field, code, message}]` (`field` ∈ `full_name | nickname | email | tier | birth_date | racket`); có lỗi thì **không lưu ô nào**. Không đổi gì → trả hồ sơ, không ghi, không tăng `version`.
`version` tăng cả khi hội viên tự sửa lẫn khi quầy sửa (12.3, từ T-020): quầy sửa xong thì hội viên đang mở bản cũ nhận `E-HV-12`, và ngược lại quầy nhận `E-MEM-9`.

Đổi **Họ tên** còn: cập nhật `users.full_name`, và đổi tên khách trên booking, vé, lượt thanh toán của hồ sơ (kể cả booking cũ); snapshot hạng lúc đặt giữ nguyên.

Lỗi chung: 401 `E-AUTH-1` · 403 `E-AUTH-25` (chưa đổi mật khẩu ban đầu) · 403 `E-AUTH-30` (mật khẩu ban đầu hết hạn) · 403 `E-HV-8` "Bạn chưa là hội viên." (không có hồ sơ hội viên cùng SĐT, hoặc SĐT chưa xác minh) · 413 `E-SEC-6` (thân gửi lên vượt khoảng 5 MB + 64 KB). **(T-021)** Riêng đường ảnh đại diện, thân quá lớn trả 413 `E-HV-13` ("Ảnh phải là JPG, PNG hoặc WebP, tối đa 5 MB.") dạng JSON thay vì ngắt kết nối; server đọc bỏ phần thân còn lại (tối đa 4 lần giới hạn) trước khi trả lỗi.

**Ảnh đại diện (xử lý ở server).** Kiểm magic bytes (chỉ JPEG, PNG, WebP); Pillow giải mã; **xoay theo EXIF trước khi cắt** (`crop_*` tính theo pixel của ảnh đã xoay, đúng như trình duyệt hiển thị); cắt vuông, thu về tối đa 512 px, mã hóa lại WebP chất lượng 85, không còn metadata; ảnh lớn hơn 40 MP bị từ chối. Sai định dạng, quá dung lượng, quá cỡ hoặc vùng cắt vượt ảnh → 422 `E-HV-13`. Ảnh lưu trong Postgres (bảng `customer_avatar`).

### 12.7 Mã lỗi

| Mã | HTTP | Khi nào |
|---|---|---|
| `E-001` | 422 | Thiếu hoặc quá dài (Họ tên, SĐT, tên vợt) |
| `E-002` | 422 | SĐT sai định dạng |
| `E-018` | 409 | SĐT đã là của hội viên |
| `E-MEM-1` | 409 | SĐT đã có hồ sơ tạm: "Số điện thoại đã có hồ sơ tạm: {Họ tên} (tạo dd/mm/yyyy)" (kèm `ref`, `full_name`) |
| `E-MEM-4` | 409 | Hết Mã HV (`HV9999`) |
| `E-MEM-5` | 409 | Tên vợt trùng trong danh mục |
| `E-MEM-6` | 422 | Hồ sơ tạm chỉ sửa họ tên, giới tính |
| `E-MEM-9` | 409 | (T-020) `version` lệch: hồ sơ vừa được cập nhật ở máy khác |
| `E-MEM-10` | 409 | (mục 335) Thêm vào phòng chơi một hội viên đang Ngừng |
| `E-SEC-2` | 400 | (T-020) Thiếu `Idempotency-Key` ở `POST /members`, `/members/temp` |
| `E-012` | 409 | Dữ liệu vừa được cập nhật ở máy khác (đụng ràng buộc duy nhất) |
| `E-NOT-FOUND` | 404 | Không có hồ sơ hoặc vợt |
| `E-AUTH-25` | 403 | Chưa đổi mật khẩu ban đầu |
| `E-AUTH-26` | 422 | Mật khẩu mới trùng SĐT |
| `E-AUTH-28` | 400 | Mật khẩu hiện tại sai |
| `E-AUTH-40` | 422 | Mật khẩu mới trùng mật khẩu cũ |
| `E-AUTH-29` | 403 | Cần xác minh SĐT để xem thẻ hội viên |
| `E-AUTH-30` | 403 | Mật khẩu ban đầu hết hạn (phải Quên mật khẩu) |
| `E-HV-1` | 422 | (T-016) Họ tên, biệt danh, trình độ thiếu hoặc quá dài |
| `E-HV-8` | 403 | (T-016) Chưa là hội viên |
| `E-HV-10` | 422 | (T-016) "Email không hợp lệ." |
| `E-HV-11` | 422 | (T-016) "Email đã được sử dụng." |
| `E-HV-12` | 409 | (T-016) Hồ sơ vừa được sửa ở nơi khác (khóa lạc quan `version`) |
| `E-HV-13` | 422 | (T-016) Ảnh sai định dạng, quá dung lượng, quá cỡ, vùng cắt sai |

Mã `E-HV-2…7, 9` của spec T-015 **không có trong code** (PR #21 dùng `E-MEM-*`, `E-001`, `E-002`, `E-018`); `E-HV-7` (SĐT gắn tài khoản khác) đã bỏ cùng quy tắc "quầy đổi SĐT". `E-MEM-2` và `E-MEM-3` đã gỡ ở T-020 (không còn chặn hội viên Ngừng, không còn nâng hồ sơ tạm). Mã đăng ký `E-AUTH-31`, `E-AUTH-32` ở mục 11.6.

### 12.8 Nhật ký thao tác

| `action` | Khi nào |
|---|---|
| `member.create` | Thêm hội viên (`detail.tier`) |
| `member.update` / `member.temp.update` | Sửa hội viên / hồ sơ tạm (`detail.fields` = các ô đã đổi, kèm `tier`, `is_active` nếu đổi) |
| `member.temp.create` | Tạo hồ sơ tạm (cả khi đặt quầy kèm hồ sơ tạm mới) |
| `member.view` | Xem chi tiết (ghi cả khi chỉ xem) |
| `racket.create` / `racket.update` | Thêm / sửa vợt trong danh mục |
| `member.self_update` (T-016) | Hội viên tự sửa: `detail.changes = {ô: [trước, sau]}` (email che dạng `m***@domain`), `renamed_items` khi đổi tên. Người làm: "Hội viên (tự sửa) · HV…". Không đổi gì thì không ghi |
| `member.avatar_update` / `member.avatar_delete` (T-016) | Đổi / xóa ảnh |
| `auth.password_changed` | Đổi mật khẩu |
| `auth.register` (T-021) | Khách đăng ký xong bằng OTP. Người làm: chính khách |
| `member.self_register` (T-021) | Hồ sơ hội viên được tạo vì tài khoản xác minh SĐT (đăng ký, `/auth/phone/verify`, OTP khi đặt online, Quên mật khẩu, hoặc backfill của migration). Chi tiết có Mã HV và SĐT đã che |
| `member.auto_upgrade_temp` (T-021) | Hồ sơ tạm được nâng lên hội viên vì chủ SĐT xác minh OTP (cùng dòng, giữ lịch sử) |
| `auth.phone_released` (T-021) | Tài khoản đời cũ chưa xác minh bị gỡ SĐT vì người khác xác minh OTP số đó (người làm: Hệ thống; kèm `disabled` nếu tài khoản bị vô hiệu) |

Màn Lịch sử thao tác (danh mục `audit_log/catalog.py`) hiện hai trong bốn dòng này: `member.auto_upgrade_temp` ("Tự nâng hồ sơ tạm thành hội viên", nhóm Hội viên) và `auth.phone_released` ("Gỡ SĐT khỏi tài khoản chưa xác minh", nhóm Tài khoản), cả hai do Hệ thống làm. `auth.register` và `member.self_register` do khách làm nên không hiện (quy ước PR #22).

### 12.9 Biến môi trường và gói mới

| Biến | Mặc định | Ghi chú |
|---|---|---|
| `MEMBER_INITIAL_PASSWORD_DAYS` | `3` | Hạn đổi mật khẩu ban đầu của tài khoản hội viên sân tạo |
| `AVATAR_MAX_BYTES` (T-016) | `5242880` (5 MB) | Dung lượng tối đa tệp ảnh đại diện. Đường tải nhận thân tới khoảng 5,06 MB, nên Caddy / Next rewrite phía trước không được chặn cỡ này |

T-016 thêm gói Python `pillow` và `python-multipart`: phải **build lại image** backend (đã làm khi lên `dev`). T-021 không thêm biến hay gói; nó dùng `REGISTER_IP_MAX_PER_HOUR` (10) đã có ở mục 6.

### 12.10 Chuyển dữ liệu (migration)

- `a3d81f5c2b6e` (PR #21, trên `dev`): đổi vai `customer` → `member` trong `users`; thêm `must_change_password`, `member_account_at`; bảng `racket`; cột `customer.gender`, `racket` (chuỗi), `public_id`; hạng 8 bậc: hạng ưu đãi cũ Vàng / Bạc / Đồng đổi hết thành `NULL` (chưa xếp hạng); cột `member_tier` ở các bảng ảnh chụp của booking engine nới 20 ký tự; index đếm lượt theo `customer_ref`. Script `python -m app.scripts.backfill_member_accounts` tạo tài khoản cho hội viên đã có.
- `dad220bfc992` (T-016, đã vào `dev`): `customer.nickname` (≤ 20), `email` (≤ 254, duy nhất theo `lower(email)`), `show_on_records` (mặc định `false`), `version`; bảng `customer_avatar`. Đảo ngược được.
- `5b98d354dd77` (T-019, đã vào `dev`): đơn đặt sân và mã con, mục 5.1. Ba migration `a3d81f5c2b6e` → `dad220bfc992` → `5b98d354dd77` nối thẳng, một head.
- `9738bbfe2eb7` (T-021, đã vào `dev`, nối sau `5b98d354dd77`): thêm giá trị `register` cho kiểu `otp_purpose`; bảng `registration_requests`; cột `customer.source` (`counter` mặc định); ràng buộc `ck_users_login_id` nay cho phép tài khoản **vô hiệu** không còn cách đăng nhập; **backfill dữ liệu tự chạy khi deploy** (mục 12.11). Đảo ngược được: hội viên đã được backfill tạo hoặc nâng **giữ nguyên**; ràng buộc `login_id` cũ được dựng lại ở dạng `NOT VALID` để không xóa tài khoản đã vô hiệu; mã OTP đăng ký chờ bị xóa.
- `9a3c7e1f5b20` (chưa vào `dev`, nối sau `4e8b1d6c92fa`): `customer.show_on_records` mặc định `true`, và bật cho hồ sơ đang có, trừ người mà lần đổi công tắc gần nhất trong nhật ký `member.self_update` là Bật → Tắt. Không tăng `version`. Downgrade chỉ trả mặc định về `false`, không đổi lại dữ liệu.

### 12.11 Tài khoản web đã xác minh SĐT = hội viên (T-021, đã vào `dev`)

> Đã vào `dev` (PR #24). Đối chiếu với code backend `dev` và handoff BE T-021 (gồm commit bổ sung `9bdcbf3`). Giao diện chưa kiểm.

**Quy tắc (R1).** Khi SĐT của một tài khoản khách vừa được xác minh bằng OTP, hệ thống bảo đảm có hồ sơ hội viên cùng SĐT (hàm `members.api.ensure_member_for_phone`, phía auth gọi qua `auth/enroll.py`):

| SĐT lúc đó | Kết quả |
|---|---|
| Chưa có hồ sơ | **Tạo hội viên** mới: Mã HV, chưa xếp hạng, Hoạt động, Họ tên lấy từ tài khoản, `source = self_register`. Ghi `member.self_register` |
| Có **hồ sơ tạm** | **Nâng trên cùng dòng** (cùng `ref`, giữ lịch sử đặt sân), giữ Họ tên của hồ sơ, ngày tạo hội viên = lúc nâng, `version + 1`. Ghi `member.auto_upgrade_temp` |
| Đã là hội viên | Chỉ liên kết, không đổi gì |
| Hội viên đang **Ngừng** | Vẫn liên kết, nhưng tài khoản bị khóa (`is_active = false`, JWT cũ hết hiệu lực) và API trả 403 `E-AUTH-31` |

R1 chạy ở **4 chỗ**, luôn sau khi chính chủ SĐT nhập đúng OTP: (1) `/auth/register/verify`; (2) `/auth/phone/verify`; (3) OTP khi đặt online lúc đã đăng nhập (`/web/booking/phone/verify`); (4) cuối Quên mật khẩu (`/auth/password-reset/confirm`). Màn quản trị **không** gọi R1: quầy thêm hội viên mà SĐT có hồ sơ tạm vẫn bị `E-MEM-1` (12.3). Không tạo tài khoản thứ hai và không đặt mật khẩu ban đầu.

**Đăng ký 2 bước** (mục 11.2): `POST /auth/register/request` rồi `POST /auth/register/verify`. `verify` tạo tài khoản và hội viên trong **một transaction**; trả `{account, member_code, upgraded_from_temp}` và đăng nhập luôn. Mật khẩu chờ (đã băm) bị xóa ngay khi đăng ký xong; phần còn lại xóa theo job dọn mã 24 giờ.

**Tài khoản đời cũ chưa xác minh.** Nếu SĐT đang thuộc một tài khoản khách đời cũ (đăng ký không OTP, SĐT chưa xác minh, không do sân tạo) thì **người xác minh OTP thắng**: tài khoản cũ bị gỡ SĐT và phiên cũ bị hủy; nếu nó không còn tên đăng nhập hay Google thì bị **vô hiệu**. Ghi `auth.phone_released`. SĐT thuộc tài khoản đã xác minh, do sân tạo, Admin hoặc nhân viên → `E-AUTH-22`.

**Đặt online khi đã đăng nhập** (`POST /web/booking/phone/verify`): SĐT trùng SĐT tài khoản → xác minh tài khoản, rồi R1. Tài khoản Google chưa có SĐT → **gắn SĐT** theo đúng luật `/auth/phone/verify` (SĐT thuộc khách khác thì gộp; cookie đã đổi, phản hồi có `account_merged: true`, giao diện tải lại `/auth/me`). Gặp `E-AUTH-17` / `E-AUTH-18` thì **không gắn nhưng vẫn cấp `phone_token`**: lượt đặt không bị chặn. Phản hồi thêm `became_member`, `member_code`, và `reason` khi khách đang đăng nhập mà tài khoản không được gắn SĐT hoặc không thành hội viên: `E-AUTH-17` (tài khoản có SĐT khác), `E-AUTH-18` (SĐT không dùng được), `E-AUTH-31` (hội viên Ngừng, tài khoản bị khóa). Cả ba trường hợp `phone_token` vẫn dùng được để đặt.

**Backfill tự chạy khi deploy** (migration `9738bbfe2eb7`): mọi tài khoản `member` đang hoạt động, có SĐT đã xác minh và chưa có hồ sơ hội viên, theo thứ tự xác minh, được tạo hội viên mới hoặc nâng hồ sơ tạm. Nhật ký ghi người làm Hệ thống, `backfill: true`. Khác với `backfill_member_accounts` (12.10) là script tay tạo **tài khoản** cho hội viên cũ.

**Bảo mật.** Bước `request` không tra SĐT đã có tài khoản hay chưa: mọi SĐT nhận cùng trả lời, cùng lượng việc (băm mật khẩu, phát mã); `E-AUTH-22` chỉ báo sau khi nhập đúng OTP, tức người dò phải giữ được SIM. Khóa theo SĐT và mã dùng một lần: hai lần `verify` đồng thời cho 1×201 và 1×400, chỉ có một tài khoản và một hội viên. Giới hạn OTP dùng chung với T-013 (theo SĐT và IP), cộng 10 lần/giờ/IP cho bước `request`.

**Production chưa có Zalo.** Không có kênh OTP (`OTP_TEST_MODE` tắt, thiếu Zalo) thì `/auth/register/request` trả 503 `E-AUTH-23`: production tạm không cho khách tự đăng ký cho tới khi có Zalo. Đây là hành vi đúng.

## 13. Khu hội viên: tổng quan, lịch sử thanh toán, phòng chơi, thông báo, lịch sử chơi, xếp hạng tốc độ (T-017, T-018, T-027, T-029, T-030, T-046, T-047, T-048, T-049)

> Đã vào `dev` (PR #24). Đối chiếu với code `dev` (`member_area/home_router.py`, `play_rooms/`, `member_inbox/`) và handoff BE T-017 mốc 1, mốc 2, T-018. Tên trang đối chiếu theo thư mục `frontend/src/app/hoi-vien/`; nút và nội dung màn chưa kiểm trên giao diện. Nếu code lệch tài liệu này, code đúng.

Tiền tố `/api/v1/member-area`. Chung cho mọi endpoint:

- Chỉ **hội viên có tài khoản liên kết** (điều kiện như mục 12.6): chưa đăng nhập → 401; chưa là hội viên → 403 `E-HV-8`.
- Lệnh ghi cần `Origin`. Lệnh ghi trên phòng cần thêm `Idempotency-Key` (gửi lại cùng key → đúng kết quả cũ, header `Idempotent-Replayed`) và `version` của phòng, rồi trả `RoomDetail` mới nhất: giao diện thay luôn state, không cần GET lại. Ngoại lệ không cần `version`: hủy xin vào (`DELETE …/join-requests/mine`), nhận hoặc từ chối lời mời.
- **Không có SĐT** ở bất kỳ phản hồi nào. Người được nhận diện bằng `display_name` (Biệt danh nếu có, không thì Họ tên) và `avatar_url` (`/api/v1/member-area/avatars/{id}?v=…`, `null` thì giao diện hiện chữ cái đầu). Id người trong phòng là `members[].id` (id dòng thành viên phòng).

### 13.1 Tổng quan và lịch sử thanh toán (T-018)

| Method | Path | Ghi chú |
|---|---|---|
| GET | `/overview` | `{greeting_name, today, today_count, upcoming[], unread_count}`, `no-store`. Giao diện: `/hoi-vien` |
| GET | `/payments?month=YYYY-MM&kind=all\|booking\|ticket` | `{month, months[], summary, items[]}`, `no-store`. Tháng sai định dạng → 422. Giao diện: `/hoi-vien/lich-su-thanh-toan` |
| GET | `/payments/{code}` | Một khoản đã thanh toán **của mình** (cùng dạng một `items[]`); khoản khác hoặc không có → 404 `E-NOT-FOUND`. Dùng cho hóa đơn. `code` là mã con booking hoặc mã vé (không in ra cho khách) |
| GET | `/rooms/by-booking/{code}` | `{room_id}`. `code` = mã con, lấy từ `items[].code` của `GET /web/booking/checkouts/{token}` khi `status = "paid"`. 404 khi phòng chưa tạo hoặc mình không ở trong phòng. Giao diện thử lại khoảng 10 lần, cách 2 giây |

**`/overview`:**

- `greeting_name`: Biệt danh; không có thì tên ngắn (chữ cuối của Họ tên). Câu chào sáng, chiều, tối do giao diện tự tính. `today` là hôm nay giờ Việt Nam.
- `today_count`: mọi lịch chơi hôm nay chưa kết thúc (không chỉ 4 mục trả về). `unread_count`: thông báo chưa đọc.
- `upcoming[]` (tối đa 4, theo giờ bắt đầu): `{room_id, booking_code, order_code, play_date, start_at, end_at, phase: upcoming|ongoing, resource_name, resource_type_name, role: host|member, host_name, members_preview[] (≤ 4 người), count, capacity}`.
  - `room_id = null`: booking chưa có phòng → **ẩn** nút "Vào phòng"; khi đó `count` và `capacity` cũng `null`.
  - `booking_code` là mã con (nội bộ, không hiện); `order_code` là mã chung để hiện.
  - Nguồn: phòng chưa đóng mà mình đang ở trong (mọi ngày), và booking của mình chưa kết thúc mà chưa có phòng. Theo hồ sơ `[id, "phone:<sđt>"]`, nên gồm cả booking đặt online trước khi có hồ sơ. Booking đã có phòng mà mình đã rời **không** hiện.

**`/payments`:**

- Chỉ khoản **Đã thanh toán**, gồm booking và vé. Tháng tính theo `paid_at`, giờ Việt Nam (31/03 17:30 UTC thuộc tháng 4). Mặc định tháng hiện tại.
- `months`: tối đa 12 tháng gần nhất có giao dịch, luôn có tháng hiện tại, mới nhất trước.
- `summary` tính cho **cả tháng**, không theo `kind`: `{total, count, bookings: {count, hours}, tickets: {count, total}}`. Số trên tab "Tất cả / Đặt sân / Vé" lấy từ đây.
- `items[]` (mới nhất trước): `{kind: booking|ticket, code, display_code, title, event_name, resource_names[], play_date, start_at, end_at, amount, paid_at, method: "QR"|"Tiền mặt", channel: counter|online}`.
  - `display_code`: booking = mã chung (`order_code`), vé = mã vé. `code` chỉ để gọi chi tiết, không in ra.
  - `title`: "Đặt sân · Sân 1 · 18h–19h" hoặc "Vé sự kiện · {tên} · {sân}".
- Booking của hồ sơ có SĐT chưa liên kết (`phone:…`) vẫn nằm trong lịch sử.
- **(T-023, đã vào `dev`)** Vé mua online cũng hiện ở đây, có hóa đơn.

**Đặt sân trong khu hội viên** (`/hoi-vien/dat-san`): giao diện dùng lại `POST /web/booking/checkouts` với `as_member: true`. Họ tên và SĐT lấy từ hồ sơ của phiên (`full_name`, `phone` gửi lên bị bỏ qua), **không** cần `phone_token`. Không phải hội viên liên kết đang Hoạt động (ẩn danh, chưa xác minh, Ngừng) → 403 `E-HV-8`. **Không gửi cờ** thì giữ nguyên như `/dat-san`: đặt hộ SĐT khác vẫn cần `phone_token`. Đơn nhiều sân hay nhiều khối: **mỗi khối một phòng**, nên giao diện gọi `by-booking` cho từng `items[].code`.

### 13.2 Phòng chơi (T-017)

**Khái niệm.**

- Một **phòng** cho mỗi khối booking (mã con). Host = hồ sơ khách của booking, đứng sẵn trong Hàng chờ. Sức chứa 8 người, tính cả Host.
- Booking `phone:` (đặt online lúc chưa có hồ sơ) **chưa** tạo phòng khi khách chưa đăng ký, kể cả khi đã có hồ sơ tạm (nếu tạo sẵn, màn Theo dõi sân của Admin sẽ hiện phòng). Khách đăng ký bằng đúng số đó thì `play_rooms_tick` tạo phòng trong khoảng một phút cho mọi khối chưa kết thúc, chưa hủy, bất kể ngày nào; Host = hội viên đang giữ số (cùng nghĩa với `booking_refs`). Buổi đã kết thúc trước lúc đăng ký không có phòng; `customer_ref` của booking không đổi. Điều kiện "Host là hội viên **Hoạt động** có tài khoản liên kết" xét lúc đọc và lúc ghi; không đủ thì phòng bị ẩn (404). Hồ sơ tạm được nâng lên hội viên (T-021, cùng id) thì phòng tự hiện.
- Phòng tạo từ sự kiện outbox `booking.created` (có thêm `resource_code`, `resource_name`, `resource_type_name`, `start_at`, `end_at`; **không** có tham chiếu khách hay SĐT). Worker job `play_rooms_tick` là lưới an toàn và là backfill lúc deploy (mục 7).
- Phòng đóng sau giờ kết thúc + 10 phút: ghi bị chặn ngay (`E-ROOM-1`) kể cả khi job chưa chạy; job đổi `status = closed`, yêu cầu và lời mời đang chờ thành `expired`, trận đang chơi thành `abandoned`.
- Danh sách chỉ có phòng **hôm nay** còn mở. Xem một phòng đã đóng bằng `GET /rooms/{id}` vẫn được.

| Method | Path | Ghi chú |
|---|---|---|
| GET | `/rooms?scope=all\|mine&q=` **(`q`: T-054)** | `RoomList = {date, ongoing_count, upcoming_count, mine_count, all_count, items: RoomCard[]}`, xếp theo giờ bắt đầu rồi tên sân. Giao diện: `/hoi-vien/danh-sach-san` |
| GET | `/rooms/{id}` | `RoomDetail`. Không có hoặc Host chưa đủ điều kiện → 404 `E-NOT-FOUND`. Giao diện: `/hoi-vien/phong/{id}` |
| POST | `/rooms/{id}/join-requests` `{version}` | Xin vào; bấm lại không tạo thêm. Tối đa 10 lần/ngày/người → 429 `E-SEC-5` |
| DELETE | `/rooms/{id}/join-requests/mine` | Hủy xin vào |
| POST | `/rooms/{id}/join-requests/{rid}/approve` · `/reject` `{version}` | Chỉ Host (`E-ROOM-7`) |
| POST | `/rooms/{id}/invites` `{phone, version}` | Chỉ Host. SĐT **đầy đủ** của người được mời, chuẩn hóa như đăng nhập. Tối đa 20 lần/giờ/Host, **tính cả lần lỗi** (chống dò SĐT) → 429 `E-SEC-5` |
| POST | `/invites/{iid}/accept` · `/decline` | Chính người được mời; lời mời của người khác → 404 |
| POST | `/rooms/{id}/leave` `{version}` | Host rời → Host mới **ngẫu nhiên** (ưu tiên người còn đủ điều kiện làm Host; nếu không ai đủ thì vẫn chuyển cho một người, phòng giữ `open` nhưng bị ẩn theo quy tắc trên). Người cuối rời → phòng `closed`. Đang ở trận `playing` → `E-ROOM-5` |
| POST | `/rooms/{id}/members/{mid}/kick` · `/transfer-host` `{version}` | Chỉ Host. `mid` = `members[].id`. Tự mời ra, chuyển cho chính mình → 404 |
| PUT | `/rooms/{id}/format` `{format: "2v2"\|"1v1", version}` | Chỉ Host. Đã bốc → xóa kết quả bốc. Đang chơi → `E-ROOM-11` |
| POST | `/rooms/{id}/draw` `{version}` | Bốc ngẫu nhiên hoặc bốc lại (trận `drawn`, giữ nguyên số `#n`). `E-ROOM-8` nếu Hàng chờ chưa đủ 4 (2v2) hoặc 2 (1v1); `E-ROOM-11` nếu đang chơi |
| PUT | `/rooms/{id}/lineup` `{team_a[], team_b[], version}` **(T-027, đã vào `dev`)** | Chỉ Host tự xếp đội hình thay cho Bốc. Cần `Idempotency-Key`. `team_a` / `team_b` là `members[].id` (cùng loại id dùng để mời ra), mỗi đội đúng 2 người (2v2) hoặc 1 người (1v1). Lưu thành trận `drawn` như kết quả Bốc: `current_match.status = "drawn"`, `team_a` / `team_b` là `[{member_id, display_name, avatar_url}]`. Xem bên dưới |
| POST | `/rooms/{id}/start` `{version}` | Trận `drawn` → `playing`, người được bốc sang "Đang chơi"; hồ sơ tạm trong đội hình thành hội viên (13.10). `E-ROOM-10` nếu sớm hơn `can_start_from`; `E-ROOM-8` nếu chưa bốc |
| POST | `/rooms/{id}/matches/{no}/result` `{score_a, score_b, version}` | Lưu **một lần**, không sửa: 0–99, không hòa, sai → 422 `E-ROOM-9`. Gửi lại **cùng** `Idempotency-Key` → đúng kết quả cũ; **khác** key → 409 `E-ROOM-6`. Người chơi về **cuối** Hàng chờ. Ghi nhật ký `room.match_saved` |
| GET | `/rooms/{id}/matches?format=` | `MatchList = {total, count_2v2, count_1v1, items}`; số đếm tính mọi thể thức, `items` lọc theo `format`, mới nhất trên cùng. Mỗi item: `{no, format, started_at, ended_at, team_a[], team_b[] (tên lúc bốc), score_a, score_b, winner: a\|b}`. Chỉ trận đã lưu (không có trận bỏ dở) |
| GET | `/rooms/{id}/ranking?format=` | `items[] = {rank, display_name, avatar_url, wins, losses, played, win_rate (0–1), is_me}`. Xếp theo số trận thắng, bằng nhau thì tỉ lệ thắng; đồng hạng khi bằng cả hai (kiểu 1, 1, 3) |

**ETag cho polling:** `GET /rooms`, `/rooms/{id}`, `/matches`, `/ranking` trả `ETag` (weak, theo nội dung và người xem) và `Cache-Control: no-cache, private`. Gửi `If-None-Match` mà không có gì đổi → **304** không có thân. Giao diện hỏi lại mỗi 5 giây và giữ ETag của lần trước.

**Tìm phòng theo mã booking và phòng đã kết thúc (T-054, đã vào `dev`):** đường thật là `GET /api/v1/member-area/rooms?q=` (spec ghi tắt `/api/v1/rooms`). Đối chiếu code backend `be/T-054-rooms-search` @ `2cfbc4d` (cục bộ; thêm `can_view` sau bản đầu `a1732f3`). Nhánh này đã gộp `be/T-052-cancel-started`; cả hai đã lên `dev` cùng PR #53. Không migration. BACKEND chạy 143 test xanh, chưa chạy cả bộ test (chờ CI). Giao diện chưa kiểm.

- **`q`:** bỏ khoảng trắng, không phân biệt hoa thường, phải khớp `^BK-\d{8}-\d{3}(-\d{2})?$` (mã đơn hoặc mã con); phải nhập **đủ mã**, không tìm theo từng ký tự hay một phần. Không khớp định dạng → `items: []`, không lỗi, kể cả `q` rỗng.
- **Khi có `q`:** bỏ qua `scope`, tìm ở **mọi ngày** (không chỉ hôm nay); khớp đúng mã con, hoặc mọi khối của mã đơn; xếp theo giờ bắt đầu. `Cache-Control: no-store`, **không có ETag**. Số liệu banner (`ongoing_count`…) vẫn là của hôm nay, không theo `q`.
- **Giới hạn:** 30 lượt tìm mỗi phút mỗi tài khoản, tính cả `q` sai định dạng; quá → 429 `E-SEC-5` kèm `Retry-After`. Danh sách thường (không có `q`) không tính lượt. Lý do: mã đoán được theo ngày, không giới hạn thì dò được lịch đặt của người khác.
- **Không tìm ra** (cùng kết quả rỗng, không báo lý do): mã không tồn tại, sai định dạng, Host chưa đủ điều kiện, booking đã hủy mà phòng không có trận `finished`, booking chưa có phòng.
- **`RoomCard` thêm:** `status` (`open` | `ended`; `phase` giữ nguyên), `play_date` (ngày chơi giờ VN) và `can_view`. Danh sách thường luôn `open`. **Không** có mã booking, SĐT hay id hồ sơ trong thẻ.
- **`ended`** khi phòng đã đóng, hoặc hết giờ cộng ân hạn mà job chưa kịp đóng, hoặc booking đã hủy. Với phòng `ended`: `my_join_block = null`, `my_invite_id = null`, `my_join_pending = false` (không thêm giá trị mới cho `JoinBlock`); giao diện dựa vào `status` để ẩn nút Xin vào. Xin vào phòng đã đóng bằng API vẫn trả 409 `E-ROOM-1`.
- **Đổi quy tắc T-017: phòng đã kết thúc chỉ "người trong phòng" xem được.** Trước đây mọi hội viên mở được `GET /rooms/{id}` của phòng đã đóng theo id tuần tự, nên có thể quét ai chơi với ai. Từ T-054, phòng `ended` mà mình **không** là người trong phòng thì:
  - `GET /rooms/{id}`, `GET /rooms/{id}/matches` và `GET /rooms/{id}/ranking` trả **404 `E-NOT-FOUND`**, giống hệt phòng không tồn tại;
  - trong kết quả tìm, thẻ phòng có `can_view = false`, `members = []`, `member_count = 0` (người ngoài không biết ai chơi, kể cả khi tìm đúng mã); giao diện ẩn nút "Xem phòng";
  - phòng đang mở: như cũ (`can_view = true`).
  - **"Người trong phòng"** = Host hiện tại, hoặc người **từng** là thành viên (kể cả đã rời hoặc bị mời ra), tính từ dấu vết còn lại: chủ đơn, yêu cầu hoặc lời mời đã `accepted`, đội trong các trận, và người sở hữu booking. Người chỉ xin vào hoặc chỉ được mời mà chưa vào thì **không** tính. Người trong phòng xem được ở chế độ chỉ đọc.
  - Mục 13.5 (Lịch sử chơi) mở phòng qua cùng quy tắc này: người từng chơi trận trong phòng luôn là người trong phòng nên mở được.

**`RoomCard`:** `{id, resource_name, resource_type_name, start_at, end_at, phase: upcoming|ongoing, host, members[], member_count, capacity, is_mine, my_join_pending, my_invite_id, version}`. Nút theo thứ tự: `is_mine` → "Vào phòng"; `my_invite_id` → "Nhận lời mời" / "Từ chối"; `my_join_pending` → "Đã xin vào" (bấm để hủy); `member_count >= capacity` → "Đã đủ"; còn lại → "Xin vào".

**`RoomDetail`:** `{id, status: open|closed, phase: upcoming|ongoing|closed, format, resource_name, resource_type_name, start_at, end_at, closes_at, can_start_from, capacity, version, my_role: host|member|outsider, my_join_pending, my_invite_id, members[], join_requests[], invites[], current_match}`.

- `members[] = {id, display_name, avatar_url, role: host|member, queue_state: waiting|playing, waiting_since, is_me}`, Host đứng đầu, rồi theo giờ vào.
- `join_requests[]`, `invites[]` = `{id, display_name, avatar_url, created_at}`; **chỉ Host thấy**, người khác nhận `[]`.
- `can_start_from` = giờ bắt đầu − 15 phút; `closes_at` = giờ kết thúc + 10 phút.
- `current_match` = `null` hoặc `{no, format, status: drawn|playing, team_a[], team_b[], started_at}`; mỗi người chơi `{member_id (null nếu đã rời), display_name, avatar_url}`. Trận đã lưu thì `current_match = null`. Giao diện làm mờ "Bốc ngẫu nhiên" và đổi thể thức khi `status = playing`.

**Quy tắc bốc (do server làm, `secrets.SystemRandom`):**

- Phòng chưa có trận nào bắt đầu: mọi người coi như cùng mốc, bốc ngẫu nhiên hoàn toàn.
- Sau đó: lấy người có `waiting_since` sớm nhất. Gặp nhiều người cùng mốc ở vị trí cần cắt thì bốc ngẫu nhiên trong nhóm đó. Chia đội ngẫu nhiên.
- Mỗi phòng chỉ có một trận `drawn` hoặc `playing` (ràng buộc unique một phần trong DB). Người đã được bốc mà rời hoặc bị mời ra → xóa kết quả bốc. Đóng phòng khi đang chơi → trận `abandoned` (không tỉ số, không vào Lịch sử hay Xếp hạng), mọi người về Hàng chờ.
- Giới hạn 8 người giữ bằng khóa dòng phòng (`FOR UPDATE`) trước khi đếm: 3 lệnh duyệt đồng thời khi phòng đang 7 người → 1 thành công, 2 nhận 409.

**Mã lỗi phòng chơi:**

| Code | HTTP | Thông điệp / khi nào |
|---|---|---|
| E-ROOM-1 | 409 | "Phòng đã đóng." |
| E-ROOM-2 | 409 | "Phòng đã đủ 8 người." |
| E-ROOM-3 | 422 | "Số điện thoại này chưa có tài khoản hội viên." Một câu cho mọi lý do (không có hội viên, chưa liên kết, Ngừng): không dò được SĐT |
| E-ROOM-4 | 409 | "Người này đã ở trong phòng." (kể cả tự mời mình) |
| E-ROOM-5 | 409 | "Bạn đang trong trận #n. Kết thúc trận trước khi rời phòng." hoặc "Người này đang trong trận #n…" (kèm `match_no`) |
| E-ROOM-6 | 409 | "Phòng vừa thay đổi, đã tải lại." (`version` cũ, hoặc lưu kết quả bằng key khác). Giao diện tải lại phòng |
| E-ROOM-7 | 403 | "Chỉ Host được làm thao tác này." |
| E-ROOM-8 | 409 | "Chưa đủ người để bốc." |
| E-ROOM-9 | 422 | "Tỉ số không hợp lệ (0–99, không hòa)." |
| E-ROOM-10 | 409 | "Chưa tới giờ bắt đầu trận." |
| E-ROOM-11 | 409 | "Trận #n đang diễn ra. Kết thúc trận trước." (bốc hoặc đổi thể thức lúc đang chơi; kèm `match_no`) |
| E-ROOM-12 | 422 | **(T-027)** "Đội hình không hợp lệ." (người không ở phòng, trùng người, hoặc mỗi đội không đúng số người của thể thức) |
| E-NOT-FOUND | 404 | "Không tìm thấy phòng." (không có, Host chưa đủ điều kiện, hoặc không phải của mình) |

**Nhật ký:** `room.join_approved`, `room.kicked`, `room.host_transferred` (`reason`: `host_left` hoặc `transfer`), `room.match_saved` (tỉ số, đội), `room.lineup_set` (T-027). Người làm là khách.

**Host tự xếp đội hình `PUT /rooms/{id}/lineup` (T-027, đã vào `dev`):**

> Đối chiếu với code backend `be/T-027-doi-hinh` @ `1ad3180` (nay đã vào `dev`). Giao diện chưa kiểm. **Không migration**: `play_match` đã có `team_a`, `team_b`, `names`. Không quyền hay cấu hình mới.

- Body `{team_a: [member_id…], team_b: [member_id…], version}`, trả `RoomDetail` mới nhất. Cần `Origin` và `Idempotency-Key`; gửi lại cùng key → kết quả cũ, header `Idempotent-Replayed: true`. Chỉ Host.
- Tạo hoặc **thay** trận `drawn` của phòng, dùng chung hàm với Bốc: xếp lại hoặc bốc lại giữ nguyên số trận `#n`; tên người chơi được chụp lúc xếp. Bốc sau khi xếp tay thì kết quả bốc thay cả đội hình.
- **Không đổi `waiting_since`** của ai: thuật toán ưu tiên người chờ lâu chỉ áp khi Bốc.
- Sau khi lưu, "Bắt đầu trận", đổi thể thức (xóa đội hình) và người trong đội hình rời phòng hoặc bị mời ra (xóa đội hình) chạy như T-017. Mọi thành viên thấy đội hình qua `version` / ETag như thường.
- Bản nháp chưa đủ người **không** lưu lên server: giao diện chỉ gọi khi đủ người.

| Lỗi | HTTP | Khi nào |
|---|---|---|
| `E-NOT-FOUND` | 404 | Không có phòng hoặc không xem được |
| `E-ROOM-1` | 409 | Phòng đã đóng |
| `E-ROOM-6` | 409 | `version` cũ |
| `E-ROOM-7` | 403 | Không phải Host |
| `E-ROOM-11` | 409 | Đang có trận `playing` (kèm `match_no`) |
| `E-ROOM-12` | 422 | Người không ở phòng, trùng người, hoặc mỗi đội không đúng 2 (2v2) / 1 (1v1) |
| (validation) | 422 | Một đội gửi hơn 2 phần tử |
| `E-SEC-2` | 400 | Thiếu `Idempotency-Key` |

Audit `room.lineup_set` (người làm: khách là Host): `detail` có `match_no`, `format`, `team_a` / `team_b` (id khách) và dòng thay đổi "Trận #n: Đội A {tên} – Đội B {tên}". Không có SĐT. Như các audit `room.*` khác, action này không nằm trong danh mục lọc của màn Lịch sử thao tác.

### 13.3 Thông báo (module `member_inbox`)

| Method | Path | Ghi chú |
|---|---|---|
| GET | `/notifications?unread=` | `{items, unread_count}`: 30 ngày gần nhất, tối đa 50, mới nhất trước, `no-store`. Mỗi item: `{id, kind, text, link, created_at, read}` |
| POST | `/notifications/read-all` · `/notifications/{id}/read` | 204. Cần `Origin`, **không** cần `Idempotency-Key`. Thông báo của người khác → 404 |

- `kind`: `room.invited`, `room.join_requested`, `room.join_approved`, `room.join_rejected`, `room.kicked`, `room.host_assigned`, `room.added` (mục 335: sân thêm vào phòng), `room.cancelled`, `booking.cancelled`, và **(T-076, chưa vào `dev`)** `booking.reminder`, `booking.moved`, `booking.paid`. `link` = `/hoi-vien/phong/{id}` cho các `kind` phòng (riêng `room.cancelled` không có `link`); `/hoi-vien/lich-su-choi` cho `booking.reminder`, `booking.moved`, `booking.paid` và (từ T-076) `booking.cancelled`. Các `kind` này cũng được **gửi thành thông báo đẩy** (mục 14).
- Thông báo tạo cùng transaction với hành động. Sau commit phát `member.notification_created` `{id, customer_id, kind}` (không có SĐT); từ T-076 handler này **xếp job gửi Web Push** cho các `kind` được phép (mục 14); vẫn là chỗ nối Zalo sau này. Rollback thì không phát.
- Job `purge_member_notifications` xóa thông báo quá 90 ngày (mục 7).

### 13.4 Migration và vận hành

- Migration `0cbf30ad5193` (nối sau `9738bbfe2eb7`): 4 bảng phòng chơi (gồm bảng trận) và `member_notification`. Không backfill trong migration. T-018 không có migration.
- Không biến môi trường hay gói mới.
- **Migration của nhóm `fix/ui-ux` (11/11, trên `dev`, nối sau `d2886c61ed25`):** `b34da28b29f8` (thêm `customer.birth_date date NULL`, check `birth_date IS NULL OR birth_date >= '1900-01-01'`) → `8eb2eb8e8727` (thêm `speed_record.wins`, `losses` và check) → `a3d9cdb7c461` (**bỏ lại** hai cột và check đó). Hai migration `8eb2eb8e8727` và `a3d9cdb7c461` bù nhau nên **schema cuối không đổi**; khi lên production cả hai **chạy liên tiếp**. Downgrade của `a3d9cdb7c461` dựng lại hai cột và check, **không khôi phục dữ liệu** của hai cột đã bỏ. Head tiếp theo trên dev: `f1c4b7e2a9d3`.
- **Worker production phải chạy bản mới** để có hai job `play_rooms_tick` và `purge_member_notifications`. Thiếu job thì phòng chỉ tạo qua sự kiện outbox, không đóng đúng giờ và không backfill.

### 13.5 Lịch sử chơi (T-029, đã vào `dev`)

> Đối chiếu với code backend `be/T-029-lich-su-choi` @ `5a0f584` (nay đã vào `dev`). Giao diện chưa kiểm. Không migration, không quyền mới, không cấu hình mới: chỉ đọc dữ liệu phòng chơi T-017.

**`GET /member-area/play-history?month=YYYY-MM`** hoặc **`?from=YYYY-MM-DD&to=YYYY-MM-DD`** (điều kiện chung của mục 13). `month` bỏ trống = tháng này theo giờ VN.

> **Khoảng ngày** (đã vào `dev`, PR ngoài nhóm `fix/ui-ux`, commit `6fa1587`): gửi cả `from` và `to` (gồm cả hai đầu, giờ VN) thì **bỏ qua `month`**. Thiếu một đầu → 422 `E-001` "Vui lòng chọn cả Từ ngày và Đến ngày."; `from` sau `to` → "Từ ngày phải trước hoặc bằng Đến ngày."; quá dài (`to − from ≥ 366` ngày) → "Khoảng ngày tối đa 1 năm.". Nói rõ: được phép khi `to − from ≤ 365` ngày, tức **tối đa 366 ngày lịch gồm cả hai đầu**. Khoảng bắt đầu ở tương lai → 200 rỗng. Phản hồi có thêm `start` và `end` (ngày đầu, ngày cuối khoảng đang xem, gồm cả ngày cuối); `month` là tháng của ngày đầu. **Ô tìm sân của giao diện lọc ngay trên máy** theo tên sân, loại sân và ngày trong các buổi đã tải; API **không** có tham số tìm.

```json
{ "month": "2026-11", "start": "2026-11-01", "end": "2026-11-30",
  "summary": { "sessions": 3, "matches": 9, "wins": 5 },
  "items": [ { "room_id": 12, "date": "2026-11-01", "resource_name": "Sân 2",
               "resource_type_name": "Sân thảm", "start_at": "…", "end_at": "…",
               "matches": 4, "wins": 2, "losses": 2 } ] }
```

- `items` mới nhất trước. `date` là ngày chơi giờ VN. `start_at` / `end_at` có múi giờ; giao diện tự định dạng khung giờ.
- **Buổi chơi** = phòng có ít nhất một trận `finished` mà mình có tên trong đội A hoặc B (theo hồ sơ). Tính cả khi mình đã rời phòng hoặc bị mời ra. Chỉ tính trận `finished`: trận `abandoned`, `drawn`, `playing` không tính.
- **Tháng** theo `play_room.start_at` đổi sang giờ VN (28/02 17:30 UTC thuộc tháng 3).
- 2 vs 2: cả hai người đội thắng đều được tính 1 trận thắng. Số trận / thắng / thua của mỗi dòng khớp tab Lịch sử trận đấu và Xếp hạng của phòng đó, phần của chính mình.
- Sân và giờ lấy từ chính phòng chơi (`resource_name`, `resource_type_name`, `start_at`, `end_at`), không gọi booking engine.
- Header: `ETag` và `Cache-Control: no-cache, private`. Gửi `If-None-Match` trùng → 304.
- Lỗi: sai định dạng (`2026-1`, `abc`) → 422 (validation); tháng không tồn tại (`2026-13`, `2026-00`) → 422 `E-001` "Tháng không hợp lệ (YYYY-MM).". **Tháng tương lai → 200 rỗng** (`summary` toàn 0, `items = []`).
- **Buổi đã hủy (T-051, T-052):** phòng có trận `finished` vẫn nằm trong lịch sử và thống kê tháng, mở được ở chế độ chỉ đọc (mục 5.2).
- Dòng trong lịch sử mở `/hoi-vien/phong/{room_id}`. Phòng đã ẩn theo quy tắc Host của T-017 thì `GET /rooms/{id}` trả 404 (giao diện báo "Phòng này không còn xem được"); dòng vẫn nằm trong lịch sử.

### 13.6 Bảng xếp hạng tốc độ và kỷ lục (T-030 giai đoạn A, đã vào `dev`; quy tắc xếp hạng đổi ở T-053)

> Đối chiếu với code backend `be/T-030-xep-hang-toc-do` @ `092d548` (nay đã vào `dev`), module mới `app/modules/records/`. Giao diện chưa kiểm. Giai đoạn A **chưa có endpoint ghi số đo**: bảng chỉ có dữ liệu thử (mục dưới). Từ T-047, Admin nhập tay và hội viên gửi chờ duyệt: mục 13.7.

**`GET /member-area/speed-ranking?period=week|month|year&date=YYYY-MM-DD`** (điều kiện chung của mục 13). Mặc định `period=month`, `date` = hôm nay giờ VN (ngày bất kỳ trong kỳ). `period` hoặc `date` sai → 422. `Cache-Control: no-store`.

```json
{ "period": "month", "start": "2026-11-01", "end": "2026-11-30", "total_members": 14, "total_records": 37,
  "top": [ { "rank": 1, "display_name": "Minh", "avatar_url": "…", "speed_kmh": 312,
             "measured_at": "…", "resource_name": "Sân 2", "is_me": false, "video": null,
             "nickname": "Minh", "tier": "Khá", "racket": "Yonex 99",
             "play_stats": { "matches": 10, "wins": 7, "losses": 3 } } ],
  "me": { "rank": 11, "display_name": "Minh", "avatar_url": "…", "speed_kmh": 268,
          "measured_at": "…", "resource_name": "Sân 1", "gap_to_top10": 9, "video": null,
          "nickname": "Minh", "tier": "Khá", "racket": null, "play_stats": null },
  "bar_floor_kmh": 200 }
```

- `nickname`, `tier`, `racket`, `play_stats` (cho cột thông tin cạnh video; `top[]`, `me` và cả `GET /tv/ranking`): như thẻ Video & kỷ lục (mục 13.8). Người ẩn danh: cả bốn `null`; chính mình thì thấy. Nạp gộp một lần cho cả bảng, số câu SQL không tăng theo số dòng.
- Kỳ theo giờ VN: tuần T2 → CN, tháng dương lịch, năm dương lịch. `start` và `end` là ngày, `end` tính cả ngày đó.
- `top` tối đa 10 dòng. `me = null` khi mình chưa có số đo trong kỳ. `gap_to_top10` = km/h hạng 10 − km/h của mình; `null` khi đã trong top 10. `bar_floor_kmh` = 200, mốc đầu thanh tốc độ cho giao diện.
- **Xếp hạng theo từng cú đập (T-053, đã vào `dev`; thay quy tắc "mỗi hội viên một số đo cao nhất" của T-030):** mỗi **cú đập** (số đo `approved` trong kỳ) là một dòng. Thứ tự: km/h giảm dần, bằng nhau thì cú đo sớm hơn xếp trên, rồi tới `id`. Mỗi cú một hạng, không đồng hạng: hạng là 1..n liên tục, và **một người có thể chiếm nhiều bậc** (kể cả cả top 3). `total_records` = số cú trong kỳ (mẫu của "#n / m"); `total_members` giữ nghĩa là số hội viên có số đo trong kỳ, sau khi loại người không đủ điều kiện.
- **Loại khỏi bảng** (và khỏi `total_members`): hội viên **Ngừng**, hoặc không còn tài khoản liên kết đã xác minh (cùng điều kiện như phòng chơi).
- **Riêng tư:** hội viên tắt "Hiện trên video & kỷ lục" (`show_on_records = false`) hiện là `display_name = "Hội viên ẩn danh"`, `avatar_url = null`, nhưng vẫn được xếp hạng. Mình luôn thấy tên mình (`is_me = true`). Không trả `customer_id` hay mã hội viên của ai. Công tắc này cũng quyết định tên trên màn hình TV tại sân (mục 13.8).
- **Thay đổi trường (T-053, đã vào `dev`; chỉ thêm, không phá vỡ):** `SpeedRanking.total_records`; `SpeedRankingRow.resource_name` (sân của đúng cú đó; `measured_at` và `video` cũng theo đúng cú đó); `SpeedMe.display_name` và `avatar_url` (biệt danh trước, cùng tên với bục và danh sách). `me.rank` là hạng **cú tốt nhất** của mình trong kỳ; `gap_to_top10` = km/h hạng 10 trừ km/h cú tốt nhất của mình, `null` khi cú đó đã trong top 10. Vẫn chỉ `approved` và hội viên Hoạt động có liên kết. Ẩn danh: mỗi bậc của người đó đều là "Hội viên ẩn danh", không có id. `GET /member-area/overview`: `ranking.total_records` mới; `top3` và `me` theo quy tắc mới. Không migration. Đối chiếu `be/T-053-ranking-per-record` @ `331e131` (cục bộ); BACKEND ghi 1 test QA đỏ đúng dự kiến (`test_qa_T-030::test_ac2_order_best_per_member_…` còn kiểm quy tắc cũ, QA phải sửa) và chưa chạy cả bộ test.
- **Video của dòng xếp hạng (T-049, đã vào `dev`):** mỗi dòng của `top` có thêm `measured_at` (lúc đo của số đo xếp hạng) và `video`; `me` có thêm `video`. `video` là khối như mục 13.7, của **đúng cú đập ở dòng đó** (từ T-053 mỗi dòng là một cú; `me` là cú tốt nhất của mình), chỉ bản `approved`. Cú đó không có video thì `video = null`, **kể cả khi cú khác của người đó có video**. Giao diện chỉ cho bấm xem khi `video` khác `null`. Chỉ thêm trường, không phá vỡ: `display_name` vẫn là biệt danh trước (khác `record-breaks`, mục 13.8). Người ẩn danh vẫn có `video` phát được, tên "Hội viên ẩn danh", `avatar_url = null`; dòng xếp hạng không có id hay định danh nào. Đổi kỳ dùng tham số `period` và `date` sẵn có. `GET /member-area/overview` trả `ranking.top3` cùng kiểu nên cũng có hai trường mới (giao diện Tổng quan không cần đổi). Đối chiếu code `be/T-049-ranking-video` @ `1960e8a` (cục bộ, tạo từ nhánh T-048); không migration, không cấu hình mới. BACKEND chưa chạy cả bộ test cục bộ, chờ CI.
- Nợ kỹ thuật đã được ARCHITECT chấp nhận cho đợt này: `avatar_url` của người hiện tên là `/api/v1/member-area/avatars/{customer_id}?v=…`, giống phòng chơi (lộ id nội bộ trong đường dẫn ảnh).

**`GET /member-area/me`:** `record_kmh` nay là kỷ lục mọi thời gian của hội viên, `null` khi chưa có số đo (trước đó luôn `null`, xem mục 12.6). Giao diện hiện lại chip "Kỷ lục n km/h".

**Bảng `speed_record`** (migration `ee7aaa89b694`, nối sau `0cbf30ad5193`, có downgrade):

| Cột | Ghi chú |
|---|---|
| `id`, `created_at` | |
| `customer_id` | NOT NULL, không khóa ngoại sang module khác |
| `speed_kmh` | số nguyên, ràng buộc 50 đến 500 |
| `measured_at`, `court_code`, `device_id` | thời điểm đo, sân, thiết bị |
| `source_ref` | **unique**, chống ghi trùng cùng một số đo |
| `video_url` | |

Index `(measured_at)` và `(customer_id, speed_kmh DESC)`. Module khác chỉ gọi `records.api.record_kmh(session, customer_id)`; tên, ảnh, trạng thái và `show_on_records` lấy qua `members.api.room_people`.

**Chuỗi migration trên `dev`:** `0cbf30ad5193` → `9f73fd765c58` (T-023) → `ee7aaa89b694` (T-030) → `6bf6fab236b8` (T-031) → `73296951e195` (T-035). RELEASE đã nối `ee7aaa89b694` sau `9f73fd765c58`, chỉ còn một head.

**Dữ liệu thử (chỉ dev / local).** Chạy trong `backend/` (trên dev: trong container backend, khi người dùng cho phép):

```powershell
python -m app.modules.records.seed_demo          # mỗi hội viên Hoạt động có liên kết được 6 số đo ngẫu nhiên trong 400 ngày gần đây
python -m app.modules.records.seed_demo --clear  # xóa số đo thử
```

Số đo thử có `source_ref = "demo:…"` và `device_id = "demo"`, nên chạy lại không tạo trùng. Lệnh **từ chối chạy khi `ENV=production`** (thoát với mã 2). Biến cấu hình tên là `ENV` (`development`, `staging`, `production`), không phải `APP_ENV`.

### 13.7 Video kỷ lục (T-046) và số đo nhập tay, chờ duyệt (T-047)

> **T-046 và T-047 đã vào `dev`.** T-047 đối chiếu với code backend `be/T-047-so-do-thu-cong` @ `2089407`; BACKEND ghi trong handoff là **chưa chạy test hay migration cục bộ** (để CI chạy), chưa có xác nhận riêng của tôi. Migration `5b7e2c9d41a3` đã được nối với nhánh phân quyền bằng migration gộp `d5cf1587486a`. Giao diện chưa kiểm.

#### Trạng thái và quy tắc tính

Mỗi số đo trong `speed_record` có thêm hai trường (T-047):

| Trường | Giá trị | Ý nghĩa |
|---|---|---|
| `source` | `device` · `admin` · `member` | Máy đo · Admin nhập · Hội viên gửi |
| `status` | `approved` · `pending` · `rejected` | Tính hạng · chờ duyệt · bị từ chối (bắt buộc có lý do) |

**Chỉ số đo `approved`** được tính vào Bảng xếp hạng (mục 13.6), `record_kmh` của `/member-area/me`, `month_best`, "Kỷ lục mới" và Video & kỷ lục. Bản `pending` và `rejected` không vào đâu cả. Số đo cũ (từ máy đo hoặc dữ liệu thử) khi chạy migration là `device` + `approved`, nên kết quả cũ không đổi.

#### Link video (T-046)

Chỉ `https://`, không có khoảng trắng, tối đa 500 ký tự. Sai → 422 `E-REC-1` "Chỉ nhận link YouTube hoặc file .mp4 / .webm (https).". **Hệ thống không tải file lên**, chỉ lưu link (đã cắt khoảng trắng hai đầu).

- **YouTube:** `youtube.com/watch?v={id}`, `youtu.be/{id}`, `youtube.com/shorts/{id}` (cả `www.` và `m.`); `id` 11 ký tự. Playlist, kênh, link không có id hợp lệ → lỗi.
- **File:** đường dẫn đuôi `.mp4` hoặc `.webm` (không phân biệt hoa thường), host bất kỳ.

Khối `video` trả cho giao diện: `{kind: "youtube" | "file", url, embed_url, thumbnail_url}` hoặc `null`. Với `youtube`: `embed_url = https://www.youtube-nocookie.com/embed/{id}`, `thumbnail_url = https://i.ytimg.com/vi/{id}/hqdefault.jpg` (hiện ảnh bìa trước, bấm mới nạp khung nhúng). Với `file`: hai trường này là `null`, giao diện phát bằng thẻ `<video>`.

#### API Admin – `/api/v1/admin/speed-records`

Quyền `RECORDS_VIDEO_MANAGE` (**chỉ Admin**; Nhân viên → 403). Lệnh ghi cần `Origin` và `Idempotency-Key`. Admin thấy tên thật, không áp ẩn danh.

| Method | Path | Ghi chú |
|---|---|---|
| GET | `?has_video=true\|false&status=&source=&page=` | Mới nhất trước, 20 dòng/trang: `{items, page, size, total, pending_count}`. `pending_count` (T-047) cho tab "Chờ duyệt (n)", **không** theo bộ lọc |
| POST | `/` → 201 | **(T-047)** Admin nhập: `{member_code, speed_kmh, measured_at, resource_code?, video_url?}`. Lưu `source = admin`, `status = approved` ngay. Audit `record.create_manual` |
| PATCH | `/{id}` | **(T-047)** `{version, speed_kmh?, measured_at?, resource_code?, video_url?}`. **Chỉ ô có gửi** mới đổi; `resource_code: null` bỏ sân, `video_url: null` gỡ video. Không đổi gì → trả nguyên trạng, không tăng `version`. Audit `record.update` (trước → sau) |
| DELETE | `/{id}` → 204 | **(T-047)** Xóa thật. Audit `record.delete` giữ giá trị cũ |
| POST | `/{id}/approve` | **(T-047)** → `approved` và gửi thông báo cho hội viên. Audit `record.approve` |
| POST | `/{id}/reject` `{reason}` | **(T-047)** → `rejected` và gửi thông báo kèm lý do. Lý do bắt buộc, cắt khoảng trắng thừa, tối đa 200 ký tự (`E-REC-8`). Audit `record.reject` |
| PUT | `/{id}/video` `{url}` | (T-046) Gắn hoặc sửa link. Cùng link → không ghi nhật ký. Không có số đo → 404 |
| DELETE | `/{id}/video` | (T-046) Gỡ link. Chưa có video → trả nguyên trạng, không ghi nhật ký |

- Mỗi dòng: `{id, speed_kmh, measured_at, member_code, member_name, resource_code, resource_name, video, source, status, reject_reason, editable, submitted_at, version}` (T-047 thêm `resource_code`, `source`, `status`, `reject_reason`, `editable`, `submitted_at`, `version`). `editable = false` với số đo `device`.
- `member_code` và `resource_code` không phân biệt hoa thường. Admin chỉ nhập bằng `member_code`, không nhận `customer_id`.
- `measured_at` phải có múi giờ; km/h từ 50 đến 500; sai → 422 do kiểm dữ liệu.
- `version` tăng 1 mỗi lần đổi (kể cả gắn hoặc gỡ video). PATCH gửi kèm `version`; lệch → 409 `E-REC-3`.

#### API hội viên – `/api/v1/member-area` (điều kiện chung của mục 13)

| Method | Path | Ghi chú |
|---|---|---|
| GET | `/record-videos?period=week\|month\|year\|all&date=` | (T-046) Cho trang Video & kỷ lục. Mặc định `month`, hôm nay. `{period, start, end, items}` (`start`, `end` là `null` khi `all`). Chỉ số đo **có video** của hội viên đủ điều kiện như Bảng xếp hạng; mới nhất trước, tối đa 60. Mỗi item: `{speed_kmh, measured_at, display_name, avatar_url, resource_name, is_me, video}`. Người tắt "Hiện trên video & kỷ lục" hiện là "Hội viên ẩn danh", `avatar_url = null`; mình luôn thấy tên mình. `no-store` |
| GET | `/overview` | (T-046) `recent_records[]` thêm `video` (`null` nếu không có). Video vẫn phát khi người đó ẩn danh |
| POST | `/speed-records` → 201 | **(T-047)** Hội viên "Gửi cú đập": `{speed_kmh, measured_at, resource_code?, video_url?}`. Luôn là số đo **của chính mình** (trường lạ như `customer_id` bị bỏ qua). Lưu `pending`. Audit `record.submit` (người làm: Hội viên) |
| GET | `/speed-records/mine` | **(T-047)** `{items, resources, daily_limit}`. `items`: tối đa 50 bản mình đã gửi, mới gửi trước; mỗi bản có `id, speed_kmh, measured_at, resource_code, resource_name, status, reject_reason, video, submitted_at, can_withdraw`. `resources`: `[{code, name}]` các sân đang hoạt động. `daily_limit = 5` |
| DELETE | `/speed-records/{id}` → 204 | **(T-047)** Rút lại bản **chờ duyệt** của mình. Audit `record.delete`. Không có hoặc của người khác → 404 (không lộ) |

Giới hạn gửi: tối đa **5 lượt hợp lệ mỗi 24 giờ** (cửa sổ 24 giờ, giống "Xin vào" phòng); quá → 429 `E-SEC-5`. Lượt bị từ chối vì dữ liệu sai (lỗi 4xx khi gửi) **không** tính.

#### Mã lỗi `E-REC-*`

| Mã | HTTP | Khi nào |
|---|---|---|
| `E-REC-1` | 422 | Link video sai (T-046) |
| `E-REC-2` | 403 | Sửa hoặc xóa số đo từ máy đo (gắn video vẫn được) |
| `E-REC-3` | 409 | `version` lệch: "Số đo vừa được sửa ở nơi khác…" |
| `E-REC-4` | 409 | Duyệt, từ chối hoặc rút lại bản không còn ở trạng thái chờ duyệt |
| `E-REC-5` | 422 | `measured_at` ở tương lai (cho lệch 1 phút) hoặc quá 365 ngày trước. Khi sửa, chỉ kiểm nếu đổi thời điểm |
| `E-REC-6` | 422 | Mã sân không có hoặc sân đang ngừng. Khi sửa mà giữ nguyên sân cũ thì không kiểm |
| `E-REC-7` | 422 / 403 | Admin nhập: Mã HV không có hoặc hội viên không Hoạt động (422). Hội viên đang Ngừng tự gửi (403) |
| `E-REC-8` | 422 | Lý do từ chối trống hoặc dài quá 200 ký tự |
| `E-SEC-5` | 429 | Hội viên gửi quá 5 lượt hợp lệ / 24 giờ |
| `E-NOT-FOUND` | 404 | Không có số đo, hoặc rút lại bản của người khác |

#### Thông báo, nhật ký, migration

- **Thông báo** (mục 13.3), gửi sau commit, có link `/hoi-vien/video-ky-luc`: `record.approved` "Cú đập {kmh} km/h của bạn đã được duyệt." · `record.rejected` "Cú đập {kmh} km/h của bạn bị từ chối: {lý do}".
- **Lịch sử thao tác**, nhóm **"Kỷ lục"**: "Gắn video kỷ lục", "Gỡ video kỷ lục" (T-046); "Nhập số đo", "Sửa số đo", "Xóa số đo", "Hội viên gửi số đo", "Duyệt số đo", "Từ chối số đo" (T-047). Action `record.delete` dùng cho cả Admin xóa và hội viên rút lại bản chờ duyệt. Không có SĐT.
- **Migration `5b7e2c9d41a3`** (nối sau `73296951e195`, **production phải chạy**; trên `dev` được gộp head bằng `d5cf1587486a`): thêm vào `speed_record` các cột `source` (mặc định `device`), `status` (mặc định `approved`), `submitted_by`, `reviewed_by`, `reviewed_at`, `reject_reason` (tối đa 200), `updated_at`, `version`; ràng buộc "rejected thì phải có lý do"; index `(status, measured_at)`. Bản ghi cũ: `device` + `approved`, `updated_at = created_at`. Downgrade **xóa các bản không `approved`** rồi bỏ cột. Không biến môi trường mới.
- T-046 không có migration (cột `video_url` có từ T-030), thêm quyền `RECORDS_VIDEO_MANAGE`. Nếu sau này thêm `Content-Security-Policy`: `frame-src` cần `https://www.youtube-nocookie.com`, `img-src` cần `https://i.ytimg.com`, `media-src` cần host của file video.

### 13.8 Dòng thời gian phá kỷ lục và ngày dán video (T-048, đã vào `dev`)

> Đối chiếu với code backend `be/T-048-video-timeline` @ `2a35245` (cục bộ, tạo từ `dev` `01feeb7`). BACKEND đã chạy trên DB thật: ruff, `alembic check` (một head `a4c91e7d2f58`), migration up / down / up, và 55 test của nhóm T-048. **Chưa chạy xong cả bộ test** (dừng ở khoảng 12%); phần còn lại chờ CI. Giao diện chưa kiểm. Không biến cấu hình mới.

**`GET /member-area/record-breaks?period=week|month|year|all&date=`** (điều kiện chung của mục 13). Mặc định `period=all`. Kỳ là kỳ chứa `date` (mặc định hôm nay) theo giờ VN: tuần T2 → CN, tháng và năm dương lịch. `period` hoặc `date` sai (ngoài 2000–2100) → 422. `Cache-Control: no-store`.

```json
{ "period": "all", "start": null, "end": null,
  "items": [ { "id": 41, "speed_kmh": 312, "delta_kmh": 6, "previous_kmh": 306,
               "is_current": true, "is_baseline": false, "held_days": 3,
               "measured_at": "…", "label_date": "2026-11-04",
               "display_name": "Phạm Quang Minh", "nickname": "Minh", "tier": "…",
               "avatar_url": "…", "racket": "…", "resource_name": "Sân 2",
               "is_me": false, "play_stats": { "matches": 40, "wins": 25, "losses": 15 },
               "video": { "kind": "youtube", "url": "…", "embed_url": "…", "thumbnail_url": "…" } } ] }
```

- `items` mới nhất trước, **không phân trang** (km/h là số nguyên 50 đến 500 và chuỗi tăng ngặt nên tối đa 451 dòng). `start` và `end` là `null` khi `all`.
- **Chuỗi:** dùng chung `club_record_breaks` của "Kỷ lục mới" (T-036): chỉ số đo `approved` và hội viên đủ điều kiện như Bảng xếp hạng. Số đo `pending` / `rejected` không vào chuỗi.
- **Mỗi kỳ là một chuỗi riêng** (nhánh `feat/tv-ranking`, chưa vào `dev`): tuần / tháng / năm chỉ tính số đo trong kỳ, đầu kỳ tính lại. Ví dụ tháng 1 có 300, 299, 400 rồi tháng 2 có 250, 200, 150, 260 (theo thời gian): tháng 2 trả 250 (mốc đầu) và 260; cả năm trả 300 (mốc đầu) và 400. `all` là chuỗi của toàn bộ số đo, như trước.
- `delta_kmh`, `previous_kmh`: hơn kỷ lục ngay trước **trong kỳ** bao nhiêu km/h, và kỷ lục đó; cả hai `null` ở mốc đầu.
- **Mốc đầu** (`is_baseline = true`): số đo đầu tiên của chuỗi, ở mọi kỳ đều có.
- `is_current = true` cho đúng một dòng của chuỗi đang xem (người đang giữ kỷ lục của kỳ; kỳ đã qua là người giữ tới hết kỳ).
- `held_days`: số ngày theo ngày giờ VN, lần sau trừ lần này; đang giữ thì hôm nay trừ lần này, kỳ đã qua thì **ngày cuối kỳ** trừ lần này. Không âm (số đo được lệch tương lai tới 1 phút). `0` = dưới 1 ngày.
- **`label_date`:** ngày giờ VN của `video_set_at` (lần **dán link** mới nhất, không phải ngày đo). Chưa có video thì lấy ngày đo. Giao diện ghi "Kỷ lục ngày dd/mm" cho lần cũ.
- `racket` là vợt **hiện tại** trong hồ sơ, không phải vợt lúc đo.
- **`play_stats` (thẻ kỷ lục có thắng/thua; đã vào `dev`, PR ngoài nhóm `fix/ui-ux`):** `{matches, wins, losses}` = **tổng mọi thời gian** các trận `finished` mà người đó ở đội A hoặc B, cùng cách đếm Lịch sử chơi (mục 13.5; 2 vs 2 cả hai người đội thắng đều được tính; gồm cả phòng đã rời hoặc buổi bị hủy sau đó). `losses = matches − wins`. **`null`** khi người đó đang ẩn danh (cùng quy tắc tên và ảnh) hoặc chưa có trận nào đã lưu. Đây là số **tính lúc đọc**, **không** phải thành tích của buổi phá kỷ lục và không gắn với sân hay buổi của lần đo (đúng ý người dùng ở PR #88: thẻ hiện số thắng / tổng trận; nhãn trên giao diện ghi "trong Lịch sử chơi").
- **Đã bỏ nhập tay:** bản đầu (`b8e2066`) cho hội viên nhập số trận thắng/thua khi gửi và sửa số đo (`wins`, `losses`, mã `E-REC-9`) rồi thêm cột `speed_record.wins/losses`; bản sau (PR #70, `53841d3`) **gỡ hết** và dùng tổng ở trên. Không còn trường `wins`/`losses` trong body số đo, không còn `E-REC-9`; `play_stats` cũng không còn `start_at`/`end_at`.
- `video`: khối như mục 13.7; `null` khi chưa có video (giao diện ghi "Chưa có video"; dòng vẫn có mặt để chuỗi không đứt). Video vẫn phát khi người đó ẩn danh.

**`GET /member-area/record-breaks/{record_id}`** → `{period, item}` cho cột thông tin của màn "Kỷ lục mới": dòng của đúng cú đó ở **kỳ rộng nhất mà nó phá** (`all`, rồi `year`, `month`, `week` chứa ngày đo); `item` cùng kiểu với `items` ở trên, số liệu tính trong kỳ `period`. Cú không phá kỷ lục kỳ nào, chưa duyệt, hoặc không có → 404. `no-store`.

**Tên: khác các API hội viên khác.** Theo quyết định của người dùng ngày 06/11, chỉ API này:

| Người | `display_name` | `nickname`, `tier`, `avatar_url`, `racket` |
|---|---|---|
| Chính mình (`is_me`), hoặc người đang bật "Hiện trên video & kỷ lục" (mặc định bật) | **Họ tên thật** | giá trị thật (`nickname` là `null` nếu chưa đặt) |
| Người khác đang ẩn | "Hội viên ẩn danh" | `null` |

Tổng quan, Bảng xếp hạng (mục 13.6) và `GET /record-videos` vẫn trả `display_name` là **biệt danh, không có thì họ tên**; có test kiểm cả ba. Vì vậy giao diện không cần so `display_name` với `nickname` ở màn này. Không trả `customer_id` hay mã hội viên. `GET /record-videos` (mục 13.7) giữ nguyên, không bị xóa.

**Ngày dán link (`speed_record.video_set_at`).** Mọi đường ghi `video_url` đi qua một hàm chung `SpeedRecord.set_video(url, at)`: gắn hoặc gỡ video (Admin), Admin nhập số đo có video, sửa số đo khi link đổi, hội viên gửi cú đập có video, và seed. Quy tắc:

- Dán lại **đúng link cũ** (kể cả có khoảng trắng thừa) → không đổi ngày. Sửa sang link khác → lấy lần mới nhất. Gỡ link → xóa ngày.
- **Duyệt** số đo (T-047) không đổi ngày dán.
- Ràng buộc DB: `(video_url IS NULL) = (video_set_at IS NULL)`. Code hoặc test chèn `video_url` trực tiếp mà thiếu ngày sẽ lỗi; phải gọi `set_video`.
- Seed dữ liệu thử: link được "dán" 1 ngày sau lần đo để thấy nhãn đi theo ngày dán.

**Migration `a4c91e7d2f58`** (nối sau `d5cf1587486a`, **production phải chạy**): thêm `speed_record.video_set_at timestamptz NULL`. Dòng cũ có `video_url` được điền bằng thời điểm audit `record.video_set` mới nhất của số đo đó, không có thì `created_at`; sau đó mới thêm check ở trên. Downgrade bỏ check và cột, giữ nguyên các dòng. RELEASE kiểm lại chỉ còn **một head** Alembic trước khi gộp (nhánh khác có thể thêm migration).

#### Màn hình TV `/tv` (nhánh `feat/tv-ranking`, chưa vào `dev`)

Các đường **không đăng nhập** cho màn hình ở sân, đều cần mã trong link: tham số `ma` (không phân biệt hoa thường). Thiếu hoặc sai → 403 `E-TV-1`, websocket bị từ chối bắt tay. Sai quá 20 lần trong 10 phút từ một IP → 429 `E-TV-1`; **mã đúng thì IP đó vẫn dùng bình thường** (TV và khách chung Wi-Fi của sân). Vì vậy lớp bảo vệ là **độ dài của mã** (31^8, khoảng 8,5×10^11 khả năng), không phải việc chặn theo IP: người đoán vẫn thử tiếp được, chỉ là đoán trúng trong thực tế không khả thi.

Mã gồm 8 ký tự, suy ra từ `SECRET_KEY` và `TV_LINK_VERSION` (mặc định 1), không lưu DB. Tăng `TV_LINK_VERSION` rồi khởi động lại API thì link cũ hết dùng. Admin lấy link ở `GET /admin/speed-records/tv-link` → `{path: "/tv?ma=…"}` (quyền `RECORDS_VIDEO_MANAGE`, `no-store`); không API nào khác trả mã, log che tham số `ma`.

Người xem luôn là khách lạ: ẩn danh như bảng trên, `is_me` luôn `false` kể cả khi trình duyệt có cookie hội viên. Không trả SĐT, mã hội viên hay `customer_id`.

| Đường | Ghi chú |
|---|---|
| `GET /tv/ranking?period=week\|month\|year&date=` | Cùng dữ liệu `GET /member-area/speed-ranking` (mục 13.6) như một khách lạ nhìn: `me` luôn `null`, `is_me` `false`, `avatar_url` gọi theo id số đo. Mặc định tháng hiện tại. `no-store`; 60 lượt/phút/IP → 429 `E-SEC-5` |
| `GET /tv/record-breaks/{id}` | Như `GET /member-area/record-breaks/{id}` (người xem là khách lạ), **chỉ với cú đo trong 24 giờ gần đây**; cũ hơn → 404. `no-store`; 60 lượt/phút/IP |
| `GET /tv/records/{id}/avatar?v={etag}` | Ảnh đại diện theo **id số đo** (link ảnh của khu hội viên mang `customer_id` nên không dùng ở đây); `avatar_url` trong bảng, dòng kỷ lục và tin trực tiếp đã kèm `ma`. Chỉ số đo **lên được TV**: nằm trong top 10 của tuần hoặc tháng (nên cả năm) chứa ngày đo, hoặc đo trong 24 giờ gần đây. Số đo khác, người đang ẩn danh, chưa có ảnh, id sai → cùng một 404. `Cache-Control: private, max-age=3600`; 120 lượt/phút/IP |
| Websocket `/tv/records/live` | Cùng tin `record.new` / `record.video` như `/member-area/records/live`, vẫn kiểm Origin, không đọc cookie. Mỗi tiến trình API nhận tối đa `TV_LIVE_MAX_CONNECTIONS` (mặc định 20) kết nối cùng lúc, trong đó mỗi IP tối đa `TV_LIVE_MAX_PER_IP` (mặc định 5); quá trần thì từ chối bắt tay (trình duyệt thấy mã 1006). Client gửi bất cứ tin gì → đóng, mã 1008 |

Đã bỏ `GET /tv/records` (danh sách video chiếu lặp và bảng màn chờ). Trang TV bản cũ còn mở lúc lên bản sẽ nhận 404 (không phải `E-TV-1`) nên giữ nội dung đang có cho tới khi tự tải lại lúc 04:00.

### 13.9 Theo dõi sân: Admin xem mọi phòng chơi theo ngày (T-069, chưa vào `dev`)

> Đối chiếu với code backend `be/T-069-court-monitor` @ `cf0da86` (cục bộ, tạo từ `dev` `951d0e6`). Không migration, không cấu hình mới. BACKEND chạy 5 test mới (`tests/test_play_room_monitor.py`) cùng các test phòng chơi, phân quyền, menu liên quan (416 + 226 passed, không test QA nào đỏ); chưa chạy cả bộ test. Giao diện (`fe/T-069-theo-doi-san`) chưa kiểm. Spec: `board/tasks/T-069-theo-doi-san.md`.

**Khác phần còn lại của mục 13:** đây là API **khu quản trị**, tiền tố `/api/v1/play-rooms/admin` (không phải `/member-area`), cho người có quyền `play_rooms.monitor` (mục 3) chứ không cần là hội viên. Mục này chỉ đọc; lệnh ghi ở mục 13.10. Không có quyền → 403 `E-AUTH-2`; chưa đăng nhập → 401. Trang: `/admin/theo-doi-san` (mục menu "Theo dõi sân", khóa `theoDoiSan`, `noindex`).

**Quyền riêng tư (khác các API hội viên).** Người xem thấy **tên thật + biệt danh + mã HV** của mọi người trong phòng, **kể cả hội viên đã tắt "Hiện trên video & kỷ lục"** (ẩn danh T-030 không áp cho màn này). **Không có SĐT.** Ẩn danh giữa các hội viên với nhau và quy tắc T-054 ở màn hội viên **không đổi**. Người không còn hồ sơ: dùng tên chụp lúc bốc trận.

#### `GET /api/v1/play-rooms/admin/day?date=YYYY-MM-DD`

`date` mặc định hôm nay theo giờ VN. Sai định dạng hoặc ngoài ±1 năm (366 ngày) → 422 `E-001`. Trả `MonitorDay {date, courts[]}`:

- `courts`: theo thứ tự sân. Mỗi phần tử `{resource_code, resource_name, is_active, rooms[], bookings_without_room[]}`; `rooms` rỗng nghĩa là "Không có phòng" (giao diện vẫn hiện hàng).
- `bookings_without_room` (KV-15): lượt đặt online chưa có phòng vì người đặt chưa là hội viên, `{booking_code, start_at, end_at, customer_name}`, theo giờ. Chỉ booking chưa hủy, chưa kết thúc; không có vé sự kiện, không SĐT. Mở phòng: mục 13.10. Người đặt đã là hội viên thì không liệt kê, job tạo phòng trong khoảng một phút.
- **Sân ngừng hoạt động** chỉ có trong danh sách khi có phòng trong ngày. **Sân đã xóa** mà còn phòng thì hiện với tên chụp trên phòng, `is_active = false`.
- `rooms` theo giờ bắt đầu. `MonitorRoom`:

| Trường | Ý nghĩa |
|---|---|
| `room_id`, `booking_code`, `start_at`, `end_at` | Phòng và khung giờ |
| `status` | `upcoming` Sắp tới · `playing` Đang chơi (đã tới giờ, chưa đóng) · `ended` Đã kết thúc (đã đóng hoặc hết giờ cộng ân hạn) · `cancelled` Booking đã hủy (**ưu tiên cao nhất**) |
| `host` | `MonitorPerson` |
| `member_count`, `format`, `min_tier`, `max_tier` | Số người, thể thức, khoảng hạng |
| `matches_finished` | Số trận đã xong |
| `current_match` | Trận đang `drawn` hoặc `playing`; `score_a`, `score_b`, `winner` đều `null`. Không có trận thì `null` |
| `last_match` | Trận `finished` gần nhất, **có tỉ số**. Trận `abandoned` không hiện |

- `MonitorPerson`: `{customer_id, full_name, nickname, member_code, tier, avatar_url}`; `nickname`, `member_code`, `tier`, `avatar_url` có thể `null`.
- `MonitorMatch`: `{no, format, status (drawn | playing | finished), team_a[], team_b[], score_a, score_b, winner (a | b | null), started_at, ended_at}`.
- **Tỉ số là kết quả từng trận** do phòng ghi khi xong trận. Hệ thống không có điểm trực tiếp, nên trận đang đánh chỉ có đội, không có tỉ số.

#### `GET /api/v1/play-rooms/admin/rooms/{room_id}`

Chi tiết chỉ đọc, `MonitorRoomDetail`:

- `room`: `MonitorRoom` như trên.
- `version`, `writable` (`false`: đã đóng, hết ân hạn hoặc booking hủy, chỉ xem), `can_start_from` (bắt đầu trận được từ giờ này), `host_needs_account`, `host_without_account`: cho các thao tác ở mục 13.10.
- `members`: Host đầu tiên; mỗi người là `MonitorPerson` cộng `id` (id dòng thành viên, dùng khi thao tác), `role` (`host` | `member`), `queue_state` (`waiting` | `playing`) và `can_be_host` (hội viên Hoạt động có tài khoản). Host có `can_be_host = false` là khách đặt ở quầy: phòng đang ẩn với hội viên.
- `matches`: mọi trận, mới nhất trên cùng.
- `ranking`: `MonitorPerson` cộng `rank`, `wins`, `losses`, `played`, `win_rate` (0 đến 1, làm tròn 4 chữ số). Cùng cách tính với bảng xếp hạng phòng (`matches.standings` dùng chung); đồng hạng khi bằng cả số thắng và tỉ lệ thắng.
- **404 `E-NOT-FOUND` chỉ khi phòng không tồn tại.** Xem được phòng đã kết thúc, phòng của booking đã hủy, phòng có Host không còn đủ điều kiện (quy tắc T-054 không áp).

#### Làm mới

Cả hai endpoint có `ETag` (yếu, theo nội dung) và `Cache-Control: no-cache, private`. Gửi `If-None-Match` → 304 không thân khi không đổi, như API phòng chơi. Giao diện tự tải lại **mỗi 10 giây khi xem hôm nay**; ngày khác không tự tải lại.

#### Quyền và menu

- Quyền `play_rooms.monitor`: Admin có (Admin có mọi quyền). Nhân viên **mặc định không có**; tab Phân quyền có nhóm mới **"Theo dõi sân"** ("Theo dõi phòng chơi, người chơi, tỉ số"; ghi chú "Thấy tên thật, biệt danh, mã HV (không có SĐT); xem cả phòng đã kết thúc"). Không thuộc nhóm chỉ Admin.
- **Không cần migration dữ liệu:** quyền của Nhân viên đọc từ `role_permission`, không có dòng nghĩa là không có quyền; Admin bật thì thêm dòng như các quyền khác.
- Menu quản trị thêm khóa **`theoDoiSan`** ("Theo dõi sân"), mặc định ngay sau `donDatSan`. Admin đã lưu thứ tự menu thì mục mới được nối vào **cuối**, như các mục mới trước đây.

### 13.10 Người quản trị thêm người chơi và điều khiển phòng (mục 335, nhánh `feat/room-guests`, chưa vào `dev`)

Tiền tố `/api/v1/play-rooms/admin/rooms/{room_id}`, quyền `play_rooms.manage` **và** `play_rooms.monitor` (kết quả có tên thật, mã HV). Mọi lệnh cần `Origin`, `Idempotency-Key` và `version` (lấy từ `MonitorRoomDetail.version`), trả **`MonitorRoomDetail` mới nhất** (không SĐT). Dùng chung hàm nghiệp vụ với Host nên cùng luật, cùng mã lỗi; khác ở chỗ làm được cả khi Host chưa có tài khoản (khách đặt ở quầy).

| Lệnh | Nội dung (thêm `version`) | Lỗi riêng |
|---|---|---|
| `POST /members` | `{member_code}` | 422 `E-014` (không có mã) · 409 `E-MEM-10` (Ngừng) · `E-ROOM-2` (đủ 8) · `E-ROOM-4` (đã ở trong phòng) · `E-ROOM-13` (khoảng hạng) |
| `POST /guests` (cần thêm `member.manage`) | `{full_name, phone, gender?, tier?}` | Như trên, và 422 `E-001` / `E-002` · 409 `E-018` · 409 `E-MEM-1` |
| `POST /members/{member_id}/kick` | | 404 · 409 `E-ROOM-15` (đang là Host) · `E-ROOM-5` (đang chơi) |
| `POST /members/{member_id}/transfer-host` | | 404 · 409 `E-ROOM-16` (chưa có tài khoản đang hoạt động) · `E-ROOM-15` (đang là Host) |
| `PUT /format` | `{format}` | 409 `E-ROOM-11` |
| `POST /draw` | | 409 `E-ROOM-8` · `E-ROOM-11` |
| `PUT /lineup` | `{team_a[], team_b[]}` (id dòng thành viên) | 422 `E-ROOM-12` · 409 `E-ROOM-11` |
| `POST /start` | | 409 `E-ROOM-8` · `E-ROOM-10` · `E-ROOM-11` |
| `POST /matches/{no}/result` | `{score_a, score_b}` | 422 `E-ROOM-9` |

Lỗi chung: 401 · 403 `E-AUTH-2` · 404 `E-NOT-FOUND` · 409 `E-ROOM-1` (đã đóng, hết ân hạn hoặc booking hủy) · 409 `E-ROOM-6` (`version` cũ).

**Mở phòng cho lượt đặt online (KV-15):** `POST /api/v1/play-rooms/admin/bookings/{code}/room` (`code` = `booking_code` ở `bookings_without_room`; không thân, không `version`; cần thêm `member.manage`). Người đặt thành hội viên có tài khoản theo tên và SĐT trên booking, hoặc hồ sơ tạm cùng số được nâng trên cùng dòng và giữ Họ tên của hồ sơ (không so tên), rồi phòng được tạo với người đặt là Host; tất cả trong một transaction. Trả `MonitorRoomDetail`. Phòng đã có (khách vừa đăng ký, job hoặc người khác vừa tạo) → trả phòng đó, không đổi gì. **Host chưa có tài khoản (KV-16):** phòng đã có mà Host **là người đặt sân** (khách ở quầy, khách quen đặt online lần sau, khách từng được Host thêm nay tự đặt sân) và chưa có tài khoản thì `MonitorRoomDetail.host_needs_account = true`; gọi cùng lệnh này để Host thành hội viên có tài khoản, phòng hiện ngay với hội viên. **Host không phải người đặt sân** (khách do Host trước thêm rồi Host trước rời phòng) thì `host_without_account = true`, `host_needs_account = false`, và lệnh này trả phòng nguyên như cũ, không tạo gì: số đó do Host trước gõ, mật khẩu ban đầu là chính số đó, tạo ra là Host trước đăng nhập được. Chỉ còn cách chuyển Host. Gọi lại không đổi gì; hội viên Ngừng không được mở lại. Các khối khác của cùng khách có phòng ở lượt job kế tiếp (khoảng một phút). Lỗi: 404 `E-NOT-FOUND` (không có booking, hoặc là vé) · 409 `E-ROOM-17` (đã hủy / đã kết thúc) · 409 `E-MEM-10` (hội viên Ngừng). Nhật ký `room.admin.opened`; người đặt nhận thông báo `room.host_assigned`.

- **Vào phòng ngay**, cuối Hàng chờ. Yêu cầu / lời mời đang chờ của người đó thành `accepted`; không có thì ghi một dòng `invite` `accepted` với `invited_by` trống, để người đã rời hoặc bị mời ra vẫn mở lại được phòng (T-054).
- **Khách mới** thành hội viên có mã HV, `source = counter`, **chưa có tài khoản** (người dùng chốt 30/12, thay KV-10; màn Hội viên vẫn tạo tài khoản). Khách tự đăng ký bằng đúng số thì nhận lại hồ sơ, lịch sử, số đo; Họ tên giữ như quầy ghi. Trước đó `can_be_host = false`. SĐT của hội viên → `E-018` kèm `member_code`, `full_name` để gợi ý "Thêm người này". SĐT của hồ sơ tạm: tên khớp (bỏ dấu, hoa thường, khoảng trắng) thì nâng thành hội viên trên cùng dòng, giữ Họ tên của hồ sơ; tên khác → `E-MEM-1`. Màn Hội viên vẫn không nâng hồ sơ tạm. Hồ sơ và chỗ trong phòng cùng một transaction.
- **Chuyển Host** chỉ cho người có `can_be_host`; Host tự chuyển trong app cũng vậy (409 `E-ROOM-16`, câu lỗi không nói lý do). Chuyển xong thì phòng của khách đặt ở quầy hiện với hội viên.
- **Báo tin** `room.added`, `room.kicked`, `room.host_assigned`, câu chữ nói là sân làm. Chỉ gửi khi người nhận có tài khoản và phòng đang hiện với hội viên (KV-17), để link không ra 404. Sau commit phát tin live như lệnh của Host.
- **Nhật ký** `room.admin.member_added`, `.kicked`, `.host_transferred`, `.format_set`, `.drawn`, `.lineup_set`, `.started`, `.match_saved`: người làm là Admin / nhân viên, hiện ở Lịch sử thao tác, nhóm **Phòng chơi**. Khách mới có thêm dòng `member.create` hoặc `member.promote`; SĐT trong các dòng này đã che.
- Không migration.

**Hồ sơ tạm ra sân (nhánh `fix/camera-counter-guests`, chưa vào `dev`):** bắt đầu trận (Admin ở đây, Host ở 13.5) thì người trong đội hình còn là hồ sơ tạm (khách đặt ở quầy) thành hội viên trên cùng dòng: cùng id, có mã HV, `source = counter`, giữ Họ tên. Máy đo gửi cú đập theo id này, mà số đo chỉ ghi cho hội viên.

- **Không tạo tài khoản**: `host_needs_account` vẫn `true`, quầy vẫn bấm Tạo tài khoản cho Host; khách tự đăng ký bằng đúng số thì nhận lại hồ sơ, lịch sử, số đo.
- Cùng transaction với bắt đầu trận: lệnh bị từ chối (`E-ROOM-6` / `8` / `10`…) thì không nâng ai. Nâng không được (hết mã HV `E-MEM-4`, lỗi DB) thì **trận vẫn bắt đầu**, hồ sơ giữ nguyên, ghi log cảnh báo, trận sau thử lại.
- Khóa phòng → mọi SĐT (theo thứ tự) → mã HV → dòng hồ sơ, như đăng ký và thêm khách.
- Nhật ký `member.promote`, người làm là người bấm Bắt đầu. Hội viên (kể cả Ngừng) không đổi gì.
- Từ đó SĐT này là của hội viên: đặt quầy bằng Hồ sơ tạm cùng số nhận 409 `E-018`.

**Đọc phòng đang ẩn:** người **từng ở trong phòng** vẫn đọc được `GET /member-area/rooms/{id}` (`is_hidden = true`), `/matches`, `/ranking` khi Host **chưa có tài khoản** (để Lịch sử chơi không dẫn vào 404); Host Ngừng hoặc tài khoản bị khóa / chưa xác minh vẫn 404 với mọi người (T-017 AC2); người khác, và phòng của booking đã hủy mà chưa có trận, vẫn 404. Danh sách sân không hiện phòng này, và thao tác trên phòng vẫn 404 nên giao diện ẩn mọi nút ghi khi `is_hidden`, kèm dòng "Host chưa có tài khoản, phòng do quầy điều khiển."

**Giao diện** (`/admin/theo-doi-san`, `components/play-rooms/monitor/`): người có `play_rooms.manage` thấy thẻ "Chưa có phòng" kèm nút Mở phòng, và trong chi tiết phòng còn ghi được có Thêm người chơi, sân đấu, menu Chuyển Host / Mời ra. Thiếu `member.manage` thì không mở phòng và không nhập khách mới; thiếu `member.search` thì không tìm hội viên. Người chỉ có `play_rooms.monitor` thấy màn như cũ. Sân đấu (`match-board.tsx`, `use-lineup.tsx`) dùng chung với màn Host: kéo thẻ Thành viên hoặc chip Chờ lượt vào ô; từ `xl` sân và Thành viên nằm cạnh nhau. Bấm một ô rồi **Thêm người chơi mới** thì thêm xong người đó vào luôn ô ấy (nhận ra bằng id mới trong phản hồi); ô vừa có người khác, đổi thể thức hay trận đã bắt đầu thì người mới ở Chờ lượt. `E-ROOM-6`: tự tải lại, giữ chữ đang gõ, bấm lại.

### 13.11 Host tự thêm khách vãng lai (mục 335, nhánh `feat/room-guests`, chưa vào `dev`)

`POST /api/v1/member-area/rooms/{room_id}/guests` `{full_name, phone, gender?, tier?, version}`: chỉ Host, cần `Origin` và `Idempotency-Key`, trả `RoomDetail`. Khách vào phòng ngay, cuối Hàng chờ, cùng transaction với hồ sơ.

- **Không tạo tài khoản** (như 13.10): mật khẩu ban đầu của sân là SĐT, nên Host mà tạo được tài khoản thì vào được số của người khác. Khách thành hội viên có mã HV, `source = room_host` ("Host thêm").
- **SĐT đã có hồ sơ:** hồ sơ tạm hoặc hội viên chưa có tài khoản mà tên khớp (bỏ dấu, hoa thường, khoảng trắng) thì dùng đúng hồ sơ đó, không ghi đè gì. Hội viên đã có tài khoản → 409 `E-MEM-11` (dùng Mời hội viên). Mọi lý do khác (tên không khớp, Ngừng, số của Admin / NV, tài khoản khóa hoặc chưa xác minh, trình độ trong hồ sơ ngoài khoảng của phòng) → **cùng một** 409 `E-MEM-12` "Chưa thêm được người này. Nhờ quầy hỗ trợ.", không trường kèm.
- Phòng có khoảng hạng: bắt buộc `tier` trong khoảng, không thì 409 `E-ROOM-13` (xét trước khi tra SĐT).
- **15 lần / Host / ngày**, mọi phòng, tính cả lần lỗi → 429 `E-ROOM-18` kèm `Retry-After`.
- Lỗi khác: 422 `E-001` / `E-002` · 403 `E-ROOM-7` · 404 · 409 `E-ROOM-1` / `2` / `4` / `6`.
- `RoomDetail.members[].is_guest`: người chưa có tài khoản. **Chỉ Host thấy**, người khác luôn nhận `false`. Không chuyển Host được cho họ.
- **Khách đăng ký sau** bằng đúng số: nhận lại hồ sơ, mã HV và lịch sử chơi; Họ tên lấy theo khách tự nhập (chỉ lần đầu), `source` đổi thành `self_register`.
- **Xếp hạng, kỷ lục, TV** tính cả hội viên Hoạt động chưa có tài khoản nào. Người có tài khoản bị khóa hoặc chưa xác minh vẫn không lên; tắt hiện tên vẫn ẩn danh.
- **Giao diện** (`/hoi-vien/phong/{id}`): nút **Thêm người chơi**, các ô **Chỗ trống** ở khung Thành viên và nút **Thêm người chơi mới** khi bấm một ô trên sân đều mở hộp có hai lựa chọn, Khách vãng lai và Mời hội viên; dùng chung khung hộp (`add-player-dialog.tsx`) với màn Admin.
- Khách do Host thêm mà thành Host thì quầy **không** tạo tài khoản được, trừ phòng do chính họ đặt sân (13.10).
- Nhật ký `room.guest_added` (Host, mã HV, SĐT đã che), hiện ở Lịch sử thao tác, nhóm Phòng chơi.
- **Migration `b6d1f4a82c37`** (nối sau `b81d4f6a0c37` của Xem lại video): nới CHECK `customer.source`; hạ cấp giữ hội viên, đưa nguồn về `counter`.

## 14. Thông báo đẩy, Web Push (T-076, ADR-015, chưa vào `dev`)

> Đối chiếu code backend `be/T-076-web-push` @ `3910a0c` (cục bộ, từ `dev` `22f26c0`) và handoff BACKEND, FRONTEND. BACKEND chạy 28 + 11 test push cùng các nhóm test liên quan (xanh), **chưa chạy cả bộ** (máy thiếu RAM, nhờ CI). Giao diện và service worker **chưa kiểm trên máy thật** (FE chưa `npm run build`, chưa thử iPhone). Quyết định: `board/decisions/ADR-015-web-push.md`; spec: `board/tasks/T-076-thong-bao-day-web-push.md`.

**Là gì.** Gửi thông báo lên màn hình khóa điện thoại khi sắp tới giờ chơi hoặc đơn có thay đổi, cho người **đã đăng nhập và đã bật thông báo trên thiết bị đó**. Miễn phí (khác Zalo ZNS, T-073). **Push là kênh thứ hai của hộp thông báo hội viên** (`member_inbox`, mục 13.3): việc cần báo cho hội viên thì tạo thông báo trong hộp, module push nghe `member.notification_created` và chỉ gửi các `kind` trong danh sách bên dưới. Thông báo cho nhân viên đi đường riêng. Module `app/modules/web_push/`, schema Postgres `push`.

**Giới hạn.** Khách không có tài khoản (hồ sơ tạm) **chưa nhận được gì** (chờ Zalo). **Màn hình khóa không hiện SĐT và họ tên khách**, chỉ mã đơn, sân, giờ, số tiền. Không có giờ yên lặng (chế độ không làm phiền của điện thoại lo việc này). Service worker chỉ dùng cho push: không bắt `fetch`, không cache.

### 14.1 API `/api/v1/push`

Dùng được cả phiên hội viên (JWT) lẫn phiên Admin / nhân viên. **Không** bắt `Idempotency-Key` (gửi kèm thì bỏ qua); route ghi cần `Origin` cùng site.

| Route | Quyền | Kết quả |
|---|---|---|
| `GET /push/config` | công khai | `{enabled, public_key}`. `enabled = false` (và `public_key = null`) khi server thiếu VAPID: giao diện **không hiện nút bật ở đâu cả** |
| `POST /push/subscriptions` | đã đăng nhập | Body `{endpoint (≤ 1000), keys: {p256dh (≤ 200), auth (≤ 100)}, device_label? (≤ 100)}` (là `PushSubscription.toJSON()` bỏ `expirationTime`). **201 `{id}`** khi mới; **200 `{id}`** khi endpoint đã có (chuyển sang tài khoản đang đăng nhập). 401 · 422 `E-PUSH-1` · 503 `E-PUSH-2`. `no-store` |
| `DELETE /push/subscriptions` | đã đăng nhập | Body `{endpoint}` → **204** kể cả khi không có hoặc là thiết bị của tài khoản khác (**không** xóa của người khác) |
| `POST /push/test` | đã đăng nhập | **202 `{devices}`** (số thiết bị của chính tài khoản sẽ nhận). 401 · 503 `E-PUSH-2` · 429 `E-SEC-5` (**5 lần / 10 phút / tài khoản**) |

| Mã lỗi | HTTP | Khi nào |
|---|---|---|
| `E-PUSH-1` | 422 | "Thiết bị này không hỗ trợ nhận thông báo." Endpoint không hợp lệ (SSRF, bên dưới) |
| `E-PUSH-2` | 503 | "Hệ thống chưa bật thông báo." Thiếu `VAPID_PUBLIC_KEY` hoặc `VAPID_PRIVATE_KEY` |

- **Chống SSRF** (server không bao giờ gửi tới host lạ): chỉ `https`, cổng 443 hoặc không ghi cổng, không userinfo, không IP, không nhãn rỗng hoặc dấu chấm cuối. Host phải thuộc dịch vụ push: `fcm.googleapis.com` và `updates.push.services.mozilla.com` **khớp chính xác**; `*.push.apple.com` và `*.notify.windows.com` chỉ khớp tên miền con. Kiểm lại ngay trước khi gửi. Gửi bằng `httpx` với `follow_redirects=False`, timeout 10 giây.
- **Tối đa 10 thiết bị / tài khoản**; thêm thiết bị thứ 11 thì xóa thiết bị có `last_seen_at` cũ nhất.
- **Kết quả gửi:** 404 hoặc 410 → xóa dòng; 3xx, 5xx, timeout, lỗi mạng → `fail_count + 1`, đủ **5** thì xóa; thành công → `fail_count = 0`, ghi `last_success_at`. Log chỉ có host và id, **không** có endpoint đầy đủ hay khóa.
- Bảng `push.subscription`; migration `1a4340b669f8` (mục 14.5).

### 14.2 Payload service worker nhận

JSON `{title, body, url, tag?}`. `url` luôn là **đường dẫn cùng domain bắt đầu bằng `/`**. TTL 3600 giây (gửi thử 600 giây). `tag`: hội viên `{kind}:{id thông báo}`; nhân viên `{loại}:{khóa}`; gửi thử `push.test`.

**Hội viên** (câu chữ lấy từ hộp thông báo, nên cùng nội dung ở màn khóa và trong hộp):

| `kind` | Tiêu đề | `url` |
|---|---|---|
| `booking.reminder` (mới) | Sắp đến giờ chơi | `/hoi-vien/lich-su-choi` |
| `booking.moved` (mới) | Buổi chơi đã được đổi | `/hoi-vien/lich-su-choi` |
| `booking.cancelled` (nay có `link`) | Buổi chơi đã bị hủy | `/hoi-vien/lich-su-choi` |
| `booking.paid` (mới) | Đã ghi nhận thanh toán | `/hoi-vien/lich-su-choi` |
| `room.join_requested` | Có người xin vào phòng | `/hoi-vien/phong/{id}` |
| `room.join_approved` / `room.join_rejected` | Yêu cầu vào phòng được duyệt / bị từ chối | `/hoi-vien/phong/{id}` |

Chỉ bảy `kind` trên được push; các `kind` khác (`room.invited`, `room.kicked`, `room.host_assigned`, thành tích mới, sự kiện mới) **chỉ hiện trong hộp**. Hộp thông báo hội viên (mục 13.3) có thêm ba `kind` mới `booking.reminder`, `booking.moved`, `booking.paid`, đều `link = /hoi-vien/lich-su-choi`.

- Nhắc giờ: `Sân 1 · 18h–19h hôm nay · BK-20261116-003`; vé: `{tên sự kiện} · 18h–20h hôm nay · {mã vé}`; khác ngày thì thay "hôm nay" bằng `dd/mm`.
- Đổi sân: `BK-… : Sân 1 18h–19h 16/11 → Sân 3 18h–19h 16/11` (engine hiện chỉ đổi sân, không đổi giờ; payload event có sẵn giờ cũ và mới).
- Thanh toán: `BK-… · 400.000 đ · tiền mặt` hoặc `chuyển khoản`. **Một lần thu nhiều khối của một đơn = một thông báo**, tổng tiền.
- `room.join_requested`: push dùng câu "Có người xin vào phòng của bạn (Sân 1 · 18h–19h)." (không có tên); hộp thông báo vẫn giữ câu có tên.

**Nhân viên** (người nhận tính **theo quyền tại lúc gửi**, không theo vai cứng):

| Loại | Quyền để nhận | Tiêu đề, nội dung | `url` |
|---|---|---|---|
| `staff.online_booking` | `booking.calendar.view` | Đặt online mới: `BK-… · Sân 1 15h–16h 17/11 (+1 khung) · 300.000 đ`; vé: `{sự kiện} · n vé · số tiền` | `/admin/dat-san?date=YYYY-MM-DD` |
| `staff.qr_received` | `booking.collect` | Đã nhận tiền QR: `BK-… · 200.000 đ` | `/admin/dat-san?date=YYYY-MM-DD` |
| `staff.money_review` | `booking.transactions.view` | Tiền về cần xử lý: `200.000 đ · Thiếu tiền \| Cần hoàn \| Không khớp mã` | `/admin/lich-su-giao-dich` |

- **Tiền mặt không gửi push cho nhân viên.**
- Mục "Tiền về cần xử lý" **không có màn xử lý riêng** (T-024 đã bỏ): `url` trỏ tới Lịch sử giao dịch. Spec T-076 (AC19) ghi "mở màn Tiền về cần xử lý", **lệch với hệ thống hiện tại**; FE muốn đường khác thì báo BACKEND.
- **Người nhận lọc tại lúc gửi:** hội viên có tài khoản liên kết **đang hoạt động**; Admin, hoặc nhân viên đang hoạt động có quyền (tab Phân quyền). Tài khoản bị khóa hoặc ngừng không nhận gì; Admin gỡ quyền của nhân viên thì nhân viên không nhận nữa, kể cả thiết bị đã bật.
- Gửi thử: tiêu đề "Chiến Thắng", nội dung "Thông báo đã được bật trên thiết bị này"; `url` = `/hoi-vien` (hội viên) hoặc `/admin` (Admin, nhân viên).

### 14.3 Sự kiện outbox mới và đổi

Payload không có tên hay SĐT (trừ chỗ đã có từ trước).

| Sự kiện | Thay đổi |
|---|---|
| **Mọi sự kiện outbox** | Khi phát có thêm `event_id` (id dòng outbox). Test cũ so payload phải tính thêm trường này |
| `booking.moved` | Thêm `from_resource_code`, `from_resource_name`, `from_start_at`, `from_end_at`, `start_at`, `end_at` (ISO, có múi giờ). Khóa thông báo `{mã khối}@{event_id}`: **đổi hai lần = hai thông báo**, giao lại cùng sự kiện thì không trùng |
| `payment.order_collected` (**mới**) | `{order_code, batch_id, method: cash \| transfer, amount, codes[], kind: booking \| ticket, play_date}`. **Một sự kiện cho mỗi đơn trong mỗi transaction thu**: tiền mặt từng khối, cả đơn, QR từng buổi / vé / cả đơn. Vé: `order_code` là mã vé. Khóa thông báo `{order_code}@{batch_id}`. `payment.collected` từng khối **vẫn giữ** |
| `booking.online_paid` | Thêm `amount`, `play_date`, `items[{code, resource_name, start_at, end_at}]` |
| `ticket.online_paid` | Thêm `amount`, `play_date`, `session_name`, `start_at`, `end_at` |
| `payment.review_needed` (**mới**) | `{transaction_id, outcome: partial \| refund_needed \| unmatched, amount}`. Module `payments` phát **sau commit, trong tiến trình**, khi webhook hoặc giả lập ghi ra một trong ba kết quả này, kể cả khi `partial` thành `refund_needed` (lượt hết hạn hoặc đóng) |

`booking.online_paid` và `ticket.online_paid` khóa thông báo theo mã đơn.

### 14.4 Worker và cấu hình

- Job mới: `push_test`, `push_member_notification`, `push_staff`, `send_play_reminders`. Handler chỉ **xếp job** (`job_id` chống trùng của ARQ), không gửi trực tiếp: **push lỗi không ảnh hưởng đặt sân, thu tiền hay webhook**.
- **Nhắc giờ:** cron `send_play_reminders` chạy mỗi 5 phút (phút chia hết cho 5, giây 0, `unique`). Bỏ khối hoặc vé đã hủy, sự kiện đã xóa, khách không có tài khoản hội viên. Chống trùng bằng `notify_once("booking.reminder", mã khối hoặc mã vé)`: mỗi khối hoặc vé chỉ nhắc **một lần**. `created_at` = lúc tạo khối hoặc vé (đặt online: lúc tiền về). Áp cho cả vé sự kiện. **Hai quy tắc (T-077 thêm quy tắc thứ hai):**
  - **Thường** (`created_at ≤ start − 60'`): nhắc khi `start − 60' ≤ now` và `start − now > 15'` (nhắc khoảng 60 phút trước; worker dừng rồi chạy lại vẫn nhắc bù nếu còn hơn 15 phút, ít hơn thì bỏ).
  - **Đặt sát giờ** (`created_at > start − 60'`) **và còn hơn 20 phút** (`start − created_at > 20'`): nhắc khi `start − 15' ≤ now` và `start − now > 5'` (nhắc khoảng 15 phút trước; quá `start − 5'` thì bỏ).
  - **Đặt khi còn ≤ 20 phút: không nhắc.** Câu chữ như cũ, vẫn vào hộp thông báo dù chưa có push.
- **Biến môi trường** (không có mặc định thật; thiếu `VAPID_PUBLIC_KEY` hoặc `VAPID_PRIVATE_KEY` thì tắt push):

| Biến | Ghi chú |
|---|---|
| `VAPID_PUBLIC_KEY` | Khóa công khai (base64url, 65 byte). Là `applicationServerKey` trả ở `GET /push/config` |
| `VAPID_PRIVATE_KEY` | **Secret.** Khóa riêng (base64url, 32 byte). Không ghi vào repo, board, chat |
| `VAPID_SUBJECT` | Tùy chọn, `mailto:…` hoặc URL web. Trống → origin `https` đầu tiên trong `ALLOWED_ORIGINS` (không có thì `https://chienthang.superbai.vip`) |

- **Sinh khóa trên server, ghi thẳng, không in:** `python -m app.scripts.vapid_keys >> .env` (trong container backend; ghi hai dòng `VAPID_PUBLIC_KEY=` và `VAPID_PRIVATE_KEY=`). **Đổi khóa thì mọi thiết bị phải bật lại.**
- **Worker phải khởi động lại** để nhận job và cron mới. Image phải build lại để cài `pywebpush>=2.0` (Dockerfile dùng `pip install -e .`, không phải sửa).
- Giao diện đặt `/sw.js` với `Cache-Control: no-cache, no-store, must-revalidate` và `Service-Worker-Allowed: /` (`next.config.ts`); **RELEASE kiểm header thật qua Caddy**.

### 14.5 Migration `1a4340b669f8` (nối sau `f1c4b7e2a9d3`, **production phải chạy**)

Tạo schema `push` và bảng `push.subscription`. Đảo ngược được: downgrade xóa bảng và schema. Không backfill.

### 14.6 Cho người viết test

Bản giả `app/modules/web_push/testing.py`, đã cài sẵn trong `tests/conftest.py` cùng khóa VAPID thử: `PUSH.sent` (các `Sent(user_id, subscription_id, endpoint, title, body, url, tag, ttl)`), `PUSH.attempts`, `PUSH.fail(endpoint, 404 | 410 | 500 | 301 | "timeout" | None)`, `await push_testing.drain(ENQUEUED_JOBS)`. Phát outbox: `while await booking_engine.api.publish_outbox(SessionLocal): pass`. Nhắc giờ: `await member_area.handlers.send_reminders(now)`. Test BE: `tests/test_web_push.py`, `tests/test_web_push_events.py`.
