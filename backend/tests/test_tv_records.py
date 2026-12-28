"""Màn hình TV ``/tv`` (công khai, không đăng nhập): bảng xếp hạng, dòng kỷ lục vừa phá, ảnh theo
số đo và tin trực tiếp – người xem luôn là khách lạ, kể cả khi có cookie hội viên."""

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import update

from app.core.config import settings
from app.core.db import SessionLocal
from app.main import app
from app.modules.auth import api as auth
from app.modules.play_rooms import api as rooms
from app.modules.records import live, tv, tv_link
from app.modules.records import service as records_service
from app.modules.records.models import SpeedRecord
from tests import test_play_rooms as base
from tests import test_record_breaks as breaks
from tests.conftest import API, ORIGIN
from tests.test_member_area import image_bytes, upload

people = base.people
clean_chain = breaks.clean_chain
record, profile, vn = breaks.record, breaks.profile, breaks.vn

TV = f"{API}/tv/records"
RANKING = f"{API}/tv/ranking"
LIST = f"{RANKING}?ma={tv_link.code()}"  # cửa đọc chính, dùng cho các test về mã
TV_LIVE = f"{TV}/live?ma={tv_link.code()}"
TV_LINK = f"{API}/admin/speed-records/tv-link"
MEMBER_LIVE = f"{API}/member-area/records/live"
MP4 = breaks.MP4


def from_ip(ip: str) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app, client=(ip, 1)), base_url=ORIGIN)


def break_path(record_id: int) -> str:
    return f"{API}/tv/record-breaks/{record_id}?ma={tv_link.code()}"


def vn_day(days_ago: int) -> date:
    return (datetime.now(settings.tz) - timedelta(days=days_ago)).date()


def avatar_path(record_id: int) -> str:
    return f"{TV}/{record_id}/avatar?ma={tv_link.code()}"


async def upload_avatar(client) -> None:
    r = await upload(client, image_bytes(size=(64, 64)), crop=(0, 0, 64))
    assert r.status_code == 200, r.text


# ------------------------------------------------------------------ GET /tv/ranking


async def board(client, period: str = "month", day: date | None = None, **more):
    params = {"ma": tv_link.code(), "period": period, **more}
    if day is not None:
        params["date"] = day.isoformat()
    return await client.get(RANKING, params=params)


async def test_ranking_is_open_without_login_and_never_cached(anon):
    r = await board(anon, "month", date(2031, 3, 5))
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    body = r.json()
    assert (body["start"], body["end"], body["top"], body["me"]) == (
        "2031-03-01",
        "2031-03-31",
        [],
        None,
    )


async def test_ranking_defaults_to_the_month_of_today(anon, people):
    hv = await people("Người A")
    await record(hv.customer_id, 250, datetime.now(UTC))
    r = await anon.get(f"{RANKING}?ma={tv_link.code()}")
    today = datetime.now(settings.tz).date()
    assert r.json()["period"] == "month" and r.json()["start"] == today.replace(day=1).isoformat()
    assert [row["speed_kmh"] for row in r.json()["top"]] == [250]


