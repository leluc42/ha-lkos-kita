"""Case-insensitive API field names (0.41.3).

Live API answers PascalCase, the app model / older fixtures use camelCase or
lowercase. Every pure reader must give identical results for PascalCase,
lowercase and mixed spelling, and stay fail-open on garbage.
Only invented data.
"""
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

common = sys.modules["custom_components.lkos_kita.common"]
bulletin = sys.modules["custom_components.lkos_kita.bulletin"]
holidays = sys.modules["custom_components.lkos_kita.holidays"]
checkin = sys.modules["custom_components.lkos_kita.checkin"]
absences = sys.modules["custom_components.lkos_kita.absences"]
openinghours = sys.modules["custom_components.lkos_kita.openinghours"]
pickups = sys.modules["custom_components.lkos_kita.pickups"]
sensor = sys.modules["custom_components.lkos_kita.sensor"]
dt_util = sys.modules["homeassistant.util.dt"]

BERLIN = ZoneInfo("Europe/Berlin")
TODAY = date(2026, 12, 9)


@pytest.fixture(autouse=True)
def berlin_tz(monkeypatch):
    monkeypatch.setattr(dt_util, "DEFAULT_TIME_ZONE", BERLIN)


def _keys(obj, fn):
    """Recursively rewrite dict keys with ``fn`` (values untouched)."""
    if isinstance(obj, dict):
        return {fn(k): _keys(v, fn) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_keys(v, fn) for v in obj]
    return obj


def lower(obj):
    return _keys(obj, str.lower)


def mixed(obj):
    """Alternate lower / upper-case first letter per key (deterministic)."""
    counter = {"n": 0}

    def fn(key):
        counter["n"] += 1
        return key.lower() if counter["n"] % 2 else key.upper()

    return _keys(obj, fn)


def variants(pascal):
    return [pascal, lower(pascal), mixed(pascal)]


# --- get_ci ---------------------------------------------------------------


def test_get_ci_exact_and_case_insensitive():
    assert common.get_ci({"Name": "a"}, "name") == "a"
    assert common.get_ci({"name": "a"}, "Name") == "a"
    assert common.get_ci({"NAME": "a"}, "name") == "a"


def test_get_ci_prefers_exact_key_over_case_variant():
    assert common.get_ci({"id": 1, "Id": 2}, "Id") == 2
    assert common.get_ci({"id": 1, "Id": 2}, "id") == 1


def test_get_ci_aliases_in_order_and_skip_none():
    assert common.get_ci({"b": 2, "a": 1}, "a", "b") == 1
    assert common.get_ci({"A": None, "b": 2}, "a", "b") == 2
    assert common.get_ci({"A": 0, "b": 2}, "a", "b") == 0  # falsy but present


def test_get_ci_default_for_missing_none_and_non_dict():
    assert common.get_ci({}, "x") is None
    assert common.get_ci({"x": None}, "x", default="d") == "d"
    for bad in (None, [], "str", 5, [("x", 1)]):
        assert common.get_ci(bad, "x", default="d") == "d"


def test_get_ci_ignores_non_string_keys():
    assert common.get_ci({1: "a", "X": "b"}, "x") == "b"


# --- pickups / mails delegate to the same helper ---------------------------


@pytest.mark.parametrize("raw", variants([{"Id": 7, "Name": "Oma"}, {"Id": 8, "Name": "Opa"}]))
def test_pickups_all_spellings(raw):
    assert pickups.summarize_pickup_persons(raw) == {
        "count": 2,
        "persons": [{"name": "Oma"}, {"name": "Opa"}],
    }
    assert pickups.pickup_person_ids(raw) == {"Oma": 7, "Opa": 8}


# --- bulletin ---------------------------------------------------------------

BULLETIN = [
    {"Type": "News", "Title": "Neu", "Teaser": "Kurz", "PublishDate": "2026-12-10T08:00:00", "IsRead": False},
    {"Type": "Diary", "Title": "Alt", "Teaser": None, "PublishDate": "2026-12-01T08:00:00", "IsRead": True},
]


@pytest.mark.parametrize("raw", variants(BULLETIN))
def test_bulletin_all_spellings_identical(raw):
    assert bulletin.summarize_bulletin(raw) == bulletin.summarize_bulletin(BULLETIN)
    result = bulletin.summarize_bulletin(raw)
    assert result["unread"] == 1
    assert result["latest_title"] == "Neu"
    assert result["items"][0]["teaser"] == "Kurz"
    assert result["items"][0]["read"] is False


