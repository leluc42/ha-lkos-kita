"""Sensor platform for the LK Osnabrück Kita integration."""
from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_USERNAME, DOMAIN, ENTITY_GROUPS
from .entity import (
    HELPER_ABHOLUNG_ABHOLZEIT,
    HELPER_ABHOLUNG_ANKUNFT,
    HELPER_ABHOLUNG_DATUM,
    HELPER_ABHOLUNG_FREITEXT,
    HELPER_ABHOLUNG_KOMMENTAR,
    HELPER_ABHOLUNG_PERSON,
    add_helper_listener,
    get_krankmeldung_helpers,
    group_device_info,
)
from .services import build_abholung_preview
from .common import format_hhmm
from .bulletin import summarize_bulletin
from .checkin_message import todays_checkin_message
from .holidays import summarize_holidays
from .openinghours import summarize_opening_hours
from .mails import summarize_mailbox, unread_count_from
from .messenger import summarize_messenger
from .pickups import summarize_pickup_persons
from .common import get_ci, html_to_text, local_today
from .coordinator import LkosKitaConfigEntry, LkosKitaCoordinator

_LOGGER = logging.getLogger(__name__)

SENSOR_DESCRIPTIONS: tuple[SensorEntityDescription, ...] = (
    SensorEntityDescription(
        key="mealplan_today",
        name="Essensplan heute",
        icon="mdi:food-fork-drink",
    ),
    SensorEntityDescription(
        key="diary_today",
        name="Tagesbericht heute",
        icon="mdi:notebook-outline",
    ),
    SensorEntityDescription(
        key="daily_journal",
        name="Tagesjournal",
        icon="mdi:clipboard-text-clock-outline",
        native_unit_of_measurement="Ereignisse",
    ),
    SensorEntityDescription(
        key="daily_messages",
        name="Tagesmitteilungen",
        icon="mdi:message-text-outline",
    ),
    SensorEntityDescription(
        key="unread_mail",
        name="Ungelesene Nachrichten",
        icon="mdi:email-outline",
        native_unit_of_measurement="",
    ),
    SensorEntityDescription(
        key="attendance_status",
        name="Anwesenheitsstatus",
        icon="mdi:account-check",
        # State stays the raw Child.State string; HA translates it on
        # display via entity.sensor.attendance_status.state (not an ENUM
        # device class on purpose: unknown values must show verbatim).
        translation_key="attendance_status",
    ),
)

# Per-child "last message" sensor: deliberately NOT part of
# SENSOR_DESCRIPTIONS above, because it is served by its own entity class
# (LkosKitaLastMessageSensor) rather than by LkosKitaSensor's key-switch.
# It reuses the very same coordinator data as the existing
# ``daily_messages`` counter sensor (no extra API call) - the counter
# sensor itself stays completely unchanged (state = number of messages).
LAST_MESSAGE_DESCRIPTION = SensorEntityDescription(
    key="last_message",
    name="Tagesmitteilung zuletzt",
    icon="mdi:message-text",
)

# Per-child "last journal event" sensor: like LAST_MESSAGE_DESCRIPTION
# above, served by its own entity class (LkosKitaLastJournalEventSensor)
# and reusing the very same coordinator payload as the existing
# ``daily_journal`` counter sensor (no extra API call). That counter
# sensor stays completely unchanged (state = number of events, attribute
# ``events`` = full list).
LAST_JOURNAL_EVENT_DESCRIPTION = SensorEntityDescription(
    key="last_journal_event",
    name="Letztes Tagesjournal-Ereignis",
    icon="mdi:clipboard-text-clock",
)

# Per-child "Essensplan Text"/"Tagesbericht Text" sensors: added in
# 0.14.0 alongside the revert of mealplan_today/diary_today's state
# back to the "verfügbar"/"unknown" placeholder (see LkosKitaSensor.
# native_value). These carry the actual content (today's meal text /
# the diary report text) that 0.13.0 had briefly put into
# mealplan_today/diary_today's own state - moved out into their own
# entities instead of repeating that breaking change. Same per-child
# device pattern and no-extra-API-call reuse as
# LAST_MESSAGE_DESCRIPTION/LAST_JOURNAL_EVENT_DESCRIPTION above: the
# mealplan/diary payload is account-wide (see coordinator.py
# _fetch_mealplan_and_diary docstring), so its content is identical on
# every child's sensor, exactly like mealplan_today/diary_today
# themselves already are.
MEALPLAN_TEXT_DESCRIPTION = SensorEntityDescription(
    key="essensplan_text",
    name="Essensplan Text",
    icon="mdi:food-fork-drink",
)
DIARY_TEXT_DESCRIPTION = SensorEntityDescription(
    key="tagesbericht_text",
    name="Text",
    icon="mdi:notebook-outline",
)

# Per-child Bulletin ("Posts") sensor, own entity class
# (LkosKitaBulletinSensor): state = number of unread items.
BULLETIN_DESCRIPTION = SensorEntityDescription(
    key="bulletin",
    name="Bulletin",
    icon="mdi:bulletin-board",
    translation_key="bulletin",
)

# Per-child Urlaubszeiten/Ferien sensor (LkosKitaHolidaysSensor): state =
# number of upcoming periods (holidayperiods + vacationperiods).
HOLIDAYS_DESCRIPTION = SensorEntityDescription(
    key="holidays",
    name="Ferien und Urlaubszeiten",
    icon="mdi:beach",
    translation_key="holidays",
)

# Per-child Öffnungszeiten sensor (LkosKitaOpeningHoursSensor): state =
# today's opening hours as short text ("07:00-16:00" / "geschlossen").
OPENING_HOURS_DESCRIPTION = SensorEntityDescription(
    key="opening_hours",
    name="Öffnungszeiten",
    icon="mdi:clock-outline",
    translation_key="opening_hours",
)

# Per-child Abholpersonen sensor (LkosKitaPickupPersonsSensor): state =
# number of pickup persons; attribute lists NAMES only (privacy).
PICKUP_PERSONS_DESCRIPTION = SensorEntityDescription(
    key="pickup_persons",
    name="Abholpersonen",
    icon="mdi:account-multiple-check",
    translation_key="pickup_persons",
)

# Per-child "Abholpersonen Namen" sensor (LkosKitaPickupPersonNamesSensor):
# state = comma-separated names (text, <= 255 chars), "keine" without persons.
PICKUP_PERSON_NAMES_DESCRIPTION = SensorEntityDescription(
    key="pickup_person_names",
    name="Abholpersonen Namen",
    icon="mdi:account-details",
    translation_key="pickup_person_names",
)

# Per-child Messenger sensors (GET /ContactBook/GetLatestMessagesForProxyChildrenAndGroups
# + GET /users/bagdecount; structure NOT live-confirmed).
MESSENGER_UNREAD_DESCRIPTION = SensorEntityDescription(
    key="messenger_unread",
    name="Messenger ungelesen",
    icon="mdi:message-badge-outline",
    translation_key="messenger_unread",
)
MESSENGER_LAST_DESCRIPTION = SensorEntityDescription(
    key="messenger_last_message",
    name="Messenger letzte Nachricht",
    icon="mdi:message-text-outline",
    translation_key="messenger_last_message",
)

# Per-child "Check-in Nachricht heute": today's daily message (the app's
# "Check-in Nachricht"), from the already fetched dailymessages (no new call).
CHECKIN_MESSAGE_DESCRIPTION = SensorEntityDescription(
    key="checkin_message_today",
    name="Heute",
    icon="mdi:message-flash-outline",
    translation_key="checkin_message_today",
)

# Account-level Postfach sensor (GET /mails; structure NOT live-confirmed).
MAILBOX_DESCRIPTION = SensorEntityDescription(
    key="mailbox",
    name="Postfach",
    icon="mdi:email-multiple-outline",
    translation_key="mailbox",
)

# States of Child.State (from /users/me) that count as "present" for icon
# purposes. "CheckedIn" is the only value live-observed so far. "Sleeping"
# is included because the official app treats it like CheckedIn (recon:
# CheckInFeedView.setStatus, docs/recon/lkos-kita-apk-gaps-recon.md).
_PRESENT_STATES = {"CheckedIn", "checkedin", "Sleeping"}

