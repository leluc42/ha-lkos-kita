"""Tests for Ferien/Urlaub as all-day calendar events (0.37.0).

Data: the already cached per-child ``holidays`` payload (``{"holiday": [...],
"vacation": [...]}``, static APK shapes, NOT live-confirmed). All values are
invented. Time zone: Europe/Berlin.
"""
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

calendar_mod = sys.modules["custom_components.lkos_kita.calendar"]
holidays_mod = sys.modules["custom_components.lkos_kita.holidays"]
coordinator_mod = sys.modules["custom_components.lkos_kita.coordinator"]
dt_mod = sys.modules["homeassistant.util.dt"]

BERLIN = ZoneInfo("Europe/Berlin")


@pytest.fixture(autouse=True)
def _berlin(monkeypatch):
    monkeypatch.setattr(dt_mod, "DEFAULT_TIME_ZONE", BERLIN)


def _hp(name="Weihnachtsferien", start="2026-12-23T00:00:00", end="2027-01-03T00:00:00"):
    return {"Id": 1, "Name": name, "HolidayStart": start, "HolidayEnd": end}


def _vp(name="Sommer", days=("2027-07-01T00:00:00", "2027-07-03T00:00:00", "2027-07-02T00:00:00")):
    return {
        "VacationPeriodId": 7,
        "VacationPeriodName": name,
        "Days": [{"DayId": i, "InstitutionId": 1, "date": d} for i, d in enumerate(days)],
    }


def _wrap(*periods):
    return [{"ChildId": 5, "VacationPeriods": list(periods)}]


# --- pure: holiday_periods ---------------------------------------------------


def test_holiday_periods_dates_and_kind():
    out = holidays_mod.holiday_periods([_hp()], _wrap(_vp()))
    assert out == [
        {"kind": "holiday", "title": "Weihnachtsferien",
         "start": date(2026, 12, 23), "end": date(2027, 1, 3)},
        {"kind": "vacation", "title": "Sommer",
         "start": date(2027, 7, 1), "end": date(2027, 7, 3)},
    ]


def test_holiday_periods_utc_string_converted_to_local_date():
    out = holidays_mod.holiday_periods(
        [_hp(start="2026-12-22T23:00:00Z", end="2026-12-23T23:00:00Z")], None
    )
    assert out[0]["start"] == date(2026, 12, 23)
    assert out[0]["end"] == date(2026, 12, 24)


@pytest.mark.parametrize("raw", [None, "x", {}, [None, 5, {}], [{"HolidayStart": "bad"}]])
def test_holiday_periods_garbage_is_empty(raw):
    assert holidays_mod.holiday_periods(raw, raw) == []


def test_holiday_periods_missing_end_uses_start_and_reversed_is_skipped():
    out = holidays_mod.holiday_periods(
        [_hp(end=None), _hp(name="Falsch", start="2026-12-30T00:00:00", end="2026-12-01T00:00:00")],
        None,
    )
    assert [(p["title"], p["start"], p["end"]) for p in out] == [
        ("Weihnachtsferien", date(2026, 12, 23), date(2026, 12, 23))
    ]


# --- pure: periods_to_events ------------------------------------------------


def _window(a, b):
    return (
        datetime.combine(a, datetime.min.time(), tzinfo=BERLIN),
        datetime.combine(b, datetime.min.time(), tzinfo=BERLIN),
    )


def test_events_are_all_day_with_exclusive_end_and_german_titles():
    periods = holidays_mod.holiday_periods([_hp()], _wrap(_vp()))
    start, end = _window(date(2026, 12, 1), date(2027, 12, 1))
    events = calendar_mod.holiday_events(periods, start, end, [])
    by_summary = {e.summary: e for e in events}
    f = by_summary["Ferien: Weihnachtsferien"]
    assert f.start == date(2026, 12, 23)
    assert f.end == date(2027, 1, 4)
    u = by_summary["Urlaub: Sommer"]
    assert u.start == date(2027, 7, 1) and u.end == date(2027, 7, 4)


def test_events_outside_window_are_dropped():
    periods = holidays_mod.holiday_periods([_hp()], None)
    start, end = _window(date(2027, 1, 4), date(2027, 2, 1))  # day after last ferien day
    assert calendar_mod.holiday_events(periods, start, end, []) == []
    start, end = _window(date(2026, 12, 1), date(2026, 12, 23))  # end exclusive
    assert calendar_mod.holiday_events(periods, start, end, []) == []
    start, end = _window(date(2027, 1, 3), date(2027, 1, 4))  # last day included
    assert len(calendar_mod.holiday_events(periods, start, end, [])) == 1


