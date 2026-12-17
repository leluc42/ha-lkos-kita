"""Bringzeit helper (text.abholung_ankunft): auto-fill from today's check-in time.

Invented ids/names only. Berlin zone is patched in explicitly (the conftest
default is UTC and would hide zone bugs).
"""
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from tests.test_abholung_helpers import Child, _setup
from tests.test_multichild import FakeApiClientForDailyMessages, ONE_CHILD_ME, make_bare_coordinator

text_mod = sys.modules["custom_components.lkos_kita.text"]
dt_mod = sys.modules["homeassistant.util.dt"]
event_mod = sys.modules["homeassistant.helpers.event"]

BERLIN = ZoneInfo("Europe/Berlin")
TODAY = date(2026, 12, 9)


@pytest.fixture(autouse=True)
def berlin_today(monkeypatch):
    monkeypatch.setattr(dt_mod, "DEFAULT_TIME_ZONE", BERLIN)
    monkeypatch.setattr(dt_mod, "now", lambda: datetime(2026, 12, 9, 10, 0, tzinfo=BERLIN))
    event_mod.TIME_CHANGE_REGISTRATIONS.clear()


def _data(time="08:09", day="2026-12-09", child="99"):
    return {"children": {child: {"checkin_time": time, "checkin_date": day}}}


def _make(data=None, child_id=99):
    hass, _c, coord = _setup()
    coord.data = data
    ch = Child(hass, coord)
    ent = text_mod.LkosKitaAbholungAnkunftText(
        hass, "entryA", "user", legacy_child_name="Max", coordinator=coord, child_id=child_id
    )
    ent.hass = hass
    # the registry must hold the entity the button reads
    ch.ankunft = ent
    from tests.test_abholung_helpers import entity_mod

    entity_mod.register_krankmeldung_helper(hass, "entryA", "entryA", "abholung_ankunft", ent)
    return hass, coord, ch, ent


def _push(coord, data):
    coord.data = data
    for cb in list(coord.listeners):
        cb()


class TestAutoFill:
    async def test_filled_on_added_when_data_present(self):
        _h, _c, _ch, ent = _make(_data())
        await ent.async_added_to_hass()
        assert ent.native_value == "08:09"

    async def test_empty_when_no_data(self):
        _h, _c, _ch, ent = _make(None)
        await ent.async_added_to_hass()
        assert ent.native_value == ""

    @pytest.mark.parametrize(
        "data",
        [
            {},
            {"children": None},
            {"children": {"99": None}},
            {"children": {"99": {"checkin_time": None, "checkin_date": "2026-12-09"}}},
            {"children": {"99": {"checkin_time": 815, "checkin_date": "2026-12-09"}}},
            {"children": {"99": {"checkin_time": "kaputt", "checkin_date": "2026-12-09"}}},
            {"children": {"7": {"checkin_time": "08:00", "checkin_date": "2026-12-09"}}},
            "irgendwas",
        ],
    )
    async def test_fail_open_on_unexpected_data(self, data):
        _h, _c, _ch, ent = _make(data)
        await ent.async_added_to_hass()
        assert ent.native_value == ""

    async def test_stale_day_not_used(self):
        _h, _c, _ch, ent = _make(_data(day="2026-12-08"))
        await ent.async_added_to_hass()
        assert ent.native_value == ""

    async def test_filled_on_coordinator_update(self):
        _h, coord, _ch, ent = _make(None)
        await ent.async_added_to_hass()
        _push(coord, _data("07:30"))
        assert ent.native_value == "07:30"

    async def test_follows_updates_while_untouched(self):
        _h, coord, _ch, ent = _make(_data("08:00"))
        await ent.async_added_to_hass()
        _push(coord, _data("07:40"))
        assert ent.native_value == "07:40"

    async def test_no_restore_of_old_text(self):
        _h, _c, _ch, ent = _make(None)
        ent._mock_last_state = sys.modules["homeassistant.helpers.restore_state"].State("06:00")
        await ent.async_added_to_hass()
        assert ent.native_value == ""

    async def test_no_coordinator_stays_empty(self):
        hass, _c, coord = _setup()
        ent = text_mod.LkosKitaAbholungAnkunftText(hass, "entryA", "user", legacy_child_name="Max")
        ent.hass = hass
        await ent.async_added_to_hass()
        assert ent.native_value == ""

    async def test_abholzeit_never_auto_filled(self):
        hass, _c, coord = _setup()
        coord.data = _data()
        ch = Child(hass, coord)
        ch.abholzeit.hass = hass
        await ch.abholzeit.async_added_to_hass()
        assert ch.abholzeit.native_value == ""


class TestUserValueWins:
    async def test_user_value_not_overwritten(self):
        _h, coord, _ch, ent = _make(None)
        await ent.async_added_to_hass()
        await ent.async_set_value("09:15")
        _push(coord, _data("07:30"))
        assert ent.native_value == "09:15"

    async def test_user_value_set_before_data_arrives(self):
        _h, coord, _ch, ent = _make(None)
        await ent.async_added_to_hass()
        await ent.async_set_value("09:15")
        await ent.async_added_to_hass()
        assert ent.native_value == "09:15"

    async def test_user_override_of_auto_value_kept(self):
        _h, coord, _ch, ent = _make(_data("08:00"))
        await ent.async_added_to_hass()
        await ent.async_set_value("08:30")
        _push(coord, _data("07:00"))
        assert ent.native_value == "08:30"

    async def test_user_clearing_the_field_is_respected(self):
        _h, coord, _ch, ent = _make(_data("08:00"))
        await ent.async_added_to_hass()
        await ent.async_set_value("")
        _push(coord, _data("08:00"))
        assert ent.native_value == ""


