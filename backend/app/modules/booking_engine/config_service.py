"""Cấu hình tài nguyên, giờ hoạt động, ngày đặc biệt, bảng giá, báo giá (T-005 mục D).

Hàm ở đây **không commit** – lớp gọi (router qua idempotency, script seed, BFF) sở hữu transaction.
"""

from datetime import UTC, date, datetime, timedelta
from itertools import chain

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditActor, Value, audit, audit_change, audit_changes, audit_detail
from app.core.errors import AppError
from app.modules.booking_engine import occupancy, outbox
from app.modules.booking_engine.audit_fields import (
    RESOURCE_LABELS,
    SPECIAL_DAY_LABELS,
    active_label,
    hours_values,
    price_cell_label,
    vnd,
)
from app.modules.booking_engine.dto import (
    Actor,
    PriceCellOut,
    PriceTable,
    PriceTableUpdate,
    PublicOpeningHours,
    PublicPeakBands,
    PublicPrices,
    PublicResourceType,
    PublicSpecialDay,
    QuoteIn,
    QuoteItem,
    QuoteOut,
    ResourceCreate,
    ResourceList,
    ResourceOut,
    ResourceTypeOut,
    ResourceUpdate,
    SpecialDayIn,
    SpecialDayOut,
)
from app.modules.booking_engine.models import (
    BANDS,
    DAY_TYPES,
    RESOURCE_LIVE,
    PriceRule,
    Resource,
    ResourceSchedule,
    ResourceType,
    SpecialDay,
    Tenant,
)
from app.modules.booking_engine.pricing import (
    BAND_LABELS,
    day_type_of,
    slot_price,
    special_day_on,
)
from app.modules.booking_engine.schedules import (
    Hours,
    effective_on,
    ensure_whole_hours,
    pending_after,
    schedule_out,
    schedules_of,
    to_hhmm,
    validate_hours,
)
from app.modules.booking_engine.tenant import (
    get_tenant,
    resource_label,
    tenant_settings,
    today_of,
    tz_of,
)

NAME_MAX = 50
PRICE_MAX = 100_000_000
EXCLUSION_VIOLATION = "23P01"
UNIQUE_VIOLATION = "23505"
DEADLOCK_DETECTED = "40P01"
STALE_MESSAGE = "Dữ liệu vừa được thay đổi ở máy khác. Tải lại để xem bản mới nhất."


def _audit_actor(actor: Actor) -> AuditActor:
    return AuditActor(type=actor.type, id=actor.id, label=actor.label)


def _sqlstate(e: IntegrityError) -> str | None:
    return getattr(e.orig, "sqlstate", None)


def _not_found(what: str) -> AppError:
    return AppError("E-NOT-FOUND", f"Không tìm thấy {what}.", 404)


# ---------------------------------------------------------------- loại tài nguyên


async def _types(session: AsyncSession, tenant_id: int) -> list[ResourceType]:
    stmt = (
        select(ResourceType)
        .where(ResourceType.tenant_id == tenant_id)
        .order_by(ResourceType.sort, ResourceType.code)
    )
    return list((await session.scalars(stmt)).all())


async def _type_by_code(session: AsyncSession, tenant_id: int, code: str) -> ResourceType:
    row = await session.scalar(
        select(ResourceType).where(ResourceType.tenant_id == tenant_id, ResourceType.code == code)
    )
    if row is None:
        raise AppError("E-CFG-9", "Loại không hợp lệ.", 422)
    return row


async def upsert_resource_type(
    session: AsyncSession, tenant_id: int, code: str, name: str, sort: int = 0
) -> None:
    stmt = insert(ResourceType).values(tenant_id=tenant_id, code=code, name=name, sort=sort)
    stmt = stmt.on_conflict_do_update(
        index_elements=[ResourceType.tenant_id, ResourceType.code],
        set_={"name": stmt.excluded.name, "sort": stmt.excluded.sort},
    )
    await session.execute(stmt)


# ---------------------------------------------------------------- tài nguyên


async def _resource_by_code(
    session: AsyncSession, tenant_id: int, code: str, for_update: bool = False
) -> Resource:
    stmt = select(Resource).where(
        Resource.tenant_id == tenant_id, Resource.code == code.upper(), RESOURCE_LIVE
    )
    if for_update:
        stmt = stmt.with_for_update()
    row = await session.scalar(stmt)
    if row is None:
        raise _not_found(code)
    return row


