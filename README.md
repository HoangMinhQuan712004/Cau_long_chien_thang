# Sân Cầu Lông – Quản lý & đặt sân

Modular monolith: **FastAPI** (backend) + **Next.js 16** (frontend), PostgreSQL, Redis.

```
project_caulong/
├── backend/                 FastAPI, chia module theo domain
│   ├── app/core/            config, db, security, event bus nội bộ
│   ├── app/modules/
│   │   ├── auth/            user, role (admin/staff/member; `member` trước là `customer`), JWT cookie cho khách; từ T-013: phiên Admin/nhân viên phía server, OTP, Google, quản lý nhân viên
│   │   ├── booking_engine/  sân, giờ, bảng giá, lịch, booking, sự kiện/vé, thu tiền (schema `booking`)
│   │   ├── front_desk/      đặt sân tại quầy: ghép hội viên + booking_engine
│   │   ├── members/         hội viên, hồ sơ tạm, danh mục vợt, thẻ hội viên `/me/member` (PR #21)
│   │   ├── member_area/     khu hội viên: Hồ sơ của tôi + ảnh đại diện (T-016)
│   │   ├── web_booking/     API public cho khách: lịch, lượt thanh toán (checkout), tra cứu (T-008)
│   │   ├── payments/        webhook SePay, bảng `payments.bank_transaction` (T-008; không có màn xử lý tay)
│   │   ├── notifications/   lắng nghe event (email/Zalo: TODO)
│   │   └── content/         bài viết phục vụ SEO
│   ├── app/workers/         ARQ: outbox, nhả giữ chỗ quá hạn, phòng chơi, dọn nhật ký/idempotency/thông báo
│   ├── alembic/             migration
│   └── tests/
├── frontend/                Next.js App Router (Cache Components)
│   └── src/
│       ├── app/(public)/    trang khách: /, /dat-san, /thanh-toan/[token], /tra-cuu, /bang-gia, /tin-tuc, tài khoản (T-013: /dang-nhap, /dang-ky, /quen-mat-khau → /quen-mat-khau/xac-minh → /quen-mat-khau/dat-lai, /tai-khoan)
│       ├── app/admin/       chủ sân / nhân viên (noindex): dat-san (lịch quầy), san, san/bang-gia, lich-su-giao-dich, hoi-vien, cai-dat/thanh-toan (chỉ Admin; T-013 thêm nhan-vien)
│       ├── app/sitemap.ts, robots.ts
│       ├── components/      booking-engine/ (màn quản trị), web-booking/ (đặt online, thanh toán, tra cứu), admin/, ui/
│       ├── lib/api/         client sinh từ OpenAPI (server.ts / client.ts)
│       └── proxy.ts         chặn sớm /admin, /tai-khoan khi chưa đăng nhập
└── docker-compose.yml
```

## Môi trường

Ba nơi chạy code. Nhánh `dev` là mặc định của repo; `main` chỉ nhận code khi chủ dự án duyệt phát hành.

| | Local | Dev | Production |
|---|---|---|---|
| Địa chỉ | `http://localhost:3000` (web), `:8000/docs` (API) | https://chienthang-dev.superbai.vip | https://chienthang.superbai.vip |
| Nhánh | nhánh việc của bạn | `dev` – push là tự deploy | `main` – merge là tự deploy |
| Thư mục trên server | – | `/opt/caulong-dev` (compose project `caulong-dev`) | `/opt/caulong` (project `caulong`) |
| Image tag | – | `dev-<commit>` và `dev` | `<commit>` và `latest` |
| Dữ liệu | DB Docker cục bộ | Dữ liệu thử, DB tách hẳn production | Dữ liệu thật |
| Chỉ mục Google | – | `X-Robots-Tag: noindex, nofollow` | Có |

Quy tắc dùng:

- **Dev chỉ chứa dữ liệu thử.** Link không có mật khẩu, đừng nhập thông tin khách thật.
- Hai môi trường dùng chung một VPS nhưng khác thư mục, container, volume DB, `.env` và image tag. Deploy dev không chạm production.
- Quy trình: nhánh việc → PR vào `dev` → CI xanh → merge → CD deploy link dev → kiểm thử → PR `dev → main` khi chủ dự án đồng ý.
- Hotfix production: nhánh từ `main`, PR vào `main`, sau đó merge ngược `main` vào `dev`.

## Chạy dev

Yêu cầu: **Python 3.15**, **Node.js 26** (LTS), Docker. CI và image production dùng đúng các bản này.

### Cách nhanh: một lệnh ở thư mục gốc

Chuẩn bị **một lần** (script báo lỗi nếu thiếu):

```powershell
cd backend
copy .env.example .env                         # sửa SECRET_KEY nếu cần
python -m venv .venv
.venv\Scripts\pip install -e ".[dev]"
cd ..\frontend
copy .env.example .env.local
npm install
cd ..
```

Chạy hằng ngày, từ thư mục gốc repo:

```powershell
npm run dev
```

Lệnh này bật DB + Redis (`docker compose up -d --wait db redis`), chạy `alembic upgrade head`, rồi chạy song song
`uvicorn --reload` (API) và `next dev` (web). Log có tiền tố `[be]` / `[fe]`; **Ctrl+C tắt cả hai**. Mặc định:

| | Địa chỉ |
|---|---|
| API | http://localhost:8010 (tài liệu: `/docs`) |
| Web | http://localhost:3000 |

| Lệnh | Việc |
|---|---|
| `npm run dev` | DB + Redis → migrate → API + web |
| `npm run dev:be` | DB + Redis → migrate → chỉ API |
| `npm run dev:fe` | Chỉ web (trỏ về API theo `API_PORT`) |
| `npm run seed` | DB + Redis → migrate → dữ liệu mẫu (`python -m app.scripts.seed`) |
| `npm run db` | Chỉ bật DB + Redis |

Đổi cổng bằng biến môi trường `API_PORT` / `WEB_PORT`, hoặc ghi vào file `dev.env` ở thư mục gốc (đã `.gitignore`, mỗi dòng `KEY=value`):

```powershell
# tạm thời cho một lần chạy
$env:API_PORT = "8101"; $env:WEB_PORT = "3101"; npm run dev
```

Lưu ý:

- Cổng đang bị chiếm → script dừng và nói tiến trình nào đang giữ cổng; đổi cổng hoặc tắt tiến trình đó.
- Next chỉ cho **một** `next dev` cho mỗi thư mục `frontend/`. Đang có `next dev` chạy sẵn thì tắt nó trước.
- Request ghi (POST/PUT/PATCH/DELETE) kèm cookie cần `Origin` nằm trong `ALLOWED_ORIGINS` của `backend/.env`.
  Mặc định chỉ có `http://localhost:3000`; nếu đổi `WEB_PORT` thì thêm, ví dụ `ALLOWED_ORIGINS=["http://localhost:3101"]`
  (script in cảnh báo khi thiếu). Chi tiết: [docs/booking-engine-api.md](docs/booking-engine-api.md).
- Script **không** chạy worker (outbox, nhả giữ chỗ quá hạn). Cần worker thì mở terminal khác: `cd backend; .venv\Scripts\arq app.workers.worker.WorkerSettings`.

### Từng bước (thủ công)

```bash
# 1. DB + Redis  (đổi cổng trong .env ở thư mục gốc nếu bị trùng, xem .env.example)
docker compose up -d db redis

# 2. Backend
cd backend
cp .env.example .env            # sửa SECRET_KEY, DATABASE_URL nếu đổi cổng
python -m venv .venv && .venv/Scripts/activate   # Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
python -m app.scripts.seed       # admin; khi ENV khác production: 6 sân, bảng giá, Lễ/Tết, hội viên mẫu
uvicorn app.main:app --reload    # http://localhost:8000/docs
arq app.workers.worker.WorkerSettings   # terminal khác: worker (outbox, nhả giữ chỗ quá hạn)

# 3. Frontend
cd frontend
cp .env.example .env.local
npm install
npm run dev                      # http://localhost:3000
```

Tài khoản chủ sân trên `dev` hiện tại: `admin@example.com` / `admin12345` (đổi trong `backend/.env`).
**Từ T-013** Admin đăng nhập bằng **số điện thoại**: `FIRST_ADMIN_PHONE` (mặc định `0912345678`) và mật khẩu `FIRST_ADMIN_PASSWORD` (mẫu trong `backend/.env.example`: `Admin@12345`) trong `backend/.env`; seed chỉ tạo Admin khi DB chưa có Admin, và Admin đó phải đặt mật khẩu mới ở lần đăng nhập đầu. Xem mục "Đăng nhập, nhân viên và OTP".

Chạy toàn bộ bằng Docker: `docker compose --profile app up --build`.

API nền tảng booking engine (Idempotency-Key, mã lỗi, bảng quyền, biến môi trường bảo mật): [docs/booking-engine-api.md](docs/booking-engine-api.md).

## Đặt online và SePay (T-008)

