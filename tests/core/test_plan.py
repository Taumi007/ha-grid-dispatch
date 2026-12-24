from datetime import datetime, time
from zoneinfo import ZoneInfo

from custom_components.griddispatch.core.model import Reason
from custom_components.griddispatch.core.plan import Slot, make_plan, next_deadline
from custom_components.griddispatch.core.prices import parse_slots

TZ = ZoneInfo("Europe/Vienna")
H = 3600


def slots(*prices):
    return [Slot(i * H, (i + 1) * H, p) for i, p in enumerate(prices)]


def test_waits_until_latest_start():
    assert not make_plan(0, 2 * H, 10 * H).run_now
    assert make_plan(0, 2 * H, 10 * H).next_start == 8 * H - 60
    plan = make_plan(8 * H, 2 * H, 10 * H)
    assert plan.run_now and plan.reason is Reason.CATCH_UP


def test_nothing_needed():
    assert not make_plan(0, 0, 10 * H).run_now
    assert not make_plan(0, H, None).run_now


def test_cheapest_slots():
    prices = slots(5, 1, 9, 2, 9, 9)
    assert make_plan(0, 2 * H, 6 * H, prices).next_start == H
    assert make_plan(H, 2 * H, 6 * H, prices).run_now
    assert not make_plan(2 * H, H, 6 * H, prices).run_now
    assert make_plan(3 * H, H, 6 * H, prices).reason is Reason.PLANNED_SLOT


def test_cheapest_block():
    prices = slots(5, 1, 9, 3, 2, 9)
    plan = make_plan(0, 2 * H, 6 * H, prices, contiguous=True)
    assert plan.waiting and plan.next_start == 3 * H
    assert make_plan(3 * H, 2 * H, 6 * H, prices, contiguous=True).run_now


def test_prices_too_short_fall_back():
    plan = make_plan(0, 2 * H, 20 * H, slots(1))
    assert not plan.run_now and not plan.waiting


def test_deadline():
    now = datetime(2026, 3, 28, 20, 0, tzinfo=TZ)
    assert next_deadline(now, time(7)) == datetime(2026, 3, 29, 7, 0, tzinfo=TZ)
    assert next_deadline(now, time(21)).day == 28
    assert next_deadline(now, None) == datetime(2026, 3, 29, tzinfo=TZ)


def test_price_formats():
    now = datetime(2026, 6, 1, 12, tzinfo=TZ)
    t0 = datetime(2026, 6, 1, 0, tzinfo=TZ).timestamp()
    nordpool = {
        "raw_today": [
            {
                "start": datetime(2026, 6, 1, h, tzinfo=TZ),
                "end": datetime(2026, 6, 1, h + 1, tzinfo=TZ),
                "value": h,
            }
            for h in range(3)
        ],
        "today": [0.0, 1.0, 2.0] * 8,
    }
    found = parse_slots(nordpool, now)
    assert found[1] == Slot(t0 + H, t0 + 2 * H, 1) and len(found) == 24
    tibber = {
        "prices": [{"startsAt": f"2026-06-01T0{h}:00:00+02:00", "total": h} for h in range(3)]
    }
    assert parse_slots(tibber, now) == [Slot(t0 + h * H, t0 + (h + 1) * H, h) for h in range(3)]
    quarter = parse_slots({"tomorrow": [0.1] * 96}, now)
    assert len(quarter) == 96 and quarter[0].end - quarter[0].start == 900


def test_dst_day_and_garbage():
    now = datetime(2026, 10, 25, 12, tzinfo=TZ)
    found = parse_slots({"today": [0.1] * 25}, now)
    assert found[0].end - found[0].start == H
    assert parse_slots({"today": "x", "data": [{"a": 1}], "prices": None}, now) == []
