"""Unit tests for api.py using aioresponses mocks (no real network calls).

These tests exercise the HTTP-level logic (status code handling, header
construction, session-token extraction) against the exact response shapes
documented in lkos-kita-api-auth-verified.md / lkos-kita-instance-trust-analysis.md.
They do NOT prove the real backend behaves this way for authenticated
follow-up calls (header vs cookie transport) - see api.py's module docstring.
"""
from __future__ import annotations

import asyncio
import json

import aiohttp
import pytest
from aioresponses import aioresponses

from custom_components.lkos_kita.api import (
    LkosKitaApiClient,
    LkosKitaApiError,
    LkosKitaAuthError,
    LkosKitaForbiddenError,
    LkosKitaInstanceNotTrustedError,
    LkosKitaInvalidOtpError,
)
from custom_components.lkos_kita.const import BASE_URL


@pytest.mark.asyncio
async def test_try_logon_instance_not_trusted():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass")
        with aioresponses() as m:
            m.post(
                f"{BASE_URL}/auth/logon",
                status=409,
                payload={"Message": "Instance is not trusted."},
            )
            with pytest.raises(LkosKitaInstanceNotTrustedError):
                await client.try_logon()


@pytest.mark.asyncio
async def test_try_logon_wrong_credentials():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "wrong")
        with aioresponses() as m:
            m.post(
                f"{BASE_URL}/auth/logon",
                status=251,
                payload={
                    "Title": {"TranslationKey": "generic_form_error"},
                    "Description": {"TranslationKey": "logon_wrong_username_or_password"},
                },
            )
            with pytest.raises(LkosKitaAuthError):
                await client.try_logon()


@pytest.mark.asyncio
async def test_try_logon_success_with_trusted_instance():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass", instance_guid="known-guid")
        with aioresponses() as m:
            m.post(
                f"{BASE_URL}/auth/logon",
                status=200,
                payload={"SessionToken": "abc123"},
            )
            token = await client.try_logon()
            assert token == "abc123"
            assert client.session_token == "abc123"


@pytest.mark.asyncio
async def test_submit_otp_success_then_register_and_approve():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass")
        with aioresponses() as m:
            m.put(
                f"{BASE_URL}/auth/challenge",
                status=200,
                payload={"SessionToken": "sess-xyz"},
            )
            m.post(
                f"{BASE_URL}/apps/instances",
                status=200,
                payload={"InstanceGuid": "new-guid-123"},
            )
            m.get(
                f"{BASE_URL}/users/me",
                status=200,
                payload={"id": 42},
            )
            m.post(
                f"{BASE_URL}/users/42/apps/approvals",
                status=200,
                payload={},
            )

            token = await client.submit_otp("123456")
            assert token == "sess-xyz"

            guid = await client.register_instance()
            assert guid == "new-guid-123"

            user_id = await client.fetch_user_id()
            assert user_id == 42

            await client.approve_instance("Home Assistant")
            assert client.instance_guid == "new-guid-123"


@pytest.mark.asyncio
async def test_submit_otp_success_with_leading_bom():
    """Regression test: live backend prefixes JSON bodies with a UTF-8 BOM.

    Confirmed live: `PUT /auth/challenge` returns status=200 with a body
    starting with U+FEFF (BOM) followed by `{"SessionToken": "..."}`. The
    previous parsing logic (`resp.json()`) choked on the BOM, fell back to
    treating the body as an opaque string, and raised
    "No SessionToken in challenge response" even though the login had
    actually succeeded - surfaced to the user as a misleading "code invalid
    or expired" error. `_request`/`_parse_json_body` must strip the BOM and
    extract the token correctly.
    """
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass")
        with aioresponses() as m:
            m.put(
                f"{BASE_URL}/auth/challenge",
                status=200,
                body="\ufeff" + json.dumps({"SessionToken": "bom-token-456"}),
                content_type="application/json",
            )
            m.post(
                f"{BASE_URL}/apps/instances",
                status=200,
                payload={"InstanceGuid": "guid-after-bom"},
            )
            m.get(f"{BASE_URL}/users/me", status=200, payload={"id": 7})
            m.post(f"{BASE_URL}/users/7/apps/approvals", status=200, payload={})

            token = await client.submit_otp("123456")
            assert token == "bom-token-456"
            assert client.session_token == "bom-token-456"