def test_bulletin_missing_fields_and_garbage_fail_open():
    result = bulletin.summarize_bulletin([{"title": "x"}, None, "s", 5, {"ISREAD": "no"}])
    assert result["unread"] == 0
    assert bulletin.summarize_bulletin(None) is None
    assert bulletin.summarize_bulletin({"Title": "x"}) is None


# --- holidays ---------------------------------------------------------------

HOLIDAY_RAW = [{"Id": 1, "Name": "Brückentag", "HolidayStart": "2026-12-24T00:00:00", "HolidayEnd": "2026-12-24T00:00:00"}]
VACATION_RAW = [
    {
        "ChildId": 99,
        "VacationPeriods": [
            {
                "VacationPeriodId": 5,
                "VacationPeriodName": "Winterferien",
                "Days": [{"DayId": 1, "date": "2026-12-28T00:00:00"}, {"DayId": 2, "date": "2026-12-30T00:00:00"}],
            }
        ],
    }
]


@pytest.mark.parametrize("which", [lower, mixed])
def test_holiday_periods_variants_equal_pascal(which):
    expected = holidays.holiday_periods(HOLIDAY_RAW, VACATION_RAW)
    assert len(expected) == 2
    assert holidays.holiday_periods(which(HOLIDAY_RAW), which(VACATION_RAW)) == expected
    assert holidays.summarize_holidays(which(HOLIDAY_RAW), which(VACATION_RAW), TODAY) == holidays.summarize_holidays(
        HOLIDAY_RAW, VACATION_RAW, TODAY
    )


def test_holidays_fail_open_on_garbage():
    assert holidays.holiday_periods([None, 5, {"name": 1}], [None, {"vacationperiods": "x"}, {"VacationPeriods": [None, {"days": 3}]}]) is not None
    assert holidays.holiday_periods("x", 3) == []


ATTENDANCE = {"Weeks": [{"AttendanceDays": [
    {"Date": "2026-12-28T00:00:00", "Type": "x", "LokaliseKey": "Attendance_Vacation"},
    {"Date": "2026-12-29T00:00:00", "Type": "x", "LokaliseKey": "Attendance_Other"},
]}]}
CAL_HOLIDAY = [{"ItemType": "InstitutionHoliday", "StartDate": "2026-12-23T00:00:00", "EndDate": "2026-12-24T00:00:00", "AdditionalInformation": "Winter"}]


@pytest.mark.parametrize("which", [lower, mixed])
def test_attendance_vacation_days_variants(which):
    assert holidays.vacation_days_from_attendance(which(ATTENDANCE)) == [date(2026, 12, 28)]


@pytest.mark.parametrize("which", [lower, mixed])
def test_fallback_periods_variants_equal_pascal(which):
    expected = holidays.fallback_periods(CAL_HOLIDAY, [date(2026, 12, 28)], TODAY)
    assert expected and expected[0]["title"] == "Winter"
    assert holidays.fallback_periods(which(CAL_HOLIDAY), [date(2026, 12, 28)], TODAY) == expected


# --- checkin ----------------------------------------------------------------


def _checkin_items():
    return [
        {
            "ItemType": "CheckinStatus",
            "Status": "CheckedOut",
            "StartDate": "2026-12-09T07:45:00",
            "EndDate": "2026-12-09T14:30:00",
            "Recipients": [{"Id": 99, "Name": "Kind"}],
        },
        {
            "ItemType": "CheckinStatus",
            "Status": "CheckedOut",
            "StartDate": "2026-12-09T07:00:00",
            "EndDate": "2026-12-09T12:00:00",
            "Recipients": [{"Id": 5, "Name": "Anderes"}],
        },
    ]


@pytest.mark.parametrize("which", [lambda x: x, lower, mixed])
def test_checkin_checkout_all_spellings(which):
    items = which(_checkin_items())
    assert checkin.earliest_checkin_time(items, 99, TODAY, BERLIN) == "07:45"
    assert checkin.latest_checkout_time(items, 99, TODAY, BERLIN) == "14:30"
    assert checkin.earliest_checkin_time(items, "5", TODAY, BERLIN) == "07:00"


