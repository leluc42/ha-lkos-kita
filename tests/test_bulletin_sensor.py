"""Tests for the Bulletin ("Posts") sensor: API call, coordinator, sensor.

Endpoint per docs/recon/lkos-kita-apk-gaps-recon.md section 2 (statically
derived, NOT live-confirmed): GET /users/{parentUserId}/bulletin?skip&take
[&limitToUser={childId}] -> JSON array of feed items.
"""
import sys
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo

import aiohttp
import pytest
from aioresponses import aioresponses

from custom_components.lkos_kita.api import LkosKitaApiClient, LkosKitaApiError
from custom_components.lkos_kita.const import BASE_URL

sensor = sys.modules["custom_components.lkos_kita.sensor"]
bulletin = sys.modules["custom_components.lkos_kita.bulletin"]
coordinator_mod = sys.modules["custom_components.lkos_kita.coordinator"]
dt_util = sys.modules["homeassistant.util.dt"]

FEED_TYPES = ["News", "Activity", "Diary", "MealPlan", "MediaAlbum", "Conference", "Overview"]


@pytest.fixture(autouse=True)
def berlin_tz(monkeypatch):
    # Strict, non-UTC zone: a naive value must come out with +01:00 in winter.
    monkeypatch.setattr(dt_util, "DEFAULT_TIME_ZONE", ZoneInfo("Europe/Berlin"))


def _item(type_="News", title="T", published="2026-12-10T08:00:00", is_read=False, **extra):
    d = {"Type": type_, "Title": title, "PublishDate": published, "IsRead": is_read}
    d.update(extra)
    return d


# --- API ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_bulletin_url_with_limit_to_user():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "u", "p", session_token="tok")
        with aioresponses() as m:
            m.get(
                f"{BASE_URL}/users/42/bulletin?skip=0&take=10&limitToUser=99",
                status=200,
                payload=[_item()],
            )
            data = await client.get_bulletin(42, child_id=99)
            assert data == [_item()]


@pytest.mark.asyncio
async def test_get_bulletin_without_child_omits_limit():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "u", "p", session_token="tok")
        with aioresponses() as m:
            m.get(f"{BASE_URL}/users/42/bulletin?skip=0&take=10", status=200, payload=[])
            assert await client.get_bulletin(42) == []


# --- summarize_bulletin ---------------------------------------------------


def test_normal_case_counts_unread_and_latest():
    raw = [
        _item("News", "Alt", "2026-12-01T08:00:00", is_read=True),
        _item("Activity", "Neu", "2026-12-10T08:00:00", is_read=False),
        _item("Diary", "Mitte", "2026-12-05T08:00:00", is_read=False),
    ]
    s = bulletin.summarize_bulletin(raw)
    assert s["unread"] == 2
    assert s["latest_title"] == "Neu"
    assert s["latest_type"] == "Activity"
    assert [i["title"] for i in s["items"]] == ["Neu", "Mitte", "Alt"]
    assert s["items"][0]["read"] is False
    assert s["items"][2]["read"] is True


def test_published_is_localized_not_naive():
    s = bulletin.summarize_bulletin([_item(published="2026-12-10T08:00:00")])
    assert s["latest_published"] == "2026-12-10T08:00:00+01:00"
    assert s["items"][0]["published"] == "2026-12-10T08:00:00+01:00"


def test_summer_time_offset_is_correct():
    s = bulletin.summarize_bulletin([_item(published="2026-07-10T08:00:00")])
    assert s["latest_published"].endswith("+02:00")


def test_aware_published_is_kept():
    s = bulletin.summarize_bulletin([_item(published="2026-12-10T08:00:00Z")])
    assert s["latest_published"] == "2026-12-10T08:00:00+00:00"


def test_empty_list_is_zero_not_unknown():
    s = bulletin.summarize_bulletin([])
    assert s["unread"] == 0
    assert s["items"] == []
    assert s["latest_title"] is None


@pytest.mark.parametrize("raw", [None, {}, {"Items": []}, "oops", 5])
def test_unexpected_shape_is_none(raw):
    assert bulletin.summarize_bulletin(raw) is None


def test_non_dict_entries_are_skipped():
    s = bulletin.summarize_bulletin([None, "x", 3, _item(title="ok")])
    assert s["unread"] == 1
    assert [i["title"] for i in s["items"]] == ["ok"]


