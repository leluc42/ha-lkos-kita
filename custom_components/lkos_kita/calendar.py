"""Calendar platform for the LK Osnabrück Kita integration.

Exposes real, dated appointments as Home Assistant ``calendar.*`` events,
separate from the ``sensor.*`` entities in ``sensor.py`` which cover
MealPlan/Diary/attendance/messages.

Which ``ItemType`` values are "real appointments" was identified from a
fresh jadx decompilation of the APK (``dk.assemble.bnet.calendar.models``):

    CalendarItemType enum: Activity, Invitation, Diary, MealPlan, Playdate,
    SleepRegistration, CheckinStatus, ParentDialog, Absence, DailyMessage,
    HealthStatus, SectionHeader, InstitutionHoliday, WorkHours, Generic,
    Unknown

Each value has a matching ``*CalendarItem`` model class under
``dk.assemble.bnet.calendar.models.typeitems``. Classified as a real,
schedulable appointment (-> included in ``EVENT_ITEM_TYPES`` below) if the
model represents a date-bound thing that happens, as opposed to a daily
report/status snapshot:

- ``Activity`` (ActivityCalendarItem: ``Title``) - a Kita activity/outing.
- ``Invitation`` (InvitationCalendarItem: ``Title``, ``ContentHtml``) - an
  invitation to an event (e.g. a parents' evening).
- ``Playdate`` (PlayDateCalendarItem: ``HostChildName``,
  ``InviteeChildrenNames``) - a scheduled playdate.
- ``ParentDialog`` (ParentDialogCalendarItem: ``Title``) - a parent-teacher
  conference slot.
- ``InstitutionHoliday`` (InstitutionHolidayCalendarItem:
  ``AdditionalInformation``) - a Kita closure/holiday period.
- ``Absence`` - a child's planned absence (e.g. a parent-reported day
  off). CONFIRMED against real live traffic (see
  ``tests/fixtures/real_calendar_sample_2026-12-09.json`` /
  ``AbsenceCalendarItem`` shape): ``AbsenceType`` (e.g. ``"DayOff"``),
  ``AbsenceTypeId``, ``StartDate``/``EndDate``, ``Recipients``, ``Id``,
  ``ItemSubType``. Unlike the item types above (reconstructed from the
  decompiled APK only, never seen live), this one has verified
  real-world field names.

Deliberately NOT included (status/report items, not appointments, or
already covered by sensor.py): ``Diary``, ``MealPlan`` (sensor.py),
``SleepRegistration``, ``CheckinStatus``, ``HealthStatus``,
``DailyMessage``, ``SectionHeader`` (pure UI grouping, no own data),
``WorkHours`` (no dedicated model class found), ``Generic`` (dynamic/
untyped shape, no confirmed fields), ``Unknown``. Any ``ItemType`` not in
``EVENT_ITEM_TYPES`` - including values not yet seen at all - is silently
ignored here, by design: unknown types must never crash this entity.

None of this has been verified against a live non-empty response (same
caveat as sensor.py/api.py - see their module docstrings); field names are
reconstructed from the decompiled Java model classes only.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, time, timedelta
from typing import Any

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from .absences import (
    absence_types_in,
    apply_detail,
    detail_candidate_ids,
    merge_absence_details,
    needs_detail,
)
from .api import flatten_calendar_items
from .const import CONF_USERNAME, DOMAIN
from .coordinator import LkosKitaConfigEntry, LkosKitaCoordinator
from .holidays import holiday_periods

_LOGGER = logging.getLogger(__name__)

# Upper bound of GET /absence/{id} lookups per calendar request.
MAX_ABSENCE_DETAIL_LOOKUPS = 10

# See module docstring for the per-ItemType reasoning.
EVENT_ITEM_TYPES = {
    "Activity",
    "Invitation",
    "Playdate",
    "ParentDialog",
    "InstitutionHoliday",
    "Absence",
}

# AbsenceType -> German display label, for known values seen in real live
# traffic or documented in the decompiled AbsenceType enum. Unknown values
# fall back to the raw AbsenceType string itself (see _item_title) rather
# than a generic placeholder, so a not-yet-mapped absence reason is still
# shown verbatim instead of being hidden or mislabeled.
_ABSENCE_TYPE_LABELS = {
    "DayOff": "Frei",
    "Illness": "Krankheit",
}


def _item_title(item: dict[str, Any], item_type: str) -> str:
    """Best-effort event summary/title for one calendar-item dict."""
    title = item.get("Title") or item.get("title")
    if title:
        return str(title)
    if item_type == "Playdate":
        host = item.get("HostChildName") or item.get("hostChildName")
        invitees = item.get("InviteeChildrenNames") or item.get("inviteeChildrenNames") or []
        if host and isinstance(invitees, list) and invitees:
            return f"Spieltermin: {host} + {', '.join(str(i) for i in invitees)}"
        if host:
            return f"Spieltermin: {host}"
        return "Spieltermin"
    if item_type == "InstitutionHoliday":
        return "Kita geschlossen"
    if item_type == "Absence":
        raw_absence_type = item.get("AbsenceType") or item.get("absenceType")
        if raw_absence_type:
            label = _ABSENCE_TYPE_LABELS.get(str(raw_absence_type), str(raw_absence_type))
            cause = item.get("Cause") or item.get("cause")
            if str(raw_absence_type) == "Illness" and cause:
                return f"Abwesend: {label} ({cause})"
            return f"Abwesend: {label}"
        return "Abwesend"
    return item_type


def _item_description(item: dict[str, Any], item_type: str) -> str | None:
    """Best-effort event description, if the item type has one."""
    if item_type == "Invitation":
        html = item.get("ContentHtml") or item.get("contentHtml")
        if html:
            return str(html)
    if item_type == "InstitutionHoliday":
        info = item.get("AdditionalInformation") or item.get("additionalInformation")
        if info:
            return str(info)
    if item_type == "Absence":
        raw_absence_type = item.get("AbsenceType") or item.get("absenceType")
        parts: list[str] = []
        if raw_absence_type and str(raw_absence_type) in _ABSENCE_TYPE_LABELS:
            # Known value: title already shows the translated label, so
            # the description carries the raw AbsenceType for reference.
            parts.append(f"AbsenceType: {raw_absence_type}")
        comment = item.get("Comment") or item.get("comment")
        if comment:
            parts.append(f"Kommentar: {comment}")
        if parts:
            return "\n".join(parts)
    return None


def _parse_dt(value: Any) -> datetime | None:
    """Best-effort ISO-datetime parse that never raises.

    ROOT CAUSE FIX (0.23.0): live traffic confirmed the API returns
    *naive* ISO datetime strings with no UTC offset/``Z`` suffix at all
    (e.g. ``"2026-12-23T00:00:00"``) for ``StartDate``/``EndDate`` on
    real ``InstitutionHoliday``/``Absence`` items. Real Home Assistant's
    ``CalendarEvent.__post_init__`` rejects naive datetimes outright
    (``HomeAssistantError: Failed to validate CalendarEvent: Expected
    all values to have a timezone``) - a check the hand-written mock
    ``CalendarEvent`` stub in ``tests/conftest.py`` did not replicate,
    so the whole test suite stayed green while every single real event
    silently failed to build (caught by the blanket ``except Exception``
    in ``item_to_calendar_event`` and merely DEBUG-logged) - this
    calendar entity showed 0 events live despite confirmed non-empty
    raw API data, the exact same "mock too permissive" failure mode as
    the 0.18.0/0.18.1 ``button.py`` MRO crash. Fixed by localizing any
    naive result to Home Assistant's configured local timezone
    (``dt_util.DEFAULT_TIME_ZONE``) via ``replace()`` - the naive string
    already represents local wall-clock time for that day, so this
    attaches the correct zone rather than shifting the clock time.
    """
    if not value:
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        try:
            text = str(value)
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            parsed = datetime.fromisoformat(text)
        except (ValueError, TypeError):
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
    return parsed


def _all_day_range(start: datetime, end: datetime | None) -> tuple[date, date]:
    """Absence start/end -> all-day (first day, exclusive end day) in HA's time zone.

    An end at exactly 00:00 counts as exclusive (``..T00:00:00`` of the next
    day), any other end time (e.g. ``23:59:59``) belongs to its own day.
    Missing/earlier end -> a single day.
    """
    tz = dt_util.DEFAULT_TIME_ZONE
    first = start.astimezone(tz).date()
    if end is None:
        return first, first + timedelta(days=1)
    local_end = end.astimezone(tz)
    last_excl = local_end.date() if local_end.time() == time.min else local_end.date() + timedelta(days=1)
    if last_excl <= first:
        last_excl = first + timedelta(days=1)
    return first, last_excl


def item_to_calendar_event(item: Any) -> CalendarEvent | None:
    """Convert one raw ``/calendar/calendaritems`` entry into a CalendarEvent.

    Returns ``None`` (never raises) for anything that isn't a recognized,
    date-bound appointment: not a dict, no ``ItemType``, an ``ItemType``
    outside ``EVENT_ITEM_TYPES``, or missing/unparseable ``StartDate``.
    A missing ``EndDate`` defaults to one hour after the start - the APK
    model marks it optional on several of these item types.
    """
    if not isinstance(item, dict):
        return None
    raw_type = item.get("ItemType") or item.get("itemType")
    if raw_type not in EVENT_ITEM_TYPES:
        return None
    item_type = str(raw_type)

    start = _parse_dt(item.get("StartDate") or item.get("startDate"))
    if start is None:
        return None
    end = _parse_dt(item.get("EndDate") or item.get("endDate"))
    if item_type == "Absence":
        start, end = _all_day_range(start, end)
    elif end is None or end <= start:
        end = start + timedelta(hours=1)

    try:
        return CalendarEvent(
            start=start,
            end=end,
            summary=_item_title(item, item_type),
            description=_item_description(item, item_type),
            uid=item.get("Id") or item.get("id"),
        )
    except Exception:  # pragma: no cover - defensive, a bad entity must not crash HA
        _LOGGER.debug("Could not build CalendarEvent from item %s", item, exc_info=True)
        return None


def _as_datetime(value: datetime | date) -> datetime:
    """Event start/end (datetime or all-day date) -> aware datetime (local midnight for dates)."""
    if isinstance(value, datetime):
        return value
    return datetime.combine(value, time.min, tzinfo=dt_util.DEFAULT_TIME_ZONE)


def _event_days(event: CalendarEvent) -> tuple[date, date]:
    """Inclusive local first/last day of an existing event (end is exclusive)."""
    first = _as_datetime(event.start).astimezone(dt_util.DEFAULT_TIME_ZONE)
    last = (_as_datetime(event.end) - timedelta(seconds=1)).astimezone(dt_util.DEFAULT_TIME_ZONE)
    return first.date(), max(last.date(), first.date())


def holiday_events(
    periods: list[dict[str, Any]],
    start: datetime,
    end: datetime,
    existing: list[CalendarEvent],
) -> list[CalendarEvent]:
    """All-day events ("Ferien: ..."/"Urlaub: ...") for periods inside [start, end).

    A period is skipped when an ``existing`` event covers exactly the same
    days and its summary contains the period title (no duplicate of e.g. an
    ``InstitutionHoliday`` item). End dates are inclusive in ``periods`` and
    exclusive in the events (HA all-day convention).
    """
    existing_days = [(e.summary or "", *_event_days(e)) for e in existing]
    events: list[CalendarEvent] = []
    for period in periods:
        first, last = period["start"], period["end"]
        first_dt = _as_datetime(first)
        end_dt = _as_datetime(last + timedelta(days=1))
        if not (first_dt < end and end_dt > start):
            continue
        title = period.get("title")
        if title and any(
            (first, last) == (s, e) and title.casefold() in summary.casefold()
            for summary, s, e in existing_days
        ):
            continue
        prefix = "Ferien" if period["kind"] == "holiday" else "Urlaub"
        try:
            events.append(
                CalendarEvent(
                    start=first,
                    end=last + timedelta(days=1),
                    summary=f"{prefix}: {title}" if title else prefix,
                    uid=f"lkos-{period['kind']}-{first.isoformat()}-{last.isoformat()}",
                )
            )
        except Exception:  # pragma: no cover - defensive
            _LOGGER.debug("Could not build holiday event %s", period, exc_info=True)
    return events


def _event_matches_child(item: dict[str, Any], child_name: str | None) -> bool:
    """Best-effort per-child filter using the ``Recipients`` field.

    ``/calendar/calendaritems`` is NOT child-scoped (no child-id
    parameter exists per the decompiled API, see api.py) - a per-child
    calendar entity can therefore only filter the shared, account-wide
    item list by matching a ``CalendarRecipient.Name`` (see sensor.py's
    ``_RECIPIENT_FIELDS``) against the child's own ``Name`` from
    ``/users/me``.

    ``child_name`` is ``None`` for the legacy entity (the one that
    existed before multi-child support) - it always returns True there,
    so behaviour for that entity is completely unchanged. If an item
    carries no ``Recipients`` at all (plausible and unverified live,
    given ``Recipients`` is only documented on a subset of item
    classes), it is kept for every child rather than dropped - showing
    an ambiguous appointment is safer than silently hiding a real one,
    matching this module's existing fail-open philosophy.
    """
    if not child_name:
        return True
    recipients = item.get("Recipients") or item.get("recipients")
    if not isinstance(recipients, list) or not recipients:
        return True
    for recipient in recipients:
        if isinstance(recipient, dict):
            name = recipient.get("Name") or recipient.get("name")
            if name and str(name) == child_name:
                return True
    return False


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LkosKitaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up LKOS Kita calendar entities from a config entry.

    children[0] (if any) is the LEGACY child: it keeps the exact
    unique_id/device used before multi-child support. Any further
    active (non-archived) children get their own additional calendar
    entity (best-effort filtered by Recipients, see
    _event_matches_child). 0 active children -> zero entities, no crash.
    """
    coordinator = entry.runtime_data
    username = entry.data[CONF_USERNAME]
    children = coordinator.children

    entities: list[LkosKitaCalendar] = []
    if children:
        legacy_child_name = children[0].get("name")
        entities.append(
            LkosKitaCalendar(
                coordinator,
                username,
                entry.entry_id,
                legacy_child_name=legacy_child_name,
            )
        )
        for child in children[1:]:
            entities.append(
                LkosKitaCalendar(coordinator, username, entry.entry_id, child=child)
            )
    async_add_entities(entities)


