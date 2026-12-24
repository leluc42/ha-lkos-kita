"""0.48.0: Betreuungsplan (GET /users/{childId}/schedule), nur lesend.

Endpunkt laut docs/recon/lkos-kita-pickup-recon.md:13 (VolleyFeedHandles.getSchedule,
statisch, NICHT live bestaetigt), Modell Schedule -> RecurringAttendance -> Weeks[]
-> Days[] (ScheduleDays: DayOfWeek, Arrives, Departs, ...). Erfundene Daten.
"""
import json
import logging
import sys
from datetime import date
from pathlib import Path

import aiohttp
import pytest
from aioresponses import aioresponses

from custom_components.lkos_kita.api import (
    LkosKitaApiClient,
    LkosKitaApiError,
    LkosKitaForbiddenError,
    _redact,
)
from custom_components.lkos_kita.const import BASE_URL, ENTITY_GROUPS

careschedule = sys.modules["custom_components.lkos_kita.careschedule"]
coordinator_mod = sys.modules["custom_components.lkos_kita.coordinator"]
sensor = sys.modules["custom_components.lkos_kita.sensor"]

SECRET = "GEHEIMNAME"
THURSDAY = date(2026, 12, 17)
SATURDAY = date(2026, 12, 19)


def _day(dow, arrives, departs, **extra):
    return {
        "DayOfWeek": dow,
        "Arrives": arrives,
        "Departs": departs,
        "Type": "Pickup",
        "ProxyId": 4711,
        "Alternate": SECRET,
        "Comment": SECRET,
        **extra,
    }


RAW = {
    "Id": 1,
    "UserId": 99,
    "PickupPersonList": [{"Id": 4711, "Name": SECRET}],
    "RecurringAttendance": {
        "Id": 5,
        "FromDate": "2026-01-05T00:00:00",
        "Weeks": [
            {
                "Id": 7,
                "Title": SECRET,
                "SortOrder": 0,
                "Days": [
                    _day("Thursday", "08:00:00", "15:30:00"),
                    _day("Monday", "07:45", "16:00"),
                    _day("Friday", None, None),
                ],
            }
        ],
    },
}


# --- reine Logik ------------------------------------------------------------


def test_today_and_week_sorted_german():
    s = careschedule.summarize_care_schedule(RAW, THURSDAY)
    assert s["today"] == "08:00-15:30"
    assert s["week"] == [
        {"wochentag": "Montag", "beginn": "07:45", "ende": "16:00"},
        {"wochentag": "Donnerstag", "beginn": "08:00", "ende": "15:30"},
        {"wochentag": "Freitag", "beginn": None, "ende": None},
    ]


def test_day_without_entry_is_keine():
    assert careschedule.summarize_care_schedule(RAW, SATURDAY)["today"] == "keine"


def test_case_insensitive_and_german_weekdays():
    raw = {"recurringattendance": {"weeks": [{"days": [{"dayofweek": "donnerstag", "arrives": "1900-01-01T07:30:00", "departs": "1900-01-01T14:00:00"}]}]}}
    s = careschedule.summarize_care_schedule(raw, THURSDAY)
    assert s["today"] == "07:30-14:00"
    assert s["week"][0]["wochentag"] == "Donnerstag"


def test_weekday_only_format_shows_weekday():
    raw = {"RecurringAttendance": {"Weeks": [{"Days": [{"DayOfWeek": "Thursday"}]}]}}
    s = careschedule.summarize_care_schedule(raw, THURSDAY)
    assert s["today"] == "Donnerstag"
    assert s["week"] == [{"wochentag": "Donnerstag", "beginn": None, "ende": None}]


def test_one_time_only():
    raw = {"RecurringAttendance": {"Weeks": [{"Days": [{"DayOfWeek": "Thursday", "Arrives": "08:00"}]}]}}
    assert careschedule.summarize_care_schedule(raw, THURSDAY)["today"] == "ab 08:00"


def test_missing_fields_tolerated():
    raw = {"RecurringAttendance": {"Weeks": [{"Days": [{}, "kaputt", {"DayOfWeek": 3}, {"DayOfWeek": "Thursday", "Arrives": "früh"}]}]}}
    s = careschedule.summarize_care_schedule(raw, THURSDAY)
    assert s["today"] == "Donnerstag"
    assert [e["wochentag"] for e in s["week"]] == ["Donnerstag"]