> Đã có trong `dev` (PR #16). Chưa lên production. Chi tiết API, mã lỗi, webhook: [docs/booking-engine-api.md](docs/booking-engine-api.md) mục 10.

Khách đặt sân trên web, chuyển khoản QR qua **SePay**; SePay báo tiền về bằng webhook, server tạo booking. Giữ chỗ **5 phút** (+ 60 giây ân hạn nhận tiền báo trễ).

### Cấu hình nhận tiền: chủ sân tự cài trên trang quản trị (T-012)

Admin vào **`/admin/cai-dat/thanh-toan`** (menu "Cài đặt thanh toán", chỉ Admin) để nhập ngân hàng, số tài khoản, tên chủ tài khoản, khóa webhook SePay và bật/tắt **Nhận đặt online**. Không cần sửa server.

- **Mỗi lần Lưu phải nhập lại mật khẩu Admin.** Sai 5 lần trong 15 phút thì bị khóa lưu 15 phút (429). Việc này chống kẻ chiếm phiên đổi số tài khoản nhận tiền.
- Đổi **ngân hàng hoặc số tài khoản** khi còn lượt đặt online đang chờ thanh toán sẽ bị chặn (`E-PAY-3`): tắt Nhận đặt online, đợi các lượt hết hạn (tối đa 6 phút) rồi đổi. Khách đã quét QR cũ vì thế không bị chuyển nhầm tài khoản.
- Khóa webhook được **mã hóa** trong DB và không bao giờ hiện lại (chỉ thấy 4 ký tự cuối). Quên khóa thì dán khóa mới.
- Mọi lần lưu ghi nhật ký `payments.settings.update` (số tài khoản chỉ ghi 4 số cuối, khóa chỉ ghi "đã đổi"). Trang hiện ai đổi lần cuối và lúc nào, và lần cuối nhận thông báo từ SePay.
- Tên chủ tài khoản tự viết hoa, bỏ dấu (`Nguyễn Văn Đạt` → `NGUYEN VAN DAT`).
- **Nguồn cấu hình:** chưa có cài đặt nào lưu trên trang → server dùng các biến `SEPAY_*` trong `.env` (dự phòng, như T-008). **Từ lần Lưu đầu tiên, DB là nguồn duy nhất** và `SEPAY_*` bị bỏ qua hoàn toàn, kể cả khóa webhook: phải nhập lại khóa trên trang rồi mới bật được.

Đặt online chỉ bật khi công tắc bật **và** đủ ngân hàng + số tài khoản + tên chủ + khóa. Thiếu thì khách vẫn xem lịch nhưng nút Tiếp tục khóa và hiện "gọi hotline", nên production chạy được trước khi có tài khoản SePay.

### Biến môi trường (`backend/.env`; trên server: `.env` của từng môi trường)

| Biến | Ví dụ / mặc định | Ghi chú |
|---|---|---|
| `PAYMENTS_ENCRYPTION_KEY` | – | **Secret, bắt buộc ở `staging` và `production`** (thiếu → API không khởi động). Khóa Fernet 44 ký tự dùng mã hóa khóa webhook trong DB. Sinh: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. Ở `development` thiếu thì dùng khóa tạm và log cảnh báo (khóa webhook đã lưu sẽ không đọc lại được sau khi khởi động lại) |
| `SEPAY_BANK_CODE` | `Vietcombank` | **Dự phòng** khi chưa lưu trên trang. Mã ngân hàng dùng trong link QR `qr.sepay.vn` |
| `SEPAY_BANK_NAME` | `Vietcombank` | Dự phòng. Tên hiển thị cho khách |
| `SEPAY_ACCOUNT_NUMBER` | – | Dự phòng. Số tài khoản nhận tiền |
| `SEPAY_ACCOUNT_NAME` | – | Dự phòng. Tên chủ tài khoản hiển thị cho khách |
| `SEPAY_WEBHOOK_SECRET` | – | Dự phòng. **Secret.** Khóa ký webhook; không ghi vào repo |
| `SEPAY_TIMESTAMP_TOLERANCE_SECONDS` | `0` | `0` = không chặn theo tuổi timestamp (ADR-001) |
| `ONLINE_HOLD_MINUTES` | `5` | Thời gian giữ chỗ |
| `ONLINE_HOLD_GRACE_SECONDS` | `60` | Ân hạn nhận tiền báo trễ |
| `PAYMENTS_SIMULATE` | `false` | Chỉ máy dev / link dev (`ENV=staging`). `ENV=production` mà bật thì API không khởi động |

> **Cảnh báo: đổi hoặc làm mất `PAYMENTS_ENCRYPTION_KEY` thì khóa webhook đã lưu không đọc lại được** (webhook SePay nhận 503 và đặt online tự tắt vì thiếu khóa, cho tới khi Admin nhập lại khóa trên trang). Giữ khóa này cố định cho mỗi môi trường, sao lưu cùng `.env`, dev và production dùng hai khóa khác nhau. Khóa do RELEASE sinh và ghi thẳng vào `.env` trên server, không đi qua board hay tin nhắn.

`ENV` chỉ nhận `development`, `staging` (link dev), `production`; `staging` và `production` bắt buộc `SECRET_KEY` ≥ 32 ký tự và `PAYMENTS_ENCRYPTION_KEY` hợp lệ.

### Thử trên máy dev (không cần tài khoản SePay)

1. Trong `backend/.env` đặt giá trị **giả**, rồi chạy lại API (`npm run dev` hoặc `uvicorn`). Cách này chỉ dùng khi DB chưa có cài đặt lưu từ trang `/admin/cai-dat/thanh-toan` (nếu đã lưu, `SEPAY_*` bị bỏ qua; khi đó sửa ngay trên trang). Máy dev thiếu `PAYMENTS_ENCRYPTION_KEY` vẫn chạy được (khóa tạm), nhưng cần cài thư viện mới một lần: `cd backend; .venv\Scripts\pip install -e ".[dev]"`:

   ```
   SEPAY_BANK_CODE=Vietcombank
   SEPAY_BANK_NAME=Vietcombank
   SEPAY_ACCOUNT_NUMBER=0123456789
   SEPAY_ACCOUNT_NAME=SAN CAU LONG TEST
   SEPAY_WEBHOOK_SECRET=chuoi-bi-mat-chi-de-thu
   PAYMENTS_SIMULATE=true
   ```

2. Chạy migration một lần để có schema `payments`: `cd backend; .venv\Scripts\alembic upgrade head`.
3. Mở `http://localhost:3000/dat-san`, chọn ô, nhập họ tên + SĐT, bấm xác nhận (từ T-013: nhập tên + SĐT, bấm **Gửi mã**, nhập mã thử rồi bấm **Xác nhận** trước, xem mục "Đăng nhập, nhân viên và OTP"). Trang thanh toán hiện **Nội dung CK** dạng `BK20261020023` (chính là `pay_ref`, tức **mã đơn** bỏ dấu gạch từ T-019) và số tiền.
4. Giả lập tiền về bằng tài khoản Admin. Lệnh ghi cần cookie phiên, header `Origin` thuộc `ALLOWED_ORIGINS` (mặc định `http://localhost:3000`) và `Idempotency-Key` mới mỗi lần. Ví dụ PowerShell, đổi `pay_ref` và `amount` theo trang thanh toán:

   ```powershell
   $h = @{ Origin = "http://localhost:3000" }
   $s = New-Object Microsoft.PowerShell.Commands.WebRequestSession
   Invoke-RestMethod -Method Post -Uri http://localhost:3000/api/v1/auth/login -WebSession $s -Headers $h `
     -ContentType "application/json" -Body '{"email":"admin@example.com","password":"admin12345"}'
   $h["Idempotency-Key"] = [guid]::NewGuid().ToString()
   Invoke-RestMethod -Method Post -Uri http://localhost:3000/api/v1/payments/dev/simulate -WebSession $s -Headers $h `
     -ContentType "application/json" -Body '{"pay_ref":"BK20261020023","amount":288000}'
   ```

   **Từ T-013** thay dòng đăng nhập bằng `.../api/v1/auth/sign-in` với body `{"login":"0912345678","password":"<FIRST_ADMIN_PASSWORD trong backend/.env, mẫu Admin@12345>"}` (`/auth/login` bị gỡ). Phiên Admin là cookie `admin_session`; `-WebSession` vẫn giữ cookie như trên. Admin vừa được seed phải đặt mật khẩu mới trên web trước (chưa thì API trả 403 `E-AUTH-25`), rồi dùng mật khẩu mới trong body.

   Kết quả là `BankTransactionOut` (`outcome`, `refund_amount`, `booking_codes`). Lần sau nhớ đổi `Idempotency-Key`. Đổi `localhost:3000` nếu bạn chạy `WEB_PORT` khác (và thêm origin đó vào `ALLOWED_ORIGINS`).
5. Trang thanh toán tự chuyển sang "Đặt sân thành công". Thử `amount` nhỏ hơn → `partial` (vẫn chờ); lớn hơn → `applied` kèm `refund_amount`.
6. Tiền không khớp mã, trả thừa hoặc cần hoàn chỉ được ghi vào bảng `payments.bank_transaction` (không còn màn "Tiền về" trong quản trị); đối soát trên SePay hoặc ngân hàng.

Các trang khách của T-008: `/dat-san` (lưới chọn giờ, `?ngay=YYYY-MM-DD`), `/thanh-toan/{token}` (QR + đếm ngược, tự chuyển khi tiền về; `noindex`, `no-store`, chặn trong `robots.txt`, không vào sitemap), `/tra-cuu` (mã đặt + SĐT; từ T-019 nhận mã đơn hoặc mã con và hiện cả đơn). Header: Đặt sân · Tra cứu booking · Hotline (Đăng nhập/Đăng ký đang ẩn; T-013 hiện lại). Số hotline vẫn là số mẫu trong `frontend/src/lib/site.ts` cho tới khi chủ dự án cung cấp số thật.

### Hướng dẫn chủ sân cài SePay (một lần, trước khi bật production)

Làm trên **my.sepay.vn** và trang **`/admin/cai-dat/thanh-toan`**, không cần sửa server. Tên menu trên SePay có thể đổi theo thời điểm; tài liệu: https://developer.sepay.vn. Trang quản trị cũng có hướng dẫn rút gọn này.

1. Đăng ký tại my.sepay.vn, chọn gói, **liên kết tài khoản ngân hàng** nhận tiền của sân.
2. **Cấu trúc mã thanh toán** (Công ty → Cấu hình chung): tiền tố `BK`, hậu tố **11 ký tự số** (khớp `BK20261020023`). SePay tách mã này vào trường `code` của webhook; nếu không tách được, server tự tìm `BK` + 11 số trong nội dung chuyển khoản.
3. **Webhooks → + Thêm webhook**: sự kiện **Có tiền vào**; URL = ô "URL webhook" trên trang Cài đặt thanh toán (production: `https://chienthang.superbai.vip/api/v1/payments/sepay/webhook`; link dev: `https://chienthang-dev.superbai.vip/api/v1/payments/sepay/webhook`); tài khoản = tài khoản vừa liên kết; lọc tiền tố `BK`; bảo mật **HMAC-SHA256** → tạo khóa và **chép ngay** (SePay chỉ hiện một lần).
4. Ở trang Cài đặt thanh toán: chọn ngân hàng, nhập số tài khoản và tên chủ, dán khóa vào ô "Khóa bí mật webhook", bấm **Lưu** (nhập lại mật khẩu Admin). Có thể để công tắc **Nhận đặt online** tắt ở bước này. Quét thử ảnh QR mẫu bằng app ngân hàng: hiện đúng tên chủ tài khoản là được, không cần chuyển tiền.
5. Trên SePay bấm **Gửi thử** → trang Cài đặt phải hiện "Lần cuối nhận thông báo từ SePay" vừa xong (chỉ cập nhật sau khi đã Lưu ở bước 4). Rồi bật **Nhận đặt online**, Lưu. Thử một lượt đặt thật với sân giá nhỏ nhất.

Thử không tốn tiền: bật **Test Mode** trên SePay → menu Giao dịch → **+ Mô phỏng giao dịch**. Webhook của Test Mode cấu hình riêng, trỏ vào **link dev**.

Khóa webhook là secret: chỉ dán vào trang Cài đặt, không gửi qua board hay tin nhắn. Nghi lộ khóa → tạo khóa mới trên SePay rồi dán lại trên trang (khóa cũ ngừng được chấp nhận ngay khi Lưu).

Giao dịch không tự khớp (sai nội dung, tiền về sau khi hết hạn, trả thừa) không bị mất: webhook ghi vào `payments.bank_transaction` (cột `outcome`). Không có màn xử lý tay; chủ sân đối soát và hoàn tiền trên SePay hoặc ngân hàng.

## Đăng nhập, nhân viên và OTP (T-013)

> T-013 **đã có trong `dev`** (PR #18, #19), chưa vào `main`/production. Tên trang, nút, câu chữ và API đã đối chiếu với code trước khi gộp; chưa chạy thử lại trên link dev. Chi tiết API và mã lỗi: [docs/booking-engine-api.md](docs/booking-engine-api.md) mục 11.

Mục này dùng để biết ai đăng nhập bằng gì, cấu hình biến môi trường mới, cứu Admin khi quên mật khẩu, và thử OTP khi chưa có Zalo.

### Ai đăng nhập bằng gì

| Vai | Đăng nhập bằng | Trang |
|---|---|---|
| Admin (chủ sân) | Số điện thoại + mật khẩu | `/dang-nhap` → `/admin` |
| Nhân viên | Tên đăng nhập + mật khẩu. **Mỗi nhân viên một tài khoản** (mã `NV001`…), đăng nhập ở máy nào cũng được | `/dang-nhap` → `/admin` |
| Khách | SĐT hoặc tên đăng nhập + mật khẩu, hoặc Google. Tự đăng ký tại `/dang-ky` (từ T-021: phải xác minh SĐT bằng OTP và đăng ký xong là hội viên) | `/dang-nhap` → `/tai-khoan` (hội viên: `/hoi-vien`) |

- Chỉ có **một** trang `/dang-nhap` với một ô "Số điện thoại hoặc tên đăng nhập".
- Sai mật khẩu 5 lần liên tiếp → khóa 15 phút. Phiên Admin/nhân viên **trượt 30 ngày** (T-077): hết hạn sau 30 ngày không dùng, đang dùng thì tự gia hạn; không có hạn tuyệt đối. Đổi mật khẩu, khóa tài khoản, thu hồi hoặc đăng xuất vẫn kết thúc phiên ngay.
- Nhân viên có quyền như "Tài khoản tại máy" trước đây (đặt sân tại quầy, thu tiền, xem lịch). Không tạo/xóa sự kiện, không xem Lịch sử giao dịch, không vào Nhân viên và Cài đặt thanh toán.
- Đặt tại quầy **không** cần OTP. OTP chỉ dùng khi khách **đặt online**, khi **quên mật khẩu**, khi **xác minh SĐT** trong `/tai-khoan` và (từ T-021) khi **đăng ký tài khoản**.

### Chủ sân quản lý nhân viên

Vào `/admin/nhan-vien` (menu "Nhân viên", chỉ Admin):

1. **Thêm nhân viên:** bấm **Thêm nhân viên**, nhập họ tên và mật khẩu (hoặc bấm **Tạo mật khẩu ngẫu nhiên**), rồi **Tạo tài khoản**. Hệ thống tự cấp mã (`NV007`) và tên đăng nhập (`an.nv007`) và hiện "Đã tạo nhân viên NV007 · Tên đăng nhập: …". **Mật khẩu không hiện lại sau khi rời trang**: bấm **Sao chép tên đăng nhập** hoặc **Sao chép cả mật khẩu** và gửi cho nhân viên ngay.
2. **Đặt lại mật khẩu** (nút trên dòng nhân viên) khi nhân viên quên: mọi phiên đang mở của người đó bị đăng xuất.
3. **Khóa** khi nhân viên nghỉ việc (bấm **Khóa**, rồi bấm lần nữa "Bấm lần nữa để khóa" để xác nhận): không đăng nhập được nữa, phiên đang mở bị đăng xuất ngay. **Mở khóa** lại được. Có thêm nút **Sửa tên**.
4. **Đăng xuất từ xa** một phiên lạ: bấm **Phiên đang mở (n)** trên dòng nhân viên để xem các phiên (giờ đăng nhập, hạn, thiết bị), rồi bấm **Đăng xuất** ở phiên cần thu hồi.

Mã nhân viên không dùng lại, kể cả khi đã khóa.

**Mật khẩu được giao phải đổi ở lần đăng nhập đầu.** Sau khi thêm nhân viên hoặc đặt lại mật khẩu, người đó đăng nhập sẽ tới màn **Đặt mật khẩu mới** và chưa vào được trang quản trị cho tới khi bấm **Lưu mật khẩu** (mật khẩu mới phải khác mật khẩu được giao). Admin đầu tiên do seed tạo cũng vậy. Tài khoản đã có từ trước không bị bắt đổi; lệnh `reset_admin_password` cũng không, vì người chạy lệnh tự gõ mật khẩu.

### Biến môi trường mới

Khai báo ở `backend/.env` (máy dev) và `.env` trên server. Danh sách đầy đủ kèm mặc định: [docs/booking-engine-api.md](docs/booking-engine-api.md) mục 6.

| Biến | Dùng cho | Ghi chú |
|---|---|---|
| `FIRST_ADMIN_PHONE` | SĐT Admin đầu tiên (thay `FIRST_ADMIN_EMAIL`) | Link dev: `0912345678`. **Production: SĐT thật, phải có trong `.env` trước khi deploy** (thiếu → migration dừng, API không lên) |
| `FIRST_ADMIN_PASSWORD` | Mật khẩu Admin đầu tiên (mẫu `Admin@12345`) | Chỉ dùng khi **chưa có Admin**; không bao giờ ghi đè mật khẩu đã có. Đăng nhập lần đầu phải đặt mật khẩu mới. Production từ chối mật khẩu mẫu hoặc yếu. **Secret** |
| `OTP_TEST_MODE` | Hiện mã OTP trên màn hình khi chưa có Zalo | Chỉ máy dev và link dev. `true` + `ENV=production` → API không khởi động |
| `ADMIN_SESSION_IDLE_DAYS` (T-077) | `30` | Phiên Admin/nhân viên hết hạn sau N ngày không dùng. **Thay `ADMIN_SESSION_HOURS`** (đã bỏ khỏi code; còn trong `.env` thì bị bỏ qua, nên xóa đi) |
| `REFRESH_TOKEN_DAYS` (T-077) | `30` | Hạn refresh token của khách (trước đây 14). Đang đặt 14 trong `.env` thì đổi hoặc xóa dòng đó |
| `ZALO_APP_ID`, `ZALO_SECRET_KEY`, `ZALO_REFRESH_TOKEN`, `ZALO_TEMPLATE_OTP` | Gửi OTP qua Zalo | **Chưa dùng được** (làm sau). Secret |
| `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM_NAME` | Gửi mã quên mật khẩu và xác minh email từ Gmail của sân | Để trống thì tắt. `SMTP_PASSWORD` là **mật khẩu ứng dụng** Google, không phải mật khẩu Gmail. Xem mục "Quên mật khẩu bằng mã qua email". **Secret** |
| `SMTP_HOST`, `SMTP_PORT` | `smtp.gmail.com`, `587` | 587 = STARTTLS (bắt buộc mã hóa), 465 = TLS ngay từ đầu |
| `EMAIL_MAX_PER_DAY`, `OTP_MAX_PER_DAY`, `EMAIL_OTP_TTL_MINUTES` | `400`, `10`, `10` | Trần số thư mỗi 24 giờ của cả web (Gmail thường khoảng 500), trần số mã quên mật khẩu mỗi 24 giờ của một SĐT, và hạn của mã |
| `GOOGLE_CLIENT_ID` | Đăng nhập Google (backend) | Để trống thì nút Google hiện "đang được cấu hình" |
| `NEXT_PUBLIC_GOOGLE_CLIENT_ID` | Nút Google (frontend) | Client ID là thông tin công khai. Deploy lấy từ biến repo `GOOGLE_CLIENT_ID` (Settings → Secrets and variables → Variables), build vào image web |

Các hạn mức (số lần sai, thời gian khóa, hạn OTP…) có mặc định hợp lý; chỉ đổi khi cần, xem bảng ở tài liệu API.

### Thử OTP khi chưa có Zalo (`OTP_TEST_MODE`)

Đặt `OTP_TEST_MODE=true` trong `backend/.env` rồi chạy lại API.

- **Khách** (đặt online, xác minh SĐT, quên mật khẩu, và đăng ký từ T-021): sau khi bấm **Gửi mã**, màn hình hiện hộp vàng **"Mã thử (chỉ link dev): 123456"**. Nhập mã đó vào 6 ô rồi bấm **Xác nhận**.
- **Mã đi qua email** (quên mật khẩu chọn Email, xác minh email hồ sơ): đã dán `SMTP_USER` và `SMTP_PASSWORD` thì thư được gửi thật và màn hình **không** hiện mã thử nữa, hãy đọc mã trong hộp thư. Chưa dán thì vẫn hiện như trên. Mã tới số điện thoại luôn hiện.
- **Admin/nhân viên quên mật khẩu:** mã tới số điện thoại **cũng hiện** trên màn hình như khách (quyết định 02/12, vì chưa có Zalo). Mã còn được ghi vào log API, SĐT đã che:
  - Máy dev: terminal đang chạy `uvicorn` / `npm run dev`.
  - Link dev: `docker compose -p caulong-dev logs api --tail 50` trên VPS.
- `OTP_TEST_MODE=false` (mặc định): mã không bao giờ xuất hiện trong response hay log.

Thử đặt online trên máy dev (thay bước 3 của mục "Thử trên máy dev" phía trên): chọn ô, nhập họ tên + SĐT, bấm **Gửi mã**, nhập mã thử, rồi mới xác nhận đặt. Đã đăng nhập khách có SĐT xác minh thì bỏ qua bước OTP.

> Khi chưa có Zalo, **production không bật được đặt online** (thiếu kênh OTP). Quên mật khẩu chỉ chạy khi đã cấu hình gửi email (mục dưới); chưa có cả hai thì hiện "Chức năng quên mật khẩu đang tạm ngưng. Vui lòng liên hệ chủ sân." Từ T-021, đăng ký tài khoản cũng hiện "Đăng ký tài khoản đang tạm ngưng. Vui lòng liên hệ quầy." Production chỉ đặt tại quầy cho tới khi Zalo xong.

### Quên mật khẩu bằng mã qua email

Khách nhập SĐT, rồi chọn nhận mã qua **Email** hay **Số điện thoại**. Bước chọn chỉ hiện khi web gửi được qua cả hai: đã nối Zalo và có Gmail, hoặc link dev bật `OTP_TEST_MODE`. Production hiện chỉ có email nên khách nhập SĐT là gửi mã luôn. Chọn cách nào thì chỉ gửi cách đó.

Mã qua email (6 số, hạn 10 phút) gửi tới email **đã xác minh** trong Hồ sơ của tôi, không có thì tới email của Google đang liên kết. Mọi SĐT nhận cùng một trả lời, kể cả khi không có tài khoản hoặc chưa có email.

- **Bật:** đăng nhập Gmail của sân, bật xác minh 2 bước, tạo **mật khẩu ứng dụng**, rồi dán `SMTP_USER` và `SMTP_PASSWORD` vào `.env` trên server (không gửi qua chat, không ghi vào repo) và khởi động lại **cả API và worker**. VPS phải mở cổng ra 587 hoặc 465.
- **Thứ tự khi lên bản:** cho bản mới chạy hẳn trước, rồi mới dán `SMTP_*`. API bản cũ mà nhận mã qua email thì ghi nhầm là đã xác minh SĐT.
- **Lùi về bản cũ** (bản chưa có phần này), làm đúng thứ tự:
  1. Xóa `SMTP_USER`, `SMTP_PASSWORD` trong `.env`, khởi động lại API và worker.
  2. Chạy trên DB của môi trường đó: `DELETE FROM otp_codes WHERE email IS NOT NULL;` và `UPDATE customer SET email_verified_at = NULL;`
  3. Lùi bản. Hội viên phải xác minh email lại khi lên bản mới. Bỏ bước 2 thì email đổi trong lúc chạy bản cũ vẫn bị coi là đã xác minh.
- **Hội viên bị người khác vào tài khoản:** Admin đặt lại mật khẩu ở màn Hội viên. Việc này đăng xuất mọi thiết bị và gỡ dấu xác minh email, nên email người kia đã gắn không nhận mã được nữa.
- **Không mở theo:** đăng ký, xác minh SĐT và đặt online vẫn cần Zalo hoặc chế độ thử. Đặt lại mật khẩu bằng email không tính là đã xác minh SĐT.
- **Admin, nhân viên** không nhận mã qua email: Admin đặt lại cho nhân viên, Admin dùng lệnh ở mục dưới.
- **Không gửi được:** xem log worker. "máy chủ thư từ chối đăng nhập" là sai mật khẩu ứng dụng; chạm `EMAIL_MAX_PER_DAY` thì log API có cảnh báo và ngừng gửi tới khi đủ 24 giờ. Log không có mã, địa chỉ đầy đủ hay mật khẩu.

### Cứu Admin khi quên mật khẩu

Khi chưa có Zalo, Admin không tự đặt lại được. Chạy trên VPS, trong thư mục compose của môi trường (`/opt/caulong-dev` hoặc `/opt/caulong`):

```bash
docker compose -p caulong-dev exec api python -m app.scripts.reset_admin_password   # link dev
docker compose -p caulong     exec api python -m app.scripts.reset_admin_password   # production
```

Lệnh hỏi mật khẩu mới hai lần (gõ không hiện trên màn hình; **không** truyền mật khẩu qua tham số dòng lệnh; mật khẩu phải đạt quy tắc: ≥ 8 ký tự, 1 chữ in hoa, 1 chữ số hoặc ký tự đặc biệt). Có một Admin thì dùng luôn, nhiều Admin thì hỏi SĐT. Xong: mọi phiên đăng nhập bị đăng xuất, tài khoản được mở khóa, thao tác ghi vào nhật ký. Lệnh không in mật khẩu. Chỉ người có quyền SSH vào VPS chạy được. Máy dev không dùng Docker: `cd backend; .venv\Scripts\python -m app.scripts.reset_admin_password`.

### Lên T-013: việc phải làm trước khi deploy

| Việc | Vì sao |
|---|---|
| Ghi `FIRST_ADMIN_PHONE` vào `.env` của server **trước** deploy | Admin cũ đăng nhập bằng email, chưa có SĐT. Migration gán SĐT này cho Admin cũ; thiếu hoặc sai thì dừng, API không lên. Mật khẩu cũ giữ nguyên |
| Production: **không** bật `OTP_TEST_MODE` | Bật cùng `ENV=production` thì API không khởi động |
| Link dev: `OTP_TEST_MODE=true`, `GOOGLE_CLIENT_ID` | Để thử OTP và Google |
| Đặt biến repo `GOOGLE_CLIENT_ID` | `cd.yml` build vào image web |
| Sau deploy dev: kiểm `0912345678` + mật khẩu cũ và `nv001` + mật khẩu cũ của "Tài khoản tại máy" | "Tài khoản tại máy" hiện tại được đổi thành nhân viên `NV001` / `nv001` |

Sau khi lên T-013, route cũ `/auth/login` và `/admin/users` bị gỡ (trả 404); `UserOut` không còn `email`.

## Mã đặt sân: một lượt đặt một mã (T-019)

> Đã có trong `dev` (PR #23, `993b27c`); đối chiếu với code backend `be/T-019-ma-chung` @ `f0a1471`. Tên nút chưa kiểm trên giao diện. Thay đổi này **đổi contract API**: backend và frontend lên cùng đợt.

- Mỗi lần khách đặt online, hoặc nhân viên bấm **Đặt sân** ở quầy, tạo **một đơn** có mã `BK-YYYYMMDD-NNN`. Dãy số NNN chung với mã sự kiện, không dùng lại.
- Mỗi **khối** (một sân × khoảng giờ liền nhau) trong đơn có mã con `{mã đơn}-01`, `-02`… Ví dụ khách đặt Sân 2 và Sân 3, mỗi sân hai khoảng giờ: **một** mã đơn, bốn khối `-01` đến `-04`.
- **Khách chỉ thấy mã đơn.** Nội dung chuyển khoản vẫn là `BK` + 11 số (mã đơn bỏ dấu gạch) nên cấu hình SePay không đổi.
- **Quầy:** lịch hiện mã đơn trên khối, chi tiết khối hiện thêm mã con. Thu tiền và "Không thu được" vẫn theo từng khối. Đơn còn từ 2 khối chưa thanh toán thì có thể **thu cả đơn** bằng tiền mặt. Ô tìm mã và `/tra-cuu` nhận cả mã đơn lẫn mã con.
- Một lần đặt ở quầy chọn được nhiều khối trong ngày hôm nay (nhiều sân, nhiều khoảng giờ); chỉ cần một khối trùng lịch là **không khối nào được tạo**.
- **Dữ liệu trên dev:** mỗi booking cũ thành một đơn, mã đơn giữ mã cũ, booking nhận `-01`. Lượt thanh toán đang chờ tại lúc migrate bị cho hết hạn. Hạ cấp (downgrade) chỉ chạy được khi chưa có đơn nào từ 2 khối trở lên.
- **Migration:** `5b98d354dd77`, nối sau `dad220bfc992` (T-016); chuỗi `a3d81f5c2b6e` → `dad220bfc992` → `5b98d354dd77` chỉ có một head.

API: [docs/booking-engine-api.md](docs/booking-engine-api.md) mục 5.1.

## Hội viên và khu hội viên (T-015, T-016, T-017, T-018, T-020)

> Tất cả phần dưới đã có trong `dev` (PR #21 `c288d08`, rồi PR #23 `993b27c` gồm khu hội viên T-016 và chỉnh T-020), đối chiếu với code. Tên trang và nút của khu hội viên chưa kiểm trên giao diện. Chưa có gì trong `main`/production.

### Màn Hội viên (quản trị)

Vào `/admin/hoi-vien` (menu "Hội viên", Admin và nhân viên) để tra, thêm, sửa hội viên và tạo hồ sơ tạm.

| Việc | Admin | Nhân viên |
|---|:-:|:-:|
| Xem danh sách, **Xem chi tiết** | ✔ | ✔ |
| **Thêm hội viên**, **Tạo hồ sơ tạm**, **Sửa** họ tên / giới tính / Hạng / vợt | ✔ | ✔ |
| Đổi **Trạng thái** Hoạt động / Ngừng | ✔ | ✘ (ô bị khóa, ghi "Chỉ Admin được đổi trạng thái.") |
| **Danh mục vợt** (thêm, sửa tên, ẩn / hiện, xóa) | ✔ | ✘ |

- **Hội viên** có Mã HV (`HV0031`, tự cấp khi lưu, không dùng lại), Hạng và Trạng thái. **Hồ sơ tạm** chỉ có họ tên, giới tính, SĐT; sửa được họ tên và giới tính.
- **Hạng** là trình độ chơi, 8 bậc: Yếu · Trung bình yếu · Trung bình - · Trung bình · Trung bình + · Khá · Bán chuyên · Chuyên nghiệp. Có thể để **Chưa xếp hạng**.
- **Không đổi được SĐT** của hồ sơ. Nhập sai SĐT thì phải tạo hồ sơ mới.
- **SĐT đang là hồ sơ tạm** mà bấm Thêm hội viên: màn báo "Số điện thoại đã có hồ sơ tạm: {Họ tên} (tạo dd/mm/yyyy)" dưới ô SĐT và **không** thêm hội viên (người dùng chốt 31/10; bản đầu có nút "Nâng thành hội viên", T-020 đã gỡ). Hồ sơ tạm thành hội viên khi chính chủ SĐT xác minh OTP (T-021, bên dưới), hoặc qua phòng chơi: được thêm vào phòng, được quầy mở phòng, hay ra sân khi trận bắt đầu.
- **Ngừng:** hội viên Ngừng **vẫn đặt được** sân tại quầy (popup Chọn hội viên hiện nhãn "Ngừng"), nhưng **tài khoản web bị khóa**: không đăng nhập, không vào khu hội viên. Bấm lại Hoạt động thì mở.
- **Tìm** theo Mã HV / tên / SĐT. Lọc theo Loại (Tất cả / Hội viên / Hồ sơ tạm), Trạng thái, Hạng, Vợt. Cột **Số lần đặt** sắp xếp được; mặc định hồ sơ mới nhất trước. Có chọn số dòng mỗi trang.
- **Số lần đặt** là số booking (quầy và online) của hồ sơ; **chưa tính vé sự kiện**.
- **Xem chi tiết** mở ngăn bên phải: giới tính, SĐT đầy đủ, vợt, ngày tạo, số lần đặt, tổng giờ, 5 lần đặt gần nhất. Mỗi lần xem được ghi vào nhật ký.
- Màn hiện SĐT **đầy đủ** (không che) cho cả Admin lẫn nhân viên.
- **Hai máy cùng sửa một hội viên:** máy lưu sau nhận "Hội viên này vừa được cập nhật ở máy khác. Tải lại để xem bản mới nhất." kèm nút **Tải lại**, không ghi đè. Hội viên tự sửa ở khu hội viên cũng tính (dùng chung số phiên bản).
- Bấm **Lưu** hai lần liên tiếp (hoặc tự thử lại khi mạng chậm) không tạo hội viên thứ hai: giao diện gửi `Idempotency-Key` cho mỗi lần Thêm hội viên / Tạo hồ sơ tạm.

### Tài khoản hội viên do sân tạo

Quầy thêm hội viên thì hệ thống tạo luôn tài khoản web cho SĐT đó, nếu chưa có:

1. Hội viên đăng nhập ở `/dang-nhap` bằng **SĐT** và mật khẩu ban đầu **là chính SĐT**.
2. Hệ thống đưa sang `/doi-mat-khau`, bắt đặt mật khẩu mới (không được trùng SĐT) trước khi dùng tiếp.
3. **Trong 3 ngày** (`MEMBER_INITIAL_PASSWORD_DAYS`) phải đổi. Quá hạn thì không đăng nhập được bằng mật khẩu ban đầu nữa; hội viên bấm **Quên mật khẩu** và nhập mã OTP.
4. SĐT đã có tài khoản (khách tự đăng ký, Admin, nhân viên) thì **không đụng**, mật khẩu giữ nguyên.
5. **(T-026, đã vào `dev`)** `POST /members` trả thêm `account_created` (`true` = vừa tạo tài khoản, mật khẩu ban đầu là SĐT; `false` = SĐT đã có tài khoản) và `initial_password_expires_at` (hạn đổi, UTC; hiển thị theo giờ Việt Nam) để màn quầy báo cho nhân viên. Mật khẩu **không** nằm trong phản hồi, log hay nhật ký. Chi tiết: `docs/booking-engine-api.md` mục 12.3. Giao diện chưa kiểm.

Khách tự đăng ký ở `/dang-ky` là đường khác: xem "Đăng ký tài khoản = hội viên (T-021)" bên dưới.

**Dữ liệu có sẵn trước PR #21:** hội viên cũ chưa có tài khoản. Chạy một lần, chạy lại không sinh trùng:

```powershell
# máy dev (thư mục backend)
.venv\Scripts\python -m app.scripts.backfill_member_accounts

# server
docker compose -p caulong-dev exec api python -m app.scripts.backfill_member_accounts   # production: -p caulong
```

> Script bỏ qua khách do Host thêm vào phòng chơi (nguồn "Host thêm"): số đó do Host gõ, chưa ai xác nhận.
>
> **Cẩn thận:** script **vẫn tạo tài khoản** (mật khẩu ban đầu là SĐT) cho khách Admin / nhân viên thêm vào phòng chơi và khách đặt ở quầy đã ra sân. Những người này cố ý chưa có tài khoản, nhưng mang nguồn "Quầy" như hội viên thêm ở màn Hội viên nên script không phân biệt được.
>
> Không có bước nào chạy script này tự động khi deploy. RELEASE quyết định chạy khi lên dev / production.

### Khu hội viên trên web (T-016)

Khu `/hoi-vien` dành cho khách đã đăng nhập **và là hội viên**. Từ T-016 có "Hồ sơ của tôi" (`/hoi-vien/ho-so`); T-017 và T-018 thêm Tổng quan, Đặt sân, Danh sách sân, phòng chơi và Lịch sử thanh toán (mục "Tổng quan, phòng chơi, Lịch sử thanh toán" bên dưới). Trang `/hoi-vien/video-ky-luc` có trong mã nguồn nhưng chưa có API và chưa được kiểm.

- **Ai vào được:** tài khoản khách có SĐT trùng SĐT của một **hội viên** (hồ sơ tạm không tính), và SĐT đó là tài khoản do sân tạo **hoặc** đã xác minh bằng OTP. Hệ thống không lưu liên kết riêng mà so SĐT; vì SĐT hồ sơ không đổi được nên liên kết ổn định.
- Khách đăng ký không OTP (tài khoản đời cũ) bằng SĐT của hội viên mà chưa xác minh OTP → chưa vào được (báo "Bạn chưa là hội viên."). Xác minh SĐT trong `/tai-khoan` rồi vào lại. Từ T-021, ai xác minh SĐT cũng tự là hội viên (bên dưới).
- Khách thường (không phải hội viên) giữ `/tai-khoan`. Admin / nhân viên không vào khu này.
- **Hồ sơ của tôi:** hội viên tự sửa Họ tên, Biệt danh (≤ 20 ký tự), Email (không bắt buộc, không trùng người khác, chỉ để liên hệ), Trình độ (= Hạng), Vợt, công tắc "Hiện trên Video & kỷ lục" (mặc định Bật: hội viên khác và màn hình TV tại sân thấy tên; tắt thì là "Hội viên ẩn danh"), và đổi / xóa **ảnh đại diện** (JPG, PNG, WebP, tối đa 5 MB, cắt vuông).
- SĐT hiển thị đầy đủ và **khóa**: muốn đổi SĐT, liên hệ quầy. (Hiện quầy cũng chưa đổi được SĐT hồ sơ.)
- Hai nơi sửa cùng lúc (hai tab, hoặc hội viên và quầy): nơi lưu sau nhận lỗi "vừa được cập nhật ở nơi khác" và không ghi đè. Quầy và hội viên dùng chung số phiên bản (từ T-020).
- Đổi Họ tên thì tên khách trên booking, vé và lượt thanh toán của hồ sơ đổi theo.

Biến mới: `AVATAR_MAX_BYTES` (mặc định 5242880 = 5 MB, đã có trong `backend/.env.example`). T-016 thêm gói `pillow` và `python-multipart`: **phải build lại image backend**. Ảnh lưu trong Postgres (khoảng vài chục KB mỗi hội viên), nên sao lưu DB lớn hơn một chút. Reverse proxy phía trước (Caddy, Next rewrite) phải cho thân request tới khoảng 5,06 MB trên đường tải ảnh.

### Tổng quan, phòng chơi, Lịch sử thanh toán (T-017, T-018)

Các trang của khu hội viên (đã vào `dev`; tên trang đối chiếu theo `frontend/src/app/hoi-vien/`, nội dung màn chưa kiểm):

| Trang | Dùng để | API (`/api/v1/member-area`) |
|---|---|---|
| `/hoi-vien` | Tổng quan: lời chào, lịch chơi hôm nay và sắp tới (tối đa 4), thông báo | `GET /overview`, `GET /notifications` |
| `/hoi-vien/dat-san` | Đặt sân khi đã là hội viên, không nhập lại họ tên, SĐT, OTP | `POST /web/booking/checkouts` với `as_member: true` |
| `/hoi-vien/danh-sach-san` | Danh sách phòng chơi hôm nay: xin vào, nhận lời mời | `GET /rooms` |
| `/hoi-vien/phong/{id}` | Phòng: thành viên, mời, duyệt, bốc đội, nhập tỉ số, lịch sử trận, xếp hạng | `/rooms/{id}/…` |
| `/hoi-vien/lich-su-thanh-toan` | Các khoản đã thanh toán theo tháng, mở hóa đơn | `GET /payments`, `GET /payments/{code}` |

- **Phòng chơi:** mỗi khối booking (mã con) có một phòng cho tối đa **8 người**. Host là người đặt, phải là hội viên Hoạt động có tài khoản web (booking của khách chưa có hồ sơ không tạo phòng). Host duyệt người xin vào, mời bằng SĐT đầy đủ, mời ra, chuyển Host. Giao diện hỏi lại phòng mỗi 5 giây bằng `ETag`.
- **Trận:** Host chọn thể thức (2v2 hoặc 1v1), server bốc đội ngẫu nhiên (ưu tiên người chờ lâu), bắt đầu được từ 15 phút trước giờ, tỉ số nhập **một lần** (0–99, không hòa) rồi vào Lịch sử trận và Xếp hạng. Phòng tự khóa sau giờ kết thúc 10 phút.
- **Thông báo** của hội viên (được mời, xin vào, được duyệt, bị mời ra, thành Host mới) nằm trong hộp thư của khu hội viên; chưa gửi Zalo.
- **Lịch sử thanh toán:** chỉ khoản **Đã thanh toán**, tính theo tháng thanh toán (giờ Việt Nam); khách chỉ thấy **mã đơn**, không thấy mã con.
- **Worker bắt buộc chạy bản mới:** hai job `play_rooms_tick` (mỗi phút: tạo phòng còn thiếu cho booking hôm nay và ngày mai, đóng phòng quá giờ) và `purge_member_notifications` (hằng ngày 03:40). Thiếu worker thì phòng không đóng đúng giờ. Không biến môi trường hay gói mới. Migration `0cbf30ad5193` tạo bảng phòng chơi và thông báo, không backfill dữ liệu.
- **Host tự xếp đội hình (T-027, đã vào `dev`):** thay cho Bốc, Host chọn tay đội A và đội B (đủ 2 người mỗi đội ở 2v2, 1 người ở 1v1) rồi lưu; trận vào trạng thái "đã bốc" như kết quả Bốc, và vẫn bắt đầu bằng "Bắt đầu trận". Không đổi thứ tự chờ của ai. API `PUT /member-area/rooms/{id}/lineup`, lỗi `E-ROOM-12`.
- Chi tiết endpoint, mã lỗi `E-ROOM-1…12`, quy tắc bốc: `docs/booking-engine-api.md` mục 13.

### Lịch sử chơi và Bảng xếp hạng tốc độ (T-029, T-030)

> Đã vào `dev`. Tên trang và nút chưa được kiểm trên giao diện nên không ghi ở đây.

- **Lịch sử chơi (T-029):** `GET /member-area/play-history?month=YYYY-MM` trả các buổi hội viên đã chơi ít nhất một trận trong tháng (ngày chơi giờ VN), kèm số trận, thắng, thua. Chỉ tính trận đã kết thúc. Dùng lại dữ liệu phòng chơi, không migration.
- **Bảng xếp hạng tốc độ (T-030 giai đoạn A):** `GET /member-area/speed-ranking?period=week|month|year` trả top 10 cú đập nhanh nhất trong kỳ và hạng của chính mình. Hội viên tắt "Hiện trên video & kỷ lục" hiện là "Hội viên ẩn danh". Hội viên Ngừng không vào bảng. `record_kmh` trong `GET /member-area/me` nay là kỷ lục mọi thời gian. Module backend mới `records`, bảng `speed_record` (migration `ee7aaa89b694`).
- **Chưa có cách ghi số đo thật** (giai đoạn A chỉ đọc). Để thử trên máy dev, nạp số đo giả: `cd backend; .venv\Scripts\python -m app.modules.records.seed_demo` (xóa bằng `--clear`). Lệnh từ chối chạy khi `ENV=production`; biến tên là `ENV`, không phải `APP_ENV`.
- **Số đo nhập tay và duyệt (T-047, đã vào `dev`):** Admin nhập, sửa, xóa số đo tốc độ của hội viên (có thể gắn sân và video). Hội viên bấm "Gửi cú đập" để tự gửi số đo; số này **chờ Admin duyệt**, chưa tính vào bảng xếp hạng, kỷ lục hay "Video & kỷ lục". Duyệt hoặc từ chối (phải có lý do) thì hội viên nhận thông báo. Hội viên gửi tối đa 5 lượt hợp lệ mỗi 24 giờ. Số đo từ máy đo không sửa hay xóa được. Cần chạy migration `5b7e2c9d41a3` trên server.
- **Video kỷ lục (T-046, đã vào `dev`):** Admin gắn link YouTube hoặc file `.mp4` / `.webm` (https) vào số đo; hệ thống **không tải file lên**. Hội viên xem ở trang Video & kỷ lục. Nếu sau này thêm `Content-Security-Policy`, phải cho phép `https://www.youtube-nocookie.com` (khung nhúng), `https://i.ytimg.com` (ảnh bìa) và host của file video.
- **Danh sách sân: tìm theo mã booking, hiện phòng đã kết thúc (T-054, đã vào `dev`):** hội viên nhập **đủ** mã đơn (`BK-20261106-001`) hoặc mã con (`BK-20261106-001-02`) để tìm phòng, kể cả của người khác và ngày khác; không tìm theo tên, SĐT hay một phần mã. Mã sai hoặc phòng không xem được đều ra kết quả rỗng, không báo lý do. Giới hạn 30 lượt tìm mỗi phút mỗi tài khoản. Phòng đã đóng hoặc đã hủy hiện nhãn "Đã kết thúc", không xin vào; **chỉ người từng ở trong phòng mới xem được** (chỉ đọc), người ngoài nhận "không tìm thấy" (đổi quy tắc so với T-017). Thẻ phòng không hiện mã booking. Cần T-052 lên `dev` trước hoặc cùng.
- **Bảng xếp hạng theo từng cú đập (T-053, đã vào `dev`):** mỗi **cú đập** một hạng, không còn mỗi hội viên một dòng: một người đạt cả top 3 thì vẫn hiện cả ba bậc. Bằng km/h thì cú đo sớm hơn xếp trên; không đồng hạng. Mỗi dòng ghi sân của cú đó, và API trả thêm tổng số cú trong kỳ. Người ẩn danh vẫn ẩn tên ở mọi bậc. Không đổi DB.
- **Video & kỷ lục thành dòng thời gian phá kỷ lục (T-048, đã vào `dev`):** API `GET /member-area/record-breaks` trả các lần phá kỷ lục của cả cụm, mới nhất trước, kèm số km/h hơn kỷ lục trước, số ngày giữ kỷ lục và video (nếu có). Nhãn "Kỷ lục ngày dd/mm" lấy theo **ngày dán link video**, không phải ngày đo. Màn này hiện **họ tên thật** kèm biệt danh của người đã bật "Hiện trên Video & kỷ lục" (hoặc của chính mình); Tổng quan và Bảng xếp hạng vẫn chỉ hiện biệt danh. Người ẩn danh hiện "Hội viên ẩn danh". Cần chạy migration `a4c91e7d2f58` (thêm cột `video_set_at`). Từ nhánh `feat/tv-ranking` (chưa vào `dev`): xem theo Tuần / Tháng / Năm (có kỳ trước / sau) thì mỗi kỳ là một chuỗi kỷ lục riêng, cú đầu của kỳ là mốc đầu; "Mọi thời gian" như cũ.
- **Bảng xếp hạng bấm xem video (T-049, đã vào `dev`):** mỗi dòng top 10 và dòng "Hạng của tôi" kèm video của đúng số đo xếp hạng trong kỳ; không có video thì không có gì để bấm. Người ẩn danh vẫn có video, tên vẫn ẩn. Không đổi DB.
- **Thay đổi ngoài nhóm từ nhánh `fix/ui-ux` (đã vào `dev`, không có spec):** (1) **Ngày sinh hội viên** (`birth_date`): quầy thêm hoặc sửa ở màn Hội viên (hồ sơ tạm không có), hội viên tự nhập ở hồ sơ; từ 1900 đến hôm nay. (2) **Lịch sử chơi chọn khoảng ngày** (`?from&to`, tối đa 1 năm) và ô tìm sân (lọc trên máy). (3) **Thẻ kỷ lục có thắng/thua** (`play_stats` ở `record-breaks`): tổng trận thắng/thua mọi thời gian của người phá kỷ lục, `null` nếu ẩn danh. Có 3 migration nối liền (`b34da28b29f8`, `8eb2eb8e8727`, `a3d9cdb7c461`; hai cái sau bù nhau). Chi tiết: `docs/booking-engine-api.md` mục 12.3, 12.6, 13.4, 13.5, 13.8.
- **Theo dõi sân (T-069, backend xong, chưa vào `dev`):** trang quản trị `/admin/theo-doi-san` (menu "Theo dõi sân"), **chỉ xem**. Mỗi sân một hàng, trong hàng là các phòng chơi của ngày đang xem: giờ, trạng thái (Sắp tới, Đang chơi, Đã kết thúc, Booking đã hủy), Host, số người, thể thức, khoảng hạng, trận đang đánh hoặc trận gần nhất kèm tỉ số. Bấm phòng xem thành viên, mọi trận và bảng xếp hạng phòng. Hôm nay tự tải lại mỗi 10 giây; có thể xem ngày khác (trong ±1 năm). Người xem thấy **tên thật, biệt danh, mã HV, kể cả hội viên đã ẩn danh; không có SĐT**. Quyền mới `play_rooms.monitor`: Admin có, Nhân viên mặc định **không**, Admin bật ở tab Phân quyền. API: `GET /api/v1/play-rooms/admin/day` và `/admin/rooms/{room_id}`.
- Chi tiết: `docs/booking-engine-api.md` mục 13.5, 13.6, 13.7, 13.8 và 13.9.

### Đăng ký tài khoản = hội viên (T-021)

> Đã vào `dev` (PR #24). Đối chiếu với code backend `dev`. Giao diện `/dang-ky` mới chưa bàn giao nên chưa kiểm tên nút.

**Quy tắc:** tài khoản web có SĐT **đã xác minh bằng OTP** là hội viên. Quầy vẫn tạo hội viên (kèm tài khoản) như trên; hai đường cùng tồn tại.

| Khách làm gì | Kết quả |
|---|---|
| Đăng ký ở `/dang-ky` | Hai bước: nhập họ tên, SĐT, mật khẩu → nhận mã OTP → nhập mã. Mã đúng thì tạo tài khoản **và** hồ sơ hội viên cùng lúc, đăng nhập luôn, vào `/hoi-vien` |
| SĐT đã có hồ sơ tạm (khách từng đặt ở quầy) | Hồ sơ tạm được **nâng lên hội viên**, giữ lịch sử đặt sân và Họ tên cũ |
| Đã là hội viên của quầy tạo (có tài khoản) | Không tạo thêm, chỉ liên kết. Phải dùng Đăng nhập / Quên mật khẩu |
| Xác minh SĐT ở `/tai-khoan`, hoặc nhập OTP khi đặt online lúc đã đăng nhập, hoặc Quên mật khẩu | Cùng quy tắc: xác minh xong là hội viên |
| Hội viên đang **Ngừng** | Tài khoản bị khóa, báo "Tài khoản hội viên đang tạm ngừng. Vui lòng liên hệ quầy." |

- Hội viên tự đăng ký có Mã HV, **chưa xếp hạng**, Hoạt động. Màn Hội viên (quản trị) ghi nguồn **"Tự đăng ký online"**.
- Quầy thêm hội viên mà SĐT đang là hồ sơ tạm vẫn báo trùng (như trên); chỉ chính chủ SĐT xác minh OTP mới nâng được hồ sơ tạm.
- Tài khoản đời cũ tự đăng ký không OTP: người xác minh OTP số đó **thắng**; tài khoản cũ bị gỡ SĐT (và vô hiệu nếu không còn cách đăng nhập khác).
- `POST /auth/register` cũ (không OTP) trả 410: đã đóng.
- Khi deploy, migration `9738bbfe2eb7` **tự chạy backfill**: mọi tài khoản khách đang hoạt động đã xác minh SĐT mà chưa là hội viên sẽ thành hội viên. Đây khác với script `backfill_member_accounts` ở trên. Sau khi deploy, kiểm ở màn Hội viên: hội viên mới do backfill mang nguồn "Tự đăng ký online" (hiện là nhãn, chưa có bộ lọc theo nguồn).
- **Production chưa có Zalo:** `OTP_TEST_MODE` tắt, nên `/dang-ky` hiện "Đăng ký tài khoản đang tạm ngưng. Vui lòng liên hệ quầy." cho tới khi có kênh OTP. Link dev dùng `OTP_TEST_MODE=true`: mã hiện trên màn hình.
- Không có biến môi trường hay gói mới.

API, mã lỗi `E-MEM-*`, `E-HV-*`, `E-AUTH-25…32`: [docs/booking-engine-api.md](docs/booking-engine-api.md) mục 12 và 11.2.

## Máy đo tốc độ ShuttleTrack (MQTT và Redis)

ShuttleTrack là ứng dụng camera đo tốc độ cú đập, chạy ở máy riêng cạnh sân. Hai bên nói chuyện qua một broker MQTT và Redis; hợp đồng đầy đủ nằm ở `docs/MATCH-FLOW.md` của repo ShuttleTrack. Phía dự án này là module `backend/app/modules/device_link/`, **chỉ worker chạy** (API không mở kết nối nào). Đây là "giai đoạn B" của T-030: số đo nguồn **Máy đo**.

| Chiều | Kênh | Nội dung |
|---|---|---|
| Server → máy đo | MQTT `badminton/court/{mã sân}/match` (retained, QoS 1) | `match.start` khi Host bấm **Bắt đầu** trận trong phòng chơi: sân, thể thức (`singles` / `doubles`), id từng người (id hồ sơ hội viên), đầu sân (`A` = Đội A, `B` = Đội B) và vị trí `left` / `right` khi đánh đôi (theo thứ tự trong đội hình). `match.stop` khi trận hết: lưu tỉ số, phòng đóng, booking bị hủy hoặc đổi sân. |
| Máy đo → server | MQTT `badminton/court/{mã sân}/record` (QoS 1) | `shot.record`: cú đập vượt mốc kỷ lục, gửi **ngay** khi máy đo chấm xong (`clip_pending: true`). Có `player_id` thì thành số đo nguồn Máy đo, **đã duyệt**, gắn sân và giờ đập. Sau đó `shot.clip` (cùng `shot_id`, cùng topic) khi video cắt ghép đã tải lên: gắn link vào số đo đó, chỉ khi là `https` `.mp4` / `.webm` và số đo chưa có video; `clip: null` + `clip_error` thì chỉ ghi log. |
| Máy đo → server (chỉ demo) | MQTT `badminton/court/{mã sân}/record` (QoS 1) | `records.reset`: người vận hành ấn "Đặt lại đỉnh" trên ShuttleTrack. Chỉ khi `DEVICE_RECORD_RESET=true` (mặc định tắt, production không bật): số đo máy đo đã duyệt **hôm nay** của sân đó chuyển "bị từ chối" (lý do "Đặt lại kỷ lục từ máy đo (demo)", không xóa, giữ video), mốc kỷ lục trong Redis tính lại ngay. Tắt thì chỉ ghi log. |
| Server → trình duyệt | Websocket `/api/v1/member-area/records/live` (hội viên đã đăng nhập, Origin của web) | Số đo máy đo vừa ghi → `record.new`; video vừa gắn → `record.video`; mỗi tin kèm thẻ số đo đã ẩn danh theo người xem như Bảng xếp hạng. Worker phát qua kênh Redis `records:live` (chỉ `event` + `record_id`). Màn Bảng xếp hạng hiện popup "Chúc mừng … đã đạt … km/h", đóng popup và tải lại khi video có; màn Video & kỷ lục tải lại khi video có. Hết phiên → mã đóng `4401`, FE làm mới phiên rồi nối lại. |
| Trình duyệt → MinIO máy đo | `GET /api/v1/clips/{bucket}/{object}` | Phát video qua chính domain web (MinIO của máy đo chỉ `http`): chuyển tiếp có `Range`, chỉ bucket `CLIPS_BUCKET`, chỉ `.mp4` / `.webm`. |
| Máy đo → server | MQTT `badminton/court/{mã sân}/status` (retained) | Trạng thái sân phía máy đo (`idle`, `starting`, `running`, `error` kèm mã lỗi); lưu ở bảng `device_court`, ghi log. |
| Máy đo → server | MQTT `badminton/court/{mã sân}/video` (QoS 1) | `video.added`: một clip vừa tải lên bucket riêng (`play` = một phút trận đấu, `speed` = cú đập nhanh ±10 giây); `video.removed`: các clip máy đo đã xóa vì quá số lượng giữ. Lưu ở bảng `court_video`, xem mục "Xem lại video". |
| Server → máy đo | Redis `badminton:record:day\|week\|month\|year:…` | Mốc phải vượt của ngày, tuần (ISO), tháng, năm theo giờ VN = số đo cao nhất đã duyệt của kỳ (cùng điều kiện Bảng xếp hạng), `0` khi chưa có. Worker ghi mỗi phút, ngay sau mỗi số đo máy đo, và tạo sẵn khóa của kỳ sắp tới 10 phút trước khi kỳ bắt đầu. |

Quy tắc đã chốt (người dùng, 23/11):

- **Không có id người đánh thì không ghi nhận gì.** Cú đập `player_id = null` bị bỏ qua (chỉ ghi log). Hiện ShuttleTrack nêu đúng người ở trận **đơn**; ở trận **đôi** nó mới biết cặp nào đánh (`candidates`), nên số đo trận đôi chỉ có khi ShuttleTrack làm xong phần bám người chơi. Trận gửi sang mà không nêu tên ai (`players: []`) thì ShuttleTrack bỏ qua hẳn, không bám và không ghi hình.
- Tin của trận thử (`test: true`) luôn bị bỏ qua. Máy gửi lại cùng một cú (QoS 1) không tạo số đo thứ hai (`source_ref = "st:<shot_id>"`).
- Số đo máy đo không sửa, không xóa được ở màn Admin (E-REC-2, như cũ); ngoài 50 đến 500 km/h hoặc người đánh không phải hội viên Hoạt động thì không ghi.

Khách không có tài khoản vẫn ghi được: khách Host hoặc Admin thêm vào phòng đã là hội viên; người đặt sân ở quầy (hồ sơ tạm) có tên trong đội hình thì **lúc bắt đầu trận** thành hội viên trên cùng hồ sơ, cùng id, không tạo tài khoản. Nếu không nâng được (hết mã HV, lỗi DB) thì trận vẫn bắt đầu, API ghi cảnh báo `walk-in players not upgraded` kèm số phòng, cú đập của người đó trong trận này không ghi được, và trận sau thử lại.

Cách chạy: lệnh trận suy từ DB (trận `playing` của phòng còn mở, mỗi sân một trận) và so với lệnh đã phát ở bảng `device_court`; job `sync_device_courts` chạy mỗi 3 giây, chỉ coi là đã phát khi broker xác nhận. Worker giữ **một** kết nối với phiên lưu trên broker, nên cú đập gửi lúc worker tắt được broker giữ lại và giao khi worker lên; tin chỉ được xác nhận sau khi đã ghi DB.

### Biến môi trường (`backend/.env`; trên server: `.env` của từng môi trường)

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `MQTT_HOST` | trống | **Trống = tắt hẳn** (worker chạy như cũ). Đặt địa chỉ broker để bật. |
| `MQTT_PORT` | `1883` | |
| `MQTT_USERNAME`, `MQTT_PASSWORD` | trống | Tài khoản của server trên broker. `MQTT_PASSWORD` là **secret**, không ghi vào log. |
| `MQTT_TLS` | `false` | |
| `MQTT_TOPIC_PREFIX` | `badminton` | Phải trùng `live.mqtt.topic_prefix` của ShuttleTrack. |
| `MQTT_CLIENT_ID` | `caulong-server` | Mỗi worker một id. **Hai môi trường chung một broker phải khác id và khác prefix**, nếu không sẽ đá kết nối của nhau và nhận số đo của nhau. |
| `RECORD_MARK_PREFIX` | `badminton:record` | Phải trùng `live.redis.key_prefix` của ShuttleTrack. Mốc ghi vào Redis của `REDIS_URL` (db 0). |
| `CLIPS_ORIGIN` | trống | Địa chỉ MinIO của máy đo (`http://<máy chủ>:9000`). **Trống = tắt** route `/api/v1/clips/…` (404). Bucket phải cho đọc ẩn danh. ShuttleTrack đặt `live.minio.public_url = https://<domain web>/api/v1/clips`. |
| `CLIPS_BUCKET` | `badminton-clips` | Bucket video của máy đo; route chỉ phát bucket này. |

### Xem lại video của sân

Mục **Xem lại video** (khu hội viên `/hoi-vien/xem-lai-video`, khu quản trị `/admin/xem-lai-video`; module `backend/app/modules/court_videos/`): chọn **Trận đấu** hoặc **Cú đập nhanh**, ngày, sân, khung 30 phút. Các clip một phút của khung phát nối tiếp trên một thanh thời gian, không ghép file.

- Chỉ người đã đăng nhập xem được (hội viên, nhân viên, Admin); link file `/api/v1/court-videos/{id}/file` mở khi chưa đăng nhập trả 401. Không có quyền riêng trong tab Phân quyền.
- Bucket **không** mở công khai: API ký yêu cầu bằng tài khoản MinIO chỉ có `s3:GetObject` trên bucket này. Không dùng tài khoản root hay tài khoản ghi của máy đo.
- Máy đo tự xóa clip cũ (1000 clip mỗi loại mỗi sân, chỉnh ở ShuttleTrack); web xóa theo tin `video.removed`. Web không xóa file.

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `COURT_VIDEOS_ORIGIN` | trống | `http://<máy chủ MinIO>:9000`. Trống = danh sách vẫn có, file trả 404. |
| `COURT_VIDEOS_BUCKET` | `badminton-videos` | Phải trùng `live.library.bucket` của ShuttleTrack; tin của bucket khác bị bỏ. |
| `COURT_VIDEOS_ACCESS_KEY`, `COURT_VIDEOS_SECRET_KEY` | trống | Tài khoản MinIO chỉ đọc. `COURT_VIDEOS_SECRET_KEY` là **secret**. |

**Cần khi lên:** migration `b81d4f6a0c37` (chỉ thêm bảng `court_video`), các biến trên vào `.env`, khởi động lại API và worker. Worker phải chạy bản này **trước khi** bật thư viện video ở máy đo: tin gửi trước lúc worker đăng ký topic `video` không được giao lại.

Phía ShuttleTrack: mỗi luồng camera đặt **Mã sân** = mã sân ở đây (`S01`, …), bật MQTT tới cùng broker, và đọc Redis của môi trường này. Redis trong compose không mở cổng ra ngoài; máy ShuttleTrack ở nơi khác đọc qua đường hầm SSH (`deploy/prod/redis_tunnel.sh` của repo ShuttleTrack).

**Cần khi lên:** build lại image (thêm `paho-mqtt`), migration `7c2d5e9a41b6` (bảng `device_court`, không đụng bảng cũ), thêm các biến `MQTT_*` vào `.env`, **khởi động lại worker**. Chỉ chạy **một** worker có `MQTT_HOST`.

Đã thử trên máy dev (23/11): ShuttleTrack thật với video mẫu qua RTSP, Mosquitto, Redis; máy đo chạy trận đơn trên `S01` khoảng 1 giây sau khi worker phát lệnh, một cú 103 km/h thành số đo Máy đo của hội viên được nêu tên, bốn mốc Redis lên 103, trận hết thì máy đo dừng sau khoảng 1 giây. Chưa thử: trên link dev / production, camera thật, nhiều sân cùng lúc. Chưa làm: màn Admin xem trạng thái máy đo (dữ liệu đã có ở `device_court`).

## Màn hình TV (`/tv`)

Lấy link ở **Quản trị → Kỷ lục → Màn hình TV** (dạng `https://<domain web>/tv?ma=<mã>`), mở bằng trình duyệt trên tivi ở sân, bật toàn màn hình (F11) rồi để đó. Không đăng nhập, không cần bấm gì. Thiếu hoặc sai mã thì màn hình báo link không đúng.

- **Đổi mã** (link lọt ra ngoài): tăng `TV_LINK_VERSION` (mặc định `1`), rồi lấy link mới cho tivi. Trên server sửa ở `$DEPLOY_PATH/.env` và chạy `docker compose up -d api` (`restart` không đọc lại `.env`); máy dev sửa ở `backend/.env` và chạy lại API. Mã suy ra từ `SECRET_KEY` nên đổi `SECRET_KEY` cũng đổi mã.

- **Hiện gì:** thường trực là **Bảng xếp hạng** như khu hội viên (bục top 3 + hạng 4–10), vừa trọn một màn hình ngang hoặc dọc, không bấm được dòng nào. Chọn **Tuần / Tháng / Năm** và kỳ trước / sau bằng chuột hoặc điều khiển (phím mũi tên, Enter); mặc định Tháng, TV nhớ lựa chọn. Đang xem kỳ cũ mà 10 phút không ai bấm thì tự về kỳ hiện tại.
- **Cập nhật:** hỏi lại bảng mỗi 30 giây và khi có tin từ máy đo; hạng đổi thì dòng trượt tới chỗ mới. Mất mạng thì giữ bảng đang có.
- **Kỷ lục mới từ máy đo:** màn chúc mừng như khu hội viên, có video thì phát 4 lượt rồi quay về bảng. Video không về sau 60 giây thì tự đóng; video về muộn (cú đo trong 10 phút gần nhất) thì mở lại để phát, mỗi video một lần.
- **Riêng tư:** API `/api/v1/tv/*` luôn coi người xem là khách lạ (chi tiết: `docs/booking-engine-api.md` mục 13.8). Hội viên đang bật "Hiện trên Video & kỷ lục" (mặc định Bật) thì họ tên, ảnh, vợt, tỷ lệ thắng của họ ai có link cũng thấy.
- **Chạy nhiều ngày:** giữ màn hình sáng nếu trình duyệt cho phép, tự tải lại lúc 04:00 giờ Việt Nam để nhận bản mới.
- **Trình duyệt:** như các trang khác của web, cần Chrome / Edge 111 trở lên hoặc tương đương. Trình duyệt có sẵn trong tivi đời cũ thường cũ hơn; khi đó dùng đầu phát Android TV hoặc máy tính nhỏ cắm HDMI.
- **`TV_LIVE_MAX_CONNECTIONS`** (server: `$DEPLOY_PATH/.env`, máy dev: `backend/.env`; mặc định `20`): số màn hình TV nghe tin trực tiếp cùng lúc của mỗi tiến trình API; `TV_LIVE_MAX_PER_IP` (mặc định `5`): trong đó của một IP (các TV chung mạng của sân là một IP). Quá trần thì TV vẫn cập nhật bảng, chỉ không có màn chúc mừng.

## Thông báo đẩy Web Push (T-076, chưa vào `dev`)

Gửi thông báo lên màn hình khóa điện thoại: hội viên (sắp tới giờ chơi, buổi bị đổi hoặc hủy, đã ghi nhận thanh toán, phòng chơi) và nhân viên theo quyền (đặt online mới, đã nhận tiền QR, tiền về cần xử lý). Chỉ tới người **đã đăng nhập và bật thông báo trên máy đó**. Chi tiết API, sự kiện, payload: `docs/booking-engine-api.md` mục 14. Quyết định: ADR-015.

**Bật trên server (một lần, người cài server làm):**

| Bước | Lệnh / việc |
|---|---|
| 1. Sinh khóa VAPID, ghi thẳng vào `.env` (không in ra màn hình, không dán vào chat hay board) | Trong container backend: `python -m app.scripts.vapid_keys >> .env` |
| 2. Kiểm biến | Có hai dòng `VAPID_PUBLIC_KEY=` và `VAPID_PRIVATE_KEY=`. `VAPID_SUBJECT` tùy chọn (`mailto:…` hoặc URL web; trống thì lấy origin `https` đầu tiên trong `ALLOWED_ORIGINS`) |
| 3. Build lại image, **khởi động lại api và worker** | Image cần `pywebpush`; worker cần để nhận job và cron nhắc giờ mới. Chạy migration `1a4340b669f8` (tạo schema `push`) |
| 4. Kiểm | `GET /api/v1/push/config` trả `{"enabled": true, ...}`; đăng nhập, bấm **Bật thông báo trên máy này** rồi **Gửi thử** |

- Thiếu `VAPID_PUBLIC_KEY` hoặc `VAPID_PRIVATE_KEY` → `enabled = false`, **giao diện không hiện nút bật** (không lỗi).
- `VAPID_PRIVATE_KEY` là **secret**. **Đổi khóa thì mọi thiết bị phải bật lại.**
- Máy dev: đặt hai khóa trong `backend/.env`; test dùng khóa thử có sẵn trong `tests/conftest.py`.
- Nhắc giờ do cron `send_play_reminders` (mỗi 5 phút) chạy trong **worker**. Worker dừng thì không nhắc.
- Service worker `/sw.js` chỉ xử lý push, không cache; Caddy/Next phải trả `Cache-Control: no-cache, no-store, must-revalidate` và `Service-Worker-Allowed: /` cho `/sw.js` (RELEASE kiểm).
- **Hướng dẫn cho chủ sân và nhân viên (iPhone iOS 16.4+, Android):** [docs/huong-dan-bat-thong-bao.md](docs/huong-dan-bat-thong-bao.md).
- Chưa kiểm trên máy thật (iPhone, Android); chưa có thử nghiệm Safari. Khách không có tài khoản chưa nhận được gì (chờ Zalo, T-073).

## Cài web như một app (PWA, đã vào `dev`)

Khách và hội viên cài trang web lên điện thoại thành app riêng, mở toàn màn hình. Không cần cửa hàng ứng dụng.

| Việc | Cách làm |
|---|---|
| Android (Chrome, Edge) | Mở trang → menu → **Cài đặt ứng dụng** (hoặc "Thêm vào màn hình chính"). App có trong ngăn ứng dụng, mở không có thanh địa chỉ |
| iPhone (Safari) | Mở trang → nút **Chia sẻ** (Safari 26: nút **…** rồi **Chia sẻ**) → **Thêm vào MH chính** |

**Nút "Tải về" (lời mời cài, nhánh `feat/install-app`):**

- Thanh mời ở đáy trang khách và khu hội viên, chỉ trên điện thoại / máy tính bảng cảm ứng và khi chưa mở từ app. Không hiện ở quản trị, `/tv`, đăng nhập / đăng ký / mật khẩu, bước xác nhận và trang thanh toán; đang có thanh "Bạn đang chọn" hoặc thẻ "Đang giữ chỗ" thì ẩn.
- Android: trình duyệt có `beforeinstallprompt` thì nút mở hộp cài của máy, không có thì hiện hướng dẫn menu trình duyệt. iPhone / iPad: bảng 3 bước có hình theo Safari 26, Safari cũ, Chrome, iPad. Trong Zalo, Facebook, Instagram, TikTok: hướng dẫn mở bằng Safari / Chrome, có nút chép link.
- Bấm ✕, từ chối hộp cài hoặc đóng hướng dẫn: ẩn 14 ngày (`SNOOZE_MS` ở `frontend/src/lib/install.ts`). Android cài xong: không hiện nữa. Mở lại bất cứ lúc nào bằng **Tải app** trong menu tài khoản hội viên hoặc **Tải app về máy** ở chân trang.
- Không thêm service worker, không theo dõi khách; mốc ẩn chỉ lưu trên máy khách (`localStorage` `wk-install-off`).
- Chrome có thể chỉ bắn `beforeinstallprompt` sau khi khách đã chạm trang và xem khoảng 30 giây; trước đó nút hiện hướng dẫn menu.

- Manifest do `frontend/src/app/manifest.ts` sinh (kiểm: `<site>/manifest.webmanifest`): tên **"Đặt sân Chiến Thắng"**, tên dưới icon **"Chiến Thắng"**, `display: standalone`, dọc, màu thanh trạng thái và màn chờ `#234839` (xanh header).
- Icon sinh bằng code ở `/pwa-icon/{180,192,512,192-maskable,512-maskable}` (quả cầu lông trắng trên nền xanh), không có file ảnh trong repo.
- iPhone: thanh trạng thái `black-translucent`, trang vẽ dưới thanh trạng thái nên header chừa `env(safe-area-inset-top)`.
- **Chưa có service worker** (không cache dữ liệu đăng nhập, không chạy offline); cài được vẫn đủ điều kiện nhờ manifest. T-076 (Web Push) sẽ thêm service worker.
- Màn đăng nhập, đăng ký **ghim header web** nhưng **ẩn khi mở bằng app**.
- Chưa kiểm trên máy thật; chỉ đối chiếu code.

## Lệnh thường dùng

| Việc | Lệnh |
|---|---|
| Cài gói dev (làm trước khi chạy test, T-059) | `cd backend && pip install -e ".[dev]"`. **Bắt buộc cả với `pytest` thường:** `pyproject.toml` có `addopts = "--dist=loadfile"` của `pytest-xdist`, venv cũ chưa có gói này sẽ báo lỗi tham số ngay |
| Test backend | `cd backend && pytest` (tự dùng DB `<tên db>_test`, cần tạo trước) |
| Test backend nhanh (T-059) | `cd backend && pytest -q -n auto` (đã `pip install -e ".[dev]"` ở dòng trên). Mỗi worker `gwN` dùng DB riêng `<tên db>_gwN_test`, tự tạo nếu chưa có, nên user Postgres cần quyền `CREATEDB`. Mỗi file test chạy trọn trên một worker (`--dist=loadfile`). Máy ít RAM thì dùng `-n 2` |
| Test ở giờ giả (T-067) | `$env:TEST_FAKE_NOW="2026-11-10T23:59:30+07:00"; cd backend; pytest -q -n 2` (PowerShell). Cả bộ chạy từ mốc đó, giờ vẫn trôi; dùng để thử ranh nửa đêm, 19h. `time-machine` dời `datetime.now` / `time.time` (không dời `time.monotonic`), và DB test có `public.now()` lệch cùng độ lệch. Không đặt biến thì không đổi gì. Công cụ ở `backend/tests/fake_clock.py`; cần `pip install -e ".[dev]"` để có `time-machine`. Test migration (`…_mig_*`) không theo giờ giả |
| Lint backend | `ruff check . && ruff format .` |
| Tạo migration | `alembic revision --autogenerate -m "mô tả"` → **đọc lại file sinh ra** |
| Sinh type API cho FE | `cd frontend && npm run gen:api` (backend phải đang chạy) |
| Lint / build FE | `npm run lint` / `npm run build` |

## CI/CD (GitHub Actions)

**CI** – [.github/workflows/ci.yml](.github/workflows/ci.yml), chạy trên mọi PR và push lên `main` hoặc `dev`
(commit chỉ đổi `*.md`, `docs/**`, `.claude/**` thì bỏ qua → không chạy CI, không deploy):

| Job | Kiểm tra |
|---|---|
| Backend | **Lint và migration** (một job): ruff lint + format, `alembic upgrade head` trên DB mới, `alembic check` (model ↔ migration), downgrade → upgrade. **pytest** với Postgres thật chia **3 shard** theo file, mỗi shard `pytest -n 2`. Job tổng `Backend (lint, migrations, tests)` (id `backend`) chỉ xanh khi cả hai phần xanh: CD và quy tắc nhánh chỉ cần đợi job này |
| Frontend | ESLint, `next build` (gồm TypeScript) |
| API contract | Sinh lại `schema.d.ts` từ OpenAPI của backend, fail nếu lệch → nhắc chạy `npm run gen:api` |

**Không chạy lại pytest khi push lên `dev` (T-059).** CI của PR xanh đủ thì đóng dấu cây code (`git rev-parse HEAD^{tree}`) bằng artifact `tested-tree-<tree>` (giữ 2 ngày). Push lên `dev` có cùng cây code → bỏ pytest, vẫn chạy ruff và migration (dưới 1 phút). `dev` đã đổi giữa lúc PR chạy và lúc merge → cây khác, không có dấu → chạy đủ như cũ. **Push lên `main` (production) luôn chạy đủ bộ test.**

**CD** – [.github/workflows/cd.yml](.github/workflows/cd.yml), chạy khi CI trên `dev` hoặc `main` xanh (hoặc chạy tay):

| | CI xanh trên `dev` | CI xanh trên `main` |
|---|---|---|
| GitHub Environment | `dev` | `production` |
| Image tag | `dev-<commit>` + `dev` | `<commit>` + `latest` |
| `NEXT_PUBLIC_SITE_URL` build vào web | `DEV_SITE_URL` (mặc định https://chienthang-dev.superbai.vip) | `SITE_URL` |
| Thư mục server / compose project | `/opt/caulong-dev` (cố định) / `caulong-dev` | `DEPLOY_PATH` (mặc định `/opt/caulong`) / `caulong` |
| Hàng đợi (`concurrency`) | `cd-dev` | `cd-production` |

1. Build & push image lên GHCR: `ghcr.io/<owner>/<repo>-api` và `-web`.
2. Deploy qua SSH (**tắt mặc định**, bật bằng `DEPLOY_ENABLED=true`): copy [deploy/docker-compose.prod.yml](deploy/docker-compose.prod.yml) lên server,
   `docker compose -p <project> pull && up -d`. Migration tự chạy khi container `api` khởi động.
3. Smoke test: gọi `<site>/robots.txt` tối đa 30 lần cách 5 giây; không lên thì CD đỏ.

Chạy tay (tab Actions → CD → Run workflow) có ô chọn môi trường `dev` / `production`; `production` chỉ chạy được khi chọn nhánh `main`.
Lưu ý: `workflow_run` luôn dùng file `cd.yml` ở default branch (`dev`).

### Bật deploy

1. Server (VPS) cài Docker; tạo thư mục, vd `/opt/caulong`, đặt file `.env` theo [deploy/.env.example](deploy/.env.example).
2. Đặt reverse proxy có HTTPS (Caddy/Nginx) trỏ domain → `127.0.0.1:3000`.
3. GitHub repo → Settings → Environments → tạo `production` (và `dev` nếu có server dev), mỗi Environment thêm:
   - **Secrets**: `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY` (private key), `DEPLOY_KNOWN_HOSTS` (`ssh-keyscan <host>`)
   - **Variables** (repo): `DEPLOY_ENABLED=true`, `SITE_URL=https://your-domain.vn`, `DEPLOY_PATH=/opt/caulong`;
     tùy chọn `DEV_SITE_URL` cho môi trường dev (thư mục dev luôn là `/opt/caulong-dev`, không đọc `DEPLOY_PATH`)
4. Lần deploy đầu, tạo tài khoản chủ sân: `docker compose exec api python -m app.scripts.seed`.

`SITE_URL` / `DEV_SITE_URL` được build vào image web (canonical, sitemap) – đổi domain thì chạy lại CD.
Server dev cần thư mục và `.env` riêng (`POSTGRES_PASSWORD`, `SECRET_KEY` khác production); đừng dùng chung với production.

## Quyết định thiết kế quan trọng

**Chống đặt trùng ở tầng DB.** `booking.allocation` có exclusion constraint
`EXCLUDE USING gist (tenant_id WITH =, resource_id WITH =, time_range WITH &&) WHERE (active)`;
mọi chỗ chiếm (giữ chỗ, booking, sự kiện) đều là một dòng `allocation`.
Hai request đồng thời đặt cùng giờ → chỉ một request thành công, request còn lại nhận 409 (`E-003`/`E-010`).
Range là `[start, end)` nên 18h–19h và 19h–20h không tính là trùng. Không kiểm trùng bằng code.

**Booking engine dùng lại được.** Đặt chỗ nằm ở module `booking_engine` (schema Postgres `booking`, có `tenant_id`),
không biết gì về cầu lông: sân, giờ mở, cao điểm, giá, giữ chỗ, sự kiện bán vé đều là cấu hình. Module khác chỉ gọi qua
`booking_engine.api` (có test kiểm ranh giới import); phần đặc thù dự án (khách là hội viên hay hồ sơ tạm) ở `front_desk`, `web_booking` và `members`.
Khi cần có thể tách thành service riêng. Chi tiết: [docs/booking-engine-api.md](docs/booking-engine-api.md).

**Thanh toán tách khỏi chỗ.** Booking có `payment_status`: Chưa thanh toán → Đã thanh toán hoặc Không thu được (hai trạng thái cuối).
Từ T-051 Admin còn hủy được booking, vé hoặc đơn (thành **Đã hủy**, trạng thái cuối): khoản **đã thu** hủy được mọi lúc (T-052, đã vào `dev`), khoản chưa thu chỉ trước giờ bắt đầu. Chỗ trống lại ngay, khoản đã thu được trừ khỏi doanh thu nhưng **hệ thống không tự hoàn tiền**, Admin tự trả khách. Chi tiết: `docs/booking-engine-api.md` mục 5.2. Tại quầy chơi trước, trả sau; hiện chỉ thu tiền mặt (chuyển khoản QR tại quầy là T-007).
Khách đặt online (T-008) trả trước: giữ chỗ 5 phút, booking chỉ được tạo khi SePay báo tiền về, xem mục "Đặt online và SePay".
Giá được server tính và chốt lúc đặt.

**Giữ chỗ online (T-075 và PR ngoài nhóm, đã vào `dev`).** Giữ chỗ 5 phút; **hết hạn là khung mở lại ngay** (ân hạn 60 giây chỉ để nhận tiền báo trễ). Lịch khách và hội viên hiện ô **Đang giữ chỗ** (`state = held`, không lộ người giữ). Khách tự **hủy giữ chỗ** khi chưa trả đồng nào; SĐT còn đơn chờ thì đặt mới bị `E-WEB-4` kèm đơn cũ để thanh toán hoặc hủy. Migration `f1c4b7e2a9d3`. Popup QR tại quầy gửi `since` và nhận `qr_paid` (T-072). Chi tiết: `docs/booking-engine-api.md` mục 10.9 và 5.3.

**Sổ tiền vào và doanh thu (T-057, T-058, đã vào `dev`).** Mỗi lần nhận hoặc hoàn tiền là một dòng trong sổ `payment_entry`. **Lịch sử giao dịch** chỉ hiện tiền vào (tiền mặt và chuyển khoản), mỗi dòng một lần nhận tiền; hoàn tiền là dòng âm ở ngày hủy; màn chỉ xem; từ T-061 hiện SĐT **đầy đủ** cho ai có quyền `booking.transactions.view` (Admin, và Nhân viên mặc định; ngoại lệ có chủ đích của ADR-004 S12, chỉ màn này). **Báo cáo doanh thu tính theo ngày tiền về** (hoàn tiền trừ ngày hủy, ngày có thể âm); lượt đặt và công suất vẫn theo ngày chơi. Thu cả đơn tại quầy có popup QR (nội dung chuyển khoản = mã đơn bỏ gạch, chỉ nhận **đúng** số tiền; lệch thì ra "cần hoàn") kèm nút tiền mặt. Popup chờ **5 phút** (hết giờ thì "Tạo lại mã QR"), nhưng tiền về muộn vẫn được nhận nếu đúng số. Từ T-065 và T-068 có thể thu bằng QR **từng buổi** (nội dung = mã con bỏ gạch) và **từng vé quầy** (nội dung = mã vé bỏ gạch); webhook ưu tiên mã vé, rồi mã con, rồi mã đơn, vì SePay tự cắt mã theo mẫu "BK + 11 số" (**không cần đổi cấu hình SePay**). Quyền mở QR là `booking.collect`. **Không thu được cả đơn** (T-064): đánh dấu mọi buổi chưa thanh toán đã tới giờ một lượt. Màn Đơn đặt sân có **Còn phải thu** (`unpaid_amount`, T-066) bằng đúng số QR cả đơn và Thu cả đơn thu. Migration `e3a17c9b5d24` có backfill (một giao dịch SePay = một dòng sổ): **backup production và thử trên bản sao dữ liệu thật trước khi lên**. Chi tiết: `docs/booking-engine-api.md` mục 5.3.

**Module giao tiếp qua service + event.** Module không query bảng của module khác; engine ghi sự kiện (vd. `booking.created`)
vào bảng outbox trong cùng transaction, worker phát cho `notifications`.
Khi cần tách service chỉ cần thay `app/core/events.py` bằng message broker.

**Bảo mật nền tảng (ADR-004).** Chống CSRF bằng kiểm `Origin`, rate limit bằng Redis, `Idempotency-Key` cho mọi lệnh ghi,
nhật ký thao tác chỉ thêm (không sửa), quyền khai báo tập trung ở `app/core/permissions.py`, SĐT che ở API khách và hội viên (riêng màn quản trị có quyền thì hiện đầy đủ).

**Auth.** JWT trong cookie httpOnly (access 30 phút, refresh **30 ngày** từ T-077, mỗi lần làm mới cấp token mới; cookie refresh `Path=/` để proxy của Next đọc được, trước đó `/api/v1/auth`).
Trình duyệt gọi `/api/v1/*` cùng domain, Next rewrite sang FastAPI → không cần CORS.
Client tự gọi `/auth/refresh` khi gặp 401; trang đăng nhập tự khôi phục phiên nếu refresh còn hạn.
**Từ T-013 (ADR-008):** JWT chỉ còn cho **khách** (thêm `token_version`: đổi mật khẩu thì JWT cũ hết hiệu lực). Admin và nhân viên dùng **phiên phía server** (cookie `admin_session`, **trượt 30 ngày** từ T-077, thu hồi được, đăng xuất từ xa). OTP chỉ bắt buộc ở đặt online; đặt tại quầy không cần.

**SEO.** Trang public prerender tĩnh, dữ liệu qua `'use cache'` + `cacheLife` (tự làm mới).
Mỗi trang tự khai báo `alternates.canonical`; JSON-LD `SportsActivityLocation` (trang chủ),
`Article` (bài viết); `sitemap.xml`, `robots.txt` sinh động. Trang cá nhân/admin `noindex`
và đọc cookie bên trong `<Suspense>` (yêu cầu của Cache Components).

**Giờ giấc.** Mọi thời điểm lưu `timestamptz`; nghiệp vụ (giờ mở cửa, loại ngày, cao điểm)
tính theo `TIMEZONE=Asia/Ho_Chi_Minh`.

## Việc tiếp theo gợi ý

Thứ tự và phạm vi do ARCHITECT giữ trong `board/tasks/` (T-007 thu tiền chuyển khoản QR tại quầy, dùng lại module `payments` của T-008).

- Báo cáo; các màn khu hội viên còn lại (Tổng quan, Đặt sân, Video & kỷ lục, Lịch sử thanh toán).
- Gọi `revalidateTag("posts")` (qua route handler có secret) khi admin đăng bài để sitemap/tin tức cập nhật ngay.
- Gửi thông báo email / Zalo ZNS từ `notifications/handlers.py` qua worker.
- Upload ảnh lên S3/R2, Sentry. Gửi OTP qua Zalo ZNS (T-013 để lại `TODO`).