class LkosKitaCalendar(CalendarEntity):
    """Calendar entity for real appointments (Activity/Invitation/...).

    Unlike the sensors in sensor.py, this does NOT read from the
    coordinator's cached (today-only) ``coordinator.data`` - HA's calendar
    panel/``calendar.get_events``/automations ask for arbitrary ranges, so
    ``async_get_events`` calls
    ``LkosKitaCoordinator.async_fetch_calendar_range()`` directly for the
    requested range. That method reuses the coordinator's existing login/
    session-refresh logic instead of duplicating it here.
    """

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(
        self,
        coordinator: LkosKitaCoordinator,
        username: str,
        entry_id: str,
        child: dict[str, Any] | None = None,
        legacy_child_name: str | None = None,
    ) -> None:
        self.coordinator = coordinator
        self.hass = coordinator.hass
        self._child = child
        if child is None:
            # Legacy child (or single-child setup) - unique_id/device
            # unchanged from before multi-child support existed. The
            # device name ALWAYS shows the child's own name when it is
            # known (``legacy_child_name``, resolved by the caller from
            # ``coordinator.children[0]``) - exactly like any additional
            # child below. The username is only ever used as a fallback
            # if no child name could be resolved at all (e.g. /users/me
            # failed before the first successful refresh), so the device
            # never shows a blank name.
            self._attr_unique_id = f"{entry_id}_calendar"
            device_identifier = entry_id
            device_name = legacy_child_name or username
        else:
            self._attr_unique_id = f"{entry_id}_{child['id']}_calendar"
            device_identifier = f"{entry_id}_{child['id']}"
            device_name = child.get("name") or str(child["id"])
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device_identifier)},
            name=device_name,
            manufacturer="Assemble/Nemborn (inoffiziell)",
            model="LK Osnabrück Kita",
        )
        self._event: CalendarEvent | None = None

    @property
    def event(self) -> CalendarEvent | None:
        """Return the next upcoming (or currently running) event."""
        return self._event

    async def async_update(self) -> None:
        """Refresh the next-upcoming-event property.

        Looks 30 days ahead from "now" - mirrors the read-only example in
        the official CalendarEntity docs (self._client.get_next_event()),
        adapted to this API's date-range endpoint instead of a dedicated
        "next event" call, since none exists.
        """
        now = dt_util.now()
        start = now - timedelta(days=1)
        events = await self.async_get_events(self.hass, start, now + timedelta(days=30))
        upcoming: CalendarEvent | None = None
        for event in events:
            event_now = dt_util.now()
            if _as_datetime(event.end) > event_now:
                upcoming = event
                break
        self._event = upcoming

    def _absence_child_id(self) -> int | None:
        if self._child is not None:
            return self._child["id"]
        children = self.coordinator.children
        return children[0]["id"] if children else None

    async def _with_absence_details(self, flat_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Merge Cause/Comment into Absence items (history first, then detail fallback).

        Strictly fail-open: only if the window contains an Absence item is
        anything fetched, and any problem returns the items unchanged.
        """
        items = flat_items
        try:
            if not any(isinstance(i, dict) and i.get("ItemType") == "Absence" for i in items):
                return flat_items
            child_id = self._absence_child_id()
            if child_id is None:
                return flat_items
            types = absence_types_in(items)
            if types:
                histories = {
                    t: await self.coordinator.async_fetch_absence_history(child_id, t)
                    for t in types
                }
                items = merge_absence_details(items, histories, child_id)
        except Exception:  # noqa: BLE001 - deliberate fail-open
            _LOGGER.debug("Absence detail merge failed (non-fatal)", exc_info=True)
            return flat_items
        return await self._with_absence_detail_fallback(items, child_id)

    async def _with_absence_detail_fallback(
        self, items: list[dict[str, Any]], child_id: int
    ) -> list[dict[str, Any]]:
        """``GET /absence/{id}`` for Absence items still without Cause/Comment.

        Not live-confirmed. One lookup per distinct id (multi-day absences share
        it), at most ``MAX_ABSENCE_DETAIL_LOOKUPS`` per request; fail-open.
        """
        try:
            details: dict[tuple[str, ...], dict[str, str]] = {}
            out = []
            for item in items:
                if not needs_detail(item):
                    out.append(item)
                    continue
                key = tuple(detail_candidate_ids(item))
                if key not in details:
                    if len(details) >= MAX_ABSENCE_DETAIL_LOOKUPS:
                        out.append(item)
                        continue
                    details[key] = await self.coordinator.async_fetch_absence_detail(
                        child_id, list(key)
                    )
                out.append(apply_detail(item, details[key]))
            return out
        except Exception:  # noqa: BLE001 - deliberate fail-open
            _LOGGER.debug("Absence detail fallback failed (non-fatal)", exc_info=True)
            return items

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """Return real appointments overlapping [start_date, end_date].

        ``start_date``/``end_date`` are supplied by HA (calendar panel,
        ``calendar.get_events`` action, automation triggers) in its local
        timezone; both are forwarded as plain ``yyyy-mm-dd`` dates to
        ``GET /calendar/calendaritems/{start}/{end}`` (see api.py
        ``get_calendar_items`` - already generic over any date range, no
        separate API method was needed for this). For an additional
        (non-legacy) child, results are best-effort filtered by
        Recipients - see _event_matches_child().

        The raw response is a list of per-day "Day wrapper" dicts (each
        with its own items nested under ``CalendarItems``), NOT a flat
        item list - see ``api.flatten_calendar_items`` for the root-cause
        bug this fixes (without it, every wrapper dict was treated as if
        it WERE an item, so ``ItemType`` was always missing and this
        entity never produced a single real event).
        """
        start_str = start_date.date().isoformat()
        end_str = end_date.date().isoformat()
        raw_items = await self.coordinator.async_fetch_calendar_range(start_str, end_str)
        if not isinstance(raw_items, list):
            return []
        flat_items = await self._with_absence_details(flatten_calendar_items(raw_items))

        child_name = self._child.get("name") if self._child else None
        events: list[CalendarEvent] = []
        for item in flat_items:
            if isinstance(item, dict) and not _event_matches_child(item, child_name):
                continue
            event = item_to_calendar_event(item)
            if event is not None:
                events.append(event)
        events.extend(self._holiday_events(start_date, end_date, events))
        events.sort(key=lambda e: _as_datetime(e.start))
        return events

    def _holiday_events(
        self, start: datetime, end: datetime, existing: list[CalendarEvent]
    ) -> list[CalendarEvent]:
        """Ferien/Urlaub of this child from the cached coordinator payload (fail-open)."""
        try:
            data = getattr(self.coordinator, "data", None) or {}
            if self._child is None:
                payload = data.get("holidays")
            else:
                children = data.get("children") or {}
                payload = (children.get(str(self._child["id"])) or {}).get("holidays")
            if not isinstance(payload, dict):
                return []
            periods = holiday_periods(payload.get("holiday"), payload.get("vacation"))
            return holiday_events(periods, start, end, existing)
        except Exception:  # noqa: BLE001 - deliberate fail-open
            _LOGGER.debug("Holiday events failed (non-fatal)", exc_info=True)
            return []
