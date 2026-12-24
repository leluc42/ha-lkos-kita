"""Services for the LK Osnabrück Kita integration.

DRY-RUN ONLY, no real write path. ``krankmeldung_dry_run`` builds the full
request (URL, method, headers, body) that creating a new absence
(Krankmeldung) would send - ``POST /users/{UserId}/absence`` with an
``AbsenceData`` body (``Type``, ``UserId``, ``FirstAbsentDay``,
``LastAbsentDay``, ``Comment``, ``Cause``) - and shows it in a
persistent_notification. It deliberately calls
``LkosKitaApiClient.build_request_preview()`` (a synchronous, side-effect-
free method, see api.py) instead of ``_request()``/``aiohttp``, so no HTTP
request is ever made.

Why this stays dry-run-only: the write endpoints
(POST/PUT/DELETE .../absence) are derived purely from jadx decompilation
of the official app, verified twice independently in static code review
but NEVER exercised against the live backend. Two things specifically are
NOT confirmed by a real network capture: the exact auth transport (cookie
vs. header, see api.py module docstring point 1) and the response shape
(whether/how the server returns the newly assigned absence Id). See
README "Experimentelle Krankmeldung (Dry-Run)" and
``lkos-kita-illness-write-recon.md`` section 8 for the full write-up. A
real send path must not be built before a genuine HAR/mitmproxy capture
of a real Krankmeldung confirms both.
"""
from __future__ import annotations

import json as _json
import logging
import re
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

import voluptuous as vol

from homeassistant.components.persistent_notification import async_create as _notify_create
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.device_registry import async_get as _dr_async_get
from homeassistant.util import dt as dt_util

from .const import (
    ABHOLUNG_MAX_FUTURE_DAYS,
    ABHOLUNG_NO_PERSON,
    ABHOLUNG_OTHER_PERSON_ALIASES,
    ABHOLUNG_OVERRIDE_TYPE,
    CHECKIN_MESSAGE_MAX_LENGTH,
    DEVICE_GROUP_NAMES,
    DOMAIN,
    HEADER_METADATA,
    KRANKMELDUNG_CAUSE_API,
    KRANKMELDUNG_MAX_PAST_DAYS,
)
from .checkin_message import build_checkin_message_payload
from .pickups import pickup_person_ids

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant, ServiceCall

_LOGGER = logging.getLogger(__name__)

SERVICE_KRANKMELDUNG_DRY_RUN = "krankmeldung_dry_run"

ATTR_DEVICE_ID = "device_id"
ATTR_TYPE = "type"
ATTR_FIRST_ABSENT_DAY = "first_absent_day"
ATTR_LAST_ABSENT_DAY = "last_absent_day"
ATTR_COMMENT = "comment"
ATTR_CAUSE = "cause"

# "Illness" is this service's own purpose; "DayOff" is accepted too
# because the recon confirms both share the exact same endpoint/DTO
# (AbsenceData.Type is just a free string server-side, per the
# decompiled code) - rejecting it here would be an arbitrary, not a
# technical, restriction.
ABSENCE_TYPES = ("Illness", "DayOff")

SERVICE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): str,
        vol.Optional(ATTR_TYPE, default="Illness"): vol.In(ABSENCE_TYPES),
        # 0.46.0: optional (Formular-Standard Von = heute, Bis = Von).
        vol.Optional(ATTR_FIRST_ABSENT_DAY): vol.Any(None, str),
        vol.Optional(ATTR_LAST_ABSENT_DAY): vol.Any(None, str),
        vol.Optional(ATTR_COMMENT): str,
        vol.Optional(ATTR_CAUSE): str,
    }
)


def resolve_child_id(
    entry_id: str, identifier: str, children: list[dict[str, Any]]
) -> int | None:
    """Map one of this integration's device identifiers to a child id.

    Mirrors the device-identifier scheme sensor.py/calendar.py already use
    (see also __init__.py's ``_current_device_identifiers``):

    - ``identifier == entry_id``: the LEGACY/first child, i.e.
      ``children[0]`` if any children are currently known.
    - ``identifier == f"{entry_id}_aggregate"``: the account-level
      "Alle Kinder (Übersicht)" device - NOT a real child, returns
      ``None`` so callers reject it with a clear error instead of
      silently picking a wrong/no child.
    - ``identifier == f"{entry_id}_{child_id}"``: an additional child,
      returned only if that id is still a currently-known active child
      (so a stale/archived child's leftover device can't be used).

    Pure/sync and independent of hass - trivially unit-testable.
    """
    if identifier == entry_id:
        return children[0]["id"] if children else None
    if identifier == f"{entry_id}_aggregate":
        return None
    prefix = f"{entry_id}_"
    if identifier.startswith(prefix):
        try:
            candidate = int(identifier[len(prefix) :])
        except ValueError:
            return None
        if any(child.get("id") == candidate for child in children):
            return candidate
    return None


