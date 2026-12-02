"""Admin đặt mật khẩu mới cho hội viên từ màn Hội viên (``POST /members/{code}/password``)."""

import hashlib
import json
import uuid

import pytest
from sqlalchemy import delete, func, select, update

from app.core.audit import AuditLog
from app.core.db import SessionLocal
from app.core.errors import AppError
from app.core.idempotency import IdempotencyKey
from app.core.permissions import ADMIN_ONLY, DEFAULT_ROLE_PERMS, Perm
from app.modules.auth import member_accounts
from app.modules.auth.models import User
from app.modules.auth.roles import HIDDEN
from app.modules.members.models import Customer
from tests.conftest import API, _client, extra_admin, idem, sign_in, unique_phone

M = f"{API}/members"
NEW_PASSWORD = "MatKhauMoi9"


@pytest.fixture
async def phones():
    """SĐT test tạo ra -> xóa hồ sơ + tài khoản sau test."""
    created: list[str] = []
    yield created
    async with SessionLocal() as s:
        await s.execute(delete(Customer).where(Customer.phone.in_(created)))
        await s.execute(delete(User).where(User.phone.in_(created), User.role == "member"))
        await s.commit()


async def add_member(admin, phones: list[str], phone: str | None = None) -> dict:
    """Admin thêm hội viên -> tài khoản web mật khẩu ban đầu = SĐT (bắt đổi)."""
    phone = phone or unique_phone()
    phones.append(phone)
    r = await admin.post(
        M, json={"full_name": f"HV MK {uuid.uuid4().hex[:6]}", "phone": phone}, headers=idem()
    )
    assert r.status_code == 201, r.text
    return r.json()


async def set_password(client, code: str, password: str = NEW_PASSWORD, headers=None):
    return await client.post(
        f"{M}/{code}/password",
        json={"password": password},
        headers=idem() if headers is None else headers,
    )


async def account_of(phone: str) -> User | None:
    async with SessionLocal() as s:
        return await s.scalar(select(User).where(User.phone == phone))


async def audit_rows(code: str) -> list[AuditLog]:
    """Dòng ``member.password_reset`` của hồ sơ **vừa tạo** – fixture xóa hồ sơ sau test nên mã HV
    được cấp lại; chỉ lấy các dòng sau lần ``member.create`` mới nhất của mã này."""
    async with SessionLocal() as s:
        created = await s.scalar(
            select(func.max(AuditLog.id)).where(
                AuditLog.action == "member.create", AuditLog.entity_code == code
            )
        )
        return list(
            await s.scalars(
                select(AuditLog)
                .where(
                    AuditLog.action == "member.password_reset",
                    AuditLog.entity_code == code,
                    AuditLog.id > (created or 0),
                )
                .order_by(AuditLog.id)
            )
        )


def test_permission_is_admin_only_and_hidden_from_roles_tab():
    assert Perm.MEMBER_PASSWORD_RESET in ADMIN_ONLY
    assert Perm.MEMBER_PASSWORD_RESET in HIDDEN
    assert Perm.MEMBER_PASSWORD_RESET not in DEFAULT_ROLE_PERMS["staff"]


async def test_admin_sets_password_signs_member_out_and_clears_initial_flag(admin, phones):
    row = await add_member(admin, phones)
    code, phone = row["member_code"], row["phone"]
    assert (await admin.get(f"{M}/{code}")).json()["can"]["set_password"] is True

    async with _client() as member:
        r = await sign_in(member, phone, phone)  # mật khẩu ban đầu = SĐT
        assert r.status_code == 200, r.text
        assert (await member.get(f"{API}/auth/me")).status_code == 200
        async with SessionLocal() as s:  # vài lần nhập sai trước đó -> gỡ khi đặt mật khẩu
            await s.execute(update(User).where(User.phone == phone).values(failed_login_count=3))
            await s.commit()

        r = await set_password(admin, code)
        assert r.status_code == 200, r.text
        assert r.json() == {"account_created": False, "signed_out": True, "account_active": True}
        assert NEW_PASSWORD not in r.text

        # JWT cũ (token_version cũ) hết hiệu lực -> đăng xuất mọi thiết bị
        assert (await member.get(f"{API}/auth/me")).status_code == 401

    user = await account_of(phone)
    assert user is not None
    assert user.must_change_password is False and user.failed_login_count == 0
    async with _client() as c:
        assert (await sign_in(c, phone, phone)).status_code == 401  # mật khẩu cũ hết dùng
        r = await sign_in(c, phone, NEW_PASSWORD)
        assert r.status_code == 200, r.text
        me = (await c.get(f"{API}/auth/me")).json()
        assert me["must_change_password"] is False  # không bắt hội viên đổi lại

    [log] = await audit_rows(code)
    assert log.actor_type == "admin"
    assert log.detail["target"] == {"code": code, "name": row["full_name"]}
    assert log.detail["changes"] == [{"field": "Mật khẩu", "before": None, "after": "Đã đặt lại"}]
    assert NEW_PASSWORD not in str(log.detail) and phone not in str(log.detail)


async def test_creates_account_when_phone_has_none(admin, phones):
    row = await add_member(admin, phones)
    code, phone = row["member_code"], row["phone"]
    async with SessionLocal() as s:
        await s.execute(delete(User).where(User.phone == phone))
        await s.commit()

    r = await set_password(admin, code)
    assert r.status_code == 200, r.text
    assert r.json() == {"account_created": True, "signed_out": False, "account_active": True}
    user = await account_of(phone)
    assert user is not None and user.role == "member" and user.is_active
    assert user.must_change_password is False and user.member_account_at is not None
    assert user.full_name == row["full_name"]
    async with _client() as c:
        assert (await sign_in(c, phone, NEW_PASSWORD)).status_code == 200

    [log] = await audit_rows(code)
    assert [x["field"] for x in log.detail["changes"]] == ["Mật khẩu", "Tài khoản web"]