@pytest.mark.parametrize("raw", [{}, {"RecurringAttendance": None}, {"RecurringAttendance": {"Weeks": []}}])
def test_no_plan_is_keine(raw):
    s = careschedule.summarize_care_schedule(raw, THURSDAY)
    assert s == {"today": "keine", "week": []}


@pytest.mark.parametrize("raw", [None, [], "x", 5])
def test_unusable_is_none(raw):
    assert careschedule.summarize_care_schedule(raw, THURSDAY) is None


def test_rotation_by_from_date():
    weeks = [
        {"SortOrder": 1, "Days": [{"DayOfWeek": "Thursday", "Arrives": "09:00", "Departs": "12:00"}]},
        {"SortOrder": 0, "Days": [{"DayOfWeek": "Thursday", "Arrives": "08:00", "Departs": "15:00"}]},
    ]
    raw = {"RecurringAttendance": {"FromDate": "2026-12-07T00:00:00", "Weeks": weeks}}
    # 2026-12-07 Mo = Woche 0 (SortOrder 0), 2026-12-14 = Woche 1, 2026-12-21 = Woche 0
    assert careschedule.summarize_care_schedule(raw, date(2026, 12, 10))["today"] == "08:00-15:00"
    assert careschedule.summarize_care_schedule(raw, THURSDAY)["today"] == "09:00-12:00"
    assert careschedule.summarize_care_schedule(raw, date(2026, 12, 24))["today"] == "08:00-15:00"
    assert careschedule.summarize_care_schedule(raw, THURSDAY)["rotation_weeks"] == 2


def test_summary_never_contains_personal_fields():
    text = repr(careschedule.summarize_care_schedule(RAW, THURSDAY))
    assert SECRET not in text and "4711" not in text


def test_structure_has_no_values():
    info = careschedule.describe_care_schedule_structure(RAW)
    text = repr(info)
    assert SECRET not in text and "Thursday" not in text and "08:00" not in text
    assert info["type"] == "dict"
    assert "RecurringAttendance" in info["keys"]
    assert info["weeks"] == 1 and info["days"] == 3
    assert "DayOfWeek" in info["day_keys"]
    assert careschedule.describe_care_schedule_structure(None) == {"type": "NoneType"}


def test_redaction_hides_alternate_and_names():
    text = repr(_redact(RAW))
    assert SECRET not in text
    assert "RecurringAttendance" in text


# --- API --------------------------------------------------------------------


def _client():
    return LkosKitaApiClient(None, "u", "p", session_token="tok")


@pytest.mark.asyncio
async def test_api_get_only():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "u", "p", session_token="tok")
        with aioresponses() as m:
            m.get(f"{BASE_URL}/users/99/schedule", payload=RAW)
            assert await client.get_care_schedule(99) == RAW
            assert [k[0] for k in m.requests] == ["GET"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc,expected",
    [
        (LkosKitaForbiddenError("x", status_code=403), "403"),
        (LkosKitaApiError("x", status_code=404), "404"),
        (TimeoutError(), "TimeoutError"),
    ],
)
async def test_api_fail_open(monkeypatch, caplog, exc, expected):
    client = _client()

    async def boom(*a, **k):
        raise exc

    monkeypatch.setattr(client, "_request", boom)
    with caplog.at_level(logging.DEBUG):
        assert await client.get_care_schedule(99) is None
    assert f"CareSchedule fetch failed ({expected})" in caplog.text


# --- Coordinator ------------------------------------------------------------


class _Client:
    def __init__(self, results):
        self.results = list(results)
        self.calls = []

    async def get_care_schedule(self, child_id):
        self.calls.append(child_id)
        return self.results[min(len(self.calls) - 1, len(self.results) - 1)]


def _coord(client):
    c = coordinator_mod.LkosKitaCoordinator.__new__(coordinator_mod.LkosKitaCoordinator)
    c.client = client
    c._slow_cache = {}
    return c


@pytest.fixture
def clock(monkeypatch):
    now = {"t": 1000.0}
    monkeypatch.setattr(coordinator_mod.time, "monotonic", lambda: now["t"])
    return now


