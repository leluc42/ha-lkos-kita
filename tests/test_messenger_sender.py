"""0.49.0: Messenger-Absender optional über GetContactBookByChatId (nur lesend).

Endpunkt laut docs/recon/lkos-kita-messages-recon.md:45, Felder laut
docs/recon/lkos-kita-checkin-messenger-details-recon.md:89 (statisch, NICHT live
bestätigt). Der Abruf kann serverseitig als gelesen markieren: nur mit Option.
Erfundene Daten.
"""
import json
import logging
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import aiohttp
import pytest
from aioresponses import aioresponses

from custom_components.lkos_kita.api import LkosKitaApiClient, LkosKitaApiError, _redact
from custom_components.lkos_kita.config_flow import LkosKitaOptionsFlowHandler
from custom_components.lkos_kita.const import BASE_URL, CONF_MESSENGER_FETCH_SENDER
from homeassistant.config_entries import ConfigEntry

sensor = sys.modules["custom_components.lkos_kita.sensor"]
messenger = sys.modules["custom_components.lkos_kita.messenger"]
coordinator_mod = sys.modules["custom_components.lkos_kita.coordinator"]
dt_util = sys.modules["homeassistant.util.dt"]

SECRET_NAME = "Frau Geheim"
SECRET_TEXT = "GEHEIMTEXT"
SECRET_CHAT = "CHAT-GEHEIM-1"


@pytest.fixture(autouse=True)
def berlin_tz(monkeypatch):
    monkeypatch.setattr(dt_util, "DEFAULT_TIME_ZONE", ZoneInfo("Europe/Berlin"))


def _thread(chat=SECRET_CHAT, date="2026-12-10T08:00:00", object_id=None, text=SECRET_TEXT):
    d = {"ChatId": chat, "InstitutionId": "S1", "LastMessage": text, "LastMessageDate": date, "HasUnreadMessage": True}
    if object_id is not None:
        d["ObjectId"] = object_id
    return d


DETAIL = {
    "ChildName": "Max Muster",
    "ChildObjectId": 1,
    "Posts": [
        {"Message": "alt", "PublisherName": "Herr Alt", "PublisherIsEmployee": False, "PublishDate": "2026-12-09T08:00:00"},
        {"Message": SECRET_TEXT, "PublisherName": SECRET_NAME, "PublisherIsEmployee": True, "PublishDate": "2026-12-10T08:00:00"},
    ],
}


# --- reine Logik ------------------------------------------------------------


def test_extract_latest_sender_newest_post():
    assert messenger.extract_latest_sender(DETAIL) == {"sender": SECRET_NAME, "sender_is_staff": True}


def test_extract_latest_sender_is_last_message_flag_and_camelcase():
    raw = {
        "contactBookMessagePosts": [
            {"publisherName": "B", "publisherIsEmployee": False, "isLastMessage": True},
            {"publisherName": "C", "publisherIsEmployee": True},
        ]
    }
    assert messenger.extract_latest_sender(raw) == {"sender": "B", "sender_is_staff": False}


@pytest.mark.parametrize("raw", [None, {}, [], "x", {"Posts": []}, {"Posts": ["x", 1]}])
def test_extract_latest_sender_tolerant(raw):
    assert messenger.extract_latest_sender(raw) is None


def test_latest_thread_ref_per_child():
    threads = [_thread("A", "2026-12-10T08:00:00", object_id=1), _thread("B", "2026-12-11T08:00:00", object_id=2)]
    ref1 = messenger.latest_thread_ref(threads, 1, [1, 2])
    ref2 = messenger.latest_thread_ref(threads, 2, [1, 2])
    assert (ref1["chat_id"], ref1["institution_id"]) == ("A", "S1")
    assert ref2["chat_id"] == "B" and ref1["key"] != ref2["key"]
    assert messenger.latest_thread_ref(None, 1, [1]) is None


