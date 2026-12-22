"""Check-in Nachricht (= Tagesmitteilung an die Kita): pure helpers.

Read side: ``GET /users/{child}/dailymessages`` (already fetched, no extra
call). Write side: only the request BODY of ``POST /users/{child}/dailymessages``
is built here for the dry run; nothing in this module sends anything.
Source: docs/recon/lkos-kita-checkin-messenger-details-recon.md (APK analysis, NOT
live confirmed).
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from homeassistant.util import dt as dt_util

from .common import get_ci, local_today, parse_dt, text


def todays_checkin_message(raw: Any, today: date | None = None) -> dict[str, Any] | None:
    """Newest daily message dated today (HA time zone), else None. Never raises.

    Returns ``{"text": str, "date": date}``. Keys are read case-insensitively
    (live API: PascalCase); entries without text or parseable date are skipped.
    """
    if not isinstance(raw, list):
        return None
    reference = today or local_today()
    best: tuple[datetime, str] | None = None
    for entry in raw:
        message = text(get_ci(entry, "Message"))
        parsed = parse_dt(get_ci(entry, "Date"))
        if message is None or parsed is None:
            continue
        local = parsed.astimezone(dt_util.DEFAULT_TIME_ZONE)
        if local.date() != reference:
            continue
        if best is None or local >= best[0]:
            best = (local, message)
    if best is None:
        return None
    return {"text": best[1], "date": best[0].date()}


def build_checkin_message_payload(message: str, child_id: int, day: date) -> dict[str, Any]:
    """POST body ``{Message, UserId, Date}`` (DailyMessageData, from the APK).

    From the app code (static analysis, NOT live confirmed): the key is
    ``Date`` (``@SerializedName("Date")``), format ``yyyy-MM-dd'T'HH:mm:ss``
    with 00:00:00, no zone/offset (local day); ``UserId`` is the child id.
    Deleting a message would be the same POST with an empty ``Message``
    (not implemented).
    """
    return {"Message": message, "UserId": child_id, "Date": f"{day.isoformat()}T00:00:00"}