@pytest.mark.asyncio
async def test_coordinator_cache_6h_and_structure_once(clock, caplog):
    client = _Client([RAW])
    c = _coord(client)
    with caplog.at_level(logging.DEBUG):
        assert await c._fetch_care_schedule(99) == RAW
        clock["t"] += 6 * 3600 - 1
        await c._fetch_care_schedule(99)
        assert client.calls == [99]
        clock["t"] += 2
        await c._fetch_care_schedule(99)
    assert client.calls == [99, 99]
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("CareSchedule structure:")]
    assert len(lines) == 1  # nur beim ersten erfolgreichen Abruf
    assert SECRET not in caplog.text


@pytest.mark.asyncio
async def test_coordinator_backoff_and_keeps_last_good(clock):
    client = _Client([RAW, None])
    c = _coord(client)
    await c._fetch_care_schedule(99)
    clock["t"] += 6 * 3600 + 1
    assert await c._fetch_care_schedule(99) == RAW  # Fehler -> alter Wert
    assert len(client.calls) == 2
    clock["t"] += 599
    await c._fetch_care_schedule(99)
    assert len(client.calls) == 2
    clock["t"] += 2
    await c._fetch_care_schedule(99)
    assert len(client.calls) == 3


@pytest.mark.asyncio
async def test_coordinator_per_child(clock):
    client = _Client([RAW])
    c = _coord(client)
    await c._fetch_care_schedule(99)
    await c._fetch_care_schedule(100)
    await c._fetch_care_schedule(99)
    assert client.calls == [99, 100]


@pytest.mark.asyncio
async def test_coordinator_exception_swallowed(clock):
    class Bare:
        async def get_care_schedule(self, child_id):
            raise RuntimeError("x")

    assert await _coord(Bare())._fetch_care_schedule(99) is None
    assert await _coord(object())._fetch_care_schedule(99) is None


# --- Sensor -----------------------------------------------------------------


class _FakeCoordinator:
    def __init__(self, data):
        self.data = data
        self.last_update_success = True


def _sensor(raw, child=None):
    data = {"care_schedule": raw} if child is None else {"children": {str(child["id"]): {"care_schedule": raw}}}
    return sensor.LkosKitaCareScheduleSensor(
        _FakeCoordinator(data), sensor.CARE_SCHEDULE_DESCRIPTION, "u@example.com", "entryA", child=child
    )


def test_sensor_registration_group_and_ids():
    d = sensor.CARE_SCHEDULE_DESCRIPTION
    assert d.key == "care_schedule" and d.translation_key == "care_schedule" and d.name == "Betreuungsplan"
    assert ENTITY_GROUPS["care_schedule"] == "kita"
    assert (sensor.LkosKitaCareScheduleSensor, d) in sensor._EXTRA_PER_CHILD_ENTITIES
    assert _sensor(None)._attr_unique_id == "entryA_care_schedule"


def test_sensor_state_and_week(monkeypatch):
    monkeypatch.setattr(careschedule, "local_today", lambda: THURSDAY)
    s = _sensor(RAW)
    assert s.native_value == "08:00-15:30"
    assert s.extra_state_attributes["week"][0] == {"wochentag": "Montag", "beginn": "07:45", "ende": "16:00"}
    assert SECRET not in repr(s.extra_state_attributes)


def test_sensor_unknown_on_failure():
    s = _sensor(None)
    assert s.native_value is None and s.extra_state_attributes == {}


def test_sensor_multichild(monkeypatch):
    monkeypatch.setattr(careschedule, "local_today", lambda: SATURDAY)
    child = {"id": 100, "institution_id": 3, "name": "Mia"}
    s = _sensor(RAW, child=child)
    assert s.native_value == "keine"
    assert s._attr_unique_id == "entryA_100_care_schedule"


@pytest.mark.parametrize("lang,name", [("strings.json", "Betreuungsplan"), ("translations/de.json", "Betreuungsplan"), ("translations/en.json", "Care schedule")])
def test_translation(lang, name):
    f = Path(sensor.__file__).parent / lang
    assert json.loads(f.read_text(encoding="utf-8"))["entity"]["sensor"]["care_schedule"]["name"] == name