async def lock_live_resources(session: AsyncSession, resource_ids: set[int]) -> None:
    """Gọi ngay trước khi tạo chỗ chiếm: giữ FOR KEY SHARE tới hết transaction, đụng FOR UPDATE của
    lệnh xóa sân -> hai bên chờ nhau, không lọt chỗ chiếm mới vào sân vừa xóa. Đã xóa -> 404."""
    found = await session.scalars(
        select(Resource.id)
        .where(Resource.id.in_(resource_ids), RESOURCE_LIVE)
        .order_by(Resource.id)
        .with_for_update(key_share=True, read=True)
    )
    if set(found) != resource_ids:
        raise _not_found("sân")


async def resource_names(session: AsyncSession, tenant_id: int) -> dict[str, str]:
    """Mã -> tên, **gồm cả sân đã xóa**: để lịch sử (kỷ lục...) vẫn hiện đúng tên."""
    stmt = select(Resource.code, Resource.name).where(Resource.tenant_id == tenant_id)
    return dict((await session.execute(stmt)).tuples().all())


def _clean_name(name: str, label: str) -> str:
    name = " ".join(name.split())
    if not name:
        raise AppError("E-CFG-1", f"Vui lòng nhập Tên {label}.", 422)
    if len(name) > NAME_MAX:
        raise AppError("E-CFG-1", f"Tên {label} tối đa {NAME_MAX} ký tự.", 422)
    return name


def _duplicate_name(label: str) -> AppError:
    return AppError("E-CFG-1", f"Tên {label} đã có. Vui lòng đặt tên khác.", 409)


async def _ensure_unique_name(
    session: AsyncSession, tenant_id: int, name: str, label: str, exclude_id: int | None = None
) -> None:
    stmt = select(Resource.id).where(
        Resource.tenant_id == tenant_id, func.lower(Resource.name) == name.lower(), RESOURCE_LIVE
    )
    if exclude_id is not None:
        stmt = stmt.where(Resource.id != exclude_id)
    if await session.scalar(stmt.limit(1)) is not None:
        raise _duplicate_name(label)


def _resource_out(
    r: Resource, rtype: ResourceType, versions: list[ResourceSchedule], today: date
) -> ResourceOut:
    return ResourceOut(
        code=r.code,
        name=r.name,
        resource_type_code=rtype.code,
        resource_type_name=rtype.name,
        sort_order=r.sort_order,
        is_active=r.is_active,
        version=r.version,
        schedule=schedule_out(effective_on(versions, today)),
        pending_schedule=schedule_out(pending_after(versions, today)),
    )


async def list_resources(session: AsyncSession, tenant_id: int) -> ResourceList:
    tenant = await get_tenant(session, tenant_id)
    today = today_of(tenant)
    types = await _types(session, tenant_id)
    by_id = {t.id: t for t in types}
    rows = (
        await session.scalars(
            select(Resource)
            .where(Resource.tenant_id == tenant_id, RESOURCE_LIVE)
            .order_by(Resource.sort_order, Resource.code)
        )
    ).all()
    schedules = await schedules_of(session, tenant_id)
    return ResourceList(
        items=[
            _resource_out(r, by_id[r.resource_type_id], schedules.get(r.id, []), today)
            for r in rows
        ],
        resource_types=[ResourceTypeOut(code=t.code, name=t.name) for t in types],
    )


async def _resource_view(session: AsyncSession, tenant_id: int, r: Resource) -> ResourceOut:
    tenant = await get_tenant(session, tenant_id)
    rtype = await session.get(ResourceType, r.resource_type_id)
    versions = (await schedules_of(session, tenant_id, [r.id])).get(r.id, [])
    return _resource_out(r, rtype, versions, today_of(tenant))