async def test_ranking_is_the_member_ranking_seen_by_a_stranger(anon, people, monkeypatch):
    hidden, shown = await people("Tên Bị Ẩn"), await people("Hiện Tên")
    await upload_avatar(hidden.client)
    await upload_avatar(shown.client)
    await profile(hidden.customer_id, show_on_records=False, nickname="Bí Mật", racket="Vợt Ẩn")
    await profile(shown.customer_id, show_on_records=True, tier="Khá", racket="Vợt Hiện")
    low = await record(shown.customer_id, 200, vn(2026, 3, 1, 10))
    await record(hidden.customer_id, 250, vn(2026, 3, 2, 10), url=MP4)
    member = (await hidden.client.get(f"{API}/member-area/speed-ranking?date=2026-03-01")).json()

    for client in (anon, hidden.client):  # cookie của chính mình cũng không đổi gì
        r = await board(client, "month", date(2026, 3, 20))
        assert r.status_code == 200, r.text
        body = r.json()
        top, second = body["top"]
        assert (top["display_name"], top["avatar_url"], top["is_me"]) == (
            "Hội viên ẩn danh",
            None,
            False,
        )
        assert (second["display_name"], second["is_me"], body["me"]) == ("Hiện Tên", False, None)
        assert second["avatar_url"].startswith(f"{TV}/{low}/avatar?v=")
        for secret in ("Tên Bị Ẩn", "Bí Mật", hidden.phone, hidden.code, shown.phone, shown.code):
            assert secret not in r.text
        assert "customer_id" not in r.text and "avatars/" not in r.text
        for key in ("total_members", "total_records", "start", "end"):
            assert body[key] == member[key], key
        assert [(x["rank"], x["speed_kmh"], x["video"]) for x in body["top"]] == [
            (x["rank"], x["speed_kmh"], x["video"]) for x in member["top"]
        ]
        # cột thông tin cạnh video: người ẩn danh không lộ gì, kể cả khi mang cookie của chính họ
        assert [top[k] for k in ("nickname", "tier", "racket", "play_stats")] == [None] * 4
        assert (second["tier"], second["racket"]) == ("Khá", "Vợt Hiện")
        assert "Vợt Ẩn" not in r.text


async def test_new_member_shows_name_on_tv_until_turned_off(anon, people):
    hv = await people("Hội Viên Mới")  # chưa chạm công tắc
    await record(hv.customer_id, 230, vn(2026, 9, 1, 10))
    for name in ("Hội Viên Mới", "Hội viên ẩn danh"):
        (top,) = (await board(anon, "month", date(2026, 9, 2))).json()["top"]
        assert top["display_name"] == name
        await profile(hv.customer_id, show_on_records=False)


async def test_ranking_month_boundary_follows_vietnam_time(anon, people):
    hv = await people("Người A")
    await record(hv.customer_id, 200, vn(2026, 1, 31, 23, 59, 59))
    await record(hv.customer_id, 210, vn(2026, 2, 1, 0, 0))
    for day, speeds in ((date(2026, 1, 15), [200]), (date(2026, 2, 15), [210])):
        body = (await board(anon, "month", day)).json()
        assert [row["speed_kmh"] for row in body["top"]] == speeds, day


async def test_ranking_rejects_a_bad_period_or_date(anon):
    for params in ({"period": "all"}, {"date": "9999-12-31"}, {"date": "hom-nay"}):
        r = await anon.get(RANKING, params={"ma": tv_link.code(), **params})
        assert r.status_code == 422, params


async def test_rate_limit_is_per_ip(anon):
    for _ in range(tv.LIST_PER_MINUTE):
        assert (await anon.get(LIST)).status_code == 200
    r = await anon.get(LIST)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "E-SEC-5"
    async with from_ip("203.0.113.9") as other:
        assert (await other.get(LIST)).status_code == 200


@pytest.mark.parametrize(
    "values",
    [
        {"status": "pending"},
        {"status": "rejected", "reject_reason": "Sai"},
        {"source": "admin"},
        {"source": "member"},
    ],
)
async def test_only_approved_device_records_reach_the_tv(anon, people, values):
    hv = await people("Có Ảnh")
    await upload_avatar(hv.client)
    await profile(hv.customer_id, show_on_records=True)
    rid = await record(hv.customer_id, 250, datetime.now(UTC), url=MP4)
    assert (await anon.get(avatar_path(rid))).status_code == 200
    async with SessionLocal() as s:
        await s.execute(update(SpeedRecord).where(SpeedRecord.id == rid).values(**values))
        await s.commit()
    assert (await anon.get(LIST)).json()["top"] == []
    assert (await anon.get(avatar_path(rid))).status_code == 404
    assert (await anon.get(break_path(rid))).status_code == 404


