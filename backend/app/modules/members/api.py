"""Mặt tiền của module Hội viên – module khác (front_desk, seed) chỉ gọi các hàm ở đây.

Hàm ghi **không commit**; người gọi sở hữu transaction.
"""

import asyncio
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import images
from app.core.audit import AuditActor
from app.core.images import Crop, StoredImage
from app.modules.members import (
    avatar,
    demo,
    enrollment,
    manage,
    profiles,
    self_service,
    service,
)
from app.modules.members import room_people as room_people_mod
from app.modules.members.audit_fields import GENDERS
from app.modules.members.avatar import avatar_url
from app.modules.members.enrollment import MemberEnsured
from app.modules.members.models import TIERS, Customer
from app.modules.members.profiles import ask_desk, inactive_member
from app.modules.members.room_people import PHONE_REF, RoomPerson
from app.modules.members.schemas import (
    CustomerIn,
    CustomerProfile,
    Gender,
    MemberCreateIn,
    MemberSearchItem,
    Tier,
)
from app.modules.members.self_service import SelfProfile, SelfUpdate, not_member
from app.modules.members.service import PHONE_RE, normalize_phone

__all__ = [
    "Crop",
    "GENDERS",
    "Gender",
    "Tier",
    "tier_rank",
    "MemberCreateIn",
    "MemberEnsured",
    "add_guest",
    "add_guest_by_host",
    "ask_desk",
    "ensure_booker",
    "inactive_member",
    "ensure_member_for_phone",
    "member_of_phone",
    "AdminContact",
    "admin_contacts",
    "RoomPerson",
    "customer_id_of_ref",
    "customer_ids_of_refs",
    "booking_refs_of",
    "count_new_members",
    "room_people",
    "SelfProfile",
    "SelfUpdate",
    "avatar_url",
    "delete_avatar",
    "get_self_profile",
    "load_avatar",
    "mark_email_verified",
    "member_id_by_phone",
    "not_member",
    "promote_players",
    "save_avatar",
    "update_self_profile",
    "CustomerIn",
    "CustomerProfile",
    "PHONE_RE",
    "PHONE_REF",
    "find_by_phone",
    "normalize_phone",
    "MemberSearchItem",
    "resolve_customer",
    "search_members",
    "upsert_member",
    "upsert_temp",
]


async def search_members(session: AsyncSession, q: str) -> list[MemberSearchItem]:
    return await service.search_members(session, q)


async def resolve_customer(
    session: AsyncSession, data: CustomerIn, actor: AuditActor
) -> CustomerProfile:
    return await service.resolve_customer(session, data, actor)


async def upsert_member(
    session: AsyncSession,
    member_code: str,
    full_name: str,
    phone: str,
    tier: str | None,
    is_active: bool = True,
) -> None:
    await service.upsert_member(session, member_code, full_name, phone, tier, is_active)


async def upsert_temp(session: AsyncSession, full_name: str, phone: str) -> None:
    await service.upsert_temp(session, full_name, phone)


async def find_by_phone(session: AsyncSession, phone: str) -> CustomerProfile | None:
    return await service.find_by_phone(session, phone)


# ------------------------------------------------------------------ R1: đăng ký là hội viên (T-021)


async def ensure_member_for_phone(
    session: AsyncSession, phone: str, full_name: str, actor: AuditActor
) -> MemberEnsured:
    """SĐT vừa xác minh OTP -> bảo đảm có hồ sơ hội viên: tạo mới / nâng hồ sơ tạm (cùng dòng,
    giữ lịch sử) / liên kết hội viên sẵn có. Không commit."""
    return await enrollment.ensure_member_for_phone(session, phone, full_name, actor)


async def member_of_phone(session: AsyncSession, phone: str) -> MemberEnsured | None:
    return await enrollment.member_of_phone(session, phone)


# ------------------------------------------------------------------ khu hội viên (T-016)


async def member_id_by_phone(session: AsyncSession, phone: str) -> int | None:
    """Id hồ sơ **hội viên** cùng SĐT (hồ sơ tạm / không có -> None) – liên kết tài khoản web."""
    return await self_service.member_id_by_phone(session, phone)


async def get_self_profile(session: AsyncSession, customer_id: int) -> SelfProfile | None:
    return await self_service.get_profile(session, customer_id)


async def update_self_profile(
    session: AsyncSession, customer_id: int, data: SelfUpdate, actor: AuditActor
) -> tuple[SelfProfile, bool]:
    """Không commit. 422 ``fields`` (E-HV-1/10/11), 409 E-HV-12. Trả (hồ sơ, có đổi?)."""
    return await self_service.update_profile(session, customer_id, data, actor)


