"""Tests for the Abholpersonen sensor (GET /users/{parentId}/GetPickupPersons).

Endpoint and fields per APK analysis (``VolleyFeedHandles.pickupPersons`` ->
``PickupPerson[]`` with ``id``, ``name``, ``ProfileImageId``), static, NOT
live-confirmed. The model has NO relationship field and (deliberately) the
sensor never exposes ids, image ids or contact data - only names.
"""
import json
import sys
from pathlib import Path

import aiohttp
import pytest
from aioresponses import aioresponses

from custom_components.lkos_kita.api import LkosKitaApiClient, LkosKitaApiError
from custom_components.lkos_kita.const import BASE_URL

sensor = sys.modules["custom_components.lkos_kita.sensor"]
pickups = sys.modules["custom_components.lkos_kita.pickups"]
coordinator_mod = sys.modules["custom_components.lkos_kita.coordinator"]

RAW = [
    {"id": 1, "name": "Erika Beispiel", "ProfileImageId": 11, "phone": "000", "Relation": "Oma"},
    {"id": 2, "name": "Max Muster", "ProfileImageId": 0},
]


@pytest.mark.asyncio
async def test_api_url_uses_parent_id():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "u", "p", session_token="tok")
        with aioresponses() as m:
            m.get(f"{BASE_URL}/users/42/GetPickupPersons", status=200, payload=RAW)
            assert await client.get_pickup_persons(42) == RAW


def test_normal_case_names_only():
    s = pickups.summarize_pickup_persons(RAW)
    assert s["count"] == 2
    assert s["persons"] == [{"name": "Erika Beispiel"}, {"name": "Max Muster"}]


def test_no_contact_data_or_ids_leak():
    dumped = json.dumps(pickups.summarize_pickup_persons(RAW))
    for forbidden in ("phone", "000", "ProfileImageId", "Relation", "Oma", '"id"'):
        assert forbidden not in dumped


def test_empty_list_is_zero():
    s = pickups.summarize_pickup_persons([])
    assert s == {"count": 0, "persons": []}


@pytest.mark.parametrize("raw", [None, {}, "x", 5])
def test_unexpected_shape_is_none(raw):
    assert pickups.summarize_pickup_persons(raw) is None


def test_missing_names_and_garbage_entries_skipped():
    s = pickups.summarize_pickup_persons([{}, None, "x", {"name": ""}, {"name": "  "}, {"name": "Ok"}])
    assert s["count"] == 1
    assert s["persons"] == [{"name": "Ok"}]


def test_long_name_shortened():
    s = pickups.summarize_pickup_persons([{"name": "x" * 500}])
    assert len(s["persons"][0]["name"]) <= 100


def test_sorted_persons_keep_api_order():
    s = pickups.summarize_pickup_persons([{"name": "Zora"}, {"name": "Anna"}])
    assert [p["name"] for p in s["persons"]] == ["Zora", "Anna"]


# --- Coordinator ------------------------------------------------------------------


class _Client:
    def __init__(self, result=None, exc=None):
        self.result, self.exc, self.calls = result, exc, []

    async def get_pickup_persons(self, user_id):
        self.calls.append(user_id)
        if self.exc:
            raise self.exc
        return self.result


def _coord(client, user_id=42):
    c = coordinator_mod.LkosKitaCoordinator.__new__(coordinator_mod.LkosKitaCoordinator)
    c.client = client
    c._user_id = user_id
    c._slow_cache = {}
    return c


@pytest.mark.asyncio
async def test_coordinator_fetches_once_per_hour_for_all_children():
    client = _Client(RAW)
    c = _coord(client)
    assert await c._fetch_pickup_persons() == RAW
    assert await c._fetch_pickup_persons() == RAW
    assert client.calls == [42]


@pytest.mark.asyncio
@pytest.mark.parametrize("exc", [LkosKitaApiError("403"), coordinator_mod.LkosKitaAuthError("401"), ValueError("x")])
async def test_coordinator_fail_open(exc):
    assert await _coord(_Client(exc=exc))._fetch_pickup_persons() is None


@pytest.mark.asyncio
async def test_coordinator_without_user_id_skips_call():
    client = _Client(RAW)
    assert await _coord(client, user_id=None)._fetch_pickup_persons() is None
    assert client.calls == []


# --- Sensor -------------------------------------------------------------------------


class _FakeCoordinator:
    def __init__(self, data):
        self.data = data
        self.last_update_success = True


def _sensor(raw, child=None):
    data = {"pickup_persons": raw} if child is None else {"children": {str(child["id"]): {"pickup_persons": raw}}}
    return sensor.LkosKitaPickupPersonsSensor(
        _FakeCoordinator(data), sensor.PICKUP_PERSONS_DESCRIPTION, "u@example.com", "entryA", child=child
    )


def test_sensor_registration_and_ids():
    assert sensor.PICKUP_PERSONS_DESCRIPTION.translation_key == "pickup_persons"
    assert (sensor.LkosKitaPickupPersonsSensor, sensor.PICKUP_PERSONS_DESCRIPTION) in sensor._EXTRA_PER_CHILD_ENTITIES
    assert _sensor(None)._attr_unique_id == "entryA_pickup_persons"


def test_sensor_state_and_attributes_legacy():
    s = _sensor(RAW)
    assert s.native_value == 2
    assert s.extra_state_attributes["persons"] == [{"name": "Erika Beispiel"}, {"name": "Max Muster"}]


