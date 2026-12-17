"""Tests for the "Kita geoeffnet" binary sensor (0.36.0).

Pure logic: ``openinghours.compute_open_now`` (invented times, Europe/Berlin).
Data source is the same static, NOT live-confirmed ``InstitutionOpeningHours``
object as for the Oeffnungszeiten sensor.
"""
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

binary_sensor = sys.modules["custom_components.lkos_kita.binary_sensor"]
openinghours = sys.modules["custom_components.lkos_kita.openinghours"]
const = sys.modules["custom_components.lkos_kita.const"]

BERLIN = ZoneInfo("Europe/Berlin")

RAW = {
    "MondayOpen": "07:00", "MondayClose": "16:00",
    "TuesdayOpen": "07:00", "TuesdayClose": "16:00",
    "WednesdayOpen": "07:30:00", "WednesdayClose": "15:30:00",
    "ThursdayOpen": "07:00", "ThursdayClose": "16:30",
    "FridayOpen": "07:00", "FridayClose": "14:00",
    "SaturdayOpen": None, "SaturdayClose": None,
    "SundayOpen": "", "SundayClose": "",
}


def _at(day, hh, mm):
    return datetime(2026, 12, day, hh, mm, tzinfo=BERLIN)


# 2026-12-17 is a Thursday, 12-18 Friday, 12-19 Saturday, 12-21 Monday.


def test_open_during_hours():
    r = openinghours.compute_open_now(RAW, _at(17, 10, 0))
    assert r["is_open"] is True
    assert r["next_close"] == _at(17, 16, 30)
    assert r["next_open"] == _at(18, 7, 0)


def test_open_boundary_open_inclusive_close_exclusive():
    assert openinghours.compute_open_now(RAW, _at(17, 7, 0))["is_open"] is True
    assert openinghours.compute_open_now(RAW, _at(17, 16, 30))["is_open"] is False


def test_before_opening():
    r = openinghours.compute_open_now(RAW, _at(17, 6, 0))
    assert r["is_open"] is False
    assert r["next_open"] == _at(17, 7, 0)
    assert r["next_close"] == _at(17, 16, 30)


def test_after_closing_friday_next_open_monday():
    r = openinghours.compute_open_now(RAW, _at(18, 15, 0))
    assert r["is_open"] is False
    assert r["next_open"] == _at(21, 7, 0)
    assert r["next_close"] == _at(21, 16, 0)


def test_weekend_closed():
    r = openinghours.compute_open_now(RAW, _at(19, 10, 0))
    assert r["is_open"] is False
    assert r["next_open"] == _at(21, 7, 0)


def test_result_is_timezone_aware_in_given_zone():
    r = openinghours.compute_open_now(RAW, _at(17, 6, 0))
    assert r["next_open"].tzinfo is BERLIN


@pytest.mark.parametrize("raw", [None, {}, "x", [], {"MondayOpen": "x"}])
def test_invalid_or_empty_is_none(raw):
    assert openinghours.compute_open_now(raw, _at(17, 10, 0)) is None


def test_close_before_open_counts_as_closed():
    raw = dict(RAW, ThursdayOpen="16:00", ThursdayClose="07:00")
    assert openinghours.compute_open_now(raw, _at(17, 10, 0))["is_open"] is False


# --- Entity ----------------------------------------------------------------


class _FakeCoordinator:
    def __init__(self, data):
        self.data = data
        self.last_update_success = True


def _entity(raw, child=None):
    data = (
        {"opening_hours": raw}
        if child is None
        else {"children": {str(child["id"]): {"opening_hours": raw}}}
    )
    return binary_sensor.LkosKitaOpenNowBinarySensor(
        _FakeCoordinator(data),
        binary_sensor.OPEN_NOW_DESCRIPTION,
        "u@example.com",
        "entryA",
        child=child,
    )


def _freeze(monkeypatch, now):
    monkeypatch.setattr(binary_sensor.dt_util, "now", lambda: now)


def test_platform_registered_and_translation_key():
    assert "binary_sensor" in const.PLATFORMS
    assert binary_sensor.OPEN_NOW_DESCRIPTION.translation_key == "open_now"
    assert binary_sensor.OPEN_NOW_DESCRIPTION.key == "open_now"


def test_unique_ids():
    assert _entity(RAW)._attr_unique_id == "entryA_open_now"
    assert _entity(RAW, child={"id": 7, "name": "Kind"})._attr_unique_id == "entryA_7_open_now"


def test_is_on_and_attributes(monkeypatch):
    _freeze(monkeypatch, _at(17, 10, 0))
    e = _entity(RAW)
    assert e.is_on is True
    attrs = e.extra_state_attributes
    assert attrs["next_close"] == _at(17, 16, 30).isoformat()
    assert attrs["next_open"] == _at(18, 7, 0).isoformat()


def test_is_off_outside_hours(monkeypatch):
    _freeze(monkeypatch, _at(19, 10, 0))
    assert _entity(RAW).is_on is False


@pytest.mark.parametrize("raw", [None, {}, "x"])
def test_missing_data_is_unknown(monkeypatch, raw):
    _freeze(monkeypatch, _at(17, 10, 0))
    e = _entity(raw)
    assert e.is_on is None
    assert e.extra_state_attributes == {}


def test_no_coordinator_data_is_unknown(monkeypatch):
    _freeze(monkeypatch, _at(17, 10, 0))
    e = binary_sensor.LkosKitaOpenNowBinarySensor(
        _FakeCoordinator(None), binary_sensor.OPEN_NOW_DESCRIPTION, "u", "entryA"
    )
    assert e.is_on is None


def test_child_payload_nested(monkeypatch):
    _freeze(monkeypatch, _at(17, 10, 0))
    assert _entity(RAW, child={"id": 7, "name": "Kind"}).is_on is True
