"""T-030 giai đoạn A: Bảng xếp hạng tốc độ cú đập, kỷ lục cá nhân, seed dev."""

import uuid
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import delete, event, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.db import SessionLocal
from app.modules.members.models import Customer
from app.modules.records import service
from app.modules.records.models import SpeedRecord
from app.modules.records.service import period_bounds
from tests import test_play_rooms as base
from tests.conftest import _rate_limit_backend
from tests.helpers_booking import new_court
from tests.test_play_rooms import MA

people = base.people  # fixture dùng chung (hội viên có tài khoản liên kết)

RANKING = f"{MA}/speed-ranking"
TAG = f"test:{uuid.uuid4().hex[:8]}:"
YT_A = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
YT_B = "https://youtu.be/9bZkp7q19f0"


@pytest.fixture(autouse=True)
async def cleanup():
    yield
    async with SessionLocal() as s:
        await s.execute(delete(SpeedRecord).where(SpeedRecord.source_ref.like(f"{TAG}%")))
        await s.commit()


def vn(y: int, m: int, d: int, h: int = 10) -> datetime:
    return datetime(y, m, d, h, tzinfo=settings.tz)


async def record(cid: int, kmh: int, at: datetime) -> None:
    async with SessionLocal() as s:
        s.add(
            SpeedRecord(
                customer_id=cid, speed_kmh=kmh, measured_at=at, source_ref=f"{TAG}{uuid.uuid4()}"
            )
        )
        await s.commit()


async def set_profile(cid: int, **values) -> None:
    async with SessionLocal() as s:
        await s.execute(update(Customer).where(Customer.id == cid).values(**values))
        await s.commit()


async def ranking(client, period: str, day: str) -> dict:
    r = await client.get(RANKING, params={"period": period, "date": day})
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    return r.json()


async def test_ranking_order_ties_privacy_gap_and_inactive(people):
    hv = []
    for i in range(12):
        _rate_limit_backend.clear()  # 12 lần đăng ký OTP cùng IP vượt giới hạn gửi mã
        hv.append(await people(f"Tay Vợt {i:02d}"))
    for p in hv:
        await set_profile(p.customer_id, show_on_records=True)
    anon_hv, me, stopped = hv[1], hv[10], hv[11]
    await set_profile(anon_hv.customer_id, show_on_records=False)

    await record(hv[0].customer_id, 300, vn(2031, 3, 2))
    await record(hv[0].customer_id, 250, vn(2031, 3, 3))  # thấp hơn -> không tính
    await record(anon_hv.customer_id, 300, vn(2031, 3, 1))  # bằng nhưng đạt trước -> hạng 1
    for i in range(2, 10):
        await record(hv[i].customer_id, 300 - i * 10, vn(2031, 3, 5))  # 280 … 210
    await record(me.customer_id, 200, vn(2031, 3, 6))
    await record(stopped.customer_id, 500, vn(2031, 3, 7))
    await set_profile(stopped.customer_id, is_active=False)  # Ngừng -> không vào bảng
    # 01/04 00:30 giờ VN (31/03 17:30 UTC) -> thuộc tháng 4
    await record(hv[0].customer_id, 400, datetime(2031, 3, 31, 17, 30, tzinfo=UTC))

    d = await ranking(me.client, "month", "2031-03-15")
    assert (d["period"], d["start"], d["end"]) == ("month", "2031-03-01", "2031-03-31")
    assert d["total_members"] == 11 and d["bar_floor_kmh"] == 200
    assert d["total_records"] == 12  # 2 cú của Tay Vợt 00 đều tính; 500 của người Ngừng thì không
    top = d["top"]
    assert [r["rank"] for r in top] == list(range(1, 11))
    assert [r["speed_kmh"] for r in top] == [300, 300, 280, 270, 260, 250, 250, 240, 230, 220]
    assert top[0] == {
        "rank": 1,
        "display_name": "Hội viên ẩn danh",
        "avatar_url": None,
        "speed_kmh": 300,
        "measured_at": "2031-03-01T03:00:00Z",  # 10:00 giờ VN, lần đạt sớm hơn
        "resource_name": None,
        "is_me": False,
        "video": None,
        "nickname": None,
        "tier": None,
        "racket": None,
        "play_stats": None,
    }
    assert top[1]["display_name"] == "Tay Vợt 00"
    assert not any(r["is_me"] for r in top)
    assert top[5]["display_name"] == "Tay Vợt 00"  # 250 đạt ngày 03/03, trước Tay Vợt 05
    assert d["me"]["rank"] == 12 and d["me"]["speed_kmh"] == 200
    assert d["me"]["gap_to_top10"] == 20  # 220 − 200
    assert d["me"]["display_name"] == "Tay Vợt 10" and d["me"]["avatar_url"] is None
    assert "customer_id" not in str(d) and "Tay Vợt 01" not in str(d) and "Tay Vợt 11" not in str(d)

    # Người ẩn danh luôn thấy tên mình; đã trong top 10 -> không có khoảng cách
    d = await ranking(anon_hv.client, "month", "2031-03-31")
    assert top[0]["speed_kmh"] == d["top"][0]["speed_kmh"]
    assert d["top"][0]["display_name"] == "Tay Vợt 01" and d["top"][0]["is_me"]
    assert d["me"] == {
        "rank": 1,
        "display_name": "Tay Vợt 01",
        "avatar_url": None,
        "speed_kmh": 300,
        "measured_at": d["me"]["measured_at"],
        "gap_to_top10": None,
        "resource_name": None,
        "video": None,
        "nickname": None,
        "tier": None,
        "racket": None,
        "play_stats": None,
    }

    # Tháng 4 (giờ VN): chỉ số đo 400 của Tay Vợt 00
    d = await ranking(me.client, "month", "2031-04-01")
    assert [(r["display_name"], r["speed_kmh"]) for r in d["top"]] == [("Tay Vợt 00", 400)]
    assert d["me"] is None
    # Năm: lấy số cao nhất cả năm
    d = await ranking(me.client, "year", "2031-07-01")
    assert (d["start"], d["end"], d["top"][0]["speed_kmh"]) == ("2031-01-01", "2031-12-31", 400)

    # Kỷ lục mọi thời gian ở Hồ sơ
    r = await hv[0].client.get(f"{MA}/me")
    assert r.status_code == 200 and r.json()["record_kmh"] == 400
    r = await me.client.get(f"{MA}/me")
    assert r.json()["record_kmh"] == 200


