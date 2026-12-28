"""Ảnh quảng cáo ở Tổng quan hội viên: tối đa ``MAX_BANNERS`` ảnh, Admin sắp thứ tự, bật / tắt.

Hàm ghi tự commit, có dòng nhật ký ``settings.banner_*``. Danh sách không bao giờ đọc dữ liệu ảnh
(``SiteBanner.bytes`` là cột deferred).
"""

import asyncio
import unicodedata
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import images
from app.core.audit import AuditActor, audit, audit_change, audit_changes, audit_detail
from app.core.config import settings
from app.core.errors import AppError
from app.modules.site_banners.links import clean_link, is_invisible
from app.modules.site_banners.models import SiteBanner
from app.modules.site_banners.schemas import BannerOut, PublicBanner

MAX_BANNERS = 8
MAX_DESCRIPTION = 150
_LABELS = {"description": "Mô tả", "link": "Link", "is_active": "Hiển thị"}


def not_found() -> AppError:
    return AppError("E-NOT-FOUND", "Ảnh quảng cáo này không còn. Vui lòng tải lại trang.", 404)


def _full() -> AppError:
    message = f"Đã đủ {MAX_BANNERS} ảnh. Xóa bớt một ảnh để thêm ảnh mới."
    return AppError("E-BANNER-1", message, 409)


def _stale_order() -> AppError:
    message = "Danh sách ảnh vừa được thay đổi ở nơi khác. Vui lòng tải lại trang."
    return AppError("E-012", message, 409)


# ------------------------------------------------------------------ đọc


def _public_url(banner_id: int, etag: str) -> str:
    return f"{settings.API_PREFIX}/site/banners/{banner_id}/image?v={etag}"


def _out(b: SiteBanner) -> BannerOut:
    return BannerOut(
        id=b.id,
        image_url=f"{settings.API_PREFIX}/admin/site/banners/{b.id}/image?v={b.etag}",
        description=b.description,
        link=b.link,
        is_active=b.is_active,
    )


async def _ordered(session: AsyncSession) -> list[SiteBanner]:
    query = select(SiteBanner).order_by(SiteBanner.position, SiteBanner.id)
    return list(await session.scalars(query))


async def list_all(session: AsyncSession) -> list[BannerOut]:
    return [_out(b) for b in await _ordered(session)]


async def active_banners(session: AsyncSession) -> list[PublicBanner]:
    rows = await session.execute(
        select(SiteBanner.id, SiteBanner.etag, SiteBanner.description, SiteBanner.link)
        .where(SiteBanner.is_active)
        .order_by(SiteBanner.position, SiteBanner.id)
    )
    return [
        PublicBanner(
            id=r.id, image_url=_public_url(r.id, r.etag), description=r.description, link=r.link
        )
        for r in rows
    ]


async def load_image(
    session: AsyncSession, banner_id: int, *, active_only: bool
) -> images.StoredImage | None:
    query = select(SiteBanner.bytes, SiteBanner.etag, SiteBanner.content_type).where(
        SiteBanner.id == banner_id
    )
    if active_only:
        query = query.where(SiteBanner.is_active)
    row = (await session.execute(query)).first()
    return images.StoredImage(row[0], row[1], row[2]) if row else None


# ------------------------------------------------------------------ ghi


def _clean(values: dict[str, Any]) -> dict[str, Any]:
    """Chuẩn hóa mô tả, link; sai -> 422 kèm ``fields`` (mọi ô một lần)."""
    clean = dict(values)
    errors: list[dict[str, str]] = []
    if "description" in values:
        # Ký tự điều khiển (gồm NUL, Postgres không nhận) coi như khoảng trắng
        raw = "".join(" " if unicodedata.category(c) == "Cc" else c for c in values["description"])
        description = " ".join(raw.split())
        message = None
        if all(map(is_invisible, description)):  # gồm chuỗi rỗng
            message = "Vui lòng nhập mô tả ảnh."
        elif len(description) > MAX_DESCRIPTION:
            message = f"Mô tả tối đa {MAX_DESCRIPTION} ký tự."
        if message:
            errors.append({"field": "description", "code": "E-001", "message": message})
        clean["description"] = description
    if "link" in values:
        clean["link"], message = clean_link(values["link"])
        if message:
            errors.append({"field": "link", "code": "E-001", "message": message})
    if errors:
        raise AppError("E-001", errors[0]["message"], 422, fields=errors)
    return clean


def _audited(values: dict[str, Any]) -> dict[str, Any]:
    """Giá trị ghi nhật ký: Bật / Tắt thay cho true / false."""
    return {**values, "is_active": "Bật" if values["is_active"] else "Tắt"} if values else {}


def _values(b: SiteBanner) -> dict[str, Any]:
    return {key: getattr(b, key) for key in _LABELS}