def test_summary_applies_sender_only_for_matching_key():
    threads = [_thread()]
    ref = messenger.latest_thread_ref(threads, None, [])
    s = messenger.summarize_messenger(threads, None, senders={ref["key"]: {"sender": "X", "sender_is_staff": True}})
    assert s["latest"]["sender"] == "X" and s["latest"]["sender_is_staff"] is True
    s = messenger.summarize_messenger(threads, None, senders={"other|key": {"sender": "X", "sender_is_staff": True}})
    assert s["latest"]["sender"] is None


# --- API --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_api_get_only_url_and_chat_id_not_logged(caplog):
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "u", "p", session_token="tok")
        with aioresponses() as m:
            m.get(
                f"{BASE_URL}/ContactBook/GetContactBookByChatId?institutionId=S1&chatid={SECRET_CHAT}",
                payload=DETAIL,
            )
            with caplog.at_level(logging.DEBUG):
                assert await client.get_messenger_thread("S1", SECRET_CHAT) == DETAIL
            assert [k[0] for k in m.requests] == ["GET"]
    assert SECRET_CHAT not in caplog.text
    assert SECRET_NAME not in caplog.text and SECRET_TEXT not in caplog.text
    assert "Max Muster" not in caplog.text


def test_redaction_hides_chat_ids():
    out = repr(_redact([{"ChatId": SECRET_CHAT, "threadId": SECRET_CHAT, "UnreadMessagesCount": 2}]))
    assert SECRET_CHAT not in out and "UnreadMessagesCount" in out


def test_no_write_path_for_messenger():
    src = (Path(sensor.__file__).parent / "api.py").read_text(encoding="utf-8")
    assert "MultiPartFormContactBookMessage" not in src
    assert not hasattr(LkosKitaApiClient, "post_messenger_message")


# --- Option -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_option_default_off_and_saved():
    handler = LkosKitaOptionsFlowHandler()
    handler.config_entry = ConfigEntry(data={}, entry_id="e", options=None)
    result = await handler.async_step_init()
    (marker,) = [k for k in result["data_schema"].schema if str(k) == CONF_MESSENGER_FETCH_SENDER]
    assert marker.default() is False
    handler.config_entry = ConfigEntry(data={}, entry_id="e", options={CONF_MESSENGER_FETCH_SENDER: True})
    result = await handler.async_step_init()
    (marker,) = [k for k in result["data_schema"].schema if str(k) == CONF_MESSENGER_FETCH_SENDER]
    assert marker.default() is True
    saved = await handler.async_step_init({"update_interval_minutes": 15, CONF_MESSENGER_FETCH_SENDER: True})
    assert saved["data"][CONF_MESSENGER_FETCH_SENDER] is True


@pytest.mark.parametrize(
    "lang,label",
    [
        ("strings.json", "Messenger-Absender abrufen (kann Nachrichten in der App als gelesen markieren)"),
        ("translations/de.json", "Messenger-Absender abrufen (kann Nachrichten in der App als gelesen markieren)"),
        ("translations/en.json", "Fetch Messenger senders (may mark messages as read in the app)"),
    ],
)
def test_option_label(lang, label):
    data = json.loads((Path(sensor.__file__).parent / lang).read_text(encoding="utf-8"))
    assert data["options"]["step"]["init"]["data"][CONF_MESSENGER_FETCH_SENDER] == label


# --- Coordinator --------------------------------------------------------------


class _Client:
    def __init__(self, threads, detail=DETAIL, exc=None):
        self.threads, self.detail, self.exc = threads, detail, exc
        self.detail_calls = []

    async def get_messenger_threads(self):
        return self.threads

    async def get_messenger_badges(self, parent_id, child_ids):
        return None

    async def get_messenger_thread(self, institution_id, chat_id):
        self.detail_calls.append((institution_id, chat_id))
        if self.exc:
            raise self.exc
        return self.detail


class _Entry:
    def __init__(self, on):
        self.options = {CONF_MESSENGER_FETCH_SENDER: on} if on is not None else {}


