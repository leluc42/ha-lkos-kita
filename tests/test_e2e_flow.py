"""End-to-end test: successful config_flow -> coordinator refresh with same token."""
from __future__ import annotations

from datetime import date

import aiohttp
import pytest
from aioresponses import aioresponses

from custom_components.lkos_kita.config_flow import LkosKitaConfigFlow
from custom_components.lkos_kita.const import (
    CONF_INSTANCE_GUID,
    CONF_PASSWORD,
    CONF_SESSION_TOKEN,
    CONF_USERNAME,
)
from custom_components.lkos_kita.coordinator import LkosKitaCoordinator
from custom_components.lkos_kita.__init__ import async_setup_entry
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed

# /users/me payload shared across these e2e tests: includes a child (Id 99)
# so the coordinator resolves a child id for /users/{childId}/dailymessages
# instead of (incorrectly) using the parent's own user id (42) - see
# coordinator.py::_ensure_child_id / api.py::get_daily_messages.
ME_PAYLOAD = {
    "id": 42,
    "Children": [{"Id": 99, "Name": "Testkind", "State": "CheckedIn"}],
}

# The coordinator always requests today's date (HA-Tag via _ha_today_iso()),
# so the mocked calendar-items URL below must track the real "today" instead
# of a value hardcoded at the time these tests were written - otherwise the
# mock silently stops matching the moment the wall-clock date moves on, and
# aioresponses raises a connection error for the un-mocked URL instead of
# returning the intended payload/status (this, not the Day-wrapper shape,
# was the actual cause of the 3 e2e failures: the hardcoded "2026-12-09"
# URL never matched calls made on later dates, so get_calendar_items always
# hit a connection error - a non-auth LkosKitaApiError - which _safe_call
# treats as a non-fatal per-endpoint failure, never surfacing as the
# LkosKitaAuthError needed to trigger reauth or populate mealplan/diary).
TODAY = date.today().isoformat()
CALENDAR_ITEMS_URL = f"https://apilkos.nemborn.com/calendar/calendaritems/{TODAY}/{TODAY}"

# /calendar/calendaritems/{start}/{end} payload: the real API returns a list
# of per-day "Day wrapper" dicts with the actual items nested under
# "CalendarItems" (see api.py::flatten_calendar_items) - NOT a flat item
# list. The mealplan/diary detail calls use these items' own "Id", not the
# raw date - see coordinator.py::_fetch_mealplan_and_diary /
# api.py::get_mealplan/get_diary.
CALENDAR_ITEMS_PAYLOAD = [
    {
        "Day": f"{TODAY}T00:00:00",
        "CalendarItems": [
            {"Id": "mealplan-item-1", "ItemType": "MealPlan"},
            {"Id": "diary-item-1", "ItemType": "Diary"},
        ],
        "DayIcon": None,
        "DayIconColor": None,
        "DayDarkTextColor": False,
    }
]


