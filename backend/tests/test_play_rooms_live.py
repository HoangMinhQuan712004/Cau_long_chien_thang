"""Tin trực tiếp "phòng vừa đổi": lệnh ghi đã commit -> phát id phòng lên Redis; websocket của hội
viên chuyển tiếp cho trình duyệt (xin vào / duyệt tới ngay, không chờ polling)."""

import json
import uuid

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import settings
from app.main import app
from app.modules.play_rooms import live
from tests import test_play_rooms as base

people = base.people
ROOMS = base.ROOMS


class FakeRedis:
    def __init__(self, fail: bool = False) -> None:
        self.sent: list[tuple[str, str]] = []
        self.fail = fail

    async def publish(self, channel: str, data: str) -> int:
        if self.fail:
            raise ConnectionError("redis://user:SECRET@host")
        self.sent.append((channel, data))
        return 1


@pytest.fixture
def published(monkeypatch) -> list[set[int]]:
    calls: list[set[int]] = []

    async def fake(room_ids: set[int]) -> None:
        calls.append(set(room_ids))

    monkeypatch.setattr(live, "publish", fake)
    return calls


async def test_messages_carry_only_the_room_id(monkeypatch, caplog):
    redis = FakeRedis()
    monkeypatch.setattr(live, "_client", lambda: redis)
    await live.publish({7, 3})
    assert redis.sent == [
        (live.CHANNEL, json.dumps({"room_id": 3})),
        (live.CHANNEL, json.dumps({"room_id": 7})),
    ]
    await live.publish(set())
    assert len(redis.sent) == 2
    monkeypatch.setattr(live, "_client", lambda: FakeRedis(fail=True))
    await live.publish({1})  # Redis lỗi không làm hỏng lệnh đã commit
    assert "SECRET" not in caplog.text
    assert live._parse(redis.sent[0][1]) == 3
    assert live._parse(b'{"room_id": true}') is None
    assert live._parse(b'{"room_id": "3"}') is None
    assert live._parse(b"garbage") is None


async def test_join_and_approve_announce_the_room_once(staff, admin, people, published):
    host, guest = await people("Host Nhanh"), await people("Khách Nhanh")
    room = (await base.room_for(staff, admin, host.code))["room"]

    key = {"Idempotency-Key": str(uuid.uuid4())}
    path = f"{ROOMS}/{room.id}/join-requests"
    body = {"version": await base.version(guest.client, room.id)}
    r = await guest.client.post(path, json=body, headers=key)
    assert r.status_code == 200, r.text
    assert published == [{room.id}]  # Host đang mở phòng thấy yêu cầu ngay
    # Bấm lại cùng Idempotency-Key: trả kết quả cũ, không phát lại
    again = await guest.client.post(path, json=body, headers=key)
    assert again.status_code == 200 and published == [{room.id}]

    d = await base.detail(host.client, room.id)
    [req] = d["join_requests"]
    # Lệnh bị từ chối (không phải Host) không đổi gì -> không phát
    r = await base.post(
        guest.client, f"/{room.id}/join-requests/{req['id']}/approve", {"version": d["version"]}
    )
    assert r.status_code == 403 and published == [{room.id}]

    r = await base.post(
        host.client, f"/{room.id}/join-requests/{req['id']}/approve", {"version": d["version"]}
    )
    assert r.status_code == 200, r.text
    assert published == [{room.id}, {room.id}]  # người xin vào được vào phòng ngay


def test_websocket_needs_the_site_origin_and_a_member_session():
    origin = settings.ALLOWED_ORIGINS[0]
    with TestClient(app) as client:
        path = f"{settings.API_PREFIX}/member-area/rooms/live"
        with pytest.raises(WebSocketDisconnect) as e:
            with client.websocket_connect(path, headers={"Origin": "https://evil.example"}):
                pass
        assert e.value.code == live.CLOSE_ORIGIN
        with client.websocket_connect(path, headers={"Origin": origin}) as ws:
            with pytest.raises(WebSocketDisconnect) as e:
                ws.receive_text()
        assert e.value.code == live.CLOSE_UNAUTHORIZED