def _find_domain_identifier(device: Any, entry_id: str) -> str | None:
    """Find this integration's own identifier string for one device entry."""
    for domain, identifier in getattr(device, "identifiers", set()):
        if domain == DOMAIN and (
            identifier == entry_id or identifier.startswith(f"{entry_id}_")
        ):
            return identifier
    return None


def _group_device_to_child_identifier(device: Any, entry: Any) -> str | None:
    """Map a group sub-device identifier (``f"{child_id}_{group}"``) to its child's identifier."""
    coordinator = getattr(entry, "runtime_data", None)
    children = coordinator.children if coordinator is not None else []
    for domain, identifier in getattr(device, "identifiers", set()):
        if domain != DOMAIN:
            continue
        for idx, child in enumerate(children):
            if any(identifier == f"{child['id']}_{group}" for group in DEVICE_GROUP_NAMES):
                return entry.entry_id if idx == 0 else f"{entry.entry_id}_{child['id']}"
    return None


async def _resolve_target_by_identifier(
    hass: "HomeAssistant", entry_id: str, identifier: str
) -> tuple[Any, Any, int, str | None]:
    """Resolve this integration's own (entry_id, identifier) to a child.

    ``identifier`` is the ``lkos_kita`` device identifier string (bare
    ``entry_id`` for the legacy child, ``f"{entry_id}_{child_id}"`` for
    any other active child - see entity.py's
    ``resolve_child_device_context``), NOT the HA device-registry UUID.
    Used both by :func:`_resolve_target` below (after it looks that
    identifier up from a ``device_id``) and directly by the Krankmeldung
    button entity (button.py), which already knows its own identifier
    without any device-registry round-trip.
    """
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None:
        raise ServiceValidationError(
            f"Kein geladener Config Entry für entry_id {entry_id}."
        )
    coordinator = entry.runtime_data
    if coordinator is None:
        raise ServiceValidationError(
            "Die Integration für dieses Gerät ist (noch) nicht geladen."
        )
    child_id = resolve_child_id(entry_id, identifier, coordinator.children)
    if child_id is None:
        raise ServiceValidationError(
            "Dieses Gerät ist kein gültiges Kind für eine Krankmeldung "
            "(z.B. die Sammel-Übersicht 'Alle Kinder', oder das Kind ist "
            "aktuell nicht als aktiv bekannt)."
        )
    child_name = next(
        (
            child.get("name")
            for child in coordinator.children
            if child.get("id") == child_id
        ),
        None,
    )
    return entry, coordinator, child_id, child_name


async def _resolve_target(
    hass: "HomeAssistant", device_id: str
) -> tuple[Any, Any, int, str | None]:
    """Resolve a selected device_id to (config_entry, coordinator, child_id, child_name).

    Raises ServiceValidationError with a user-facing message for every
    failure mode (unknown device, device not linked to this integration,
    integration not loaded yet, or a non-child device such as the
    aggregate device) - never fails silently.
    """
    registry = _dr_async_get(hass)
    device = registry.async_get(device_id)
    if device is None:
        raise ServiceValidationError(f"Unbekannte device_id: {device_id}")

    config_entries = getattr(device, "config_entries", None) or set()
    for entry_id in config_entries:
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None:
            continue
        identifier = _find_domain_identifier(device, entry_id)
        if identifier is None:
            # 0.45.0: Untergeraet einer Funktionsgruppe ("<kind_id>_<gruppe>")
            # -> Kind-Identifier des zugehoerigen Kindes.
            identifier = _group_device_to_child_identifier(device, entry)
        if identifier is None:
            continue
        return await _resolve_target_by_identifier(hass, entry_id, identifier)

    raise ServiceValidationError(
        f"device_id {device_id} gehört zu keiner geladenen lkos_kita-Integration."
    )


