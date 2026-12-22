"""Pure helpers for the Öffnungszeiten sensor.

Source: ``GET /institutions/{institutionId}/openinghours`` (APK analysis,
static - NOT live-confirmed): a single object ``InstitutionOpeningHours``
with ``MondayOpen``/``MondayClose`` ... ``SundayOpen``/``SundayClose`` as
time strings. Only the wall-clock ``HH:MM`` part is used (no time zone
involved). A day without a valid open+close pair counts as closed.
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Any

from .common import get_ci, local_today

_DAYS = (
    ("Monday", "Montag"),
    ("Tuesday", "Dienstag"),
    ("Wednesday", "Mittwoch"),
    ("Thursday", "Donnerstag"),
    ("Friday", "Freitag"),
    ("Saturday", "Samstag"),
    ("Sunday", "Sonntag"),
)
CLOSED = "geschlossen"
_TIME_RE = re.compile(r"(\d{1,2}):(\d{2})")


def _hhmm(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    match = _TIME_RE.search(value)
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        return None
    return f"{hour:02d}:{minute:02d}"


def _day_text(raw: dict[str, Any], english: str) -> str:
    opens = _hhmm(get_ci(raw, f"{english}Open"))
    closes = _hhmm(get_ci(raw, f"{english}Close"))
    if opens is None or closes is None or opens == closes:
        return CLOSED
    return f"{opens}-{closes}"


def summarize_opening_hours(raw: Any, today: date | None = None) -> dict[str, Any] | None:
    """Condense the opening hours for the sensor.

    Returns ``None`` when ``raw`` is not a non-empty dict (failed fetch or
    unexpected shape -> sensor state unknown). Otherwise ``today`` (e.g.
    ``"07:00-16:00"`` or ``"geschlossen"``) and ``week`` (German weekday ->
    same text).
    """
    if not isinstance(raw, dict) or not raw:
        return None
    today = today or local_today()
    week = {german: _day_text(raw, english) for english, german in _DAYS}
    return {"today": week[_DAYS[today.weekday()][1]], "week": week}


def _window(raw: dict[str, Any], english: str) -> tuple[time, time] | None:
    """Return (open, close) wall-clock times of one day, or None if closed."""
    opens = _hhmm(get_ci(raw, f"{english}Open"))
    closes = _hhmm(get_ci(raw, f"{english}Close"))
    if opens is None or closes is None or opens >= closes:
        return None
    return time.fromisoformat(opens), time.fromisoformat(closes)


def compute_open_now(raw: Any, now: datetime) -> dict[str, Any] | None:
    """Is the institution open at ``now`` (timezone-aware, HA time zone)?

    Returns ``None`` (-> unknown) when ``raw`` is not a dict or no weekday
    has a valid open<close pair (data missing/unusable). Otherwise
    ``is_open`` (open inclusive, close exclusive) plus ``next_open`` /
    ``next_close`` (aware datetimes in ``now``'s zone, or ``None``): the next
    opening strictly in the future and the close of the current/next open
    window. Holidays/closure days are NOT considered (no unambiguous source).
    """
    if not isinstance(raw, dict) or not raw or not isinstance(now, datetime):
        return None
    windows = [_window(raw, english) for english, _ in _DAYS]
    if not any(windows):
        return None
    tz = now.tzinfo

    def _at(day: date, t: time) -> datetime:
        return datetime.combine(day, t, tzinfo=tz)

    is_open = False
    next_open: datetime | None = None
    next_close: datetime | None = None
    for offset in range(8):
        day = now.date() + timedelta(days=offset)
        win = windows[day.weekday()]
        if win is None:
            continue
        start, end = _at(day, win[0]), _at(day, win[1])
        if offset == 0 and start <= now < end:
            is_open = True
            next_close = end
            continue
        if start > now:
            if next_open is None:
                next_open = start
            if not is_open and next_close is None:
                next_close = end
            if next_open is not None and next_close is not None:
                break
    return {"is_open": is_open, "next_open": next_open, "next_close": next_close}