async def test_the_old_playlist_is_gone_and_never_reads_as_a_wrong_link(anon):
    """Trang TV bản cũ còn mở lúc lên bản: chỉ mã ``E-TV-1`` mới làm nó báo link sai."""
    for code in (tv_link.code(), "saisaisa"):
        r = await anon.get(f"{TV}?ma={code}")
        assert r.status_code == 404 and "E-TV-1" not in r.text


# ------------------------------------------------------------------ GET /tv/record-breaks/{id}


async def test_tv_break_row_is_only_for_a_shot_measured_recently(anon, people):
    hv = await people("Hiện Tên")
    await upload_avatar(hv.client)
    await profile(hv.customer_id, show_on_records=True)
    now = datetime.now(UTC)
    old = await record(hv.customer_id, 200, now - timedelta(hours=25))
    fresh = await record(hv.customer_id, 250, now - timedelta(hours=23), url=MP4)
    r = await anon.get(break_path(fresh))
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    item = r.json()["item"]
    assert (r.json()["period"], item["id"], item["previous_kmh"]) == ("all", fresh, 200)
    assert item["avatar_url"].startswith(f"{TV}/{fresh}/avatar?v=") and item["is_me"] is False
    assert (await anon.get(break_path(old))).status_code == 404
    assert (await anon.get(break_path(fresh + 1_000_000))).status_code == 404


async def test_tv_break_row_hides_a_hidden_player(anon, people, monkeypatch):
    async def played(session, ids):  # có trận đã chơi: chỉ lộ khi service hỏi tới người này
        return {i: rooms.CareerStats(matches=9, wins=7) for i in ids}

    monkeypatch.setattr(records_service.rooms, "career_stats", played)
    hv = await people("Tên Bị Ẩn")
    await upload_avatar(hv.client)
    await profile(hv.customer_id, show_on_records=False, nickname="Bí Mật", racket="Lining")
    rid = await record(hv.customer_id, 250, datetime.now(UTC))
    for client in (anon, hv.client):
        r = await client.get(break_path(rid))
        item = r.json()["item"]
        assert (item["display_name"], item["is_me"]) == ("Hội viên ẩn danh", False)
        for key in ("nickname", "tier", "avatar_url", "racket", "play_stats"):
            assert item[key] is None, key
        for secret in ("Tên Bị Ẩn", "Bí Mật", "Lining", hv.phone, hv.code):
            assert secret not in r.text


# ------------------------------------------------------------------ GET /tv/records/{id}/avatar


async def test_avatar_is_served_only_while_the_player_shows_their_name(anon, people):
    hv = await people("Có Ảnh")
    await upload_avatar(hv.client)
    await profile(hv.customer_id, show_on_records=True)
    rid = await record(hv.customer_id, 250, datetime.now(UTC) - timedelta(days=40))
    url = (await board(anon, "month", vn_day(40))).json()["top"][0]["avatar_url"]
    r = await anon.get(url)
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
    # Người vừa tắt hiện tên: bộ đệm chung không được giữ, máy đã xem chỉ giữ tới 1 giờ
    assert r.headers["cache-control"] == "private, max-age=3600"

    await profile(hv.customer_id, show_on_records=False)
    assert (await anon.get(url)).status_code == 404
    assert (await hv.client.get(url)).status_code == 404  # cookie của chính mình cũng không
    assert (await anon.get(avatar_path(rid + 1_000_000))).status_code == 404
    assert (await anon.get(avatar_path(0))).status_code == 404