async def test_inactive_member_gets_password_but_account_stays_locked(admin, phones):
    row = await add_member(admin, phones)
    code, phone = row["member_code"], row["phone"]
    r = await admin.patch(f"{M}/{code}", json={"is_active": False, "version": row["version"]})
    assert r.status_code == 200, r.text

    r = await set_password(admin, code)
    assert r.status_code == 200, r.text
    assert r.json()["account_active"] is False
    user = await account_of(phone)
    assert user is not None and user.is_active is False
    async with _client() as c:  # tài khoản khóa: đăng nhập như sai thông tin (không lộ trạng thái)
        r = await sign_in(c, phone, NEW_PASSWORD)
        assert r.status_code == 401 and r.json()["detail"]["code"] == "E-AUTH-10"

    # Chưa có tài khoản + hội viên Ngừng -> tạo tài khoản đang khóa
    async with SessionLocal() as s:
        await s.execute(delete(User).where(User.phone == phone))
        await s.commit()
    r = await set_password(admin, code)
    assert r.status_code == 200, r.text
    assert r.json() == {"account_created": True, "signed_out": False, "account_active": False}
    user = await account_of(phone)
    assert user is not None and user.is_active is False


async def test_staff_is_forbidden(staff, admin, phones):
    row = await add_member(admin, phones)
    assert (await staff.get(f"{M}/{row['member_code']}")).json()["can"]["set_password"] is False
    r = await set_password(staff, row["member_code"])
    assert r.status_code == 403 and r.json()["detail"]["code"] == "E-AUTH-2"


async def test_password_rules(admin, phones):
    row = await add_member(admin, phones)
    code, phone = row["member_code"], row["phone"]
    for weak in ("yeu", "khongcoinhoa1", "KHONGCOSO", phone):
        r = await set_password(admin, code, weak)
        assert r.status_code == 422, (weak, r.text)
    user = await account_of(phone)
    assert user is not None and user.must_change_password is True  # không đổi gì


async def test_password_equal_to_phone_is_rejected():
    """E-AUTH-26: SĐT thật (toàn chữ số) đã trượt quy tắc ở schema; nhánh trùng SĐT kiểm ở tầng
    tài khoản – truyền thẳng một "SĐT" đạt quy tắc mật khẩu."""
    phone = "Aa0912345678"
    async with SessionLocal() as s:
        with pytest.raises(AppError) as e:
            await member_accounts.set_member_password(s, phone, "X", phone, True)
    assert e.value.status_code == 422 and e.value.detail["code"] == "E-AUTH-26"


async def test_not_found_for_unknown_code_and_temp_profile(admin, phones):
    assert (await set_password(admin, "HV9998")).status_code == 404
    assert (await set_password(admin, "khong-phai-ma")).status_code == 404
    phone = unique_phone()
    phones.append(phone)
    r = await admin.post(f"{M}/temp", json={"full_name": "Tạm MK", "phone": phone}, headers=idem())
    assert r.status_code == 201, r.text
    r = await set_password(admin, r.json()["ref"])
    assert r.status_code == 404 and r.json()["detail"]["code"] == "E-NOT-FOUND"
    assert await account_of(phone) is None


async def test_phone_of_admin_account_is_rejected(admin, phones):
    async with extra_admin("AdminPhu123") as (_, admin_phone):
        row = await add_member(admin, phones, phone=admin_phone)  # tài khoản Admin giữ nguyên
        r = await set_password(admin, row["member_code"])
        assert r.status_code == 409
        assert r.json()["detail"]["code"] == "E-AUTH-34"
        async with _client() as c:  # mật khẩu Admin không đổi
            assert (await sign_in(c, admin_phone, "AdminPhu123")).status_code == 200
        assert await audit_rows(row["member_code"]) == []


async def test_requires_idempotency_key_and_replays(admin, phones):
    row = await add_member(admin, phones)
    code = row["member_code"]
    r = await set_password(admin, code, headers={})
    assert r.status_code == 400 and r.json()["detail"]["code"] == "E-SEC-2"

    headers = idem()
    first = await set_password(admin, code, headers=headers)
    again = await set_password(admin, code, headers=headers)
    assert first.status_code == again.status_code == 200
    assert again.headers.get("Idempotent-Replayed") == "true"
    assert again.json() == first.json()
    assert len(await audit_rows(code)) == 1
    # Cùng key, mật khẩu khác -> 422 E-SEC-4; DB không lưu hash trần của body có mật khẩu
    other = await set_password(admin, code, "MatKhauKhac9", headers=headers)
    assert other.status_code == 422 and other.json()["detail"]["code"] == "E-SEC-4"
    key = uuid.UUID(headers["Idempotency-Key"])
    async with SessionLocal() as s:
        stored = await s.scalar(select(IdempotencyKey).where(IdempotencyKey.key == key))
    assert stored is not None and NEW_PASSWORD not in str(stored.response)
    body = json.dumps({"password": NEW_PASSWORD}, sort_keys=True, separators=(",", ":"))
    plain = hashlib.sha256(f"{stored.method_path}\n{body}".encode()).hexdigest()
    assert stored.request_hash != plain  # HMAC khóa SECRET_KEY, không dò ngược được mật khẩu
