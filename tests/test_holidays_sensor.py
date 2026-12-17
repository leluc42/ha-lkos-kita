"""Tests for the Urlaubszeiten/Ferien sensor (holidayperiods + vacationperiods).

Endpoints per APK analysis (static, NOT live-confirmed):
GET /users/{childId}/holidayperiods -> HolidayPeriod[]
GET /users/{childId}/vacationperiods -> VacationPeriodWrapper[]
"""
import json
import sys
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

import aiohttp
import pytest
from aioresponses import aioresponses

from custom_components.lkos_kita.api import LkosKitaApiClient, LkosKitaApiError
from custom_components.lkos_kita.const import BASE_URL

sensor = sys.modules["custom_components.lkos_kita.sensor"]
holidays = sys.modules["custom_components.lkos_kita.holidays"]
coordinator_mod = sys.modules["custom_components.lkos_kita.coordinator"]
dt_util = sys.modules["homeassistant.util.dt"]

TODAY = date(2026, 12, 17)


@pytest.fixture(autouse=True)
def berlin_tz(monkeypatch):
    monkeypatch.setattr(dt_util, "DEFAULT_TIME_ZONE", ZoneInfo("Europe/Berlin"))


def _hp(name="Weihnachtsferien", start="2026-12-23T00:00:00", end="2027-01-03T00:00:00", **extra):
    d = {"Id": 1, "Name": name, "HolidayStart": start, "HolidayEnd": end, "IsComplete": False}
    d.update(extra)
    return d


def _vp(name="Sommer", days=("2027-07-01T00:00:00", "2027-07-15T00:00:00")):
    return {
        "VacationPeriodId": 7,
        "VacationPeriodName": name,
        "Days": [{"DayId": i, "InstitutionId": 1, "date": d} for i, d in enumerate(days)],
    }


def _wrap(*periods):
    return [{"ChildId": 5, "VacationPeriods": list(periods)}]


# --- API ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_api_urls():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "u", "p", session_token="tok")
        with aioresponses() as m:
            m.get(f"{BASE_URL}/users/5/holidayperiods", status=200, payload=[_hp()])
            m.get(f"{BASE_URL}/users/5/vacationperiods", status=200, payload=_wrap(_vp()))
            assert await client.get_holiday_periods(5) == [_hp()]
            assert await client.get_vacation_periods(5) == _wrap(_vp())


# --- summarize_holidays ---------------------------------------------------


def test_normal_case_counts_and_next():
    raw = [
        _hp("Alt", "2026-10-01T00:00:00", "2026-10-10T00:00:00"),
        _hp("Winter", "2026-12-23T00:00:00", "2027-01-03T00:00:00"),
        _hp("Ostern", "2027-03-29T00:00:00", "2027-04-09T00:00:00"),
    ]
    s = holidays.summarize_holidays(raw, [], TODAY)
    assert s["count"] == 2
    assert s["next_title"] == "Winter"
    assert s["next_from"] == "2026-12-23T00:00:00+01:00"
    assert s["next_to"] == "2027-01-03T00:00:00+01:00"
    assert [i["title"] for i in s["items"]] == ["Winter", "Ostern"]


def test_running_period_counts_as_upcoming():
    s = holidays.summarize_holidays([_hp("Jetzt", "2026-12-10T00:00:00", "2026-12-20T00:00:00")], [], TODAY)
    assert s["count"] == 1


def test_period_ending_yesterday_is_not_upcoming():
    s = holidays.summarize_holidays([_hp("Vorbei", "2026-12-01T00:00:00", "2026-12-16T00:00:00")], [], TODAY)
    assert s["count"] == 0
    assert s["next_title"] is None


def test_vacation_periods_flattened_with_min_max_days():
    s = holidays.summarize_holidays([], _wrap(_vp("Sommer", ("2027-07-15T00:00:00", "2027-07-01T00:00:00"))), TODAY)
    assert s["count"] == 1
    assert s["items"][0]["title"] == "Sommer"
    assert s["items"][0]["kind"] == "vacation"
    assert s["items"][0]["from"].startswith("2027-07-01")
    assert s["items"][0]["to"].startswith("2027-07-15")


def test_holiday_and_vacation_merged_sorted_by_start():
    s = holidays.summarize_holidays([_hp("Winter")], _wrap(_vp("Sommer")), TODAY)
    assert [i["title"] for i in s["items"]] == ["Winter", "Sommer"]
    assert s["items"][0]["kind"] == "holiday"


def test_only_five_items_listed_but_all_counted():
    raw = [_hp(f"P{n}", f"2027-0{n}-01T00:00:00", f"2027-0{n}-05T00:00:00") for n in range(1, 8)]
    s = holidays.summarize_holidays(raw, None, TODAY)
    assert s["count"] == 7
    assert len(s["items"]) == 5
    assert s["items"][0]["title"] == "P1"


def test_empty_lists_are_zero_not_unknown():
    s = holidays.summarize_holidays([], [], TODAY)
    assert s["count"] == 0
    assert s["items"] == []


@pytest.mark.parametrize("raw", [None, {}, "oops", 5])
def test_both_failed_is_none(raw):
    assert holidays.summarize_holidays(raw, raw, TODAY) is None