async def test_week_bounds_empty_period_and_errors(anon, customer, people):
    hv = await people("Tuần Này")
    # 2031-03-09 là Chủ nhật, 2031-03-10 là Thứ 2
    assert date(2031, 3, 9).weekday() == 6
    await record(hv.customer_id, 210, vn(2031, 3, 9, 23))
    await record(hv.customer_id, 220, vn(2031, 3, 10, 0))

    d = await ranking(hv.client, "week", "2031-03-12")
    assert (d["start"], d["end"]) == ("2031-03-10", "2031-03-16")
    assert d["me"]["speed_kmh"] == 220
    d = await ranking(hv.client, "week", "2031-03-09")
    assert (d["start"], d["end"], d["me"]["speed_kmh"]) == ("2031-03-03", "2031-03-09", 210)
    assert period_bounds("week", date(2031, 3, 10)) == (date(2031, 3, 10), date(2031, 3, 16))

    d = await ranking(hv.client, "year", "2040-01-01")
    assert (d["total_members"], d["top"], d["me"]) == (0, [], None)
    assert (await hv.client.get(RANKING)).status_code == 200  # mặc định tháng này

    for params in ({"period": "day"}, {"date": "2031-02-30"}, {"date": "abc"}):
        assert (await hv.client.get(RANKING, params=params)).status_code == 422, params
    assert (await anon.get(RANKING)).status_code == 401
    r = await customer.get(RANKING)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "E-HV-8"


async def video_record(
    cid: int, kmh: int, at: datetime, url: str | None, status="approved", court=None
):
    async with SessionLocal() as s:
        r = SpeedRecord(
            customer_id=cid,
            speed_kmh=kmh,
            measured_at=at,
            court_code=court,
            status=status,
            reject_reason="Không rõ" if status == "rejected" else None,
            source_ref=f"{TAG}{uuid.uuid4()}",
        )
        r.set_video(url, at)
        s.add(r)
        await s.commit()


def row_of(data: dict, kmh: int) -> dict:
    return next(r for r in data["top"] if r["speed_kmh"] == kmh)


