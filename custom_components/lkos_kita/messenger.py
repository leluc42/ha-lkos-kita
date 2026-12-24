"""Pure helpers for the Messenger (Kontaktbuch) sensors, read-only.

Sources (see docs/recon/lkos-kita-messages-recon.md, static APK analysis, NOT
live-confirmed): ``GET /ContactBook/GetLatestMessagesForProxyChildrenAndGroups``
(thread list: ``threadId``, ``siteId``, ``lastMessage``, ``lastMessageDate``,
``hasUnreadMessage``, ``objectId``) and ``GET /users/bagdecount/{parentId}``
(``MessengerThreads[].ChatId``/``UnreadMessagesCount``). The thread history
(``GetContactBookByChatId``) is only read when the user enabled the option
``messenger_fetch_sender`` (0.49.0, it might mark messages as read for the
staff); :func:`extract_latest_sender` reads sender and staff flag from it. Everything is read case-insensitively and defensively; unknown shapes
yield "no data", never an error. Ids are never exposed.
"""
from __future__ import annotations

from datetime import timezone
from typing import Any

from .common import get_ci, parse_dt, text

MAX_THREADS = 10
MAX_THREAD_TEXT = 200
MAX_STATE_LENGTH = 255
MAX_FULL_TEXT_LENGTH = 2000

_LIST_WRAPPER_KEYS = ("threads", "items", "data", "results", "messages", "list")


def _as_list(raw: Any) -> list[Any] | None:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        for key in _LIST_WRAPPER_KEYS:
            value = get_ci(raw, key)
            if isinstance(value, list):
                return value
    return None


def _shorten(value: str | None, limit: int) -> str | None:
    if value is not None and len(value) > limit:
        return value[: limit - 1].rstrip() + "\u2026"
    return value


def _flag(value: Any) -> bool | None:
    return value if isinstance(value, bool) else None


def _int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value.strip())
    return None


def _normalize(entry: dict[str, Any]) -> dict[str, Any]:
    """One thread entry -> internal dict (``chat_id``/``object_id`` stay internal)."""
    last = get_ci(entry, "lastMessage")
    nested = last if isinstance(last, dict) else {}
    body = text(get_ci(nested, "message", "text")) if nested else text(last)
    if body is None:
        body = text(get_ci(entry, "message", "text"))
    date = parse_dt(
        get_ci(nested, "publishDateTime", "date")
        if nested and get_ci(nested, "publishDateTime", "date") is not None
        else get_ci(entry, "lastMessageDate", "publishDateTime")
    )
    sender = text(get_ci(nested, "publisherName")) if nested else None
    if sender is None:
        sender = text(get_ci(entry, "publisherName"))
    staff = _flag(get_ci(nested, "publisherIsEmployee")) if nested else None
    if staff is None:
        staff = _flag(get_ci(entry, "publisherIsEmployee"))
    return {
        "text": body,
        "date": date,
        "unread": _flag(get_ci(entry, "hasUnreadMessage")),
        "sender": sender,
        "sender_is_staff": staff,
        "chat_id": text(get_ci(entry, "threadId", "chatId")),
        "institution_id": text(get_ci(entry, "siteId", "InstitutionId")),
        "object_id": _int(get_ci(entry, "objectId")),
    }


def _sort_key(item: tuple[int, dict[str, Any]]) -> tuple[int, float, int]:
    index, thread = item
    date = thread["date"]
    if date is None:
        return (1, 0.0, index)
    return (0, -date.astimezone(timezone.utc).timestamp(), index)


def _for_child(
    threads: list[dict[str, Any]], child_id: int | None, known_child_ids: list[int]
) -> list[dict[str, Any]]:
    """Threads of one child.

    A thread whose ``objectId`` is a known child id belongs to that child
    only; threads without such an id (groups, accounts, field missing) are
    shown for every child.
    """
    if child_id is None:
        return threads
    known = set(known_child_ids)
    return [
        t for t in threads if t["object_id"] is None or t["object_id"] not in known or t["object_id"] == child_id
    ]


def _badge_sum(badges: Any, chat_ids: set[str] | None) -> int | None:
    entries = get_ci(badges, "MessengerThreads")
    if not isinstance(entries, list) or not entries:
        return None
    total = 0
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        count = get_ci(entry, "UnreadMessagesCount")
        if isinstance(count, bool) or not isinstance(count, int):
            continue
        chat = text(get_ci(entry, "ChatId"))
        if chat is None or chat_ids is None or chat in chat_ids:
            total += count
    return total


def _public(thread: dict[str, Any]) -> dict[str, Any]:
    return {
        "message": _shorten(thread["text"], MAX_THREAD_TEXT),
        "date": thread["date"].isoformat() if thread["date"] else None,
        "unread": thread["unread"],
        "sender": thread["sender"],
        "sender_is_staff": thread["sender_is_staff"],
    }


def _thread_key(thread: dict[str, Any]) -> str:
    """Cache key of a thread's newest message: chat id + message timestamp."""
    date = thread["date"]
    return f"{thread['chat_id'] or ''}|{date.isoformat() if date else ''}"


def _ordered_for_child(
    raw_threads: Any, child_id: int | None, known_child_ids: list[int] | tuple[int, ...]
) -> tuple[list[Any] | None, list[dict[str, Any]], list[dict[str, Any]]]:
    entries = _as_list(raw_threads)
    threads = [_normalize(e) for e in entries if isinstance(e, dict)] if entries else []
    threads = _for_child(threads, child_id, list(known_child_ids))
    ordered = [t for _, t in sorted(enumerate(threads), key=_sort_key)]
    return entries, threads, ordered


