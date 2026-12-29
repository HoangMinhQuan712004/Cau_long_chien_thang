"""Danh mục loại thao tác hiện ở màn Lịch sử thao tác (SRS Lịch sử thao tác BR-005).

Chỉ loại có trong danh mục mới hiện và lọc được; ``audit_log`` vẫn ghi các mã khác
(vd ``member.view``) nhưng màn không hiện (BR-002). Chức năng mới có ghi lịch sử ⇒ thêm loại
vào đây, bộ lọc tự có theo.

Đủ bảng BR-005, nhưng "Chặn đăng nhập", "Đổi mật khẩu Tài khoản tại máy", "Đặt máy quầy" chưa
có chức năng ghi (chọn thì danh sách trống); khi làm Chặn đăng nhập / Đổi MK / Máy quầy thì ghi
đúng mã ở đây. Ngoài bảng BR-005 có thêm các thao tác quản trị đã ghi lịch sử nhưng trước đây
không hiện: nhân viên (``staff.*``), đăng xuất thiết bị, cài đặt thanh toán, hồ sơ tạm, vợt.
``tests/test_audit_catalog.py`` quét mọi ``audit(...)``: mã mới phải vào đây hoặc vào danh sách
cố ý ẩn của test.

Lệch docs (người dùng duyệt 2026-10-30):
- Người làm "Nhân viên" = vai ``staff`` (docs ghi "Tài khoản tại máy" – 1 tài khoản dùng chung;
  code có tài khoản riêng từng NV, người dùng đổi tên 2026-10-30).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ActionType:
    key: str  # mã lọc gửi từ màn hình (= mã chính trong audit_log)
    label: str
    actions: tuple[str, ...]  # mọi mã ``audit_log.action`` hiện dưới tên này


@dataclass(frozen=True)
class ActionGroup:
    label: str
    types: tuple[ActionType, ...]


def _t(key: str, label: str, *aliases: str) -> ActionType:
    return ActionType(key=key, label=label, actions=(key, *aliases))


GROUPS: tuple[ActionGroup, ...] = (
    ActionGroup(
        "Đăng nhập, đăng xuất",
        (
            _t("auth.login_success", "Đăng nhập thành công"),
            _t("auth.login_locked", "Tạm khóa đăng nhập"),
            _t("auth.login_blocked", "Chặn đăng nhập"),
            _t("auth.logout", "Đăng xuất"),
            _t("auth.logout_password_changed", "Đăng xuất do đổi mật khẩu"),
            _t("auth.session_revoked", "Đăng xuất thiết bị"),  # Admin đăng xuất từ xa phiên NV
        ),
    ),
    ActionGroup(
        "Tài khoản",
        (
            # Admin / NV tự đổi mật khẩu (Hồ sơ của tôi). Mã riêng – khách đổi mật khẩu ghi
            # ``auth.password_changed``, không hiện ở màn này dù người làm "Hội viên" lọc được
            _t("account.password_changed", "Đổi mật khẩu"),
            _t("account.update", "Sửa hồ sơ"),  # Admin tự sửa họ tên (Hồ sơ của tôi)
            # Admin / NV tự đổi / xóa ảnh của mình (người dùng chốt 2026-11-06)
            _t("account.avatar_update", "Đổi ảnh đại diện"),
            _t("account.avatar_delete", "Xóa ảnh đại diện"),
            _t("roles.update", "Sửa phân quyền"),  # Admin đổi quyền của Nhân viên
            _t("staff.create", "Thêm nhân viên"),
            _t("staff.update", "Sửa nhân viên"),
            _t("staff.disable", "Khóa nhân viên"),
            _t("staff.enable", "Mở khóa nhân viên"),
            _t("staff.password_reset", "Đặt lại mật khẩu nhân viên"),
            _t("settings.menu_order", "Sắp xếp menu"),
            _t("settings.logo_update", "Đổi logo"),
            _t("settings.logo_delete", "Xóa logo"),
            _t("settings.banner_create", "Thêm ảnh quảng cáo"),
            _t("settings.banner_update", "Sửa ảnh quảng cáo"),  # mô tả, link, bật / tắt
            _t("settings.banner_image", "Thay ảnh quảng cáo"),
            _t("settings.banner_order", "Sắp xếp ảnh quảng cáo"),
            _t("settings.banner_delete", "Xóa ảnh quảng cáo"),
            _t("settings.site_info", "Sửa thông tin web"),
            _t("payments.settings.update", "Sửa cài đặt thanh toán"),
            _t("account.counter_password_change", "Đổi mật khẩu Tài khoản tại máy"),
            _t("account.counter_device_set", "Đặt máy quầy"),
            # T-021 AC3: người xác minh OTP lấy SĐT khỏi tài khoản chưa xác minh (Hệ thống làm)
            _t("auth.phone_released", "Gỡ SĐT khỏi tài khoản chưa xác minh"),
        ),
    ),
    ActionGroup(
        "Sân & bảng giá",
        (
            _t("config.resource.create", "Thêm sân"),
            _t("config.resource.update", "Sửa sân"),
            _t("config.resource.delete", "Xóa sân"),
            _t("config.price.update", "Lưu bảng giá"),
            _t("config.special_day.create", "Thêm ngày Lễ/Tết"),
            _t("config.special_day.update", "Sửa ngày Lễ/Tết"),
            _t("config.special_day.delete", "Xóa ngày Lễ/Tết"),
        ),
    ),
    ActionGroup(
        "Hội viên",
        (
            # Chuyển hồ sơ tạm thành hội viên cũng là thêm hội viên (cấp mã HV)
            _t("member.create", "Thêm hội viên", "member.promote"),
            _t("member.update", "Sửa hội viên"),
            # Admin đặt mật khẩu tài khoản web của hội viên (không ghi mật khẩu / SĐT)
            _t("member.password_reset", "Đặt mật khẩu hội viên"),
            _t("member.temp.create", "Tạo hồ sơ tạm"),
            _t("member.temp.update", "Sửa hồ sơ tạm"),
            # T-021 R1: chủ SĐT xác minh OTP -> Hệ thống nâng hồ sơ tạm (hội viên tự đăng ký mới
            # ``member.self_register`` do khách làm, không hiện – như quy ước PR #22)
            _t("member.auto_upgrade_temp", "Tự nâng hồ sơ tạm thành hội viên"),
            # T-042: hội viên tự đổi Hạng (người làm = hội viên)
            _t("member.tier_self_change", "Hội viên tự đổi hạng"),
            # Danh mục vợt (T-033)
            _t("racket.create", "Thêm vợt"),
            _t("racket.update", "Sửa vợt"),
            _t("racket.delete", "Xóa vợt"),
        ),
    ),
    ActionGroup(
        "Đặt sân & thanh toán",
        (
            _t("booking.counter.create", "Đặt sân tại quầy"),
            _t("booking.recurring.create", "Đặt sân định kỳ"),  # T-035, chỉ Admin
            _t("booking.move", "Đổi sân"),  # giữ mã, giá, tiền (người dùng chốt 2026-11-09)
            _t("session.create", "Đặt sự kiện"),
            _t("session.delete", "Xóa buổi"),
            _t("ticket.create", "Đăng ký vé"),
            # Thu tiền QR: tiền về xác nhận qua bên thứ 3, người làm là Hệ thống (BR-009)
            # T-023: tiền về cho lượt mua vé online cũng là Thu tiền QR (Hệ thống)
            # T-058: QR "Thu cả đơn" của đơn quầy – tiền về cũng do Hệ thống ghi
            _t(
                "payment.collect",
                "Thu tiền",
                "booking.online.paid",
                "ticket.online.paid",
                "booking.counter_qr.paid",
            ),
            _t("payment.uncollectible", "Không thu được"),
            _t("payment.cancelled", "Hủy booking / vé"),
        ),
    ),
    ActionGroup(
        "Phòng chơi",
        (
            # Mục 335: người quản trị làm thay Host. Host tự làm ghi ``room.…``, không hiện, trừ
            # thêm khách vãng lai (tạo hồ sơ hội viên)
            _t("room.guest_added", "Host thêm khách"),
            _t("room.admin.opened", "Mở phòng cho khách đặt online"),
            _t("room.admin.member_added", "Thêm người vào phòng"),
            _t("room.admin.kicked", "Mời người ra khỏi phòng"),
            _t("room.admin.host_transferred", "Chuyển Host"),
            _t("room.admin.format_set", "Đổi thể thức"),
            _t("room.admin.drawn", "Bốc đội"),
            _t("room.admin.lineup_set", "Xếp đội"),
            _t("room.admin.started", "Bắt đầu trận"),
            _t("room.admin.match_saved", "Lưu tỉ số"),
        ),
    ),
    ActionGroup(
        "Kỷ lục",
        (
            # T-046: Admin gắn / gỡ link video cho số đo tốc độ
            _t("record.video_set", "Gắn video kỷ lục"),
            _t("record.video_removed", "Gỡ video kỷ lục"),
            # T-047: số đo nhập tay; hội viên gửi -> Admin duyệt / từ chối
            _t("record.create_manual", "Nhập số đo"),
            _t("record.update", "Sửa số đo"),
            _t("record.delete", "Xóa số đo"),  # Admin xóa hoặc hội viên rút lại bản chờ duyệt
            _t("record.submit", "Hội viên gửi số đo"),
            _t("record.approve", "Duyệt số đo"),
            _t("record.reject", "Từ chối số đo"),
        ),
    ),
)

# Người làm lọc được (BR-013): mã ``audit_log.actor_type`` -> nhãn
ACTORS: dict[str, str] = {
    "admin": "Admin",
    "staff": "Nhân viên",
    "system": "Hệ thống",
    "customer": "Hội viên",  # T-042: chỉ các thao tác hội viên có trong danh mục
}

TYPES: dict[str, ActionType] = {t.key: t for g in GROUPS for t in g.types}
# Mã audit_log.action -> loại hiển thị
BY_ACTION: dict[str, ActionType] = {a: t for t in TYPES.values() for a in t.actions}


def actions_for(key: str | None) -> tuple[str, ...]:
    """Mã ``audit_log.action`` cần lọc: một loại, hoặc cả danh mục khi chọn "Tất cả"."""
    if key is None:
        return tuple(BY_ACTION)
    return TYPES[key].actions
