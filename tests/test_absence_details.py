"""Tests for Grund/Kommentar im Kalender (Absence-Historie -> Kalender-Item).

Endpoint per APK analysis (static, NOT live-confirmed):
GET /users/{childId}/absence?type=Illness|DayOff -> ``Illness[]`` with
``Id``, ``Type``, ``Cause``, ``Comment``, ``FirstAbsentDay``,
``LastAbsentDay``, ``UserId``. The calendar Absence item has neither Cause
nor Comment. All data below is invented.
"""
import copy
import sys
from datetime import date, datetime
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


def _item(id_="900", type_="Illness", start="2026-12-16T00:00:00", end="2026-12-17T00:00:00", child=CHILD):
    return {
        "Id": id_,
        "ItemType": "Absence",
        "AbsenceType": type_,
        "StartDate": start,
        "EndDate": end,
        "Recipients": [{"Id": child, "Name": "Kind Beispiel"}],
    }


def _hist(id_=900, type_="Illness", first="2026-12-16T00:00:00", last="2026-12-17T00:00:00", cause="Husten", comment="Arzttermin", user=CHILD):
    return {
        "Id": id_, "Type": type_, "Cause": cause, "Comment": comment,
        "FirstAbsentDay": first, "LastAbsentDay": last, "UserId": user,
    }


# --- merge_absence_details -------------------------------------------------------


def test_match_by_id():
    items = [_item("900")]
    out = absences.merge_absence_details(items, {"Illness": [_hist(900)]}, CHILD)
    assert out[0]["Cause"] == "Husten"
    assert out[0]["Comment"] == "Arzttermin"


def test_input_is_not_mutated():
    items = [_item("900")]
    snapshot = copy.deepcopy(items)
    absences.merge_absence_details(items, {"Illness": [_hist(900)]}, CHILD)
    assert items == snapshot


def test_fallback_by_child_start_date_and_type_when_ids_differ():
    items = [_item("Abs-77")]
    out = absences.merge_absence_details(items, {"Illness": [_hist(1234)]}, CHILD)
    assert out[0]["Cause"] == "Husten"


def test_fallback_needs_matching_type():
    items = [_item("x", type_="DayOff")]
    out = absences.merge_absence_details(items, {"Illness": [_hist(1234)]}, CHILD)
    assert "Cause" not in out[0]


def test_fallback_needs_matching_child_recipient():
    items = [_item("x", child=999)]
    out = absences.merge_absence_details(items, {"Illness": [_hist(1234)]}, CHILD)
    assert "Cause" not in out[0]


def test_fallback_without_recipients_does_not_merge():
    item = _item("x")
    del item["Recipients"]
    assert "Cause" not in absences.merge_absence_details([item], {"Illness": [_hist(1234)]}, CHILD)[0]


def test_no_match_leaves_item_untouched():
    items = [_item("900", start="2026-12-20T00:00:00", end="2026-12-21T00:00:00")]
    out = absences.merge_absence_details(items, {"Illness": [_hist(1)]}, CHILD)
    assert out == items


def test_ambiguous_fallback_does_not_merge():
    hist = [_hist(1, cause="A"), _hist(2, cause="B")]
    out = absences.merge_absence_details([_item("x")], {"Illness": hist}, CHILD)
    assert "Cause" not in out[0]


def test_ambiguous_duplicate_ids_do_not_merge():
    hist = [_hist(900, cause="A"), _hist(900, cause="B")]
    out = absences.merge_absence_details([_item("900")], {"Illness": hist}, CHILD)
    assert "Cause" not in out[0]


def test_multiple_absences_each_get_own_details():
    items = [
        _item("1", start="2026-12-14T00:00:00", end="2026-12-14T23:59:59"),
        _item("2", start="2026-12-21T00:00:00", end="2026-12-22T00:00:00"),
    ]
    hist = [
        _hist(1, first="2026-12-14T00:00:00", last="2026-12-14T00:00:00", cause="Fieber", comment=""),
        _hist(2, first="2026-12-21T00:00:00", last="2026-12-22T00:00:00", cause="Schnupfen", comment="k"),
    ]
    out = absences.merge_absence_details(items, {"Illness": hist}, CHILD)
    assert [i["Cause"] for i in out] == ["Fieber", "Schnupfen"]
    assert "Comment" not in out[0]  # empty comment is not merged
    assert out[1]["Comment"] == "k"


def test_multi_day_absence_split_into_daily_items_matches_by_containment():
    items = [_item("a", start="2026-12-17T00:00:00", end="2026-12-17T23:59:59")]
    hist = [_hist(5, first="2026-12-16T00:00:00", last="2026-12-18T00:00:00")]
    assert absences.merge_absence_details(items, {"Illness": hist}, CHILD)[0]["Cause"] == "Husten"