@pytest.mark.asyncio
async def test_submit_otp_invalid_code():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass")
        with aioresponses() as m:
            m.put(
                f"{BASE_URL}/auth/challenge",
                status=251,
                payload={"Description": {"TranslationKey": "challenge_invalid_code"}},
            )
            with pytest.raises(LkosKitaInvalidOtpError):
                await client.submit_otp("000000")


@pytest.mark.asyncio
async def test_submit_otp_instance_not_trusted_is_not_reported_as_invalid_code():
    """Regression test: a 409 during /auth/challenge must NOT be relabelled.

    Bug: the old submit_otp() caught *any* LkosKitaApiError - including
    LkosKitaInstanceNotTrustedError, a subclass - and always re-raised it as
    LkosKitaInvalidOtpError, so the HA config flow told the user their
    freshly received, correct OTP code was "invalid or expired" even when
    the real server failure had nothing to do with the code itself. The
    decompiled AuthActivity.challengeAnswerObserver only maps HTTP
    401/403/406/410 to an OTP-specific message; everything else (including
    409) falls through to a generic error there.
    """
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass")
        with aioresponses() as m:
            m.put(
                f"{BASE_URL}/auth/challenge",
                status=409,
                payload={"Message": "Instance is not trusted."},
            )
            with pytest.raises(LkosKitaInstanceNotTrustedError):
                await client.submit_otp("123456")


@pytest.mark.asyncio
async def test_submit_otp_server_error_is_not_reported_as_invalid_code():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass")
        with aioresponses() as m:
            m.put(
                f"{BASE_URL}/auth/challenge",
                status=500,
                payload={"Message": "General error"},
            )
            with pytest.raises(LkosKitaApiError) as excinfo:
                await client.submit_otp("123456")
            assert not isinstance(excinfo.value, LkosKitaInvalidOtpError)


@pytest.mark.asyncio
async def test_headers_include_assemble_metadata_and_no_leaking_password():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass", session_token="tok")
        headers = client._build_headers()  # noqa: SLF001 - intentional unit check
        assert "Assemble-Metadata" in headers
        metadata = json.loads(headers["Assemble-Metadata"])
        assert metadata["token"] == "tok"
        assert "pass" not in json.dumps(headers)


@pytest.mark.asyncio
async def test_401_raises_auth_error():
    """A real 401 must still trigger the auth-error/reauth path."""
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass", session_token="tok")
        with aioresponses() as m:
            m.get(f"{BASE_URL}/users/me", status=401, payload={"Message": "Unauthorized"})
            with pytest.raises(LkosKitaAuthError):
                await client.get_me()


@pytest.mark.asyncio
async def test_403_on_data_endpoint_raises_forbidden_not_auth_error():
    """A 403 on a single data endpoint (e.g. dailymessages) must NOT be an
    auth error - it is a distinct, non-fatal endpoint-permission error.
    This is the regression test for the bug that made the whole integration
    abort with ConfigEntryAuthFailed on a live, valid session.
    """
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass", session_token="tok")
        with aioresponses() as m:
            m.get(f"{BASE_URL}/users/982957/dailymessages", status=403, body="")
            with pytest.raises(LkosKitaForbiddenError) as excinfo:
                await client.get_daily_messages(982957)
            assert not isinstance(excinfo.value, LkosKitaAuthError)


@pytest.mark.asyncio
async def test_403_during_otp_challenge_is_still_reported_as_invalid_code():
    """403 keeps its OTP-specific meaning ("SMS code incorrect") on
    /auth/challenge, even though it is no longer a global LkosKitaAuthError.
    """
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass")
        with aioresponses() as m:
            m.put(
                f"{BASE_URL}/auth/challenge",
                status=403,
                payload={"Description": {"TranslationKey": "challenge_invalid_code"}},
            )
            with pytest.raises(LkosKitaInvalidOtpError):
                await client.submit_otp("000000")


def test_extract_child_ids_from_users_me_shape():
    me_data = {
        "Id": 982957,
        "Children": [
            {"Id": 982956, "Name": "Test Kind"},
        ],
    }
    assert LkosKitaApiClient.extract_child_ids(me_data) == [982956]


def test_extract_child_ids_handles_missing_or_empty():
    assert LkosKitaApiClient.extract_child_ids({"Id": 1}) == []
    assert LkosKitaApiClient.extract_child_ids(None) == []


