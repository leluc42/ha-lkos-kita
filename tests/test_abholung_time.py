"""0.46.1: Bringzeit/Abholzeit als time-Entities, Registry-Bereinigung der alten text-Entities.

Erfundene Fixtures, kein echter HTTP-Request (Dry-Run).
"""
import logging
import sys
from datetime import date, datetime, time as dtime

import pytest

from tests.test_abholung_helpers import FakeConfigEntry, _child, _setup

const_mod = sys.modules["custom_components.lkos_kita.const"]
entity_mod = sys.modules["custom_components.lkos_kita.entity"]
text_mod = sys.modules["custom_components.lkos_kita.text"]
button_mod = sys.modules["custom_components.lkos_kita.button"]
init_mod = sys.modules["custom_components.lkos_kita.__init__"]
er_mod = sys.modules["homeassistant.helpers.entity_registry"]


def _time_mod():
    return sys.modules["custom_components.lkos_kita.time"]


def test_time_platform_registered():
    assert "time" in const_mod.PLATFORMS
    assert "time" in sys.modules["custom_components.lkos_kita.time"].__name__


async def _setup_time(children):
    hass, _c, coord = _setup(children=children)
    entry = FakeConfigEntry("entryA", coord, data={"username": "user"})
    added = []
    await _time_mod().async_setup_entry(hass, entry, added.extend)
    return hass, coord, entry, added


class TestEntities:
    async def test_two_time_entities_per_child(self):
        _h, _co, _e, added = await _setup_time([_child(99), _child(100, "Mia")])
        assert len(added) == 4
        assert sorted(e._attr_unique_id for e in added) == [
            "entryA_100_abholung_abholzeit_time",
            "entryA_100_abholung_ankunft_time",
            "entryA_abholung_abholzeit_time",
            "entryA_abholung_ankunft_time",
        ]

    async def test_names_translation_keys_and_group(self):
        _h, _co, _e, added = await _setup_time([_child(99)])
        by_key = {e.entity_description.key: e for e in added}
        assert by_key["abholung_ankunft"].entity_description.name == "Bringzeit"
        assert by_key["abholung_abholzeit"].entity_description.name == "Abholzeit"
        assert by_key["abholung_ankunft"]._attr_translation_key == "abholung_ankunft"
        for ent in added:
            ident = next(iter(ent._attr_device_info["identifiers"]))
            assert ident == ("lkos_kita", "99_abholung")

    async def test_set_and_read_value(self):
        hass, _co, _e, added = await _setup_time([_child(99)])
        ent = added[0]
        ent.hass = hass
        await ent.async_set_value(dtime(7, 45))
        assert ent.native_value == dtime(7, 45)

    async def test_text_platform_no_longer_creates_time_texts(self):
        hass, _c, coord = _setup(children=[_child(99), _child(100, "Mia")])
        entry = FakeConfigEntry("entryA", coord, data={"username": "user"})
        added = []
        await text_mod.async_setup_entry(hass, entry, added.extend)
        keys = {e.entity_description.key for e in added}
        assert "abholung_ankunft" not in keys and "abholung_abholzeit" not in keys
        assert not hasattr(text_mod, "LkosKitaAbholungAnkunftText")


class TestButtonUsesTimeEntities:
    async def test_body_uses_time_values(self, monkeypatch):
        from tests.test_abholung_helpers import Child

        hass, client, coord = _setup()
        ch = Child(hass, coord)
        assert isinstance(ch.ankunft, _time_mod().LkosKitaAbholungBringzeitTime)
        bodies = []
        original = client.build_request_preview

        def spy(method, path, json_body=None, params=None):
            bodies.append(json_body)
            return original(method, path, json_body=json_body, params=params)

        monkeypatch.setattr(client, "build_request_preview", spy)
        await ch.person.async_select_option("other")  # 0.47.1
        await ch.freitext.async_set_value("Oma Beispiel")
        await ch.ankunft.async_set_value(dtime(8, 5))
        await ch.abholzeit.async_set_value(dtime(15, 30))
        await ch.button.async_press()
        day = date.today().isoformat()
        assert bodies[0]["Arrive"] == f"{day}T08:05:00"
        assert bodies[0]["Leave"] == f"{day}T15:30:00"
        assert ch.ankunft.native_value is None and ch.abholzeit.native_value is None


