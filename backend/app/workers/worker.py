"""ARQ worker. Chạy: arq app.workers.worker.WorkerSettings"""

import logging
from datetime import UTC, datetime

from arq import Retry, cron
from arq.connections import RedisSettings

import app.models  # noqa: F401
import app.modules.member_area.handlers  # noqa: F401
import app.modules.member_inbox.handlers  # noqa: F401
import app.modules.members.handlers  # noqa: F401  (handler nhận sự kiện outbox)
import app.modules.notifications.handlers  # noqa: F401
import app.modules.payments.handlers  # noqa: F401
import app.modules.play_rooms.handlers  # noqa: F401
import app.modules.web_push.handlers  # noqa: F401
from app.core import audit, idempotency
from app.core.config import settings
from app.core.context import setup_logging
from app.core.db import SessionLocal
from app.modules.auth import otp as otp_service
from app.modules.auth import site_info
from app.modules.auth.models import OtpCode
from app.modules.booking_engine import api as booking_engine
from app.modules.device_link import api as device_link
from app.modules.member_area import handlers as member_area
from app.modules.member_inbox import api as member_inbox
from app.modules.notifications import email, zalo
from app.modules.play_rooms import lifecycle as play_rooms
from app.modules.web_push import jobs as web_push

setup_logging()
logger = logging.getLogger(__name__)


async def publish_booking_outbox(ctx) -> int:
    return await booking_engine.publish_outbox(SessionLocal)


async def expire_holds(ctx) -> int:
    async with SessionLocal() as session:
        count = await booking_engine.expire_holds(session)
        await session.commit()
    if count:
        logger.info("Expired %s booking holds", count)
    return count


async def purge_audit_log(ctx) -> int:
    async with SessionLocal() as session:
        count = await audit.purge_expired(session)
    if count:
        logger.info("Purged %s audit log rows older than %s", count, audit.RETENTION)
    return count


async def send_zalo_otp(ctx, code_id: int, otp: str) -> bool:
    """Gửi OTP qua Zalo; mã đã bị thay / đã dùng thì bỏ qua (tham số ``otp`` che khi log)."""
    async with SessionLocal() as session:
        row = await session.get(OtpCode, code_id)
        if row is None or row.used_at is not None or row.token_hash is not None:
            return False
        phone = row.phone
    return await zalo.send_otp(phone, otp)


EMAIL_RETRIES = 2  # số lần thử lại khi lỗi mạng / máy chủ thư bận


async def send_email_otp(ctx, code_id: int, otp: str) -> bool:
    """Gửi mã qua email tới địa chỉ ghi ở dòng mã; mã đã thay / đã dùng / hết hạn thì bỏ qua.

    Log không có mã, địa chỉ, mật khẩu: chỉ ``code_id`` + loại lỗi."""
    async with SessionLocal() as session:
        row = await session.get(OtpCode, code_id)
        if (
            row is None
            or row.email is None
            or row.used_at is not None
            or row.token_hash is not None
            or row.expires_at <= datetime.now(UTC)
        ):
            return False
        to, purpose, expires_at = row.email, row.purpose, row.expires_at
        site_name = await site_info.site_name(session)
    try:
        await email.send_otp(to, otp, purpose, expires_at, site_name)
        return True
    except email.EmailSendError as e:
        failure = e
    attempt = ctx["job_try"]
    if failure.retryable and attempt <= EMAIL_RETRIES:
        logger.warning("Chưa gửi được email mã %s (lần %s): %s", code_id, attempt, failure)
        raise Retry(defer=10 * attempt)
    logger.error("Không gửi được email mã %s (lần %s): %s", code_id, attempt, failure)
    return False


async def purge_otp_codes(ctx) -> int:
    async with SessionLocal() as session:
        return await otp_service.purge_old(session)


async def purge_idempotency_keys(ctx) -> int:
    async with SessionLocal() as session:
        return await idempotency.purge_expired(session)


async def play_rooms_tick(ctx) -> tuple[int, int]:
    """Tạo phòng còn thiếu (hôm nay + ngày mai) và đóng phòng quá giờ + 10 phút (T-017)."""
    async with SessionLocal() as session:
        return await play_rooms.tick(session)


async def purge_member_notifications(ctx) -> int:
    async with SessionLocal() as session:
        return await member_inbox.purge_old(session)


push_test = web_push.push_test
push_member_notification = web_push.push_member_notification
push_staff = web_push.push_staff


async def send_play_reminders(ctx) -> int:
    """Nhắc giờ chơi 60' trước (T-076): mỗi 5 phút, chống trùng trong ``notify_once``."""
    return await member_area.send_reminders()


async def sync_device_courts(ctx) -> int:
    """Máy đo tốc độ: phát ``match.start`` / ``match.stop`` còn thiếu cho từng sân."""
    return await device_link.sync_courts(ctx.get("device_link"))


async def refresh_record_marks(ctx) -> dict[str, int]:
    """Máy đo tốc độ: ghi mốc kỷ lục ngày / tuần / tháng / năm vào Redis."""
    return await device_link.refresh_marks(ctx["redis"])


async def startup(ctx) -> None:
    ctx["device_link"] = device_link.start(ctx["redis"])
    try:  # mốc có ngay khi worker lên, không chờ lượt cron đầu
        await device_link.refresh_marks(ctx["redis"])
    except Exception:
        logger.exception("Record marks could not be written at startup")


async def shutdown(ctx) -> None:
    link = ctx.get("device_link")
    if link is not None:
        await link.stop()


# Chỉ chạy khi bật nối máy đo (``MQTT_HOST``): không bật thì worker như cũ
_device_link_cron = (
    [
        cron(sync_device_courts, second=set(range(0, 60, 3)), unique=True),  # mỗi 3 giây
        cron(refresh_record_marks, second=20, unique=True),  # mỗi phút
    ]
    if settings.device_link_enabled
    else []
)


class WorkerSettings:
    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)
    on_startup = startup
    on_shutdown = shutdown
    functions = [
        publish_booking_outbox,
        expire_holds,
        purge_audit_log,
        purge_idempotency_keys,
        send_zalo_otp,
        send_email_otp,
        purge_otp_codes,
        play_rooms_tick,
        purge_member_notifications,
        push_test,
        push_member_notification,
        push_staff,
        send_play_reminders,
        sync_device_courts,
        refresh_record_marks,
    ]
    cron_jobs = [
        cron(publish_booking_outbox, second=set(range(0, 60, 2)), unique=True),  # mỗi 2 giây
        cron(expire_holds, second={0, 30}, unique=True),  # mỗi 30 giây
        cron(purge_audit_log, hour=3, minute=15, second=0),  # hằng ngày
        cron(purge_idempotency_keys, minute=5, second=0),  # mỗi giờ
        cron(purge_otp_codes, minute=35, second=0),  # mỗi giờ: mã quá 24 giờ
        cron(play_rooms_tick, second=10, unique=True),  # mỗi phút
        cron(purge_member_notifications, hour=3, minute=40, second=0),  # hằng ngày: > 90 ngày
        # Nhắc giờ chơi: phút chia hết cho 5 (17:00 nhắc buổi 18:00)
        cron(send_play_reminders, minute=set(range(0, 60, 5)), second=0, unique=True),
        *_device_link_cron,
    ]
