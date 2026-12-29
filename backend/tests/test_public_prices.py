"""T-006 §8: bảng giá công khai từ engine + luồng đặt sân cũ đã gỡ."""

from datetime import date, timedelta

import pytest
from sqlalchemy import text

from app.core.db import SessionLocal, engine
from app.modules.booking_engine import api
from app.modules.booking_engine.models import Resource, ResourceSchedule, ResourceType, SpecialDay
from tests.conftest import API
from tests.helpers_booking import BK, today
from tests.helpers_reports import Venue

PUBLIC = f"{BK}/prices/public"
LONG_AGO = date(2019, 1, 1)
PEAKS = [["05:00", "07:00"], ["17:00", "21:00"]]


@pytest.fixture
async def venue():
    """Cụm sân riêng, không lưu lại: đổi giờ, thêm Lễ mà không đụng sân của test khác."""
    async with SessionLocal() as s:
        yield await Venue.create(s)
        await s.rollback()


async def add_hours(venue: Venue, code: str, open_minute: int, close_minute: int, peaks, since):
    """Một phiên bản giờ mở cửa + cao điểm của sân, có hiệu lực từ ``since``."""
    venue.s.add(
        ResourceSchedule(
            tenant_id=venue.tid,
            resource_id=venue.courts[code].id,
            effective_from=since,
            open_minute=open_minute,
            close_minute=close_minute,
            peak_bands=peaks,
            created_by_label="Test",
        )
    )
    await venue.s.flush()


async def add_court(
    venue: Venue, code: str, open_minute=300, close_minute=1320, peaks=PEAKS, *, type_id=None
):
    row = Resource(
        tenant_id=venue.tid,
        code=code,
        name=f"Sân {code}",
        resource_type_id=type_id or venue.type_id,
        is_active=True,
    )
    venue.s.add(row)
    await venue.s.flush()
    venue.courts[code] = row
    await add_hours(venue, code, open_minute, close_minute, peaks, LONG_AGO)


async def prices_on(venue: Venue, day: date | None = None) -> dict:
    data = await api.public_prices(venue.s, day, tenant_id=venue.tid)
    return data.model_dump(mode="json")


async def test_public_prices_shape(anon, admin):
    r = await anon.get(PUBLIC)
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "public, max-age=300"
    data = r.json()
    assert set(data) == {
        "currency",
        "unit",
        "updated_at",
        "resource_types",
        "prices",
        "opening_hours",
        "peak_bands",
        "special_days",
        "day_type",
    }
    assert (data["currency"], data["unit"]) == ("VND", "hour")
    for t in data["resource_types"]:
        assert set(t) == {
            "code",
            "name",
            "resource_count",
            "open_time",
            "close_time",
            "hours_vary",
        }
    types = {t["code"]: t for t in data["resource_types"]}
    # Seed: 4 sân thường + S05 VIP hoạt động (S06 VIP ngừng); test khác có thể thêm sân
    assert types["vip"]["resource_count"] >= 1 and types["thuong"]["resource_count"] >= 4
    cells = {(p["resource_type_code"], p["day_type"], p["band"]) for p in data["prices"]}
    assert len(cells) == 12
    assert data["opening_hours"]["earliest_open"] <= "05:00"
    peaks = {p["resource_type_code"]: p["bands"] for p in data["peak_bands"]}
    assert ["17:00", "21:00"] in peaks["vip"]
    for day in data["special_days"]:
        assert day["date_to"] >= today().isoformat()
    for word in ("version", "updated_by", '"id"'):
        assert word not in r.text


async def test_without_date_is_today(anon):
    default = await anon.get(PUBLIC)
    explicit = await anon.get(PUBLIC, params={"date": today().isoformat()})
    assert explicit.status_code == 200, explicit.text
    assert explicit.json() == default.json()
    assert explicit.headers["cache-control"] == "public, max-age=300"


@pytest.mark.parametrize("bad", ["2026-02-30", "31/12/2026", "hom-nay", ""])
async def test_bad_date_is_422(anon, bad):
    assert (await anon.get(PUBLIC, params={"date": bad})).status_code == 422


async def test_day_type_follows_date(venue):
    await add_court(venue, "A1")
    new_year = date(today().year + 1, 1, 1)
    venue.s.add(
        SpecialDay(tenant_id=venue.tid, date_from=new_year, date_to=new_year, name="Tết Dương lịch")
    )
    await venue.s.flush()
    monday = new_year + timedelta(days=7 - new_year.weekday())  # tuần sau Tết Dương lịch

    # Lễ đầu năm sau: chưa có trong ``special_days`` (chỉ tới 31/12) vẫn phải là Lễ
    on_holiday = await prices_on(venue, new_year)
    assert (on_holiday["day_type"], on_holiday["special_days"]) == ("holiday", [])
    for offset, expected in ((0, "weekday"), (4, "weekday"), (5, "weekend"), (6, "weekend")):
        day = monday + timedelta(days=offset)
        assert (await prices_on(venue, day))["day_type"] == expected, day