def test_untitled_period_gets_plain_prefix():
    periods = holidays_mod.holiday_periods([_hp(name=None)], None)
    start, end = _window(date(2026, 12, 1), date(2027, 2, 1))
    assert calendar_mod.holiday_events(periods, start, end, [])[0].summary == "Ferien"


def test_duplicate_of_existing_event_is_skipped():
    periods = holidays_mod.holiday_periods([_hp()], None)
    start, end = _window(date(2026, 12, 1), date(2027, 2, 1))
    existing = calendar_mod.item_to_calendar_event(
        {
            "Id": "x", "ItemType": "InstitutionHoliday", "Title": "Weihnachtsferien",
            "StartDate": "2026-12-23T00:00:00", "EndDate": "2027-01-04T00:00:00",
        }
    )
    assert existing is not None
    assert calendar_mod.holiday_events(periods, start, end, [existing]) == []


def test_different_title_same_dates_is_not_a_duplicate():
    periods = holidays_mod.holiday_periods([_hp()], None)
    start, end = _window(date(2026, 12, 1), date(2027, 2, 1))
    existing = calendar_mod.item_to_calendar_event(
        {
            "Id": "x", "ItemType": "InstitutionHoliday",
            "StartDate": "2026-12-23T00:00:00", "EndDate": "2027-01-04T00:00:00",
        }
    )
    assert len(calendar_mod.holiday_events(periods, start, end, [existing])) == 1


def test_duplicates_among_periods_collapse():
    periods = holidays_mod.holiday_periods([_hp(), _hp()], None)
    start, end = _window(date(2026, 12, 1), date(2027, 2, 1))
    assert len(calendar_mod.holiday_events(periods, start, end, [])) == 1


# --- entity ------------------------------------------------------------------


class _Hass:
    class _Entries:
        def async_update_entry(self, entry, data):
            entry.data = data

    def __init__(self):
        self.config_entries = self._Entries()


class _Client:
    def __init__(self, items):
        self._items = items
        self.session_token = "tok"

    async def get_calendar_items(self, s, e):
        return self._items


def _coordinator(items, data):
    c = coordinator_mod.LkosKitaCoordinator.__new__(coordinator_mod.LkosKitaCoordinator)
    c.hass = _Hass()
    c.config_entry = type("E", (), {"data": {}})()
    c.client = _Client(items)
    c.data = data
    c._children = [{"id": 99, "institution_id": None, "name": "Max"}]
    return c


def _entity(items, data, child=None):
    return calendar_mod.LkosKitaCalendar(
        _coordinator(items, data), "u", "entryA", child=child, legacy_child_name="Max"
    )


PAYLOAD = {"holiday": [_hp()], "vacation": _wrap(_vp())}
RANGE = (datetime(2026, 12, 1, tzinfo=BERLIN), datetime(2027, 8, 1, tzinfo=BERLIN))


@pytest.mark.asyncio
async def test_entity_adds_holiday_events_sorted_with_appointments():
    items = [
        {"Id": "a", "ItemType": "Activity", "Title": "Waldtag",
         "StartDate": "2026-12-10T09:00:00", "EndDate": "2026-12-10T12:00:00"}
    ]
    e = _entity(items, {"holidays": PAYLOAD})
    events = await e.async_get_events(None, *RANGE)
    assert [ev.summary for ev in events] == [
        "Waldtag", "Ferien: Weihnachtsferien", "Urlaub: Sommer"
    ]


@pytest.mark.asyncio
async def test_entity_additional_child_reads_nested_payload():
    child = {"id": 100, "institution_id": None, "name": "Mia"}
    data = {"children": {"100": {"holidays": PAYLOAD}}}
    events = await _entity([], data, child=child).async_get_events(None, *RANGE)
    assert len(events) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("data", [None, {}, {"holidays": None}, {"holidays": "x"}, {"holidays": {"holiday": 5}}])
async def test_entity_without_holiday_data_still_works(data):
    e = _entity([], data)
    assert await e.async_get_events(None, *RANGE) == []


@pytest.mark.asyncio
async def test_entity_next_event_handles_all_day_events(monkeypatch):
    now = datetime(2026, 12, 20, 12, 0, tzinfo=BERLIN)
    monkeypatch.setattr(dt_mod, "now", lambda: now)
    e = _entity([], {"holidays": PAYLOAD})
    e.hass = e.coordinator.hass
    await e.async_update()
    assert e.event.summary == "Ferien: Weihnachtsferien"
