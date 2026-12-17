"""Tests for the Öffnungszeiten sensor (GET /institutions/{id}/openinghours).

Endpoint and fields per APK analysis (``InstitutionOpeningHours``:
``MondayOpen``/``MondayClose`` ... ``SundayOpen``/``SundayClose``), static,
NOT live-confirmed. Fixtures use invented times.
"""
import json
import sys
from datetime import date
from pathlib import Path

import aiohttp
import pytest
from aioresponses import aioresponses

from custom_components.lkos_kita.api import LkosKitaApiClient, LkosKitaApiError
from custom_components.lkos_kita.const import BASE_URL

sensor = sys.modules["custom_components.lkos_kita.sensor"]
openinghours = sys.modules["custom_components.lkos_kita.openinghours"]
coordinator_mod = sys.modules["custom_components.lkos_kita.coordinator"]

THURSDAY = date(2026, 12, 17)
SATURDAY = date(2026, 12, 19)

RAW = {
    "MondayOpen": "07:00", "MondayClose": "16:00",
    "TuesdayOpen": "07:00", "TuesdayClose": "16:00",
    "WednesdayOpen": "07:30:00", "WednesdayClose": "15:30:00",
    "ThursdayOpen": "07:00", "ThursdayClose": "16:30",
    "FridayOpen": "07:00", "FridayClose": "14:00",
    "SaturdayOpen": None, "SaturdayClose": None,
    "SundayOpen": "", "SundayClose": "",
}


@pytest.mark.asyncio
async def test_api_url():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "u", "p", session_token="tok")
        with aioresponses() as m:
            m.get(f"{BASE_URL}/institutions/12/openinghours", status=200, payload=RAW)
            assert await client.get_opening_hours(12) == RAW


def test_today_text_and_week():
    s = openinghours.summarize_opening_hours(RAW, THURSDAY)
    assert s["today"] == "07:00-16:30"
    assert s["week"]["Montag"] == "07:00-16:00"
    assert s["week"]["Mittwoch"] == "07:30-15:30"
    assert s["week"]["Samstag"] == "geschlossen"
    assert list(s["week"]) == [
        "Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"
    ]


def test_weekend_is_closed():
    assert openinghours.summarize_opening_hours(RAW, SATURDAY)["today"] == "geschlossen"


def test_iso_datetime_values_use_wall_clock_only():
    raw = {"ThursdayOpen": "1970-01-01T07:15:00", "ThursdayClose": "1970-01-01T16:45:00"}
    assert openinghours.summarize_opening_hours(raw, THURSDAY)["today"] == "07:15-16:45"


def test_missing_day_is_closed_and_equal_times_closed():
    raw = {"ThursdayOpen": "00:00", "ThursdayClose": "00:00"}
    s = openinghours.summarize_opening_hours(raw, THURSDAY)
    assert s["today"] == "geschlossen"
    assert s["week"]["Montag"] == "geschlossen"


def test_only_one_of_open_close_is_closed():
    assert openinghours.summarize_opening_hours({"ThursdayOpen": "07:00"}, THURSDAY)["today"] == "geschlossen"


def test_garbage_times_are_closed():
    raw = {"ThursdayOpen": "früh", "ThursdayClose": 5}
    assert openinghours.summarize_opening_hours(raw, THURSDAY)["today"] == "geschlossen"


@pytest.mark.parametrize("raw", [None, [], "x", 5, {}])
def test_unexpected_or_empty_is_none(raw):
    assert openinghours.summarize_opening_hours(raw, THURSDAY) is None


# --- Coordinator --------------------------------------------------------------


class _Client:
    def __init__(self, result=None, exc=None):
        self.result, self.exc, self.calls = result, exc, []

    async def get_opening_hours(self, institution_id):
        self.calls.append(institution_id)
        if self.exc:
            raise self.exc
        return self.result


def _coord(client):
    c = coordinator_mod.LkosKitaCoordinator.__new__(coordinator_mod.LkosKitaCoordinator)
    c.client = client
    c._slow_cache = {}
    return c


@pytest.mark.asyncio
async def test_coordinator_fetches_once_per_hour(monkeypatch):
    client = _Client(RAW)
    c = _coord(client)
    assert await c._fetch_opening_hours(12) == RAW
    assert await c._fetch_opening_hours(12) == RAW
    assert client.calls == [12]
    monkeypatch.setattr(coordinator_mod.time, "monotonic", lambda: 10**9)
    await c._fetch_opening_hours(12)
    assert client.calls == [12, 12]


@pytest.mark.asyncio
@pytest.mark.parametrize("exc", [LkosKitaApiError("403"), coordinator_mod.LkosKitaAuthError("401"), ValueError("x")])
async def test_coordinator_fail_open(exc):
    assert await _coord(_Client(exc=exc))._fetch_opening_hours(12) is None


@pytest.mark.asyncio
async def test_coordinator_without_institution_skips_call():
    client = _Client(RAW)
    assert await _coord(client)._fetch_opening_hours(None) is None
    assert client.calls == []


@pytest.mark.asyncio
async def test_coordinator_failure_keeps_previous_good_value(monkeypatch):
    client = _Client(RAW)
    c = _coord(client)
    await c._fetch_opening_hours(12)
    client.exc = ValueError("later failure")
    monkeypatch.setattr(coordinator_mod.time, "monotonic", lambda: 10**9)
    assert await c._fetch_opening_hours(12) == RAW


# --- Sensor -----------------------------------------------------------------------


class _FakeCoordinator:
    def __init__(self, data):
        self.data = data
        self.last_update_success = True


def _sensor(raw, child=None):
    data = {"opening_hours": raw} if child is None else {"children": {str(child["id"]): {"opening_hours": raw}}}
    return sensor.LkosKitaOpeningHoursSensor(
        _FakeCoordinator(data), sensor.OPENING_HOURS_DESCRIPTION, "u@example.com", "entryA", child=child
    )


def test_sensor_registration_and_ids():
    assert sensor.OPENING_HOURS_DESCRIPTION.translation_key == "opening_hours"
    assert (sensor.LkosKitaOpeningHoursSensor, sensor.OPENING_HOURS_DESCRIPTION) in sensor._EXTRA_PER_CHILD_ENTITIES
    assert _sensor(None)._attr_unique_id == "entryA_opening_hours"


def test_sensor_state_and_attribute(monkeypatch):
    monkeypatch.setattr(openinghours, "local_today", lambda: THURSDAY)
    s = _sensor(RAW)
    assert s.native_value == "07:00-16:30"
    assert s.extra_state_attributes["week"]["Freitag"] == "07:00-14:00"
    assert "today" not in s.extra_state_attributes


@pytest.mark.parametrize("raw", [None, {}, "x"])
def test_sensor_failure_is_unknown(raw):
    s = _sensor(raw)
    assert s.native_value is None
    assert s.extra_state_attributes == {}


def test_sensor_additional_child(monkeypatch):
    monkeypatch.setattr(openinghours, "local_today", lambda: THURSDAY)
    child = {"id": 100, "institution_id": 3, "name": "Mia"}
    assert _sensor(RAW, child=child).native_value == "07:00-16:30"


def test_translation_files_have_name():
    for p in ("strings.json", "translations/de.json", "translations/en.json"):
        f = Path(sensor.__file__).parent / p
        assert json.loads(f.read_text(encoding="utf-8"))["entity"]["sensor"]["opening_hours"]["name"]