def _build_absence_payload(
    child_id: int,
    absence_type: str,
    first_day: date,
    last_day: date,
    comment: str | None,
    cause: str | None,
) -> dict[str, Any]:
    """Build the AbsenceData body as the app code defines it (not live confirmed).

    Only ``Type``, ``UserId``, ``FirstAbsentDay``, ``LastAbsentDay``,
    ``Comment``, ``Cause`` - never ``AbsenceTypeId`` or ``Recipients``.
    Dates: Gson format ``yyyy-MM-dd'T'HH:mm:ss`` (no zone), midnight here
    (the app sends "now" for Illness; midnight is assumed to be accepted).
    ``Comment`` is ``""`` when empty (the app does not omit it). ``Cause`` is
    the ENGLISH app value for the German option (KRANKMELDUNG_CAUSE_API) and
    is omitted for DayOff (the app never sets it there).
    """
    body: dict[str, Any] = {
        "Type": absence_type,
        "UserId": child_id,
        "FirstAbsentDay": f"{first_day.isoformat()}T00:00:00",
        "LastAbsentDay": f"{last_day.isoformat()}T00:00:00",
        "Comment": comment or "",
    }
    if absence_type == "Illness":
        body["Cause"] = KRANKMELDUNG_CAUSE_API[cause] if cause else ""
    return body


def _redact_headers(headers: dict[str, str]) -> dict[str, str]:
    """Mask the session token in a header dict before it reaches the UI.

    Same redaction philosophy as api.py's ``_redact()`` (never show the
    actual secret value, only its presence/length) - applied here too
    even though the notification is only visible to the account's own
    owner, to avoid a session token ending up verbatim in HA's
    notification history/logbook.
    """
    redacted = dict(headers)
    metadata_raw = redacted.get(HEADER_METADATA)
    if metadata_raw:
        try:
            metadata = _json.loads(metadata_raw)
        except ValueError:
            metadata = None
        if isinstance(metadata, dict) and "token" in metadata:
            token = metadata.get("token") or ""
            metadata["token"] = f"<redacted len={len(token)}>" if token else "<empty>"
            redacted[HEADER_METADATA] = _json.dumps(metadata, separators=(",", ":"))
    if "X-SessionToken" in redacted:
        token = redacted["X-SessionToken"]
        redacted["X-SessionToken"] = f"<redacted len={len(token)}>" if token else "<empty>"
    return redacted


def _format_notification(
    preview: dict[str, Any],
    child_name: str | None,
    child_id: int,
    cause_label: str | None = None,
) -> str:
    cause_line = []
    if cause_label and preview["body"].get("Cause"):
        cause_line = [f"Grund: {cause_label} (API-Wert: {preview['body']['Cause']})"]
    headers_redacted = _redact_headers(preview["headers"])
    return "\n".join(
        [
            "**⚠️ DRY RUN – es wurde NICHTS an die echte LKOS-Kita-API gesendet.**",
            "",
            f"Kind: {child_name or 'unbekannt'} (UserId {child_id})",
            *cause_line,
            "",
            f"`{preview['method']} {preview['url']}`",
            "",
            "**Headers:**",
            "```",
            _json.dumps(headers_redacted, indent=2, ensure_ascii=False),
            "```",
            "",
            "**Body (AbsenceData):**",
            "```",
            _json.dumps(preview["body"], indent=2, ensure_ascii=False),
            "```",
            "",
            "Der Body (nur Type, UserId, FirstAbsentDay, LastAbsentDay, "
            "Comment, Cause; Cause als englischer App-Wert) ist aus dem "
            "App-Code abgeleitet, nicht live bestätigt. "
            "Dieser Dry-Run basiert ausschließlich auf statischer "
            "APK-Dekompilierung (siehe README, Abschnitt 'Experimentelle "
            "Krankmeldung (Dry-Run)'). Auth-Transport (Cookie vs. Header) "
            "und die reale Response-Shape sind NICHT durch einen echten "
            "Netzwerk-Mitschnitt (HAR) verifiziert - bevor daraus ein "
            "echter Sende-Pfad wird, ist genau das noch nötig.",
        ]
    )


