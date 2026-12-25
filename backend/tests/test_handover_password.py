"""Mật khẩu do người khác giao phải được thay ở lần đăng nhập đầu (Admin, nhân viên). Không cần DB.

Chạy riêng: ``pytest --noconftest tests/test_handover_password.py``. Luồng API thật có DB ở
``test_handover_password_api.py``.
"""

import re
from functools import cache
from types import SimpleNamespace

import pytest
from fastapi.routing import APIRoute, APIWebSocketRoute
from httpx import ASGITransport, AsyncClient

from app.core import ratelimit
from app.core.config import settings
from app.core.db import get_session
from app.core.errors import AppError
from app.core.security import hash_password, verify_password
from app.main import app
from app.modules.auth import admin_account, menu, sessions, staff
from app.modules.auth.deps import AuthState, get_auth_state
from app.modules.auth.models import AdminSession, Role, User
from app.scripts import reset_admin_password, seed
from tests.stub_session import StubSession

API = settings.API_PREFIX
ORIGIN = "http://testserver"
PHONE = "0987654321"
GIVEN = "MatKhauCu1"  # mật khẩu người khác giao
NEW = "MatKhauMoi9"
SESSION_ID = 9


@cache
def hashed(password: str) -> str:
    return hash_password(password)


def account(**changes) -> User:
    values = {
        "id": 1,
        "phone": PHONE,
        "username": "lan.ab12",
        "staff_code": "NV007",
        "full_name": "Lan",
        "role": Role.STAFF,
        "is_active": True,
        "hashed_password": hashed(GIVEN),
        "must_change_password": True,
        "token_version": 0,
        **changes,
    }
    return User(**values)


@pytest.fixture
def effects(monkeypatch):
    """Ghi lại việc chỉ được làm khi đổi thật: thay mật khẩu (kèm đăng xuất nơi khác), nhật ký."""
    done: list[tuple] = []

    async def replace_password(_session, user, new_hash, keep_session_id=None):
        user.hashed_password = new_hash
        done.append(("replace", keep_session_id))
        return 0

    def audit(_session, _actor, action, *_args):
        done.append(("audit", action))

    monkeypatch.setattr(sessions, "replace_password", replace_password)
    for module in (admin_account, staff, reset_admin_password):
        monkeypatch.setattr(module, "audit", audit)
    return done


# ---------------------------------------------------------------- lúc nào bật / tắt cờ


class CreatingSession(StubSession):
    def begin_nested(self):
        class Savepoint:
            async def __aenter__(self): ...

            async def __aexit__(self, *_exc):
                return False

        return Savepoint()


async def test_a_new_staff_account_must_change_its_password(effects, monkeypatch):
    async def one(_session, user):
        return user

    monkeypatch.setattr(staff, "_one", one)
    session = CreatingSession(7)

    await staff.create_staff(session, None, staff.StaffCreateIn(full_name="Lan", password=GIVEN))

    assert session.added[0].must_change_password is True


async def test_a_staff_password_set_by_the_admin_must_be_changed(effects):
    user = account(must_change_password=False)

    await staff.reset_staff_password(StubSession(user), None, 1, NEW)

    assert user.must_change_password is True


async def test_the_first_admin_must_change_the_seeded_password(monkeypatch):
    monkeypatch.setattr(seed.settings, "FIRST_ADMIN_PHONE", "0912345111")
    monkeypatch.setattr(seed.settings, "FIRST_ADMIN_PASSWORD", GIVEN)
    session = StubSession()

    await seed.seed_admin(session)

    assert session.added[0].must_change_password is True


async def test_the_server_command_leaves_nothing_to_change(effects):
    """Người chạy lệnh tự gõ mật khẩu mới -> không còn là mật khẩu được giao."""
    user = account(role=Role.ADMIN)

    await reset_admin_password.reset_password(StubSession(user), 1, NEW)

    assert user.must_change_password is False


async def test_changing_the_password_in_the_profile_clears_the_flag(effects):
    user = account()

    await admin_account.change_password(StubSession(user), 1, SESSION_ID, GIVEN, NEW)

    assert user.must_change_password is False


