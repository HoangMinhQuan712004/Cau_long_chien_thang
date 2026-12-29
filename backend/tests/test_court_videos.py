"""Xem lại video của sân (module court_videos): tin ``video.added`` / ``video.removed`` của máy đo
thành danh sách theo sân, ngày, khung 30 phút; file chỉ phát cho người đã đăng nhập."""

import json
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import delete, func, select

from app.core.config import settings
from app.core.db import SessionLocal, engine
from app.modules.court_videos import files, sigv4
from app.modules.court_videos.models import CourtVideo
from app.modules.device_link import api as device_link
from app.modules.device_link import ingest, messages
from tests.conftest import API

URL = f"{API}/court-videos"
BUCKET = "badminton-videos"
DAY = "2026-12-20"


def court_code() -> str:
    return f"T{uuid.uuid4().hex[:7]}"


@pytest.fixture(autouse=True)
async def cleanup():
    yield
    async with SessionLocal() as s:
        await s.execute(delete(CourtVideo))
        await s.commit()


def added(court: str, start: str, kind: str = "play", **over) -> dict:
    ref = f"{kind}-{court}-{uuid.uuid4().hex[:8]}"
    body = {
        "v": 1,
        "type": "video.added",
        "court": court,
        "video_id": ref,
        "kind": kind,
        "start_utc": start,
        "duration_s": 60.0,
        "bucket": BUCKET,
        "object": f"{court}/{kind}/{DAY}/{ref}.mp4",
        "bytes": 12_000_000,
        "match_id": None,
    }
    if kind == "speed":
        body |= {"speed_kmh": 182.4, "impact_utc": start, "quality": "good", "duration_s": 20.0}
    return body | over


async def take(court: str, body: dict) -> str:
    async with SessionLocal() as s:
        return await ingest.video(s, court, json.dumps(body).encode())


async def count(court: str) -> int:
    async with SessionLocal() as s:
        return await s.scalar(
            select(func.count()).select_from(CourtVideo).where(CourtVideo.court_code == court)
        )


# ------------------------------------------------------------------ tin từ máy đo


async def test_an_added_video_is_kept_once_and_a_removed_one_goes():
    court = court_code()
    one, two = added(court, f"{DAY}T03:00:00.000Z"), added(court, f"{DAY}T03:01:00.000Z")
    assert await take(court, one) == ingest.ADDED
    assert await take(court, one) == ingest.ADDED  # QoS 1: tin đến hai lần
    assert await take(court, two) == ingest.ADDED
    assert await count(court) == 2
    gone = {"v": 1, "type": "video.removed", "court": court, "video_ids": [one["video_id"], "la"]}
    assert await take(court, gone) == ingest.REMOVED
    assert await take(court, gone) == ingest.REMOVED
    assert await count(court) == 1


async def test_a_court_cannot_remove_the_videos_of_another():
    court, other = court_code(), court_code()
    video = added(court, f"{DAY}T03:00:00.000Z")
    await take(court, video)
    body = {"v": 1, "type": "video.removed", "court": other, "video_ids": [video["video_id"]]}
    await take(other, body)
    assert await count(court) == 1


@pytest.mark.parametrize(
    ("over", "field"),
    [
        ({"kind": "other"}, "kind"),
        ({"start_utc": "2026-12-20T03:00:00"}, "start_utc"),
        ({"duration_s": 0}, "duration_s"),
        ({"duration_s": True}, "duration_s"),
        ({"bytes": -1}, "bytes"),
        ({"bucket": "caulong-private"}, "bucket"),
        ({"object": "../secret.mp4"}, "object"),
        ({"object": "S99/play/2026-12-20/x.mp4"}, "object"),
        ({"video_id": "a b"}, "video_id"),
        ({"kind": "speed", "object": "S04/play/2026-12-20/x.mp4"}, "object"),
    ],
)
def test_a_bad_video_names_the_field(over, field):
    body = added("S04", f"{DAY}T03:00:00.000Z", **over)
    with pytest.raises(messages.BadMessage) as err:
        messages.parse_video("S04", json.dumps(body).encode())
    assert str(err.value).startswith(field)


@pytest.mark.parametrize("missing", ["speed_kmh", "impact_utc"])
def test_a_fast_shot_needs_its_speed_and_moment(missing):
    body = added("S04", f"{DAY}T03:00:00.000Z", "speed")
    del body[missing]
    with pytest.raises(messages.BadMessage) as err:
        messages.parse_video("S04", json.dumps(body).encode())
    assert str(err.value).startswith(missing)