async def mark_email_verified(
    session: AsyncSession, customer_id: int, email: str | None, actor: AuditActor
) -> bool:
    """Ghi email hồ sơ đã xác minh nếu **vẫn** đúng địa chỉ đã nhận mã. Không commit."""
    return await self_service.mark_email_verified(session, customer_id, email, actor)


async def save_avatar(
    session: AsyncSession, customer_id: int, data: bytes, crop: Crop, actor: AuditActor
) -> StoredImage:
    """Giải mã + mã hóa lại ảnh (thread riêng), ghi DB (không commit). 422 E-HV-13."""
    customer = await session.get(Customer, customer_id)
    if customer is None or customer.kind != "member":
        raise not_member()
    clean = await asyncio.to_thread(images.process_square, data, crop)
    return await avatar.save(session, customer, clean, actor)


async def delete_avatar(session: AsyncSession, customer_id: int, actor: AuditActor) -> bool:
    customer = await session.get(Customer, customer_id)
    if customer is None or customer.kind != "member":
        raise not_member()
    return await avatar.remove(session, customer, actor)


async def load_avatar(session: AsyncSession, customer_id: int) -> StoredImage | None:
    return await avatar.load(session, customer_id)


# ------------------------------------------------------------------ phòng chơi (T-017)


async def add_guest(session: AsyncSession, actor: AuditActor, data: MemberCreateIn) -> int:
    """Người quản trị thêm khách mới vào phòng (mục 335): tạo hội viên **không** có tài khoản, hoặc
    nâng hồ sơ tạm cùng tên. Trả id hồ sơ. 409 E-018 / E-MEM-1 / E-MEM-10. Không commit."""
    return await manage.add_guest(session, actor, data)


async def add_guest_by_host(session: AsyncSession, actor: AuditActor, data: MemberCreateIn) -> int:
    """Host thêm khách vãng lai: hội viên **không** có tài khoản, hoặc dùng hồ sơ cùng tên chưa có
    tài khoản. Trả id hồ sơ. 409 E-MEM-11 (dùng lời mời) / E-MEM-12 (nhờ quầy). Không commit."""
    return await manage.add_guest_by_host(session, actor, data)


async def promote_players(session: AsyncSession, actor: AuditActor, ids: set[int]) -> None:
    """Người sắp vào trận còn là hồ sơ tạm (khách đặt ở quầy) thành hội viên cùng id, **không** có
    tài khoản, để số đo của máy đo ghi được cho họ. 409 E-MEM-4 (hết mã HV). Không commit."""
    await manage.promote_players(session, actor, ids)


async def ensure_booker(
    session: AsyncSession, actor: AuditActor, full_name: str, phone: str
) -> int:
    """Người đặt online thành hội viên có tài khoản (KV-15): tạo mới / nâng hồ sơ tạm cùng số / dùng
    hội viên đang có. Trả id hồ sơ. 409 E-MEM-10 (Ngừng). Không commit."""
    return await manage.ensure_booker(session, actor, full_name, phone)


async def room_people(session: AsyncSession, ids: set[int] | list[int]) -> dict[int, RoomPerson]:
    """Tên hiển thị (Biệt danh / Họ tên), ảnh, còn là hội viên Hoạt động – theo id hồ sơ."""
    return await room_people_mod.people(session, ids)


def tier_rank(tier: str | None) -> int | None:
    """Thứ tự hạng theo ``TIERS`` (0 = Yếu … 7 = Chuyên nghiệp); None / tên lạ -> None (T-031)."""
    return TIERS.index(tier) if tier in TIERS else None


async def member_ids(session: AsyncSession) -> list[int]:
    """Id mọi hồ sơ hội viên (không gồm hồ sơ tạm) – cho script dữ liệu thử của module khác."""
    return list(await session.scalars(select(Customer.id).where(Customer.kind == "member")))


async def customer_id_of_ref(session: AsyncSession, ref: str) -> int | None:
    """``customer_ref`` trên booking -> id hồ sơ khách. ``phone:<sđt>`` -> hội viên đang giữ số;
    chưa có hồ sơ / mới có hồ sơ tạm -> None."""
    return (await customer_ids_of_refs(session, {ref})).get(ref)


async def customer_ids_of_refs(session: AsyncSession, refs: set[str]) -> dict[str, int]:
    """Như ``customer_id_of_ref`` cho nhiều ref trong một câu; ref không tìm ra thì không có."""
    return await room_people_mod.ids_of_refs(session, refs)