@pytest.mark.parametrize("type_", FEED_TYPES)
def test_all_feed_types_pass_through_verbatim(type_):
    s = bulletin.summarize_bulletin([_item(type_, "x")])
    assert s["latest_type"] == type_
    assert s["items"][0]["type"] == type_


def test_unknown_type_passes_through():
    assert bulletin.summarize_bulletin([_item("Zukunft")])["latest_type"] == "Zukunft"


def test_all_fetched_items_listed_read_and_unread_with_flag():
    raw = [
        _item(title=f"t{n}", published=f"2026-12-{n:02d}T08:00:00", is_read=(n % 2 == 0), Teaser="y" * 500)
        for n in range(1, 11)
    ]
    s = bulletin.summarize_bulletin(raw)
    assert s["unread"] == 5
    assert len(s["items"]) == 10
    assert s["items"][0]["title"] == "t10" and s["items"][-1]["title"] == "t1"
    assert [i["read"] for i in s["items"]].count(True) == 5
    assert all(len(i["teaser"]) == 200 for i in s["items"])
    assert s["latest_title"] == "t10"


def test_sensor_attribute_with_ten_items_stays_far_below_recorder_limit():
    import json

    raw = [_item(title="T" * 60, published=f"2026-12-{n:02d}T08:00:00", Teaser="y" * 5000) for n in range(1, 11)]
    s = _sensor(raw)
    assert s.native_value == 10  # Zustand = ungelesene Anzahl, unverändert
    attrs = s.extra_state_attributes
    assert len(attrs["items"]) == 10
    assert len(json.dumps(attrs)) < 8000


def test_teaser_truncated_to_200_chars():
    s = bulletin.summarize_bulletin([_item(Teaser="x" * 500)])
    teaser = s["items"][0]["teaser"]
    assert len(teaser) == 200
    assert teaser.endswith("\u2026")


def test_short_teaser_untouched_and_content_not_exposed():
    s = bulletin.summarize_bulletin([_item(Teaser="kurz", Content="<p>lang</p>" * 100)])
    assert s["items"][0]["teaser"] == "kurz"
    assert "content" not in s["items"][0]


def test_missing_fields_do_not_crash():
    s = bulletin.summarize_bulletin([{}])
    assert s["unread"] == 0  # IsRead missing is not counted as unread
    assert s["items"] == [
        {"type": None, "title": None, "teaser": None, "published": None, "read": None}
    ]
    assert s["latest_title"] is None
    assert s["latest_published"] is None


def test_unparseable_date_sorts_last():
    raw = [_item(title="kaputt", published="gestern"), _item(title="gut")]
    s = bulletin.summarize_bulletin(raw)
    assert [i["title"] for i in s["items"]] == ["gut", "kaputt"]
    assert s["items"][1]["published"] is None


def test_mixed_naive_and_aware_dates_sortable():
    raw = [
        _item(title="aware", published="2026-12-10T12:00:00Z"),  # 13:00 Berlin
        _item(title="naive", published="2026-12-10T12:30:00"),  # 12:30 Berlin
    ]
    s = bulletin.summarize_bulletin(raw)
    assert s["latest_title"] == "aware"


def test_non_string_fields_are_stringified_or_dropped():
    s = bulletin.summarize_bulletin([_item(title=123, Teaser=["a"])])
    assert s["items"][0]["title"] == "123"
    assert s["items"][0]["teaser"] is None


def test_is_read_string_values_not_trusted():
    # Only a real JSON bool counts; "false" strings are not guessed at.
    s = bulletin.summarize_bulletin([_item(is_read="false")])
    assert s["unread"] == 0
    assert s["items"][0]["read"] is None


# --- Coordinator (fail-open) ---------------------------------------------


class _Client:
    def __init__(self, result=None, exc=None):
        self.result, self.exc, self.calls = result, exc, []

    async def get_bulletin(self, user_id, child_id=None, skip=0, take=10):
        self.calls.append((user_id, child_id))
        if self.exc:
            raise self.exc
        return self.result


def _coord(client, user_id=42):
    c = coordinator_mod.LkosKitaCoordinator.__new__(coordinator_mod.LkosKitaCoordinator)
    c.client = client
    c._user_id = user_id
    return c