def test_sensor_empty_is_zero():
    assert _sensor([]).native_value == 0


@pytest.mark.parametrize("raw", [None, {}, "x"])
def test_sensor_failure_is_unknown(raw):
    s = _sensor(raw)
    assert s.native_value is None
    assert s.extra_state_attributes == {}


def test_sensor_additional_child():
    child = {"id": 100, "institution_id": 3, "name": "Mia"}
    assert _sensor(RAW, child=child).native_value == 2


def test_translation_files_have_name():
    for p in ("strings.json", "translations/de.json", "translations/en.json"):
        f = Path(sensor.__file__).parent / p
        assert json.loads(f.read_text(encoding="utf-8"))["entity"]["sensor"]["pickup_persons"]["name"]


# --- Namen-Sensor (0.40.0) --------------------------------------------------------


def _names_sensor(raw, child=None):
    data = {"pickup_persons": raw} if child is None else {"children": {str(child["id"]): {"pickup_persons": raw}}}
    return sensor.LkosKitaPickupPersonNamesSensor(
        _FakeCoordinator(data), sensor.PICKUP_PERSON_NAMES_DESCRIPTION, "u@example.com", "entryA", child=child
    )


def test_names_sensor_registration_and_unique_id():
    d = sensor.PICKUP_PERSON_NAMES_DESCRIPTION
    assert d.key == "pickup_person_names"
    assert d.translation_key == "pickup_person_names"
    assert d.icon == "mdi:account-details"
    assert (sensor.LkosKitaPickupPersonNamesSensor, d) in sensor._EXTRA_PER_CHILD_ENTITIES
    assert _names_sensor(None)._attr_unique_id == "entryA_pickup_person_names"
    child = {"id": 100, "institution_id": 3, "name": "Mia"}
    assert _names_sensor(RAW, child=child)._attr_unique_id == "entryA_100_pickup_person_names"


def test_names_two_persons():
    s = _names_sensor(RAW)
    assert s.native_value == "Erika Beispiel, Max Muster"
    assert s.extra_state_attributes == {"names": ["Erika Beispiel", "Max Muster"]}


def test_names_one_person():
    s = _names_sensor([{"Name": "Anna Beispiel"}])
    assert s.native_value == "Anna Beispiel"
    assert s.extra_state_attributes == {"names": ["Anna Beispiel"]}


@pytest.mark.parametrize("raw", [[], None, {}, "x"])
def test_names_empty_or_missing_is_keine(raw):
    s = _names_sensor(raw)
    assert s.native_value == "keine"
    assert s.extra_state_attributes == {"names": []}


def test_names_missing_coordinator_data():
    s = sensor.LkosKitaPickupPersonNamesSensor(
        _FakeCoordinator(None), sensor.PICKUP_PERSON_NAMES_DESCRIPTION, "u@example.com", "entryA"
    )
    assert s.native_value == "keine"


def test_names_case_insensitive_fields():
    s = _names_sensor([{"NAME": "Anna Beispiel", "Id": 1}, {"name": "Bernd Muster"}])
    assert s.native_value == "Anna Beispiel, Bernd Muster"


def test_names_long_list_truncated_with_ellipsis():
    raw = [{"name": f"Person Nummer {i:03d} Beispiel"} for i in range(40)]
    s = _names_sensor(raw)
    assert len(s.native_value) <= 255
    assert s.native_value.endswith("\u2026")
    assert len(s.extra_state_attributes["names"]) == 40


def test_names_exactly_255_not_truncated():
    raw = [{"name": "a" * 100}, {"name": "b" * 100}, {"name": "c" * 51}]
    assert len(_names_sensor(raw).native_value) == 255
    assert not _names_sensor(raw).native_value.endswith("\u2026")


def test_names_no_ids_in_attributes():
    dumped = json.dumps(_names_sensor(RAW).extra_state_attributes)
    for forbidden in ("ProfileImageId", "phone", "Relation", "id"):
        assert forbidden not in dumped.replace("names", "")


def test_existing_sensor_unchanged_plus_names_text():
    s = _sensor(RAW)
    assert s.native_value == 2
    assert s._attr_unique_id == "entryA_pickup_persons"
    assert s.extra_state_attributes == {
        "persons": [{"name": "Erika Beispiel"}, {"name": "Max Muster"}],
        "names_text": "Erika Beispiel, Max Muster",
    }


def test_existing_sensor_names_text_truncated():
    raw = [{"name": f"Person Nummer {i:03d} Beispiel"} for i in range(40)]
    text = _sensor(raw).extra_state_attributes["names_text"]
    assert len(text) <= 255 and text.endswith("\u2026")


def test_existing_sensor_failure_still_empty_attrs():
    assert _sensor(None).extra_state_attributes == {}


def test_names_translation_keys():
    for p in ("strings.json", "translations/de.json", "translations/en.json"):
        f = Path(sensor.__file__).parent / p
        assert json.loads(f.read_text(encoding="utf-8"))["entity"]["sensor"]["pickup_person_names"]["name"]
    en = json.loads((Path(sensor.__file__).parent / "translations/en.json").read_text(encoding="utf-8"))
    assert en["entity"]["sensor"]["pickup_person_names"]["name"] == "Pickup person names"
