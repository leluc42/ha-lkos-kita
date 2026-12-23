"""0.46.3: Abwesenheit verständlicher (Typ-Labels, Grund-Verfügbarkeit, Bis folgt Von).

Erfundene Fixtures, kein echter HTTP-Request.
"""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from tests.test_abholung_helpers import FakeConfigEntry, NoNetworkSession, _child

const_mod = sys.modules["custom_components.lkos_kita.const"]
select_mod = sys.modules["custom_components.lkos_kita.select"]
date_mod = sys.modules["custom_components.lkos_kita.date"]
text_mod = sys.modules["custom_components.lkos_kita.text"]
button_mod = sys.modules["custom_components.lkos_kita.button"]
services_mod = sys.modules["custom_components.lkos_kita.services"]
api_mod = sys.modules["custom_components.lkos_kita.api"]
core_mod = sys.modules["homeassistant.core"]
restore_mod = sys.modules["homeassistant.helpers.restore_state"]
ServiceValidationError = sys.modules["homeassistant.exceptions"].ServiceValidationError

BASE = Path(const_mod.__file__).parent


def _json(rel):
    return json.loads((BASE / rel).read_text(encoding="utf-8"))


class FakeCoordinator:
    def __init__(self, client, children):
        self.client = client
        self.children = children


class Absence:
    def __init__(self, child=None):
        self.hass = core_mod.HomeAssistant()
        client = api_mod.LkosKitaApiClient(NoNetworkSession(), "user", "pass", session_token="tok")
        self.hass.config_entries._entries["entryA"] = FakeConfigEntry(
            "entryA", FakeCoordinator(client, [_child(99)]), data={"username": "user"}
        )
        kw = {"child": child} if child else {"legacy_child_name": "Max"}
        h = self.hass
        self.typ = select_mod.LkosKitaKrankmeldungTypSelect(h, "entryA", "user", **kw)
        self.grund = select_mod.LkosKitaKrankmeldungGrundSelect(h, "entryA", "user", **kw)
        self.von = date_mod.LkosKitaKrankmeldungVonDate(h, "entryA", "user", **kw)
        self.bis = date_mod.LkosKitaKrankmeldungBisDate(h, "entryA", "user", **kw)
        self.kommentar = text_mod.LkosKitaKrankmeldungKommentarText(h, "entryA", "user", **kw)
        self.button = button_mod.LkosKitaKrankmeldungDryRunButton("entryA", "user", **kw)
        self.button.hass = h
        for ent in (self.typ, self.grund, self.von, self.bis, self.kommentar):
            ent.hass = h
            ent._writes = 0
            ent.async_write_ha_state = (lambda e=ent: setattr(e, "_writes", e._writes + 1))


# ---------------------------------------------------------------- Typ-Labels


class TestTypLabels:
    @pytest.mark.parametrize(
        "rel,expected",
        [
            ("translations/de.json", {"Illness": "Krankheit", "DayOff": "Frei"}),
            ("strings.json", {"Illness": "Krankheit", "DayOff": "Frei"}),
            ("translations/en.json", {"Illness": "Illness", "DayOff": "Day off"}),
        ],
    )
    def test_state_translation_for_every_option(self, rel, expected):
        states = _json(rel)["entity"]["select"]["krankmeldung_typ"]["state"]
        assert states == expected
        assert set(states) == set(const_mod.KRANKMELDUNG_TYPE_OPTIONS)

    def test_option_keys_unchanged_and_translation_key_set(self):
        assert list(const_mod.KRANKMELDUNG_TYPE_OPTIONS) == ["Illness", "DayOff"]
        a = Absence()
        assert a.typ.options == ["Illness", "DayOff"]
        assert a.typ._attr_translation_key == "krankmeldung_typ"
        assert a.typ._attr_unique_id == "entryA_krankmeldung_typ"

    def test_grund_has_translation_key_and_all_states(self):
        a = Absence()
        assert a.grund._attr_translation_key == "krankmeldung_grund"
        assert a.grund._attr_unique_id == "entryA_krankmeldung_grund"
        for rel in ("translations/de.json", "translations/en.json", "strings.json"):
            states = _json(rel)["entity"]["select"]["krankmeldung_grund"]["state"]
            assert set(states) == set(const_mod.KRANKMELDUNG_CAUSE_OPTIONS), rel
        de = _json("translations/de.json")["entity"]["select"]["krankmeldung_grund"]["state"]
        assert all(k == v for k, v in de.items())


# ---------------------------------------------------------------- Grund verfügbar


class TestGrundAvailability:
    async def test_unavailable_for_dayoff_default(self):
        a = Absence()
        assert a.typ.current_option == "DayOff"
        assert a.grund.available is False

    async def test_available_for_illness(self):
        a = Absence()
        await a.typ.async_select_option("Illness")
        assert a.grund.available is True

    async def test_grund_state_rewritten_when_typ_changes(self):
        a = Absence()
        await a.grund.async_added_to_hass()
        before = a.grund._writes
        await a.typ.async_select_option("Illness")
        await a.typ.async_select_option("DayOff")
        assert a.grund._writes - before == 2

    async def test_restored_typ_informs_grund(self):
        a = Absence()
        await a.grund.async_added_to_hass()
        a.typ._mock_last_state = restore_mod.State("Illness")
        before = a.grund._writes
        await a.typ.async_added_to_hass()
        assert a.grund.available is True
        assert a.grund._writes > before

    async def test_without_typ_helper_available(self):
        hass = core_mod.HomeAssistant()
        grund = select_mod.LkosKitaKrankmeldungGrundSelect(hass, "entryB", "user", legacy_child_name="Max")
        assert grund.available is True

    async def test_other_child_typ_does_not_matter(self):
        a = Absence()
        lena = select_mod.LkosKitaKrankmeldungTypSelect(a.hass, "entryA", "user", child=_child(5, "Lena"))
        lena.async_write_ha_state = lambda: None
        await lena.async_select_option("Illness")
        assert a.grund.available is False


# ---------------------------------------------------------------- Bis folgt Von


class TestBisFollowsVon:
    async def test_bis_takes_von_when_earlier(self):
        a = Absence()
        target = date.today() + timedelta(days=5)
        await a.von.async_set_value(target)
        assert a.bis.native_value == target

    async def test_bis_kept_when_not_earlier(self):
        a = Absence()
        later = date.today() + timedelta(days=9)
        await a.bis.async_set_value(later)
        await a.von.async_set_value(date.today() + timedelta(days=3))
        assert a.bis.native_value == later

    async def test_equal_kept(self):
        a = Absence()
        day = date.today() + timedelta(days=1)
        await a.von.async_set_value(day)
        assert a.bis.native_value == day

    async def test_other_child_bis_untouched(self):
        a = Absence()
        lena_bis = date_mod.LkosKitaKrankmeldungBisDate(a.hass, "entryA", "user", child=_child(5, "Lena"))
        before = lena_bis.native_value
        await a.von.async_set_value(date.today() + timedelta(days=6))
        assert lena_bis.native_value == before

    async def test_button_rejects_bis_before_von_in_german(self):
        a = Absence()
        await a.von.async_set_value(date.today() + timedelta(days=2))
        a.bis._attr_native_value = date.today()  # z. B. per Automation direkt gesetzt
        with pytest.raises(ServiceValidationError, match="nicht vor Abwesend von"):
            await a.button.async_press()
        assert getattr(a.hass, "notifications", []) == []