async def create_resource(
    session: AsyncSession, tenant_id: int, actor: Actor, data: ResourceCreate
) -> ResourceOut:
    # Khóa dòng tenant: cấp mã / thứ tự tuần tự, không trùng khi 2 máy cùng thêm
    tenant = await get_tenant(session, tenant_id, for_update=True)
    label = resource_label(tenant)
    name = _clean_name(data.name, label)
    rtype = await _type_by_code(session, tenant_id, data.resource_type_code)
    ensure_whole_hours([data.open_time, data.close_time, *chain(*data.peak_bands)])
    hours = validate_hours(data.open_time, data.close_time, data.peak_bands)
    await _ensure_unique_name(session, tenant_id, name, label)

    prefix = str(tenant_settings(tenant)["resource_code_prefix"])
    codes = await session.scalars(
        select(Resource.code).where(
            Resource.tenant_id == tenant_id, Resource.code.startswith(prefix)
        )
    )
    numbers = [int(c[len(prefix) :]) for c in codes if c[len(prefix) :].isdigit()]
    code = f"{prefix}{max(numbers, default=0) + 1:02d}"
    sort_order = (
        await session.scalar(
            select(func.max(Resource.sort_order)).where(Resource.tenant_id == tenant_id)
        )
        or 0
    ) + 1

    resource = Resource(
        tenant_id=tenant_id,
        code=code,
        name=name,
        resource_type_id=rtype.id,
        sort_order=sort_order,
        is_active=True,
        attributes={},
        version=1,
    )
    try:
        async with session.begin_nested():
            session.add(resource)
            await session.flush()
    except IntegrityError as e:
        if _sqlstate(e) == UNIQUE_VIOLATION:
            raise _duplicate_name(label) from None
        raise
    today = today_of(tenant)
    session.add(
        ResourceSchedule(
            tenant_id=tenant_id,
            resource_id=resource.id,
            effective_from=today,
            open_minute=hours.open_minute,
            close_minute=hours.close_minute,
            peak_bands=hours.peak_bands_hhmm,
            created_by_label=actor.label,
        )
    )
    after = {
        "name": name,
        "resource_type": rtype.name,
        **hours_values(hours),
        "is_active": active_label(True),
    }
    detail = audit_detail(code, name, audit_changes(RESOURCE_LABELS, {}, after))
    audit(session, _audit_actor(actor), "config.resource.create", "resource", code, detail)
    outbox.add_event(session, tenant_id, "config.resource.created", {"code": code})
    await session.flush()
    return await _resource_view(session, tenant_id, resource)


def _ensure_new_hours_whole(data: ResourceUpdate, base: Hours, old_bands: list) -> None:
    """Chỉ kiểm giá trị thật sự đổi: sân cũ có :30 vẫn sửa được phần khác."""
    pairs = (
        (data.open_time, to_hhmm(base.open_minute)),
        (data.close_time, to_hhmm(base.close_minute)),
    )
    times = [new for new, current in pairs if new and new != current]
    old = {tuple(band) for band in old_bands}
    new_bands = [tuple(band) for band in data.peak_bands or [] if tuple(band) not in old]
    ensure_whole_hours([*times, *chain(*new_bands)])


