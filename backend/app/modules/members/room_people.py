"""Hồ sơ rút gọn cho phòng chơi (T-017) – chỉ đọc, gom theo danh sách id."""

from dataclasses import dataclass

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.members.models import Customer, CustomerAvatar

PHONE_REF = "phone:"


@dataclass(frozen=True)
class RoomPerson:
    customer_id: int
    display_name: str  # Biệt danh nếu có, không thì Họ tên (T-017 AC7)
    member_code: str | None
    avatar_etag: str | None
    is_active_member: bool  # hồ sơ hội viên, đang Hoạt động
    phone: str  # nội bộ – chỉ để xét liên kết tài khoản, không trả ra API
    show_on_records: bool = False  # T-030: Tắt -> "Hội viên ẩn danh" trên bảng xếp hạng
    tier: str | None = None  # T-031: hạng (trình độ) – None = chưa xếp hạng
    full_name: str = ""  # T-069: Theo dõi sân (Admin) thấy tên thật + biệt danh riêng
    nickname: str | None = None


async def people(session: AsyncSession, ids: set[int] | list[int]) -> dict[int, RoomPerson]:
    if not ids:
        return {}
    rows = await session.execute(
        select(Customer, CustomerAvatar.etag)
        .outerjoin(CustomerAvatar, CustomerAvatar.customer_id == Customer.id)
        .where(Customer.id.in_(sorted(set(ids))))
    )
    return {
        c.id: RoomPerson(
            customer_id=c.id,
            display_name=c.nickname or c.full_name,
            member_code=c.member_code,
            avatar_etag=etag,
            is_active_member=c.kind == "member" and c.is_active,
            phone=c.phone,
            show_on_records=c.show_on_records,
            tier=c.tier,
            full_name=c.full_name,
            nickname=c.nickname,
        )
        for c, etag in rows
    }


async def ids_of_refs(session: AsyncSession, refs: set[str]) -> dict[str, int]:
    """``customer_ref`` của booking -> id hồ sơ; ref không tìm ra thì không có trong kết quả.

    ``phone:<sđt>`` (đặt online lúc chưa có hồ sơ) -> **hội viên** đang giữ số, cùng nghĩa với
    ``profiles.booking_refs``. Hồ sơ tạm không tính: khách chưa đăng ký thì lượt đó chưa có phòng.
    """
    ids = {int(r) for r in refs if r.isdigit()}
    phones = {r.removeprefix(PHONE_REF) for r in refs if r.startswith(PHONE_REF)}
    if not ids and not phones:
        return {}
    rows = await session.execute(
        select(Customer.id, Customer.phone, Customer.kind).where(
            or_(
                Customer.id.in_(sorted(ids)),
                and_(Customer.phone.in_(sorted(phones)), Customer.kind == "member"),
            )
        )
    )
    found: dict[str, int] = {}
    for cid, phone, kind in rows:
        found[str(cid)] = cid
        if kind == "member":
            found[f"{PHONE_REF}{phone}"] = cid
    return {r: found[r] for r in refs if r in found}
