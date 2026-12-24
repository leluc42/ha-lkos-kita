"""Abholung Datum must behave like Abwesend von (Krankmeldung): same defaults, no restore, same resets."""
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from tests.test_abholung_helpers import Child, ServiceValidationError, _setup

date_mod = sys.modules["custom_components.lkos_kita.date"]
dt_mod = sys.modules["homeassistant.util.dt"]
event_mod = sys.modules["homeassistant.helpers.event"]
State = sys.modules["homeassistant.helpers.restore_state"].State

BERLIN = ZoneInfo("Europe/Berlin")
HA_TODAY = date(2026, 12, 17)


@pytest.fixture(autouse=True)
def berlin_just_after_midnight(monkeypatch):
    # 00:00:06 in Berlin is still the previous day in UTC: a UTC/process-zone default would be wrong.
    monkeypatch.setattr(dt_mod, "DEFAULT_TIME_ZONE", BERLIN)
    monkeypatch.setattr(dt_mod, "now", lambda: datetime(2026, 12, 17, 0, 0, 6, tzinfo=BERLIN))
    event_mod.TIME_CHANGE_REGISTRATIONS.clear()


def _make(cls_name):
    hass, _c, coord = _setup()
    ent = getattr(date_mod, cls_name)(hass, "entryA", "user", legacy_child_name="Max")
    ent.hass = hass
    return hass, coord, ent


PAIR = ["LkosKitaKrankmeldungVonDate", "LkosKitaAbholungDatumDate"]


@pytest.mark.parametrize("cls_name", PAIR)
class TestSameBehaviour:
    def test_default_is_today_in_ha_zone(self, cls_name):
        _h, _c, ent = _make(cls_name)
        assert ent.native_value == HA_TODAY

    async def test_never_restored(self, cls_name):
        _h, _c, ent = _make(cls_name)
        ent._mock_last_state = State("2030-01-01")
        await ent.async_added_to_hass()
        assert ent.native_value == HA_TODAY

    async def test_midnight_reset_at_00_00_05_even_if_picked(self, cls_name):
        _h, _c, ent = _make(cls_name)
        await ent.async_added_to_hass()
        await ent.async_set_value(HA_TODAY + timedelta(days=9))
        regs = event_mod.TIME_CHANGE_REGISTRATIONS
        assert len(regs) == 1 and regs[0][2] == {"hour": 0, "minute": 0, "second": 5}
        regs[0][1](None)
        assert ent.native_value == HA_TODAY

    async def test_midnight_callback_unregistered_on_remove(self, cls_name):
        _h, _c, ent = _make(cls_name)
        await ent.async_added_to_hass()
        assert len(ent._on_remove_callbacks) == 1

    async def test_reset_to_default(self, cls_name):
        _h, _c, ent = _make(cls_name)
        await ent.async_set_value(HA_TODAY + timedelta(days=3))
        await ent.async_reset_to_default()
        assert ent.native_value == HA_TODAY


class TestAbholungDatumButtonFlow:
    async def test_reset_after_successful_dry_run_uses_ha_today(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        await ch.datum.async_set_value(date.today() + timedelta(days=1))
        await ch.person.async_select_option("other")  # 0.47.1
        await ch.freitext.async_set_value("Oma Beispiel")
        await ch.button.async_press()
        assert ch.datum.native_value == HA_TODAY

    async def test_validation_error_keeps_picked_date(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        picked = date.today() + timedelta(days=2)
        await ch.datum.async_set_value(picked)
        with pytest.raises(ServiceValidationError):
            await ch.button.async_press()  # neither person nor free text
        assert ch.datum.native_value == picked