async def _async_perform_krankmeldung_dry_run(
    hass: "HomeAssistant",
    entry: Any,
    coordinator: Any,
    child_id: int,
    child_name: str | None,
    absence_type: str,
    first_day: date,
    last_day: date,
    comment: str | None,
    cause: str | None,
) -> None:
    """Shared tail of the Krankmeldung dry run, once the target is resolved.

    Both the ``lkos_kita.krankmeldung_dry_run`` service handler below and
    the Krankmeldung-Dry-Run-senden button entity (button.py) call this -
    the button reads its five sibling select/date/text helper entities'
    CURRENT values (see entity.py's helper registry) and passes them in
    here unchanged, so pressing it replays exactly the same logic/DTO
    shape the service already builds, never a second implementation.

    All three validations below (bis>=von, von not too far in the past,
    Illness requires a Grund) therefore apply identically to BOTH
    operating paths - neither can bypass the other.
    """
    if last_day < first_day:
        raise ServiceValidationError(
            "Abwesend bis darf nicht vor Abwesend von liegen."
        )

    oldest_allowed = _today() - timedelta(days=KRANKMELDUNG_MAX_PAST_DAYS)
    if first_day < oldest_allowed:
        raise ServiceValidationError(
            "Abwesend von liegt zu weit in der Vergangenheit (mehr als "
            f"{KRANKMELDUNG_MAX_PAST_DAYS} Tage vor heute) - bitte Datum "
            "pruefen."
        )

    if absence_type == "Illness" and not cause:
        raise ServiceValidationError(
            "Bei Krankheit muss ein Grund ausgewaehlt werden."
        )

    if absence_type == "Illness" and cause not in KRANKMELDUNG_CAUSE_API:
        raise ServiceValidationError(
            f"Unbekannter Grund '{cause}'. Bitte einen der "
            f"{len(KRANKMELDUNG_CAUSE_API)} Gründe aus der Auswahl wählen."
        )

    payload = _build_absence_payload(
        child_id, absence_type, first_day, last_day, comment, cause
    )

    # DRY RUN: build_request_preview() only ASSEMBLES the request (same
    # headers/URL preparation as a real call, see api.py); it never
    # touches aiohttp/the network. The real send call
    # (``await client._request("POST", f"/users/{child_id}/absence",
    # json=payload)``) is intentionally NOT present anywhere in this
    # module - do not add it without the HAR verification named in the
    # module docstring.
    preview = coordinator.client.build_request_preview(
        "POST", f"/users/{child_id}/absence", json_body=payload
    )

    _LOGGER.info(
        "krankmeldung_dry_run DRY RUN (nichts gesendet): %s %s UserId=%s",
        preview["method"],
        preview["url"],
        child_id,
    )

    _notify_create(
        hass,
        _format_notification(
            preview, child_name, child_id, cause if absence_type == "Illness" else None
        ),
        title="LKOS Kita – Krankmeldung (DRY RUN, nichts gesendet)",
        notification_id=f"lkos_kita_krankmeldung_dry_run_{entry.entry_id}_{child_id}",
    )


async def async_krankmeldung_dry_run_for_identifier(
    hass: "HomeAssistant",
    entry_id: str,
    device_identifier: str,
    *,
    absence_type: str,
    first_day: date,
    last_day: date,
    comment: str | None,
    cause: str | None,
) -> None:
    """Public entry point for button.py - same logic, no device_id lookup.

    The button already knows its own ``(entry_id, device_identifier)``
    (computed exactly like the service's ``_resolve_target`` would end up
    resolving to, see entity.py), so this skips the HA device-registry
    round-trip the service needs and goes straight to
    ``_resolve_target_by_identifier`` before running the identical dry-run
    tail (:func:`_async_perform_krankmeldung_dry_run`).
    """
    entry, coordinator, child_id, child_name = await _resolve_target_by_identifier(
        hass, entry_id, device_identifier
    )
    await _async_perform_krankmeldung_dry_run(
        hass,
        entry,
        coordinator,
        child_id,
        child_name,
        absence_type,
        first_day,
        last_day,
        comment,
        cause,
    )


async def _async_handle_krankmeldung_dry_run(call: "ServiceCall") -> None:
    hass = call.hass
    data = call.data

    raw_first = data.get(ATTR_FIRST_ABSENT_DAY)
    try:
        first_day = date.fromisoformat(raw_first) if raw_first else _today()
    except ValueError as err:
        raise ServiceValidationError(
            f"Ungültiges first_absent_day (erwartet YYYY-MM-DD): {err}"
        ) from err
    raw_last = data.get(ATTR_LAST_ABSENT_DAY)
    try:
        last_day = date.fromisoformat(raw_last) if raw_last else first_day
    except ValueError as err:
        raise ServiceValidationError(
            f"Ungültiges last_absent_day (erwartet YYYY-MM-DD): {err}"
        ) from err

    entry, coordinator, child_id, child_name = await _resolve_target(
        hass, data[ATTR_DEVICE_ID]
    )

    await _async_perform_krankmeldung_dry_run(
        hass,
        entry,
        coordinator,
        child_id,
        child_name,
        data.get(ATTR_TYPE, "Illness"),
        first_day,
        last_day,
        data.get(ATTR_COMMENT),
        data.get(ATTR_CAUSE),
    )


