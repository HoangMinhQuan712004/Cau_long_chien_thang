"""Giữ chỗ online (BR-002, 5 phút): hết hạn -> ``expired`` + trả khung (tắt allocation).

Hết ``expires_at`` là khung mở lại ngay (người dùng 13/11: bỏ "Sắp mở lại"). **Ân hạn**
``ONLINE_HOLD_GRACE_SECONDS`` (60 giây) chỉ còn để nhận tiền báo trễ: worker chờ hết ân hạn mới đóng
lượt. Thao tác đặt thì đóng ngay lượt quá hạn **đang chiếm chỗ muốn đặt** (``release_slots``: khung
sân chồng nhau; ``release_seats``: cùng sự kiện) để lấy lại được; lượt quá hạn khác vẫn còn ân hạn.
Tiền về trong ân hạn: chỗ chưa ai lấy -> vẫn nhận; đã bị lấy -> lượt đã ``expired`` -> cần hoàn.
Checkout hết hạn mà đã nhận một phần tiền -> phát ``checkout.expired`` để module thanh toán đánh
dấu các giao dịch đó cần hoàn (T-008 AC22).
"""

from datetime import datetime, timedelta

from sqlalchemy import TextClause, and_, or_, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.booking_engine import outbox
from app.modules.booking_engine.models import Hold


def _expire_checkouts(scope: str) -> TextClause:
    return text(
        f"""
        UPDATE booking.checkout c SET status = 'expired', updated_at = now()
        WHERE c.status = 'pending' AND {scope}
        RETURNING c.id, c.tenant_id, c.pay_ref, c.paid_amount
        """
    )


# Worker: mọi lượt đã quá hạn + ân hạn
_EXPIRE_PAST_GRACE = _expire_checkouts("c.expires_at <= now() - make_interval(secs => :grace)")

# Lượt quá hạn (kể cả trong ân hạn) có khung chồng lên một trong các khung muốn đặt
_EXPIRE_OVERLAPPING = _expire_checkouts(
    """
    c.expires_at <= now() AND EXISTS (
        SELECT 1 FROM booking.hold h
        JOIN booking.allocation a ON a.hold_id = h.id AND a.active
        JOIN unnest(
            CAST(:resource_ids AS bigint[]),
            CAST(:starts AS timestamptz[]),
            CAST(:ends AS timestamptz[])
        ) AS want(resource_id, start_at, end_at)
          ON a.resource_id = want.resource_id
         AND a.time_range && tstzrange(want.start_at, want.end_at, '[)')
        WHERE h.checkout_id = c.id
    )
    """
)

# Lượt mua vé quá hạn (kể cả trong ân hạn) của một sự kiện
_EXPIRE_SEATS = _expire_checkouts(
    """
    c.expires_at <= now() AND EXISTS (
        SELECT 1 FROM booking.hold h
        JOIN booking.session s ON s.id = h.session_id
        WHERE h.checkout_id = c.id AND s.tenant_id = :tenant_id AND s.code = :code
    )
    """
)

# Một câu lệnh: hết hạn giữ chỗ (không thuộc checkout: quá expires_at; thuộc checkout: checkout
# vừa hết hạn) và tắt allocation của chúng
_EXPIRE_HOLDS = text(
    """
    WITH expired AS (
        UPDATE booking.hold SET status = 'expired'
        WHERE status = 'active' AND (
            (checkout_id IS NULL AND expires_at <= now())
            OR checkout_id = ANY(CAST(:checkout_ids AS uuid[]))
        )
        RETURNING id
    ), freed AS (
        UPDATE booking.allocation a SET active = false
        FROM expired e
        WHERE a.hold_id = e.id AND a.active
        RETURNING a.id
    )
    SELECT (SELECT count(*) FROM expired) AS holds
    """
)


def grace() -> timedelta:
    return timedelta(seconds=settings.ONLINE_HOLD_GRACE_SECONDS)


def hold_visible(now: datetime):
    """Điều kiện SQL: giữ chỗ còn chiếm khung lúc ``now`` – tới đúng ``expires_at``."""
    return and_(Hold.status == "active", Hold.expires_at > now)


def seat_hold_counted(now: datetime):
    """Điều kiện SQL: giữ chỗ còn có thể thành vé / booking lúc ``now`` (đếm ghế sự kiện; chặn xóa,
    ngừng sân).

    Ghế của lượt mua vé (T-023) còn tính tới khi ``expire_holds`` nhả (checkout hết hạn sau ân
    hạn): tiền về hợp lệ cho lượt còn ``pending`` luôn có ghế, quầy không bán chồng lên.
    """
    return and_(
        Hold.status == "active",
        or_(Hold.checkout_id.isnot(None), Hold.expires_at > now),
    )


async def expire_holds(session: AsyncSession, grace_seconds: int) -> int:
    """Worker, mỗi 30 giây: đóng mọi lượt quá hạn + ân hạn (``ONLINE_HOLD_GRACE_SECONDS``).

    Không commit. Trả số giữ chỗ vừa hết hạn.
    """
    return await _expire(session, _EXPIRE_PAST_GRACE, {"grace": grace_seconds})


async def release_slots(session: AsyncSession, slots: list[tuple[int, datetime, datetime]]) -> None:
    """Gọi trước khi chiếm khung ``(resource_id, bắt đầu, kết thúc)``: đóng lượt quá hạn **chồng**
    lên các khung đó. Lượt quá hạn ở chỗ khác giữ nguyên, tiền về trong ân hạn vẫn được nhận."""
    params = {
        "resource_ids": [resource_id for resource_id, _, _ in slots],
        "starts": [start for _, start, _ in slots],
        "ends": [end for _, _, end in slots],
    }
    await _expire(session, _EXPIRE_OVERLAPPING, params)


async def release_seats(session: AsyncSession, tenant_id: int, event_code: str) -> None:
    """Gọi trước khi đếm chỗ của sự kiện: đóng lượt mua vé quá hạn của **sự kiện đó**. Phải gọi
    trước khi khóa dòng sự kiện (nhận tiền khóa checkout rồi mới tới sự kiện)."""
    await _expire(session, _EXPIRE_SEATS, {"tenant_id": tenant_id, "code": event_code})


async def _expire(session: AsyncSession, stmt: TextClause, params: dict) -> int:
    """Đóng các checkout do ``stmt`` chọn + giữ chỗ của chúng. ``UPDATE`` khóa dòng checkout giống
    lúc nhận tiền -> không đua với webhook (webhook xong trước thì lượt không còn ``pending``)."""
    checkouts = (await session.execute(stmt, params)).all()
    row = (
        await session.execute(_EXPIRE_HOLDS, {"checkout_ids": [str(c.id) for c in checkouts]})
    ).one()
    for c in checkouts:
        if c.paid_amount > 0:
            outbox.add_event(
                session,
                c.tenant_id,
                "checkout.expired",
                {"pay_ref": c.pay_ref, "paid_amount": c.paid_amount},
            )
    return int(row.holds)