@pytest.mark.parametrize("flag", [True, False])
def test_the_account_card_says_whether_the_password_must_change(flag):
    for role in (Role.ADMIN, Role.STAFF):
        card = sessions.to_account(account(role=role, must_change_password=flag))
        assert card.must_change_password is flag


# ---------------------------------------------------------------- đặt mật khẩu lần đầu


async def test_the_first_password_replaces_the_given_one_and_keeps_this_session(effects):
    user = account()
    session = StubSession(user)

    await admin_account.set_first_password(session, 1, SESSION_ID, NEW)

    assert verify_password(NEW, user.hashed_password)
    assert user.must_change_password is False
    assert effects == [("replace", SESSION_ID), ("audit", "account.password_changed")]
    assert session.commits == 1


@pytest.mark.parametrize(
    ("changes", "new", "code", "status"),
    [
        ({"must_change_password": False}, NEW, "E-AUTH-2", 403),
        ({}, GIVEN, "E-AUTH-40", 422),
        ({}, PHONE, "E-AUTH-26", 422),
    ],
    ids=["not-asked-to", "same-as-given", "same-as-phone"],
)
async def test_the_first_password_is_refused(effects, changes, new, code, status):
    user = account(**changes)
    before = (user.hashed_password, user.must_change_password)
    session = StubSession(user)

    with pytest.raises(AppError) as caught:
        await admin_account.set_first_password(session, 1, SESSION_ID, new)

    assert (caught.value.code, caught.value.status_code) == (code, status)
    assert (user.hashed_password, user.must_change_password) == before
    assert effects == [] and session.commits == 0


# ---------------------------------------------------------------- máy chủ chặn khi còn cờ


def walk_routes(routes, prefix: str = ""):
    """(đường dẫn đầy đủ, route) – gồm cả router con được ``include_router``."""
    for route in routes:
        if isinstance(route, APIRoute | APIWebSocketRoute):
            yield prefix + route.path, route
        elif hasattr(route, "original_router"):
            inner = prefix + route.include_context.prefix
            yield from walk_routes(route.original_router.routes, inner)


def reads_the_session(dependant) -> bool:
    return any(d.call is get_auth_state or reads_the_session(d) for d in dependant.dependencies)


ROUTES = list(walk_routes(app.routes))
SIGNED_ROUTES = [
    (method, path)
    for path, route in ROUTES
    if isinstance(route, APIRoute) and reads_the_session(route.dependant)
    for method in sorted(route.methods)
]

# Chỉ ba việc phiên còn cờ được làm: xem mình là ai, đặt mật khẩu mới, đăng xuất
ALLOWED = {
    ("GET", f"{API}/admin/auth/me"),
    ("POST", f"{API}/admin/account/first-password"),
    ("POST", f"{API}/admin/auth/logout"),
}
# Không nhận phiên quản trị dù có cờ hay không: (đầu đường dẫn) -> câu trả lời. Route mới ngoài
# danh sách này mà đọc phiên thì phải trả 403 E-AUTH-25
NOT_FOR_ADMINS = {
    f"{API}/auth/": (401, "E-AUTH-1"),  # tài khoản khách
    f"{API}/me/": (401, "E-AUTH-1"),
    f"{API}/member-area/": (401, "E-AUTH-1"),
    f"{API}/tv/": (403, "E-TV-1"),  # màn hình TV: vào bằng mã trong link
    f"{API}/web/booking/phone/verify": (422, None),  # khách chưa đăng nhập: thiếu body
}


class SweepSession(StubSession):
    async def get(self, *_args):
        return None


@pytest.fixture
def signed_in(monkeypatch):
    """App thật, chỉ thay phiên đăng nhập và phiên DB."""
    monkeypatch.setattr(ratelimit, "_backend", ratelimit.MemoryBackend())
    monkeypatch.setattr(settings, "ALLOWED_ORIGINS", [ORIGIN])
    monkeypatch.setattr(settings, "PAYMENTS_SIMULATE", True)  # tắt thì route trả 404 trước cả quyền

    async def database():
        yield SweepSession()

    def client(user: User) -> AsyncClient:
        state = AuthState(user, AdminSession(id=SESSION_ID, user_id=user.id))
        monkeypatch.setitem(app.dependency_overrides, get_auth_state, lambda: state)
        monkeypatch.setitem(app.dependency_overrides, get_session, database)
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        return AsyncClient(transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN})

    return client


