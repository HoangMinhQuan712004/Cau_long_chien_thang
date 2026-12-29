from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

Kind = Literal["play", "speed"]


class CourtVideoSlot(BaseModel):
    slot: str = Field(description="Đầu khung 30 phút, giờ VN: HH:00 hoặc HH:30")
    count: int


class CourtVideoCourt(BaseModel):
    court_code: str
    court_name: str
    play: list[CourtVideoSlot]
    speed: list[CourtVideoSlot]


class CourtVideoDay(BaseModel):
    day: date
    first_day: date | None = Field(description="Ngày cũ nhất còn video (mọi sân)")
    last_day: date | None
    courts: list[CourtVideoCourt]


class CourtVideoOut(BaseModel):
    id: int
    start_at: datetime
    duration_s: float
    speed_kmh: float | None = None
    impact_offset_s: float | None = Field(None, description="Cú đập ở giây thứ mấy của clip")
    url: str


class CourtVideoList(BaseModel):
    items: list[CourtVideoOut]