# Home Assistant hard-limits an entity STATE to 255 characters (longer
# values make the state machine reject/truncate the update), while
# attributes have no such limit - hence the truncate-state/full-text-
# attribute split in LkosKitaLastMessageSensor.
MAX_STATE_LENGTH = 255
# Cap for the ``full_text`` attribute of the Tagesbericht Text sensor (HA's
# recorder drops attribute sets above 16 KiB; the bare text stays well below).
MAX_FULL_TEXT_LENGTH = 8000

# Account-level aggregate sensors: unlike SENSOR_DESCRIPTIONS above, these
# are not per-child - they summarize across ALL currently-active (non-
# archived) children in one go, on their own account-level HA device (see
# LkosKitaAggregateSensor below), so they keep working/make sense whether
# there is 1 active child or several, without creating N copies of the
# same aggregate number. Prepared ahead of actually having >1 active child
# in production - the live account only has 1 active child right now.
AGGREGATE_SENSOR_DESCRIPTIONS: tuple[SensorEntityDescription, ...] = (
    SensorEntityDescription(
        key="active_children_count",
        name="Anzahl aktiver Kinder",
        icon="mdi:account-multiple",
        native_unit_of_measurement="Kinder",
    ),
    SensorEntityDescription(
        key="total_daily_messages",
        name="Gesamt Tagesmitteilungen (alle Kinder)",
        icon="mdi:message-text-multiple-outline",
    ),
    SensorEntityDescription(
        key="checked_in_children_count",
        name="Anzahl eingecheckter Kinder",
        icon="mdi:account-check-outline",
        native_unit_of_measurement="Kinder",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LkosKitaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up LKOS Kita sensors from a config entry.

    children[0] (if any) is the LEGACY child: it gets exactly the entity
    set/unique_ids/device that existed before multi-child support (see
    coordinator.py's _ensure_children docstring). Any further active
    (non-archived) children get an additional per-child sensor set
    (Essensplan/Tagesbericht/Nachrichten/Anwesenheit - NOT the
    account-level unread_mail sensor, which only ever exists once).
    Every child - legacy and additional - additionally gets the
    dedicated single-entity sensors from _EXTRA_PER_CHILD_ENTITIES
    ("Letzte Nachricht", "Letztes Tagesjournal-Ereignis"), on that same
    child's device.

    If there is at least one active child, a separate set of
    account-level AGGREGATE_SENSOR_DESCRIPTIONS is also created (see
    LkosKitaAggregateSensor) on its own account-level device - this
    summarizes across every active child, not just children[1:].

    0 active children (edge case, e.g. /users/me failed or all children
    are archived) -> zero entities, no crash.
    """
    coordinator = entry.runtime_data
    username = entry.data[CONF_USERNAME]
    children = coordinator.children

    entities: list[LkosKitaChildEntityBase | LkosKitaAggregateSensor] = []
    if children:
        legacy_child_name = children[0].get("name")
        legacy_child_id = children[0].get("id")
        entities.extend(
            LkosKitaSensor(
                coordinator,
                description,
                username,
                entry.entry_id,
                legacy_child_name=legacy_child_name,
                legacy_child_id=legacy_child_id,
            )
            for description in SENSOR_DESCRIPTIONS
        )
        # One "Letzte Nachricht" sensor per child, on that child's own
        # device - same per-child pattern as SENSOR_DESCRIPTIONS above,
        # including the legacy/first child (flat unique_id, bare entry_id
        # device).
        entities.extend(
            entity_class(
                coordinator,
                description,
                username,
                entry.entry_id,
                legacy_child_name=legacy_child_name,
                legacy_child_id=legacy_child_id,
            )
            for entity_class, description in _EXTRA_PER_CHILD_ENTITIES
        )
        for child in children[1:]:
            entities.extend(
                LkosKitaSensor(coordinator, description, username, entry.entry_id, child=child)
                for description in SENSOR_DESCRIPTIONS
                if description.key != "unread_mail"
            )
            entities.extend(
                entity_class(
                    coordinator,
                    description,
                    username,
                    entry.entry_id,
                    child=child,
                )
                for entity_class, description in _EXTRA_PER_CHILD_ENTITIES
            )
        entities.extend(
            LkosKitaAggregateSensor(coordinator, description, entry.entry_id)
            for description in AGGREGATE_SENSOR_DESCRIPTIONS
        )
        entities.append(
            LkosKitaMailboxSensor(
                coordinator,
                MAILBOX_DESCRIPTION,
                entry.entry_id,
                username=username,
                legacy_child_name=children[0].get("name"),
                legacy_child_id=children[0].get("id"),
            )
        )

    async_add_entities(entities)


class LkosKitaChildEntityBase(CoordinatorEntity[LkosKitaCoordinator], SensorEntity):
    """Shared per-child plumbing: unique_id, device, flat/nested data access.

    Both the per-child key-switch sensors (:class:`LkosKitaSensor`) and
    the dedicated per-child "Letzte Nachricht" sensor
    (:class:`LkosKitaLastMessageSensor`) derive from this, so every
    per-child entity ends up on the same HA device for that child and
    follows the same legacy-vs-additional-child unique_id scheme. It is
    intentionally a sibling base rather than LkosKitaSensor being
    subclassed, so ``isinstance(x, LkosKitaSensor)`` keeps meaning
    exactly the pre-existing key-switch sensors.
    """

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: LkosKitaCoordinator,
        description: SensorEntityDescription,
        username: str,
        entry_id: str,
        child: dict[str, Any] | None = None,
        legacy_child_name: str | None = None,
        legacy_child_id: int | str | None = None,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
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
            self._attr_unique_id = f"{entry_id}_{description.key}"
            device_identifier = entry_id
            device_name = legacy_child_name or username
        else:
            self._attr_unique_id = f"{entry_id}_{child['id']}_{description.key}"
            device_identifier = f"{entry_id}_{child['id']}"
            device_name = child.get("name") or str(child["id"])
        group = ENTITY_GROUPS.get(description.key)
        if group:
            # Untergeraet der Funktionsgruppe (Child Device, 0.45.1; Fallback via_device).
            self._attr_device_info = group_device_info(
                entry_id,
                username,
                group,
                child=child,
                legacy_child_name=legacy_child_name,
                legacy_child_id=legacy_child_id,
            )
        else:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, device_identifier)},
                name=device_name,
                manufacturer="Assemble/Nemborn (inoffiziell)",
                model="LK Osnabrück Kita",
            )

    def _child_payload(self, data: dict[str, Any], flat_key: str) -> Any:
        """Resolve one flat data key, legacy-child-flat vs per-child-nested.

        The legacy child (self._child is None) reads the exact same
        top-level flat keys as before multi-child support
        (``coordinator.data[flat_key]``) - unchanged behaviour. Any other
        child reads its own entry under ``coordinator.data["children"]``.
        """
        if self._child is None:
            return data.get(flat_key)
        children_data = data.get("children") or {}
        child_data = children_data.get(str(self._child["id"])) or {}
        return child_data.get(flat_key)

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data is not None


class LkosKitaSensor(LkosKitaChildEntityBase):
    """A single LKOS Kita sensor backed by the shared coordinator data."""

    @property
    def icon(self) -> str | None:
        if self.entity_description.key == "attendance_status":
            data = self.coordinator.data or {}
            state = self._child_payload(data, "attendance_state")
            if isinstance(state, str) and state in _PRESENT_STATES:
                return "mdi:account-check"
            return "mdi:account-off"
        return self.entity_description.icon

    @property
    def native_value(self) -> Any:
        data = self.coordinator.data or {}
        key = self.entity_description.key

        if key == "mealplan_today":
            # Account-wide, not per-child (see coordinator.py
            # _fetch_mealplan_and_diary docstring) - identical for every
            # child's sensor. REVERTED (0.14.0): state is back to the
            # original "verfügbar"/"unknown" placeholder (_summarize()) -
            # 0.13.0 briefly changed this to the today's-meal text
            # itself, which was a breaking change for any automation/
            # dashboard checking the old placeholder value. That content
            # now lives in the dedicated LkosKitaMealplanTextSensor
            # (key "essensplan_text") below instead, which does not
            # touch this sensor's state/attributes.
            return _summarize(data.get("mealplan"))
        if key == "diary_today":
            # Same reasoning as mealplan_today above - reverted to
            # _summarize(); see LkosKitaDiaryTextSensor ("tagesbericht_text")
            # for the actual report text.
            return _summarize(data.get("diary"))
        if key == "daily_journal":
            # Distinct from diary_today: individual activity-log events
            # over the day (SleepRegistration/HealthStatus calendar
            # items - Wickeln/Essen/Schlafen/Temperatur/Kommentar), NOT
            # the free-text "Tagesbericht". See api.py
            # extract_journal_events()/coordinator.py journal plumbing.
            events = self._child_payload(data, "journal")
            return len(events) if isinstance(events, list) else None
        if key == "daily_messages":
            messages = self._child_payload(data, "daily_messages")
            if isinstance(messages, list):
                return len(messages)
            return None
        if key == "unread_mail":
            unread = data.get("unread_mail")
            if isinstance(unread, dict):
                return get_ci(unread, "Count")
            if isinstance(unread, int):
                return unread
            return None
        if key == "attendance_status":
            return self._child_payload(data, "attendance_state")
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        key = self.entity_description.key
        if key == "attendance_status":
            detail = self._child_payload(data, "attendance_detail")
            if isinstance(detail, dict):
                return {"raw": detail}
            return {}
        if key == "daily_journal":
            events = self._child_payload(data, "journal")
            return {"events": events} if isinstance(events, list) else {"events": []}
        if key in ("mealplan_today", "diary_today"):
            raw = data.get({"mealplan_today": "mealplan", "diary_today": "diary"}[key])
        elif key == "daily_messages":
            raw = self._child_payload(data, "daily_messages")
        elif key == "unread_mail":
            raw = data.get("unread_mail")
        else:
            raw = None
        attrs: dict[str, Any] = {}
        if key in ("mealplan_today", "diary_today"):
            # Structured fields, best-effort - see _extract_structured()
            # docstring. Falls back to {} on anything unexpected, the
            # state (native_value/_summarize) is unaffected either way.
            # REVERTED (0.14.0): no full_text/truncated here anymore -
            # that content moved to LkosKitaMealplanTextSensor/
            # LkosKitaDiaryTextSensor below, this attribute set is back
            # to its pre-0.13.0 shape.
            attrs.update(_extract_structured(raw))
        if key == "daily_messages":
            # Per-message structured list, best-effort - see
            # _extract_messages() docstring. Always a list (possibly
            # empty), never raises; the state (native_value, the count)
            # is unaffected either way.
            attrs["messages"] = _extract_messages(raw)
        if key == "diary_today":
            # Content is HTML: expose it only as cleaned text, not twice.
            attrs.pop("text", None)
            clean = _pick_diary_full_text(raw, include_title=False)
            if clean:
                attrs["text"] = clean
            if isinstance(raw, dict):
                attrs["raw"] = {k: v for k, v in raw.items() if k != "Content"}
        elif isinstance(raw, dict):
            attrs["raw"] = raw
        return attrs


class LkosKitaLastMessageSensor(LkosKitaChildEntityBase):
    """Per-child sensor whose state is the TEXT of the newest daily message.

    Deliberately a separate entity class next to (not instead of) the
    existing ``daily_messages`` counter sensor: that one keeps its state
    = number of messages and its ``messages`` list attribute, unchanged.
    This one reuses the very same coordinator payload
    (``daily_messages``) - no additional API call - and exposes the
    newest single message instead.

    Since 0.37.3 the newest message is shown even when it is not from
    today (live, ``dailymessages`` often holds only older days); the
    attributes ``message_date`` (ISO date, only if the timestamp parses)
    and ``is_today`` (compared against ``local_today()``, HA time zone,
    re-evaluated on every access) tell the two cases apart. The daily
    reset of 0.15.0 was dropped; ``_filter_messages_for_today`` remains
    as a pure helper.

    State is the message text, truncated to HA's 255-character state
    limit; the untruncated text is always available as the ``full_text``
    attribute, so nothing is ever lost. With no message from today at
    all (empty list, missing key, malformed payload) the state is ``None`` -> HA shows
    ``unknown`` - and the attributes are empty.
    """

    @property
    def native_value(self) -> Any:
        message = self._newest_message()
        if message is None:
            # No messages -> HA renders this as "unknown" (never "" or
            # an exception).
            return None
        text = message.get("text")
        if not text:
            return None
        return text[:MAX_STATE_LENGTH]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        message = self._newest_message()
        if message is None:
            return {}
        attrs: dict[str, Any] = {}
        # Same field names as the existing "messages" attribute entries
        # for consistency (see _extract_message_entry).
        for field in ("timestamp", "sender", "source", "read"):
            if field in message:
                attrs[field] = message[field]
        message_day = _message_date(message)
        if message_day is not None:
            attrs["message_date"] = message_day.isoformat()
        attrs["is_today"] = message_day == local_today()
        text = message.get("text")
        if text:
            # Always exposed, not only when truncated: consumers
            # (templates, notifications) can then use full_text
            # unconditionally without first checking "truncated".
            attrs["full_text"] = text
            attrs["truncated"] = len(text) > MAX_STATE_LENGTH
        return attrs

    def _newest_message(self) -> dict[str, Any] | None:
        data = self.coordinator.data or {}
        raw = self._child_payload(data, "daily_messages")
        return _pick_newest_message(_extract_messages(raw))


class LkosKitaCheckinMessageSensor(LkosKitaChildEntityBase):
    """Per-child sensor: text of TODAY's Check-in Nachricht (daily message).

    Reads the coordinator's ``daily_messages`` payload (no extra API call)
    case-insensitively. State = text truncated to 255 characters, ``keine``
    without a message dated today (HA time zone). Attributes
    ``message_date`` and ``full_text`` only when a message exists.
    """

    def _today_message(self) -> dict[str, Any] | None:
        data = self.coordinator.data or {}
        return todays_checkin_message(self._child_payload(data, "daily_messages"))

    @property
    def native_value(self) -> Any:
        message = self._today_message()
        if message is None:
            return "keine"
        return message["text"][:MAX_STATE_LENGTH]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        message = self._today_message()
        if message is None:
            return {}
        return {"message_date": message["date"].isoformat(), "full_text": message["text"]}


class LkosKitaLastJournalEventSensor(LkosKitaChildEntityBase):
    """Per-child sensor: short summary of the newest Tagesjournal event.

    Separate entity class next to (not instead of) the existing
    ``daily_journal`` counter sensor, which keeps its state = number of
    events and its ``events`` list attribute unchanged. This reuses the
    very same coordinator payload (``journal``, produced by api.py's
    ``extract_journal_events()``) - no additional API call.

    State is a short human-readable summary of the chronologically
    newest event (e.g. "Frühstück - gut", "Wickeln (Stuhlgang)"),
    truncated to HA's 255-character state limit. Attributes are that
    event's own normalized fields, with exactly the key names the
    existing ``events`` attribute entries already use (``item_type``,
    ``status_type``, ``quality``, ``info``, ``comment``, ``time``
    (<- ``TimeOfStatus``), ``start``, ``end``, ``id``, ``sleep_status``,
    ``unknown_wakeup_time``) - plus ``summary`` with the untruncated
    text. No events -> state None (HA: "unknown"), attributes {}.
    """

    @property
    def native_value(self) -> Any:
        event = self._newest_event()
        if event is None:
            return None
        summary = _summarize_journal_event(event)
        if not summary:
            return None
        return summary[:MAX_STATE_LENGTH]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        event = self._newest_event()
        if event is None:
            return {}
        # Pass the normalized event through as-is (same field names as
        # the daily_journal sensor's "events" entries), dropping only
        # keys whose value is None so the attribute table stays clean.
        attrs: dict[str, Any] = {k: v for k, v in event.items() if v is not None}
        summary = _summarize_journal_event(event)
        if summary:
            attrs["summary"] = summary
            attrs["truncated"] = len(summary) > MAX_STATE_LENGTH
        return attrs

    def _newest_event(self) -> dict[str, Any] | None:
        data = self.coordinator.data or {}
        events = self._child_payload(data, "journal")
        if not isinstance(events, list):
            return None
        return _pick_newest_journal_event([e for e in events if isinstance(e, dict)])


class LkosKitaMealplanTextSensor(LkosKitaChildEntityBase):
    """Per-child sensor whose state is TODAY's mealplan text (content).

    Added in 0.14.0 as the replacement home for the content that
    0.13.0 had briefly put into mealplan_today's own state (see
    CHANGELOG) - that change was reverted because it broke any
    automation/dashboard checking the old "verfügbar" placeholder.
    This sensor reuses the exact same account-wide ``mealplan`` payload
    (see coordinator.py _fetch_mealplan_and_diary docstring) - no
    additional API call - and is created per child (one entity per
    child's own device), exactly like mealplan_today itself, even
    though the content is identical for every child.

    State is today's meal text (``_pick_todays_meal()``), truncated to
    HA's 255-character state limit; the untruncated text is always
    available as the ``full_text`` attribute. No mealplan entry for
    today -> state ``None`` (HA: "unknown"), attributes {}.
    """

    @property
    def native_value(self) -> Any:
        data = self.coordinator.data or {}
        return _truncate_for_state(_pick_todays_meal(data.get("mealplan")))[0]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        text = _pick_todays_meal(data.get("mealplan"))
        if not text:
            return {}
        return {"full_text": text, "truncated": len(text) > MAX_STATE_LENGTH}


class LkosKitaDiaryTextSensor(LkosKitaChildEntityBase):
    """Per-child sensor whose state is today's Tagesbericht text.

    Same reasoning/pattern as :class:`LkosKitaMealplanTextSensor`
    above, for the ``diary`` payload (``_pick_diary_text()``) instead
    of ``mealplan``. No diary entry for today -> state ``None`` (HA:
    "unknown"), attributes {}.
    """

    @property
    def native_value(self) -> Any:
        data = self.coordinator.data or {}
        return _truncate_for_state(_pick_diary_text(data.get("diary")))[0]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        text = _pick_diary_full_text(data.get("diary"))
        if not text:
            return {}
        return {
            "full_text": text[:MAX_FULL_TEXT_LENGTH],
            "truncated": len(text) > MAX_STATE_LENGTH,
        }


class LkosKitaBulletinSensor(LkosKitaChildEntityBase):
    """Per-child Bulletin ("Posts") sensor: state = number of unread items.

    Reads the per-child ``bulletin`` payload the coordinator fetched
    fail-open (GET /users/{parent}/bulletin?limitToUser={child}, see
    coordinator ``_fetch_bulletin``). State is always a plain number (HA's
    255-character state limit is never at risk); all text lives in the
    attributes ``latest_title``/``latest_type``/``latest_published`` and
    ``items`` (all fetched, up to 10, read and unread: type, title, teaser max 200 chars, published,
    read). Failed fetch or unexpected payload -> state ``None``
    ("unknown") and no attributes; an empty list -> 0.
    """

    def _summary(self) -> dict[str, Any] | None:
        data = self.coordinator.data or {}
        return summarize_bulletin(self._child_payload(data, "bulletin"))

    @property
    def native_value(self) -> Any:
        summary = self._summary()
        return None if summary is None else summary["unread"]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        summary = self._summary()
        if summary is None:
            return {}
        return {key: value for key, value in summary.items() if key != "unread"}


class _MessengerSensorBase(LkosKitaChildEntityBase):
    """Shared access to the account-level messenger payload, per child."""

    def _summary(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        payload = data.get("messenger")
        if not isinstance(payload, dict):
            payload = {}
        ids = [i for i in (payload.get("child_ids") or []) if isinstance(i, int)]
        if self._child is not None:
            child_id = self._child.get("id")
        else:
            child_id = ids[0] if ids else None
        return summarize_messenger(
            payload.get("threads"), payload.get("badges"), child_id=child_id, known_child_ids=ids
        )


class LkosKitaMessengerUnreadSensor(_MessengerSensorBase):
    """Per-child unread Messenger count (read-only, structure NOT live-confirmed).

    State = sum of ``UnreadMessagesCount`` of this child's threads, else the
    number of threads with ``hasUnreadMessage``; without data ``0``.
    Attribute ``unread_source`` is ``badge``/``threads``/``none``.
    """

    @property
    def native_value(self) -> Any:
        return self._summary()["unread"]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"unread_source": self._summary()["unread_source"]}


class LkosKitaMessengerLastSensor(_MessengerSensorBase):
    """Per-child latest Messenger message (read-only, structure NOT live-confirmed).

    State = text of the newest message cut to 255 characters; ``unknown``
    without data. Attributes: ``message_date``, ``sender`` (display name),
    ``sender_is_staff``, ``unread``, ``full_text`` and ``threads`` (newest 10,
    message cut to 200 characters). No ids.
    """

    @property
    def native_value(self) -> Any:
        latest = self._summary()["latest"]
        return latest["message"] if latest else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        summary = self._summary()
        latest = summary["latest"]
        if not latest:
            return {}
        return {
            "message_date": latest["date"],
            "sender": latest["sender"],
            "sender_is_staff": latest["sender_is_staff"],
            "unread": latest["unread"],
            "full_text": latest["full_text"],
            "threads": summary["threads"],
        }


class LkosKitaHolidaysSensor(LkosKitaChildEntityBase):
    """Per-child Ferien/Urlaubszeiten sensor: state = number of upcoming periods.

    Reads the per-child ``holidays`` payload (coordinator
    ``_fetch_holidays``: fail-open, cached for an hour). State is a plain
    number; titles/dates live in the attributes ``next_title``,
    ``next_from``, ``next_to`` and ``items`` (next 5). Both fetches failed
    -> state ``None`` ("unknown"), no attributes.
    """

    def _summary(self) -> dict[str, Any] | None:
        data = self.coordinator.data or {}
        payload = self._child_payload(data, "holidays")
        if not isinstance(payload, dict):
            payload = {}
        return summarize_holidays(
            payload.get("holiday"),
            payload.get("vacation"),
            fallback=self._child_payload(data, "holiday_fallback"),
        )

    @property
    def native_value(self) -> Any:
        summary = self._summary()
        return None if summary is None else summary["count"]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        summary = self._summary()
        if summary is None:
            return {}
        return {key: value for key, value in summary.items() if key != "count"}


class LkosKitaOpeningHoursSensor(LkosKitaChildEntityBase):
    """Per-child Öffnungszeiten sensor: state = today's opening hours.

    State is a short text (``"07:00-16:00"`` or ``"geschlossen"``, never
    near the 255-character limit); the attribute ``week`` maps each
    weekday to the same text. Payload comes from the coordinator's
    fail-open, hourly cached ``_fetch_opening_hours``; failure -> state
    ``None`` ("unknown").
    """

    def _summary(self) -> dict[str, Any] | None:
        data = self.coordinator.data or {}
        return summarize_opening_hours(self._child_payload(data, "opening_hours"))

    @property
    def native_value(self) -> Any:
        summary = self._summary()
        return None if summary is None else summary["today"]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        summary = self._summary()
        if summary is None:
            return {}
        return {"week": summary["week"]}


class LkosKitaPickupPersonsSensor(LkosKitaChildEntityBase):
    """Per-child Abholpersonen sensor: state = number of pickup persons.

    The list is account-level (the API path takes the parent's id) and
    therefore identical on every child's sensor. The attribute ``persons``
    holds NAMES only - never ids, images or contact data. Failed fetch ->
    state ``None`` ("unknown").
    """

    def _summary(self) -> dict[str, Any] | None:
        data = self.coordinator.data or {}
        return summarize_pickup_persons(self._child_payload(data, "pickup_persons"))

    @property
    def native_value(self) -> Any:
        summary = self._summary()
        return None if summary is None else summary["count"]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        summary = self._summary()
        if summary is None:
            return {}
        return {
            "persons": summary["persons"],
            "names_text": _names_text(summary),
        }


def _names_text(summary: dict[str, Any] | None) -> str:
    """Comma-separated pickup-person names for a state, at most 255 chars.

    Built from ``summarize_pickup_persons`` output (no duplicate parsing);
    longer text is cut and ends with an ellipsis; no persons -> ``keine``.
    """
    names = [p["name"] for p in (summary or {}).get("persons", [])]
    joined = ", ".join(names)
    if not joined:
        return "keine"
    if len(joined) > MAX_STATE_LENGTH:
        joined = joined[: MAX_STATE_LENGTH - 1].rstrip(", ") + "\u2026"
    return joined


class LkosKitaPickupPersonNamesSensor(LkosKitaPickupPersonsSensor):
    """Per-child sensor showing the pickup-person NAMES as text state.

    Same coordinator data as ``LkosKitaPickupPersonsSensor`` (no extra API
    call). Attribute ``names`` = list of names; never ids or image ids.
    No persons / no data -> ``keine`` (never ``unknown``).
    """

    @property
    def native_value(self) -> Any:
        return _names_text(self._summary())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        summary = self._summary() or {"persons": []}
        return {"names": [p["name"] for p in summary["persons"]]}


PICKUP_PREVIEW_DESCRIPTION = SensorEntityDescription(
    key="pickup_preview",
    name="Vorschau",
    icon="mdi:text-box-search-outline",
    translation_key="pickup_preview",
)


class LkosKitaPickupPreviewSensor(LkosKitaChildEntityBase):
    """Abholung "Vorschau" (0.46.2): Klartext dessen, was "Melden" senden wuerde.

    Liest die aktuellen Abholung-Helfer des Kindes aus der Helfer-Registry
    und baut daraus per ``services.build_abholung_preview`` Zustand und
    Attribute (``payload`` = Dry-Run-Body ohne ProxyId, bzw. ``fehlend``).
    Aktualisiert sich bei jeder Helfer-Aenderung (``add_helper_listener``)
    und mit dem Coordinator (Abholpersonen-Liste). Sendet nie etwas.
    """

    def _device_identifier(self) -> str:
        entry_id = self._preview_entry_id
        return entry_id if self._child is None else f"{entry_id}_{self._child['id']}"

    def __init__(self, coordinator: LkosKitaCoordinator, description: SensorEntityDescription,
                 username: str, entry_id: str, **kwargs: Any) -> None:
        super().__init__(coordinator, description, username, entry_id, **kwargs)
        self._preview_entry_id = entry_id

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            add_helper_listener(
                self.hass, self._preview_entry_id, self._device_identifier(), self._on_helper_change
            )
        )

    def _on_helper_change(self) -> None:
        self.async_write_ha_state()

    def _build(self) -> tuple[str, dict[str, Any]]:
        helpers = (
            get_krankmeldung_helpers(self.hass, self._preview_entry_id, self._device_identifier())
            if self.hass is not None
            else {}
        )

        def value(kind: str, attr: str = "native_value") -> Any:
            entity = helpers.get(kind)
            return getattr(entity, attr, None) if entity is not None else None

        getter = getattr(self.coordinator, "cached_pickup_persons", None)
        return build_abholung_preview(
            value(HELPER_ABHOLUNG_DATUM),
            value(HELPER_ABHOLUNG_PERSON, "current_option"),
            value(HELPER_ABHOLUNG_FREITEXT),
            value(HELPER_ABHOLUNG_KOMMENTAR),
            format_hhmm(value(HELPER_ABHOLUNG_ANKUNFT)),
            format_hhmm(value(HELPER_ABHOLUNG_ABHOLZEIT)),
            getter() if callable(getter) else None,
        )

    @property
    def native_value(self) -> Any:
        return self._build()[0]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._build()[1]



# Dedicated single-entity per-child sensors (one entity each, own entity
# class) - created for EVERY active child alongside SENSOR_DESCRIPTIONS,
# on that child's own device.
_EXTRA_PER_CHILD_ENTITIES: tuple[tuple[type[LkosKitaChildEntityBase], SensorEntityDescription], ...] = (
    (LkosKitaLastMessageSensor, LAST_MESSAGE_DESCRIPTION),
    (LkosKitaCheckinMessageSensor, CHECKIN_MESSAGE_DESCRIPTION),
    (LkosKitaLastJournalEventSensor, LAST_JOURNAL_EVENT_DESCRIPTION),
    (LkosKitaMealplanTextSensor, MEALPLAN_TEXT_DESCRIPTION),
    (LkosKitaDiaryTextSensor, DIARY_TEXT_DESCRIPTION),
    (LkosKitaBulletinSensor, BULLETIN_DESCRIPTION),
    (LkosKitaMessengerUnreadSensor, MESSENGER_UNREAD_DESCRIPTION),
    (LkosKitaMessengerLastSensor, MESSENGER_LAST_DESCRIPTION),
    (LkosKitaHolidaysSensor, HOLIDAYS_DESCRIPTION),
    (LkosKitaOpeningHoursSensor, OPENING_HOURS_DESCRIPTION),
    (LkosKitaPickupPersonsSensor, PICKUP_PERSONS_DESCRIPTION),
    (LkosKitaPickupPersonNamesSensor, PICKUP_PERSON_NAMES_DESCRIPTION),
    (LkosKitaPickupPreviewSensor, PICKUP_PREVIEW_DESCRIPTION),
)


class LkosKitaAggregateSensor(CoordinatorEntity[LkosKitaCoordinator], SensorEntity):
    """Account-level sensor summarizing across ALL active children at once.

    Lives on its own account-level HA device (identifier
    ``f"{entry_id}_aggregate"``, distinct from both the legacy child's
    device (bare ``entry_id``) and any additional child's device
    (``f"{entry_id}_{child_id}"``) - this is intentionally a NEW device,
    not a move of the existing ``unread_mail`` sensor, to avoid any
    breaking change to that sensor's existing device/entity. Correct for
    1 active child today, and designed to keep summarizing correctly if
    the account ever has more than one.
    """

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: LkosKitaCoordinator,
        description: SensorEntityDescription,
        entry_id: str,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry_id}_aggregate_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry_id}_aggregate")},
            name="Alle Kinder (Übersicht)",
            manufacturer="Assemble/Nemborn (inoffiziell)",
            model="LK Osnabrück Kita",
        )

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data is not None

    def _children_data(self) -> dict[str, dict[str, Any]]:
        """All active children's per-child data dicts.

        ``coordinator.data["children"]`` already covers EVERY active
        child, including the legacy one (see coordinator.py's
        ``_fetch_all_children_data``/``_async_update_data``) - unlike
        ``LkosKitaSensor._child_payload``, this needs no legacy/flat-key
        split since it never represents a single specific child.
        """
        data = self.coordinator.data or {}
        children_data = data.get("children")
        return children_data if isinstance(children_data, dict) else {}

    @property
    def native_value(self) -> Any:
        key = self.entity_description.key
        if key == "active_children_count":
            # len(coordinator.children) would also work, but reading off
            # the same per-update data as the other two keys keeps this
            # consistent even if this entity happens to be created before
            # the first successful refresh (coordinator.data is None then
            # -> _children_data() safely returns {}).
            return len(self._children_data())
        if key == "total_daily_messages":
            total = 0
            for child_data in self._children_data().values():
                messages = child_data.get("daily_messages")
                if isinstance(messages, list):
                    total += len(messages)
            return total
        if key == "checked_in_children_count":
            return sum(
                1
                for child_data in self._children_data().values()
                if child_data.get("attendance_state") in _PRESENT_STATES
            )
        return None


class LkosKitaMailboxSensor(LkosKitaAggregateSensor):
    """Account-level Postfach: state = unread mails, attributes = newest 5.

    Source ``GET /mails`` (structure NOT live-confirmed, read defensively in
    mails.py), unread count from the list when a read flag is recognisable,
    otherwise from ``/mailsunread``. Attributes: ``total``, ``unread_source``
    and ``mails`` (subject, date, read, sender initials if present) - never
    mail bodies. Lives on the account-level device like the aggregates.
    """

    def __init__(
        self,
        coordinator: LkosKitaCoordinator,
        description: SensorEntityDescription,
        entry_id: str,
        username: str = "",
        legacy_child_name: str | None = None,
        legacy_child_id: int | str | None = None,
    ) -> None:
        super().__init__(coordinator, description, entry_id)
        # Das Postfach gehoert zum Elternkonto; in der Geraeteansicht liegt es
        # (0.45.0) bei der Gruppe "Nachrichten" des ERSTEN Kindes. unique_id
        # bleibt die Konto-ID.
        self._attr_device_info = group_device_info(
            entry_id,
            username,
            ENTITY_GROUPS[description.key],
            legacy_child_name=legacy_child_name,
            legacy_child_id=legacy_child_id,
        )

    def _summary(self) -> dict[str, Any] | None:
        data = self.coordinator.data or {}
        return summarize_mailbox(data.get("mailbox"), unread_fallback=data.get("unread_mail"))

    @property
    def native_value(self) -> Any:
        summary = self._summary()
        if summary is not None:
            return summary["unread"]
        data = self.coordinator.data or {}
        return unread_count_from(data.get("unread_mail"))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        summary = self._summary()
        if summary is None:
            return {}
        return {
            "total": summary["total"],
            "unread_source": summary["unread_source"],
            "mails": summary["mails"],
        }


# Weekday field-name prefixes used by the mealplan payload (index 0 =
# Monday, matching date.weekday()), and the meal-field priority order
# for today's state - see _pick_todays_meal() docstring.
_WEEKDAY_FIELD_NAMES = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)
_MEALPLAN_MEAL_ORDER = ("Lunch", "Breakfast", "Dinner", "Afternoon")


def _pick_todays_meal(payload: Any, today: date | None = None) -> str | None:
    """Today's meal text from a full-week mealplan payload, defensively.

    Live-verified shape (since the 0.9.0 Day-wrapper fix): the mealplan
    payload is a single dict covering the WHOLE week, with per-day,
    per-meal keys such as ``MondayLunch``/``TuesdayLunch``/.../
    ``MondayBreakfast``/``MondayDinner``/``MondayAfternoon`` (each a
    free-text string or ``None``) - not a single-day calendar item. This
    picks today's weekday (``local_today().weekday()``, overridable via
    ``today`` for deterministic tests) and returns the first non-null
    field in the fallback order Lunch -> Breakfast -> Dinner ->
    Afternoon. Returns ``None`` (-> HA state ``unknown``) if the payload
    isn't a dict, or today's weekday has no non-null meal at all - never
    raises.
    """
    if not isinstance(payload, dict):
        return None
    day_name = _WEEKDAY_FIELD_NAMES[(today or local_today()).weekday()]
    for meal in _MEALPLAN_MEAL_ORDER:
        value = payload.get(f"{day_name}{meal}")
        if value:
            return str(value)
    return None


def _pick_diary_text(payload: Any) -> str | None:
    """Today's diary text: title or first text field, defensively.

    Unlike mealplan, the diary payload is a single-day item (see api.py
    get_diary() docstring) - no per-weekday fields. Prefers the item's
    own ``Title`` field (``_TITLE_FIELDS``), falling back to the first
    populated body-text field (``_TEXT_FIELDS``, e.g. ``Content``/
    ``Text``/``Teaser``/...) when there is no title. Returns ``None``
    (-> HA state ``unknown``) for anything that isn't a dict, or a dict
    with neither - never raises.
    """
    if not isinstance(payload, dict):
        return None
    title = _first_str(payload, _TITLE_FIELDS)
    if title:
        return title
    return _first_str(payload, _TEXT_FIELDS)


def _pick_diary_full_text(payload: Any, include_title: bool = True) -> str | None:
    """Readable diary text: cleaned ``Content``, else ``Teaser``/other text field, else title.

    The diary body is HTML (``Content``); ``html_to_text`` turns it into plain
    text. Fields whose cleaned text is empty are skipped. ``None`` for a
    non-dict payload or when nothing readable is left. Never raises.
    """
    if not isinstance(payload, dict):
        return None
    for field in _TEXT_FIELDS:
        cleaned = html_to_text(payload.get(field))
        if cleaned:
            return cleaned
    return _first_str(payload, _TITLE_FIELDS) if include_title else None


def _truncate_for_state(text: str | None) -> tuple[str | None, bool]:
    """Apply HA's 255-char state limit; report whether it truncated.

    Same convention as LkosKitaLastMessageSensor (see MAX_STATE_LENGTH
    comment above): returns ``(None, False)`` for ``None`` input, and
    otherwise ``(text[:255], True-if-longer-than-255)``.
    """
    if text is None:
        return None, False
    return text[:MAX_STATE_LENGTH], len(text) > MAX_STATE_LENGTH


def _summarize(payload: Any) -> str | None:
    """Best-effort short text summary of a mealplan/diary payload.

    NOTE: kept for backward-compatible direct-call test coverage only -
    LkosKitaSensor.native_value for mealplan_today/diary_today now uses
    _pick_todays_meal()/_pick_diary_text() instead (see those
    docstrings), because this generic fallback ("verfügbar" for any
    truthy dict with no recognized text field) is exactly the unhelpful
    placeholder state those were introduced to replace.

    Response shapes are NOT verified against a live backend (see api.py
    module docstring) - this stays defensive and never raises.
    """
    if payload is None:
        return None
    if isinstance(payload, str):
        return payload[:255] or None
    if isinstance(payload, dict):
        for field in ("Text", "Description", "Message", "text", "description"):
            if field in payload and payload[field]:
                return str(payload[field])[:255]
        return "verfügbar" if payload else None
    if isinstance(payload, list):
        return f"{len(payload)} Einträge" if payload else None
    return None


# Field-name candidates per structured attribute, reconstructed from the
# decompiled APK model classes (docs/recon/lkos-kita-api-recon-decompiled.md):
#
# - dk.assemble.bnet.calendar.models.typeitems.BaseCalendarItem (+ Diary-/
#   MealPlanDayCalendarItem): Id, StartDate, EndDate, ItemType, Recipients
#   (CalendarRecipient: Id, Name, ProfileImageUrl), Title, and for mealplan
#   Breakfast/Lunch/Dinner/Afternoon.
# - dk.assemble.bnet.feed.model.FeedItem (+ Diary-/MealPlanFeedItem): Title,
#   Teaser, Content, PublishDate, Type, IsRead, Media (list of
#   com.assemble.nemborn_shared.models.MediaItem: ImageUrl, ThumbnailUrl,
#   Description, Title, FileName), Attachments (FeedAttachment/
#   BaseAttachment: FileName, Id, Title - no image URL field on plain
#   attachments, only on MediaItem).
#
# NONE of these classes have an explicit author/creator field (no
# "Author"/"CreatedBy"/similar) - this was checked deliberately, not an
# oversight, so "author" is intentionally not extracted. mealplan/diary
# have never returned a non-null payload live yet (see repo context), so
# none of this has been verified against a real response - every lookup
# below must stay optional and the whole function must never raise.
_TEXT_FIELDS = ("Content", "Text", "Teaser", "Description", "Message", "content", "text", "description", "teaser")
_TITLE_FIELDS = ("Title", "title")
_DATE_FIELDS = ("StartDate", "PublishDate", "Date", "startDate", "publishDate", "date")
_CATEGORY_FIELDS = ("ItemType", "Type", "itemType", "type")
_MEAL_FIELDS = {
    "breakfast": ("Breakfast",),
    "lunch": ("Lunch",),
    "dinner": ("Dinner",),
    "afternoon": ("Afternoon",),
}
_MEDIA_LIST_FIELDS = ("Media", "Attachments", "media", "attachments")
_IMAGE_FIELDS = ("ImageUrl", "ThumbnailUrl", "imageUrl", "thumbnailUrl")
_RECIPIENT_FIELDS = ("Recipients", "recipients")


def _first_str(payload: dict[str, Any], fields: tuple[str, ...]) -> str | None:
    """Return the first non-empty string value among candidate keys."""
    for field in fields:
        try:
            value = payload.get(field)
        except AttributeError:
            return None
        if value:
            return str(value)
    return None


def _extract_media_entry(entry: Any) -> dict[str, Any]:
    """Normalize a single Media/Attachments list entry, defensively."""
    if not isinstance(entry, dict):
        return {}
    result: dict[str, Any] = {}
    title = _first_str(entry, _TITLE_FIELDS)
    if title:
        result["title"] = title
    image_url = _first_str(entry, _IMAGE_FIELDS)
    if image_url:
        result["image_url"] = image_url
    file_name = _first_str(entry, ("FileName", "fileName"))
    if file_name:
        result["file_name"] = file_name
    return result


def _extract_structured(payload: Any) -> dict[str, Any]:
    """Best-effort structured fields (title/date/category/image/...) for a
    mealplan or diary payload.

    This is defensive by design: the mealplan/diary endpoints have NEVER
    returned a live non-null payload yet (no calendar entry for today was
    found during testing), so the real JSON shape is unverified and this
    function must degrade gracefully - never raise, and return {} for any
    payload shape (string, list, unexpected dict, None) it doesn't
    recognize. Callers must keep using _summarize() for the sensor state;
    this only ever feeds extra_state_attributes.
    """
    try:
        if not isinstance(payload, dict):
            return {}

        result: dict[str, Any] = {}

        title = _first_str(payload, _TITLE_FIELDS)
        if title:
            result["title"] = title

        text = _first_str(payload, _TEXT_FIELDS)
        if text:
            result["text"] = text

        date_value = _first_str(payload, _DATE_FIELDS)
        if date_value:
            result["date"] = date_value

        category = _first_str(payload, _CATEGORY_FIELDS)
        if category:
            result["category"] = category

        meals: dict[str, str] = {}
        for meal_key, fields in _MEAL_FIELDS.items():
            value = _first_str(payload, fields)
            if value:
                meals[meal_key] = value
        if meals:
            result["meals"] = meals

        image_url: str | None = None
        attachments: list[dict[str, Any]] = []
        for list_field in _MEDIA_LIST_FIELDS:
            entries = payload.get(list_field)
            if not isinstance(entries, list):
                continue
            for entry in entries:
                normalized = _extract_media_entry(entry)
                if normalized:
                    attachments.append(normalized)
                    if image_url is None and normalized.get("image_url"):
                        image_url = normalized["image_url"]
        if image_url is None:
            image_url = _first_str(payload, _IMAGE_FIELDS)
        if image_url:
            result["image_url"] = image_url
        if attachments:
            result["attachments"] = attachments

        recipients: list[str] = []
        for recipients_field in _RECIPIENT_FIELDS:
            entries = payload.get(recipients_field)
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if isinstance(entry, dict):
                    name = _first_str(entry, ("Name", "name"))
                    if name:
                        recipients.append(name)
        if recipients:
            result["recipients"] = recipients

        return result
    except Exception:  # pragma: no cover - defensive catch-all, never crash
        _LOGGER.debug("Could not extract structured fields from payload", exc_info=True)
        return {}


# Field-name candidates for a single daily_messages entry, reconstructed
# from the decompiled APK model class dk.assemble.bnet.models.DailyMessage
# (docs/recon/lkos-kita-api-recon-decompiled.md, confirmed via jadx-
# decompiled DailyMessage.java/DailyMessageFragment.java - the endpoint
# returns a plain JSON array of these, GET /users/{childId}/dailymessages
# -> DailyMessage[]): Date (java.util.Date, serializes as an ISO-ish
# string), Message (String, the text), UserId (int - the SENDER's user
# id; note getId() on the model returns UserId, not a message id),
# InstitutionId (int). There is NO explicit read/unread field on this
# model (checked deliberately - DailyMessageFragment filters only on an
# empty Message and a date cutoff, never on a read flag), so
# "read"/"gelesen" is only ever populated here if an unexpected/future
# API response actually includes one of the candidate field names below;
# normally it will simply be absent from each message dict. This has
# never been verified against a live dailymessages response with actual
# entries (state=11 observed live, but the list itself was not inspected
# yet) - stays defensive like _extract_structured() above: never raises,
# unknown/missing fields are just omitted.
_MESSAGE_TEXT_FIELDS = ("Message", "Text", "Content", "message", "text", "content")
_MESSAGE_DATE_FIELDS = ("Date", "Timestamp", "date", "timestamp")
_MESSAGE_SENDER_FIELDS = ("UserId", "SenderId", "AuthorId", "userId", "senderId", "authorId")
_MESSAGE_SOURCE_FIELDS = ("InstitutionId", "Source", "institutionId", "source")
_MESSAGE_READ_FIELDS = ("IsRead", "Read", "isRead", "read", "Gelesen", "gelesen")


def _extract_message_entry(entry: Any) -> dict[str, Any] | None:
    """Normalize a single daily_messages list entry, defensively.

    Returns None for anything that isn't a dict or that yields no usable
    field at all (e.g. an empty dict), so callers can filter those out.
    """
    if not isinstance(entry, dict):
        return None

    result: dict[str, Any] = {}

    text = _first_str(entry, _MESSAGE_TEXT_FIELDS)
    if text:
        result["text"] = text

    timestamp = _first_str(entry, _MESSAGE_DATE_FIELDS)
    if timestamp:
        result["timestamp"] = timestamp

    sender = _first_str(entry, _MESSAGE_SENDER_FIELDS)
    if sender:
        result["sender"] = sender

    source = _first_str(entry, _MESSAGE_SOURCE_FIELDS)
    if source:
        result["source"] = source

    # Checked explicitly (not via _first_str) because a boolean False is
    # a meaningful "unread" value and must not be treated as falsy/absent.
    for field in _MESSAGE_READ_FIELDS:
        try:
            if field in entry and entry[field] is not None:
                result["read"] = bool(entry[field])
                break
        except TypeError:
            break

    return result or None


def _extract_messages(raw: Any) -> list[dict[str, Any]]:
    """Best-effort structured list of individual daily_messages entries.

    The dailymessages endpoint returns a plain JSON array of DailyMessage
    objects (see field-candidate comment above) - this normalizes each
    entry to {text, timestamp, sender, source, read} (only the keys that
    were actually found), skipping anything that isn't a dict or yields
    no usable field. Never raises: an unexpected payload shape (not a
    list, or a list of non-dicts) just yields an empty list, exactly like
    an empty/absent message list - the sensor's state (the count from
    native_value) is entirely unaffected either way.
    """
    if not isinstance(raw, list):
        return []
    messages: list[dict[str, Any]] = []
    for entry in raw:
        try:
            normalized = _extract_message_entry(entry)
        except Exception:  # pragma: no cover - defensive catch-all, never crash
            _LOGGER.debug("Could not extract a daily_messages entry", exc_info=True)
            normalized = None
        if normalized:
            messages.append(normalized)
    return messages


def _parse_timestamp(value: Any) -> datetime | None:
    """Best-effort parse of a message/journal timestamp string.

    The backend's java.util.Date fields have only ever been observed as
    ISO-ish strings ("2026-12-09T08:30:00", sometimes with a "Z" suffix
    or a date-only form), but the exact serialization is NOT verified
    against a live response with real entries. This therefore tries a
    handful of shapes and returns None for anything it cannot parse -
    callers must treat None as "no usable timestamp", never as an error.

    Naive and timezone-aware values are never compared against each
    other (see _pick_newest_message): any tz-aware result is normalized
    to naive UTC so a mixed list stays sortable.
    """
    if not isinstance(value, str) or not value:
        return None
    candidate = value.strip()
    if candidate.endswith("Z"):
        candidate = candidate[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d.%m.%Y %H:%M", "%d.%m.%Y"):
            try:
                parsed = datetime.strptime(candidate, fmt)
                break
            except ValueError:
                continue
        else:
            return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _message_date(message: dict[str, Any]) -> date | None:
    """Calendar date (no time) of a message's parsed ``timestamp``.

    Returns ``None`` when the timestamp is missing/unparseable - used
    by :func:`_filter_messages_for_today` to decide whether a message
    can be confirmed as "today's" at all (see that docstring).
    """
    parsed = _parse_timestamp(message.get("timestamp"))
    return parsed.date() if parsed is not None else None


def _filter_messages_for_today(
    messages: list[dict[str, Any]], today: date | None = None
) -> list[dict[str, Any]]:
    """Keep only messages whose timestamp falls on ``today``.

    Used by :class:`LkosKitaLastMessageSensor` (0.15.0) so the "Letzte
    Nachricht" sensor resets daily: an older message (e.g. from
    yesterday) must never keep showing as the newest one once a new
    day has started. ``today`` defaults to ``local_today()`` (HA time zone) and is
    overridable for deterministic tests, matching the convention used
    by ``_pick_todays_meal()``.

    A message with no parseable timestamp is dropped - there is no way
    to confirm it is from today, so (unlike ``_pick_newest_message()``'s
    own undated-fallback-to-first-entry behavior, which this function
    runs BEFORE) it must not be guessed to be current.
    """
    reference = today or local_today()
    return [message for message in messages if _message_date(message) == reference]


def _pick_newest_message(messages: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Return the chronologically newest entry of an extracted message list.

    The API's own ordering of GET /users/{childId}/dailymessages is NOT
    verified (the existing counter sensor applies no sorting at all and
    just exposes the list as returned), so this never relies on list
    position when a timestamp is available: it picks the entry with the
    greatest parseable ``timestamp``. Ties keep the LAST of the tied
    entries, matching "later in the returned list = later message" for
    same-timestamp items.

    If NO entry has a parseable timestamp, it falls back to the first
    list entry - an explicit, documented choice for an unverifiable
    order, so the sensor still shows a message instead of going unknown.
    Returns None only for an empty list.
    """
    if not messages:
        return None
    best: dict[str, Any] | None = None
    best_ts: datetime | None = None
    for message in messages:
        parsed = _parse_timestamp(message.get("timestamp"))
        if parsed is None:
            continue
        if best_ts is None or parsed >= best_ts:
            best_ts = parsed
            best = message
    if best is not None:
        return best
    return messages[0]


# --- Tagesjournal: newest-event selection + short text summary ---------
#
# Field names below are the ones api.py's _extract_journal_event()
# produces, which in turn mirror the LIVE payload verified in
# tests/fixtures/real_calendar_sample_2026-12-09.json (HealthStatus
# items): StatusType ("MealTime"/"DiaperChange"), TimeOfStatus
# ("09:06:44" - TIME ONLY, no date), Quality ("Good"), Comment (often
# ""), TypeSpecificInformation ("Breakfast"/"Lunch"/"Stool"),
# StartDate ("2026-12-09T09:06:44" - full timestamp). The normalizer maps
# these to start/time/status_type/quality/info/comment. SleepRegistration
# items (sleep_status/unknown_wakeup_time) have NOT been observed live
# yet - those paths stay best-effort, like everywhere else in this
# integration.
_JOURNAL_STATUS_LABELS = {
    "MealTime": "Essen",
    "DiaperChange": "Wickeln",
    "NapTime": "Schlafen",
    "Temperature": "Temperatur",
    "GeneralComment": "Kommentar",
}
# TypeSpecificInformation values, which make the label much more useful
# ("Frühstück" instead of a generic "Essen").
_JOURNAL_INFO_LABELS = {
    "Breakfast": "Frühstück",
    "Lunch": "Mittagessen",
    "Dinner": "Abendessen",
    "Afternoon": "Nachmittagssnack",
    "Snack": "Zwischenmahlzeit",
    "Stool": "Stuhlgang",
    "Urine": "nass",
    "Dry": "trocken",
}
_JOURNAL_QUALITY_LABELS = {
    "Good": "gut",
    "Ok": "ok",
    "Average": "mittel",
    "Medium": "mittel",
    "Bad": "schlecht",
    "Poor": "schlecht",
}
_JOURNAL_SLEEP_LABELS = {
    "Sleeping": "schläft",
    "Asleep": "schläft",
    "Awake": "wach",
    "WokeUp": "aufgewacht",
}


def _parse_time_of_day(value: Any) -> tuple[int, int, int] | None:
    """Parse a TIME-ONLY value ("09:06:44"/"09:06") into an (h, m, s) tuple.

    TimeOfStatus carries no date (verified live), so it can only be
    compared between events of the same day - which is exactly what the
    Tagesjournal is (today's events). Returns None for anything
    unparseable; never raises.
    """
    if not isinstance(value, str) or not value.strip():
        return None
    parts = value.strip().split(":")
    if not 2 <= len(parts) <= 3:
        return None
    try:
        numbers = [int(part) for part in parts]
    except ValueError:
        return None
    while len(numbers) < 3:
        numbers.append(0)
    hour, minute, second = numbers[:3]
    if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
        return None
    return (hour, minute, second)


def _pick_newest_journal_event(events: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Return the chronologically newest journal event.

    Ordering preference, most reliable first:

    1. a full parseable ``start`` timestamp (``StartDate``, live-verified
       as an ISO datetime),
    2. otherwise the time-only ``time`` field (``TimeOfStatus``) - valid
       because the journal only ever covers a single day,
    3. otherwise the LAST list entry: the live calendar response is
       ordered ascending by day/time (see
       tests/fixtures/real_calendar_sample_2026-12-09.json, 09:06 ->
       09:50 -> 11:13 -> 12:02) and api.py preserves that order, so the
       last entry is the newest. Documented fallback, not an accident.

    Ties keep the LAST of the tied entries (same reasoning). Returns None
    only for an empty list.
    """
    if not events:
        return None
    best: dict[str, Any] | None = None
    best_ts: datetime | None = None
    for event in events:
        parsed = _parse_timestamp(event.get("start"))
        if parsed is None:
            continue
        if best_ts is None or parsed >= best_ts:
            best_ts = parsed
            best = event
    if best is not None:
        return best

    best_tod: tuple[int, int, int] | None = None
    for event in events:
        parsed_tod = _parse_time_of_day(event.get("time"))
        if parsed_tod is None:
            continue
        if best_tod is None or parsed_tod >= best_tod:
            best_tod = parsed_tod
            best = event
    if best is not None:
        return best
    return events[-1]


def _summarize_journal_event(event: dict[str, Any]) -> str | None:
    """Short, readable German summary of one normalized journal event.

    Examples with live-verified HealthStatus payloads:
    ``{"status_type": "MealTime", "info": "Breakfast", "quality": "Good"}``
    -> ``"Frühstück - gut"``;
    ``{"status_type": "DiaperChange", "info": "Stool"}``
    -> ``"Wickeln (Stuhlgang)"``.

    Unknown/absent values degrade instead of failing: an unmapped
    StatusType/Quality is shown verbatim, and an event with no usable
    field at all falls back to its ``item_type`` (and finally to None, so
    the sensor shows ``unknown`` rather than an empty string).
    """
    try:
        status_type = event.get("status_type")
        info = event.get("info")
        quality = event.get("quality")
        comment = event.get("comment")
        sleep_status = event.get("sleep_status")

        label: str | None = None
        detail: str | None = None
        if status_type == "MealTime" and info:
            # "Frühstück"/"Mittagessen"/... is more informative than
            # "Essen (Breakfast)".
            label = _JOURNAL_INFO_LABELS.get(str(info), str(info))
        elif status_type:
            label = _JOURNAL_STATUS_LABELS.get(str(status_type), str(status_type))
            if info:
                detail = _JOURNAL_INFO_LABELS.get(str(info), str(info))
        elif sleep_status:
            label = "Schlafen"
            detail = _JOURNAL_SLEEP_LABELS.get(str(sleep_status), str(sleep_status))
        if label is None:
            item_type = event.get("item_type")
            label = str(item_type) if item_type else None
        if label is None:
            return None

        summary = label
        if detail:
            summary = f"{summary} ({detail})"
        if quality:
            summary = f"{summary} - {_JOURNAL_QUALITY_LABELS.get(str(quality), str(quality))}"
        if comment:
            summary = f"{summary}: {comment}"
        return summary
    except Exception:  # pragma: no cover - defensive catch-all, never crash
        _LOGGER.debug("Could not summarize a journal event", exc_info=True)
        return None

