"""Ferien-Fallback (0.39.0): InstitutionHoliday-Kalender-Items + Attendance_Vacation-Tage.

Erfundene Fixtures; Formen nach Live-Befund (holidayperiods/vacationperiods leer).
"""
import sys
from datetime import date
from zoneinfo import ZoneInfo

import pytest

sensor = sys.modules["custom_components.lkos_kita.sensor"]
holidays = sys.modules["custom_components.lkos_kita.holidays"]
coordinator_mod = sys.modules["custom_components.lkos_kita.coordinator"]
dt_util = sys.modules["homeassistant.util.dt"]

TODAY = date(2026, 12, 21)


@pytest.fixture(autouse=True)
def berlin_tz(monkeypatch):
    monkeypatch.setattr(dt_util, "DEFAULT_TIME_ZONE", ZoneInfo("Europe/Berlin"))


def _day(d, key="Attendance_Vacation"):
    return {"Date": f"{d}T00:00:00", "Type": "Vacation", "LokaliseKey": key, "Replacements": [], "ActionType": None, "Media": None}


def _weeks(*days):
    return [{"WeekNumber": 52, "AttendanceDays": list(days)}]


def _item(title="Winterferien", start=None, end=None, item_type="InstitutionHoliday"):
    return {"ItemType": item_type, "AdditionalInformation": title, "StartDate": start, "EndDate": end, "Recipients": []}


# --- vacation days from attendanceWeeks -------------------------------------


def test_vacation_days_only_vacation_key():
    weeks = _weeks(_day("2026-12-28"), _day("2026-12-29", key="Attendance_Present"), _day("2026-12-30"))
    assert holidays.vacation_days_from_attendance(weeks) == [date(2026, 12, 28), date(2026, 12, 30)]


def test_vacation_days_robust_against_garbage():
    assert holidays.vacation_days_from_attendance(None) == []
    assert holidays.vacation_days_from_attendance([{"AttendanceDays": [None, {"Date": "x", "LokaliseKey": "Attendance_Vacation"}]}]) == []


def test_vacation_days_deduped_and_sorted():
    weeks = _weeks(_day("2026-12-30"), _day("2026-12-28"), _day("2026-12-30"))
    assert holidays.vacation_days_from_attendance(weeks) == [date(2026, 12, 28), date(2026, 12, 30)]


# --- fallback_periods ---------------------------------------------------------


def test_consecutive_vacation_days_merged_over_weekend_titled_urlaub():
    days = [date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 4), date(2027, 1, 11)]
    periods = holidays.fallback_periods([], days, TODAY)
    assert [(p["kind"], p["title"], p["start"], p["end"]) for p in periods] == [
        ("vacation", "Urlaub", date(2026, 12, 30), date(2027, 1, 4)),
        ("vacation", "Urlaub", date(2027, 1, 11), date(2027, 1, 11)),
    ]


def test_institution_holiday_with_start_end():
    items = [_item("Osterferien", "2027-03-29T00:00:00", "2027-04-09T00:00:00")]
    periods = holidays.fallback_periods(items, [], TODAY)
    assert periods == [{"kind": "holiday", "title": "Osterferien", "start": date(2027, 3, 29), "end": date(2027, 4, 9)}]


def test_institution_holiday_without_dates_uses_fetched_day():
    periods = holidays.fallback_periods([_item("Brueckentag")], [], TODAY)
    assert periods[0]["start"] == periods[0]["end"] == TODAY


def test_institution_holiday_end_none_is_same_day_and_utc_converted_to_berlin():
    periods = holidays.fallback_periods([_item("Tag", "2026-12-23T23:30:00Z")], [], TODAY)
    assert periods[0]["start"] == periods[0]["end"] == date(2026, 12, 24)


def test_other_item_types_ignored_and_duplicates_removed():
    items = [_item("A"), _item("A"), _item("B", item_type="Diary")]
    assert [p["title"] for p in holidays.fallback_periods(items, [], TODAY)] == ["A"]


