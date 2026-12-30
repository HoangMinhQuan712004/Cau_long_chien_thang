"""Người quản trị thêm người chơi, điều khiển phòng thay Host (mục 335): ``play_rooms.manage``
cùng ``play_rooms.monitor``.

Cùng hàm nghiệp vụ với Host (``actions``, ``matches``) nên cùng luật và mã lỗi; khác ở chỗ vào được
cả phòng có Host chưa có tài khoản (khách đặt ở quầy), và mở được phòng cho khách đặt online chưa
là hội viên. Mọi lệnh cần Origin + ``Idempotency-Key`` + ``version`` (trừ mở phòng), trả
``MonitorRoomDetail`` mới nhất.
"""

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import SessionDep
from app.core.idempotency import IdempotencyDep
from app.core.middleware import require_origin
from app.core.permissions import Perm, Principal, require
from app.modules.members import api as members
from app.modules.play_rooms import actions, matches, monitor
from app.modules.play_rooms.common import Manager
from app.modules.play_rooms.models import PlayRoom
from app.modules.play_rooms.router import MatchNo, MemberId, RoomId, run_write
from app.modules.play_rooms.schemas import (
    AddGuestIn,
    AddMemberIn,
    FormatIn,
    LineupIn,
    MonitorRoomDetail,
    ResultIn,
    VersionIn,
)

router = APIRouter(
    prefix="/play-rooms/admin",
    tags=["admin: play rooms"],
    # Kết quả là chi tiết phòng (tên thật, mã HV) nên phải có cả quyền xem
    dependencies=[Depends(require_origin), Depends(require(Perm.PLAY_ROOMS_MONITOR))],
)

# Đứng trước ``room_id``: không có quyền -> 403 dù id ngoài khoảng
ManagerPrincipal = Annotated[Principal, Depends(require(Perm.PLAY_ROOMS_MANAGE))]


async def _run(
    session: AsyncSession,
    idem: IdempotencyDep,
    principal: Principal,
    action: Callable[[Manager], Awaitable[PlayRoom]],
) -> Response:
    by = Manager(principal.audit_actor)
    return await run_write(
        session,
        idem,
        principal.key,
        lambda: action(by),
        lambda room: monitor.room_view(session, room.id),
    )


@router.post(
    "/bookings/{code}/room",
    response_model=MonitorRoomDetail,
    dependencies=[Depends(require(Perm.MEMBER_MANAGE))],
)
async def open_room(
    principal: ManagerPrincipal,
    code: Annotated[str, Path(max_length=40, description="Mã con của khối booking")],
    idem: IdempotencyDep,
    session: SessionDep,
):
    """Mở phòng cho lượt ở ``bookings_without_room``: người đặt thành hội viên có tài khoản (mật
    khẩu ban đầu = SĐT, bắt đổi) và là Host. Cần ``member.manage``. Đã có phòng -> trả phòng đó;
    Host là người đặt sân mà chưa có tài khoản (``host_needs_account``) thì cũng tạo như vậy; Host
    không phải người đặt sân thì không tạo gì, phòng giữ nguyên.

    404 E-NOT-FOUND (không có booking; vé sự kiện) · 409 E-ROOM-17 (đã hủy / đã kết thúc) /
    E-MEM-10 (hội viên Ngừng)."""
    return await _run(session, idem, principal, lambda by: actions.open_room(session, by, code))


@router.post("/rooms/{room_id}/members", response_model=MonitorRoomDetail)
async def add_member(
    principal: ManagerPrincipal,
    room_id: RoomId,
    data: AddMemberIn,
    idem: IdempotencyDep,
    session: SessionDep,
):
    """Thêm hội viên có sẵn, vào phòng ngay, cuối Hàng chờ. 422 E-014 (không có mã) · 409 E-MEM-10
    (Ngừng) / E-ROOM-1/2/4/6/13."""
    return await _run(
        session,
        idem,
        principal,
        lambda by: actions.add_member(session, by, room_id, data.member_code, data.version),
    )


@router.post(
    "/rooms/{room_id}/guests",
    response_model=MonitorRoomDetail,
    dependencies=[Depends(require(Perm.MEMBER_MANAGE))],
)
async def add_guest(
    principal: ManagerPrincipal,
    room_id: RoomId,
    data: AddGuestIn,
    idem: IdempotencyDep,
    session: SessionDep,
):
    """Thêm khách mới: tạo hội viên (có mã HV, **chưa có tài khoản**) và vào phòng ngay. Tạo hồ sơ
    hội viên nên cần thêm quyền ``member.manage``. Hồ sơ tạm cùng SĐT, cùng tên thì nâng thành hội
    viên. Khách tự đăng ký bằng số này thì nhận lại hồ sơ. Không vào được phòng thì không tạo gì.

    422 E-001/E-002 · 409 E-018 (đã là hội viên: ``member_code``, ``full_name`` để gợi ý thêm người
    này) / E-MEM-1 (hồ sơ tạm khác tên) / E-MEM-10 (Ngừng) / E-ROOM-1/2/4/6/13."""
    guest = members.MemberCreateIn(**data.model_dump(exclude={"version"}))
    return await _run(
        session,
        idem,
        principal,
        lambda by: actions.add_guest(session, by, room_id, guest, data.version),
    )