async def test_video_belongs_to_the_ranked_record_of_the_period(people):
    """T-049: đúng số đo xếp hạng trong kỳ, không lấy video của số đo khác."""
    hv = await people("Có Video")
    # Tháng 3: số đo cao nhất không có video -> null, dù số đo thấp hơn cùng tháng có video
    await video_record(hv.customer_id, 281, vn(2026, 3, 2), YT_A)
    await video_record(hv.customer_id, 482, vn(2026, 3, 3), None)
    # Tháng 4: số đo cao nhất có video
    await video_record(hv.customer_id, 283, vn(2026, 4, 2), None)
    at = vn(2026, 4, 3)
    await video_record(hv.customer_id, 484, at, YT_B)

    march = await ranking(hv.client, "month", "2026-03-15")
    assert row_of(march, 482)["video"] is None
    assert march["me"]["speed_kmh"] == 482 and march["me"]["video"] is None

    april = await ranking(hv.client, "month", "2026-04-15")
    row = row_of(april, 484)
    assert row["video"]["url"] == YT_B and row["video"]["kind"] == "youtube"
    assert datetime.fromisoformat(row["measured_at"]) == at
    assert april["me"]["video"]["url"] == YT_B

    # Cả năm: lấy số đo cao nhất năm, video đi theo số đo đó
    year = await ranking(hv.client, "year", "2026-06-01")
    assert row_of(year, 484)["video"]["url"] == YT_B


async def test_video_on_equal_speed_comes_from_the_earlier_record(people):
    hv = await people("Bằng Tốc Độ")
    first = vn(2026, 5, 2)
    await video_record(hv.customer_id, 475, first, YT_A)
    await video_record(hv.customer_id, 475, vn(2026, 5, 3), YT_B)
    d = await ranking(hv.client, "month", "2026-05-15")
    assert row_of(d, 475)["video"]["url"] == YT_A
    assert datetime.fromisoformat(row_of(d, 475)["measured_at"]) == first

    other = await people("Bằng Không Video")
    await video_record(other.customer_id, 474, vn(2026, 6, 2), None)
    await video_record(other.customer_id, 474, vn(2026, 6, 3), YT_B)
    d = await ranking(other.client, "month", "2026-06-15")
    assert row_of(d, 474)["video"] is None  # lần sớm hơn không có video


async def test_video_of_anonymous_plays_without_identity(people):
    hidden, viewer = await people("Tên Bị Ẩn"), await people("Người Xem")
    await set_profile(hidden.customer_id, show_on_records=False, nickname="Bí Mật")
    await video_record(hidden.customer_id, 477, vn(2026, 7, 2), YT_A)
    r = await viewer.client.get(RANKING, params={"period": "month", "date": "2026-07-15"})
    assert r.status_code == 200, r.text
    row = row_of(r.json(), 477)
    assert row["display_name"] == "Hội viên ẩn danh" and row["avatar_url"] is None
    assert row["video"]["url"] == YT_A and row["video"]["embed_url"]
    assert set(row) == {
        "rank",
        "display_name",
        "avatar_url",
        "speed_kmh",
        "measured_at",
        "resource_name",
        "is_me",
        "video",
        "nickname",
        "tier",
        "racket",
        "play_stats",
    }
    assert "Tên Bị Ẩn" not in r.text and "Bí Mật" not in r.text


async def test_ranking_display_name_keeps_nickname_first(people):
    hv = await people("Họ Tên Thật")
    await set_profile(hv.customer_id, show_on_records=True, nickname="Sấm Sét")
    await video_record(hv.customer_id, 476, vn(2026, 8, 2), YT_A)
    d = await ranking((await people("Người Xem")).client, "month", "2026-08-15")
    assert row_of(d, 476)["display_name"] == "Sấm Sét"


async def test_pending_and_rejected_never_supply_a_video(people):
    hv = await people("Chưa Duyệt")
    await video_record(hv.customer_id, 270, vn(2026, 9, 2), None)
    await video_record(hv.customer_id, 495, vn(2026, 9, 3), YT_A, status="pending")
    await video_record(hv.customer_id, 496, vn(2026, 9, 4), YT_B, status="rejected")
    d = await ranking(hv.client, "month", "2026-09-15")
    assert d["me"]["speed_kmh"] == 270 and d["me"]["video"] is None
    assert row_of(d, 270)["video"] is None
    assert not [r for r in d["top"] if r["speed_kmh"] in (495, 496)]


