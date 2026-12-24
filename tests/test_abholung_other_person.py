"""0.47.1: Abholung vereinfacht - "Andere Person" schaltet den Freitext frei.

Erfundene Fixtures, DRY RUN (NoNetworkSession verbietet jeden Request).
"""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from tests.test_abholung_helpers import (
    PERSONS,
    Child,
    ServiceValidationError,
    _child,
    _dry,
    _setup,
    _tomorrow,
)
from tests.test_pickup_preview import _preview

const_mod = sys.modules["custom_components.lkos_kita.const"]
services_mod = sys.modules["custom_components.lkos_kita.services"]
core_mod = sys.modules["homeassistant.core"]

OTHER = const_mod.ABHOLUNG_OTHER_PERSON
NO_PERSON = const_mod.ABHOLUNG_NO_PERSON
BASE = Path(const_mod.__file__).parent


def test_other_key_is_lowercase_technical():
    assert OTHER == "other"


class TestOptions:
    def test_other_is_last_option(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        assert ch.person.options == [NO_PERSON, "Erika Beispiel", "Otto Muster", OTHER]

    @pytest.mark.parametrize("raw", [None, [], "kaputt"])
    def test_fail_open_still_offers_other(self, raw):
        hass, _c, coord = _setup(persons=raw)
        assert Child(hass, coord).person.options == [NO_PERSON, OTHER]

    def test_person_named_like_key_not_duplicated(self):
        hass, _c, coord = _setup(persons=[{"id": 1, "name": "other"}])
        assert Child(hass, coord).person.options == [NO_PERSON, OTHER]

    async def test_other_survives_list_refresh(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        ch.person.hass = hass
        await ch.person.async_added_to_hass()
        await ch.person.async_select_option(OTHER)
        coord.persons = []
        for listener in coord.listeners:
            listener()
        assert ch.person.current_option == OTHER

    @pytest.mark.parametrize(
        "lang,label",
        [("strings.json", "Andere Person"), ("translations/de.json", "Andere Person"), ("translations/en.json", "Other person")],
    )
    def test_state_translation(self, lang, label):
        data = json.loads((BASE / lang).read_text(encoding="utf-8"))
        assert data["entity"]["select"]["abholung_person"]["state"][OTHER] == label


class TestAvailability:
    def test_freitext_unavailable_by_default(self):
        hass, _c, coord = _setup()
        assert Child(hass, coord).freitext.available is False

    async def test_freitext_available_only_with_other(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        await ch.person.async_select_option(OTHER)
        assert ch.freitext.available is True
        await ch.person.async_select_option("Erika Beispiel")
        assert ch.freitext.available is False

    async def test_freitext_rewrites_state_when_person_changes(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        ch.freitext.hass = hass
        writes = []
        ch.freitext.async_write_ha_state = lambda: writes.append(1)
        await ch.freitext.async_added_to_hass()
        await ch.person.async_select_option(OTHER)
        assert writes

    async def test_multichild_other_only_affects_own_child(self):
        hass, _c, coord = _setup(children=[_child(99), _child(5, "Lena")])
        a = Child(hass, coord)
        b = Child(hass, coord, child=_child(5, "Lena"))
        await b.person.async_select_option(OTHER)
        assert b.freitext.available is True
        assert a.freitext.available is False


class TestPreview:
    async def test_other_with_text(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        await ch.person.async_select_option(OTHER)
        await ch.freitext.async_set_value("Oma Beispiel")
        ent = _preview(hass, coord)
        assert ent.native_value.endswith("durch Oma Beispiel (Freitext)")
        assert ent.extra_state_attributes["payload"]["Alternate"] == "Oma Beispiel"

    async def test_other_without_text_incomplete(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        await ch.person.async_select_option(OTHER)
        ent = _preview(hass, coord)
        assert ent.native_value == "unvollständig"
        assert ent.extra_state_attributes["fehlend"] == ["Freitext"]

    async def test_text_ignored_without_other(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        await ch.freitext.async_set_value("Oma Beispiel")
        ent = _preview(hass, coord)
        assert ent.native_value == "unvollständig"
        assert ent.extra_state_attributes["fehlend"] == ["Abholperson"]

    async def test_text_ignored_for_named_person(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        await ch.freitext.async_set_value("Oma Beispiel")
        await ch.person.async_select_option("Otto Muster")
        ent = _preview(hass, coord)
        assert "Oma" not in ent.native_value
        assert "Alternate" not in ent.extra_state_attributes["payload"]


class TestButton:
    async def test_other_with_text_sends_alternate(self, monkeypatch):
        hass, client, coord = _setup()
        bodies = []
        original = client.build_request_preview
        monkeypatch.setattr(
            client,
            "build_request_preview",
            lambda m, p, json_body=None, params=None: bodies.append(json_body)
            or original(m, p, json_body=json_body, params=params),
        )
        ch = Child(hass, coord)
        await ch.person.async_select_option(OTHER)
        await ch.freitext.async_set_value("Oma Beispiel")
        await ch.button.async_press()
        assert bodies[0]["Alternate"] == "Oma Beispiel" and bodies[0]["ProxyId"] == 0
        assert ch.person.current_option == NO_PERSON and ch.freitext.native_value == ""

    async def test_other_without_text_german_error(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        await ch.person.async_select_option(OTHER)
        with pytest.raises(ServiceValidationError, match="Freitext"):
            await ch.button.async_press()
        assert ch.person.current_option == OTHER
        assert getattr(hass, "notifications", []) == []

    async def test_named_person_ignores_leftover_text(self, monkeypatch):
        hass, client, coord = _setup()
        bodies = []
        original = client.build_request_preview
        monkeypatch.setattr(
            client,
            "build_request_preview",
            lambda m, p, json_body=None, params=None: bodies.append(json_body)
            or original(m, p, json_body=json_body, params=params),
        )
        ch = Child(hass, coord)
        await ch.freitext.async_set_value("Oma Beispiel")
        await ch.person.async_select_option("Erika Beispiel")
        await ch.button.async_press()
        assert bodies[0]["ProxyId"] == 7001 and "Alternate" not in bodies[0]

    async def test_no_person_with_leftover_text_rejected(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        await ch.freitext.async_set_value("Oma Beispiel")
        with pytest.raises(ServiceValidationError):
            await ch.button.async_press()


class TestService:
    async def test_other_with_text_ok(self):
        hass, _c, _co = _setup()
        await _dry(hass, person=OTHER, alternate="Oma Beispiel")
        assert len(hass.notifications) == 1

    @pytest.mark.parametrize("person", [OTHER, "Andere Person"])
    async def test_other_without_text_error(self, person):
        hass, _c, _co = _setup()
        with pytest.raises(ServiceValidationError, match="Freitext"):
            await _dry(hass, person=person, alternate=None)

    async def test_old_call_only_text_still_valid(self):
        hass, _c, _co = _setup()
        await _dry(hass, person=None, alternate="Oma Beispiel")
        assert len(hass.notifications) == 1

    def test_form_description_mentions_other_person(self):
        text = (BASE / "services.yaml").read_text(encoding="utf-8")
        block = text.split("alternate:", 1)[1].split("arrive:", 1)[0]
        assert "nur bei anderer Person" in block
        for lang in ("strings.json", "translations/de.json"):
            data = json.loads((BASE / lang).read_text(encoding="utf-8"))
            desc = data["services"]["abholung_dry_run"]["fields"]["alternate"]["description"]
            assert "nur bei anderer Person" in desc
