"""Ghi màn Hội viên (T-014, chỉnh T-020): thêm hội viên, sửa hồ sơ, tạo hồ sơ tạm, đặt mật khẩu.

Thêm hội viên / tạo hồ sơ tạm / đặt mật khẩu **không commit** – router chạy qua
``Idempotency.run`` (commit nghiệp vụ cùng kết quả, gửi lại cùng key -> kết quả cũ – T-020 AC3).
Sửa hồ sơ tự commit.
"""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import AuditActor, audit, audit_change, audit_detail
from app.core.errors import AppError
from app.modules.auth import api as auth
from app.modules.members import enrollment, rackets
from app.modules.members.audit_fields import member_detail, snapshot, temp_detail
from app.modules.members.models import Customer
from app.modules.members.profiles import (
    CODE_RE,
    ask_desk,
    by_ref,
    commit_or_conflict,
    ensure_phone_free,
    forbidden,
    inactive_member,
    member_taken,
    next_code,
    not_found,
    ref_of,
    row_of,
    stale,
    temp_phone_taken,
    use_invite,
)
from app.modules.members.schemas import (
    MemberCan,
    MemberCreatedOut,
    MemberCreateIn,
    MemberPasswordOut,
    MemberRow,
    MemberUpdateIn,
    TempCreateIn,
)
from app.modules.members.self_service import mask_email
from app.modules.members.service import (
    check_birth_date,
    clean_name,
    clean_phone,
    name_key,
)


async def _new_code(session: AsyncSession) -> str:
    """Cấp mã HV dưới khóa advisory (transaction) – hai máy lưu cùng lúc không trùng mã."""
    await enrollment.lock_codes(session)
    return await next_code(session)


async def _insert_member(
    session: AsyncSession,
    actor: AuditActor,
    data: MemberCreateIn,
    *,
    hide_phone: bool = False,
    source: str = enrollment.COUNTER,
    account: bool = True,
) -> tuple[Customer, datetime | None]:
    """Hồ sơ hội viên mới + tài khoản đăng nhập (trừ khi ``account`` False) + nhật ký. Trả (hồ sơ,
    hạn đổi mật khẩu ban đầu – None khi không tạo tài khoản / SĐT đã có tài khoản)."""
    full_name, phone = clean_name(data.full_name), clean_phone(data.phone)
    await ensure_phone_free(session, phone)
    code = await _new_code(session)
    c = Customer(
        kind="member",
        member_code=code,
        full_name=full_name,
        phone=phone,
        gender=data.gender,
        birth_date=check_birth_date(data.birth_date),
        tier=data.tier,
        racket=rackets.clean_racket(data.racket),
        is_active=True,
        source=source,
    )
    # Màn Hội viên: có tài khoản đăng nhập ngay (T-015), cùng transaction. Gọi TRƯỚC ``add``: câu
    # SELECT bên trong autoflush hồ sơ -> trùng SĐT nổ ngoài ``commit_or_conflict`` (500)
    expires_at = None
    if account:
        expires_at = await auth.create_member_account(session, phone, full_name)
    session.add(c)
    detail = member_detail(c, hide_phone=hide_phone)
    audit(session, actor, "member.create", "customer", code, detail)
    # Hai máy lưu cùng SĐT: UNIQUE bắt ở flush -> báo trùng như kiểm trước
    await commit_or_conflict(session, phone, flush_only=True)
    return c, expires_at


async def create_member(
    session: AsyncSession, actor: AuditActor, data: MemberCreateIn
) -> MemberCreatedOut:
    """Thêm hội viên. SĐT đã thuộc hội viên -> E-018; đã có hồ sơ tạm -> E-MEM-1 (SRS E-004,
    T-020 AC1 – không nâng hồ sơ tạm). Không commit.

    Kèm ``account_created`` + hạn đổi mật khẩu ban đầu (T-026) – không bao giờ trả mật khẩu."""
    c, expires_at = await _insert_member(session, actor, data)
    await session.refresh(c)
    row = await row_of(session, c)
    return MemberCreatedOut(
        **row.model_dump(),
        account_created=expires_at is not None,
        initial_password_expires_at=expires_at,
    )


async def add_guest(session: AsyncSession, actor: AuditActor, data: MemberCreateIn) -> int:
    """Khách mới người quản trị nhập vào phòng chơi (mục 335) -> id hồ sơ hội viên. Không commit.

    **Không tạo tài khoản** (người dùng chốt 30/12, thay KV-10): khách tự đăng ký bằng số của mình
    thì nhận lại đúng hồ sơ này.

    - SĐT mới: hội viên mới, nguồn quầy.
    - Hồ sơ tạm cùng tên (bỏ dấu, hoa thường, khoảng trắng): nâng trên cùng dòng, giữ lịch sử đặt
      sân và Họ tên của hồ sơ. Khác tên -> E-MEM-1.
    - Đã là hội viên -> E-018 kèm ``member_code``; đang Ngừng -> E-MEM-10.
    """
    full_name, phone = clean_name(data.full_name), clean_phone(data.phone)
    c = await _claim_phone(session, phone)
    if c is None:
        c, _ = await _insert_member(session, actor, data, hide_phone=True, account=False)
        return c.id
    if c.kind == "member":
        if not c.is_active:
            raise inactive_member(c.member_code, c.full_name)
        raise member_taken(c)
    if name_key(c.full_name) != name_key(full_name):
        raise await temp_phone_taken(session, c)
    await _promote(session, actor, c, gender=data.gender, tier=data.tier, account=False)
    return c.id