def test_vacation_days_covered_by_holiday_are_not_duplicated():
    items = [_item("Winterferien", "2026-12-28T00:00:00", "2027-01-01T00:00:00")]
    days = [date(2026, 12, 29), date(2026, 12, 30)]
    periods = holidays.fallback_periods(items, days, TODAY)
    assert [p["title"] for p in periods] == ["Winterferien"]


def test_garbage_inputs_never_raise():
    assert holidays.fallback_periods(None, None, TODAY) == []
    assert holidays.fallback_periods([None, "x", {"ItemType": "InstitutionHoliday"}], [None], TODAY)[0]["title"] is None


# --- summarize_holidays with fallback ------------------------------------------


def _fb():
    return [{"kind": "vacation", "title": "Urlaub", "start": date(2026, 12, 30), "end": date(2027, 1, 4)}]


def test_fallback_used_when_api_lists_empty():
    s = holidays.summarize_holidays([], [], TODAY, fallback=_fb())
    assert s["count"] == 1
    assert s["next_title"] == "Urlaub"
    assert s["next_from"] == "2026-12-30T00:00:00+01:00"
    assert s["next_to"] == "2027-01-04T00:00:00+01:00"


def test_fallback_used_when_api_failed():
    assert holidays.summarize_holidays(None, None, TODAY, fallback=_fb())["count"] == 1


def test_api_periods_win_over_fallback():
    raw = [{"Name": "Offiziell", "HolidayStart": "2027-02-01T00:00:00", "HolidayEnd": "2027-02-05T00:00:00"}]
    s = holidays.summarize_holidays(raw, [], TODAY, fallback=_fb())
    assert [i["title"] for i in s["items"]] == ["Offiziell"]


def test_past_fallback_not_counted_and_no_fallback_unchanged():
    past = [{"kind": "holiday", "title": "Alt", "start": date(2026, 1, 1), "end": date(2026, 1, 5)}]
    assert holidays.summarize_holidays([], [], TODAY, fallback=past)["count"] == 0
    assert holidays.summarize_holidays([], [], TODAY)["count"] == 0
    assert holidays.summarize_holidays(None, None, TODAY, fallback=[]) is None


# --- coordinator reuses already fetched data ------------------------------------


class _Client:
    def __init__(self, weeks):
        self.weeks, self.calls = weeks, 0

    async def get_attendance_weeks(self, child_id, institution_id):
        self.calls += 1
        return self.weeks

    @staticmethod
    def find_attendance_day(weeks, today):
        return None


@pytest.mark.asyncio
async def test_coordinator_single_attendance_call_gives_detail_and_vacation_days():
    c = coordinator_mod.LkosKitaCoordinator.__new__(coordinator_mod.LkosKitaCoordinator)
    c.client = _Client(_weeks(_day("2026-12-28")))
    detail, weeks = await c._fetch_attendance("5", 9, "2026-12-21")
    assert detail is None and weeks == _weeks(_day("2026-12-28"))
    assert c.client.calls == 1
    assert await c._fetch_attendance("5", None, "2026-12-21") == (None, None)


# --- sensor ---------------------------------------------------------------------


class _FakeCoordinator:
    def __init__(self, data):
        self.data = data
        self.last_update_success = True


def test_sensor_uses_fallback_when_periods_empty():
    data = {"holidays": {"holiday": [], "vacation": []}, "holiday_fallback": _fb()}
    s = sensor.LkosKitaHolidaysSensor(_FakeCoordinator(data), sensor.HOLIDAYS_DESCRIPTION, "u@example.com", "entryA")
    assert s.native_value == 1
    assert s.extra_state_attributes["next_title"] == "Urlaub"


def test_sensor_fallback_also_when_holidays_payload_missing():
    data = {"holidays": None, "holiday_fallback": _fb()}
    s = sensor.LkosKitaHolidaysSensor(_FakeCoordinator(data), sensor.HOLIDAYS_DESCRIPTION, "u@example.com", "entryA")
    assert s.native_value == 1


def test_sensor_unchanged_without_fallback():
    s = sensor.LkosKitaHolidaysSensor(_FakeCoordinator({"holidays": {"holiday": [], "vacation": []}}), sensor.HOLIDAYS_DESCRIPTION, "u@example.com", "entryA")
    assert s.native_value == 0
