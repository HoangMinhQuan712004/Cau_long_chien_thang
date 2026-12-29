"""Phòng chơi (T-017). Không trả SĐT của ai (AC7, SEC2); id người = id dòng thành viên phòng."""

import datetime as dt
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from pydantic_core import PydanticCustomError

from app.modules.auth import api as auth
from app.modules.members import api as members

Format = Literal["2v2", "1v1"]
Phase = Literal["upcoming", "ongoing", "closed"]
Role = Literal["host", "member", "outsider"]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VersionIn(_In):
    version: int = Field(description="``version`` của phòng lúc người dùng bấm (AC21)")


def _phone(value: str) -> str:
    phone = auth.normalize_phone(value)
    if phone is None:
        raise PydanticCustomError("invalid_phone", "Số điện thoại không hợp lệ.")
    return phone


class InviteIn(_In):
    phone: Annotated[str, Field(max_length=20), AfterValidator(_phone)] = Field(
        description="SĐT **đầy đủ** của hội viên được mời (chuẩn hóa như đăng nhập)"
    )
    version: int


class PersonOut(BaseModel):
    display_name: str = Field(description="Biệt danh nếu có, không thì Họ tên")
    avatar_url: str | None = Field(description="Ảnh đại diện; null -> FE hiện chữ cái đầu")


class TierRange(BaseModel):
    min: str | None = Field(description="Hạng thấp nhất (null = không giới hạn dưới)")
    max: str | None = Field(description="Hạng cao nhất (null = không giới hạn trên)")


JoinBlock = Literal["out_of_range", "unranked"]


class RoomCard(BaseModel):
    """Thẻ phòng ở Danh sách sân (AC6)."""

    id: int
    resource_name: str = Field(description='"Sân 1"')
    resource_type_name: str = Field(description="Loại sân")
    start_at: dt.datetime
    end_at: dt.datetime
    phase: Literal["upcoming", "ongoing"]
    status: Literal["open", "ended"] = Field(
        description="ended: phòng đã đóng hoặc buổi đã hủy, chỉ có ở kết quả tìm (T-054): nhãn "
        "“Đã kết thúc”, vào xem chỉ đọc, không xin vào. Khi đó my_join_block, my_invite_id là "
        "null, my_join_pending là false"
    )
    can_view: bool = Field(
        description="false: phòng ended và mình không phải người trong phòng – ẩn “Xem phòng”, "
        "``members`` rỗng, ``member_count`` 0; mở trực tiếp sẽ 404 (T-054)"
    )
    play_date: dt.date = Field(description="Ngày chơi (giờ Việt Nam)")
    host: PersonOut
    members: list[PersonOut] = Field(description="Cụm avatar (Host đứng đầu)")
    member_count: int
    capacity: int = Field(description="8 người / sân, tính cả Host")
    is_mine: bool = Field(description='Mình đang trong phòng (tag "Bạn", nút "Vào phòng")')
    my_join_pending: bool = Field(description='Đã "Xin vào", đang chờ Host duyệt')
    my_invite_id: int | None = Field(description='Lời mời đang chờ mình ("Nhận lời mời")')
    tier_range: TierRange | None = Field(description="Khoảng hạng của phòng (T-031); null = mở")
    my_join_block: JoinBlock | None = Field(
        description="Mình không vào được vì hạng (nút Xin vào mờ): ngoài khoảng / chưa xếp hạng"
    )
    version: int


class RoomList(BaseModel):
    date: dt.date = Field(description="Hôm nay (giờ Việt Nam)")
    ongoing_count: int = Field(description="Đang diễn ra")
    upcoming_count: int = Field(description="Sắp diễn ra")
    mine_count: int = Field(description='"Phòng của bạn" / "Sân của tôi (n)"')
    all_count: int = Field(description='"Tất cả (n)"')
    items: list[RoomCard] = Field(
        description="Theo giờ bắt đầu, rồi tên sân (lọc theo ``scope``); có ``q``: kết quả tìm"
    )


class RoomMemberOut(BaseModel):
    id: int = Field(description="Id dòng thành viên phòng – dùng cho mời ra / chuyển Host")
    display_name: str
    avatar_url: str | None
    role: Literal["host", "member"]
    queue_state: Literal["waiting", "playing"] = Field(description="Hàng chờ / Đang chơi")
    waiting_since: dt.datetime
    is_me: bool
    is_guest: bool = Field(
        description="Khách chưa có tài khoản (nhãn “Khách”, không chuyển Host được). Chỉ Host "
        "thấy; người khác luôn nhận false"
    )


class PendingPersonOut(BaseModel):
    id: int = Field(description="Id yêu cầu / lời mời")
    display_name: str
    avatar_url: str | None
    created_at: dt.datetime
    tier: str | None = Field(description="Hạng của người xin / được mời (T-031); null = chưa xếp")


class PlayerOut(BaseModel):
    member_id: int | None = Field(description="Id dòng thành viên (null nếu đã rời)")
    display_name: str
    avatar_url: str | None


