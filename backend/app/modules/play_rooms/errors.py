"""Lỗi phòng chơi (T-017) – câu tiếng Việt cho người dùng cuối."""

from app.core.errors import AppError


def not_found() -> AppError:
    """Không có / Host chưa đủ điều kiện (ẩn, AC2) / không phải của mình."""
    return AppError("E-NOT-FOUND", "Không tìm thấy phòng.", 404)


def closed() -> AppError:
    return AppError("E-ROOM-1", "Phòng đã đóng.", 409)


def full() -> AppError:
    return AppError("E-ROOM-2", "Phòng đã đủ 8 người.", 409)


def no_member_account() -> AppError:
    """Một câu cho mọi lý do (không có hội viên / chưa liên kết / Ngừng) – không dò được (SEC2)."""
    return AppError("E-ROOM-3", "Số điện thoại này chưa có tài khoản hội viên.", 422)


def already_in_room() -> AppError:
    return AppError("E-ROOM-4", "Người này đã ở trong phòng.", 409)


def in_match(no: int, me: bool) -> AppError:
    if me:
        message = f"Bạn đang trong trận #{no}. Kết thúc trận trước khi rời phòng."
    else:
        message = f"Người này đang trong trận #{no}. Kết thúc trận trước khi mời ra."
    return AppError("E-ROOM-5", message, 409, match_no=no)


def stale() -> AppError:
    return AppError("E-ROOM-6", "Phòng vừa thay đổi, đã tải lại.", 409)


def host_only() -> AppError:
    return AppError("E-ROOM-7", "Chỉ Host được làm thao tác này.", 403)


def bad_lineup() -> AppError:
    """Đội hình Host xếp tay (T-027): người không ở phòng, trùng người, sai số người."""
    return AppError("E-ROOM-12", "Đội hình không hợp lệ.", 422)


def tier_blocked(range_text: str, unranked: bool) -> AppError:
    """Ngoài khoảng hạng của phòng (T-031) – không nói hạng của người được mời."""
    message = f"Phòng chỉ dành cho hạng {range_text}."
    if unranked:
        message += " Liên hệ quầy để được xếp hạng."
    return AppError("E-ROOM-13", message, 409)


def guest_tier(range_text: str) -> AppError:
    """Host thêm khách vào phòng có khoảng hạng: thiếu trình độ hoặc ngoài khoảng (KV-7)."""
    return AppError(
        "E-ROOM-13", f"Phòng chỉ dành cho hạng {range_text}. Chọn trình độ của khách.", 409
    )


def bad_tier_range(message: str = "Khoảng hạng không hợp lệ.") -> AppError:
    return AppError("E-ROOM-14", message, 422)


def tier_range_members_only() -> AppError:
    """Đặt công khai gửi khoảng hạng (T-031) – báo rõ để bắt lỗi phía client."""
    return bad_tier_range("Khoảng hạng chỉ dùng khi đặt trong khu hội viên.")


def member_not_found() -> AppError:
    """Người quản trị thêm hội viên theo mã HV không có."""
    return AppError("E-014", "Không tìm thấy hội viên. Kiểm tra lại mã hội viên.", 422)


def is_host() -> AppError:
    """Người quản trị mời Host ra: phòng luôn phải có Host."""
    return AppError(
        "E-ROOM-15",
        "Người này đang là Host. Chuyển Host cho người khác trước khi mời ra.",
        409,
    )


def cannot_be_host(by_manager: bool) -> AppError:
    """Chuyển cho người không đủ điều kiện làm Host thì phòng bị ẩn với mọi hội viên. Host trong app
    không được biết lý do (chuyện tài khoản của người khác)."""
    if by_manager:
        message = "Người này chưa có tài khoản hội viên đang hoạt động, không làm Host được."
    else:
        message = "Người này chưa làm Host được. Chọn người khác hoặc nhờ quầy hỗ trợ."
    return AppError("E-ROOM-16", message, 409)


def booking_cancelled() -> AppError:
    """Mở phòng (KV-15) cho booking đã hủy."""
    return AppError("E-ROOM-17", "Booking này đã hủy, không mở phòng được.", 409)


def booking_ended() -> AppError:
    return AppError("E-ROOM-17", "Buổi chơi đã kết thúc, không mở phòng được.", 409)


def booking_not_found() -> AppError:
    return AppError("E-NOT-FOUND", "Không tìm thấy booking.", 404)


def guest_limit(per_day: int, retry_after: int) -> AppError:
    """Host hết lượt thêm khách trong ngày (KV-5). Mã riêng, không lẫn với "thao tác quá nhanh"."""
    return AppError(
        "E-ROOM-18",
        f"Bạn đã dùng hết {per_day} lượt thêm khách hôm nay. "
        "Mai thêm tiếp, hoặc nhờ quầy thêm giúp.",
        429,
        headers={"Retry-After": str(retry_after)},
    )


def not_enough_players() -> AppError:
    return AppError("E-ROOM-8", "Chưa đủ người để bốc.", 409)


def bad_score() -> AppError:
    return AppError("E-ROOM-9", "Tỉ số không hợp lệ (0–99, không hòa).", 422)


def too_early() -> AppError:
    return AppError("E-ROOM-10", "Chưa tới giờ bắt đầu trận.", 409)


def match_in_progress(no: int) -> AppError:
    """Đang có trận chưa kết thúc: không bốc / đổi thể thức (mỗi phòng 1 trận đang chơi)."""
    return AppError("E-ROOM-11", f"Trận #{no} đang diễn ra. Kết thúc trận trước.", 409, match_no=no)