def latest_thread_ref(
    raw_threads: Any, child_id: int | None = None, known_child_ids: list[int] | tuple[int, ...] = ()
) -> dict[str, Any] | None:
    """Ids of the thread behind "Messenger letzte Nachricht" (internal use only).

    ``{"chat_id", "institution_id", "key"}`` of the newest thread with text
    for this child (same choice as :func:`summarize_messenger`), else ``None``.
    Never put into attributes or logs.
    """
    _entries, _threads, ordered = _ordered_for_child(raw_threads, child_id, known_child_ids)
    first = next((t for t in ordered if t["text"] is not None), None)
    if first is None:
        return None
    return {
        "chat_id": first["chat_id"],
        "institution_id": first["institution_id"],
        "key": _thread_key(first),
    }


_POST_LIST_KEYS = ("Posts", "ContactBookMessagePosts", "MessagePosts", "Messages")


def extract_latest_sender(raw: Any) -> dict[str, Any] | None:
    """Sender of the newest post of a thread history (``GetContactBookByChatId``).

    Posts from ``Posts``/``ContactBookMessagePosts`` (case-insensitive); the
    post flagged ``IsLastMessage`` wins, else the newest ``PublishDate``/
    ``PublishDateTime``, else the last entry. Returns ``{"sender",
    "sender_is_staff"}`` or ``None`` without usable data. Never raises.
    """
    if not isinstance(raw, dict):
        return None
    posts = None
    for key in _POST_LIST_KEYS:
        value = get_ci(raw, key)
        if isinstance(value, list):
            posts = [p for p in value if isinstance(p, dict)]
            break
    if not posts:
        return None
    post = next((p for p in posts if get_ci(p, "IsLastMessage") is True), None)
    if post is None:
        dated = [
            (parse_dt(get_ci(p, "PublishDate", "PublishDateTime")), i, p) for i, p in enumerate(posts)
        ]
        dated = [d for d in dated if d[0] is not None]
        if dated:
            post = max(dated, key=lambda d: (d[0].astimezone(timezone.utc).timestamp(), d[1]))[2]
        else:
            post = posts[-1]
    sender = text(get_ci(post, "PublisherName"))
    staff = _flag(get_ci(post, "PublisherIsEmployee"))
    if sender is None and staff is None:
        return None
    return {"sender": sender, "sender_is_staff": staff}


def summarize_messenger(
    raw_threads: Any,
    raw_badges: Any,
    child_id: int | None = None,
    known_child_ids: list[int] | tuple[int, ...] = (),
    senders: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Condense thread list and badge counts for one child. Never raises.

    Returns ``unread`` (sum of the badge counts of this child's threads, else
    number of threads with ``hasUnreadMessage``, else 0), ``unread_source``
    (``badge``/``threads``/``none``), ``latest`` (newest thread: ``message``
    cut to 255, ``full_text``, ``date``, ``sender``, ``sender_is_staff``,
    ``unread``; ``None`` without data) and ``threads`` (newest 10).
    ``senders`` (0.49.0, from the optional thread history) maps a thread key
    to ``{"sender", "sender_is_staff"}``; it fills ``latest`` only when the
    key matches the newest message.
    """
    entries, threads, ordered = _ordered_for_child(raw_threads, child_id, known_child_ids)

    chat_ids = {t["chat_id"] for t in threads if t["chat_id"]} if entries is not None else None
    badge = _badge_sum(raw_badges, chat_ids)
    if badge is not None:
        unread, source = badge, "badge"
    elif threads:
        unread, source = sum(1 for t in threads if t["unread"] is True), "threads"
    else:
        unread, source = 0, "none"

    latest = None
    first = next((t for t in ordered if t["text"] is not None), None)
    if first is not None:
        public = _public(first)
        latest = {
            "message": _shorten(first["text"], MAX_STATE_LENGTH),
            "full_text": first["text"][:MAX_FULL_TEXT_LENGTH],
            "date": public["date"],
            "sender": first["sender"],
            "sender_is_staff": first["sender_is_staff"],
            "unread": first["unread"],
        }
        detail = (senders or {}).get(_thread_key(first)) if first["chat_id"] else None
        if isinstance(detail, dict):
            if detail.get("sender") is not None:
                latest["sender"] = detail["sender"]
            if detail.get("sender_is_staff") is not None:
                latest["sender_is_staff"] = detail["sender_is_staff"]
    return {
        "unread": unread,
        "unread_source": source,
        "latest": latest,
        "threads": [_public(t) for t in ordered[:MAX_THREADS]],
    }


def describe_structure(raw: Any) -> dict[str, Any]:
    """Structure-only description for the DEBUG log (type, length, key names)."""
    info: dict[str, Any] = {"type": type(raw).__name__}
    entries = _as_list(raw)
    if entries is not None:
        info["type"] = "list"
        info["length"] = len(entries)
        first = next((e for e in entries if isinstance(e, dict)), None)
        info["first_keys"] = sorted(str(k) for k in first) if first else []
    elif isinstance(raw, dict):
        info["keys"] = sorted(str(k) for k in raw)
        for key, value in raw.items():
            if isinstance(value, list):
                inner = next((e for e in value if isinstance(e, dict)), None)
                info.setdefault("lists", {})[str(key)] = {
                    "length": len(value),
                    "first_keys": sorted(str(k) for k in inner) if inner else [],
                }
    return info
