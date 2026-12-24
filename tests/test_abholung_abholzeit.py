"""Abholzeit helper (time.abholung_abholzeit, 0.46.1): auto-fill from today's check-out time.

Invented ids/names only. Berlin zone is patched in explicitly.
"""
import sys
from datetime import date, datetime, time as dtime
from zoneinfo import ZoneInfo

import pytest

from tests.test_abholung_helpers import Child, ServiceValidationError, _setup, entity_mod
from tests.test_multichild import FakeApiClientForDailyMessages, ONE_CHILD_ME, make_bare_coordinator

time_mod = sys.modules["custom_components.lkos_kita.time"]
dt_mod = sys.modules["homeassistant.util.dt"]
event_mod = sys.modules["homeassistant.helpers.event"]

BERLIN = ZoneInfo("Europe/Berlin")


@pytest.fixture(autouse=True)
def berlin_today(monkeypatch):
    monkeypatch.setattr(dt_mod, "DEFAULT_TIME_ZONE", BERLIN)
    monkeypatch.setattr(dt_mod, "now", lambda: datetime(2026, 12, 9, 15, 0, tzinfo=BERLIN))
    event_mod.TIME_CHANGE_REGISTRATIONS.clear()


def _data(time="14:18", day="2026-12-09", child="99"):
    return {"children": {child: {"checkout_time": time, "checkout_date": day}}}


def _make(data=None, child_id=99):
    hass, _c, coord = _setup()
    coord.data = data
    ch = Child(hass, coord)
    ent = time_mod.LkosKitaAbholungAbholzeitTime(
        hass, "entryA", "user", legacy_child_name="Max", coordinator=coord, child_id=child_id
    )
    ent.hass = hass
    ch.abholzeit = ent
    entity_mod.register_krankmeldung_helper(hass, "entryA", "entryA", "abholung_abholzeit", ent)
    return hass, coord, ch, ent


def _push(coord, data):
    coord.data = data
    for cb in list(coord.listeners):
        cb()


class TestAutoFill:
    async def test_filled_on_added_when_data_present(self):
        _h, _c, _ch, ent = _make(_data())
        await ent.async_added_to_hass()
        assert ent.native_value == dtime(14, 18)

    async def test_empty_when_no_data(self):
        _h, _c, _ch, ent = _make(None)
        await ent.async_added_to_hass()
        assert ent.native_value is None

    @pytest.mark.parametrize(
        "data",
        [
            {},
            {"children": None},
            {"children": {"99": None}},
            {"children": {"99": {"checkout_time": None, "checkout_date": "2026-12-09"}}},
            {"children": {"99": {"checkout_time": 1418, "checkout_date": "2026-12-09"}}},
            {"children": {"99": {"checkout_time": "kaputt", "checkout_date": "2026-12-09"}}},
            {"children": {"7": {"checkout_time": "14:00", "checkout_date": "2026-12-09"}}},
            {"children": {"99": {"checkin_time": "08:00", "checkin_date": "2026-12-09"}}},
            "irgendwas",
        ],
    )
    async def test_fail_open_on_unexpected_data(self, data):
        _h, _c, _ch, ent = _make(data)
        await ent.async_added_to_hass()
        assert ent.native_value is None

    async def test_stale_day_not_used(self):
        _h, _c, _ch, ent = _make(_data(day="2026-12-08"))
        await ent.async_added_to_hass()
        assert ent.native_value is None

    async def test_filled_on_coordinator_update(self):
        _h, coord, _ch, ent = _make(None)
        await ent.async_added_to_hass()
        _push(coord, _data("15:30"))
        assert ent.native_value == dtime(15, 30)

    async def test_no_restore_of_old_text(self):
        _h, _c, _ch, ent = _make(None)
        ent._mock_last_state = sys.modules["homeassistant.helpers.restore_state"].State("16:00")
        await ent.async_added_to_hass()
        assert ent.native_value is None

    async def test_no_coordinator_stays_empty(self):
        hass, _c, _coord = _setup()
        ent = time_mod.LkosKitaAbholungAbholzeitTime(hass, "entryA", "user", legacy_child_name="Max")
        ent.hass = hass
        await ent.async_added_to_hass()
        assert ent.native_value is None

    async def test_bringzeit_unaffected_by_checkout_data(self):
        hass, _c, coord = _setup()
        coord.data = _data()
        ch = Child(hass, coord)
        ent = time_mod.LkosKitaAbholungBringzeitTime(
            hass, "entryA", "user", legacy_child_name="Max", coordinator=coord, child_id=99
        )
        ent.hass = hass
        await ent.async_added_to_hass()
        assert ent.native_value is None
        assert ch.ankunft.native_value is None