async def update_resource(
    session: AsyncSession, tenant_id: int, actor: Actor, code: str, data: ResourceUpdate
) -> ResourceOut:
    tenant = await get_tenant(session, tenant_id)
    label = resource_label(tenant)
    r = await _resource_by_code(session, tenant_id, code, for_update=True)
    if data.version != r.version:
        raise AppError("E-CFG-7", STALE_MESSAGE, 409)
    today = today_of(tenant)
    tomorrow = today + timedelta(days=1)
    tz = tz_of(tenant)
    changes: dict = {}
    # Giá trị hiển thị trước / sau cho Lịch sử thao tác
    before: dict[str, Value] = {}
    after: dict[str, Value] = {}
    extra: dict[str, str] = {}

    if data.name is not None:
        name = _clean_name(data.name, label)
        if name != r.name:
            await _ensure_unique_name(session, tenant_id, name, label, exclude_id=r.id)
            changes["name"] = {"from": r.name, "to": name}
            before["name"], after["name"] = r.name, name
            r.name = name

    if data.resource_type_code is not None:
        rtype = await _type_by_code(session, tenant_id, data.resource_type_code)
        if rtype.id != r.resource_type_id:
            old = await session.get(ResourceType, r.resource_type_id)
            changes["resource_type"] = {"from": old.code, "to": rtype.code}
            before["resource_type"], after["resource_type"] = old.name, rtype.name
            r.resource_type_id = rtype.id

    if data.is_active is not None and data.is_active != r.is_active:
        if not data.is_active:
            busy = await occupancy.unfinished(session, tenant_id, r.id, datetime.now(UTC), tz)
            if busy:
                raise AppError(
                    "E-CFG-4",
                    f"{label.capitalize()} còn {len(busy)} lịch chưa diễn ra xong. "
                    f"Đổi sân hoặc hủy các lịch này trước khi ngừng {label}.",
                    409,
                    **occupancy.listing(busy),
                )
        changes["is_active"] = {"from": r.is_active, "to": data.is_active}
        before["is_active"] = active_label(r.is_active)
        after["is_active"] = active_label(data.is_active)
        r.is_active = data.is_active

    if any(v is not None for v in (data.open_time, data.close_time, data.peak_bands)):
        versions = (await schedules_of(session, tenant_id, [r.id])).get(r.id, [])
        current = effective_on(versions, today)
        latest = pending_after(versions, today) or current
        if latest is None:
            raise RuntimeError(f"Resource {r.code} has no schedule")
        base = Hours.of(latest)
        _ensure_new_hours_whole(data, base, latest.peak_bands)
        hours = validate_hours(
            data.open_time or to_hhmm(base.open_minute),
            data.close_time or to_hhmm(base.close_minute),
            data.peak_bands if data.peak_bands is not None else latest.peak_bands,
        )
        if hours != base:
            outside = await occupancy.occupied_from(
                session,
                tenant_id,
                r.id,
                tomorrow,
                tz,
                outside=(hours.open_minute, hours.close_minute),
            )
            if outside:
                raise AppError(
                    "E-CFG-3",
                    f"Chưa đổi được giờ: còn {len(outside)} khung đã có người dùng "
                    "nằm ngoài giờ mới. "
                    f"Xử lý các khung này ở màn Đặt {label} rồi lưu lại.",
                    409,
                    **occupancy.listing(outside),
                )
            # Áp dụng từ ngày mai: ghi đè bản của ngày mai; quay về đúng lịch hiện tại = bỏ bản chờ
            await session.execute(
                delete(ResourceSchedule).where(
                    ResourceSchedule.resource_id == r.id,
                    ResourceSchedule.effective_from >= tomorrow,
                )
            )
            if current is None or Hours.of(current) != hours:
                session.add(
                    ResourceSchedule(
                        tenant_id=tenant_id,
                        resource_id=r.id,
                        effective_from=tomorrow,
                        open_minute=hours.open_minute,
                        close_minute=hours.close_minute,
                        peak_bands=hours.peak_bands_hhmm,
                        created_by_label=actor.label,
                    )
                )
            before.update(hours_values(base))
            after.update(hours_values(hours))
            extra["effective_from"] = f"{tomorrow:%d/%m/%Y}"
            changes["schedule"] = {
                "effective_from": tomorrow.isoformat(),
                "open_time": to_hhmm(hours.open_minute),
                "close_time": to_hhmm(hours.close_minute),
                "peak_bands": hours.peak_bands_hhmm,
            }

    if changes:
        r.version += 1
        r.updated_at = func.now()
        try:
            async with session.begin_nested():
                await session.flush()
        except IntegrityError as e:
            if _sqlstate(e) == UNIQUE_VIOLATION:
                raise _duplicate_name(label) from None
            raise
        cell_changes = audit_changes(RESOURCE_LABELS, before, after)
        detail = audit_detail(r.code, r.name, cell_changes, **extra)
        audit(session, _audit_actor(actor), "config.resource.update", "resource", r.code, detail)
        outbox.add_event(
            session, tenant_id, "config.resource.updated", {"code": r.code, "fields": list(changes)}
        )
        await session.flush()
        await session.refresh(r)
    return await _resource_view(session, tenant_id, r)


# ---------------------------------------------------------------- bảng giá


