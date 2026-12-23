"""Tests for the Krankmeldung helper entities (select/date/text/button).

These give the Integration-Geraeteansicht a second way to run the dry-run
(besides the lkos_kita.krankmeldung_dry_run service/script) - see
services.py's async_krankmeldung_dry_run_for_identifier and entity.py's
helper registry. No real HTTP call must ever happen here either.
"""
import sys
from datetime import date, timedelta

import pytest

const_mod = sys.modules["custom_components.lkos_kita.const"]
services_mod = sys.modules["custom_components.lkos_kita.services"]
select_mod = sys.modules["custom_components.lkos_kita.select"]
date_mod = sys.modules["custom_components.lkos_kita.date"]
text_mod = sys.modules["custom_components.lkos_kita.text"]
button_mod = sys.modules["custom_components.lkos_kita.button"]
entity_mod = sys.modules["custom_components.lkos_kita.entity"]
api_mod = sys.modules["custom_components.lkos_kita.api"]
core_mod = sys.modules["homeassistant.core"]
restore_mod = sys.modules["homeassistant.helpers.restore_state"]
exc_mod = sys.modules["homeassistant.exceptions"]

HomeAssistant = core_mod.HomeAssistant
State = restore_mod.State
LkosKitaApiClient = api_mod.LkosKitaApiClient
ServiceValidationError = exc_mod.ServiceValidationError

KRANKMELDUNG_TYPE_OPTIONS = const_mod.KRANKMELDUNG_TYPE_OPTIONS
KRANKMELDUNG_DEFAULT_TYPE = const_mod.KRANKMELDUNG_DEFAULT_TYPE
KRANKMELDUNG_CAUSE_OPTIONS = const_mod.KRANKMELDUNG_CAUSE_OPTIONS
KRANKMELDUNG_DEFAULT_CAUSE = const_mod.KRANKMELDUNG_DEFAULT_CAUSE


class NoNetworkSession:
    def request(self, *args, **kwargs):
        raise AssertionError("DRY RUN violated: a real HTTP request was attempted")


class FakeCoordinator:
    def __init__(self, client, children):
        self.client = client
        self._children = children

    @property
    def children(self):
        return list(self._children)


class FakeConfigEntry:
    def __init__(self, entry_id, runtime_data, data=None):
        self.entry_id = entry_id
        self.runtime_data = runtime_data
        self.data = data or {}


def _child(id_, name="Max"):
    return {"id": id_, "institution_id": None, "name": name}


def _make_hass_with_entry(entry_id, children):
    hass = HomeAssistant()
    client = LkosKitaApiClient(NoNetworkSession(), "user", "pass", session_token="tok123")
    coordinator = FakeCoordinator(client, children)
    entry = FakeConfigEntry(entry_id, coordinator, data={"username": "user"})
    hass.config_entries._entries[entry_id] = entry
    return hass, client, entry


# ---------------------------------------------------------------------
# Default values
# ---------------------------------------------------------------------


