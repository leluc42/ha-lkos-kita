"""Abwesenheits-Kalender-Events sind ganztägig (date statt datetime). Alle Daten erfunden."""
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

calendar_mod = sys.modules["custom_components.lkos_kita.calendar"]
dt_util = sys.modules["homeassistant.util.dt"]


@pytest.fixture(autouse=True)
def berlin_tz(monkeypatch):
    monkeypatch.setattr(dt_util, "DEFAULT_TIME_ZONE", ZoneInfo("Europe/Berlin"))


def _item(start, end, type_="Illness", id_="900"):
    return {"Id": id_, "ItemType": "Absence", "AbsenceType": type_, "StartDate": start, "EndDate": end}


def test_single_day_end_2359_is_allday_exclusive_end():
    ev = calendar_mod.item_to_calendar_event(_item("2026-12-14T00:00:00", "2026-12-14T23:59:59"))
    assert type(ev.start) is date and type(ev.end) is date
    assert ev.start == date(2026, 12, 14)
    assert ev.end == date(2026, 12, 15)


def test_end_at_next_midnight_is_exclusive():
    ev = calendar_mod.item_to_calendar_event(_item("2026-12-16T00:00:00", "2026-12-17T00:00:00"))
    assert (ev.start, ev.end) == (date(2026, 12, 16), date(2026, 12, 17))


def test_multi_day_range():
    ev = calendar_mod.item_to_calendar_event(_item("2026-12-16T00:00:00", "2026-12-18T23:59:59"))
    assert (ev.start, ev.end) == (date(2026, 12, 16), date(2026, 12, 19))


def test_missing_end_is_single_day():
    ev = calendar_mod.item_to_calendar_event({**_item("2026-12-16T00:00:00", None)})
    assert (ev.start, ev.end) == (date(2026, 12, 16), date(2026, 12, 17))


def test_utc_offset_start_uses_berlin_local_day():
    # 23:00 UTC am 15.12. = 00:00 Berlin am 16.12.
    ev = calendar_mod.item_to_calendar_event(_item("2026-12-15T23:00:00+00:00", "2026-12-16T22:59:59+00:00"))
    assert (ev.start, ev.end) == (date(2026, 12, 16), date(2026, 12, 17))


def test_uid_and_title_unchanged():
    ev = calendar_mod.item_to_calendar_event(_item("2026-12-14T00:00:00", "2026-12-14T23:59:59", "DayOff", "777"))
    assert ev.uid == "777"
    assert ev.summary == "Abwesend: Frei"


def test_other_item_types_stay_timed():
    item = {"Id": 1, "ItemType": "Activity", "Title": "Ausflug",
            "StartDate": "2026-12-14T09:00:00", "EndDate": "2026-12-14T11:00:00"}
    ev = calendar_mod.item_to_calendar_event(item)
    assert isinstance(ev.start, datetime)


def test_allday_event_sorts_and_next_event_helpers():
    ev = calendar_mod.item_to_calendar_event(_item("2026-12-14T00:00:00", "2026-12-14T23:59:59"))
    assert calendar_mod._as_datetime(ev.start) == datetime(2026, 12, 14, tzinfo=ZoneInfo("Europe/Berlin"))
