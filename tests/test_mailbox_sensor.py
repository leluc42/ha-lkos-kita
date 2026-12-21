"""Postfach (GET /mails): defensive, NOT live-confirmed field names (invented fixtures)."""
import json
import sys
from pathlib import Path

import aiohttp
import pytest
from aioresponses import aioresponses

from custom_components.lkos_kita.api import LkosKitaApiClient, LkosKitaApiError, _redact
from custom_components.lkos_kita.const import BASE_URL

sensor = sys.modules["custom_components.lkos_kita.sensor"]
mails = sys.modules["custom_components.lkos_kita.mails"]
coordinator_mod = sys.modules["custom_components.lkos_kita.coordinator"]

RAW = [
    {"Id": 1, "Subject": "Elternabend", "Created": "2026-12-18T09:00:00", "IsRead": True, "SenderInitials": "AB", "Body": "GEHEIMER INHALT"},
    {"Id": 2, "Subject": "Ausflug", "Created": "2026-12-20T10:00:00", "IsRead": False, "Body": "GEHEIMER INHALT"},
    {"Id": 3, "Subject": "Neu", "Created": "2026-12-21T07:30:00", "IsRead": False},
    {"Id": 4, "Subject": "A", "Created": "2026-12-01T07:30:00", "IsRead": True},
    {"Id": 5, "Subject": "B", "Created": "2026-12-02T07:30:00", "IsRead": True},
    {"Id": 6, "Subject": "C", "Created": "2026-12-03T07:30:00", "IsRead": True},
]


def test_summary_unread_from_list_and_last_five_newest_first():
    s = mails.summarize_mailbox(RAW)
    assert s["unread"] == 2 and s["unread_source"] == "list"
    assert s["total"] == 6
    assert [m["subject"] for m in s["mails"]] == ["Neu", "Ausflug", "Elternabend", "C", "B"]
    assert s["mails"][0] == {"subject": "Neu", "date": "2026-12-21T07:30:00", "read": False}
    assert s["mails"][2]["sender"] == "AB"


def test_no_body_or_ids_leak():
    dumped = json.dumps(mails.summarize_mailbox(RAW))
    assert "GEHEIMER" not in dumped and "Body" not in dumped and '"Id"' not in dumped


def test_alternative_key_names_and_inverted_flag():
    raw = [{"Title": "T", "SentDate": "2026-12-01", "Opened": False}, {"subject": "U", "date": "2026-12-02", "IsUnread": False}]
    s = mails.summarize_mailbox(raw)
    assert s["unread"] == 1
    assert {m["subject"]: m["read"] for m in s["mails"]} == {"T": False, "U": True}


def test_without_read_flag_falls_back_to_mailsunread_count():
    s = mails.summarize_mailbox([{"Subject": "x", "Created": "2026-12-01"}], unread_fallback={"Count": 4})
    assert s["unread"] == 4 and s["unread_source"] == "mailsunread"
    assert "read" not in s["mails"][0]


def test_wrapped_list_is_found():
    assert mails.summarize_mailbox({"Mails": RAW})["total"] == 6


@pytest.mark.parametrize("raw", [None, "x", 5, {"a": 1}])
def test_unexpected_shape_is_none(raw):
    assert mails.summarize_mailbox(raw) is None


def test_empty_list_zero_unread():
    s = mails.summarize_mailbox([])
    assert s["unread"] == 0 and s["mails"] == []


def test_describe_structure_only_key_names():
    d = mails.describe_structure(RAW)
    assert d == {"type": "list", "length": 6, "first_keys": ["Body", "Created", "Id", "IsRead", "SenderInitials", "Subject"]}
    assert "GEHEIM" not in json.dumps(d)
    assert mails.describe_structure(None)["type"] == "NoneType"
    assert mails.describe_structure({"Mails": RAW})["first_keys"][0] == "Body"


def test_redaction_hides_mail_subject_and_body_keys_kept():
    out = _redact([{"Subject": "Geheim", "Body": "Inhalt", "Id": 1}])
    assert "Geheim" not in repr(out) and "Inhalt" not in repr(out)
    assert set(out[0]) == {"Subject", "Body", "Id"}


@pytest.mark.asyncio
async def test_api_get_mails_url():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "u", "p", session_token="tok")
        with aioresponses() as m:
            m.get(f"{BASE_URL}/mails", status=200, payload=RAW)
            assert await client.get_mails() == RAW


class _Client:
    def __init__(self, result=None, exc=None):
        self.result, self.exc, self.calls = result, exc, 0

    async def get_mails(self):
        self.calls += 1
        if self.exc:
            raise self.exc
        return self.result


def _coord(client, interval=900):
    c = coordinator_mod.LkosKitaCoordinator.__new__(coordinator_mod.LkosKitaCoordinator)
    c.client = client
    c._slow_cache = {}
    c._mail_ttl = interval
    return c


@pytest.mark.asyncio
async def test_coordinator_caches_and_logs_structure(caplog):
    import logging

    client = _Client(RAW)
    c = _coord(client)
    with caplog.at_level(logging.DEBUG):
        assert await c._fetch_mailbox() == RAW
        assert await c._fetch_mailbox() == RAW
    assert client.calls == 1
    assert "first_keys" in caplog.text and "GEHEIM" not in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize("exc", [LkosKitaApiError("403", status_code=403), coordinator_mod.LkosKitaAuthError("401"), TimeoutError(), ValueError("x")])
async def test_coordinator_fail_open(exc):
    assert await _coord(_Client(exc=exc))._fetch_mailbox() is None


class _FakeCoordinator:
    def __init__(self, data):
        self.data = data
        self.last_update_success = True


def _sensor(data):
    return sensor.LkosKitaMailboxSensor(_FakeCoordinator(data), sensor.MAILBOX_DESCRIPTION, "entryA")


def test_sensor_registration():
    assert sensor.MAILBOX_DESCRIPTION.translation_key == "mailbox"
    assert sensor.MAILBOX_DESCRIPTION.key == "mailbox"
    assert _sensor({})._attr_unique_id == "entryA_aggregate_mailbox"


def test_sensor_state_and_attributes():
    s = _sensor({"mailbox": RAW, "unread_mail": {"Count": 9}})
    assert s.native_value == 2
    attrs = s.extra_state_attributes
    assert len(attrs["mails"]) == 5 and attrs["total"] == 6
    assert "GEHEIM" not in json.dumps(attrs)


def test_sensor_falls_back_to_unread_endpoint_when_list_missing():
    s = _sensor({"mailbox": None, "unread_mail": {"Count": 3}})
    assert s.native_value == 3
    assert _sensor({"mailbox": None, "unread_mail": None}).native_value is None
    assert _sensor({}).extra_state_attributes == {}


def test_translation_files_have_name():
    for p in ("strings.json", "translations/de.json", "translations/en.json"):
        f = Path(sensor.__file__).parent / p
        assert json.loads(f.read_text(encoding="utf-8"))["entity"]["sensor"]["mailbox"]["name"]