@router.post("/rooms/{room_id}/members/{member_id}/kick", response_model=MonitorRoomDetail)
async def kick(
    principal: ManagerPrincipal,
    room_id: RoomId,
    member_id: MemberId,
    data: VersionIn,
    idem: IdempotencyDep,
    session: SessionDep,
):
    """Mời ra. 404 · 409 E-ROOM-15 (đang là Host, chuyển Host trước) / E-ROOM-1/5/6."""
    return await _run(
        session,
        idem,
        principal,
        lambda by: actions.kick(session, by, room_id, member_id, data.version),
    )


@router.post("/rooms/{room_id}/members/{member_id}/transfer-host", response_model=MonitorRoomDetail)
async def transfer_host(
    principal: ManagerPrincipal,
    room_id: RoomId,
    member_id: MemberId,
    data: VersionIn,
    idem: IdempotencyDep,
    session: SessionDep,
):
    """Chuyển Host cho người có ``can_be_host``. 404 · 409 E-ROOM-16 (chưa có tài khoản) /
    E-ROOM-15 (đang là Host) / E-ROOM-1/6."""
    return await _run(
        session,
        idem,
        principal,
        lambda by: actions.transfer_host(session, by, room_id, member_id, data.version),
    )


@router.put("/rooms/{room_id}/format", response_model=MonitorRoomDetail)
async def set_format(
    principal: ManagerPrincipal,
    room_id: RoomId,
    data: FormatIn,
    idem: IdempotencyDep,
    session: SessionDep,
):
    """Đổi thể thức; đã bốc thì xóa kết quả bốc. 409 E-ROOM-11 (đang chơi) / E-ROOM-1/6."""
    return await _run(
        session,
        idem,
        principal,
        lambda by: matches.set_format(session, by, room_id, data.format, data.version),
    )


@router.post("/rooms/{room_id}/draw", response_model=MonitorRoomDetail)
async def draw(
    principal: ManagerPrincipal,
    room_id: RoomId,
    data: VersionIn,
    idem: IdempotencyDep,
    session: SessionDep,
):
    """Bốc ngẫu nhiên / bốc lại. 409 E-ROOM-8 (chưa đủ người) / E-ROOM-11 / E-ROOM-1/6."""
    return await _run(
        session, idem, principal, lambda by: matches.draw(session, by, room_id, data.version)
    )


@router.put("/rooms/{room_id}/lineup", response_model=MonitorRoomDetail)
async def set_lineup(
    principal: ManagerPrincipal,
    room_id: RoomId,
    data: LineupIn,
    idem: IdempotencyDep,
    session: SessionDep,
):
    """Xếp đội bằng ``members[].id``. 422 E-ROOM-12 · 409 E-ROOM-11 / E-ROOM-1/6."""
    return await _run(
        session,
        idem,
        principal,
        lambda by: matches.set_lineup(session, by, room_id, data.team_a, data.team_b, data.version),
    )


@router.post("/rooms/{room_id}/start", response_model=MonitorRoomDetail)
async def start(
    principal: ManagerPrincipal,
    room_id: RoomId,
    data: VersionIn,
    idem: IdempotencyDep,
    session: SessionDep,
):
    """Bắt đầu trận vừa bốc / xếp, từ ``can_start_from``. 409 E-ROOM-8 / E-ROOM-10 / E-ROOM-1/6."""
    return await _run(
        session, idem, principal, lambda by: matches.start(session, by, room_id, data.version)
    )


@router.post("/rooms/{room_id}/matches/{no}/result", response_model=MonitorRoomDetail)
async def save_result(
    principal: ManagerPrincipal,
    room_id: RoomId,
    no: MatchNo,
    data: ResultIn,
    idem: IdempotencyDep,
    session: SessionDep,
):
    """Lưu tỉ số trận đang chơi, một lần, không sửa. 422 E-ROOM-9 · 409 E-ROOM-1/6."""
    return await _run(
        session,
        idem,
        principal,
        lambda by: matches.save_result(
            session, by, room_id, no, data.score_a, data.score_b, data.version
        ),
    )
