"""Ảnh quảng cáo ở Tổng quan hội viên: Admin quản lý, hội viên thấy trong ``/overview``."""

import asyncio
import io
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from PIL import Image, ImageCms
from sqlalchemy import delete, event, select

from app.core import images
from app.core.audit import AuditLog
from app.core.config import settings
from app.core.db import SessionLocal, engine
from app.modules.auth.models import RolePermission
from app.modules.site_banners.models import SiteBanner
from tests.conftest import API, last_audit_id, new_registered

BANNERS = f"{API}/admin/site/banners"
OVERVIEW = f"{API}/member-area/overview"
BAD_IMAGE = "Ảnh phải là JPG, PNG hoặc WebP, tối đa 5 MB."


@pytest.fixture(autouse=True)
async def no_banners():
    async def wipe():
        async with SessionLocal() as s:
            await s.execute(delete(SiteBanner))
            await s.commit()

    await wipe()
    yield
    await wipe()


def picture(size=(400, 200), color=(200, 30, 30), fmt="PNG", mode="RGB", **save) -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, color).save(buf, fmt, **save)
    return buf.getvalue()


def form(data: bytes, width=400, x=0, y=0, **fields) -> dict:
    return {
        "files": {"file": ("anh.png", data, "image/png")},
        "data": {"crop_x": x, "crop_y": y, "crop_width": width, **fields},
    }


async def add(admin, description="Giải tháng 1", data: bytes | None = None, **fields) -> dict:
    body = form(data or picture(), description=description, **fields)
    r = await admin.post(BANNERS, **body)
    assert r.status_code == 201, r.text
    return r.json()


async def listed(admin) -> list[dict]:
    r = await admin.get(BANNERS)
    assert r.status_code == 200, r.text
    return r.json()["items"]


def field_errors(r) -> dict[str, str]:
    assert r.status_code == 422, r.text
    return {e["field"]: e["message"] for e in r.json()["detail"]["fields"]}


async def audits(since: int) -> list[AuditLog]:
    async with SessionLocal() as s:
        rows = await s.scalars(
            select(AuditLog)
            .where(AuditLog.id > since, AuditLog.action.like("settings.banner%"))
            .order_by(AuditLog.id)
        )
        return list(rows)


# ------------------------------------------------------------------ xử lý ảnh 2:1