# ---------------------------------------------------------------------
# Abholung (deviating pickup for a single day) - DRY RUN ONLY
# ---------------------------------------------------------------------
#
# Builds the LEGACY-API request ``POST /users/{child}/schedule/overrides``
# (JSON ``PickupOverride``: Type, DayOfTheWeek, Arrive, Leave, ProxyId,
# BusName, Alternate, Comment) from the static APK analysis (see
# docs/recon/lkos-kita-pickup-recon.md). NOT live confirmed: the CURRENT app
# does not use this body but a server-defined form (GET
# users/{child}/schedule/attendanceForm?actionType=Override, then multipart
# POST users/schedule/saveAttendanceForm) whose field names are unknown. A
# real send path needs a HAR capture of that form first - never call
# ``_request`` here.
#
# Body per docs/recon/lkos-kita-pickup-sick-details-recon.md (Gson like the
# app; server acceptance of this legacy path is UNCONFIRMED):
# - Id: 0 (primitive int, always sent); ProxyId: always a number (0 = none).
# - DayOfTheWeek: constant 0 (the app never sets it; no weekday counting).
# - Type: "Pickup" (ScheduleDays$PickupType member).
# - Arrive/Leave: ``yyyy-MM-dd'T'HH:mm:ss`` local; date only carried there.
# - Comment: "" when empty; null fields (Arrive, Leave, Alternate) omitted;
#   BusName never set. No name field exists: the person's name is only shown
#   in the preview, never in the body.

SERVICE_ABHOLUNG_DRY_RUN = "abholung_dry_run"

ATTR_DATE = "date"
ATTR_PERSON = "person"
ATTR_ALTERNATE = "alternate"
ATTR_ARRIVE = "arrive"
ATTR_LEAVE = "leave"

ABHOLUNG_SERVICE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): str,
        vol.Optional(ATTR_DATE): vol.Any(None, str),  # 0.46.0: ohne Angabe heute
        vol.Optional(ATTR_PERSON): vol.Any(None, str),
        vol.Optional(ATTR_ALTERNATE): vol.Any(None, str),
        vol.Optional(ATTR_COMMENT): vol.Any(None, str),
        vol.Optional(ATTR_ARRIVE): vol.Any(None, str),
        vol.Optional(ATTR_LEAVE): vol.Any(None, str),
    }
)

# HH:MM (Text/Entities) oder HH:MM:SS (time-Selector des Formulars, 0.46.0).
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)(:[0-5]\d)?$")


def _today() -> date:
    """Today in HA's configured timezone (not the container's)."""
    return dt_util.now().date()


def _clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def _parse_hhmm(value: str | None, label: str) -> str | None:
    value = _clean(value)
    if value is None:
        return None
    if not _TIME_RE.match(value):
        raise ServiceValidationError(
            f"{label} muss leer sein oder im Format HH:MM stehen (z.B. 07:45)."
        )
    return value[:5]


def _is_other_person(person: str | None) -> bool:
    """True fuer "Andere Person" (Schluessel ``other`` oder Anzeigetext, 0.47.1)."""
    return person is not None and person.casefold() in ABHOLUNG_OTHER_PERSON_ALIASES


def _build_abholung_payload(
    day: date,
    proxy_id: int,
    alternate: str | None,
    comment: str | None,
    arrive: str | None,
    leave: str | None,
) -> dict[str, Any]:
    """PickupOverride body (legacy API form, see section comment above)."""
    body: dict[str, Any] = {
        "Id": 0,
        "Type": ABHOLUNG_OVERRIDE_TYPE,
        "DayOfTheWeek": 0,
    }
    if arrive:
        body["Arrive"] = f"{day.isoformat()}T{arrive}:00"
    if leave:
        body["Leave"] = f"{day.isoformat()}T{leave}:00"
    body["ProxyId"] = proxy_id
    if alternate:
        body["Alternate"] = alternate
    body["Comment"] = comment or ""
    return body


# ProxyId (personenbezogene Id) nie in Benachrichtigung oder Attributen zeigen.
PROXY_ID_HIDDEN = "<aus Abholperson aufgelöst, nicht angezeigt>"
PREVIEW_INCOMPLETE = "unvollständig"
PREVIEW_MAX_LENGTH = 255