async def member_id_by_code(session: AsyncSession, member_code: str) -> int | None:
    """Mã HV (không phân biệt hoa thường) -> id hồ sơ hội viên; không có -> None (T-047)."""
    return await session.scalar(
        select(Customer.id).where(
            Customer.kind == "member", Customer.member_code == member_code.strip().upper()
        )
    )


async def booking_refs_of(session: AsyncSession, customer_id: int) -> list[str]:
    """``customer_ref`` của hồ sơ trên booking / vé: id hồ sơ + ``phone:<sđt>`` (booking online
    đặt trước khi có hồ sơ). Không có hồ sơ -> []."""
    customer = await session.get(Customer, customer_id)
    return profiles.booking_refs(customer) if customer is not None else []


# ------------------------------------------------------------------ báo cáo


async def count_new_members(session: AsyncSession, start: datetime, end: datetime) -> int:
    """Hội viên có ngày tạo trong ``[start, end)``; không tính hồ sơ tạm (SRS Báo cáo BR-008).

    Hồ sơ tạm nâng lên hội viên tính theo ngày tạo hồ sơ (không lưu ngày nâng, OQ-4).
    """
    stmt = select(func.count(Customer.id)).where(
        Customer.kind == "member", Customer.created_at >= start, Customer.created_at < end
    )
    return int(await session.scalar(stmt) or 0)


async def rackets_of(session: AsyncSession, ids: set[int] | list[int]) -> dict[int, str | None]:
    """Vợt đang dùng (chuỗi tự nhập, T-033) của các hồ sơ – thẻ Kỷ lục mới (T-036)."""
    if not ids:
        return {}
    rows = await session.execute(
        select(Customer.id, Customer.racket).where(Customer.id.in_(sorted(set(ids))))
    )
    return {cid: racket for cid, racket in rows}


@dataclass(frozen=True)
class RecordCard:
    """Phần hồ sơ trên thẻ kỷ lục (T-048). Có **họ tên thật** – người gọi phải xét ẩn danh trước
    khi trả ra; chỉ màn Video & kỷ lục dùng (người dùng chốt 06/11)."""

    full_name: str
    nickname: str | None
    tier: str | None
    racket: str | None


async def record_cards(session: AsyncSession, ids: set[int] | list[int]) -> dict[int, RecordCard]:
    """Họ tên, biệt danh, trình độ, vợt đang dùng của các hồ sơ – thẻ Video & kỷ lục (T-048)."""
    if not ids:
        return {}
    rows = await session.execute(
        select(
            Customer.id, Customer.full_name, Customer.nickname, Customer.tier, Customer.racket
        ).where(Customer.id.in_(sorted(set(ids))))
    )
    return {cid: RecordCard(*card) for cid, *card in rows}


@dataclass(frozen=True)
class AdminContact:
    """Họ tên thật, SĐT đầy đủ, giới tính của hồ sơ – **chỉ màn quản trị** (Admin, như Sổ giao dịch
    T-061). Không trả ra khu khách / hội viên, không ghi log."""

    full_name: str
    phone: str
    gender: str | None


async def admin_contacts(
    session: AsyncSession, ids: set[int] | list[int]
) -> dict[int, AdminContact]:
    """Liên hệ của người đánh cho màn Admin › Kỷ lục & video (người dùng 21/11)."""
    if not ids:
        return {}
    rows = await session.execute(
        select(Customer.id, Customer.full_name, Customer.phone, Customer.gender).where(
            Customer.id.in_(sorted(set(ids)))
        )
    )
    return {cid: AdminContact(*contact) for cid, *contact in rows}


# ------------------------------------------------------------------ dữ liệu mẫu dev (T-034)

DemoMember = demo.DemoMember
DemoMemberSpec = demo.DemoMemberSpec
demo_phone = demo.demo_phone


async def demo_foreign_phones(session: AsyncSession, extra_phone: str | None = None) -> list[str]:
    """SĐT trong dải mẫu (và ``extra_phone``) thuộc hồ sơ thật – có thì script mẫu phải dừng."""
    return await demo.foreign_demo_phones(session, extra_phone)


async def demo_member_phones(session: AsyncSession) -> list[str]:
    return await demo.demo_member_phones(session)


async def demo_member_ids(session: AsyncSession) -> list[int]:
    return await demo.demo_member_ids(session)


async def seed_demo_members(
    session: AsyncSession, specs: list[demo.DemoMemberSpec], first_phone: str | None = None
) -> list[demo.DemoMember]:
    return await demo.seed_members(session, specs, first_phone)


async def purge_demo(session: AsyncSession) -> int:
    """Xóa hồ sơ hội viên mẫu (tên "Mẫu · " + SĐT 09990000xx). Không commit."""
    return await demo.purge_demo(session)