async def test_avatar_only_for_rows_on_some_board_or_measured_within_a_day(anon, people):
    top, hv = await people("Mười Cú Đầu"), await people("Có Ảnh")
    await upload_avatar(hv.client)
    await profile(hv.customer_id, show_on_records=True)
    # Mười cú nhanh hơn trong cùng ngày: chiếm hết top 10 của cả tuần lẫn tháng đó
    for i in range(10):
        await record(top.customer_id, 300 + i, vn(2026, 1, 14, 10) + timedelta(minutes=i))
    off_board = await record(hv.customer_id, 100, vn(2026, 1, 14, 12))
    week_only = await record(hv.customer_id, 90, vn(2026, 1, 21, 12))  # tuần khác: đứng đầu tuần
    fresh = await record(hv.customer_id, 90, datetime.now(UTC) - timedelta(hours=23))
    assert (await board(anon, "week", date(2026, 1, 21))).json()["top"][0]["speed_kmh"] == 90
    assert (await anon.get(avatar_path(week_only))).status_code == 200
    assert (await anon.get(avatar_path(fresh))).status_code == 200
    missing = await anon.get(avatar_path(fresh + 1_000_000))
    r = await anon.get(avatar_path(off_board))
    assert (r.status_code, r.content) == (404, missing.content)
    assert r.headers["cache-control"] == missing.headers["cache-control"]


async def test_avatar_of_a_row_on_the_month_board_only(anon, people):
    top, hv = await people("Mười Cú Đầu"), await people("Có Ảnh")
    await upload_avatar(hv.client)
    await profile(hv.customer_id, show_on_records=True)
    # Tuần 29/12/2025 – 04/01/2026 vắt hai tháng: cuối tháng 12 đầy top 10 của tuần
    for i in range(10):
        await record(top.customer_id, 300 + i, vn(2025, 12, 30, 10) + timedelta(minutes=i))
    january = await record(hv.customer_id, 100, vn(2026, 1, 2, 12))
    assert (await anon.get(avatar_path(january))).status_code == 200


async def test_avatar_has_its_own_rate_limit_wide_enough_for_a_full_board(anon):
    assert tv.AVATAR_PER_MINUTE >= 30  # ba kỳ, mỗi kỳ 10 ảnh
    for _ in range(tv.AVATAR_PER_MINUTE):
        assert (await anon.get(avatar_path(1))).status_code == 404
    assert (await anon.get(avatar_path(1))).status_code == 429
    assert (await anon.get(LIST)).status_code == 200  # không ăn vào lượt của bảng
    async with from_ip("203.0.113.9") as other:
        assert (await other.get(avatar_path(1))).status_code == 404


# ------------------------------------------------------------------ websocket


class FakePubSub:
    """Kênh Redis trong bộ nhớ: ``feed`` là các tin worker phát."""

    def __init__(self, feed: asyncio.Queue) -> None:
        self.feed = feed

    async def subscribe(self, channel: str) -> None:
        assert channel == live.CHANNEL

    async def get_message(self, ignore_subscribe_messages: bool, timeout: float):
        try:
            return {"data": await asyncio.wait_for(self.feed.get(), 0.05)}
        except TimeoutError:
            return None

    async def aclose(self) -> None: ...


@pytest.fixture
def feed(monkeypatch) -> asyncio.Queue:
    queue: asyncio.Queue = asyncio.Queue()

    class Client:
        def pubsub(self) -> FakePubSub:
            return FakePubSub(queue)

        async def aclose(self) -> None: ...

    monkeypatch.setattr(live.aioredis, "from_url", lambda url: Client())
    return queue


class Socket:
    def __init__(self) -> None:
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.outbox: asyncio.Queue = asyncio.Queue()

    async def next(self) -> dict:
        return await asyncio.wait_for(self.outbox.get(), 5)