def test_checkin_day_wrapper_unchanged():
    wrapped = [{"Day": "2026-12-09T00:00:00", "CalendarItems": _checkin_items()}]
    assert checkin.earliest_checkin_time(wrapped, 99, TODAY, BERLIN) == "07:45"


def test_checkin_fail_open():
    bad = [{"ItemType": "CheckinStatus", "Recipients": "x"}, {"recipients": None}, None, 5,
           {"itemtype": "CheckinStatus", "startdate": 5, "recipients": [None, {"id": None}]}]
    assert checkin.earliest_checkin_time(bad, 99, TODAY, BERLIN) is None
    assert checkin.latest_checkout_time(bad, 99, TODAY, BERLIN) is None
    assert checkin.earliest_checkin_time(None, 99, TODAY, BERLIN) is None


# --- absences ---------------------------------------------------------------


def _abs_item():
    return {
        "ItemType": "Absence",
        "Id": 900,
        "AbsenceType": "Illness",
        "StartDate": "2026-12-16T00:00:00",
        "Recipients": [{"Id": 99}],
    }


def _abs_hist():
    return [{"Id": 900, "FirstAbsentDay": "2026-12-16T00:00:00", "LastAbsentDay": "2026-12-17T00:00:00",
             "Cause": "Husten", "Comment": "Arzt"}]


@pytest.mark.parametrize("which", [lambda x: x, lower, mixed])
def test_absences_all_spellings(which):
    items = [which(_abs_item())]
    assert absences.absence_types_in(items) == ["Illness"]
    merged = absences.merge_absence_details(items, {"Illness": which(_abs_hist())}, 99)
    cause = [v for k, v in merged[0].items() if k.lower() == "cause"]
    comment = [v for k, v in merged[0].items() if k.lower() == "comment"]
    assert cause == ["Husten"] and comment == ["Arzt"]


@pytest.mark.parametrize("which", [lower, mixed])
def test_absences_fallback_match_by_recipient_and_day(which):
    item = _abs_item()
    item["Id"] = 1  # id mismatch -> fallback by child + day
    merged = absences.merge_absence_details([which(item)], {"Illness": which(_abs_hist())}, 99)
    assert any(k.lower() == "cause" and v == "Husten" for k, v in merged[0].items())


def test_absences_fail_open():
    assert absences.absence_types_in(None) == []
    assert absences.absence_types_in([None, {"itemtype": "Absence", "absencetype": 5}]) == []
    assert absences.merge_absence_details("x", {}, 1) == "x"
    junk = [{"ItemType": "Absence", "AbsenceType": "Illness", "Recipients": None}]
    assert absences.merge_absence_details(junk, {"Illness": [None, 5, {"firstabsentday": None}]}, 99) == junk


# --- opening hours ----------------------------------------------------------

HOURS = {"MondayOpen": "07:00:00", "MondayClose": "16:00:00", "TuesdayOpen": None, "TuesdayClose": None}


@pytest.mark.parametrize("which", [lower, mixed])
def test_openinghours_variants_equal_pascal(which):
    raw = which(HOURS)
    monday = date(2026, 12, 7)
    assert openinghours.summarize_opening_hours(raw, monday) == openinghours.summarize_opening_hours(HOURS, monday)
    now = datetime(2026, 12, 7, 8, 0, tzinfo=BERLIN)
    assert openinghours.compute_open_now(raw, now) == openinghours.compute_open_now(HOURS, now)
    assert openinghours.summarize_opening_hours(raw, monday)["today"] == "07:00-16:00"


# --- sensor unread_mail -----------------------------------------------------


class _Coord:
    def __init__(self, data):
        self.data = data
        self.last_update_success = True


@pytest.mark.parametrize(
    "unread, expected",
    [({"Count": 4}, 4), ({"count": 4}, 4), ({"COUNT": 4}, 4), ({"Count": None, "count": 2}, 2), ({}, None), (7, 7), ("x", None), (None, None)],
)
def test_unread_mail_count_spellings(unread, expected):
    desc = next(d for d in sensor.SENSOR_DESCRIPTIONS if d.key == "unread_mail")
    s = sensor.LkosKitaSensor(_Coord({"unread_mail": unread}), desc, "user@example.com", "entryA")
    assert s.native_value == expected