@pytest.mark.asyncio
async def test_full_flow_config_to_coordinator_refresh():
    """Simulate: config_flow OTP success -> config entry -> coordinator refresh works."""
    hass = HomeAssistant()
    async with aiohttp.ClientSession() as session:
        hass.client_session = session

        with aioresponses() as m:
            # Phase 1: config_flow user step -> 409
            m.post(
                "https://apilkos.nemborn.com/auth/logon",
                status=409,
                payload={"Message": "Instance is not trusted."},
            )
            # Phase 2: config_flow OTP step
            m.post(
                "https://apilkos.nemborn.com/auth/challengev2",
                status=200,
                payload={},
            )
            m.put(
                "https://apilkos.nemborn.com/auth/challenge",
                status=200,
                payload={"SessionToken": "sess-from-flow"},
            )
            m.post(
                "https://apilkos.nemborn.com/apps/instances",
                status=200,
                payload={"InstanceGuid": "guid-from-flow"},
            )
            m.get(
                "https://apilkos.nemborn.com/users/me",
                status=200,
                payload=ME_PAYLOAD,
            )
            m.post(
                "https://apilkos.nemborn.com/users/42/apps/approvals",
                status=200,
                payload={},
            )
            # Phase 3+: async_setup_entry's _async_setup (fetch_user_id +
            # _ensure_child_id) plus every subsequent refresh's live
            # attendance_state re-fetch (see coordinator.py::
            # _fetch_attendance_state - no new endpoint, /users/me is just
            # called every cycle now instead of only once). ME_PAYLOAD is
            # constant across calls, so one repeating mock covers all of
            # them regardless of the exact call count.
            m.get(
                "https://apilkos.nemborn.com/users/me",
                status=200,
                payload=ME_PAYLOAD,
                repeat=True,
            )
            # Phase 4 & 5: First and second refresh - use simple payloads.
            # We don't care about exact values, just that calls succeed
            # without auth error.
            for _ in range(2):
                m.get(
                    CALENDAR_ITEMS_URL,
                    status=200,
                    payload=CALENDAR_ITEMS_PAYLOAD,
                )
            for payload in [
                {"meal": "pasta"},  # first refresh
                {"meal": "pizza"},  # second refresh
            ]:
                m.get(
                    "https://apilkos.nemborn.com/calendar/details/mealplan-item-1/mealplan",
                    status=200,
                    payload=payload,
                )
            for payload in [
                {"entry": "fun day"},
                {"entry": "another day"},
            ]:
                m.get(
                    "https://apilkos.nemborn.com/calendar/details/diary-item-1/diary",
                    status=200,
                    payload=payload,
                )
            # Dailymessages is called with the CHILD id (99), not the
            # parent's own user id (42) - see ME_PAYLOAD / coordinator.py.
            for payload in [
                [{"msg": "hello"}],
                [{"msg": "bye"}],
            ]:
                m.get(
                    "https://apilkos.nemborn.com/users/99/dailymessages",
                    status=200,
                    payload=payload,
                )
            for payload in [
                {"count": 0},
                {"count": 1},
            ]:
                m.get(
                    "https://apilkos.nemborn.com/mailsunread",
                    status=200,
                    payload=payload,
                )

            # --- Run the flow ---
            flow = LkosKitaConfigFlow()
            flow.hass = hass

            # Step 1: user form submission
            result = await flow.async_step_user(
                {CONF_USERNAME: "testuser", CONF_PASSWORD: "testpass"}
            )
            assert result["type"] == "form"

            # Step 2: OTP submission
            result = await flow.async_step_otp({"one_time_code": "123456"})
            assert result["type"] == "create_entry"

            entry_data = result["data"]
            assert entry_data[CONF_USERNAME] == "testuser"
            assert entry_data[CONF_PASSWORD] == "testpass"
            assert entry_data[CONF_INSTANCE_GUID] == "guid-from-flow"
            assert entry_data[CONF_SESSION_TOKEN] == "sess-from-flow"

            # Setup entry
            entry = ConfigEntry(data=entry_data)
            entry.hass = hass
            setup_ok = await async_setup_entry(hass, entry)
            assert setup_ok is True
            assert entry.runtime_data is not None
            coordinator: LkosKitaCoordinator = entry.runtime_data

            # First refresh - should succeed without ConfigEntryAuthFailed
            data1 = await coordinator.async_config_entry_first_refresh()
            assert data1 is not None
            assert data1["mealplan"] in ({"meal": "pasta"}, {"meal": "pizza"})
            assert data1["diary"] in ({"entry": "fun day"}, {"entry": "another day"})
            assert data1["daily_messages"] == [{"msg": "hello"}] or data1[
                "daily_messages"
            ] == [{"msg": "bye"}]
            assert "unread_mail" in data1
            assert "fetched_date" in data1
            assert data1["attendance_state"] == "CheckedIn"
            assert coordinator.data == data1

            # Second refresh - should also succeed
            data2 = await coordinator._async_update_data()
            assert data2 is not None
            assert "mealplan" in data2
            assert data2["attendance_state"] == "CheckedIn"
            # Note: mock coordinator only updates .data in async_config_entry_first_refresh,
            # so we check return value instead of coordinator.data