async def get_price_table(session: AsyncSession, tenant_id: int) -> PriceTable:
    tenant = await get_tenant(session, tenant_id)
    types = await _types(session, tenant_id)
    by_id = {t.id: t for t in types}
    rows = (await session.scalars(select(PriceRule).where(PriceRule.tenant_id == tenant_id))).all()
    order = {
        (t.id, d, b): i
        for i, (t, d, b) in enumerate((t, d, b) for t in types for d in DAY_TYPES for b in BANDS)
    }
    rows = sorted(rows, key=lambda p: order.get((p.resource_type_id, p.day_type, p.band), 1 << 30))
    return PriceTable(
        version=tenant.version,
        updated_at=tenant.prices_updated_at,
        updated_by=tenant.prices_updated_by,
        resource_types=[ResourceTypeOut(code=t.code, name=t.name) for t in types],
        prices=[
            PriceCellOut(
                resource_type_code=by_id[p.resource_type_id].code,
                day_type=p.day_type,
                band=p.band,
                price_per_hour=p.price_per_hour,
            )
            for p in rows
        ],
    )


def _invalid_price(message: str = "Giá phải là số nguyên lớn hơn 0.") -> AppError:
    return AppError("E-CFG-6", message, 422)


async def update_price_table(
    session: AsyncSession, tenant_id: int, actor: Actor, data: PriceTableUpdate
) -> PriceTable:
    tenant = await get_tenant(session, tenant_id, for_update=True)
    if data.version != tenant.version:
        raise AppError("E-CFG-7", STALE_MESSAGE, 409)
    types = {t.code: t for t in await _types(session, tenant_id)}
    cells: dict[tuple[str, str, str], int] = {}
    for cell in data.prices:
        if cell.resource_type_code not in types:
            raise AppError("E-CFG-9", "Loại không hợp lệ.", 422)
        key = (cell.resource_type_code, cell.day_type, cell.band)
        if key in cells:
            raise _invalid_price("Mỗi ô giá chỉ được gửi một lần.")
        if cell.price_per_hour <= 0:
            raise _invalid_price()
        if cell.price_per_hour > PRICE_MAX:  # câu riêng: "số nguyên > 0" gây hiểu nhầm ở đây
            raise _invalid_price(f"Giá tối đa {PRICE_MAX:,} đ/giờ.".replace(",", "."))
        cells[key] = cell.price_per_hour
    expected = {(t, d, b) for t in types for d in DAY_TYPES for b in BANDS}
    if set(cells) != expected:
        raise _invalid_price("Vui lòng nhập đủ giá cho mọi ô của bảng giá.")

    existing = {
        (p.resource_type_id, p.day_type, p.band): p.price_per_hour
        for p in await session.scalars(select(PriceRule).where(PriceRule.tenant_id == tenant_id))
    }
    cell_changes = []  # Lịch sử thao tác: 1 lần lưu = 1 dòng, mỗi ô đổi 1 cặp trước → sau
    for (type_code, day_type, band), price in sorted(cells.items()):
        type_id = types[type_code].id
        old = existing.get((type_id, day_type, band))
        if old == price:
            continue
        cell_changes.append(
            audit_change(
                price_cell_label(types[type_code].name, day_type, band), vnd(old), vnd(price)
            )
        )
        stmt = insert(PriceRule).values(
            tenant_id=tenant_id,
            resource_type_id=type_id,
            day_type=day_type,
            band=band,
            price_per_hour=price,
        )
        await session.execute(
            stmt.on_conflict_do_update(
                index_elements=[
                    PriceRule.tenant_id,
                    PriceRule.resource_type_id,
                    PriceRule.day_type,
                    PriceRule.band,
                ],
                set_={"price_per_hour": stmt.excluded.price_per_hour},
            )
        )
    tenant.version += 1
    tenant.prices_updated_at = func.now()
    tenant.prices_updated_by = actor.label
    audit(
        session,
        _audit_actor(actor),
        "config.price.update",
        "price_table",
        f"v{tenant.version}",
        audit_detail(None, "Bảng giá", cell_changes, version=tenant.version),
    )
    outbox.add_event(session, tenant_id, "config.price.updated", {"version": tenant.version})
    await session.flush()
    await session.refresh(tenant)
    return await get_price_table(session, tenant_id)


def _merge(bands: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[list[int]] = []
    for a, b in sorted(bands):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged]


def _earliest_open(hours: list[Hours]) -> str | None:
    return to_hhmm(min(h.open_minute for h in hours)) if hours else None