async def add_guest_by_host(session: AsyncSession, actor: AuditActor, data: MemberCreateIn) -> int:
    """Host thêm khách vãng lai (mục 335) -> id hồ sơ. Không commit.

    **Không bao giờ tạo tài khoản**: mật khẩu ban đầu của sân là SĐT, Host gõ số người khác là vào
    được. SĐT mới -> hội viên nguồn ``room_host``. Hồ sơ tạm / hội viên chưa có tài khoản, cùng tên
    -> dùng hồ sơ đó (tạm thì nâng), không ghi đè gì. Hội viên có tài khoản -> E-MEM-11. Còn lại ->
    E-MEM-12, một câu cho mọi lý do; các nhánh này tra như nhau rồi mới xét."""
    full_name, phone = clean_name(data.full_name), clean_phone(data.phone)
    c = await _claim_phone(session, phone)
    has_account = phone in await auth.phones_with_account(session, {phone})
    linked = phone in await auth.linked_phones(session, {phone})
    is_member = c is not None and c.kind == "member"
    if is_member and c.is_active and linked:
        raise use_invite()
    if has_account:
        raise ask_desk()
    if c is None:
        try:
            c, _ = await _insert_member(
                session,
                actor,
                data,
                hide_phone=True,
                source=enrollment.ROOM_HOST,
                account=False,
            )
        except AppError:  # quầy vừa lưu cùng SĐT: E-018 / E-MEM-1 có tên, mã HV
            raise ask_desk() from None
        return c.id
    if not c.is_active or name_key(c.full_name) != name_key(full_name):
        raise ask_desk()
    if not is_member:
        await _promote(
            session,
            actor,
            c,
            gender=c.gender or data.gender,
            tier=data.tier,
            source=enrollment.ROOM_HOST,
            account=False,
        )
    return c.id


async def ensure_booker(
    session: AsyncSession, actor: AuditActor, full_name: str, phone: str
) -> int:
    """Người đặt online thành hội viên có tài khoản để làm Host (KV-15) -> id hồ sơ. Không commit.

    Như ``add_guest`` nhưng SĐT đã gắn với booking nên không so tên: hồ sơ tạm cùng số thì nâng, giữ
    Họ tên của hồ sơ; hội viên chưa có tài khoản nào (thêm từ phòng chơi – KV-20) thì tạo tài khoản;
    đã có tài khoản thì không đổi gì. Hội viên Ngừng -> E-MEM-10."""
    c = await _claim_phone(session, phone)
    if c is None:
        data = MemberCreateIn(full_name=full_name, phone=phone)
        c, _ = await _insert_member(session, actor, data, hide_phone=True)
    elif c.kind == "temp":
        await _promote(session, actor, c)
    elif not c.is_active:
        raise inactive_member(c.member_code, c.full_name)
    elif await auth.create_member_account(session, phone, c.full_name) is not None:
        change = audit_change("Tài khoản web", None, "Đã tạo")
        detail = audit_detail(c.member_code, c.full_name, [change])
        audit(session, actor, "member.update", "customer", c.member_code, detail)
    return c.id


async def promote_players(session: AsyncSession, actor: AuditActor, ids: set[int]) -> None:
    """Hồ sơ tạm trong ``ids`` (khách đặt ở quầy sắp vào trận) thành hội viên nguồn quầy, cùng id;
    hội viên thì không đổi gì. Không commit.

    **Không tạo tài khoản**: mật khẩu ban đầu là SĐT, phải do nhân viên bấm tạo. Khóa hết các SĐT
    (theo thứ tự) rồi mới khóa mã HV, nếu không thì chờ chéo với người đang đăng ký bằng số thứ hai.
    """
    phones = list(
        await session.scalars(
            select(Customer.phone)
            .where(Customer.id.in_(sorted(ids)), Customer.kind == "temp")
            .order_by(Customer.phone)
        )
    )
    if not phones:
        return
    for phone in phones:
        await auth.lock_phone(session, phone)
    await enrollment.lock_codes(session)
    for phone in phones:
        c = await enrollment.lock_by_phone(session, phone)
        if c is not None and c.kind == "temp":  # khách có thể vừa tự đăng ký xong
            await _promote(session, actor, c, account=False)


async def _claim_phone(session: AsyncSession, phone: str) -> Customer | None:
    """Hồ sơ đang giữ SĐT, đã khóa. Khóa SĐT -> mã HV -> dòng hồ sơ, cùng thứ tự với đăng ký
    (``ensure_member_for_phone``)."""
    await auth.lock_phone(session, phone)
    await enrollment.lock_codes(session)
    return await enrollment.lock_by_phone(session, phone)


