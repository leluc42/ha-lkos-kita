"""Tests for the Anwesenheitsstatus sensor (key attendance_status).

The state stays the raw Child.State string (stable for automations); HA
translates it on display via translation_key + entity.sensor.<key>.state.
Value lists below come from the APK recon (docs/recon/lkos-kita-apk-gaps-recon.md):
Status.StatusType and CheckInStatusType. Unknown values must pass through.
"""
import json
import pathlib
import sys

import pytest

sensor = sys.modules["custom_components.lkos_kita.sensor"]

COMPONENT = pathlib.Path(sensor.__file__).parent

STATUS_TYPES = [
    "Unknown", "CheckedIn", "CheckedOut", "CheckedOutTrip",
    "Sleeping", "Vacationing", "Sick",
]
CHECKIN_STATUS_TYPES = [
    "CheckedOut", "CheckedIn", "BusCheckIn", "BusCheckOut", "ReturningFromTrip",
]
ALL_KNOWN = sorted(set(STATUS_TYPES) | set(CHECKIN_STATUS_TYPES))


class _FakeCoordinator:
    def __init__(self, data):
        self.data = data
        self.last_update_success = True


def _make(state):
    desc = next(d for d in sensor.SENSOR_DESCRIPTIONS if d.key == "attendance_status")
    return sensor.LkosKitaSensor(
        _FakeCoordinator({"attendance_state": state}), desc, "user@example.com", "entryA"
    )


def _states(path):
    data = json.loads((COMPONENT / path).read_text(encoding="utf-8"))
    return data["entity"]["sensor"]["attendance_status"]["state"]


def test_description_has_translation_key_and_keeps_name():
    desc = next(d for d in sensor.SENSOR_DESCRIPTIONS if d.key == "attendance_status")
    assert desc.translation_key == "attendance_status"
    assert desc.name == "Anwesenheitsstatus"


@pytest.mark.parametrize("path", ["strings.json", "translations/de.json", "translations/en.json"])
def test_every_known_value_is_translated(path):
    states = _states(path)
    for value in ALL_KNOWN:
        assert states.get(value), f"{value} missing in {path}"
    assert set(states) == set(ALL_KNOWN)


def test_german_labels_are_not_raw_values():
    states = _states("translations/de.json")
    assert states["CheckedIn"] == "Eingecheckt"
    assert states["CheckedOut"] == "Ausgecheckt"
    assert states["Sleeping"] == "Schläft"
    assert states["Sick"] == "Krank"


@pytest.mark.parametrize("value", ALL_KNOWN)
def test_state_stays_raw_value(value):
    assert _make(value).native_value == value


def test_unknown_value_passes_through_verbatim():
    ent = _make("SomethingNew")
    assert ent.native_value == "SomethingNew"
    assert ent.icon == "mdi:account-off"


def test_missing_state_is_none():
    ent = _make(None)
    assert ent.native_value is None
    assert ent.icon == "mdi:account-off"


@pytest.mark.parametrize("value", ["CheckedIn", "Sleeping"])
def test_present_states_get_present_icon(value):
    assert _make(value).icon == "mdi:account-check"


@pytest.mark.parametrize(
    "value", ["Unknown", "CheckedOut", "CheckedOutTrip", "Vacationing", "Sick"]
)
def test_absent_states_get_absent_icon(value):
    assert _make(value).icon == "mdi:account-off"