class TestDefaults:
    def test_typ_select_defaults_to_dayoff(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        entity = select_mod.LkosKitaKrankmeldungTypSelect(hass, "entryA", "user", legacy_child_name="Max")
        assert entity.current_option == "DayOff" == KRANKMELDUNG_DEFAULT_TYPE
        assert list(entity.options) == list(KRANKMELDUNG_TYPE_OPTIONS)

    def test_grund_select_defaults_to_none(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        entity = select_mod.LkosKitaKrankmeldungGrundSelect(hass, "entryA", "user", legacy_child_name="Max")
        assert entity.current_option is None
        assert list(entity.options) == list(KRANKMELDUNG_CAUSE_OPTIONS)
        assert len(entity.options) == 16

    def test_von_date_defaults_to_today(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        von = date_mod.LkosKitaKrankmeldungVonDate(hass, "entryA", "user", legacy_child_name="Max")
        assert von.native_value == date.today()

    def test_bis_date_defaults_to_tomorrow(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        bis = date_mod.LkosKitaKrankmeldungBisDate(hass, "entryA", "user", legacy_child_name="Max")
        assert bis.native_value == date.today() + timedelta(days=1)

    def test_kommentar_text_defaults_to_empty(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        entity = text_mod.LkosKitaKrankmeldungKommentarText(hass, "entryA", "user", legacy_child_name="Max")
        assert entity.native_value == ""

    def test_device_info_matches_child_device(self):
        """Same device identifier the child's existing sensors/calendar use."""
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99), _child(100, "Mia")])
        typ = select_mod.LkosKitaKrankmeldungTypSelect(
            hass, "entryA", "user", legacy_child_name="Max", legacy_child_id=99
        )
        assert ("lkos_kita", "99_abwesenheit") in typ._attr_device_info["identifiers"]

        other_typ = select_mod.LkosKitaKrankmeldungTypSelect(hass, "entryA", "user", child=_child(100, "Mia"))
        assert ("lkos_kita", "100_abwesenheit") in other_typ._attr_device_info["identifiers"]

    def test_unique_id_scheme(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        typ = select_mod.LkosKitaKrankmeldungTypSelect(hass, "entryA", "user", legacy_child_name="Max")
        assert typ._attr_unique_id == "entryA_krankmeldung_typ"
        other = select_mod.LkosKitaKrankmeldungTypSelect(hass, "entryA", "user", child=_child(100, "Mia"))
        assert other._attr_unique_id == "entryA_100_krankmeldung_typ"


# ---------------------------------------------------------------------
# State changes
# ---------------------------------------------------------------------


class TestStateChanges:
    @pytest.mark.asyncio
    async def test_select_option_changes_typ(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        entity = select_mod.LkosKitaKrankmeldungTypSelect(hass, "entryA", "user", legacy_child_name="Max")
        await entity.async_select_option("DayOff")
        assert entity.current_option == "DayOff"

    @pytest.mark.asyncio
    async def test_select_option_changes_grund(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        entity = select_mod.LkosKitaKrankmeldungGrundSelect(hass, "entryA", "user", legacy_child_name="Max")
        await entity.async_select_option("Fieber, unbekannte Ursache")
        assert entity.current_option == "Fieber, unbekannte Ursache"

    @pytest.mark.asyncio
    async def test_set_value_changes_von_date(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        entity = date_mod.LkosKitaKrankmeldungVonDate(hass, "entryA", "user", legacy_child_name="Max")
        await entity.async_set_value(date(2026, 12, 20))
        assert entity.native_value == date(2026, 12, 20)

    @pytest.mark.asyncio
    async def test_set_value_changes_bis_date(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        entity = date_mod.LkosKitaKrankmeldungBisDate(hass, "entryA", "user", legacy_child_name="Max")
        await entity.async_set_value(date(2026, 12, 22))
        assert entity.native_value == date(2026, 12, 22)

    @pytest.mark.asyncio
    async def test_set_value_changes_kommentar(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        entity = text_mod.LkosKitaKrankmeldungKommentarText(hass, "entryA", "user", legacy_child_name="Max")
        await entity.async_set_value("Starkes Fieber")
        assert entity.native_value == "Starkes Fieber"


# ---------------------------------------------------------------------
# Restore behaviour (mocked restart)
# ---------------------------------------------------------------------


class TestRestore:
    @pytest.mark.asyncio
    async def test_typ_select_restores_valid_option(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        entity = select_mod.LkosKitaKrankmeldungTypSelect(hass, "entryA", "user", legacy_child_name="Max")
        entity._mock_last_state = State("DayOff")
        await entity.async_added_to_hass()
        assert entity.current_option == "DayOff"

    @pytest.mark.asyncio
    async def test_grund_select_ignores_invalid_restored_option(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        entity = select_mod.LkosKitaKrankmeldungGrundSelect(hass, "entryA", "user", legacy_child_name="Max")
        entity._mock_last_state = State("Keine-Gueltige-Option")
        await entity.async_added_to_hass()
        assert entity.current_option is None

    @pytest.mark.asyncio
    async def test_von_never_restores_stale_value(self):
        """von must always be today, even if a previous day's value was stored."""
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        entity = date_mod.LkosKitaKrankmeldungVonDate(hass, "entryA", "user", legacy_child_name="Max")
        entity.hass = hass
        entity._mock_last_state = State("2026-11-01")
        await entity.async_added_to_hass()
        assert entity.native_value == date.today()

    @pytest.mark.asyncio
    async def test_bis_never_restores_stored_value(self):
        """bis is always today+1 after a restart, even if a different date was stored."""
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        entity = date_mod.LkosKitaKrankmeldungBisDate(hass, "entryA", "user", legacy_child_name="Max")
        entity.hass = hass
        entity._mock_last_state = State((date.today() + timedelta(days=5)).isoformat())
        await entity.async_added_to_hass()
        assert entity.native_value == date.today() + timedelta(days=1)

    @pytest.mark.asyncio
    async def test_bis_ignores_past_restored_value(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        entity = date_mod.LkosKitaKrankmeldungBisDate(hass, "entryA", "user", legacy_child_name="Max")
        entity.hass = hass
        entity._mock_last_state = State("2026-11-01")
        await entity.async_added_to_hass()
        assert entity.native_value == date.today() + timedelta(days=1)

    @pytest.mark.asyncio
    async def test_dates_reset_at_midnight_even_if_picked(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        von = date_mod.LkosKitaKrankmeldungVonDate(hass, "entryA", "user", legacy_child_name="Max")
        bis = date_mod.LkosKitaKrankmeldungBisDate(hass, "entryA", "user", legacy_child_name="Max")
        von.hass = bis.hass = hass
        TIME_CHANGE_REGISTRATIONS = sys.modules["homeassistant.helpers.event"].TIME_CHANGE_REGISTRATIONS
        TIME_CHANGE_REGISTRATIONS.clear()
        await von.async_added_to_hass()
        await bis.async_added_to_hass()
        await von.async_set_value(date.today() - timedelta(days=3))
        await bis.async_set_value(date.today() + timedelta(days=9))
        assert len(TIME_CHANGE_REGISTRATIONS) == 2
        for _hass, action, kwargs in TIME_CHANGE_REGISTRATIONS:
            assert kwargs == {"hour": 0, "minute": 0, "second": 5}
            action(None)
        assert von.native_value == date.today()
        assert bis.native_value == date.today() + timedelta(days=1)

    @pytest.mark.asyncio
    async def test_date_keeps_default_on_unparseable_restore(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        entity = date_mod.LkosKitaKrankmeldungBisDate(hass, "entryA", "user", legacy_child_name="Max")
        entity.hass = hass
        entity._mock_last_state = State("not-a-date")
        await entity.async_added_to_hass()
        assert entity.native_value == date.today() + timedelta(days=1)

    @pytest.mark.asyncio
    async def test_kommentar_restores_text(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        entity = text_mod.LkosKitaKrankmeldungKommentarText(hass, "entryA", "user", legacy_child_name="Max")
        entity._mock_last_state = State("Husten seit gestern")
        await entity.async_added_to_hass()
        assert entity.native_value == "Husten seit gestern"

    @pytest.mark.asyncio
    async def test_no_restore_state_keeps_default(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99)])
        entity = text_mod.LkosKitaKrankmeldungKommentarText(hass, "entryA", "user", legacy_child_name="Max")
        await entity.async_added_to_hass()
        assert entity.native_value == ""


# ---------------------------------------------------------------------
# Button: reads CURRENT sibling values, calls the shared dry-run logic
# ---------------------------------------------------------------------


class TestButtonPress:
    def _setup_full_child(self, hass, entry_id, children, device_identifier_child=None):
        """Create all five helper entities (registering themselves) + the button."""
        kwargs = {"child": device_identifier_child} if device_identifier_child else {"legacy_child_name": children[0]["name"]}
        typ = select_mod.LkosKitaKrankmeldungTypSelect(hass, entry_id, "user", **kwargs)
        grund = select_mod.LkosKitaKrankmeldungGrundSelect(hass, entry_id, "user", **kwargs)
        von = date_mod.LkosKitaKrankmeldungVonDate(hass, entry_id, "user", **kwargs)
        bis = date_mod.LkosKitaKrankmeldungBisDate(hass, entry_id, "user", **kwargs)
        kommentar = text_mod.LkosKitaKrankmeldungKommentarText(hass, entry_id, "user", **kwargs)
        button = button_mod.LkosKitaKrankmeldungDryRunButton(entry_id, "user", **kwargs)
        button.hass = hass
        return typ, grund, von, bis, kommentar, button

    @pytest.mark.asyncio
    async def test_press_uses_current_edited_values_not_defaults(self, monkeypatch):
        hass, client, entry = _make_hass_with_entry("entryA", [_child(99, "Max")])
        typ, grund, von, bis, kommentar, button = self._setup_full_child(hass, "entryA", [_child(99, "Max")])

        await typ.async_select_option("DayOff")
        await grund.async_select_option("Fieber, unbekannte Ursache")
        await von.async_set_value(date(2026, 12, 20))
        await bis.async_set_value(date(2026, 12, 22))
        await kommentar.async_set_value("Starkes Fieber, 39.5")

        captured = {}
        original = client.build_request_preview

        def spy(method, path, json_body=None, params=None):
            result = original(method, path, json_body=json_body, params=params)
            captured["preview"] = result
            return result

        monkeypatch.setattr(client, "build_request_preview", spy)

        await button.async_press()

        body = captured["preview"]["body"]
        assert body["Type"] == "DayOff"
        # Seit 0.19.0: bei DayOff wird cause bewusst ignoriert (siehe
        # services.py), unabhängig davon, was im Grund-Dropdown noch
        # ausgewählt ist - ein Krankheitsgrund ist bei Urlaub nicht sinnvoll.
        assert "Cause" not in body
        assert body["FirstAbsentDay"] == "2026-12-20T00:00:00"
        assert body["LastAbsentDay"] == "2026-12-22T00:00:00"
        assert body["Comment"] == "Starkes Fieber, 39.5"
        assert body["UserId"] == 99
        assert len(hass.notifications) == 1
        assert "DRY RUN" in hass.notifications[0]["title"]

    @pytest.mark.asyncio
    async def test_press_resets_all_helpers_to_defaults_after_success(self):
        hass, client, entry = _make_hass_with_entry("entryA", [_child(99, "Max")])
        typ, grund, von, bis, kommentar, button = self._setup_full_child(hass, "entryA", [_child(99, "Max")])
        await typ.async_select_option("Illness")
        await grund.async_select_option("Grippe")
        await von.async_set_value(date.today() - timedelta(days=2))
        await bis.async_set_value(date.today() + timedelta(days=6))
        await kommentar.async_set_value("Husten")

        await button.async_press()

        assert typ.current_option == "DayOff"
        assert grund.current_option is None
        assert von.native_value == date.today()
        assert bis.native_value == date.today() + timedelta(days=1)
        assert kommentar.native_value == ""

    @pytest.mark.asyncio
    async def test_failed_validation_keeps_values_for_correction(self):
        hass, client, entry = _make_hass_with_entry("entryA", [_child(99, "Max")])
        typ, grund, von, bis, kommentar, button = self._setup_full_child(hass, "entryA", [_child(99, "Max")])
        await typ.async_select_option("Illness")  # Illness without Grund -> invalid
        await kommentar.async_set_value("Husten")

        with pytest.raises(Exception):
            await button.async_press()

        assert typ.current_option == "Illness"
        assert kommentar.native_value == "Husten"

    @pytest.mark.asyncio
    async def test_press_with_untouched_defaults_sends_defaults(self):
        hass, client, entry = _make_hass_with_entry("entryA", [_child(99, "Max")])
        _typ, _grund, von, bis, _kommentar, button = self._setup_full_child(
            hass, "entryA", [_child(99, "Max")]
        )

        await button.async_press()

        notification = hass.notifications[0]
        # Seit 0.23.0: der untouched Default-Typ ist "DayOff" (Grund-Select
        # ist standardmaessig leer, siehe select.py), nicht mehr "Illness".
        assert "DayOff" in notification["message"]
        assert len(hass.notifications) == 1

    @pytest.mark.asyncio
    async def test_press_illness_without_grund_raises_validation_error(self):
        hass, client, entry = _make_hass_with_entry("entryA", [_child(99, "Max")])
        typ, grund, von, bis, kommentar, button = self._setup_full_child(
            hass, "entryA", [_child(99, "Max")]
        )
        await typ.async_select_option("Illness")
        # grund bleibt auf dem Default None - keine Auswahl getroffen.

        with pytest.raises(ServiceValidationError):
            await button.async_press()
        assert getattr(hass, "notifications", []) == []

    @pytest.mark.asyncio
    async def test_press_illness_with_grund_succeeds(self):
        hass, client, entry = _make_hass_with_entry("entryA", [_child(99, "Max")])
        typ, grund, von, bis, kommentar, button = self._setup_full_child(
            hass, "entryA", [_child(99, "Max")]
        )
        await typ.async_select_option("Illness")
        await grund.async_select_option("Erkältung")

        await button.async_press()
        assert len(hass.notifications) == 1

    @pytest.mark.asyncio
    async def test_press_von_too_far_in_past_raises_validation_error(self):
        hass, client, entry = _make_hass_with_entry("entryA", [_child(99, "Max")])
        typ, grund, von, bis, kommentar, button = self._setup_full_child(
            hass, "entryA", [_child(99, "Max")]
        )
        too_old = date.today() - timedelta(days=8)
        await von.async_set_value(too_old)
        await bis.async_set_value(too_old + timedelta(days=1))

        with pytest.raises(ServiceValidationError):
            await button.async_press()
        assert getattr(hass, "notifications", []) == []

    @pytest.mark.asyncio
    async def test_press_von_within_allowed_past_window_succeeds(self):
        hass, client, entry = _make_hass_with_entry("entryA", [_child(99, "Max")])
        typ, grund, von, bis, kommentar, button = self._setup_full_child(
            hass, "entryA", [_child(99, "Max")]
        )
        edge = date.today() - timedelta(days=7)
        await von.async_set_value(edge)
        await bis.async_set_value(edge + timedelta(days=1))

        await button.async_press()
        assert len(hass.notifications) == 1

    @pytest.mark.asyncio
    async def test_press_resolves_correct_child_in_multichild_setup(self, monkeypatch):
        hass, client, entry = _make_hass_with_entry("entryA", [_child(99, "Max"), _child(100, "Mia")])
        typ, grund, von, bis, kommentar, button = self._setup_full_child(
            hass, "entryA", [_child(99, "Max"), _child(100, "Mia")], device_identifier_child=_child(100, "Mia")
        )
        await kommentar.async_set_value("Mias Kommentar")

        captured = {}
        original = client.build_request_preview

        def spy(method, path, json_body=None, params=None):
            result = original(method, path, json_body=json_body, params=params)
            captured["preview"] = result
            return result

        monkeypatch.setattr(client, "build_request_preview", spy)

        await button.async_press()

        assert captured["preview"]["body"]["UserId"] == 100
        assert captured["preview"]["body"]["Comment"] == "Mias Kommentar"
        assert "Mia" in hass.notifications[0]["message"]

    @pytest.mark.asyncio
    async def test_press_raises_when_helpers_not_registered(self):
        hass, client, entry = _make_hass_with_entry("entryA", [_child(99, "Max")])
        button = button_mod.LkosKitaKrankmeldungDryRunButton(
            "entryA", "user", legacy_child_name="Max"
        )
        button.hass = hass
        with pytest.raises(ServiceValidationError):
            await button.async_press()
        assert getattr(hass, "notifications", []) == []


# ---------------------------------------------------------------------
# entity.py helper registry
# ---------------------------------------------------------------------


class TestHelperRegistry:
    def test_register_and_get_round_trip(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99, "Max")])
        sentinel = object()
        entity_mod.register_krankmeldung_helper(hass, "entryA", "entryA", "typ", sentinel)
        helpers = entity_mod.get_krankmeldung_helpers(hass, "entryA", "entryA")
        assert helpers["typ"] is sentinel

    def test_unknown_child_returns_empty_dict(self):
        hass, _client, entry = _make_hass_with_entry("entryA", [_child(99, "Max")])
        assert entity_mod.get_krankmeldung_helpers(hass, "entryA", "entryA_999") == {}