async def test_one_member_can_take_every_step_of_the_podium(admin, people):
    """AC1, AC2, AC3, AC5: mỗi cú một bậc, đúng video và sân của cú đó; bằng km/h thì đạt trước."""
    court = await new_court(admin)
    hv = await people("Một Mình")
    day = "2032-01-15"
    await video_record(hv.customer_id, 410, vn(2032, 1, 5), YT_A, court=court["code"])
    await video_record(hv.customer_id, 410, vn(2032, 1, 2), None)
    await video_record(hv.customer_id, 430, vn(2032, 1, 9), YT_B)
    d = await ranking(hv.client, "month", day)
    assert d["total_members"] == 1 and d["total_records"] == 3
    assert [r["speed_kmh"] for r in d["top"]] == [430, 410, 410]
    assert [r["rank"] for r in d["top"]] == [1, 2, 3]
    assert all(r["is_me"] for r in d["top"])
    assert d["top"][0]["video"]["url"] == YT_B and d["top"][1]["video"] is None
    assert d["top"][2]["video"]["url"] == YT_A
    assert d["top"][2]["resource_name"] == court["name"] and d["top"][1]["resource_name"] is None
    assert datetime.fromisoformat(d["top"][1]["measured_at"]) == vn(2032, 1, 2)
    assert (d["me"]["rank"], d["me"]["speed_kmh"], d["me"]["gap_to_top10"]) == (1, 430, None)
    assert d["me"]["resource_name"] is None  # cú tốt nhất (430) không ghi sân
    await video_record(hv.customer_id, 440, vn(2032, 1, 10), None, court=court["code"])
    d = await ranking(hv.client, "month", day)
    assert d["me"]["resource_name"] == court["name"]


async def test_my_rank_counts_every_record_and_ties_by_time_then_id(people):
    """AC4: hạng cú tốt nhất của mình, khớp đúng thứ tự xếp; cách top 10 tính theo hạng 10."""
    rival, mine = await people("Đối Thủ"), await people("Của Tôi")
    await set_profile(mine.customer_id, nickname="lolo")
    at = vn(2032, 2, 5)
    for i in range(10):
        await video_record(rival.customer_id, 450 - i, vn(2032, 2, 1 + i), None)
    await video_record(
        rival.customer_id, 400, at, None
    )  # cùng km/h, cùng lúc, thêm trước -> id nhỏ
    await video_record(mine.customer_id, 400, at, None)
    await video_record(mine.customer_id, 300, vn(2032, 2, 1), None)
    d = await ranking(mine.client, "month", "2032-02-15")
    assert d["total_records"] == 13 and d["total_members"] == 2
    assert d["me"]["rank"] == 12 and d["me"]["speed_kmh"] == 400
    assert d["me"]["gap_to_top10"] == 441 - 400
    assert d["me"]["display_name"] == "lolo"  # cùng tên với bục và danh sách


async def test_anonymous_takes_several_steps_without_identity(people):
    """AC7: mỗi bậc "Hội viên ẩn danh"; pending, rejected, người Ngừng không tính."""
    hidden, viewer, stopped = await people("Bí Mật"), await people("Xem"), await people("Ngừng")
    await set_profile(hidden.customer_id, show_on_records=False)
    for kmh, day in ((470, 2), (460, 3)):
        await video_record(hidden.customer_id, kmh, vn(2032, 3, day), None)
    await video_record(viewer.customer_id, 495, vn(2032, 3, 4), YT_A, status="pending")
    await video_record(viewer.customer_id, 490, vn(2032, 3, 4), None, status="rejected")
    await video_record(stopped.customer_id, 480, vn(2032, 3, 4), None)
    await set_profile(stopped.customer_id, is_active=False)
    r = await viewer.client.get(RANKING, params={"period": "month", "date": "2032-03-15"})
    d = r.json()
    assert d["total_records"] == 2 and d["me"] is None
    assert [x["display_name"] for x in d["top"]] == ["Hội viên ẩn danh"] * 2
    assert all(x["avatar_url"] is None for x in d["top"])
    assert "Bí Mật" not in r.text and "customer_id" not in r.text


async def test_speed_range_and_unique_source_ref(people):
    hv = await people()
    for kmh in (49, 501):
        with pytest.raises(IntegrityError):
            await record(hv.customer_id, kmh, vn(2031, 5, 1))
    ref = f"{TAG}dup"
    async with SessionLocal() as s:
        s.add(
            SpeedRecord(
                customer_id=hv.customer_id,
                speed_kmh=100,
                measured_at=vn(2031, 5, 1),
                source_ref=ref,
            )
        )
        await s.commit()
    with pytest.raises(IntegrityError):
        async with SessionLocal() as s:
            s.add(
                SpeedRecord(
                    customer_id=hv.customer_id,
                    speed_kmh=120,
                    measured_at=vn(2031, 5, 2),
                    source_ref=ref,
                )
            )
            await s.commit()


