"""Màn hình TV ``/tv`` (công khai, không đăng nhập): danh sách lần phá kỷ lục có video, ảnh đại diện
theo số đo và tin trực tiếp – người xem luôn là khách lạ, kể cả khi có cookie hội viên."""

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta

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
LIST = f"{TV}?ma={tv_link.code()}"
TV_LIVE = f"{TV}/live?ma={tv_link.code()}"
TV_LINK = f"{API}/admin/speed-records/tv-link"
MEMBER_LIVE = f"{API}/member-area/records/live"
MP4 = breaks.MP4


def from_ip(ip: str) -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app, client=(ip, 1)), base_url=ORIGIN)


def avatar_path(record_id: int) -> str:
    return f"{TV}/{record_id}/avatar?ma={tv_link.code()}"


async def upload_avatar(client) -> None:
    r = await upload(client, image_bytes(size=(64, 64)), crop=(0, 0, 64))
    assert r.status_code == 200, r.text


# ------------------------------------------------------------------ GET /tv/records


async def test_open_without_login_and_never_cached(anon):
    r = await anon.get(LIST)
    assert r.status_code == 200, r.text
    assert r.json() == {"items": [], "board": []}
    assert r.headers["cache-control"] == "no-store"


async def test_only_breaks_with_a_playable_video_newest_first(anon, people):
    a = await people("Người A")
    first = await record(a.customer_id, 200, vn(2026, 3, 1, 10), url=MP4)
    await record(a.customer_id, 210, vn(2026, 3, 2, 10))  # phá kỷ lục nhưng chưa có video
    await record(a.customer_id, 190, vn(2026, 3, 3, 10), url=MP4)  # có video, không phá kỷ lục
    await record(a.customer_id, 220, vn(2026, 3, 4, 10), url="http://cu.example/a.mp4")  # link hỏng
    last = await record(a.customer_id, 230, vn(2026, 3, 5, 10), url=breaks.YT)
    items = (await anon.get(LIST)).json()["items"]
    assert [i["id"] for i in items] == [last, first]
    assert [i["video"]["kind"] for i in items] == ["youtube", "file"]


async def test_figures_count_the_whole_chain_even_when_a_middle_break_has_no_video(people):
    a = await people("Người A")
    await record(a.customer_id, 200, vn(2026, 3, 1, 10), url=MP4)
    await record(a.customer_id, 215, vn(2026, 3, 4, 10))
    await record(a.customer_id, 230, vn(2026, 3, 9, 10), url=MP4)
    async with SessionLocal() as s:
        top, base_item = (await records_service.tv_records(s, vn(2026, 3, 12).date())).items
    # So với 215 (không có video), không phải với 200 là dòng có video ngay trước
    assert (top.delta_kmh, top.previous_kmh, top.held_days) == (15, 215, 3)
    assert (base_item.delta_kmh, base_item.held_days, base_item.is_baseline) == (None, 3, True)
    assert (top.is_current, base_item.is_current) == (True, False)


async def test_a_newer_break_without_video_keeps_the_current_record_flag(anon, people):
    a = await people("Người A")
    await record(a.customer_id, 200, vn(2026, 3, 1, 10), url=MP4)
    await record(a.customer_id, 215, vn(2026, 3, 4, 10))
    (item,) = (await anon.get(LIST)).json()["items"]
    assert item["is_current"] is False


async def test_at_most_twenty(anon, people):
    a = await people("Người A")
    ids = [
        await record(a.customer_id, 200 + i, vn(2026, 3, 1, 10) + timedelta(hours=i), url=MP4)
        for i in range(22)
    ]
    items = (await anon.get(LIST)).json()["items"]
    assert [i["id"] for i in items] == ids[:1:-1]  # 20 lần mới nhất


