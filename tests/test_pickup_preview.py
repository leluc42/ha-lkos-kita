"""0.46.2: Vorschau-Sensor der Abholung (pickup_preview).

Erfundene Fixtures, kein echter HTTP-Request.
"""
import sys
from datetime import date, time as dtime

import pytest

from tests.test_abholung_helpers import Child, FakeConfigEntry, _child, _setup

sensor_mod = sys.modules["custom_components.lkos_kita.sensor"]
services_mod = sys.modules["custom_components.lkos_kita.services"]
const_mod = sys.modules["custom_components.lkos_kita.const"]

DAY = date(2026, 12, 22)


def _preview(hass, coord, child=None):
    kw = {"child": child} if child else {"legacy_child_name": "Max", "legacy_child_id": 99}
    ent = sensor_mod.LkosKitaPickupPreviewSensor(
        coord, sensor_mod.PICKUP_PREVIEW_DESCRIPTION, "user", "entryA", **kw
    )
    ent.hass = hass
    return ent


async def _filled(**over):
    hass, client, coord = _setup()
    ch = Child(hass, coord)
    await ch.datum.async_set_value(over.get("day", DAY))
    if over.get("person"):
        await ch.person.async_select_option(over["person"])
    if over.get("alternate"):
        await ch.person.async_select_option("other")  # 0.47.1: Freitext nur bei Andere Person
        await ch.freitext.async_set_value(over["alternate"])
    if over.get("arrive"):
        await ch.ankunft.async_set_value(over["arrive"])
    if over.get("leave"):
        await ch.abholzeit.async_set_value(over["leave"])
    if over.get("comment"):
        await ch.kommentar.async_set_value(over["comment"])
    return hass, coord, ch, _preview(hass, coord)


class TestDescription:
    def test_key_translation_group(self):
        desc = sensor_mod.PICKUP_PREVIEW_DESCRIPTION
        assert desc.key == "pickup_preview"
        assert desc.translation_key == "pickup_preview"
        assert desc.name == "Vorschau"
        assert const_mod.ENTITY_GROUPS["pickup_preview"] == "abholung"

    def test_one_per_child_with_stable_ids(self):
        import asyncio

        hass, _c, coord = _setup(children=[_child(99), _child(100, "Mia")])
        entry = FakeConfigEntry("entryA", coord, data={"username": "user"})
        added = []
        asyncio.run(sensor_mod.async_setup_entry(hass, entry, added.extend))
        ids = sorted(
            e._attr_unique_id for e in added if isinstance(e, sensor_mod.LkosKitaPickupPreviewSensor)
        )
        assert ids == ["entryA_100_pickup_preview", "entryA_pickup_preview"]


class TestText:
    async def test_person_times_comment(self):
        _h, _c, _ch, ent = await _filled(
            person="Erika Beispiel", arrive=dtime(8, 0), leave=dtime(15, 30), comment="Bitte klingeln"
        )
        assert ent.native_value == (
            "Abholung am 22.12.2026 durch Erika Beispiel, Bringzeit 08:00, "
            "Abholzeit 15:30, Kommentar: Bitte klingeln"
        )

    async def test_free_text(self):
        _h, _c, _ch, ent = await _filled(alternate="Oma Beispiel")
        assert ent.native_value == "Abholung am 22.12.2026 durch Oma Beispiel (Freitext)"

    async def test_payload_is_dry_run_body_without_proxy_id(self):
        _h, _c, _ch, ent = await _filled(person="Otto Muster", arrive=dtime(7, 45))
        payload = ent.extra_state_attributes["payload"]
        expected = services_mod._build_abholung_payload(DAY, 7002, None, None, "07:45", None)
        assert payload == {**expected, "ProxyId": services_mod.PROXY_ID_HIDDEN}
        assert "7002" not in str(ent.extra_state_attributes)
        assert "fehlend" not in ent.extra_state_attributes

    async def test_free_text_payload_proxy_zero(self):
        _h, _c, _ch, ent = await _filled(alternate="Oma Beispiel")
        assert ent.extra_state_attributes["payload"]["ProxyId"] == 0
        assert ent.extra_state_attributes["payload"]["Alternate"] == "Oma Beispiel"

    async def test_truncated_to_255_with_ellipsis(self):
        _h, _c, _ch, ent = await _filled(alternate="Oma Beispiel", comment="x" * 400)
        value = ent.native_value
        assert len(value) == 255
        assert value.endswith("…")
        assert len(ent.extra_state_attributes["payload"]["Comment"]) == 400


class TestIncomplete:
    async def test_without_person_and_free_text(self):
        _h, _c, _ch, ent = await _filled()
        assert ent.native_value == "unvollständig"
        assert ent.extra_state_attributes["fehlend"] == ["Abholperson"]
        assert "payload" not in ent.extra_state_attributes

    async def test_without_date(self):
        _h, _c, ch, ent = await _filled(alternate="Oma Beispiel")
        ch.datum._attr_native_value = None
        assert ent.native_value == "unvollständig"
        assert ent.extra_state_attributes["fehlend"] == ["Datum"]

    async def test_helpers_missing(self):
        hass, _c, coord = _setup()
        ent = _preview(hass, coord)
        assert ent.native_value == "unvollständig"
        assert ent.extra_state_attributes["fehlend"] == ["Datum", "Abholperson"]


class TestUpdates:
    async def test_writes_state_when_inputs_change(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        ent = _preview(hass, coord)
        await ent.async_added_to_hass()
        before = ent._write_count
        await ch.freitext.async_set_value("Oma Beispiel")
        await ch.ankunft.async_set_value(dtime(8, 0))
        await ch.kommentar.async_set_value("Hallo")
        await ch.person.async_select_option("Erika Beispiel")
        await ch.datum.async_set_value(DAY)
        assert ent._write_count - before == 5

    async def test_reset_after_dry_run_updates_preview(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        ent = _preview(hass, coord)
        await ent.async_added_to_hass()
        await ch.person.async_select_option("other")
        await ch.freitext.async_set_value("Oma Beispiel")
        assert ent.native_value.startswith("Abholung am")
        await ch.button.async_press()
        assert ent.native_value == "unvollständig"

    async def test_other_child_does_not_trigger(self):
        hass, _c, coord = _setup(children=[_child(99), _child(5, "Lena")])
        Child(hass, coord)
        other = Child(hass, coord, child=_child(5, "Lena"))
        ent = _preview(hass, coord)
        await ent.async_added_to_hass()
        before = ent._write_count
        await other.freitext.async_set_value("Nachbarin")
        assert ent._write_count == before

    async def test_listener_removed_with_entity(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        ent = _preview(hass, coord)
        await ent.async_added_to_hass()
        for cb in ent._on_remove_callbacks:
            cb()
        before = ent._write_count
        await ch.freitext.async_set_value("Oma Beispiel")
        assert ent._write_count == before


@pytest.mark.parametrize("lang", ["strings.json", "translations/de.json", "translations/en.json"])
def test_translation_name(lang):
    import json
    from pathlib import Path

    base = Path(const_mod.__file__).parent
    data = json.loads((base / lang).read_text(encoding="utf-8"))
    name = data["entity"]["sensor"]["pickup_preview"]["name"]
    assert name == ("Preview" if "en" in lang else "Vorschau")