def build_abholung_preview(
    day: date | None,
    person: str | None,
    alternate: str | None,
    comment: str | None,
    arrive: str | None,
    leave: str | None,
    persons_raw: Any,
) -> tuple[str, dict[str, Any]]:
    """Klartext + Attribute der Abholung-Vorschau (0.46.2), rein und ohne HTTP.

    Zeigt, was "Melden" senden wuerde: Datum, Person oder Freitext, Zeiten,
    Kommentar (max. 255 Zeichen, sonst mit "…" gekuerzt) und als Attribut
    ``payload`` den Dry-Run-Body (ProxyId verdeckt). Der Freitext zaehlt
    nur bei Person "Andere Person" (0.47.1, wie die Verfuegbarkeit des
    Freitext-Helfers). Ohne Datum, ohne Person bzw. bei "Andere Person"
    ohne Freitext: ``"unvollständig"`` und Attribut ``fehlend``. Die
    Pruefungen beim Melden (Zeitraum, nicht beides, Zeitfolge) bleiben in
    :func:`_async_perform_abholung_dry_run`.
    """
    person = _clean(person)
    if person == ABHOLUNG_NO_PERSON:
        person = None
    other = _is_other_person(person)
    alternate = _clean(alternate) if other else None
    if other:
        person = None
    comment = _clean(comment)
    arrive = _clean(arrive)
    leave = _clean(leave)

    missing = []
    if day is None:
        missing.append("Datum")
    if other and alternate is None:
        missing.append("Freitext")
    elif not other and person is None:
        missing.append("Abholperson")
    if missing:
        return PREVIEW_INCOMPLETE, {"fehlend": missing}

    who = person if person is not None else f"{alternate} (Freitext)"
    parts = [f"Abholung am {day:%d.%m.%Y} durch {who}"]
    if arrive:
        parts.append(f"Bringzeit {arrive}")
    if leave:
        parts.append(f"Abholzeit {leave}")
    if comment:
        parts.append(f"Kommentar: {comment}")
    text = ", ".join(parts)
    if len(text) > PREVIEW_MAX_LENGTH:
        text = text[: PREVIEW_MAX_LENGTH - 1] + "…"

    proxy_id = 0
    if person is not None:
        proxy_id = pickup_person_ids(persons_raw).get(person, 0)
    body = _build_abholung_payload(day, proxy_id, alternate if person is None else None, comment, arrive, leave)
    if body.get("ProxyId"):
        body["ProxyId"] = PROXY_ID_HIDDEN
    return text, {"payload": body}


def _format_abholung_notification(
    preview: dict[str, Any],
    child_name: str | None,
    child_id: int,
    day: date,
    person: str | None,
) -> str:
    # The ProxyId is resolved internally and never shown; everything else
    # of the body is shown exactly as built.
    body = dict(preview["body"])
    if body.get("ProxyId"):
        body["ProxyId"] = PROXY_ID_HIDDEN
    return "\n".join(
        [
            "**⚠️ DRY RUN – es wurde NICHTS an die echte LKOS-Kita-API gesendet.**",
            "",
            f"Kind: {child_name or 'unbekannt'} (UserId {child_id})",
            f"Datum: {day.isoformat()}",
            f"Abholperson: {person or '–'}",
            "",
            f"`{preview['method']} {preview['url']}`",
            "",
            "**Headers:**",
            "```",
            _json.dumps(_redact_headers(preview["headers"]), indent=2, ensure_ascii=False),
            "```",
            "",
            "**Body (PickupOverride, Alt-API-Form):**",
            "```",
            _json.dumps(body, indent=2, ensure_ascii=False),
            "```",
            "",
            "**Nicht live bestätigt:** Der Body ist aus der statischen "
            "App-Analyse abgeleitet. Pfad: Altpfad der App, Server-Akzeptanz "
            "unbestätigt; die aktuelle App nutzt saveAttendanceForm "
            "(Server-Formular, Multipart, Feldnamen unbekannt, HAR nötig). "
            "DayOfTheWeek ist wie in der App konstant 0, Arrive/Leave tragen "
            "das Datum, ProxyId 0 = keine Auswahl. Ein Namensfeld gibt es "
            "nicht: der Name der Abholperson steht nur hier zur Anzeige.",
        ]
    )