def _coord(client, on, children=((1, "A"), (2, "B"))):
    c = coordinator_mod.LkosKitaCoordinator.__new__(coordinator_mod.LkosKitaCoordinator)
    c.client = client
    c._slow_cache = {}
    c._mail_ttl = 900
    c._user_id = 42
    c._children = [{"id": i, "institution_id": None, "name": n} for i, n in children]
    c.config_entry = _Entry(on)
    return c


@pytest.mark.asyncio
@pytest.mark.parametrize("on", [False, None])
async def test_option_off_never_calls_history(on):
    client = _Client([_thread()])
    c = _coord(client, on)
    out = await c._fetch_messenger()
    c._slow_cache.clear()
    await c._fetch_messenger()
    assert client.detail_calls == []
    assert not out.get("senders")


@pytest.mark.asyncio
async def test_option_on_one_call_per_new_message(caplog):
    client = _Client([_thread(date="2026-12-10T08:00:00")])
    c = _coord(client, True)
    with caplog.at_level(logging.DEBUG):
        out = await c._fetch_messenger()
        c._slow_cache.clear()  # naechster Poll, gleiche Nachricht
        await c._fetch_messenger()
    # Gruppen-Thread erscheint bei beiden Kindern: trotzdem genau ein Aufruf
    assert client.detail_calls == [("S1", SECRET_CHAT)]
    assert list(out["senders"].values()) == [{"sender": SECRET_NAME, "sender_is_staff": True}]
    client.threads = [_thread(date="2026-12-11T09:00:00")]
    c._slow_cache.clear()
    await c._fetch_messenger()
    assert len(client.detail_calls) == 2
    assert "Messenger thread structure:" in caplog.text
    for secret in (SECRET_NAME, SECRET_TEXT, SECRET_CHAT, "Max Muster"):
        assert secret not in caplog.text


@pytest.mark.asyncio
async def test_option_on_error_fail_open_no_retry_same_message(caplog):
    client = _Client([_thread()], exc=LkosKitaApiError(f"Network error calling {SECRET_CHAT}", status_code=500))
    c = _coord(client, True)
    with caplog.at_level(logging.DEBUG):
        out = await c._fetch_messenger()
        c._slow_cache.clear()
        await c._fetch_messenger()
    assert out["threads"] == [_thread()]
    assert out["senders"] == {}
    assert len(client.detail_calls) == 1
    assert SECRET_CHAT not in caplog.text


@pytest.mark.asyncio
async def test_option_on_multichild_own_threads():
    threads = [_thread("A", "2026-12-10T08:00:00", object_id=1), _thread("B", "2026-12-11T08:00:00", object_id=2)]
    client = _Client(threads)
    c = _coord(client, True)
    out = await c._fetch_messenger()
    assert sorted(client.detail_calls) == [("S1", "A"), ("S1", "B")]
    assert len(out["senders"]) == 2


@pytest.mark.asyncio
async def test_thread_without_ids_is_skipped():
    client = _Client([{"LastMessage": "x", "LastMessageDate": "2026-12-10T08:00:00"}])
    await _coord(client, True)._fetch_messenger()
    assert client.detail_calls == []


# --- Sensor -----------------------------------------------------------------


class _FakeCoordinator:
    def __init__(self, data):
        self.data = data
        self.last_update_success = True


def test_sensor_shows_sender_from_history():
    threads = [_thread()]
    key = messenger.latest_thread_ref(threads, 10, [10, 20])["key"]
    data = {"messenger": {"threads": threads, "badges": None, "child_ids": [10, 20], "senders": {key: {"sender": "Frau Beispiel", "sender_is_staff": True}}}}
    s = sensor.LkosKitaMessengerLastSensor(
        _FakeCoordinator(data), sensor.MESSENGER_LAST_DESCRIPTION, "u@example.com", "entryA"
    )
    attrs = s.extra_state_attributes
    assert attrs["sender"] == "Frau Beispiel" and attrs["sender_is_staff"] is True
    assert SECRET_CHAT not in repr(attrs)
