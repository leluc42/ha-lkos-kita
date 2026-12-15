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
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

import voluptuous as vol

from homeassistant.components.persistent_notification import async_create as _notify_create
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.device_registry import async_get as _dr_async_get

from .const import DOMAIN, HEADER_METADATA, KRANKMELDUNG_MAX_PAST_DAYS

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
        vol.Required(ATTR_FIRST_ABSENT_DAY): str,
        vol.Required(ATTR_LAST_ABSENT_DAY): str,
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
    """Build the AbsenceData body exactly as the decompiled DTO defines it.

    Field order/names/types mirror ``AbsenceData.java`` 1:1 (see recon):
    ``Type``, ``UserId``, ``FirstAbsentDay``, ``LastAbsentDay``,
    ``Comment``, ``Cause``. Dates use the app-wide Gson date format
    ``yyyy-MM-dd'T'HH:mm:ss`` (no timezone/millis), midnight-anchored like
    the app's own default.
    """
    return {
        "Type": absence_type,
        "UserId": child_id,
        "FirstAbsentDay": f"{first_day.isoformat()}T00:00:00",
        "LastAbsentDay": f"{last_day.isoformat()}T00:00:00",
        "Comment": comment or None,
        "Cause": cause if absence_type == "Illness" else None,
    }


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


def _format_notification(preview: dict[str, Any], child_name: str | None, child_id: int) -> str:
    headers_redacted = _redact_headers(preview["headers"])
    return "\n".join(
        [
            "**⚠️ DRY RUN – es wurde NICHTS an die echte LKOS-Kita-API gesendet.**",
            "",
            f"Kind: {child_name or 'unbekannt'} (UserId {child_id})",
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

    oldest_allowed = date.today() - timedelta(days=KRANKMELDUNG_MAX_PAST_DAYS)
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
        _format_notification(preview, child_name, child_id),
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

    try:
        first_day = date.fromisoformat(data[ATTR_FIRST_ABSENT_DAY])
    except (KeyError, ValueError) as err:
        raise ServiceValidationError(
            f"Ungültiges first_absent_day (erwartet YYYY-MM-DD): {err}"
        ) from err
    try:
        last_day = date.fromisoformat(data[ATTR_LAST_ABSENT_DAY])
    except (KeyError, ValueError) as err:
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