def test_dayoff_comment_only():
    items = [_item("3", type_="DayOff")]
    hist = {"DayOff": [_hist(3, type_="DayOff", cause=None, comment="Familienfeier")]}
    out = absences.merge_absence_details(items, hist, CHILD)
    assert out[0]["Comment"] == "Familienfeier"
    assert "Cause" not in out[0]


def test_existing_item_fields_are_not_overwritten():
    item = _item("900")
    item["Cause"] = "Schon da"
    out = absences.merge_absence_details([item], {"Illness": [_hist(900)]}, CHILD)
    assert out[0]["Cause"] == "Schon da"
    assert out[0]["Comment"] == "Arzttermin"


@pytest.mark.parametrize("hist", [None, {}, {"Illness": None}, {"Illness": "x"}, {"Illness": [None, 5, {}]}])
def test_bad_history_is_noop(hist):
    items = [_item("900")]
    assert absences.merge_absence_details(items, hist, CHILD) == items


def test_non_absence_and_garbage_items_pass_through():
    items = [{"ItemType": "Activity", "Id": "a"}, None, "x", _item("900")]
    out = absences.merge_absence_details(items, {"Illness": [_hist(900)]}, CHILD)
    assert out[:3] == items[:3]
    assert out[3]["Cause"] == "Husten"


def test_history_dates_unparseable_do_not_crash():
    out = absences.merge_absence_details([_item("x")], {"Illness": [_hist(1, first="gestern", last=None)]}, CHILD)
    assert "Cause" not in out[0]


def test_absence_types_in_items():
    items = [_item(type_="Illness"), _item(type_="DayOff"), _item(type_="Unknown"), {"ItemType": "Activity"}, None]
    assert absences.absence_types_in(items) == ["DayOff", "Illness"]
    assert absences.absence_types_in([]) == []


# --- API ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_api_url_with_type_query():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "u", "p", session_token="tok")
        with aioresponses() as m:
            m.get(f"{BASE_URL}/users/5/absence?type=Illness", status=200, payload=[_hist()])
            assert await client.get_absence_history(5, "Illness") == [_hist()]


# --- Coordinator -------------------------------------------------------------------


class _HistClient:
    def __init__(self, result=None, exc=None):
        self.result, self.exc, self.calls = result, exc, []

    async def get_absence_history(self, child_id, absence_type):
        self.calls.append((child_id, absence_type))
        if self.exc:
            raise self.exc
        return self.result


def _coord(client, items=None):
    c = coordinator_mod.LkosKitaCoordinator.__new__(coordinator_mod.LkosKitaCoordinator)
    c.client = client
    c._slow_cache = {}
    c._children = [{"id": CHILD, "institution_id": 1, "name": "Kind Beispiel"}]
    return c


@pytest.mark.asyncio
async def test_coordinator_caches_history():
    client = _HistClient([_hist()])
    c = _coord(client)
    assert await c.async_fetch_absence_history(CHILD, "Illness") == [_hist()]
    assert await c.async_fetch_absence_history(CHILD, "Illness") == [_hist()]
    assert client.calls == [(CHILD, "Illness")]


@pytest.mark.asyncio
@pytest.mark.parametrize("exc", [LkosKitaApiError("403"), coordinator_mod.LkosKitaAuthError("401"), ValueError("x")])
async def test_coordinator_fail_open(exc):
    assert await _coord(_HistClient(exc=exc)).async_fetch_absence_history(CHILD, "Illness") is None


# --- Calendar integration -------------------------------------------------------------


class _CalClient:
    def __init__(self, items, hist=None, hist_exc=None):
        self._items, self.hist, self.hist_exc = items, hist or {}, hist_exc
        self.session_token = "tok"
        self.hist_calls = []

    async def get_calendar_items(self, start, end):
        return self._items

    async def get_absence_history(self, child_id, absence_type):
        self.hist_calls.append((child_id, absence_type))
        if self.hist_exc:
            raise self.hist_exc
        return self.hist.get(absence_type)


def _entity(items, hist=None, hist_exc=None, with_children=True):
    c = coordinator_mod.LkosKitaCoordinator.__new__(coordinator_mod.LkosKitaCoordinator)
    c.hass = None
    c.client = _CalClient(items, hist, hist_exc)
    c._slow_cache = {}
    c._children = [{"id": CHILD, "institution_id": 1, "name": "Kind Beispiel"}] if with_children else []
    return calendar_mod.LkosKitaCalendar(c, "u@example.com", "entry1", legacy_child_name="Kind Beispiel"), c