# ---------------------------------------------------------------- registry cleanup


def _registry(hass, entries):
    reg = er_mod.FakeEntityRegistry()
    for (domain, uid), entity_id in entries.items():
        reg.add(domain, "lkos_kita", uid, entity_id)
    hass.entity_registry = reg
    return reg


OTHER = {
    ("text", "entryA_abholung_freitext"): "text.max_abholung_freitext",
    ("text", "entryA_abholung_kommentar"): "text.max_abholung_kommentar",
    ("text", "entryA_krankmeldung_kommentar"): "text.max_abwesenheit_kommentar",
    ("time", "entryA_abholung_ankunft_time"): "time.max_abholung_bringzeit",
    ("sensor", "entryA_abholung_ankunft"): "sensor.fremd_gleiche_uid",
}


class TestRegistryCleanup:
    def _entry(self, children):
        _h, _c, coord = _setup(children=children)
        return _h, FakeConfigEntry("entryA", coord, data={"username": "user"})

    def test_removes_only_the_two_old_text_entries(self, caplog):
        hass, entry = self._entry([_child(99)])
        reg = _registry(
            hass,
            {
                **OTHER,
                ("text", "entryA_abholung_ankunft"): "text.max_abholung_bringzeit",
                ("text", "entryA_abholung_abholzeit"): "text.max_abholung_abholzeit",
            },
        )
        reg.add("text", "andere_integration", "entryA_abholung_ankunft", "text.fremd")
        with caplog.at_level(logging.INFO):
            removed = entity_mod.async_remove_legacy_time_texts(hass, entry)
        assert sorted(removed) == ["text.max_abholung_abholzeit", "text.max_abholung_bringzeit"]
        assert sorted(reg.removed) == sorted(removed)
        assert set(reg.entity_ids()) == set(OTHER.values()) | {"text.fremd"}
        assert "text.max_abholung_bringzeit" in caplog.text

    def test_idempotent(self):
        hass, entry = self._entry([_child(99)])
        reg = _registry(hass, {("text", "entryA_abholung_ankunft"): "text.max_abholung_bringzeit"})
        assert entity_mod.async_remove_legacy_time_texts(hass, entry) == ["text.max_abholung_bringzeit"]
        assert entity_mod.async_remove_legacy_time_texts(hass, entry) == []
        assert reg.removed == ["text.max_abholung_bringzeit"]

    def test_multichild(self):
        hass, entry = self._entry([_child(99), _child(100, "Mia")])
        reg = _registry(
            hass,
            {
                ("text", "entryA_abholung_ankunft"): "text.max_abholung_bringzeit",
                ("text", "entryA_abholung_abholzeit"): "text.max_abholung_abholzeit",
                ("text", "entryA_100_abholung_ankunft"): "text.mia_abholung_bringzeit",
                ("text", "entryA_100_abholung_abholzeit"): "text.mia_abholung_abholzeit",
                ("text", "entryA_100_abholung_freitext"): "text.mia_abholung_freitext",
            },
        )
        removed = entity_mod.async_remove_legacy_time_texts(hass, entry)
        assert len(removed) == 4
        assert reg.entity_ids() == ["text.mia_abholung_freitext"]

    def test_no_children_does_nothing(self):
        hass, entry = self._entry([_child(99)])
        entry.runtime_data._children = []
        reg = _registry(hass, {("text", "entryA_abholung_ankunft"): "text.max_abholung_bringzeit"})
        assert entity_mod.async_remove_legacy_time_texts(hass, entry) == []
        assert reg.removed == []

    def test_called_from_setup_entry(self):
        import inspect

        src = inspect.getsource(init_mod.async_setup_entry)
        assert "async_remove_legacy_time_texts(hass, entry)" in src