def test_find_calendar_item_id_matches_item_type():
    calendar_items = [
        {"Id": "abc-123", "ItemType": "Activity"},
        {"Id": "def-456", "ItemType": "MealPlan"},
        {"Id": "ghi-789", "ItemType": "Diary"},
    ]
    assert LkosKitaApiClient.find_calendar_item_id(calendar_items, "MealPlan") == "def-456"
    assert LkosKitaApiClient.find_calendar_item_id(calendar_items, "Diary") == "ghi-789"


def test_find_calendar_item_id_returns_none_when_absent():
    assert LkosKitaApiClient.find_calendar_item_id([], "MealPlan") is None
    assert LkosKitaApiClient.find_calendar_item_id(None, "MealPlan") is None
    calendar_items = [{"Id": "abc-123", "ItemType": "Activity"}]
    assert LkosKitaApiClient.find_calendar_item_id(calendar_items, "MealPlan") is None


# ---------------------------------------------------------------------
# extract_journal_events() - "Tagesjournal" (SleepRegistration/
# HealthStatus calendar items, distinct from the diary_today sensor)
# ---------------------------------------------------------------------


def test_extract_journal_events_filters_to_journal_item_types_only():
    calendar_items = [
        {"Id": "a", "ItemType": "Diary"},
        {"Id": "b", "ItemType": "MealPlan"},
        {"Id": "c", "ItemType": "HealthStatus", "StatusType": "DiaperChange"},
        {"Id": "d", "ItemType": "SleepRegistration", "SleepStatus": "Sleep"},
        {"Id": "e", "ItemType": "Activity"},
    ]
    events = LkosKitaApiClient.extract_journal_events(calendar_items)
    ids = {e["id"] for e in events}
    assert ids == {"c", "d"}


def test_extract_journal_events_health_status_fields():
    calendar_items = [
        {
            "Id": "hs-1",
            "ItemType": "HealthStatus",
            "StartDate": "2026-12-09T10:15:00",
            "EndDate": "2026-12-09T10:15:00",
            "ChildId": 982956,
            "StatusType": "DiaperChange",
            "Quality": "Good",
            "TypeSpecificInformation": "nass",
            "Comment": "Alles gut",
            "TimeOfStatus": "10:15:00",
        }
    ]
    events = LkosKitaApiClient.extract_journal_events(calendar_items)
    assert events == [
        {
            "item_type": "HealthStatus",
            "id": "hs-1",
            "start": "2026-12-09T10:15:00",
            "end": "2026-12-09T10:15:00",
            "status_type": "DiaperChange",
            "quality": "Good",
            "info": "nass",
            "comment": "Alles gut",
            "time": "10:15:00",
        }
    ]


def test_extract_journal_events_sleep_registration_fields():
    calendar_items = [
        {
            "Id": "sr-1",
            "ItemType": "SleepRegistration",
            "StartDate": "2026-12-09T13:00:00",
            "SleepStatus": "Awake",
            "UnknownWakeupTime": True,
        }
    ]
    events = LkosKitaApiClient.extract_journal_events(calendar_items)
    assert events == [
        {
            "item_type": "SleepRegistration",
            "id": "sr-1",
            "start": "2026-12-09T13:00:00",
            "end": None,
            "sleep_status": "Awake",
            "unknown_wakeup_time": True,
        }
    ]


def test_extract_journal_events_filters_by_child_id_via_childid_field():
    calendar_items = [
        {"Id": "a", "ItemType": "HealthStatus", "ChildId": 100},
        {"Id": "b", "ItemType": "HealthStatus", "ChildId": 200},
    ]
    events = LkosKitaApiClient.extract_journal_events(calendar_items, child_id=100)
    assert {e["id"] for e in events} == {"a"}


def test_extract_journal_events_filters_by_child_id_via_recipients_fallback():
    # SleepRegistration has no ChildId in the decompiled model - falls
    # back to the Recipients list (same association as BaseCalendarItem).
    calendar_items = [
        {
            "Id": "a",
            "ItemType": "SleepRegistration",
            "Recipients": [{"Id": 100, "Name": "Max"}],
        },
        {
            "Id": "b",
            "ItemType": "SleepRegistration",
            "Recipients": [{"Id": 200, "Name": "Mia"}],
        },
    ]
    events = LkosKitaApiClient.extract_journal_events(calendar_items, child_id=100)
    assert {e["id"] for e in events} == {"a"}