def _window():
    return datetime(2026, 12, 14), datetime(2026, 12, 31)


def _wrap(*items):
    return [{"Day": "2026-12-16T00:00:00", "CalendarItems": list(items)}]


@pytest.mark.asyncio
async def test_calendar_shows_cause_and_comment_from_history():
    entity, coord = _entity(_wrap(_item("900")), {"Illness": [_hist(900)]})
    events = await entity.async_get_events(None, *_window())
    assert events[0].summary == "Abwesend: Krankheit (Husten)"
    assert "Kommentar: Arzttermin" in events[0].description
    assert type(events[0].start) is date and type(events[0].end) is date  # ganztägig


@pytest.mark.asyncio
async def test_calendar_no_match_still_returns_event():
    entity, _ = _entity(_wrap(_item("900", start="2026-12-30T00:00:00", end="2026-12-31T00:00:00")), {"Illness": [_hist(1)]})
    events = await entity.async_get_events(None, *_window())
    assert [e.summary for e in events] == ["Abwesend: Krankheit"]


@pytest.mark.asyncio
async def test_calendar_history_failure_still_returns_events():
    entity, _ = _entity(_wrap(_item("900")), hist_exc=ValueError("boom"))
    events = await entity.async_get_events(None, *_window())
    assert [e.summary for e in events] == ["Abwesend: Krankheit"]


@pytest.mark.asyncio
async def test_calendar_without_absence_does_not_fetch_history():
    entity, coord = _entity(_wrap({"Id": "a", "ItemType": "Activity", "Title": "Waldtag", "StartDate": "2026-12-16T09:00:00", "EndDate": "2026-12-16T12:00:00"}))
    events = await entity.async_get_events(None, *_window())
    assert len(events) == 1
    assert coord.client.hist_calls == []


@pytest.mark.asyncio
async def test_calendar_repeated_requests_fetch_history_once():
    entity, coord = _entity(_wrap(_item("900")), {"Illness": [_hist(900)]})
    await entity.async_get_events(None, *_window())
    await entity.async_get_events(None, *_window())
    await entity.async_get_events(None, datetime(2026, 12, 1), datetime(2027, 1, 31))
    assert coord.client.hist_calls == [(CHILD, "Illness")]


@pytest.mark.asyncio
async def test_calendar_fetches_only_types_present():
    entity, coord = _entity(_wrap(_item("3", type_="DayOff")), {"DayOff": [_hist(3, type_="DayOff", cause=None)]})
    await entity.async_get_events(None, *_window())
    assert coord.client.hist_calls == [(CHILD, "DayOff")]


@pytest.mark.asyncio
async def test_calendar_multiple_absences_in_window():
    items = _wrap(
        _item("1", start="2026-12-14T00:00:00", end="2026-12-14T23:59:59"),
        _item("2", type_="DayOff", start="2026-12-22T00:00:00", end="2026-12-22T23:59:59"),
    )
    hist = {
        "Illness": [_hist(1, first="2026-12-14T00:00:00", last="2026-12-14T00:00:00", cause="Fieber")],
        "DayOff": [_hist(2, type_="DayOff", first="2026-12-22T00:00:00", last="2026-12-22T00:00:00", cause=None, comment="Umzug")],
    }
    entity, _ = _entity(items, hist)
    events = await entity.async_get_events(None, *_window())
    assert events[0].summary == "Abwesend: Krankheit (Fieber)"
    assert "Kommentar: Umzug" in events[1].description


@pytest.mark.asyncio
async def test_calendar_without_known_child_skips_history():
    entity, coord = _entity(_wrap(_item("900")), {"Illness": [_hist(900)]}, with_children=False)
    events = await entity.async_get_events(None, *_window())
    assert [e.summary for e in events] == ["Abwesend: Krankheit"]
    assert coord.client.hist_calls == []


# --- 0.41.1: kein Einzelabruf GET /absence/{id} (live 405) -----------------------


def test_no_single_absence_detail_fallback_remains():
    client_cls = sys.modules["custom_components.lkos_kita.api"].LkosKitaApiClient
    coord_cls = sys.modules["custom_components.lkos_kita.coordinator"].LkosKitaCoordinator
    cal_cls = sys.modules["custom_components.lkos_kita.calendar"].LkosKitaCalendar
    assert not hasattr(client_cls, "get_absence")
    assert not hasattr(coord_cls, "async_fetch_absence_detail")
    assert not hasattr(cal_cls, "_with_absence_detail_fallback")
    assert not hasattr(absences, "extract_detail")