def decoded(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    assert img.format == "WEBP"
    return img


def test_wide_image_is_capped_at_1600x800():
    out = images.process_wide(picture((3000, 2000)), images.WideCrop(0, 100, 3000))
    assert decoded(out).size == (1600, 800)


def test_small_wide_image_is_not_enlarged():
    out = images.process_wide(picture((500, 400)), images.WideCrop(10, 20, 401))
    assert decoded(out).size == (400, 200), "bề ngang lẻ vẫn ra đúng 2:1"


def test_wide_crop_takes_the_chosen_area():
    src = Image.new("RGB", (400, 400), (0, 0, 255))
    src.paste((255, 0, 0), (100, 200, 300, 300))
    buf = io.BytesIO()
    src.save(buf, "PNG")
    out = decoded(images.process_wide(buf.getvalue(), images.WideCrop(100, 200, 200)))
    for spot in ((3, 3), (196, 96)):
        r, _, b = out.convert("RGB").getpixel(spot)
        assert r > 200 and b < 60


def test_wide_image_drops_metadata_and_follows_exif_rotation():
    exif = Image.Exif()
    exif[0x010F] = "MayAnhBiMat"
    exif[0x0112] = 6  # xoay 90°: 400×900 -> 900×400
    src = picture((400, 900), fmt="JPEG", exif=exif.tobytes(), icc_profile=b"\0" * 128)
    out = images.process_wide(src, images.WideCrop(100, 0, 800))
    img = decoded(out)
    assert img.size == (800, 400)
    assert not img.getexif() and "icc_profile" not in img.info and b"MayAnhBiMat" not in out


def test_wide_image_keeps_transparency_of_palette_png():
    src = Image.new("RGBA", (2000, 1000), (0, 0, 0, 0))
    src.paste((10, 200, 10, 255), (0, 0, 1000, 1000))
    buf = io.BytesIO()
    src.convert("P", palette=Image.Palette.ADAPTIVE).save(buf, "PNG", transparency=0)
    out = decoded(images.process_wide(buf.getvalue(), images.WideCrop(0, 0, 2000)))
    assert out.convert("RGBA").getchannel("A").getextrema()[0] == 0


@pytest.mark.parametrize("mode", ["I;16", "I;16B"])
def test_16_bit_gray_png_keeps_its_brightness(mode):
    out = decoded(images.process_wide(picture(color=20000, mode=mode), images.WideCrop(0, 0, 400)))
    r, g, b = out.convert("RGB").getpixel((200, 100))
    assert max(r, g, b) - min(r, g, b) <= 2 and abs(r - 20000 / 256) <= 3


def _swapped_profile() -> bytes:
    """ICC hợp lệ khác hẳn sRGB: đổi chỗ màu gốc đỏ và xanh dương -> (255, 0, 0) là xanh dương."""
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    assert icc.count(b"rXYZ") == icc.count(b"bXYZ") == 1
    return icc.replace(b"rXYZ", b"tmp_").replace(b"bXYZ", b"rXYZ").replace(b"tmp_", b"bXYZ")


@pytest.mark.parametrize("mode", ["RGB", "RGBA", "P"])
@pytest.mark.parametrize("width", [400, 3200])
def test_colors_are_converted_to_srgb_before_the_profile_is_dropped(mode, width):
    src = Image.new("RGBA" if mode == "RGBA" else "RGB", (width, width // 2), (255, 0, 0))
    if mode == "RGBA":
        src.putalpha(100)
    buf = io.BytesIO()
    src.convert(mode).save(buf, "PNG", icc_profile=_swapped_profile())
    out = decoded(images.process_wide(buf.getvalue(), images.WideCrop(0, 0, width)))
    assert "icc_profile" not in out.info
    r, _, b, a = out.convert("RGBA").getpixel((100, 50))
    assert b > 200 and r < 60 and abs(a - (100 if mode == "RGBA" else 255)) <= 2


@pytest.mark.parametrize("icc", [b"rac", b"\0" * 128, _swapped_profile()[:200]])
def test_broken_color_profile_does_not_reject_the_image(icc):
    out = images.process_wide(picture(icc_profile=icc), images.WideCrop(0, 0, 400))
    r, _, b = decoded(out).convert("RGB").getpixel((200, 100))
    assert r > 180 and b < 60


@pytest.mark.parametrize("icc", [None, b"rac", _swapped_profile()])  # profile RGB trên ảnh CMYK
def test_cmyk_jpeg_is_accepted(icc):
    src = picture(color=(0, 255, 255, 0), fmt="JPEG", mode="CMYK", icc_profile=icc)
    r, _, b = (
        decoded(images.process_wide(src, images.WideCrop(0, 0, 400)))
        .convert("RGB")
        .getpixel((200, 100))
    )
    assert r > 200 and b < 60


@pytest.mark.parametrize(
    "crop", [(0, 0, 402), (1, 0, 400), (0, 1, 400), (-1, 0, 100), (0, -1, 100), (0, 0, 1)]
)
def test_wide_crop_must_fit_the_image(crop):
    with pytest.raises(images.AppError) as e:
        images.process_wide(picture((400, 200)), images.WideCrop(*crop))
    assert e.value.code == "E-HV-13" and e.value.message == "Vùng cắt ảnh không hợp lệ."


# ------------------------------------------------------------------ quyền


async def _write_calls(client, banner_id: int) -> list:
    one = f"{BANNERS}/{banner_id}"
    return [
        await client.get(BANNERS),
        await client.post(BANNERS, **form(picture(), description="Ảnh lạ")),
        await client.patch(one, json={"is_active": False}),
        await client.put(f"{one}/image", **form(picture())),
        await client.put(f"{BANNERS}/order", json={"ids": [banner_id]}),
        await client.delete(one),
        await client.get(f"{one}/image"),
    ]


async def test_only_admin_manages_banners(admin, staff, customer, anon):
    banner = await add(admin)
    # NV không làm được dù dòng quyền bị thêm tay vào bảng Phân quyền
    async with SessionLocal() as s:
        s.add(RolePermission(role="staff", perm="settings.site"))
        await s.commit()
    try:
        for client, status in ((anon, 401), (customer, 403), (staff, 403)):
            got = [r.status_code for r in await _write_calls(client, banner["id"])]
            assert got == [status] * 7
    finally:
        async with SessionLocal() as s:
            await s.execute(delete(RolePermission).where(RolePermission.perm == "settings.site"))
            await s.commit()
    assert await listed(admin) == [banner]


async def test_writes_need_same_site_origin(admin):
    r = await admin.post(
        BANNERS,
        **form(picture(), description="Ảnh"),
        headers={"Origin": "https://evil.example"},
    )
    assert r.status_code == 403 and r.json()["detail"]["code"] == "E-SEC-1"


# ------------------------------------------------------------------ thêm, sửa, link


async def test_add_banner_returns_what_the_admin_screen_needs(admin):
    banner = await add(admin, "  Giải   tháng 1 ", link=" /hoi-vien/dat-san ")
    assert banner["description"] == "Giải tháng 1" and banner["link"] == "/hoi-vien/dat-san"
    assert banner["is_active"] is True
    assert (await admin.get(banner["image_url"])).headers["content-type"] == "image/webp"
    body = (await admin.get(BANNERS)).json()
    assert body == {"items": [banner], "max_items": 8}


async def test_banner_can_be_added_switched_off_and_without_link(admin):
    banner = await add(admin, link="", is_active="false")
    assert banner["link"] is None and banner["is_active"] is False


def short_id(value: str) -> str:
    return ascii(value)[:40]


GOOD_LINKS = {
    "/hoi-vien/dat-san": "/hoi-vien/dat-san",
    "/": "/",
    "/tin-tuc/giai?thang=1&next=https://a.vn//x#dau": "/tin-tuc/giai?thang=1&next=https://a.vn//x#dau",
    "/tin-tức/giải-đấu": "/tin-tức/giải-đấu",
    "https://facebook.com/san.cau": "https://facebook.com/san.cau",
    "HTTPS://Example.com:8443/a//b?q=1": "https://Example.com:8443/a//b?q=1",
    "https://sân-cầu.vn/": "https://sân-cầu.vn/",
    "https://www.google.com/maps/@21.02,105.8,15z": "https://www.google.com/maps/@21.02,105.8,15z",
    "https://127.0.0.1:8080/a": "https://127.0.0.1:8080/a",
    "https://1.2.3.example.com": "https://1.2.3.example.com",
    "  https://zalo.me/0912345678  ": "https://zalo.me/0912345678",
    "   ": None,
}
BAD_LINKS = [
    "//evil.com",
    "/\\evil.com",
    "\\\\evil.com",
    "/a\\b",
    "/a//evil.com",
    "/.//evil.com",
    "/%2e//evil.com",
    "/a/../b",
    "/a/%2E%2e/b",
    "/\t/evil.com",
    "/\n/evil.com",
    "/a b",
    "/a\u200bb",
    "\x01javascript:alert(1)",
    "\u00a0javascript:alert(1)",
    "javascript:alert(1)",
    "JavaScript:alert(1)",
    "java\nscript:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "vbscript:x",
    "http://example.com",
    "hoi-vien/dat-san",
    "facebook.com/san",
    "https:evil.com",
    "https:/evil.com",
    "https://",
    "https:///evil.com",
    "https://?x",
    "https://user:pass@evil.com",
    "https://facebook.com@evil.com",
    "https://@evil.com",
    "https://evil.com\\@facebook.com",
    "https://exa mple.com",
    "https://a..b",
    "https://a.com:99999",
    "https://a.com:abc",
    "https://<b>.com",
    "https://[::1",
    # Trình duyệt coi nhãn cuối là số thì cả tên miền là IPv4 -> các link này không mở được
    "https://999999999999",
    "https://a.123",
    "https://256.1.1.1",
    "https://1.2.3",
    "https://a.0x1f",
    # Chữ vô hình
    "https://\u3164",
    "https://a\u3164.com",
    "/a\u3164",
    "/a\u2800",
    "/a\ufe0f",
    "/" + "a" * 500,
]


@pytest.mark.parametrize("link", GOOD_LINKS, ids=short_id)
async def test_good_links_are_kept(link, admin):
    banner = await add(admin)
    r = await admin.patch(f"{BANNERS}/{banner['id']}", json={"link": link})
    assert r.status_code == 200, r.text
    assert r.json()["link"] == GOOD_LINKS[link]


@pytest.mark.parametrize("link", BAD_LINKS, ids=short_id)
async def test_bad_links_are_rejected_on_add_and_edit(link, admin):
    r = await admin.post(BANNERS, **form(picture(), description="Ảnh", link=link))
    assert set(field_errors(r)) == {"link"}
    banner = await add(admin, link="/cu")
    r = await admin.patch(f"{BANNERS}/{banner['id']}", json={"link": link})
    assert set(field_errors(r)) == {"link"}
    assert (await listed(admin)) == [banner]


@pytest.mark.parametrize(
    "description",
    ["", "   ", "\x00", "\u200b\u200d", " \u3164\u2800 ", "\ufe0f", "a" * 151],
    ids=short_id,
)
async def test_description_is_required_and_short(description, admin):
    r = await admin.post(BANNERS, **form(picture(), description=description))
    assert set(field_errors(r)) == {"description"}
    banner = await add(admin)
    r = await admin.patch(f"{BANNERS}/{banner['id']}", json={"description": description})
    assert set(field_errors(r)) == {"description"}


async def test_all_field_errors_come_back_together(admin):
    r = await admin.post(BANNERS, **form(picture(), description=" ", link="http://a.vn"))
    assert set(field_errors(r)) == {"description", "link"}


async def test_edit_changes_only_the_sent_fields(admin):
    banner = await add(admin, link="/cu")
    one = f"{BANNERS}/{banner['id']}"
    assert (await admin.patch(one, json={"is_active": False})).json() == {
        **banner,
        "is_active": False,
    }
    r = await admin.patch(one, json={"description": "Mới", "link": None, "is_active": True})
    assert r.json() == {**banner, "description": "Mới", "link": None}
    for body in ({"is_active": None}, {"description": None}, {"position": 3}):
        assert (await admin.patch(one, json=body)).status_code == 422


async def test_missing_banner_is_404(admin):
    for r in (await _write_calls(admin, 999_999))[2:4] + (await _write_calls(admin, 999_999))[5:]:
        assert r.status_code == 404
    assert (await admin.delete(f"{BANNERS}/{2**63}")).status_code == 404


# ------------------------------------------------------------------ ảnh xấu, quá nặng


def _bomb_png() -> bytes:
    buf = io.BytesIO()
    Image.new("1", (7000, 7000)).save(buf, "PNG", optimize=True)
    return buf.getvalue()


@pytest.mark.parametrize(
    "data",
    [
        pytest.param(b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>', id="svg"),
        pytest.param(b"<html><script>alert(1)</script></html>", id="html"),
        pytest.param(b"\x89PNG\r\n\x1a\n" + b"<script>" * 20, id="png-header-polyglot"),
        pytest.param(b"GIF89a" + b"\x00" * 100, id="gif"),
        pytest.param(b"", id="empty"),
        pytest.param(_bomb_png(), id="decompression-bomb"),
        pytest.param(picture((100, 100)), id="crop-outside"),
    ],
)
async def test_bad_images_are_rejected(data, admin):
    r = await admin.post(BANNERS, **form(data, description="Ảnh"))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "E-HV-13", r.text
    banner = await add(admin)
    r = await admin.put(f"{BANNERS}/{banner['id']}/image", **form(data))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "E-HV-13", r.text
    assert await listed(admin) == [banner]


def _noise() -> bytes:
    buf = io.BytesIO()
    Image.effect_noise((600, 300), 100).convert("RGB").save(buf, "PNG")
    assert 200_000 < len(buf.getvalue()) < 1_000_000
    return buf.getvalue()


async def test_upload_paths_accept_files_over_the_normal_body_limit(admin):
    banner = await add(admin, data=_noise())
    r = await admin.put(f"{BANNERS}/{banner['id']}/image", **form(_noise()))
    assert r.status_code == 200, r.text


async def test_too_heavy_images_get_the_image_message(admin, monkeypatch):
    banner = await add(admin)
    monkeypatch.setattr(settings, "AVATAR_MAX_BYTES", 10_000)
    for r in (
        await admin.post(BANNERS, **form(_noise(), description="Ảnh")),
        await admin.put(f"{BANNERS}/{banner['id']}/image", **form(_noise())),
    ):
        assert r.status_code == 413
        assert r.json()["detail"] == {"code": "E-HV-13", "message": BAD_IMAGE}


async def test_other_banner_paths_keep_the_normal_body_limit(admin):
    r = await admin.put(f"{BANNERS}/order", json={"ids": [1] * 50_000})
    assert r.status_code == 413 and r.json()["detail"]["code"] == "E-SEC-6"


# ------------------------------------------------------------------ trần 8, thứ tự, xóa


async def test_ninth_banner_is_refused_even_when_added_at_once(admin):
    for i in range(6):
        await add(admin, f"Ảnh {i}", is_active="false")  # ảnh tắt vẫn tính vào trần
    results = await asyncio.gather(
        *(admin.post(BANNERS, **form(picture(), description=f"Cùng lúc {i}")) for i in range(5))
    )
    assert sorted(r.status_code for r in results) == [201, 201, 409, 409, 409]
    refused = next(r for r in results if r.status_code == 409)
    assert refused.json()["detail"] == {
        "code": "E-BANNER-1",
        "message": "Đã đủ 8 ảnh. Xóa bớt một ảnh để thêm ảnh mới.",
    }
    assert len(await listed(admin)) == 8


async def test_order_is_saved_and_new_banner_goes_last(admin):
    a, b, c = [(await add(admin, name))["id"] for name in ("A", "B", "C")]
    r = await admin.put(f"{BANNERS}/order", json={"ids": [c, a, b]})
    assert r.status_code == 200, r.text
    assert [i["id"] for i in r.json()["items"]] == [c, a, b]
    assert (await admin.delete(f"{BANNERS}/{a}")).status_code == 204
    d = (await add(admin, "D"))["id"]
    assert [i["id"] for i in await listed(admin)] == [c, b, d]


async def test_order_from_a_stale_screen_is_refused(admin):
    a, b = (await add(admin, "A"))["id"], (await add(admin, "B"))["id"]
    for ids in ([a], [], [a, a], [a, b, b], [a, b, 999_999], [a, 999_999]):
        r = await admin.put(f"{BANNERS}/order", json={"ids": ids})
        assert r.status_code == 409 and r.json()["detail"]["code"] == "E-012", ids
    assert [i["id"] for i in await listed(admin)] == [a, b]


# ------------------------------------------------------------------ ảnh công khai


async def public_banners(member) -> list[dict]:
    r = await member.get(OVERVIEW)
    assert r.status_code == 200, r.text
    return r.json()["banners"]


async def test_members_see_active_banners_in_order(admin):
    a = await add(admin, "A", link="/hoi-vien/dat-san")
    b = await add(admin, "B", is_active="false")
    c = await add(admin, "C")
    await admin.put(f"{BANNERS}/order", json={"ids": [c["id"], b["id"], a["id"]]})
    async with new_registered() as member:
        got = await public_banners(member)
        assert [(i["id"], i["description"], i["link"]) for i in got] == [
            (c["id"], "C", None),
            (a["id"], "A", "/hoi-vien/dat-san"),
        ]
        assert set(got[0]) == {"id", "image_url", "description", "link"}
        # Admin sửa xong là lần tải sau thấy, dù trình duyệt gửi ETag cũ
        etag = (await member.get(OVERVIEW)).headers["etag"]
        await admin.patch(f"{BANNERS}/{c['id']}", json={"is_active": False})
        r = await member.get(OVERVIEW, headers={"If-None-Match": etag})
        assert r.status_code == 200 and [i["id"] for i in r.json()["banners"]] == [a["id"]]


@contextmanager
def banner_reads() -> Iterator[list[str]]:
    """Các câu SELECT bảng ảnh chạy trong khối."""
    seen: list[str] = []

    def record(conn, cursor, statement, *_):
        if statement.startswith("SELECT") and "FROM site_banner" in statement:
            seen.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    try:
        yield seen
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", record)


async def test_overview_never_reads_image_bytes(admin):
    await add(admin)
    async with new_registered() as member:
        with banner_reads() as reads:
            assert len(await public_banners(member)) == 1
    assert len(reads) == 1 and "bytes" not in reads[0]


async def test_admin_list_edit_order_and_delete_never_read_image_bytes(admin):
    a, b = (await add(admin, "A"))["id"], (await add(admin, "B"))["id"]
    with banner_reads() as reads:
        assert len(await listed(admin)) == 2
        assert (await admin.patch(f"{BANNERS}/{a}", json={"link": "/x"})).status_code == 200
        assert (await admin.put(f"{BANNERS}/order", json={"ids": [b, a]})).status_code == 200
        assert (await admin.delete(f"{BANNERS}/{a}")).status_code == 204
    assert len(reads) == 4 and not [q for q in reads if "bytes" in q]


async def test_public_image_is_cached_until_it_changes(admin, anon):
    banner = await add(admin)
    async with new_registered() as member:
        url = (await public_banners(member))[0]["image_url"]
        r = await anon.get(url)
        assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
        assert r.headers["x-content-type-options"] == "nosniff"
        assert "immutable" in r.headers["cache-control"]
        assert Image.open(io.BytesIO(r.content)).size == (400, 200)
        same = await anon.get(url, headers={"If-None-Match": r.headers["etag"]})
        assert same.status_code == 304
        assert "immutable" not in (await anon.get(url.split("?")[0])).headers["cache-control"]

        r = await admin.put(f"{BANNERS}/{banner['id']}/image", **form(picture(color=(0, 0, 200))))
        assert r.status_code == 200 and r.json()["image_url"] != banner["image_url"]
        changed = (await public_banners(member))[0]["image_url"]
        assert changed != url
        # Link cũ trả ảnh mới nhưng không được giữ lâu
        assert "immutable" not in (await anon.get(url)).headers["cache-control"]


async def test_switched_off_or_deleted_image_is_hidden_from_the_public(admin, anon, customer):
    banner = await add(admin)
    async with new_registered() as member:
        url = (await public_banners(member))[0]["image_url"]
    etag = (await anon.get(url)).headers["etag"]
    await admin.patch(f"{BANNERS}/{banner['id']}", json={"is_active": False})
    for client in (anon, customer, admin):
        r = await client.get(url, headers={"If-None-Match": etag})
        assert r.status_code == 404 and r.headers["cache-control"] == "no-store"
    shown = await admin.get(banner["image_url"])
    assert shown.status_code == 200 and "private" in shown.headers["cache-control"]
    assert (await admin.delete(f"{BANNERS}/{banner['id']}")).status_code == 204
    assert (await anon.get(url)).status_code == 404
    assert (await admin.get(banner["image_url"])).status_code == 404


# ------------------------------------------------------------------ nhật ký


async def test_every_write_is_logged_with_before_and_after(admin):
    since = await last_audit_id()
    a = await add(admin, "A", link="/cu")
    b = await add(admin, "B", is_active="false")
    one = f"{BANNERS}/{a['id']}"
    await admin.patch(one, json={"description": "A2", "link": None, "is_active": False})
    await admin.put(f"{one}/image", **form(picture(color=(0, 0, 9))))
    await admin.put(f"{BANNERS}/order", json={"ids": [b["id"], a["id"]]})
    await admin.delete(one)
    # Không đổi gì -> không ghi
    await admin.patch(f"{BANNERS}/{b['id']}", json={"description": "B", "is_active": False})
    await admin.put(f"{BANNERS}/order", json={"ids": [b["id"]]})

    def change(field, before, after):
        return {"field": field, "before": before, "after": after}

    rows = await audits(since)
    assert [(r.action, r.entity_code, r.detail["changes"]) for r in rows] == [
        (
            "settings.banner_create",
            f"site_banner:{a['id']}",
            [
                change("Mô tả", None, "A"),
                change("Link", None, "/cu"),
                change("Hiển thị", None, "Bật"),
            ],
        ),
        (
            "settings.banner_create",
            f"site_banner:{b['id']}",
            [change("Mô tả", None, "B"), change("Hiển thị", None, "Tắt")],
        ),
        (
            "settings.banner_update",
            f"site_banner:{a['id']}",
            [
                change("Mô tả", "A", "A2"),
                change("Link", "/cu", None),
                change("Hiển thị", "Bật", "Tắt"),
            ],
        ),
        (
            "settings.banner_image",
            f"site_banner:{a['id']}",
            [change("Ảnh", "Có ảnh", "Ảnh mới")],
        ),
        (
            "settings.banner_order",
            "site_banner",
            [change("B", "Vị trí 2", "Vị trí 1"), change("A2", "Vị trí 1", "Vị trí 2")],
        ),
        (
            "settings.banner_delete",
            f"site_banner:{a['id']}",
            [change("Mô tả", "A2", None), change("Hiển thị", "Tắt", None)],
        ),
    ]
    assert {r.actor_type for r in rows} == {"admin"}
    assert rows[0].detail["target"]["name"] == "Ảnh quảng cáo: A"