class TestUserValueWins:
    async def test_user_value_not_overwritten(self):
        _h, coord, _ch, ent = _make(None)
        await ent.async_added_to_hass()
        await ent.async_set_value(dtime(16, 15))
        _push(coord, _data("15:30"))
        assert ent.native_value == dtime(16, 15)

    async def test_user_override_of_auto_value_kept(self):
        _h, coord, _ch, ent = _make(_data("14:00"))
        await ent.async_added_to_hass()
        await ent.async_set_value(dtime(14, 30))
        _push(coord, _data("15:00"))
        assert ent.native_value == dtime(14, 30)

    async def test_user_clearing_the_field_is_respected(self):
        _h, coord, _ch, ent = _make(_data("14:00"))
        await ent.async_added_to_hass()
        await ent.async_set_value(None)
        _push(coord, _data("14:00"))
        assert ent.native_value is None


class TestReset:
    async def test_reset_after_dry_run_then_refilled(self):
        hass, coord, ch, ent = _make(_data("14:18"))
        await ent.async_added_to_hass()
        await ent.async_set_value(dtime(16, 0))
        await ch.person.async_select_option("other")  # 0.47.1
        await ch.freitext.async_set_value("Oma Beispiel")
        await ch.datum.async_set_value(date.today())
        await ch.button.async_press()
        assert len(hass.notifications) == 1
        assert ent.native_value == dtime(14, 18)
        _push(coord, _data("15:45"))
        assert ent.native_value == dtime(15, 45)

    async def test_reset_after_dry_run_without_data_is_empty(self):
        hass, _coord, ch, ent = _make(None)
        await ent.async_added_to_hass()
        await ent.async_set_value(dtime(16, 0))
        await ch.person.async_select_option("other")  # 0.47.1
        await ch.freitext.async_set_value("Oma Beispiel")
        await ch.button.async_press()
        assert ent.native_value is None

    async def test_validation_error_keeps_user_value(self):
        _h, _c, ch, ent = _make(_data("14:18"))
        await ent.async_added_to_hass()
        await ent.async_set_value(dtime(16, 0))
        with pytest.raises(ServiceValidationError):
            await ch.button.async_press()
        assert ent.native_value == dtime(16, 0)

    async def test_midnight_reset_registered_and_clears(self):
        _h, coord, _ch, ent = _make(_data("14:18"))
        await ent.async_added_to_hass()
        regs = event_mod.TIME_CHANGE_REGISTRATIONS
        assert len(regs) == 1 and regs[0][2] == {"hour": 0, "minute": 0, "second": 5}
        await ent.async_set_value(dtime(16, 0))
        regs[0][1](None)
        assert ent.native_value is None
        _push(coord, _data("15:10"))
        assert ent.native_value == dtime(15, 10)


class TestListenerLifecycle:
    async def test_listener_registered_and_removed(self):
        _h, coord, _ch, ent = _make(None)
        await ent.async_added_to_hass()
        assert len(coord.listeners) == 1
        for cb in ent._on_remove_callbacks:
            cb()
        assert coord.listeners == []

    async def test_midnight_callback_removed_with_entity(self):
        _h, _coord, _ch, ent = _make(None)
        await ent.async_added_to_hass()
        assert len(ent._on_remove_callbacks) == 2