@asynccontextmanager
async def connect(
    path: str,
    origin: str = ORIGIN,
    cookie: str = "",
    ip: str | None = "127.0.0.1",
    forwarded: str = "",
):
    """Trình duyệt giả nói thẳng ASGI: chạy cùng event loop với DB của test (``TestClient`` thì
    không). Tự đóng khi ra khỏi khối."""
    ws = Socket()
    headers = [(b"origin", origin.encode())]
    if cookie:
        headers.append((b"cookie", cookie.encode()))
    if forwarded:
        headers.append((b"x-forwarded-for", forwarded.encode()))
    scope = {
        "type": "websocket",
        "asgi": {"version": "3.0"},
        "scheme": "ws",
        "path": path.partition("?")[0],
        "raw_path": path.partition("?")[0].encode(),
        "root_path": "",
        "query_string": path.partition("?")[2].encode(),
        "headers": headers,
        "client": (ip, 1) if ip else None,
        "server": ("testserver", 80),
        "subprotocols": [],
        "extensions": {},
    }
    await ws.inbox.put({"type": "websocket.connect"})
    task = asyncio.create_task(app(scope, ws.inbox.get, ws.outbox.put))
    try:
        yield ws
    finally:
        await ws.inbox.put({"type": "websocket.disconnect", "code": 1000})
        await asyncio.wait_for(task, 5)


def token_cookie(hv) -> str:
    return f"{auth.ACCESS_COOKIE}={hv.client.cookies.get(auth.ACCESS_COOKIE)}"


async def test_live_news_reach_a_tv_without_login_and_stay_anonymous(people, feed):
    hidden = await people("Tên Bị Ẩn")
    await upload_avatar(hidden.client)
    await profile(hidden.customer_id, show_on_records=False)
    rid = await record(hidden.customer_id, 250, datetime.now(UTC), url=MP4)
    # Lần đầu không cookie; lần sau kèm cookie của chính người ẩn danh
    for cookie in ("", token_cookie(hidden)):
        async with connect(TV_LIVE, cookie=cookie) as ws:
            assert (await ws.next())["type"] == "websocket.accept"
            for event in live.EVENTS:
                await feed.put(json.dumps({"event": event, "record_id": rid}))
                got = json.loads((await ws.next())["text"])
                assert got["event"] == event
                card = got["record"]
                assert (card["record_id"], card["speed_kmh"]) == (rid, 250)
                assert card["display_name"] == "Hội viên ẩn danh"
                assert card["is_me"] is False and card["avatar_url"] is None


async def test_live_avatar_of_a_shown_player_has_no_customer_id(people, feed):
    hv = await people("Hiện Tên")
    await upload_avatar(hv.client)
    await profile(hv.customer_id, show_on_records=True)
    rid = await record(hv.customer_id, 250, datetime.now(UTC))
    async with connect(TV_LIVE) as ws:
        await ws.next()
        await feed.put(json.dumps({"event": "record.new", "record_id": rid}))
        card = json.loads((await ws.next())["text"])["record"]
    assert card["display_name"] == "Hiện Tên"
    assert card["avatar_url"].startswith(f"{TV}/{rid}/avatar?v=")


async def test_live_refuses_a_foreign_origin(feed):
    async with connect(TV_LIVE, origin="https://evil.example") as ws:
        got = await ws.next()
    assert (got["type"], got["code"]) == ("websocket.close", live.CLOSE_ORIGIN)


async def test_live_refuses_connections_over_the_cap_and_frees_the_slot(feed, monkeypatch):
    monkeypatch.setattr(settings, "TV_LIVE_MAX_CONNECTIONS", 1)
    async with connect(TV_LIVE) as first:
        assert (await first.next())["type"] == "websocket.accept"
        async with connect(TV_LIVE) as second:
            got = await second.next()
        assert (got["type"], got["code"]) == ("websocket.close", tv.CLOSE_FULL)
    async with connect(TV_LIVE) as third:
        assert (await third.next())["type"] == "websocket.accept"