async def test_empty_period_points_to_the_latest_record_day(people):
    # Kỳ trống -> latest_day = ngày (giờ VN) của cú gần nhất lên được bảng, để FE gợi ý nhảy tới.
    # Năm rất xa để không đụng số đo của file test khác chạy song song.
    hv, stopped = await people("Đập Gần Nhất"), await people("Đã Ngừng")
    await record(hv.customer_id, 210, vn(2400, 3, 2))
    # 15/06 00:30 giờ VN = 14/06 17:30 UTC -> ngày VN là 15/06
    await record(hv.customer_id, 190, datetime(2400, 6, 14, 17, 30, tzinfo=UTC))
    await record(stopped.customer_id, 260, vn(2400, 9, 9))
    await set_profile(stopped.customer_id, is_active=False)  # Ngừng -> không tính là "gần nhất"

    empty = await ranking(hv.client, "week", "2400-01-05")
    assert empty["top"] == [] and empty["latest_day"] == "2400-06-15"
    full = await ranking(hv.client, "month", "2400-06-20")
    assert full["total_records"] == 1 and full["latest_day"] is None


# ------------------------------------------------------------------ cột thông tin cạnh video (XH-4)


def fake_career(monkeypatch) -> list[set[int]]:
    """Mỗi người được hỏi đều "10 trận 7 thắng"; trả lại các lượt hỏi."""
    asked: list[set[int]] = []

    async def career(session, ids):
        asked.append(set(ids))
        return {cid: service.rooms.CareerStats(10, 7) for cid in ids}

    monkeypatch.setattr(service.rooms, "career_stats", career)
    return asked


CARD = ("nickname", "tier", "racket", "play_stats")


async def test_rows_carry_the_profile_card_and_hide_it_for_anonymous(people, monkeypatch):
    shown, hidden = await people("Hiện Tên"), await people("Bị Ẩn")
    await set_profile(
        shown.customer_id, show_on_records=True, nickname="Sấm Sét", tier="Khá", racket="Yonex 99"
    )
    await set_profile(
        hidden.customer_id, show_on_records=False, nickname="Bí Mật", tier="Yếu", racket="Lining"
    )
    await video_record(shown.customer_id, 466, vn(2033, 1, 2), YT_A)
    await video_record(hidden.customer_id, 455, vn(2033, 1, 3), YT_B)
    asked = fake_career(monkeypatch)
    stats = {"matches": 10, "wins": 7, "losses": 3}

    r = await shown.client.get(RANKING, params={"period": "month", "date": "2033-01-15"})
    d = r.json()
    open_row, anon_row = row_of(d, 466), row_of(d, 455)
    assert [open_row[k] for k in CARD] == ["Sấm Sét", "Khá", "Yonex 99", stats]
    assert [anon_row[k] for k in CARD] == [None] * 4
    assert [d["me"][k] for k in CARD] == ["Sấm Sét", "Khá", "Yonex 99", stats]
    assert "Bí Mật" not in r.text and "Lining" not in r.text
    assert asked == [{shown.customer_id}]  # thành tích người ẩn danh không được nạp

    mine = await ranking(hidden.client, "month", "2033-01-15")  # chính mình thì thấy
    assert [row_of(mine, 455)[k] for k in CARD] == ["Bí Mật", "Yếu", "Lining", stats]
    assert [mine["me"][k] for k in CARD] == ["Bí Mật", "Yếu", "Lining", stats]


async def test_ranking_queries_do_not_grow_with_the_number_of_rows(people):
    first = await people("Một")
    await set_profile(first.customer_id, show_on_records=True)
    await video_record(first.customer_id, 300, vn(2033, 2, 1), None)

    async def statements() -> int:
        seen = []

        def before(*args):
            seen.append(1)

        event.listen(Engine, "before_cursor_execute", before)
        try:
            async with SessionLocal() as s:
                await service.ranking(s, first.customer_id, "month", date(2033, 2, 15))
        finally:
            event.remove(Engine, "before_cursor_execute", before)
        return len(seen)

    one = await statements()
    for i in range(9):
        _rate_limit_backend.clear()
        other = await people(f"Người {i}")
        await set_profile(other.customer_id, show_on_records=True)
        await video_record(other.customer_id, 290 - i, vn(2033, 2, 2), None)
    assert one > 0 and await statements() == one