def _latest_close(hours: list[Hours]) -> str | None:
    return to_hhmm(max(h.close_minute for h in hours)) if hours else None


def _public_type(rtype: ResourceType, count: int, hours: list[Hours]) -> PublicResourceType:
    """Một loại sân kèm giờ trong ngày; hai khung cao điểm liền nhau tính như một khung."""
    distinct = {(h.open_minute, h.close_minute, *_merge(list(h.peak_bands))) for h in hours}
    return PublicResourceType(
        code=rtype.code,
        name=rtype.name,
        resource_count=count,
        open_time=_earliest_open(hours),
        close_time=_latest_close(hours),
        hours_vary=len(distinct) > 1,
    )


async def public_prices(
    session: AsyncSession, tenant_id: int, day: date | None = None
) -> PublicPrices:
    """Bảng giá công khai: chỉ loại có sân đang hoạt động; giờ / cao điểm / loại ngày theo ``day``
    (mặc định hôm nay). Danh sách Lễ/Tết luôn tính từ hôm nay tới hết năm."""
    tenant = await get_tenant(session, tenant_id)
    today = today_of(tenant)
    day = day or today
    types = await _types(session, tenant_id)
    active = list(
        await session.scalars(
            select(Resource).where(Resource.tenant_id == tenant_id, Resource.is_active.is_(True))
        )
    )
    count_by_type: dict[int, int] = {}
    for r in active:
        count_by_type[r.resource_type_id] = count_by_type.get(r.resource_type_id, 0) + 1
    shown = [t for t in types if count_by_type.get(t.id)]
    shown_ids = {t.id: t for t in shown}

    schedules = await schedules_of(session, tenant_id, [r.id for r in active])
    hours_by_type: dict[int, list[Hours]] = {}
    for r in active:
        sched = effective_on(schedules.get(r.id, []), day)
        if sched is not None:
            hours_by_type.setdefault(r.resource_type_id, []).append(Hours.of(sched))
    all_hours = list(chain.from_iterable(hours_by_type.values()))

    rows = await session.scalars(
        select(PriceRule).where(
            PriceRule.tenant_id == tenant_id, PriceRule.resource_type_id.in_(list(shown_ids))
        )
    )
    order = {
        (t.id, d, b): i
        for i, (t, d, b) in enumerate((t, d, b) for t in shown for d in DAY_TYPES for b in BANDS)
    }
    prices = sorted(rows, key=lambda p: order.get((p.resource_type_id, p.day_type, p.band), 0))
    specials = await session.scalars(
        select(SpecialDay)
        .where(
            SpecialDay.tenant_id == tenant_id,
            SpecialDay.date_to >= today,
            SpecialDay.date_from <= date(today.year, 12, 31),
        )
        .order_by(SpecialDay.date_from)
    )
    special = await special_day_on(session, tenant_id, day)
    return PublicPrices(
        updated_at=tenant.prices_updated_at,
        resource_types=[
            _public_type(t, count_by_type[t.id], hours_by_type.get(t.id, [])) for t in shown
        ],
        prices=[
            PriceCellOut(
                resource_type_code=shown_ids[p.resource_type_id].code,
                day_type=p.day_type,
                band=p.band,
                price_per_hour=p.price_per_hour,
            )
            for p in prices
        ],
        opening_hours=PublicOpeningHours(
            earliest_open=_earliest_open(all_hours),
            latest_close=_latest_close(all_hours),
        ),
        peak_bands=[
            PublicPeakBands(
                resource_type_code=t.code,
                bands=[
                    (to_hhmm(a), to_hhmm(b))
                    for a, b in _merge(
                        [band for h in hours_by_type.get(t.id, []) for band in h.peak_bands]
                    )
                ],
            )
            for t in shown
        ],
        special_days=[
            PublicSpecialDay(date_from=d.date_from, date_to=d.date_to, name=d.name)
            for d in specials
        ],
        day_type=day_type_of(day, special is not None),
    )


# ---------------------------------------------------------------- ngày Lễ / Tết


def _special_out(row: SpecialDay) -> SpecialDayOut:
    return SpecialDayOut(
        id=row.id,
        date_from=row.date_from,
        date_to=row.date_to,
        name=row.name,
        day_type="holiday",
    )