def test_one_source_failed_other_still_used():
    s = holidays.summarize_holidays(None, _wrap(_vp()), TODAY)
    assert s["count"] == 1


def test_missing_fields_do_not_crash():
    s = holidays.summarize_holidays([{}, None, "x", {"Name": "Ohne Datum"}], [{}, {"VacationPeriods": [{}]}], TODAY)
    assert s["count"] == 0


def test_end_missing_uses_start_for_upcoming():
    s = holidays.summarize_holidays([{"Name": "Tag", "HolidayStart": "2026-12-30T00:00:00"}], [], TODAY)
    assert s["count"] == 1
    assert s["next_to"] is None


def test_naive_dates_are_localized_summer():
    s = holidays.summarize_holidays([_hp("Sommer", "2027-07-01T00:00:00", "2027-07-31T00:00:00")], [], TODAY)
    assert s["next_from"].endswith("+02:00")


def test_title_is_shortened():
    s = holidays.summarize_holidays([_hp("x" * 500)], [], TODAY)
    assert len(s["items"][0]["title"]) <= 100


# --- Coordinator (fail-open + hourly cache) ----------------------------------


class _Client:
    def __init__(self, holiday=None, vacation=None, exc=None):
        self.holiday, self.vacation, self.exc, self.calls = holiday, vacation, exc, []

    async def get_holiday_periods(self, child_id):
        self.calls.append(("h", child_id))
        if self.exc:
            raise self.exc
        return self.holiday

    async def get_vacation_periods(self, child_id):
        self.calls.append(("v", child_id))
        if self.exc:
            raise self.exc
        return self.vacation


def _coord(client):
    c = coordinator_mod.LkosKitaCoordinator.__new__(coordinator_mod.LkosKitaCoordinator)
    c.client = client
    c._slow_cache = {}
    return c


@pytest.mark.asyncio
async def test_coordinator_returns_both_and_caches():
    client = _Client([_hp()], _wrap(_vp()))
    c = _coord(client)
    first = await c._fetch_holidays(5)
    second = await c._fetch_holidays(5)
    assert first == second == {"holiday": [_hp()], "vacation": _wrap(_vp())}
    assert client.calls == [("h", 5), ("v", 5)]


@pytest.mark.asyncio
@pytest.mark.parametrize("exc", [LkosKitaApiError("403"), coordinator_mod.LkosKitaAuthError("401"), ValueError("x")])
async def test_coordinator_fail_open(exc):
    c = _coord(_Client(exc=exc))
    assert await c._fetch_holidays(5) == {"holiday": None, "vacation": None}


@pytest.mark.asyncio
async def test_coordinator_client_without_method_is_fail_open():
    class Bare:
        pass

    assert await _coord(Bare())._fetch_holidays(5) == {"holiday": None, "vacation": None}


# --- Sensor -------------------------------------------------------------------


class _FakeCoordinator:
    def __init__(self, data):
        self.data = data
        self.last_update_success = True


def _sensor(payload, child=None):
    if child is None:
        data = {"holidays": payload}
    else:
        data = {"children": {str(child["id"]): {"holidays": payload}}}
    return sensor.LkosKitaHolidaysSensor(
        _FakeCoordinator(data), sensor.HOLIDAYS_DESCRIPTION, "u@example.com", "entryA", child=child
    )


def test_sensor_registration_and_ids():
    assert sensor.HOLIDAYS_DESCRIPTION.translation_key == "holidays"
    assert (sensor.LkosKitaHolidaysSensor, sensor.HOLIDAYS_DESCRIPTION) in sensor._EXTRA_PER_CHILD_ENTITIES
    assert _sensor(None)._attr_unique_id == "entryA_holidays"


def test_sensor_state_and_attributes(monkeypatch):
    monkeypatch.setattr(holidays, "local_today", lambda: TODAY)
    s = _sensor({"holiday": [_hp()], "vacation": _wrap(_vp())})
    assert s.native_value == 2
    attrs = s.extra_state_attributes
    assert attrs["next_title"] == "Weihnachtsferien"
    assert len(attrs["items"]) == 2
    assert "count" not in attrs


@pytest.mark.parametrize("payload", [None, {"holiday": None, "vacation": None}, "x", {}])
def test_sensor_failure_is_unknown(payload):
    s = _sensor(payload)
    assert s.native_value is None
    assert s.extra_state_attributes == {}


def test_sensor_missing_data():
    s = sensor.LkosKitaHolidaysSensor(_FakeCoordinator(None), sensor.HOLIDAYS_DESCRIPTION, "u", "entryA")
    assert s.native_value is None


def test_sensor_additional_child_nested(monkeypatch):
    monkeypatch.setattr(holidays, "local_today", lambda: TODAY)
    child = {"id": 100, "institution_id": None, "name": "Mia"}
    assert _sensor({"holiday": [_hp()], "vacation": []}, child=child).native_value == 1


def test_translation_files_have_holidays_name():
    for p in ("strings.json", "translations/de.json", "translations/en.json"):
        f = Path(sensor.__file__).parent / p
        assert json.loads(f.read_text(encoding="utf-8"))["entity"]["sensor"]["holidays"]["name"]