async def test_hidden_player_stays_hidden_even_in_their_own_browser(anon, people, monkeypatch):
    hidden = await people("Tên Bị Ẩn")
    await upload_avatar(hidden.client)
    await profile(
        hidden.customer_id, show_on_records=False, nickname="Bí Mật", tier="Yếu", racket="Lining"
    )
    await record(hidden.customer_id, 250, datetime.now(UTC) - timedelta(days=1), url=MP4)

    async def played(session, ids):  # có trận đã chơi: chỉ lộ khi service hỏi tới người này
        return {i: rooms.CareerStats(matches=9, wins=7) for i in ids}

    monkeypatch.setattr(records_service.rooms, "career_stats", played)
    assert hidden.client.cookies.get(auth.ACCESS_COOKIE)
    for client in (anon, hidden.client):
        r = await client.get(LIST)
        assert r.status_code == 200, r.text
        (item,) = r.json()["items"]
        assert item["display_name"] == "Hội viên ẩn danh" and item["is_me"] is False
        for key in ("nickname", "tier", "avatar_url", "racket", "play_stats"):
            assert item[key] is None, key
        for secret in ("Tên Bị Ẩn", "Bí Mật", "Yếu", "Lining", hidden.phone, hidden.code):
            assert secret not in r.text


async def test_shown_player_has_the_member_card_without_internal_ids(people):
    shown = await people("Hiện Tên")
    await upload_avatar(shown.client)
    await profile(
        shown.customer_id, show_on_records=True, nickname="Sấm Sét", tier="Khá", racket="Yonex 99"
    )
    rid = await record(shown.customer_id, 250, datetime.now(UTC) - timedelta(days=1), url=MP4)
    r = await shown.client.get(LIST)
    (item,) = r.json()["items"]
    assert (item["display_name"], item["nickname"]) == ("Hiện Tên", "Sấm Sét")
    assert (item["tier"], item["racket"], item["is_me"]) == ("Khá", "Yonex 99", False)
    # Ảnh gọi theo id số đo: đường dẫn ảnh của khu hội viên mang customer_id
    assert item["avatar_url"].startswith(f"{TV}/{rid}/avatar?v=")
    assert f"avatars/{shown.customer_id}" not in r.text
    assert "customer_id" not in r.text and "member_code" not in r.text
    assert shown.phone not in r.text and shown.code not in r.text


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
    assert (await anon.get(LIST)).json() == {"items": [], "board": []}
    assert (await anon.get(avatar_path(rid))).status_code == 404


# ------------------------------------------------------------------ GET /tv/records/{id}/avatar


async def test_avatar_is_served_only_while_the_player_shows_their_name(anon, people):
    hv = await people("Có Ảnh")
    await upload_avatar(hv.client)
    await profile(hv.customer_id, show_on_records=True)
    rid = await record(hv.customer_id, 250, datetime.now(UTC) - timedelta(days=1), url=MP4)
    url = (await anon.get(LIST)).json()["items"][0]["avatar_url"]
    r = await anon.get(url)
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
    # Người vừa tắt hiện tên: bộ đệm chung không được giữ, máy đã xem chỉ giữ tới 1 giờ
    assert r.headers["cache-control"] == "private, max-age=3600"

    await profile(hv.customer_id, show_on_records=False)
    assert (await anon.get(url)).status_code == 404
    assert (await hv.client.get(url)).status_code == 404  # cookie của chính mình cũng không
    assert (await anon.get(avatar_path(rid + 1_000_000))).status_code == 404
    assert (await anon.get(avatar_path(0))).status_code == 404


async def test_avatar_only_for_records_on_the_list_or_measured_within_a_day(anon, people):
    hv = await people("Có Ảnh")
    await upload_avatar(hv.client)
    await profile(hv.customer_id, show_on_records=True)
    now = datetime.now(UTC)
    listed = await record(hv.customer_id, 200, now - timedelta(days=9), url=MP4)
    old = await record(hv.customer_id, 100, now - timedelta(days=8), url=MP4)  # không phá kỷ lục
    no_clip = await record(hv.customer_id, 210, now - timedelta(hours=25))  # chỉ có trong bảng
    fresh = await record(hv.customer_id, 90, now - timedelta(hours=23))  # màn chúc mừng
    assert (await anon.get(avatar_path(listed))).status_code == 200
    assert (await anon.get(avatar_path(fresh))).status_code == 200
    assert (await anon.get(avatar_path(no_clip))).status_code == 200
    missing = await anon.get(avatar_path(fresh + 1_000_000))
    r = await anon.get(avatar_path(old))
    assert (r.status_code, r.content) == (404, missing.content)
    assert r.headers["cache-control"] == missing.headers["cache-control"]