async def list_special_days(
    session: AsyncSession, tenant_id: int, year: int | None = None
) -> list[SpecialDayOut]:
    stmt = select(SpecialDay).where(SpecialDay.tenant_id == tenant_id)
    if year is not None:
        stmt = stmt.where(
            SpecialDay.date_from >= date(year, 1, 1), SpecialDay.date_from <= date(year, 12, 31)
        )
    rows = await session.scalars(stmt.order_by(SpecialDay.date_from))
    return [_special_out(r) for r in rows]


async def _check_special_clash(
    session: AsyncSession,
    tenant_id: int,
    date_from: date,
    date_to: date,
    exclude_id: int | None = None,
) -> None:
    """E-CFG-8 khi khoảng chồng một ngày Lễ/Tết khác (sửa: bỏ qua chính mục đang sửa)."""
    stmt = select(SpecialDay).where(
        SpecialDay.tenant_id == tenant_id,
        SpecialDay.date_from <= date_to,
        SpecialDay.date_to >= date_from,
    )
    if exclude_id is not None:
        stmt = stmt.where(SpecialDay.id != exclude_id)
    clash = await session.scalar(stmt.order_by(SpecialDay.date_from).limit(1))
    if clash is not None:
        day = max(date_from, clash.date_from)
        raise AppError("E-CFG-8", f"Ngày {day:%d/%m} đã nằm trong {clash.name}.", 409)


async def _flush_special(session: AsyncSession) -> None:
    """Ghi xuống DB; hai lần thêm / sửa cùng lúc chồng nhau -> exclusion constraint -> E-CFG-8."""
    try:
        async with session.begin_nested():
            await session.flush()
    except DBAPIError as e:
        # Hai người lưu trùng ngày cùng lúc có thể chờ lẫn nhau -> Postgres hủy một bên (deadlock)
        if getattr(e.orig, "sqlstate", None) in (EXCLUSION_VIOLATION, DEADLOCK_DETECTED):
            raise AppError(
                "E-CFG-8", "Khoảng ngày vừa được thêm vào một ngày Lễ/Tết khác.", 409
            ) from None
        raise


def _special_values(row: SpecialDay) -> dict[str, str]:
    return {
        "date_from": row.date_from.isoformat(),
        "date_to": row.date_to.isoformat(),
        "name": row.name,
    }


async def create_special_day(
    session: AsyncSession, tenant_id: int, actor: Actor, data: SpecialDayIn
) -> SpecialDayOut:
    date_from = data.date_from
    date_to = data.date_to or data.date_from
    await _check_special_clash(session, tenant_id, date_from, date_to)
    row = SpecialDay(tenant_id=tenant_id, date_from=date_from, date_to=date_to, name=data.name)
    session.add(row)
    await _flush_special(session)
    audit(
        session,
        _audit_actor(actor),
        "config.special_day.create",
        "special_day",
        str(row.id),
        {"date_from": date_from.isoformat(), "date_to": date_to.isoformat(), "name": row.name},
    )
    outbox.add_event(
        session,
        tenant_id,
        "config.special_day.created",
        {"id": row.id, "date_from": date_from.isoformat(), "date_to": date_to.isoformat()},
    )
    await session.flush()
    return _special_out(row)


async def update_special_day(
    session: AsyncSession, tenant_id: int, actor: Actor, special_day_id: int, data: SpecialDayIn
) -> SpecialDayOut:
    """Sửa ngày / tên (T-063). Không đổi giá booking, vé đã có (chốt giá lúc đặt)."""
    row = await session.scalar(
        select(SpecialDay)
        .where(SpecialDay.tenant_id == tenant_id, SpecialDay.id == special_day_id)
        .with_for_update()
    )
    if row is None:
        raise _not_found("ngày Lễ/Tết")
    date_from = data.date_from
    date_to = data.date_to or data.date_from
    await _check_special_clash(session, tenant_id, date_from, date_to, exclude_id=row.id)
    before = _special_values(row)
    row.date_from, row.date_to, row.name = date_from, date_to, data.name
    await _flush_special(session)
    after = _special_values(row)
    if after != before:
        audit(
            session,
            _audit_actor(actor),
            "config.special_day.update",
            "special_day",
            str(row.id),
            audit_detail(str(row.id), row.name, audit_changes(SPECIAL_DAY_LABELS, before, after)),
        )
        outbox.add_event(
            session,
            tenant_id,
            "config.special_day.updated",
            {"id": row.id, "before": before, "after": after},
        )
        await session.flush()
    return _special_out(row)


