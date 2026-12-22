"""Absence-Detail-Fallback: GET /absence/{id} (NICHT live bestätigt). Alle Daten erfunden."""
import logging
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import aiohttp
import pytest
from aioresponses import aioresponses

from custom_components.lkos_kita.api import LkosKitaApiClient, LkosKitaApiError
from custom_components.lkos_kita.const import BASE_URL

absences = sys.modules["custom_components.lkos_kita.absences"]
calendar_mod = sys.modules["custom_components.lkos_kita.calendar"]
coordinator_mod = sys.modules["custom_components.lkos_kita.coordinator"]
dt_util = sys.modules["homeassistant.util.dt"]

CHILD = 5


@pytest.fixture(autouse=True)
def berlin_tz(monkeypatch):
    monkeypatch.setattr(dt_util, "DEFAULT_TIME_ZONE", ZoneInfo("Europe/Berlin"))


# --- api.get_absence -------------------------------------------------------------


@pytest.mark.asyncio
async def test_api_get_absence_requests_absence_path():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "u@example.com", "pw")
        client._session_token = "tok"
        with aioresponses() as m:
            m.get(f"{BASE_URL}/absence/900", payload={"Id": 900, "Cause": "Husten"})
            data = await client.get_absence(900)
    assert data == {"Id": 900, "Cause": "Husten"}


# --- extract_detail --------------------------------------------------------------


def test_extract_plain_cause_comment():
    assert absences.extract_detail({"Cause": "Husten", "Comment": "Arzt"}, CHILD) == {
        "Cause": "Husten", "Comment": "Arzt"}


def test_extract_case_insensitive_and_alternative_keys():
    out = absences.extract_detail({"cause": "Grippe", "COMMENT": "ok"}, CHILD)
    assert out == {"Cause": "Grippe", "Comment": "ok"}
    out = absences.extract_detail({"Reason": "Asthma", "Note": "n"}, CHILD)
    assert out == {"Cause": "Asthma", "Comment": "n"}


def test_extract_cause_enum_name_is_translated_to_german():
    assert absences.extract_detail({"Cause": "Diarrhea"}, CHILD)["Cause"] == "Durchfall"
    assert absences.extract_detail({"Cause": "diarrhea_vomiting"}, CHILD)["Cause"] == "Durchfall + Erbrechen"
    assert absences.extract_detail({"Cause": "SoreThroat"}, CHILD)["Cause"] == "Halsentzündung"


def test_extract_unknown_cause_kept_verbatim():
    assert absences.extract_detail({"Cause": "Zahnen"}, CHILD)["Cause"] == "Zahnen"


def test_extract_cause_as_dict():
    assert absences.extract_detail({"Cause": {"Name": "Windpocken"}}, CHILD)["Cause"] == "Windpocken"


def test_extract_list_with_one_dict():
    assert absences.extract_detail([{"Cause": "Asthma"}], CHILD) == {"Cause": "Asthma"}


@pytest.mark.parametrize("raw", [None, [], {}, "x", 5, [{"Cause": "A"}, {"Cause": "B"}], {"Cause": "", "Comment": None}])
def test_extract_garbage_or_empty_gives_empty(raw):
    assert absences.extract_detail(raw, CHILD) == {}


def test_extract_rejects_other_childs_record():
    assert absences.extract_detail({"UserId": 999, "Cause": "Asthma"}, CHILD) == {}
    assert absences.extract_detail({"UserId": CHILD, "Cause": "Asthma"}, CHILD) == {"Cause": "Asthma"}


def test_detail_candidate_ids_id_first_then_type_id():
    assert absences.detail_candidate_ids({"Id": 900, "AbsenceTypeId": 2}) == ["900", "2"]
    assert absences.detail_candidate_ids({"AbsenceTypeId": 2}) == ["2"]
    assert absences.detail_candidate_ids({"Id": 3, "AbsenceTypeId": 3}) == ["3"]
    assert absences.detail_candidate_ids({}) == []


def test_apply_detail_never_overwrites():
    item = {"Id": 1, "Cause": "Vorhanden"}
    out = absences.apply_detail(item, {"Cause": "Neu", "Comment": "K"})
    assert out == {"Id": 1, "Cause": "Vorhanden", "Comment": "K"}
    assert item == {"Id": 1, "Cause": "Vorhanden"}


# --- Coordinator + Kalender ------------------------------------------------------


def _item(id_="900", type_="Illness", type_id=2, start="2026-12-16T00:00:00", end="2026-12-16T23:59:59"):
    return {"Id": id_, "ItemType": "Absence", "AbsenceType": type_, "AbsenceTypeId": type_id,
            "StartDate": start, "EndDate": end, "Recipients": [{"Id": CHILD, "Name": "Kind Beispiel"}]}


class _Client:
    def __init__(self, items, detail=None, hist=None):
        self.items, self.detail, self.hist = items, detail or {}, hist or {}
        self.session_token = "tok"
        self.detail_calls = []

    async def get_calendar_items(self, start, end):
        return self.items

    async def get_absence_history(self, child_id, absence_type):
        return self.hist.get(absence_type, [])

    async def get_absence(self, absence_id):
        self.detail_calls.append(str(absence_id))
        res = self.detail.get(str(absence_id))
        if isinstance(res, Exception):
            raise res
        return res