async def _async_perform_abholung_dry_run(
    hass: "HomeAssistant",
    entry: Any,
    coordinator: Any,
    child_id: int,
    child_name: str | None,
    day: date,
    person: str | None,
    alternate: str | None,
    comment: str | None,
    arrive: str | None,
    leave: str | None,
) -> None:
    """Shared validation + dry run for the Abholung button and the service.

    Raises ServiceValidationError (German text) before anything is built;
    the caller keeps its inputs in that case.
    """
    today = _today()
    if day < today:
        raise ServiceValidationError(
            "Das Datum der Abholung liegt in der Vergangenheit."
        )
    if day > today + timedelta(days=ABHOLUNG_MAX_FUTURE_DAYS):
        raise ServiceValidationError(
            f"Das Datum der Abholung liegt mehr als {ABHOLUNG_MAX_FUTURE_DAYS} "
            "Tage in der Zukunft."
        )

    person = _clean(person)
    if person == ABHOLUNG_NO_PERSON:
        person = None
    alternate = _clean(alternate)
    comment = _clean(comment)
    if _is_other_person(person):
        # 0.47.1: "Andere Person" verlangt den Freitext.
        if alternate is None:
            raise ServiceValidationError(
                "Bei „Andere Person“ bitte im Freitext angeben, wer abholt."
            )
        person = None
    if person is None and alternate is None:
        raise ServiceValidationError(
            "Bitte eine Abholperson auswählen oder „Andere Person“ wählen "
            "und einen Freitext angeben."
        )
    if person is not None and alternate is not None:
        raise ServiceValidationError(
            "Bitte entweder eine Abholperson oder einen Freitext angeben, "
            "nicht beides."
        )

    arrive = _parse_hhmm(arrive, "Bringzeit")
    leave = _parse_hhmm(leave, "Abholzeit")
    if arrive and leave and leave < arrive:
        raise ServiceValidationError("Die Abholzeit darf nicht vor der Bringzeit liegen.")

    proxy_id = 0
    if person is not None:
        getter = getattr(coordinator, "cached_pickup_persons", None)
        proxy_id = pickup_person_ids(getter() if getter else None).get(person)
        if proxy_id is None:
            raise ServiceValidationError(
                f"Die Abholperson '{person}' steht nicht in der aktuellen "
                "Abholpersonen-Liste. Bitte neu auswählen oder den Freitext nutzen."
            )

    payload = _build_abholung_payload(day, proxy_id, alternate, comment, arrive, leave)

    # DRY RUN: only assembles the request, never sends it (see section comment).
    preview = coordinator.client.build_request_preview(
        "POST", f"/users/{child_id}/schedule/overrides", json_body=payload
    )

    _LOGGER.info(
        "abholung_dry_run DRY RUN (nichts gesendet): %s %s UserId=%s",
        preview["method"],
        preview["url"],
        child_id,
    )

    _notify_create(
        hass,
        _format_abholung_notification(preview, child_name, child_id, day, person),
        title="LKOS Kita – Abholung (DRY RUN, nichts gesendet)",
        notification_id=f"lkos_kita_abholung_dry_run_{entry.entry_id}_{child_id}",
    )


async def async_abholung_dry_run_for_identifier(
    hass: "HomeAssistant",
    entry_id: str,
    device_identifier: str,
    *,
    day: date,
    person: str | None,
    alternate: str | None,
    comment: str | None,
    arrive: str | None,
    leave: str | None,
) -> None:
    """Entry point for button.py (own device identifier, no registry lookup)."""
    entry, coordinator, child_id, child_name = await _resolve_target_by_identifier(
        hass, entry_id, device_identifier
    )
    await _async_perform_abholung_dry_run(
        hass, entry, coordinator, child_id, child_name,
        day, person, alternate, comment, arrive, leave,
    )


async def _async_handle_abholung_dry_run(call: "ServiceCall") -> None:
    data = call.data
    raw_day = data.get(ATTR_DATE)
    try:
        day = date.fromisoformat(raw_day) if raw_day else _today()
    except ValueError as err:
        raise ServiceValidationError(
            f"Ungültiges date (erwartet YYYY-MM-DD): {err}"
        ) from err

    entry, coordinator, child_id, child_name = await _resolve_target(
        call.hass, data[ATTR_DEVICE_ID]
    )
    await _async_perform_abholung_dry_run(
        call.hass, entry, coordinator, child_id, child_name,
        day,
        data.get(ATTR_PERSON),
        data.get(ATTR_ALTERNATE),
        data.get(ATTR_COMMENT),
        data.get(ATTR_ARRIVE),
        data.get(ATTR_LEAVE),
    )


# ---------------------------------------------------------------------
# Check-in Nachricht (daily message to the Kita) - DRY RUN ONLY
# ---------------------------------------------------------------------
#
# Builds ``POST /users/{child}/dailymessages`` with ``{Message, UserId, Date}``
# (DailyMessageData from the APK, docs/recon/lkos-kita-checkin-messenger-details-recon.md).
# NOT live confirmed. Never calls
# ``_request`` - the dry run is the only mode.

SERVICE_SEND_CHECKIN_MESSAGE = "send_checkin_message"
ATTR_MESSAGE = "message"

CHECKIN_MESSAGE_SERVICE_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_DEVICE_ID): str,
        vol.Required(ATTR_MESSAGE): vol.Any(None, str),
        vol.Optional(ATTR_DATE): vol.Any(None, str),
    }
)


def _checkin_error(key: str, **placeholders: str) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key=key,
        translation_placeholders=placeholders or None,
    )