async def delete_special_day(
    session: AsyncSession, tenant_id: int, actor: Actor, special_day_id: int
) -> None:
    row = await session.scalar(
        select(SpecialDay)
        .where(SpecialDay.tenant_id == tenant_id, SpecialDay.id == special_day_id)
        .with_for_update()
    )
    if row is None:
        raise _not_found("ngày Lễ/Tết")
    detail = {
        "date_from": row.date_from.isoformat(),
        "date_to": row.date_to.isoformat(),
        "name": row.name,
    }
    await session.delete(row)
    audit(
        session,
        _audit_actor(actor),
        "config.special_day.delete",
        "special_day",
        str(special_day_id),
        detail,
    )
    outbox.add_event(
        session, tenant_id, "config.special_day.deleted", {"id": special_day_id, **detail}
    )
    await session.flush()


# ---------------------------------------------------------------- báo giá


def _not_sold(message: str) -> AppError:
    return AppError("E-CFG-10", message, 422)


async def price_slots(
    session: AsyncSession, tenant: Tenant, r: Resource, day: date, start_hour: int, end_hour: int
) -> tuple[str, list[QuoteItem]]:
    """Kiểm khung bán được + giá từng khung 1 giờ (D1–D3, BR-009). Trả (loại ngày, các khung).

    Không bán (sân ngừng, ngoài giờ, giờ sai) -> ``E-CFG-10``; thiếu giá -> ``E-019``.
    """
    tenant_id = tenant.id
    label = resource_label(tenant)
    if start_hour >= end_hour:
        raise _not_sold("Giờ kết thúc phải sau giờ bắt đầu.")
    versions = (await schedules_of(session, tenant_id, [r.id])).get(r.id, [])
    sched = effective_on(versions, day)
    if not r.is_active or sched is None:
        raise _not_sold(f"{r.name} không nhận đặt vào ngày {day:%d/%m/%Y}.")
    hours = Hours.of(sched)
    for h in range(start_hour, end_hour):
        if not hours.sells(h * 60, h * 60 + 60):
            raise _not_sold(f"Khung {h:02d}:00–{h + 1:02d}:00 của {r.name} không bán.")

    special = await special_day_on(session, tenant_id, day)
    day_type = day_type_of(day, special is not None)
    prices = {
        p.band: p.price_per_hour
        for p in await session.scalars(
            select(PriceRule).where(
                PriceRule.tenant_id == tenant_id,
                PriceRule.resource_type_id == r.resource_type_id,
                PriceRule.day_type == day_type,
            )
        )
    }
    items: list[QuoteItem] = []
    for h in range(start_hour, end_hour):
        needed = {"peak" if hours.is_peak(m) else "offpeak" for m in (h * 60, h * 60 + 30)}
        if not needed <= prices.keys():
            raise AppError(
                "E-019",
                f"Chưa có giá cho {label} này vào ngày {day:%d/%m/%Y}. "
                "Vui lòng kiểm tra Sân & bảng giá.",
                422,
            )
        band, price = slot_price(hours, h * 60, prices)
        items.append(
            QuoteItem(
                start_time=f"{h:02d}:00",
                end_time=to_hhmm((h + 1) * 60),
                band=band,
                label=BAND_LABELS[band],
                price=price,
            )
        )
    return day_type, items


async def quote(session: AsyncSession, tenant_id: int, data: QuoteIn) -> QuoteOut:
    tenant = await get_tenant(session, tenant_id)
    if data.start_hour >= data.end_hour:
        raise _not_sold("Giờ kết thúc phải sau giờ bắt đầu.")
    r = await _resource_by_code(session, tenant_id, data.resource_code)
    day_type, items = await price_slots(
        session, tenant, r, data.date, data.start_hour, data.end_hour
    )
    return QuoteOut(
        resource_code=r.code,
        resource_name=r.name,
        date=data.date,
        day_type=day_type,
        price_version=tenant.version,
        items=items,
        total_amount=sum(i.price for i in items),
    )