class CurrentMatchOut(BaseModel):
    """Trận vừa bốc (``drawn``) hoặc đang chơi (``playing``) – mốc 2."""

    no: int
    format: Format
    status: Literal["drawn", "playing"]
    team_a: list[PlayerOut]
    team_b: list[PlayerOut]
    started_at: dt.datetime | None


class RoomDetail(BaseModel):
    id: int
    status: Literal["open", "closed"]
    phase: Phase
    format: Format
    resource_name: str
    resource_type_name: str
    start_at: dt.datetime
    end_at: dt.datetime
    closes_at: dt.datetime = Field(description="Giờ kết thúc + 10 phút: phòng tự khóa (AC3)")
    can_start_from: dt.datetime = Field(description="Bắt đầu trận được từ 15 phút trước giờ")
    capacity: int
    version: int
    is_hidden: bool = Field(
        description="Host chưa có tài khoản: phòng ẩn, người từng ở phòng chỉ xem; mọi lệnh ghi "
        "trả 404"
    )
    my_role: Role
    my_join_pending: bool
    my_invite_id: int | None
    tier_range: TierRange | None = Field(description="Khoảng hạng của phòng (T-031); null = mở")
    my_join_block: JoinBlock | None = Field(
        description="Người ngoài phòng không vào được vì hạng; người trong phòng luôn null"
    )
    members: list[RoomMemberOut] = Field(description="Host đầu tiên, rồi theo giờ vào")
    join_requests: list[PendingPersonOut] = Field(description="Chỉ Host thấy (người khác: [])")
    invites: list[PendingPersonOut] = Field(description="Lời mời đang chờ – chỉ Host thấy")
    current_match: CurrentMatchOut | None


# ---------- Mốc 2: thể thức, bốc, trận, lịch sử, xếp hạng ----------


class FormatIn(_In):
    format: Format
    version: int


class LineupIn(_In):
    team_a: list[int] = Field(
        max_length=2, description="Id dòng thành viên phòng – 2 người (2 vs 2) / 1 người (1 vs 1)"
    )
    team_b: list[int] = Field(max_length=2, description="Như team_a")
    version: int


class ResultIn(_In):
    score_a: int = Field(description="Điểm Đội A, 0–99")
    score_b: int = Field(description="Điểm Đội B, 0–99, không bằng Đội A")
    version: int


class MatchRow(BaseModel):
    no: int = Field(description="Trận #n (đánh số theo phòng)")
    format: Format
    started_at: dt.datetime | None
    ended_at: dt.datetime | None
    team_a: list[str] = Field(description="Tên hiển thị lúc bốc")
    team_b: list[str]
    score_a: int
    score_b: int
    winner: Literal["a", "b"]


class MatchList(BaseModel):
    total: int = Field(description="Tổng trận đã lưu (mọi thể thức)")
    count_2v2: int
    count_1v1: int
    items: list[MatchRow] = Field(description="Mới nhất trên cùng (lọc theo ``format``)")


class RankingRow(BaseModel):
    rank: int = Field(description="Đồng hạng khi bằng cả số trận thắng và tỉ lệ thắng")
    display_name: str = Field(description="Tên của trận gần nhất (giữ cả người đã rời)")
    avatar_url: str | None
    wins: int
    losses: int
    played: int
    win_rate: float = Field(description="0–1, làm tròn 4 chữ số")
    is_me: bool


class Ranking(BaseModel):
    items: list[RankingRow] = Field(description="Xếp theo số trận thắng, bằng nhau thì tỉ lệ thắng")


class RoomRef(BaseModel):
    room_id: int


# ------------------------------------------------------------------ Lịch sử chơi (T-029)


class PlayHistorySummary(BaseModel):
    sessions: int = Field(description="Số buổi (phòng) có ≥ 1 trận đã lưu mà mình ở đội A/B")
    matches: int
    wins: int = Field(description="2 vs 2: cả 2 người đội thắng đều được tính")


class PlayHistoryItem(BaseModel):
    room_id: int = Field(description="Mở /hoi-vien/phong/{room_id} (404 nếu phòng đã ẩn)")
    date: dt.date = Field(description="Ngày chơi (giờ VN)")
    resource_name: str
    resource_type_name: str
    start_at: dt.datetime
    end_at: dt.datetime
    matches: int
    wins: int
    losses: int


class PlayHistory(BaseModel):
    month: str = Field(description="YYYY-MM (tháng của ngày đầu khoảng)")
    start: dt.date = Field(description="Ngày đầu khoảng đang xem (giờ VN)")
    end: dt.date = Field(description="Ngày cuối khoảng đang xem, gồm cả ngày này (giờ VN)")
    summary: PlayHistorySummary
    items: list[PlayHistoryItem] = Field(description="Mới nhất trước")


# ------------------------------------------------------------------ Theo dõi sân (T-069, Admin)


class MonitorPerson(BaseModel):
    """Người chơi trên màn Theo dõi sân: **tên thật + biệt danh + mã HV** (ẩn danh T-030 không áp
    cho người có quyền ``play_rooms.monitor``). Không có SĐT."""

    customer_id: int
    full_name: str
    nickname: str | None
    member_code: str | None
    tier: str | None = Field(description="Hạng (trình độ); null = chưa xếp hạng")
    avatar_url: str | None


