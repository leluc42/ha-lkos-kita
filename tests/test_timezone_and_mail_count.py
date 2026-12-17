"""0.34.1: HA-Zeitzone fuer die Krankmeldung-Pruefung + Mail-Zaehler 0."""
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.test_krankmeldung_helpers import _make_hass_with_entry, _child

services_mod = sys.modules["custom_components.lkos_kita.services"]
coordinator_mod = sys.modules["custom_components.lkos_kita.coordinator"]
sensor = sys.modules["custom_components.lkos_kita.sensor"]
dt_mod = sys.modules["homeassistant.util.dt"]
ServiceValidationError = sys.modules["homeassistant.exceptions"].ServiceValidationError

BERLIN = ZoneInfo("Europe/Berlin")
MAX_PAST = services_mod.KRANKMELDUNG_MAX_PAST_DAYS


@pytest.fixture
def berlin_0030(monkeypatch):
    """HA-Zeit: 2026-12-10 00:30 Berlin; Prozess-/UTC-Datum noch der Vortag."""
    monkeypatch.setattr(dt_mod, "DEFAULT_TIME_ZONE", BERLIN)
    monkeypatch.setattr(dt_mod, "now", lambda: datetime(2026, 12, 10, 0, 30, tzinfo=BERLIN))

    class _Yesterday(date):
        @classmethod
        def today(cls):
            return date(2026, 12, 9)

    monkeypatch.setattr(services_mod, "date", _Yesterday)


async def _run(first, last):
    hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
    await services_mod._async_perform_krankmeldung_dry_run(
        hass, entry, entry.runtime_data, 99, "Max", "DayOff", first, last, None, None
    )


@pytest.mark.asyncio
async def test_krankmeldung_today_valid_after_midnight_local(berlin_0030):
    await _run(date(2026, 12, 10), date(2026, 12, 10))


@pytest.mark.asyncio
async def test_krankmeldung_oldest_allowed_uses_ha_today(berlin_0030):
    await _run(date(2026, 12, 10) - timedelta(days=MAX_PAST), date(2026, 12, 10))
    with pytest.raises(ServiceValidationError):
        await _run(date(2026, 12, 10) - timedelta(days=MAX_PAST + 1), date(2026, 12, 10))


def test_coordinator_fetch_day_uses_ha_time(berlin_0030):
    assert coordinator_mod.dt_util.now().date().isoformat() == "2026-12-10"
    assert coordinator_mod._ha_today_iso() == "2026-12-10"


class _Coord:
    def __init__(self, data):
        self.data = data


def _mail(data):
    description = sensor.SensorEntityDescription(key="unread_mail", name="x")
    return sensor.LkosKitaSensor(_Coord(data), description, "user@example.com", "entryA")


@pytest.mark.parametrize(
    "data, expected",
    [
        ({"unread_mail": {"Count": 0}}, 0),
        ({"unread_mail": {"Count": 3}}, 3),
        ({"unread_mail": {"count": 0}}, 0),
        ({"unread_mail": 0}, 0),
        ({"unread_mail": 5}, 5),
        ({"unread_mail": {}}, None),
        ({"unread_mail": {"Foo": 1}}, None),
        ({"unread_mail": None}, None),
        ({}, None),
    ],
)
def test_unread_mail_native_value(data, expected):
    value = _mail(data).native_value
    assert value == expected
    assert (value is None) == (expected is None)