async def test_live_cap_per_ip_leaves_room_for_others_and_is_cleaned_up(feed, monkeypatch):
    monkeypatch.setattr(settings, "TV_LIVE_MAX_PER_IP", 1)
    async with connect(TV_LIVE, ip="203.0.113.9") as first:
        assert (await first.next())["type"] == "websocket.accept"
        async with connect(TV_LIVE, ip="203.0.113.9") as second:
            got = await second.next()
        assert (got["type"], got["code"]) == ("websocket.close", tv.CLOSE_FULL)
        async with connect(TV_LIVE, ip="203.0.113.10") as other:
            assert (await other.next())["type"] == "websocket.accept"
        # Không biết IP: chỉ tính trần chung
        async with connect(TV_LIVE, ip=None) as a, connect(TV_LIVE, ip=None) as b:
            assert (await a.next())["type"] == (await b.next())["type"] == "websocket.accept"
    assert not tv._open_by_ip
    async with connect(TV_LIVE, ip="203.0.113.9") as again:
        assert (await again.next())["type"] == "websocket.accept"


async def test_live_cap_counts_the_visitor_behind_the_proxy(feed, monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_COUNT", 1)
    monkeypatch.setattr(settings, "TV_LIVE_MAX_PER_IP", 1)
    async with connect(TV_LIVE, forwarded="1.1.1.1, 203.0.113.9") as first:
        assert (await first.next())["type"] == "websocket.accept"
        async with connect(TV_LIVE, forwarded="2.2.2.2, 203.0.113.9") as same:
            assert (await same.next())["type"] == "websocket.close"
        async with connect(TV_LIVE, forwarded="203.0.113.10") as other:
            assert (await other.next())["type"] == "websocket.accept"


@pytest.mark.parametrize("frame", [{"text": "hi"}, {"bytes": b"\x00"}])
async def test_live_hangs_up_on_a_client_that_talks(feed, frame):
    async with connect(TV_LIVE) as ws:
        await ws.next()
        await ws.inbox.put({"type": "websocket.receive", **frame})
        got = await ws.next()
        assert (got["type"], got["code"]) == ("websocket.close", tv.CLOSE_TALKING)


async def test_member_socket_still_needs_a_session_and_knows_the_viewer(people, feed, monkeypatch):
    monkeypatch.setattr(settings, "TV_LIVE_MAX_CONNECTIONS", 0)  # trần của TV không áp cho hội viên
    hv = await people("Người Đập")
    await profile(hv.customer_id, show_on_records=False)
    rid = await record(hv.customer_id, 250, datetime.now(UTC))
    async with connect(MEMBER_LIVE) as ws:
        assert (await ws.next())["type"] == "websocket.accept"
        assert (await ws.next())["code"] == live.CLOSE_UNAUTHORIZED
    async with connect(MEMBER_LIVE, cookie=token_cookie(hv)) as ws:
        await ws.next()
        await feed.put(json.dumps({"event": "record.new", "record_id": rid}))
        card = json.loads((await ws.next())["text"])["record"]
    assert (card["display_name"], card["is_me"]) == ("Người Đập", True)


# ------------------------------------------------------------------ mã trong link


def with_code(path: str, code: str | None) -> str:
    base_path = path.partition("?")[0]
    return base_path if code is None else f"{base_path}?ma={code}"


def test_code_is_short_easy_to_type_and_follows_version_and_secret(monkeypatch):
    first = tv_link.code()
    assert first == tv_link.code()
    assert len(first) == 8 and not set(first) - set("23456789abcdefghjkmnpqrstuvwxyz")
    monkeypatch.setattr(settings, "TV_LINK_VERSION", 2)
    second = tv_link.code()
    monkeypatch.setattr(settings, "SECRET_KEY", "another-secret")
    assert len({first, second, tv_link.code()}) == 3


@pytest.mark.parametrize("code", [None, "", "saisaisa", "mã-có-dấu", tv_link.code() + "x"])
async def test_every_door_needs_the_code(anon, people, feed, code):
    hv = await people("Có Ảnh")
    await upload_avatar(hv.client)
    await profile(hv.customer_id, show_on_records=True)
    rid = await record(hv.customer_id, 250, datetime.now(UTC), url=MP4)
    for path in (LIST, break_path(rid), avatar_path(rid)):
        for client in (anon, hv.client):  # đăng nhập rồi cũng cần mã
            r = await client.get(with_code(path, code))
            assert (r.status_code, r.json()["detail"]["code"]) == (403, "E-TV-1")
            assert "Có Ảnh" not in r.text and tv_link.code() not in r.text
    async with connect(with_code(TV_LIVE, code)) as ws:
        await feed.put(json.dumps({"event": "record.new", "record_id": rid}))
        got = await ws.next()
        assert (got["type"], got["code"]) == ("websocket.close", tv.CLOSE_BAD_CODE)


async def test_code_ignores_case_and_avatar_links_carry_it(anon, people, feed):
    hv = await people("Có Ảnh")
    await upload_avatar(hv.client)
    await profile(hv.customer_id, show_on_records=True)
    await record(hv.customer_id, 250, datetime.now(UTC), url=MP4)
    r = await anon.get(with_code(LIST, tv_link.code().upper()))
    assert r.status_code == 200
    assert (await anon.get(r.json()["top"][0]["avatar_url"])).status_code == 200
    async with connect(with_code(TV_LIVE, tv_link.code().upper())) as ws:
        assert (await ws.next())["type"] == "websocket.accept"


async def test_a_new_link_version_locks_out_the_old_link(anon, monkeypatch):
    old = LIST
    assert (await anon.get(old)).status_code == 200
    monkeypatch.setattr(settings, "TV_LINK_VERSION", 2)
    assert (await anon.get(old)).status_code == 403
    assert (await anon.get(with_code(LIST, tv_link.code()))).status_code == 200


async def test_guessing_is_blocked_but_the_tv_on_the_same_ip_keeps_running(anon, feed):
    for i in range(tv.GUESS_LIMIT):
        assert (await anon.get(with_code(LIST, f"doan{i}"))).status_code == 403
    r = await anon.get(with_code(LIST, "doannua"))
    assert (r.status_code, r.json()["detail"]["code"]) == (429, "E-TV-1")
    assert int(r.headers["retry-after"]) > 0
    async with connect(with_code(TV_LIVE, "doannua")) as ws:
        assert (await ws.next())["type"] == "websocket.close"
    # Đoán bừa không ăn vào lượt của TV: danh sách, ảnh, tin trực tiếp vẫn chạy
    assert (await anon.get(LIST)).status_code == 200
    assert (await anon.get(avatar_path(1))).status_code == 404
    async with connect(TV_LIVE) as ws:
        assert (await ws.next())["type"] == "websocket.accept"
    async with from_ip("203.0.113.9") as other:
        assert (await other.get(with_code(LIST, "doannua"))).status_code == 403


async def test_wrong_guesses_on_the_socket_count_too(anon, feed):
    for i in range(tv.GUESS_LIMIT):
        async with connect(with_code(TV_LIVE, f"doan{i}")) as ws:
            assert (await ws.next())["type"] == "websocket.close"
    assert (await anon.get(with_code(LIST, "doannua"))).status_code == 429


async def test_only_record_managers_can_read_the_link(anon, customer, staff, admin):
    for client, status in ((anon, 401), (customer, 403), (staff, 403)):
        r = await client.get(TV_LINK)
        assert r.status_code == status and tv_link.code() not in r.text
    r = await admin.get(TV_LINK)
    assert r.status_code == 200 and r.json() == {"path": f"/tv?ma={tv_link.code()}"}
    assert r.headers["cache-control"] == "no-store"


def test_the_code_never_reaches_the_logs(caplog):
    secret = tv_link.code()
    line = '%s - "WebSocket %s" [accepted]'
    with caplog.at_level(logging.INFO):
        logging.getLogger("uvicorn.error").info(line, "1.2.3.4:5", TV_LIVE)
        logging.getLogger("uvicorn.access").info(
            '%s - "%s %s HTTP/%s" %d', "1.2.3.4:5", "GET", LIST, "1.1", 200
        )
    assert "/tv/records/live" in caplog.text and secret not in caplog.text