@pytest.mark.asyncio
async def test_coordinator_uses_parent_id_and_child_id():
    client = _Client([_item()])
    assert await _coord(client)._fetch_bulletin(99) == [_item()]
    assert client.calls == [(42, 99)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc", [LkosKitaApiError("403"), coordinator_mod.LkosKitaAuthError("401"), ValueError("x")]
)
async def test_coordinator_fail_open(exc):
    assert await _coord(_Client(exc=exc))._fetch_bulletin(99) is None


@pytest.mark.asyncio
async def test_coordinator_without_user_id_skips_call():
    client = _Client([_item()])
    assert await _coord(client, user_id=None)._fetch_bulletin(99) is None
    assert client.calls == []


@pytest.mark.asyncio
async def test_coordinator_client_without_method_is_fail_open():
    class Bare:
        pass

    assert await _coord(Bare())._fetch_bulletin(99) is None


# --- Sensor -----------------------------------------------------------------


class _FakeCoordinator:
    def __init__(self, data):
        self.data = data
        self.last_update_success = True


def _sensor(raw, child=None, present=True):
    if child is None:
        data = {"bulletin": raw} if present else {}
    else:
        data = {"children": {str(child["id"]): {"bulletin": raw}}}
    return sensor.LkosKitaBulletinSensor(
        _FakeCoordinator(data), sensor.BULLETIN_DESCRIPTION, "user@example.com", "entryA",
        child=child,
    )


def test_sensor_description_and_registration():
    assert sensor.BULLETIN_DESCRIPTION.key == "bulletin"
    assert sensor.BULLETIN_DESCRIPTION.translation_key == "bulletin"
    assert (sensor.LkosKitaBulletinSensor, sensor.BULLETIN_DESCRIPTION) in (
        sensor._EXTRA_PER_CHILD_ENTITIES
    )


def test_sensor_state_is_unread_number_and_attributes():
    s = _sensor([_item(title="A", is_read=False), _item(title="B", is_read=True)])
    assert s.native_value == 1
    attrs = s.extra_state_attributes
    assert attrs["latest_title"] in ("A", "B")
    assert set(attrs) == {"latest_title", "latest_type", "latest_published", "items"}
    assert len(attrs["items"]) == 2


def test_sensor_state_never_exceeds_255_chars_with_long_text():
    s = _sensor([_item(title="x" * 5000, Teaser="y" * 5000)])
    assert isinstance(s.native_value, int)
    assert len(str(s.native_value)) <= 255


def test_sensor_empty_list_is_zero():
    s = _sensor([])
    assert s.native_value == 0
    assert s.extra_state_attributes["items"] == []


@pytest.mark.parametrize("raw", [None, {"a": 1}, "x"])
def test_sensor_failure_is_unknown_without_crash(raw):
    s = _sensor(raw)
    assert s.native_value is None
    assert s.extra_state_attributes == {}


def test_sensor_missing_key_and_missing_data():
    assert _sensor(None, present=False).native_value is None
    s = sensor.LkosKitaBulletinSensor(
        _FakeCoordinator(None), sensor.BULLETIN_DESCRIPTION, "u", "entryA"
    )
    assert s.native_value is None
    assert s.extra_state_attributes == {}


def test_sensor_additional_child_reads_nested_payload():
    child = {"id": 100, "institution_id": None, "name": "Mia"}
    s = _sensor([_item(), _item()], child=child)
    assert s.native_value == 2
    assert s._attr_unique_id.endswith("_bulletin")


def test_mixed_types_counted_together():
    raw = [_item(t, t, f"2026-12-{10 + n:02d}T08:00:00") for n, t in enumerate(FEED_TYPES)]
    s = bulletin.summarize_bulletin(raw)
    assert s["unread"] == len(FEED_TYPES)
    assert s["latest_type"] == "Overview"  # newest date


def test_legacy_unique_id_scheme():
    assert _sensor([])._attr_unique_id == "entryA_bulletin"


def test_translation_files_have_bulletin_name():
    import json

    for p in ("strings.json", "translations/de.json", "translations/en.json"):
        f = __import__("pathlib").Path(sensor.__file__).parent / p
        data = json.loads(f.read_text(encoding="utf-8"))
        assert data["entity"]["sensor"]["bulletin"]["name"]
