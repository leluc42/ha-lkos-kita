"""Today's check-in/check-out time of a child, derived from the calendar items.

Pure logic (no HA imports, no network). The calendar items already fetched
by the coordinator contain ``CheckinStatus`` entries (seen in a real
response): ``Status`` (e.g. CheckedOut), ``StartDate`` (check-in),
``EndDate`` (check-out) and ``Recipients`` (the child). This module reads
``StartDate`` (earliest check-in) and, for ``Status == "CheckedOut"`` only,
``EndDate`` (latest check-out). Assumption (not confirmed for every institution):
StartDate is the check-in time, EndDate the check-out time.

Dates arrive without a time zone and are read as local wall time of the
given zone (no UTC offset is applied); a value that carries an offset is
converted into that zone.
"""
from __future__ import annotations

from datetime import date, datetime, tzinfo
from typing import Any

from .api import flatten_calendar_items
from .common import get_ci

CHECKIN_ITEM_TYPE = "CheckinStatus"
CHECKED_OUT_STATUS = "CheckedOut"


def _parse_start(value: Any, tz: tzinfo) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=tz)
    return parsed.astimezone(tz)


def _is_recipient(item: dict[str, Any], child_id: Any) -> bool:
    recipients = get_ci(item, "Recipients")
    if not isinstance(recipients, list):
        return False
    wanted = str(child_id)
    for recipient in recipients:
        if get_ci(recipient, "Id") is not None and str(get_ci(recipient, "Id")) == wanted:
            return True
    return False


def earliest_checkin_time(calendar_items: Any, child_id: Any, today: date, tz: tzinfo) -> str | None:
    """Earliest check-in of ``child_id`` on ``today`` as ``"HH:MM"``, else None.

    ``today`` is the date in the Home Assistant time zone ``tz``. Items of other
    children, other days or other types are ignored; unexpected data yields
    None instead of raising (fail-open).
    """
    try:
        items = flatten_calendar_items(calendar_items)
    except Exception:  # noqa: BLE001 - never break the update for a helper default
        return None
    best: datetime | None = None
    for item in items:
        if not isinstance(item, dict) or get_ci(item, "ItemType") != CHECKIN_ITEM_TYPE:
            continue
        if not _is_recipient(item, child_id):
            continue
        start = _parse_start(get_ci(item, "StartDate"), tz)
        if start is None or start.date() != today:
            continue
        if best is None or start < best:
            best = start
    return best.strftime("%H:%M") if best else None


def latest_checkout_time(calendar_items: Any, child_id: Any, today: date, tz: tzinfo) -> str | None:
    """Latest check-out of ``child_id`` on ``today`` as ``"HH:MM"``, else None.

    Only items with ``Status == "CheckedOut"`` count: for ``CheckedIn`` the
    ``EndDate`` is not a real check-out time. Assumption (not confirmed for
    every institution): ``EndDate`` of a ``CheckedOut`` item is the check-out
    time. Fail-open like :func:`earliest_checkin_time`.
    """
    try:
        items = flatten_calendar_items(calendar_items)
    except Exception:  # noqa: BLE001 - never break the update for a helper default
        return None
    best: datetime | None = None
    for item in items:
        if not isinstance(item, dict) or get_ci(item, "ItemType") != CHECKIN_ITEM_TYPE:
            continue
        if get_ci(item, "Status") != CHECKED_OUT_STATUS:
            continue
        if not _is_recipient(item, child_id):
            continue
        end = _parse_start(get_ci(item, "EndDate"), tz)
        if end is None or end.date() != today:
            continue
        if best is None or end > best:
            best = end
    return best.strftime("%H:%M") if best else None