class MonitorMatch(BaseModel):
    no: int
    format: Format
    status: Literal["drawn", "playing", "finished"] = Field(
        description="drawn: vừa bốc · playing: đang đánh · finished: đã ghi kết quả"
    )
    team_a: list[MonitorPerson]
    team_b: list[MonitorPerson]
    score_a: int | None = Field(description="Kết quả trận do phòng ghi; null khi chưa xong")
    score_b: int | None
    winner: Literal["a", "b"] | None
    started_at: dt.datetime | None
    ended_at: dt.datetime | None


class MonitorRoom(BaseModel):
    room_id: int
    booking_code: str
    start_at: dt.datetime
    end_at: dt.datetime
    status: Literal["upcoming", "playing", "ended", "cancelled"] = Field(
        description="upcoming: Sắp tới · playing: Đang chơi · ended: Đã kết thúc · cancelled: "
        "Booking đã hủy"
    )
    host: MonitorPerson
    member_count: int
    format: Format
    min_tier: str | None
    max_tier: str | None
    matches_finished: int
    current_match: MonitorMatch | None = Field(description="Trận vừa bốc / đang đánh")
    last_match: MonitorMatch | None = Field(description="Trận đã xong gần nhất, kèm tỉ số")


class MonitorBooking(BaseModel):
    """Lượt đặt online chưa có phòng vì người đặt chưa là hội viên (KV-15). Không có SĐT."""

    booking_code: str = Field(description="Mã con của khối – dùng để mở phòng")
    start_at: dt.datetime
    end_at: dt.datetime
    customer_name: str = Field(description="Tên người đặt ghi lúc đặt")


class MonitorCourt(BaseModel):
    resource_code: str
    resource_name: str
    is_active: bool
    rooms: list[MonitorRoom] = Field(description="Theo giờ bắt đầu; rỗng = Không có phòng")
    bookings_without_room: list[MonitorBooking] = Field(
        description="Chưa kết thúc, chưa hủy, theo giờ bắt đầu; mở phòng: "
        "POST /play-rooms/admin/bookings/{code}/room"
    )


class MonitorDay(BaseModel):
    date: dt.date
    courts: list[MonitorCourt] = Field(
        description="Theo thứ tự sân; sân ngừng hoạt động chỉ có khi có phòng trong ngày"
    )


class MonitorMember(MonitorPerson):
    id: int = Field(
        description="Id dòng thành viên phòng – dùng cho mời ra / chuyển Host / xếp đội"
    )
    can_be_host: bool = Field(
        description="Hội viên Hoạt động có tài khoản: chuyển Host được. Host mà false (khách đặt ở "
        "quầy) thì phòng đang ẩn với hội viên"
    )
    role: Literal["host", "member"]
    queue_state: Literal["waiting", "playing"] = Field(description="Hàng chờ / Đang chơi")


class MonitorRankingRow(MonitorPerson):
    rank: int = Field(description="Đồng hạng khi bằng cả số trận thắng và tỉ lệ thắng")
    wins: int
    losses: int
    played: int
    win_rate: float = Field(description="0–1, làm tròn 4 chữ số")


class MonitorRoomDetail(BaseModel):
    room: MonitorRoom
    version: int = Field(description="Gửi lại khi thao tác; cũ -> 409 E-ROOM-6")
    writable: bool = Field(description="false: phòng đã đóng / hết ân hạn / booking hủy, chỉ xem")
    can_start_from: dt.datetime = Field(description="Bắt đầu trận được từ 15 phút trước giờ")
    host_needs_account: bool = Field(
        description="Host là người đặt sân mà chưa có tài khoản nên phòng đang ẩn với hội viên. "
        "Tạo tài khoản: POST /play-rooms/admin/bookings/{booking_code}/room. Buổi đã kết thúc / "
        "hủy: false"
    )
    host_without_account: bool = Field(
        description="Host chưa có tài khoản nào. Kèm host_needs_account = false: không tạo được "
        "tài khoản (Host không phải người đặt sân, hoặc buổi đã kết thúc), chỉ chuyển Host"
    )
    members: list[MonitorMember]
    matches: list[MonitorMatch] = Field(description="Mọi trận, mới nhất trên cùng")
    ranking: list[MonitorRankingRow]


# ------------------------------------------------------------------ Thêm người vào phòng (335)


class AddMemberIn(_In):
    member_code: str = Field(max_length=10, description="Mã HV, không phân biệt hoa thường")
    version: int


class AddGuestIn(_In):
    """Khách mới (người quản trị hoặc Host thêm): độ dài, định dạng kiểm như Thêm hội viên (E-001,
    E-002)."""

    full_name: str = Field(max_length=200)
    phone: str = Field(max_length=20)
    gender: members.Gender | None = None
    tier: members.Tier | None = Field(default=None, description="Trình độ; null = chưa xếp hạng")
    version: int