async def test_special_days_do_not_follow_date(venue):
    """``special_days`` luôn là Lễ từ hôm nay tới hết năm nay, kể cả khi xem ngày của năm sau."""
    await add_court(venue, "A1")
    venue.s.add(SpecialDay(tenant_id=venue.tid, date_from=today(), date_to=today(), name="Lễ"))
    await venue.s.flush()
    expected = [{"date_from": today().isoformat(), "date_to": today().isoformat(), "name": "Lễ"}]
    for day in (None, today() + timedelta(days=1), date(today().year + 1, 1, 1)):
        assert (await prices_on(venue, day))["special_days"] == expected, day


async def test_holiday_wins_over_weekend(venue):
    await add_court(venue, "A1")
    saturday = today() + timedelta(days=(5 - today().weekday()) % 7 + 7)
    venue.s.add(SpecialDay(tenant_id=venue.tid, date_from=saturday, date_to=saturday, name="Lễ"))
    await venue.s.flush()
    assert (await prices_on(venue, saturday))["day_type"] == "holiday"


async def test_hours_follow_date(venue):
    """Lịch giờ mới có hiệu lực từ một ngày tương lai: trước ngày đó vẫn là giờ cũ."""
    await add_court(venue, "A1")
    change = today() + timedelta(days=10)
    await add_hours(venue, "A1", 360, 1440, [["18:00", "20:00"]], change)

    for day in (None, change - timedelta(days=1)):
        data = await prices_on(venue, day)
        (row,) = data["resource_types"]
        assert (row["open_time"], row["close_time"]) == ("05:00", "22:00"), day
        assert data["opening_hours"] == {"earliest_open": "05:00", "latest_close": "22:00"}
        assert data["peak_bands"][0]["bands"] == PEAKS

    data = await prices_on(venue, change)
    (row,) = data["resource_types"]
    assert (row["open_time"], row["close_time"], row["hours_vary"]) == ("06:00", "24:00", False)
    assert data["opening_hours"] == {"earliest_open": "06:00", "latest_close": "24:00"}
    assert data["peak_bands"][0]["bands"] == [["18:00", "20:00"]]


@pytest.mark.parametrize(
    ("second", "expected"),
    [
        ((300, 1320, PEAKS), ("05:00", "22:00", False)),
        ((360, 1320, [["17:00", "21:00"]]), ("05:00", "22:00", True)),
        ((300, 1380, PEAKS), ("05:00", "23:00", True)),
        ((300, 1320, [["17:00", "21:00"]]), ("05:00", "22:00", True)),
        # Hai khung liền nhau = một khung: cùng giờ, không báo khác
        (
            (300, 1320, [["05:00", "07:00"], ["17:00", "19:00"], ["19:00", "21:00"]]),
            ("05:00", "22:00", False),
        ),
    ],
)
async def test_hours_vary_within_type(venue, second, expected):
    await add_court(venue, "A1")
    await add_court(venue, "A2", *second)
    (row,) = (await prices_on(venue))["resource_types"]
    assert row["resource_count"] == 2
    assert (row["open_time"], row["close_time"], row["hours_vary"]) == expected


async def test_each_type_has_its_own_hours(venue):
    vip = ResourceType(tenant_id=venue.tid, code="vip", name="VIP", sort=1)
    venue.s.add(vip)
    await venue.s.flush()
    await add_court(venue, "A1")
    await add_court(venue, "V1", 420, 1440, [], type_id=vip.id)
    data = await prices_on(venue)
    rows = {t["code"]: (t["open_time"], t["close_time"]) for t in data["resource_types"]}
    assert rows == {"thuong": ("05:00", "22:00"), "vip": ("07:00", "24:00")}
    # Khác giờ giữa hai loại không phải là "khác giờ trong cùng loại"
    assert not any(t["hours_vary"] for t in data["resource_types"])


async def test_type_without_hours_on_date(venue):
    await add_court(venue, "A1")
    data = await prices_on(venue, LONG_AGO - timedelta(days=1))
    (row,) = data["resource_types"]
    assert (row["open_time"], row["close_time"], row["hours_vary"]) == (None, None, False)


async def test_legacy_booking_api_removed(anon, admin):
    for path in ("/courts", "/venue/config", "/price-rules", "/bookings/availability"):
        assert (await anon.get(f"{API}{path}")).status_code == 404, path
    assert (await admin.get(f"{API}/admin/bookings")).status_code == 404


async def test_legacy_tables_renamed_not_dropped():
    async with engine.connect() as conn:
        names = set(
            await conn.scalars(
                text(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name LIKE 'legacy_%'"
                )
            )
        )
    assert names == {
        "legacy_courts",
        "legacy_price_rules",
        "legacy_bookings",
        "legacy_booking_slots",
        "legacy_payments",
    }