def _target(b: SiteBanner) -> tuple[str, str]:
    return f"site_banner:{b.id}", f"Ảnh quảng cáo: {b.description}"


async def _lock_list(session: AsyncSession) -> None:
    """Thêm / xóa / sắp thứ tự lần lượt: hai người thêm cùng lúc không vượt trần."""
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtext('site_banner'))"))


async def _get_locked(session: AsyncSession, banner_id: int) -> SiteBanner:
    banner = await session.scalar(
        select(SiteBanner).where(SiteBanner.id == banner_id).with_for_update()
    )
    if banner is None:
        raise not_found()
    return banner


async def create(
    session: AsyncSession,
    actor: AuditActor,
    data: bytes,
    crop: images.WideCrop,
    values: dict[str, Any],
) -> BannerOut:
    """Thêm ảnh vào cuối danh sách. Đủ trần -> 409 ``E-BANNER-1``."""
    clean = _clean(values)
    webp = await asyncio.to_thread(images.process_wide, data, crop)
    await _lock_list(session)
    count, last = (await session.execute(select(func.count(), func.max(SiteBanner.position)))).one()
    if count >= MAX_BANNERS:
        raise _full()
    banner = SiteBanner(
        **clean,
        content_type=images.CONTENT_TYPE,
        bytes=webp,
        etag=images.etag_of(webp),
        position=(last or 0) + 1,
        updated_by_label=actor.label,
    )
    session.add(banner)
    await session.flush()
    code, name = _target(banner)
    changes = audit_changes(_LABELS, {}, _audited(_values(banner)))
    detail = audit_detail(None, name, changes)
    audit(session, actor, "settings.banner_create", "setting", code, detail)
    await session.commit()
    return _out(banner)


async def update(
    session: AsyncSession, actor: AuditActor, banner_id: int, values: dict[str, Any]
) -> BannerOut:
    """Sửa các trường có gửi; không đổi gì -> không ghi."""
    clean = _clean(values)
    banner = await _get_locked(session, banner_id)
    before = _values(banner)
    changes = audit_changes(_LABELS, _audited(before), _audited({**before, **clean}))
    if changes:
        for key, value in clean.items():
            setattr(banner, key, value)
        banner.updated_by_label = actor.label
        code, name = _target(banner)
        detail = audit_detail(None, name, changes)
        audit(session, actor, "settings.banner_update", "setting", code, detail)
        await session.commit()
    return _out(banner)


async def replace_image(
    session: AsyncSession, actor: AuditActor, banner_id: int, data: bytes, crop: images.WideCrop
) -> BannerOut:
    webp = await asyncio.to_thread(images.process_wide, data, crop)
    banner = await _get_locked(session, banner_id)
    banner.bytes = webp
    banner.etag = images.etag_of(webp)
    banner.content_type = images.CONTENT_TYPE
    banner.updated_by_label = actor.label
    code, name = _target(banner)
    detail = audit_detail(None, name, [audit_change("Ảnh", "Có ảnh", "Ảnh mới")])
    audit(session, actor, "settings.banner_image", "setting", code, detail)
    await session.commit()
    return _out(banner)


async def reorder(session: AsyncSession, actor: AuditActor, ids: list[int]) -> list[BannerOut]:
    """``ids`` phải đủ mọi ảnh đang có; thiếu / thừa (máy khác vừa thêm, xóa) -> 409 ``E-012``."""
    await _lock_list(session)
    current = await _ordered(session)
    if sorted(ids) != sorted(b.id for b in current):
        raise _stale_order()
    old_place = {b.id: place for place, b in enumerate(current, 1)}
    by_id = {b.id: b for b in current}
    changes = []
    for place, banner_id in enumerate(ids, 1):
        banner = by_id[banner_id]
        banner.position = place
        if old_place[banner_id] != place:
            before = f"Vị trí {old_place[banner_id]}"
            changes.append(audit_change(banner.description, before, f"Vị trí {place}"))
    if changes:
        detail = audit_detail(None, "Ảnh quảng cáo", changes)
        audit(session, actor, "settings.banner_order", "setting", "site_banner", detail)
        await session.commit()
    return [_out(by_id[i]) for i in ids]


async def remove(session: AsyncSession, actor: AuditActor, banner_id: int) -> None:
    await _lock_list(session)
    banner = await _get_locked(session, banner_id)
    code, name = _target(banner)
    changes = audit_changes(_LABELS, _audited(_values(banner)), {})
    audit(
        session,
        actor,
        "settings.banner_delete",
        "setting",
        code,
        audit_detail(None, name, changes),
    )
    await session.execute(delete(SiteBanner).where(SiteBanner.id == banner_id))
    await session.commit()