# Bảng kỷ lục trên màn chờ


async def test_board_lists_the_latest_breaks_with_or_without_video(anon, people):
    a = await people("Người A")
    at = datetime.now(UTC) - timedelta(days=60)
    ids = [
        await record(
            a.customer_id, 200 + i, at + timedelta(days=i), url=MP4 if i % 3 == 0 else None
        )
        for i in range(10)
    ]
    await record(a.customer_id, 150, at + timedelta(days=20), url=MP4)  # không phá kỷ lục
    body = (await anon.get(LIST)).json()
    assert [i["id"] for i in body["board"]] == ids[:1:-1]  # 8 lần mới nhất
    assert [i["id"] for i in body["items"]] == [ids[9], ids[6], ids[3], ids[0]]
    assert [i["is_current"] for i in body["board"]] == [True] + [False] * 7
    assert body["board"][1]["video"] is None and body["board"][1]["delta_kmh"] == 1
    # Cùng một lần phá thì hai danh sách trả cùng một dòng
    assert body["board"][0] == body["items"][0]


async def test_board_hides_the_same_people_as_the_list(people):
    hidden, shown = await people("Tên Bị Ẩn"), await people("Hiện Tên")
    await upload_avatar(hidden.client)
    await profile(hidden.customer_id, show_on_records=False, nickname="Bí Mật", racket="Lining")
    await profile(shown.customer_id, show_on_records=True)
    at = datetime.now(UTC) - timedelta(days=5)
    await record(shown.customer_id, 200, at)
    rid = await record(hidden.customer_id, 250, at + timedelta(days=1))
    r = await hidden.client.get(LIST)
    top, second = r.json()["board"]
    assert (top["display_name"], top["is_me"]) == ("Hội viên ẩn danh", False)
    for key in ("nickname", "tier", "avatar_url", "racket", "play_stats"):
        assert top[key] is None, key
    assert "Tên Bị Ẩn" not in r.text and "Bí Mật" not in r.text and "Lining" not in r.text
    assert second["display_name"] == "Hiện Tên"
    assert (await hidden.client.get(avatar_path(rid))).status_code == 404


async def test_board_avatars_stop_at_the_eighth_row(anon, people):
    hv = await people("Có Ảnh")
    await upload_avatar(hv.client)
    await profile(hv.customer_id, show_on_records=True)
    at = datetime.now(UTC) - timedelta(days=60)
    ids = [await record(hv.customer_id, 200 + i, at + timedelta(days=i)) for i in range(9)]
    board = (await anon.get(LIST)).json()["board"]
    assert [i["id"] for i in board] == ids[:0:-1]
    assert (await anon.get(board[-1]["avatar_url"])).status_code == 200
    assert (await anon.get(avatar_path(ids[0]))).status_code == 404


async def test_avatar_of_a_break_pushed_off_the_list_is_gone(anon, people):
    hv = await people("Có Ảnh")
    await upload_avatar(hv.client)
    await profile(hv.customer_id, show_on_records=True)
    at = datetime.now(UTC) - timedelta(days=60)
    first, second, *_ = [
        await record(hv.customer_id, 200 + i, at + timedelta(days=i), url=MP4) for i in range(21)
    ]
    assert (await anon.get(avatar_path(first))).status_code == 404
    assert (await anon.get(avatar_path(second))).status_code == 200


async def test_avatar_has_its_own_rate_limit_wide_enough_for_a_full_list(anon):
    assert tv.AVATAR_PER_MINUTE >= 20
    for _ in range(tv.AVATAR_PER_MINUTE):
        assert (await anon.get(avatar_path(1))).status_code == 404
    assert (await anon.get(avatar_path(1))).status_code == 429
    assert (await anon.get(LIST)).status_code == 200  # không ăn vào lượt của danh sách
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
    for path in (LIST, avatar_path(rid)):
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
    assert (await anon.get(r.json()["items"][0]["avatar_url"])).status_code == 200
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