def _entity(client):
    c = coordinator_mod.LkosKitaCoordinator.__new__(coordinator_mod.LkosKitaCoordinator)
    c.hass = None
    c.client = client
    c._slow_cache = {}
    c._children = [{"id": CHILD, "institution_id": 1, "name": "Kind Beispiel"}]
    return calendar_mod.LkosKitaCalendar(c, "u@example.com", "entry1", legacy_child_name="Kind Beispiel"), c


def _wrap(*items):
    return [{"Day": "2026-12-16T00:00:00", "CalendarItems": list(items)}]


def _window():
    return datetime(2026, 12, 1), datetime(2026, 12, 31)


@pytest.mark.asyncio
async def test_empty_history_falls_back_to_detail_by_id():
    client = _Client(_wrap(_item()), detail={"900": {"Cause": "Husten", "Comment": "Arzt"}})
    entity, _ = _entity(client)
    events = await entity.async_get_events(None, *_window())
    assert events[0].summary == "Abwesend: Krankheit (Husten)"
    assert "Kommentar: Arzt" in events[0].description
    assert client.detail_calls == ["900"]


@pytest.mark.asyncio
async def test_history_hit_means_no_detail_request():
    hist = [{"Id": 900, "Cause": "Husten", "Comment": "Arzt", "FirstAbsentDay": "2026-12-16T00:00:00",
             "LastAbsentDay": "2026-12-16T00:00:00"}]
    client = _Client(_wrap(_item()), hist={"Illness": hist})
    entity, _ = _entity(client)
    events = await entity.async_get_events(None, *_window())
    assert events[0].summary == "Abwesend: Krankheit (Husten)"
    assert client.detail_calls == []


@pytest.mark.asyncio
async def test_empty_id_response_falls_back_to_absence_type_id():
    client = _Client(_wrap(_item()), detail={"900": [], "2": {"Cause": "Grippe"}})
    entity, _ = _entity(client)
    events = await entity.async_get_events(None, *_window())
    assert events[0].summary == "Abwesend: Krankheit (Grippe)"
    assert client.detail_calls == ["900", "2"]


@pytest.mark.asyncio
async def test_404_on_id_falls_back_to_absence_type_id():
    client = _Client(_wrap(_item()), detail={"900": LkosKitaApiError("nf", status_code=404), "2": {"Cause": "Asthma"}})
    entity, _ = _entity(client)
    events = await entity.async_get_events(None, *_window())
    assert events[0].summary == "Abwesend: Krankheit (Asthma)"


@pytest.mark.asyncio
async def test_multiday_same_id_fetched_once_and_cached_across_requests():
    items = _wrap(_item(start="2026-12-16T00:00:00", end="2026-12-16T23:59:59"),
                  _item(start="2026-12-17T00:00:00", end="2026-12-17T23:59:59"))
    client = _Client(items, detail={"900": {"Cause": "Husten"}})
    entity, _ = _entity(client)
    events = await entity.async_get_events(None, *_window())
    assert [e.summary for e in events] == ["Abwesend: Krankheit (Husten)"] * 2
    await entity.async_get_events(None, *_window())
    assert client.detail_calls == ["900"]


@pytest.mark.asyncio
async def test_failure_is_negative_cached_and_event_still_returned():
    err = LkosKitaApiError("boom", status_code=500)
    client = _Client(_wrap(_item()), detail={"900": err, "2": err})
    entity, _ = _entity(client)
    for _ in range(2):
        events = await entity.async_get_events(None, *_window())
        assert [e.summary for e in events] == ["Abwesend: Krankheit"]
    assert client.detail_calls == ["900", "2"]  # zweite Anfrage: kein erneuter Abruf


@pytest.mark.asyncio
async def test_max_ten_detail_lookups_per_calendar_request():
    items = _wrap(*[_item(id_=str(1000 + i), type_id=2) for i in range(15)])
    client = _Client(items, detail={str(1000 + i): {"Cause": "Husten"} for i in range(15)})
    entity, _ = _entity(client)
    events = await entity.async_get_events(None, *_window())
    assert len(client.detail_calls) == 10
    assert sum("Husten" in e.summary for e in events) == 10
    assert len(events) == 15


@pytest.mark.asyncio
async def test_other_childs_detail_is_not_used():
    client = _Client(_wrap(_item()), detail={"900": {"UserId": 999, "Cause": "Husten"}, "2": {"UserId": 999, "Cause": "X"}})
    entity, _ = _entity(client)
    events = await entity.async_get_events(None, *_window())
    assert events[0].summary == "Abwesend: Krankheit"


@pytest.mark.asyncio
async def test_debug_log_has_structure_only(caplog):
    client = _Client(_wrap(_item()), detail={"900": {"Cause": "GeheimerGrund", "Comment": "GeheimerKommentar"}})
    entity, _ = _entity(client)
    with caplog.at_level(logging.DEBUG):
        await entity.async_get_events(None, *_window())
    text = caplog.text
    assert "Absence detail response structure" in text
    assert "Cause" in text and "Comment" in text  # Schlüsselnamen
    assert "GeheimerGrund" not in text and "GeheimerKommentar" not in text
