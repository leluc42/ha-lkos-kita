"""Pure helpers for the Postfach sensor (``GET /mails``, ``GET /mailsunread``).

NOT live-confirmed: the structure of the ``/mails`` response is unknown (the
recon only lists the path). All field names below are candidates, read
case-insensitively and defensively; anything missing is skipped. Privacy:
only subject, date, read flag and (if present) the sender's initials are
ever exposed - never bodies, ids, names, addresses or attachments.
"""
from __future__ import annotations

from datetime import timezone
from typing import Any

from .common import parse_dt, text

MAX_RECENT = 5
MAX_SUBJECT_LENGTH = 100
MAX_INITIALS_LENGTH = 10

_LIST_WRAPPER_KEYS = ("mails", "items", "data", "results", "messages", "list")
_SUBJECT_KEYS = ("subject", "title", "topic", "header", "headline")
_DATE_KEYS = ("created", "createddate", "date", "sentdate", "sent", "senddate", "timestamp", "datetime")
_READ_KEYS = ("isread", "read", "isopened", "opened", "mailopened", "hasbeenread")
_UNREAD_KEYS = ("isunread", "unread", "isnew", "new")
_INITIALS_KEYS = ("senderinitials", "frominitials", "initials", "senderabbreviation", "abbreviation", "shortname")
_SENDER_CONTAINER_KEYS = ("sender", "from", "author")


def _get(entry: dict[str, Any], keys: tuple[str, ...]) -> Any:
    """First present value for any of ``keys`` (case-insensitive, in key order)."""
    lowered = {k.lower(): v for k, v in entry.items() if isinstance(k, str)}
    for key in keys:
        if key in lowered and lowered[key] is not None:
            return lowered[key]
    return None


def _as_list(raw: Any) -> list[Any] | None:
    """The mail list: ``raw`` itself or the list inside a known wrapper dict."""
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        lowered = {k.lower(): v for k, v in raw.items() if isinstance(k, str)}
        for key in _LIST_WRAPPER_KEYS:
            if isinstance(lowered.get(key), list):
                return lowered[key]
    return None


def _read_flag(entry: dict[str, Any]) -> bool | None:
    value = _get(entry, _READ_KEYS)
    if isinstance(value, bool):
        return value
    inverted = _get(entry, _UNREAD_KEYS)
    if isinstance(inverted, bool):
        return not inverted
    return None


def _initials(entry: dict[str, Any]) -> str | None:
    found = text(_get(entry, _INITIALS_KEYS))
    if found is None:
        nested = _get(entry, _SENDER_CONTAINER_KEYS)
        if isinstance(nested, dict):
            found = text(_get(nested, _INITIALS_KEYS))
    if found is None or len(found) > MAX_INITIALS_LENGTH:
        return None
    return found


def unread_count_from(raw: Any) -> int | None:
    """Count out of a ``/mailsunread`` body (``{"Count": n}`` or a bare int)."""
    if isinstance(raw, dict):
        count = raw.get("Count", raw.get("count"))
    else:
        count = raw
    if isinstance(count, bool) or not isinstance(count, int):
        return None
    return count


def _sort_key(item: tuple[int, dict[str, Any]]) -> tuple[int, float, int]:
    index, mail = item
    parsed = parse_dt(mail.get("date"))
    if parsed is None:
        return (1, 0.0, index)
    return (0, -parsed.astimezone(timezone.utc).timestamp(), index)


def summarize_mailbox(raw: Any, unread_fallback: Any = None) -> dict[str, Any] | None:
    """Condense the ``/mails`` list.

    Returns ``{"unread", "unread_source", "total", "mails"}`` (``mails`` = the
    newest 5 with ``subject``, ``date``, ``read`` and ``sender`` where
    present) or ``None`` if ``raw`` has no recognisable list. ``unread`` is
    counted from the list when entries carry a read flag, otherwise taken
    from ``unread_fallback`` (``/mailsunread``), else ``None``.
    """
    entries = _as_list(raw)
    if entries is None:
        return None
    mails: list[dict[str, Any]] = []
    flags: list[bool] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        item: dict[str, Any] = {}
        subject = text(_get(entry, _SUBJECT_KEYS))
        if subject is not None:
            item["subject"] = subject[:MAX_SUBJECT_LENGTH]
        date = text(_get(entry, _DATE_KEYS))
        if date is not None:
            item["date"] = date
        read = _read_flag(entry)
        if read is not None:
            item["read"] = read
            flags.append(read)
        sender = _initials(entry)
        if sender is not None:
            item["sender"] = sender
        mails.append(item)
    if flags or not mails:
        unread: int | None = sum(1 for f in flags if not f)
        source = "list"
    else:
        unread = unread_count_from(unread_fallback)
        source = "mailsunread"
    recent = [m for _, m in sorted(enumerate(mails), key=lambda p: _sort_key(p))][:MAX_RECENT]
    return {"unread": unread, "unread_source": source, "total": len(mails), "mails": recent}


def describe_structure(raw: Any) -> dict[str, Any]:
    """Structure-only description for the DEBUG log: type, length, key names of the first entry."""
    entries = _as_list(raw)
    info: dict[str, Any] = {"type": type(raw).__name__}
    if entries is not None:
        info["type"] = "list"
        info["length"] = len(entries)
        first = next((e for e in entries if isinstance(e, dict)), None)
        info["first_keys"] = sorted(str(k) for k in first) if first else []
    elif isinstance(raw, dict):
        info["keys"] = sorted(str(k) for k in raw)
    return info
