"""Messenger (Kontaktbuch) lesend: API, reine Logik, Coordinator, Sensoren.

Erfundene Daten. Endpunkte nur aus der App-Analyse (docs/recon/lkos-kita-messages-recon.md),
NICHT live bestätigt. GetContactBookByChatId nur mit Option (seit 0.49.0, Standard aus).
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
from custom_components.lkos_kita.const import BASE_URL

sensor = sys.modules["custom_components.lkos_kita.sensor"]
messenger = sys.modules["custom_components.lkos_kita.messenger"]
coordinator_mod = sys.modules["custom_components.lkos_kita.coordinator"]
dt_util = sys.modules["homeassistant.util.dt"]


@pytest.fixture(autouse=True)
def berlin_tz(monkeypatch):
    monkeypatch.setattr(dt_util, "DEFAULT_TIME_ZONE", ZoneInfo("Europe/Berlin"))


def _thread(n=1, text="Hallo", date="2026-12-10T08:00:00", unread=False, object_id=None, **extra):
    d = {
        "threadId": f"T{n}",
        "siteId": "S1",
        "lastMessage": text,
        "lastMessageDate": date,
        "hasUnreadMessage": unread,
    }
    if object_id is not None:
        d["objectId"] = object_id
    d.update(extra)
    return d


# --- API ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_messenger_threads_url_without_query():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "u", "p", session_token="tok")
        with aioresponses() as m:
            m.get(
                f"{BASE_URL}/ContactBook/GetLatestMessagesForProxyChildrenAndGroups",
                status=200,
                payload=[_thread()],
            )
            assert await client.get_messenger_threads() == [_thread()]


@pytest.mark.asyncio
async def test_get_messenger_badges_repeated_child_ids():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "u", "p", session_token="tok")
        with aioresponses() as m:
            m.get(
                f"{BASE_URL}/users/bagdecount/42?childIds=1&childIds=2",
                status=200,
                payload={"MessengerThreads": []},
            )
            assert await client.get_messenger_badges(42, [1, 2]) == {"MessengerThreads": []}


@pytest.mark.asyncio
async def test_get_messenger_badges_without_children_omits_query():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "u", "p", session_token="tok")
        with aioresponses() as m:
            m.get(f"{BASE_URL}/users/bagdecount/42", status=200, payload={})
            assert await client.get_messenger_badges(42, []) == {}


@pytest.mark.asyncio
async def test_never_calls_thread_history_endpoint():
    # Der Thread-Verlauf könnte serverseitig "gelesen" setzen: seit 0.49.0 nur
    # mit Option (tests/test_messenger_sender.py), Standard aus.
    client = _Client([_thread()], None)
    client.get_messenger_thread = None  # Aufruf wuerde TypeError werfen
    c = _coord(client)
    out = await c._fetch_messenger()
    assert out["senders"] == {}
    src = (Path(sensor.__file__).parent / "api.py").read_text(encoding="utf-8")
    assert "MultiPartFormContactBookMessage" not in src


# --- Redaction ----------------------------------------------------------


def test_redaction_covers_message_fields():
    body = {
        "lastMessage": "Geheimtext",
        "message": "Geheimtext",
        "text": "Geheimtext",
        "publisherName": "Frau Muster",
        "threadId": "T1",
        "UnreadMessagesCount": 3,
        "hasUnreadMessage": True,
    }
    out = _redact([body])[0]
    assert "Geheim" not in repr(out) and "Muster" not in repr(out)
    assert "T1" not in repr(out)  # 0.49.0: Chat-Ids geschwaerzt
    assert out["UnreadMessagesCount"] == 3
    assert out["hasUnreadMessage"] is True


# --- Logik: Thread-Liste --------------------------------------------------


@pytest.mark.parametrize("raw", [None, {}, "x", 5, []])
def test_no_or_unexpected_threads_means_zero_and_unknown(raw):
    s = messenger.summarize_messenger(raw, None)
    assert s["unread"] == 0
    assert s["unread_source"] == "none"
    assert s["latest"] is None
    assert s["threads"] == []


def test_non_dict_entries_skipped():
    s = messenger.summarize_messenger([None, "x", 3, _thread(text="ok")], None)
    assert [t["message"] for t in s["threads"]] == ["ok"]


def test_threads_sorted_newest_first_and_localized():
    raw = [
        _thread(1, "alt", "2026-12-01T08:00:00"),
        _thread(2, "neu", "2026-12-10T08:00:00"),
        _thread(3, "mitte", "2026-12-05T08:00:00"),
    ]
    s = messenger.summarize_messenger(raw, None)
    assert [t["message"] for t in s["threads"]] == ["neu", "mitte", "alt"]
    assert s["threads"][0]["date"] == "2026-12-10T08:00:00+01:00"
    assert s["latest"]["message"] == "neu"
    assert s["latest"]["date"] == "2026-12-10T08:00:00+01:00"


def test_summer_time_offset():
    s = messenger.summarize_messenger([_thread(date="2026-07-10T08:00:00")], None)
    assert s["threads"][0]["date"].endswith("+02:00")


def test_undated_threads_last_and_bad_dates_tolerated():
    raw = [_thread(1, "kaputt", "gestern"), _thread(2, "gut")]
    s = messenger.summarize_messenger(raw, None)
    assert [t["message"] for t in s["threads"]] == ["gut", "kaputt"]
    assert s["threads"][1]["date"] is None


def test_unread_counted_from_threads_when_no_badges():
    raw = [_thread(1, unread=True), _thread(2, unread=False), _thread(3, unread=True)]
    s = messenger.summarize_messenger(raw, None)
    assert s["unread"] == 2
    assert s["unread_source"] == "threads"
    assert [t["unread"] for t in s["threads"]].count(True) == 2


def test_only_ten_threads_listed_and_message_cut_to_200():
    raw = [_thread(n, "x" * 500, f"2026-12-{n:02d}T08:00:00") for n in range(1, 13)]
    s = messenger.summarize_messenger(raw, None)
    assert len(s["threads"]) == 10
    assert s["threads"][0]["date"].startswith("2026-12-12")
    assert len(s["threads"][0]["message"]) == 200
    assert s["threads"][0]["message"].endswith("\u2026")


def test_latest_text_cut_to_255_full_text_kept():
    s = messenger.summarize_messenger([_thread(text="y" * 600)], None)
    assert len(s["latest"]["message"]) == 255
    assert len(s["latest"]["full_text"]) == 600


def test_keys_read_case_insensitively():
    raw = [
        {
            "ThreadId": "A",
            "LastMessage": "Pascal",
            "LastMessageDate": "2026-12-10T08:00:00",
            "HasUnreadMessage": True,
        }
    ]
    s = messenger.summarize_messenger(raw, None)
    assert s["latest"]["message"] == "Pascal"
    assert s["unread"] == 1


def test_last_message_as_object_gives_sender():
    raw = [
        {
            "threadId": "A",
            "hasUnreadMessage": True,
            "lastMessage": {
                "message": "Objekt",
                "publishDateTime": "2026-12-10T09:00:00",
                "publisherName": "Frau Beispiel",
                "publisherIsEmployee": True,
            },
        }
    ]
    s = messenger.summarize_messenger(raw, None)
    latest = s["latest"]
    assert latest["message"] == "Objekt"
    assert latest["date"] == "2026-12-10T09:00:00+01:00"
    assert latest["sender"] == "Frau Beispiel"
    assert latest["sender_is_staff"] is True
    assert latest["unread"] is True


def test_sender_missing_gives_none():
    s = messenger.summarize_messenger([_thread()], None)
    assert s["latest"]["sender"] is None
    assert s["latest"]["sender_is_staff"] is None


def test_wrapper_dict_with_list():
    s = messenger.summarize_messenger({"threads": [_thread(text="w")]}, None)
    assert s["latest"]["message"] == "w"


def test_no_ids_in_output():
    s = messenger.summarize_messenger([_thread(object_id=77)], None)
    blob = repr(s)
    assert "T1" not in blob and "S1" not in blob and "77" not in blob


# --- Logik: Badges --------------------------------------------------------


def test_badges_sum_preferred_over_thread_flags():
    badges = {
        "MessengerThreads": [
            {"ChatId": "T1", "UnreadMessagesCount": 2},
            {"ChatId": "T2", "UnreadMessagesCount": 3},
        ],
        "UnreadNemPostCount": 9,
    }
    raw = [_thread(1, unread=True), _thread(2, unread=False)]
    s = messenger.summarize_messenger(raw, badges)
    assert s["unread"] == 5
    assert s["unread_source"] == "badge"


def test_badges_without_thread_list_sum_all():
    badges = {"MessengerThreads": [{"ChatId": "T1", "UnreadMessagesCount": 4}]}
    s = messenger.summarize_messenger(None, badges)
    assert s["unread"] == 4
    assert s["unread_source"] == "badge"


@pytest.mark.parametrize("badges", [None, {}, [], "x", {"MessengerThreads": None}, {"MessengerThreads": []}])
def test_unusable_badges_fall_back_to_threads(badges):
    s = messenger.summarize_messenger([_thread(unread=True)], badges)
    assert s["unread"] == 1
    assert s["unread_source"] == "threads"


def test_badge_garbage_entries_ignored():
    badges = {"MessengerThreads": [None, "x", {"ChatId": "T1", "UnreadMessagesCount": "3"},
                                   {"ChatId": "T1", "UnreadMessagesCount": True},
                                   {"ChatId": "T1", "UnreadMessagesCount": 2}]}
    s = messenger.summarize_messenger([_thread()], badges)
    assert s["unread"] == 2


# --- Kind-Zuordnung -------------------------------------------------------


def test_threads_with_matching_object_id_belong_to_that_child_only():
    raw = [
        _thread(1, "fuer-a", object_id=10, unread=True),
        _thread(2, "fuer-b", object_id=20, unread=True),
        _thread(3, "gruppe", object_id=999, unread=False),
    ]
    a = messenger.summarize_messenger(raw, None, child_id=10, known_child_ids=[10, 20])
    b = messenger.summarize_messenger(raw, None, child_id=20, known_child_ids=[10, 20])
    assert sorted(t["message"] for t in a["threads"]) == ["fuer-a", "gruppe"]
    assert sorted(t["message"] for t in b["threads"]) == ["fuer-b", "gruppe"]
    assert a["unread"] == 1 and b["unread"] == 1


def test_threads_without_object_id_go_to_every_child():
    raw = [_thread(1, "konto")]
    for cid in (10, 20):
        s = messenger.summarize_messenger(raw, None, child_id=cid, known_child_ids=[10, 20])
        assert [t["message"] for t in s["threads"]] == ["konto"]


def test_badges_follow_child_threads():
    raw = [_thread(1, object_id=10), _thread(2, object_id=20)]
    badges = {"MessengerThreads": [
        {"ChatId": "T1", "UnreadMessagesCount": 2},
        {"ChatId": "T2", "UnreadMessagesCount": 5},
    ]}
    a = messenger.summarize_messenger(raw, badges, child_id=10, known_child_ids=[10, 20])
    b = messenger.summarize_messenger(raw, badges, child_id=20, known_child_ids=[10, 20])
    assert (a["unread"], b["unread"]) == (2, 5)


# --- Strukturlog ----------------------------------------------------------


def test_describe_structure_has_no_values():
    info = messenger.describe_structure([_thread(text="GEHEIM", unread=True)])
    assert info["type"] == "list" and info["length"] == 1
    assert "lastMessage" in info["first_keys"]
    assert "GEHEIM" not in repr(info)
    assert messenger.describe_structure(None) == {"type": "NoneType"}
    d = messenger.describe_structure({"MessengerThreads": [{"ChatId": "GEHEIM"}], "UnreadNemPostCount": 1})
    assert d["type"] == "dict" and "MessengerThreads" in d["keys"]
    assert "GEHEIM" not in repr(d)


# --- Coordinator ----------------------------------------------------------


class _Client:
    def __init__(self, threads=None, badges=None, exc=None):
        self.threads, self.badges, self.exc = threads, badges, exc
        self.thread_calls, self.badge_calls = 0, []

    async def get_messenger_threads(self):
        self.thread_calls += 1
        if self.exc:
            raise self.exc
        return self.threads

    async def get_messenger_badges(self, parent_id, child_ids):
        self.badge_calls.append((parent_id, list(child_ids)))
        if self.exc:
            raise self.exc
        return self.badges


def _coord(client, interval=900, user_id=42, children=((1, "A"), (2, "B"))):
    c = coordinator_mod.LkosKitaCoordinator.__new__(coordinator_mod.LkosKitaCoordinator)
    c.client = client
    c._slow_cache = {}
    c._mail_ttl = interval
    c._user_id = user_id
    c._children = [{"id": i, "institution_id": None, "name": n} for i, n in children]
    return c


@pytest.mark.asyncio
async def test_coordinator_fetches_once_per_ttl_and_logs_structure_only(caplog):
    client = _Client([_thread(text="GEHEIM")], {"MessengerThreads": [{"ChatId": "GEHEIM", "UnreadMessagesCount": 1}]})
    c = _coord(client)
    with caplog.at_level(logging.DEBUG):
        first = await c._fetch_messenger()
        second = await c._fetch_messenger()
    assert first == second
    assert first["threads"] == client.threads and first["child_ids"] == [1, 2]
    assert client.thread_calls == 1 and client.badge_calls == [(42, [1, 2])]
    assert "Messenger threads structure" in caplog.text
    assert "Messenger badges structure" in caplog.text
    assert "GEHEIM" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc",
    [LkosKitaApiError("403", status_code=403), LkosKitaApiError("404", status_code=404),
     coordinator_mod.LkosKitaAuthError("401"), TimeoutError(), ValueError("x")],
)
async def test_coordinator_fail_open_with_negative_cache(exc):
    client = _Client(exc=exc)
    c = _coord(client)
    out = await c._fetch_messenger()
    assert out["threads"] is None and out["badges"] is None
    await c._fetch_messenger()
    assert client.thread_calls == 1  # Negativ-Cache: kein zweiter Abruf im Retry-Fenster


@pytest.mark.asyncio
async def test_coordinator_without_user_id_skips_badges():
    client = _Client([_thread()], {"x": 1})
    out = await _coord(client, user_id=None)._fetch_messenger()
    assert out["threads"] == [_thread()] and out["badges"] is None
    assert client.badge_calls == []


@pytest.mark.asyncio
async def test_coordinator_client_without_methods_is_fail_open():
    class Bare:
        pass

    out = await _coord(Bare())._fetch_messenger()
    assert out["threads"] is None and out["badges"] is None


# --- Sensoren -------------------------------------------------------------


class _FakeCoordinator:
    def __init__(self, data):
        self.data = data
        self.last_update_success = True


def _data(threads, badges=None, ids=(10, 20)):
    return {"messenger": {"threads": threads, "badges": badges, "child_ids": list(ids)}}


def _unread(data, child=None):
    return sensor.LkosKitaMessengerUnreadSensor(
        _FakeCoordinator(data), sensor.MESSENGER_UNREAD_DESCRIPTION, "u@example.com", "entryA", child=child
    )


def _last(data, child=None):
    return sensor.LkosKitaMessengerLastSensor(
        _FakeCoordinator(data), sensor.MESSENGER_LAST_DESCRIPTION, "u@example.com", "entryA", child=child
    )


def test_descriptions_and_registration():
    assert sensor.MESSENGER_UNREAD_DESCRIPTION.key == "messenger_unread"
    assert sensor.MESSENGER_UNREAD_DESCRIPTION.translation_key == "messenger_unread"
    assert sensor.MESSENGER_LAST_DESCRIPTION.key == "messenger_last_message"
    assert sensor.MESSENGER_LAST_DESCRIPTION.translation_key == "messenger_last_message"
    reg = sensor._EXTRA_PER_CHILD_ENTITIES
    assert (sensor.LkosKitaMessengerUnreadSensor, sensor.MESSENGER_UNREAD_DESCRIPTION) in reg
    assert (sensor.LkosKitaMessengerLastSensor, sensor.MESSENGER_LAST_DESCRIPTION) in reg


def test_unique_ids_follow_scheme():
    assert _unread(_data([]))._attr_unique_id == "entryA_messenger_unread"
    child = {"id": 20, "institution_id": None, "name": "B"}
    assert _last(_data([]), child=child)._attr_unique_id == "entryA_20_messenger_last_message"


def test_unread_sensor_state_and_attribute():
    s = _unread(_data([_thread(1, unread=True), _thread(2, unread=True)]))
    assert s.native_value == 2
    assert s.extra_state_attributes == {"unread_source": "threads"}


@pytest.mark.parametrize("data", [None, {}, {"messenger": None}, _data(None), _data("x"), _data([])])
def test_unread_sensor_without_data_is_zero(data):
    s = _unread(data)
    assert s.native_value == 0


@pytest.mark.parametrize("data", [None, {}, {"messenger": None}, _data(None), _data("x"), _data([])])
def test_last_sensor_without_data_is_unknown(data):
    s = _last(data)
    assert s.native_value is None
    assert s.extra_state_attributes == {}


def test_last_sensor_state_and_attributes():
    raw = [
        _thread(1, "alt", "2026-12-01T08:00:00"),
        {
            "threadId": "T2",
            "hasUnreadMessage": True,
            "lastMessage": {
                "message": "z" * 300,
                "publishDateTime": "2026-12-10T09:00:00",
                "publisherName": "Frau Beispiel",
                "publisherIsEmployee": True,
            },
        },
    ]
    s = _last(_data(raw))
    assert s.native_value == "z" * 254 + "\u2026"
    attrs = s.extra_state_attributes
    assert attrs["message_date"] == "2026-12-10T09:00:00+01:00"
    assert attrs["sender"] == "Frau Beispiel"
    assert attrs["sender_is_staff"] is True
    assert attrs["unread"] is True
    assert attrs["full_text"] == "z" * 300
    assert len(attrs["threads"]) == 2
    assert set(attrs["threads"][0]) == {"message", "date", "unread", "sender", "sender_is_staff"}
    assert "T2" not in repr(attrs)


def test_last_sensor_per_child_assignment():
    raw = [_thread(1, "fuer-a", object_id=10), _thread(2, "fuer-b", object_id=20)]
    a = _last(_data(raw))  # Legacy-Kind = erste bekannte Kind-Id (10)
    b = _last(_data(raw), child={"id": 20, "institution_id": None, "name": "B"})
    assert a.native_value == "fuer-a"
    assert b.native_value == "fuer-b"


def test_attribute_size_stays_small():
    raw = [_thread(n, "x" * 5000, f"2026-12-{n:02d}T08:00:00", publisherName="N" * 80) for n in range(1, 12)]
    attrs = _last(_data(raw)).extra_state_attributes
    attrs = {k: v for k, v in attrs.items() if k != "full_text"}
    assert len(json.dumps(attrs)) < 6000


def test_translation_files_have_messenger_names():
    for p in ("strings.json", "translations/de.json", "translations/en.json"):
        f = Path(sensor.__file__).parent / p
        data = json.loads(f.read_text(encoding="utf-8"))
        for key in ("messenger_unread", "messenger_last_message"):
            assert data["entity"]["sensor"][key]["name"]


@pytest.mark.asyncio
async def test_structure_line_exactly_once_per_real_fetch_with_summary(caplog):
    client = _Client([_thread(text="GEHEIM")], {"MessengerThreads": [{"ChatId": "GEHEIM"}]})
    c = _coord(client, interval=900)
    with caplog.at_level(logging.DEBUG, logger="custom_components.lkos_kita"):
        await c._fetch_messenger()
        await c._fetch_messenger()  # Cache-Treffer: keine weitere Zeile
    msgs = [r.getMessage() for r in caplog.records]
    assert sum(m.startswith("Messenger threads structure: ") for m in msgs) == 1
    assert sum(m.startswith("Messenger badges structure: ") for m in msgs) == 1
    assert any("list" in m and "length" in m for m in msgs if m.startswith("Messenger threads"))


@pytest.mark.asyncio
async def test_structure_line_also_logged_when_fetch_fails(caplog):
    c = _coord(_Client(exc=LkosKitaApiError("403", status_code=403)))
    with caplog.at_level(logging.DEBUG, logger="custom_components.lkos_kita"):
        await c._fetch_messenger()
    msgs = [r.getMessage() for r in caplog.records]
    assert sum(m.startswith("Messenger threads structure: ") for m in msgs) == 1
    assert sum(m.startswith("Messenger badges structure: ") for m in msgs) == 1
    assert any("failed" in m and "403" in m for m in msgs if m.startswith("Messenger threads structure"))