def test_extract_journal_events_no_association_signal_fails_open():
    # Neither ChildId nor a usable Recipients list - must not be dropped.
    calendar_items = [{"Id": "a", "ItemType": "HealthStatus"}]
    events = LkosKitaApiClient.extract_journal_events(calendar_items, child_id=100)
    assert {e["id"] for e in events} == {"a"}


def test_extract_journal_events_never_raises_on_malformed_input():
    assert LkosKitaApiClient.extract_journal_events(None) == []
    assert LkosKitaApiClient.extract_journal_events([]) == []
    assert LkosKitaApiClient.extract_journal_events("not-a-list") == []
    assert LkosKitaApiClient.extract_journal_events([None, 123, "x", {"no": "itemtype"}]) == []
    # Weird/garbage field types inside a recognized item must not raise.
    weird = [
        {
            "Id": "x",
            "ItemType": "HealthStatus",
            "ChildId": "not-an-int",
            "Recipients": "not-a-list",
            "StatusType": 12345,
        }
    ]
    events = LkosKitaApiClient.extract_journal_events(weird, child_id=1)
    assert len(events) == 1
    assert events[0]["status_type"] == "12345"


@pytest.mark.asyncio
async def test_get_mealplan_uses_item_id_path():
    """Regression test for the 404 bug: must call /calendar/details/{item_id}
    (a calendar-item Id, e.g. a GUID), not a raw date string."""
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass", session_token="tok")
        with aioresponses() as m:
            m.get(
                f"{BASE_URL}/calendar/details/def-456/mealplan",
                status=200,
                payload={"Text": "Nudeln"},
            )
            data = await client.get_mealplan("def-456")
            assert data == {"Text": "Nudeln"}


def test_get_first_child_returns_first_entry():
    me_data = {"Id": 42, "Children": [{"Id": 99, "Name": "Testkind", "State": "CheckedIn"}]}
    child = LkosKitaApiClient.get_first_child(me_data)
    assert child == {"Id": 99, "Name": "Testkind", "State": "CheckedIn"}


def test_get_first_child_handles_missing_or_empty():
    assert LkosKitaApiClient.get_first_child({"Id": 1}) is None
    assert LkosKitaApiClient.get_first_child(None) is None


def test_extract_child_state_returns_value():
    assert LkosKitaApiClient.extract_child_state({"State": "CheckedIn"}) == "CheckedIn"
    assert LkosKitaApiClient.extract_child_state({"state": "CheckedOut"}) == "CheckedOut"


def test_extract_child_state_handles_missing():
    assert LkosKitaApiClient.extract_child_state({}) is None
    assert LkosKitaApiClient.extract_child_state(None) is None


def test_extract_child_institution_id_returns_int():
    assert LkosKitaApiClient.extract_child_institution_id({"InstitutionId": "55"}) == 55
    assert LkosKitaApiClient.extract_child_institution_id({"institutionId": 7}) == 7


def test_extract_child_institution_id_handles_missing_or_invalid():
    assert LkosKitaApiClient.extract_child_institution_id({}) is None
    assert LkosKitaApiClient.extract_child_institution_id(None) is None
    assert LkosKitaApiClient.extract_child_institution_id({"InstitutionId": "abc"}) is None


def test_find_attendance_day_matches_nested_structure():
    attendance_weeks = {
        "Weeks": [
            {
                "Days": [
                    {"Date": "2026-12-08T00:00:00", "actions": []},
                    {"Date": "2026-12-09T00:00:00", "actions": ["CheckIn@08:00"]},
                ]
            }
        ]
    }
    day = LkosKitaApiClient.find_attendance_day(attendance_weeks, "2026-12-09")
    assert day == {"Date": "2026-12-09T00:00:00", "actions": ["CheckIn@08:00"]}


def test_find_attendance_day_returns_none_when_absent():
    assert LkosKitaApiClient.find_attendance_day([], "2026-12-09") is None
    assert LkosKitaApiClient.find_attendance_day(None, "2026-12-09") is None
    assert (
        LkosKitaApiClient.find_attendance_day([{"Date": "2026-12-01"}], "2026-12-09") is None
    )


@pytest.mark.asyncio
async def test_get_attendance_weeks_uses_child_and_institution_id():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass", session_token="tok")
        with aioresponses() as m:
            m.get(
                f"{BASE_URL}/users/99/schedule/attendanceWeeks/55",
                status=200,
                payload={"Days": [{"Date": "2026-12-09", "actions": ["CheckIn@08:00"]}]},
            )
            data = await client.get_attendance_weeks(99, 55)
            assert data["Days"][0]["actions"] == ["CheckIn@08:00"]