class TestReset:
    async def test_reset_after_dry_run_then_refilled(self):
        hass, coord, ch, ent = _make(_data("08:09"))
        await ent.async_added_to_hass()
        await ent.async_set_value("09:00")
        await ch.freitext.async_set_value("Oma Beispiel")
        await ch.datum.async_set_value(date.today())
        await ch.button.async_press()
        assert len(hass.notifications) == 1
        assert ent.native_value == "08:09"  # back to initial state = auto value again
        _push(coord, _data("07:00"))
        assert ent.native_value == "07:00"

    async def test_reset_after_dry_run_without_data_is_empty(self):
        hass, coord, ch, ent = _make(None)
        await ent.async_added_to_hass()
        await ent.async_set_value("09:00")
        await ch.freitext.async_set_value("Oma Beispiel")
        await ch.button.async_press()
        assert ent.native_value == ""

    async def test_validation_error_keeps_user_value(self):
        from tests.test_abholung_helpers import ServiceValidationError

        _h, _c, ch, ent = _make(_data("08:09"))
        await ent.async_added_to_hass()
        await ent.async_set_value("09:00")
        with pytest.raises(ServiceValidationError):
            await ch.button.async_press()  # neither person nor free text
        assert ent.native_value == "09:00"

    async def test_midnight_reset_registered_and_clears(self):
        _h, coord, _ch, ent = _make(_data("08:09"))
        await ent.async_added_to_hass()
        regs = event_mod.TIME_CHANGE_REGISTRATIONS
        assert len(regs) == 1 and regs[0][2] == {"hour": 0, "minute": 0, "second": 5}
        await ent.async_set_value("09:00")
        regs[0][1](None)
        # stale data of the old day must not refill right at midnight
        assert ent.native_value == ""
        # the next update (for the new day) fills it again
        _push(coord, _data("07:10"))
        assert ent.native_value == "07:10"

    async def test_midnight_reset_clears_user_flag(self):
        _h, coord, _ch, ent = _make(None)
        await ent.async_added_to_hass()
        await ent.async_set_value("09:00")
        event_mod.TIME_CHANGE_REGISTRATIONS[0][1](None)
        _push(coord, _data("07:10"))
        assert ent.native_value == "07:10"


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
        assert len(ent._on_remove_callbacks) == 2  # coordinator listener + midnight callback


class TestCoordinatorProvidesCheckinTime:
    async def _run(self, items, monkeypatch=None):
        coordinator = make_bare_coordinator(ONE_CHILD_ME)
        coordinator.client = FakeApiClientForDailyMessages(ONE_CHILD_ME)
        await coordinator._ensure_children()
        return await coordinator._fetch_all_children_data("2026-12-09", items)

    async def test_checkin_time_in_child_data(self):
        items = [
            {
                "Day": "2026-12-09T00:00:00",
                "CalendarItems": [
                    {
                        "ItemType": "CheckinStatus",
                        "StartDate": "2026-12-09T08:09:52",
                        "EndDate": "2026-12-09T14:18:18",
                        "Recipients": [{"Id": 99}],
                    }
                ],
            }
        ]
        res = await self._run(items)
        assert res["99"]["checkin_time"] == "08:09"
        assert res["99"]["checkin_date"] == "2026-12-09"

    async def test_none_without_items(self):
        res = await self._run(None)
        assert res["99"]["checkin_time"] is None

    async def test_garbage_items_do_not_break_update(self):
        res = await self._run({"x": [1, 2]})
        assert res["99"]["checkin_time"] is None


class TestPlatformSetupAndRealSample:
    async def test_setup_wires_coordinator_and_child_ids(self):
        from tests.test_abholung_helpers import FakeConfigEntry, _child

        hass, _c, coord = _setup(children=[_child(99), _child(100, "Mia")])
        entry = FakeConfigEntry("entryA", coord, data={"username": "user"})
        added = []
        await text_mod.async_setup_entry(hass, entry, added.extend)
        bring = [e for e in added if isinstance(e, text_mod.LkosKitaAbholungAnkunftText)]
        assert sorted(e._child_id for e in bring) == [99, 100]
        assert all(e._coordinator is coord for e in bring)

    def test_real_sample_fixture_yields_a_time(self):
        import json
        import pathlib

        path = pathlib.Path(__file__).parent / "fixtures" / "real_calendar_sample_2026-12-09.json"
        raw = json.loads(path.read_text())
        checkin = sys.modules["custom_components.lkos_kita.checkin"]
        recipient = next(
            r["Id"]
            for day in raw
            for it in day["CalendarItems"]
            if it.get("ItemType") == "CheckinStatus"
            for r in it["Recipients"]
        )
        assert checkin.earliest_checkin_time(raw, recipient, TODAY, BERLIN) == "08:09"