def _format_checkin_message_notification(
    preview: dict[str, Any], child_name: str | None, child_id: int, day: date
) -> str:
    return "\n".join(
        [
            "**⚠️ DRY RUN – es wird nichts gesendet (nichts an die echte LKOS-Kita-API).**",
            "",
            f"Kind: {child_name or 'unbekannt'} (UserId {child_id})",
            f"Datum: {day.isoformat()}",
            "",
            f"`{preview['method']} {preview['url']}`",
            "",
            "**Headers:**",
            "```",
            _json.dumps(_redact_headers(preview["headers"]), indent=2, ensure_ascii=False),
            "```",
            "",
            "**Body (DailyMessageData):**",
            "```",
            _json.dumps(preview["body"], indent=2, ensure_ascii=False),
            "```",
            "",
            "**Nicht live bestätigt, es wird nichts gesendet:** Der Body ist aus der "
            "statischen App-Analyse abgeleitet (Schlüssel Date, Format "
            "yyyy-MM-ddT00:00:00 ohne Zeitzone). Die Serverantwort und ein "
            "serverseitiges Längenlimit sind offen; "
            f"{CHECKIN_MESSAGE_MAX_LENGTH} Zeichen ist nur eine Schutzgrenze der "
            "Integration, kein App-Limit. "
            "Für einen echten Versand ist ein HAR-Mitschnitt nötig.",
        ]
    )


async def _async_perform_checkin_message_dry_run(
    hass: "HomeAssistant",
    entry: Any,
    coordinator: Any,
    child_id: int,
    child_name: str | None,
    message: str | None,
    day: date,
) -> None:
    """Shared validation + dry run for the button and the service."""
    message = _clean(message)
    if message is None:
        raise _checkin_error("checkin_message_empty")
    if len(message) > CHECKIN_MESSAGE_MAX_LENGTH:
        raise _checkin_error("checkin_message_too_long", max=str(CHECKIN_MESSAGE_MAX_LENGTH))
    if day < _today():
        raise _checkin_error("checkin_message_date_past")

    payload = build_checkin_message_payload(message, child_id, day)
    # DRY RUN: only assembles the request, never sends it.
    preview = coordinator.client.build_request_preview(
        "POST", f"/users/{child_id}/dailymessages", json_body=payload
    )
    _LOGGER.info(
        "send_checkin_message DRY RUN (nichts gesendet): %s %s UserId=%s",
        preview["method"],
        preview["url"],
        child_id,
    )
    _notify_create(
        hass,
        _format_checkin_message_notification(preview, child_name, child_id, day),
        title="LKOS Kita – Check-in Nachricht (DRY RUN, nichts gesendet)",
        notification_id=f"lkos_kita_checkin_message_dry_run_{entry.entry_id}_{child_id}",
    )


async def async_checkin_message_dry_run_for_identifier(
    hass: "HomeAssistant",
    entry_id: str,
    device_identifier: str,
    *,
    message: str | None,
    day: date,
) -> None:
    """Entry point for button.py (own device identifier, no registry lookup)."""
    entry, coordinator, child_id, child_name = await _resolve_target_by_identifier(
        hass, entry_id, device_identifier
    )
    await _async_perform_checkin_message_dry_run(
        hass, entry, coordinator, child_id, child_name, message, day
    )


async def _async_handle_send_checkin_message(call: "ServiceCall") -> None:
    data = call.data
    raw_day = data.get(ATTR_DATE)
    try:
        day = date.fromisoformat(raw_day) if raw_day else _today()
    except ValueError as err:
        raise _checkin_error("checkin_message_date_invalid", error=str(err)) from err
    entry, coordinator, child_id, child_name = await _resolve_target(
        call.hass, data[ATTR_DEVICE_ID]
    )
    await _async_perform_checkin_message_dry_run(
        call.hass, entry, coordinator, child_id, child_name, data.get(ATTR_MESSAGE), day
    )


def async_setup_services(hass: "HomeAssistant") -> None:
    """Register this integration's hass-wide services exactly once.

    Services are hass-wide (not per config entry), so this must be
    idempotent across multiple config entries (multiple LKOS Kita
    accounts) all calling it from their own ``async_setup_entry``.
    """
    if hass.services.has_service(DOMAIN, SERVICE_KRANKMELDUNG_DRY_RUN):
        return
    hass.services.async_register(
        DOMAIN,
        SERVICE_KRANKMELDUNG_DRY_RUN,
        _async_handle_krankmeldung_dry_run,
        schema=SERVICE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_ABHOLUNG_DRY_RUN,
        _async_handle_abholung_dry_run,
        schema=ABHOLUNG_SERVICE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SEND_CHECKIN_MESSAGE,
        _async_handle_send_checkin_message,
        schema=CHECKIN_MESSAGE_SERVICE_SCHEMA,
    )
