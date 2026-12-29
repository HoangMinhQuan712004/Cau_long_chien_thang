"""Import mọi model để Alembic autogenerate nhìn thấy đầy đủ metadata."""

from app.core.audit import AuditLog
from app.core.db import Base
from app.core.idempotency import IdempotencyKey
from app.core.settings_store import AppSetting, SiteLogo
from app.modules.auth.models import AdminSession, OtpCode, RolePermission, User, UserAvatar
from app.modules.booking_engine import models as booking_engine_models
from app.modules.content.models import Post
from app.modules.court_videos.models import CourtVideo
from app.modules.device_link.models import DeviceCourt
from app.modules.member_inbox.models import MemberNotification
from app.modules.members.models import Customer, CustomerAvatar, Racket
from app.modules.payments.models import BankTransaction
from app.modules.play_rooms.models import PlayMatch, PlayRoom, PlayRoomMember, PlayRoomRequest
from app.modules.records.models import SpeedRecord
from app.modules.site_banners.models import SiteBanner
from app.modules.web_push.models import PushSubscription

__all__ = [
    "AdminSession",
    "AppSetting",
    "OtpCode",
    "AuditLog",
    "BankTransaction",
    "Base",
    "CourtVideo",
    "Customer",
    "CustomerAvatar",
    "DeviceCourt",
    "Racket",
    "RolePermission",
    "IdempotencyKey",
    "MemberNotification",
    "PlayMatch",
    "PlayRoom",
    "PlayRoomMember",
    "PlayRoomRequest",
    "Post",
    "PushSubscription",
    "SiteBanner",
    "SiteLogo",
    "SpeedRecord",
    "User",
    "UserAvatar",
    "booking_engine_models",
]