async def test_a_bad_message_is_dropped_without_an_error():
    court = court_code()
    assert await take(court, {"v": 1, "type": "video.other"}) == "bad_message"
    assert await take(court, added(court, "hôm qua")) == "bad_message"
    removed = {"v": 1, "type": "video.removed", "video_ids": "x"}
    assert await take(court, removed) == "bad_message"
    assert await count(court) == 0


async def test_the_link_hands_video_messages_over(monkeypatch):
    court = court_code()
    monkeypatch.setattr(settings, "MQTT_HOST", "broker")
    monkeypatch.setattr(
        device_link, "Link", lambda handle: SimpleNamespace(handle=handle, start=lambda: None)
    )
    link = device_link.start(None)
    body = json.dumps(added(court, f"{DAY}T03:00:00.000Z")).encode()
    await link.handle(f"badminton/court/{court}/video", body)
    assert await count(court) == 1


# ------------------------------------------------------------------ danh sách


async def test_a_day_lists_courts_and_half_hours_in_local_time(customer):
    a, b = court_code(), court_code()
    # 18:29, 18:30 và 18:31 giờ VN; 17:00Z = 00:00 hôm sau
    for start in ("11:29", "11:30", "11:31", "17:00"):
        await take(a, added(a, f"{DAY}T{start}:00.000Z"))
    await take(a, added(a, f"{DAY}T11:40:00.000Z", "speed"))
    await take(a, added(a, f"{DAY}T11:50:00.000Z", "speed", speed_kmh=240.6))
    await take(b, added(b, f"{DAY}T02:00:00.000Z"))

    r = await customer.get(f"{URL}/days/{DAY}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["first_day"], body["last_day"]) == (DAY, "2026-12-21")
    courts = {c["court_code"]: c for c in body["courts"]}
    assert set(courts) == {a, b}
    assert courts[a]["court_name"] == a  # sân không có trong danh mục: dùng mã
    assert courts[a]["play"] == [{"slot": "18:00", "count": 1}, {"slot": "18:30", "count": 2}]
    assert courts[a]["speed"] == [{"slot": "18:30", "count": 2}]
    assert courts[b]["play"] == [{"slot": "09:00", "count": 1}]
    assert courts[b]["speed"] == []


async def test_videos_of_a_half_hour_in_order_and_fast_shots_newest_first(customer):
    court = court_code()
    late, early = added(court, f"{DAY}T11:31:00.000Z"), added(court, f"{DAY}T11:30:00.000Z")
    for body in (late, early, added(court, f"{DAY}T12:00:00.000Z")):
        await take(court, body)
    slow = added(court, f"{DAY}T04:00:00.000Z", "speed", speed_kmh=101.2)
    fast = added(court, f"{DAY}T11:50:00.000Z", "speed", speed_kmh=240.6)
    await take(court, slow)
    await take(court, fast)

    q = {"kind": "play", "court": court, "date": DAY, "slot": "18:30"}
    items = (await customer.get(URL, params=q)).json()["items"]
    assert [i["start_at"][11:16] for i in items] == ["11:30", "11:31"]
    assert items[0]["speed_kmh"] is None and items[0]["duration_s"] == 60.0
    assert items[0]["url"] == f"{URL}/{items[0]['id']}/file"
    assert "object" not in items[0] and "object_key" not in items[0]

    q = {"kind": "speed", "court": court, "date": DAY}
    items = (await customer.get(URL, params=q)).json()["items"]
    assert [i["speed_kmh"] for i in items] == [240.6, 101.2]
    assert items[0]["impact_offset_s"] == 0.0


async def test_an_empty_day(customer):
    r = await customer.get(f"{URL}/days/{DAY}")
    assert r.json() == {"day": DAY, "first_day": None, "last_day": None, "courts": []}


@pytest.mark.parametrize(
    "over", [{"slot": "18:10"}, {"kind": "x"}, {"date": "x"}, {"court": "a b"}]
)
async def test_bad_filters_are_refused(customer, over):
    q = {"kind": "play", "court": "S04", "date": DAY, "slot": "18:30"} | over
    assert (await customer.get(URL, params=q)).status_code == 422


async def test_signed_in_people_only(anon, customer, staff, admin):
    paths = [f"{URL}/days/{DAY}", f"{URL}?kind=play&court=S04&date={DAY}", f"{URL}/1/file"]
    for path in paths:
        assert (await anon.get(path)).status_code == 401, path
    for who in (customer, staff, admin):
        assert (await who.get(paths[0])).status_code == 200
        assert (await who.get(paths[1])).status_code == 200


# ------------------------------------------------------------------ phát file


def test_signature_matches_the_example_of_aws():
    """Ví dụ "GET Object" trong tài liệu Signature Version 4 của S3."""
    headers = sigv4.signed_headers(
        "GET",
        "https://examplebucket.s3.amazonaws.com/test.txt",
        access_key="AKIAIOSFODNN7EXAMPLE",
        secret_key="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        now=datetime(2013, 5, 24, tzinfo=UTC),
        extra={"Range": "bytes=0-9"},
        payload_hash=sigv4.EMPTY_SHA256,
    )
    assert headers["Authorization"].endswith(
        "Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41"
    )


@pytest.fixture
def store(monkeypatch):
    """MinIO giả: trả 10 byte, nhớ các yêu cầu đã nhận."""
    seen: list[httpx.Request] = []
    state = SimpleNamespace(seen=seen, status=None, busy=None)

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        state.busy = engine.pool.checkedout()
        if state.status:
            return httpx.Response(state.status, text="<Error>secret-host</Error>")
        body = b"0123456789"
        head = {"content-type": "video/mp4", "accept-ranges": "bytes", "x-amz-request-id": "1"}
        if rng := request.headers.get("range"):
            start, end = (int(x) for x in rng.removeprefix("bytes=").split("-"))
            head["content-range"] = f"bytes {start}-{end}/10"
            return httpx.Response(206, headers=head, content=body[start : end + 1])
        return httpx.Response(200, headers=head, content=body)

    monkeypatch.setattr(files, "TRANSPORT", httpx.MockTransport(answer))
    monkeypatch.setattr(settings, "COURT_VIDEOS_ORIGIN", "http://minio:9000")
    monkeypatch.setattr(settings, "COURT_VIDEOS_ACCESS_KEY", "reader")
    monkeypatch.setattr(settings, "COURT_VIDEOS_SECRET_KEY", "reader-secret")
    return state


async def one_video(client) -> tuple[dict, dict]:
    court = court_code()
    sent = added(court, f"{DAY}T11:30:00.000Z")
    await take(court, sent)
    q = {"kind": "play", "court": court, "date": DAY}
    return sent, (await client.get(URL, params=q)).json()["items"][0]


async def test_the_file_is_streamed_with_ranges(customer, store):
    sent, item = await one_video(customer)
    r = await customer.get(item["url"], headers={"Range": "bytes=2-4"})
    assert (r.status_code, r.content) == (206, b"234")
    assert r.headers["content-range"] == "bytes 2-4/10"
    assert r.headers["cache-control"].startswith("private")
    assert "x-amz-request-id" not in r.headers
    asked = store.seen[0]
    assert str(asked.url) == f"http://minio:9000/{BUCKET}/{sent['object']}"
    assert asked.headers["authorization"].startswith("AWS4-HMAC-SHA256 Credential=reader/")
    assert store.busy == 0  # không giữ kết nối DB trong lúc phát
    full = await customer.get(item["url"])
    assert (full.status_code, full.content) == (200, b"0123456789")


@pytest.mark.parametrize(("status", "expected"), [(404, 404), (403, 502), (500, 502), (416, 416)])
async def test_store_errors_do_not_leak(customer, store, status, expected):
    _, item = await one_video(customer)
    store.status = status
    r = await customer.get(item["url"])
    assert r.status_code == expected
    assert "secret-host" not in r.text


async def test_unknown_video_and_no_store(customer, store, monkeypatch):
    assert (await customer.get(f"{URL}/999999999/file")).status_code == 404
    _, item = await one_video(customer)
    monkeypatch.setattr(settings, "COURT_VIDEOS_ORIGIN", "")
    assert (await customer.get(item["url"])).status_code == 404
    assert store.seen == []


async def test_the_menu_has_the_video_page_for_staff_too(staff):
    r = await staff.get(f"{API}/admin/auth/me")
    assert "xemLaiVideo" in r.json()["menu_order"]