# ---------------------------------------------------------------------
# flatten_calendar_items() - root-cause fix for the Day-wrapper bug.
#
# Live-confirmed: GET /calendar/calendaritems/{start}/{end} returns a
# list of per-day wrapper dicts ({"Day": ..., "CalendarItems": [...],
# "DayIcon": ...}), NOT a flat item list. find_calendar_item_id(),
# extract_journal_events() and calendar.py's async_get_events() all used
# to iterate the wrapper list directly, so item.get("ItemType") was
# always None. See tests/fixtures/real_calendar_sample_2026-12-09.json
# for a real, live-captured response used below.
# ---------------------------------------------------------------------

import json as _json
from pathlib import Path as _Path

from custom_components.lkos_kita.api import flatten_calendar_items

_FIXTURE_DIR = _Path(__file__).resolve().parent / "fixtures"


def _load_fixture(name: str):
    with open(_FIXTURE_DIR / name, encoding="utf-8") as fh:
        return _json.load(fh)


def test_flatten_calendar_items_day_wrapper_shape():
    raw = [
        {
            "Day": "2026-12-09T00:00:00",
            "CalendarItems": [
                {"Id": "a", "ItemType": "Diary"},
                {"Id": "b", "ItemType": "HealthStatus"},
            ],
            "DayIcon": "x",
        },
        {
            "Day": "2026-12-10T00:00:00",
            "CalendarItems": [{"Id": "c", "ItemType": "Activity"}],
            "DayIcon": "y",
        },
    ]
    flat = flatten_calendar_items(raw)
    assert [item["Id"] for item in flat] == ["a", "b", "c"]


def test_flatten_calendar_items_wrapper_with_missing_or_non_list_items():
    # A day with no usable CalendarItems must contribute nothing, not raise.
    raw = [
        {"Day": "2026-12-09T00:00:00", "CalendarItems": [{"Id": "a", "ItemType": "Diary"}]},
        {"Day": "2026-12-10T00:00:00", "CalendarItems": None},
        {"Day": "2026-12-11T00:00:00"},
        "not-a-dict",
    ]
    flat = flatten_calendar_items(raw)
    assert [item["Id"] for item in flat] == ["a"]


def test_flatten_calendar_items_flat_list_passthrough():
    """Backward compatibility: a genuinely flat list (no wrapper) must
    pass through unchanged - existing tests built before this fix (and
    any future API variant that drops the Day-wrapper) must keep working.
    """
    raw = [
        {"Id": "a", "ItemType": "Activity"},
        {"Id": "b", "ItemType": "MealPlan"},
    ]
    assert flatten_calendar_items(raw) == raw


def test_flatten_calendar_items_non_list_returns_empty():
    assert flatten_calendar_items(None) == []
    assert flatten_calendar_items({"not": "a list"}) == []
    assert flatten_calendar_items("garbage") == []
    assert flatten_calendar_items([]) == []


def test_flatten_calendar_items_week_nested_day_wrapper_shape():
    """ROOT CAUSE FIX (0.16.2): live-confirmed bug report for a multi-week

    range query (2026-12-14..2027-01-13): the API paginated the response
    by week - a list of week-wrapper dicts, each carrying its own
    per-day wrappers under ``Days`` (one nesting level deeper than the
    single flat list of day-wrappers the original 0.9.0 fix assumed)::

        [{"WeekStart": ..., "Days": [
            {"Day": ..., "CalendarItems": [ {...ItemType...}, ... ]},
        ]}, ...]

    The old autodetection only checked whether a TOP-LEVEL element
    carried a ``CalendarItems`` key directly - a week-wrapper only has
    ``WeekStart``/``Days``, so autodetection silently fell through to
    "already flat" and returned the week-wrapper dicts themselves
    (no ``ItemType``), dropping every item - confirmed live via debug
    log: an Absence (``DayOff``) item for 2026-12-14 and several
    InstitutionHoliday (``Winterferien``) items for 2026-12-23..2027-01-03
    were present in the raw API response but `calendar.async_get_events`
    returned zero events for exactly this range.
    """
    raw = [
        {
            "WeekStart": "2026-12-14T00:00:00",
            "Days": [
                {
                    "Day": "2026-12-14T00:00:00",
                    "CalendarItems": [
                        {
                            "Id": 1700099,
                            "AbsenceType": "DayOff",
                            "StartDate": "2026-12-14T00:00:00",
                            "EndDate": "2026-12-14T23:59:59",
                            "Recipients": [{"Id": 982956, "Name": "Moritz Winter"}],
                            "ItemType": "Absence",
                        }
                    ],
                },
            ],
        },
        {
            "WeekStart": "2026-12-21T00:00:00",
            "Days": [
                {
                    "Day": "2026-12-23T00:00:00",
                    "CalendarItems": [
                        {
                            "Id": "holiday-1",
                            "ItemType": "InstitutionHoliday",
                            "AdditionalInformation": "Winterferien",
                            "StartDate": "2026-12-23T00:00:00",
                            "EndDate": "2027-01-03T23:59:59",
                            # Deliberately NO "Recipients" - an
                            # institution-wide closure has no per-child
                            # recipient list, it applies to every child.
                        }
                    ],
                },
            ],
        },
    ]
    flat = flatten_calendar_items(raw)
    assert [item["Id"] for item in flat] == [1700099, "holiday-1"]