class TestValidationWithAutoValues:
    async def test_checkout_after_checkin_passes(self):
        hass, coord, ch, ent = _make(None)
        coord.data = {
            "children": {
                "99": {
                    "checkin_time": "08:09",
                    "checkin_date": "2026-12-09",
                    "checkout_time": "14:18",
                    "checkout_date": "2026-12-09",
                }
            }
        }
        bring = time_mod.LkosKitaAbholungBringzeitTime(
            hass, "entryA", "user", legacy_child_name="Max", coordinator=coord, child_id=99
        )
        bring.hass = hass
        entity_mod.register_krankmeldung_helper(hass, "entryA", "entryA", "abholung_ankunft", bring)
        ch.ankunft = bring
        await bring.async_added_to_hass()
        await ent.async_added_to_hass()
        assert (bring.native_value, ent.native_value) == (dtime(8, 9), dtime(14, 18))
        await ch.person.async_select_option("other")  # 0.47.1
        await ch.freitext.async_set_value("Oma Beispiel")
        await ch.button.async_press()
        assert len(hass.notifications) == 1

    async def test_checkout_before_checkin_is_rejected(self):
        hass, coord, ch, ent = _make(None)
        coord.data = {
            "children": {
                "99": {
                    "checkin_time": "15:00",
                    "checkin_date": "2026-12-09",
                    "checkout_time": "14:18",
                    "checkout_date": "2026-12-09",
                }
            }
        }
        bring = time_mod.LkosKitaAbholungBringzeitTime(
            hass, "entryA", "user", legacy_child_name="Max", coordinator=coord, child_id=99
        )
        bring.hass = hass
        entity_mod.register_krankmeldung_helper(hass, "entryA", "entryA", "abholung_ankunft", bring)
        ch.ankunft = bring
        await bring.async_added_to_hass()
        await ent.async_added_to_hass()
        await ch.person.async_select_option("other")  # 0.47.1
        await ch.freitext.async_set_value("Oma Beispiel")
        with pytest.raises(ServiceValidationError):
            await ch.button.async_press()
        assert getattr(hass, "notifications", []) == []


class TestCoordinatorProvidesCheckoutTime:
    async def _run(self, items):
        coordinator = make_bare_coordinator(ONE_CHILD_ME)
        coordinator.client = FakeApiClientForDailyMessages(ONE_CHILD_ME)
        await coordinator._ensure_children()
        return await coordinator._fetch_all_children_data("2026-12-09", items)

    async def test_checkout_time_in_child_data(self):
        items = [
            {
                "Day": "2026-12-09T00:00:00",
                "CalendarItems": [
                    {
                        "ItemType": "CheckinStatus",
                        "Status": "CheckedOut",
                        "StartDate": "2026-12-09T08:09:52",
                        "EndDate": "2026-12-09T14:18:18",
                        "Recipients": [{"Id": 99}],
                    }
                ],
            }
        ]
        res = await self._run(items)
        assert res["99"]["checkout_time"] == "14:18"
        assert res["99"]["checkout_date"] == "2026-12-09"
        assert res["99"]["checkin_time"] == "08:09"

    async def test_none_without_items(self):
        res = await self._run(None)
        assert res["99"]["checkout_time"] is None

    async def test_garbage_items_do_not_break_update(self):
        res = await self._run({"x": [1, 2]})
        assert res["99"]["checkout_time"] is None


class TestPlatformSetup:
    async def test_setup_wires_coordinator_and_child_ids(self):
        from tests.test_abholung_helpers import FakeConfigEntry, _child

        hass, _c, coord = _setup(children=[_child(99), _child(100, "Mia")])
        entry = FakeConfigEntry("entryA", coord, data={"username": "user"})
        added = []
        await time_mod.async_setup_entry(hass, entry, added.extend)
        out = [e for e in added if isinstance(e, time_mod.LkosKitaAbholungAbholzeitTime)]
        assert sorted(e._child_id for e in out) == [99, 100]
        assert all(e._coordinator is coord for e in out)