@pytest.mark.asyncio
async def test_coordinator_refresh_reauth_on_expired_session():
    """If session expires, coordinator re-logs-in and updates entry token."""
    hass = HomeAssistant()
    async with aiohttp.ClientSession() as session:
        hass.client_session = session

        entry_data = {
            CONF_USERNAME: "testuser",
            CONF_PASSWORD: "testpass",
            CONF_INSTANCE_GUID: "existing-guid",
            CONF_SESSION_TOKEN: "expired-token",
        }
        entry = ConfigEntry(data=entry_data)
        entry.hass = hass

        with aioresponses() as m:
            # Setup: users/me for _async_setup (fetch_user_id + child id),
            # plus the retry block's own fetch_user_id and live
            # attendance_state re-fetch later on - ME_PAYLOAD is constant,
            # so one repeating mock covers any number of calls.
            m.get(
                "https://apilkos.nemborn.com/users/me",
                status=200,
                payload=ME_PAYLOAD,
                repeat=True,
            )
            await async_setup_entry(hass, entry)
            coordinator: LkosKitaCoordinator = entry.runtime_data

            # First call (get_calendar_items) -> 401 (session expired)
            m.get(
                CALENDAR_ITEMS_URL,
                status=401,
                payload={"error": "unauthorized"},
            )
            # Re-authentication via try_logon
            m.post(
                "https://apilkos.nemborn.com/auth/logon",
                status=200,
                payload={"SessionToken": "new-refreshed-token"},
            )
            m.get(
                CALENDAR_ITEMS_URL,
                status=200,
                payload=CALENDAR_ITEMS_PAYLOAD,
            )
            m.get(
                "https://apilkos.nemborn.com/calendar/details/mealplan-item-1/mealplan",
                status=200,
                payload={"meal": "refreshed"},
            )
            m.get(
                "https://apilkos.nemborn.com/calendar/details/diary-item-1/diary",
                status=200,
                payload={"entry": "refreshed"},
            )
            m.get(
                "https://apilkos.nemborn.com/users/99/dailymessages",
                status=200,
                payload=[{"msg": "refreshed"}],
            )
            m.get(
                "https://apilkos.nemborn.com/mailsunread",
                status=200,
                payload={"count": 0},
            )

            # Call _async_update_data directly and check RETURN VALUE (not coordinator.data)
            data = await coordinator._async_update_data()

            # Should have updated the entry's session token
            assert entry.data[CONF_SESSION_TOKEN] == "new-refreshed-token"
            assert data["attendance_state"] == "CheckedIn"
            assert data is not None
            assert data["mealplan"] == {"meal": "refreshed"}
            assert data["diary"] == {"entry": "refreshed"}
            assert data["daily_messages"] == [{"msg": "refreshed"}]
            assert data["unread_mail"] == {"count": 0}


@pytest.mark.asyncio
async def test_coordinator_refresh_reauth_fails_raises_configentryauthfailed():
    """If re-auth also fails, ConfigEntryAuthFailed is raised (triggers HA reauth flow)."""
    hass = HomeAssistant()
    async with aiohttp.ClientSession() as session:
        hass.client_session = session

        entry_data = {
            CONF_USERNAME: "testuser",
            CONF_PASSWORD: "testpass",
            CONF_INSTANCE_GUID: "existing-guid",
            CONF_SESSION_TOKEN: "expired-token",
        }
        entry = ConfigEntry(data=entry_data)
        entry.hass = hass

        with aioresponses() as m:
            # Setup: users/me for _async_setup (fetch_user_id + child id)
            m.get(
                "https://apilkos.nemborn.com/users/me",
                status=200,
                payload=ME_PAYLOAD,
                repeat=True,
            )
            await async_setup_entry(hass, entry)
            coordinator: LkosKitaCoordinator = entry.runtime_data

            # First batch: 401 on the first real data call (get_calendar_items)
            m.get(
                CALENDAR_ITEMS_URL,
                status=401,
                payload={"error": "unauthorized"},
            )
            # Re-auth also fails (wrong password or instance un-trusted)
            m.post(
                "https://apilkos.nemborn.com/auth/logon",
                status=401,
                payload={"error": "unauthorized"},
            )

            with pytest.raises(ConfigEntryAuthFailed):
                await coordinator._async_update_data()