def test_find_calendar_item_id_handles_real_day_wrapper_fixture():
    """Regression test: with the raw Day-wrapper response, the Diary
    item's real Id (1043899) must be found - this previously returned
    None unconditionally because of the wrapper bug."""
    raw = _load_fixture("real_calendar_sample_2026-12-09.json")
    assert LkosKitaApiClient.find_calendar_item_id(raw, "Diary") == 1043899
    assert LkosKitaApiClient.find_calendar_item_id(raw, "CheckinStatus") == 1657993
    assert LkosKitaApiClient.find_calendar_item_id(raw, "MealPlan") is None


def test_extract_journal_events_handles_real_day_wrapper_fixture():
    """Regression test: the live fixture for 2026-12-09 carries 4
    HealthStatus entries (2x MealTime, 2x DiaperChange) nested inside a
    single Day wrapper. Before the fix this always returned []."""
    raw = _load_fixture("real_calendar_sample_2026-12-09.json")
    events = LkosKitaApiClient.extract_journal_events(raw)
    assert len(events) == 4
    assert {e["id"] for e in events} == {
        "ecb0477a-a7f3-f111-9cdf-845503db6343",
        "897d40a2-adf3-f111-9cdf-845503db6343",
        "847f2834-b9f3-f111-9cdf-845503db6343",
        "fdf68111-c0f3-f111-9cdf-845503db6343",
    }
    status_types = sorted(e["status_type"] for e in events)
    assert status_types == ["DiaperChange", "DiaperChange", "MealTime", "MealTime"]


def test_find_calendar_item_id_handles_institution_holiday_in_day_wrapper():
    """Additional case from live-observed real fields: InstitutionHoliday
    ('Winterferien', 23./24.12.) with AdditionalInformation."""
    raw = [
        {
            "Day": "2026-12-23T00:00:00",
            "CalendarItems": [
                {
                    "Id": 9001,
                    "ItemType": "InstitutionHoliday",
                    "AdditionalInformation": "Winterferien",
                    "StartDate": "2026-12-23T00:00:00",
                    "EndDate": "2026-12-24T23:59:59",
                }
            ],
        }
    ]
    assert LkosKitaApiClient.find_calendar_item_id(raw, "InstitutionHoliday") == 9001


def test_extract_journal_events_ignores_absence_and_holiday_in_day_wrapper():
    """Absence (DayOff, 14.12.) and InstitutionHoliday are NOT journal
    item types (SleepRegistration/HealthStatus only) - must stay excluded
    even after the wrapper fix, while a real HealthStatus in the same
    wrapped day is still found."""
    raw = [
        {
            "Day": "2026-12-14T00:00:00",
            "CalendarItems": [
                {
                    "Id": 9002,
                    "ItemType": "Absence",
                    "AbsenceType": "DayOff",
                    "AbsenceTypeId": 3,
                    "StartDate": "2026-12-14T00:00:00",
                },
                {
                    "Id": 9003,
                    "ItemType": "HealthStatus",
                    "StatusType": "MealTime",
                    "StartDate": "2026-12-14T09:00:00",
                },
            ],
        }
    ]
    events = LkosKitaApiClient.extract_journal_events(raw)
    assert {e["id"] for e in events} == {9003}