async def call(client: AsyncClient, method: str, path: str, **kwargs):
    url = re.sub(r"\{[^}]+\}", "1", path)
    headers = {"Idempotency-Key": "00000000-0000-4000-8000-000000000000"}
    kwargs.setdefault("json", {})
    return await client.request(method, url, headers=headers, **kwargs)


def outcome(response) -> tuple[int, str | None]:
    try:
        return response.status_code, response.json()["detail"]["code"]
    except (ValueError, KeyError, TypeError):
        return response.status_code, None


@pytest.mark.parametrize("role", [Role.ADMIN, Role.STAFF])
async def test_every_route_of_an_admin_session_is_blocked_until_the_password_changes(
    signed_in, role
):
    assert len(SIGNED_ROUTES) > 50 and set(SIGNED_ROUTES) >= ALLOWED
    open_routes = []
    async with signed_in(account(role=role)) as client:
        for method, path in SIGNED_ROUTES:
            if (method, path) in ALLOWED:
                continue
            got = outcome(await call(client, method, path))
            if got == (403, "E-AUTH-25"):
                continue
            if any(path.startswith(p) and got == want for p, want in NOT_FOR_ADMINS.items()):
                continue
            open_routes.append((method, path, got))

    assert open_routes == []


def test_every_admin_route_looks_at_the_session():
    """Route ``/admin`` không đọc phiên thì phép quét ở trên không thấy nó."""
    missing = [
        path
        for path, route in ROUTES
        if path.startswith(f"{API}/admin/") and not reads_the_session(route.dependant)
    ]
    assert missing == []


def test_no_websocket_takes_an_admin_session():
    """Ba kênh chỉ nhận token hội viên hoặc mã màn hình TV. Kênh mới phải xét cờ rồi thêm vào."""
    sockets = {path for path, route in ROUTES if isinstance(route, APIWebSocketRoute)}
    assert sockets == {
        f"{API}/member-area/records/live",
        f"{API}/member-area/rooms/live",
        f"{API}/tv/records/live",
    }


async def test_a_blocked_session_can_still_see_itself_and_sign_out(signed_in, monkeypatch):
    async def menu_order(_session):
        return []

    async def avatar_url(_session, _user_id):
        return None

    monkeypatch.setattr(menu, "menu_order", menu_order)
    monkeypatch.setattr(sessions, "my_avatar_url", avatar_url)
    admin_session = SimpleNamespace(expires_at="2027-01-01T00:00:00Z")
    async with signed_in(account(role=Role.ADMIN)) as client:
        state = app.dependency_overrides[get_auth_state]()
        state.admin_session.expires_at = admin_session.expires_at
        me = await call(client, "GET", f"{API}/admin/auth/me")
        out = await call(client, "POST", f"{API}/admin/auth/logout")

    assert me.status_code == 200, me.text
    assert me.json()["account"]["must_change_password"] is True
    assert out.status_code == 204


async def test_a_blocked_session_can_send_its_first_password(signed_in, monkeypatch):
    sent = []

    async def set_first_password(_session, user_id, session_id, new_password):
        sent.append((user_id, session_id, new_password))

    monkeypatch.setattr(admin_account, "set_first_password", set_first_password)
    async with signed_in(account()) as client:
        path = f"{API}/admin/account/first-password"
        weak = await call(client, "POST", path, json={"new_password": "abc"})
        r = await call(client, "POST", path, json={"new_password": NEW})

    assert weak.status_code == 422
    assert r.status_code == 204, r.text
    assert sent == [(1, SESSION_ID, NEW)]


async def test_an_admin_session_without_the_flag_is_not_blocked(signed_in):
    async with signed_in(account(role=Role.ADMIN, must_change_password=False)) as client:
        r = await call(client, "GET", f"{API}/admin/staff")

    assert outcome(r) != (403, "E-AUTH-25")