async def _promote(
    session: AsyncSession,
    actor: AuditActor,
    c: Customer,
    gender: str | None = None,
    tier: str | None = None,
    source: str = enrollment.COUNTER,
    account: bool = True,
) -> None:
    """Hồ sơ tạm -> hội viên trên cùng dòng, có tài khoản (trừ khi ``account`` False), ghi nhật
    ký."""
    before = snapshot(c)
    enrollment.promote_temp(c, await next_code(session), source)
    c.gender, c.tier = gender or c.gender, tier
    await session.flush()
    if account:
        await auth.create_member_account(session, c.phone, c.full_name)
    audit(session, actor, "member.promote", "customer", c.member_code, member_detail(c, before))


TEMP_FIELDS = {"full_name", "gender"}


async def update_profile(
    session: AsyncSession, actor: AuditActor, ref: str, data: MemberUpdateIn, can: MemberCan
) -> MemberRow:
    """Sửa hội viên (không đổi SĐT) hoặc hồ sơ tạm (chỉ họ tên, giới tính)."""
    c = await by_ref(session, ref, lock=True)
    if c.version != data.version:  # T-020 AC4: máy khác (hoặc hội viên tự sửa) vừa lưu
        raise stale()
    changes = data.model_dump(exclude_unset=True, exclude={"version"})
    if c.kind == "temp" and set(changes) - TEMP_FIELDS:
        raise AppError("E-MEM-6", "Hồ sơ tạm chỉ sửa được họ tên và giới tính.", 422)
    if "is_active" in changes:
        if changes["is_active"] is None:
            raise AppError("E-001", "Giá trị không hợp lệ.", 422)
        if changes["is_active"] != c.is_active and not can.edit_status:
            raise forbidden()
    if "full_name" in changes:
        changes["full_name"] = clean_name(changes["full_name"] or "")
    if "racket" in changes:
        changes["racket"] = rackets.clean_racket(changes["racket"])
    if "birth_date" in changes:
        check_birth_date(changes["birth_date"])
    before = snapshot(c)
    changed = sorted(k for k, v in changes.items() if getattr(c, k) != v)
    for field in changed:
        setattr(c, field, changes[field])
    if changed:
        c.version += 1
    if "is_active" in changed:  # Ngừng -> khóa tài khoản khách cùng SĐT; Hoạt động -> mở (T-015)
        await auth.set_customer_account_active(session, c.phone, c.is_active)
    if changed:
        action = "member.update" if c.kind == "member" else "member.temp.update"
        audit(session, actor, action, "customer", ref_of(c), member_detail(c, before))
    await session.commit()  # SĐT không đổi -> không có xung đột UNIQUE
    await session.refresh(c)
    return await row_of(session, c)


async def set_password(
    session: AsyncSession, actor: AuditActor, code: str, password: str
) -> MemberPasswordOut:
    """Admin đặt mật khẩu cho tài khoản web của hội viên (theo SĐT hồ sơ). Không commit – router
    chạy qua ``Idempotency.run``. Chỉ hội viên (mã HV): mã sai / hồ sơ tạm -> 404 E-NOT-FOUND.

    Gỡ dấu xác minh email (giữ email): người từng vào được tài khoản có thể đã gắn email của họ để
    lấy lại mật khẩu mãi. Hội viên thật xác minh lại sau.
    Khóa SĐT -> hồ sơ -> tài khoản, cùng thứ tự với xác minh SĐT, đăng ký, sửa hồ sơ.
    Nhật ký không ghi mật khẩu, SĐT; email che."""
    if not CODE_RE.match(code):
        raise not_found()
    c = await by_ref(session, code)
    if c.kind != "member":
        raise not_found()
    await auth.lock_phone(session, c.phone)  # SĐT hồ sơ không đổi được
    await session.refresh(c, with_for_update=True)
    result = await auth.set_member_password(session, c.phone, c.full_name, password, c.is_active)
    changes = [audit_change("Mật khẩu", None, "Đã đặt lại")]
    if c.email_verified_at is not None:
        c.email_verified_at = None
        changes.append(audit_change("Xác minh email", mask_email(c.email), None))
    if result.created:
        changes.append(audit_change("Tài khoản web", None, "Đã tạo"))
    detail = audit_detail(c.member_code, c.full_name, changes)
    audit(session, actor, "member.password_reset", "customer", c.member_code, detail)
    return MemberPasswordOut(
        account_created=result.created,
        signed_out=result.signed_out,
        account_active=result.active,
    )


async def create_temp(session: AsyncSession, actor: AuditActor, data: TempCreateIn) -> MemberRow:
    full_name, phone = clean_name(data.full_name), clean_phone(data.phone)
    await ensure_phone_free(session, phone)
    c = Customer(kind="temp", full_name=full_name, phone=phone, gender=data.gender, is_active=True)
    session.add(c)
    # flush trước để có public_id (server default) ghi vào nhật ký; trùng SĐT bắt ngay ở đây
    await commit_or_conflict(session, phone, flush_only=True)
    detail = temp_detail(full_name, phone, data.gender)
    audit(session, actor, "member.temp.create", "customer", str(c.public_id), detail)
    await session.refresh(c)
    return await row_of(session, c)
