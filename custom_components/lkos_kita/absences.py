"""Pure helpers: merge Cause/Comment from the absence history into calendar items.

The calendar ``Absence`` item (``GET /calendar/calendaritems``) carries
neither ``Cause`` nor ``Comment``; both only exist in the absence history
``GET /users/{childId}/absence?type=Illness|DayOff`` (APK analysis, static,
NOT live-confirmed): entries with ``Id``, ``Type``, ``Cause``, ``Comment``,
``FirstAbsentDay``, ``LastAbsentDay``, ``UserId``.

Matching (an item is only enriched if the match is unambiguous):

1. by id: the item's ``Id`` equals the history entry's ``Id`` (compared as
   strings; exactly one entry);
2. fallback: same absence type AND the item's ``Recipients`` contain the
   child AND the item's start date lies within ``FirstAbsentDay`` ..
   ``LastAbsentDay`` of exactly one entry.

Only non-empty ``Cause``/``Comment`` strings are merged and an existing
value in the item is never overwritten. Inputs are never mutated.
"""
from __future__ import annotations

from typing import Any

from .common import get_ci, parse_dt, text

ABSENCE_TYPES = ("Illness", "DayOff")


def _is_absence(item: Any) -> bool:
    return isinstance(item, dict) and get_ci(item, "ItemType") == "Absence"


def _item_type(item: dict[str, Any]) -> str | None:
    value = get_ci(item, "AbsenceType")
    return value if value in ABSENCE_TYPES else None


def absence_types_in(items: Any) -> list[str]:
    """Distinct known absence types (sorted) present among calendar items."""
    found = {
        t
        for item in (items if isinstance(items, list) else [])
        if _is_absence(item) and (t := _item_type(item)) is not None
    }
    return sorted(found)


def _has_recipient(item: dict[str, Any], child_id: int) -> bool:
    recipients = get_ci(item, "Recipients")
    if not isinstance(recipients, list):
        return False
    for recipient in recipients:
        if isinstance(recipient, dict) and text(get_ci(recipient, "Id")) == str(child_id):
            return True
    return False


def _covers(entry: dict[str, Any], day) -> bool:
    first = parse_dt(get_ci(entry, "FirstAbsentDay"))
    if first is None:
        return False
    last = parse_dt(get_ci(entry, "LastAbsentDay")) or first
    return first.date() <= day <= last.date()


def _match(item: dict[str, Any], entries: list[dict[str, Any]], child_id: int) -> dict[str, Any] | None:
    item_id = text(get_ci(item, "Id"))
    if item_id is not None:
        by_id = [e for e in entries if text(get_ci(e, "Id")) == item_id]
        if len(by_id) == 1:
            return by_id[0]
        if len(by_id) > 1:
            return None
    start = parse_dt(get_ci(item, "StartDate"))
    if start is None or not _has_recipient(item, child_id):
        return None
    covering = [e for e in entries if _covers(e, start.date())]
    return covering[0] if len(covering) == 1 else None


def merge_absence_details(items: Any, histories: Any, child_id: int) -> Any:
    """Return ``items`` with ``Cause``/``Comment`` merged from ``histories``.

    ``histories`` maps absence type -> raw history list (``None``/garbage
    tolerated). Items are copied only when something is merged; anything
    unmatched or ambiguous is returned unchanged.
    """
    if not isinstance(items, list) or not isinstance(histories, dict):
        return items
    out = []
    for item in items:
        if not _is_absence(item):
            out.append(item)
            continue
        absence_type = _item_type(item)
        raw = histories.get(absence_type) if absence_type else None
        entries = [e for e in raw if isinstance(e, dict)] if isinstance(raw, list) else []
        entry = _match(item, entries, child_id) if entries else None
        if entry is None:
            out.append(item)
            continue
        merged = dict(item)
        for field in ("Cause", "Comment"):
            value = text(get_ci(entry, field))
            if value is not None and not merged.get(field):
                merged[field] = value
        out.append(merged)
    return out



def describe_absence_list_structure(raw: Any) -> dict[str, Any]:
    """Structure-only description of ``GET /AbsenceList`` for the DEBUG log.

    Type, length and KEY NAMES only (first entry of lists, two dict levels),
    never any value: the response carries titles, comments and causes.
    """
    info: dict[str, Any] = {"type": type(raw).__name__}
    if isinstance(raw, list):
        info["length"] = len(raw)
        first = next((e for e in raw if isinstance(e, dict)), None)
        info["first_keys"] = sorted(str(k) for k in first) if first else []
    elif isinstance(raw, dict):
        info["keys"] = sorted(str(k) for k in raw)
        lists: dict[str, Any] = {}
        for key, value in raw.items():
            candidates = [(str(key), value)]
            if isinstance(value, dict):
                candidates += [(f"{key}.{k}", v) for k, v in value.items()]
            for name, item in candidates:
                if isinstance(item, list):
                    inner = next((e for e in item if isinstance(e, dict)), None)
                    lists[name] = {
                        "length": len(item),
                        "first_keys": sorted(str(k) for k in inner) if inner else [],
                    }
        if lists:
            info["lists"] = lists
    return info
