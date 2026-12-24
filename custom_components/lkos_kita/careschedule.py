"""Pure helpers for the Betreuungsplan sensor (0.48.0).

Source: ``GET /users/{childId}/schedule`` -> ``Schedule`` (APK analysis,
``VolleyFeedHandles.getSchedule``, docs/recon/lkos-kita-pickup-recon.md;
static - NOT live-confirmed). The weekly plan lives in
``RecurringAttendance`` (``FromDate``, ``Weeks[]``), each week has
``SortOrder`` and ``Days[]`` (``ScheduleDays``: ``DayOfWeek`` string,
``Arrives``, ``Departs``; plus ``ProxyId``/``Alternate``/``Comment``, which
are personal and never read here).

Assumptions (unconfirmed): ``DayOfWeek`` is an English or German weekday
name (the app formats it with ``EEEE``, locale dependent); with several
weeks the plan rotates weekly from the Monday of ``FromDate`` in
``SortOrder`` order. Field names are read case-insensitively.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from .common import get_ci, local_today, parse_dt

_DAYS = (
    ("monday", "montag", "Montag"),
    ("tuesday", "dienstag", "Dienstag"),
    ("wednesday", "mittwoch", "Mittwoch"),
    ("thursday", "donnerstag", "Donnerstag"),
    ("friday", "freitag", "Freitag"),
    ("saturday", "samstag", "Samstag"),
    ("sunday", "sonntag", "Sonntag"),
)
_WEEKDAY_INDEX = {name: idx for idx, names in enumerate(_DAYS) for name in names[:2]}
NONE = "keine"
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


def _weekday(value: Any) -> int | None:
    if not isinstance(value, str):
        return None
    return _WEEKDAY_INDEX.get(value.strip().lower())


def _weeks(raw: dict[str, Any]) -> list[dict[str, Any]]:
    recurring = get_ci(raw, "RecurringAttendance")
    source = recurring if isinstance(recurring, dict) else raw
    weeks = get_ci(source, "Weeks")
    if not isinstance(weeks, list):
        return []
    weeks = [w for w in weeks if isinstance(w, dict)]

    def _order(week: dict[str, Any]) -> float:
        value = get_ci(week, "SortOrder")
        return value if isinstance(value, (int, float)) and not isinstance(value, bool) else 0

    return sorted(weeks, key=_order)


def _current_week(raw: dict[str, Any], weeks: list[dict[str, Any]], today: date) -> dict[str, Any]:
    if len(weeks) == 1:
        return weeks[0]
    recurring = get_ci(raw, "RecurringAttendance")
    start = parse_dt(get_ci(recurring, "FromDate")) if isinstance(recurring, dict) else None
    if start is None:
        return weeks[0]
    monday = start.date() - timedelta(days=start.date().weekday())
    elapsed = (today - monday).days // 7
    return weeks[elapsed % len(weeks)] if elapsed >= 0 else weeks[0]


def _today_text(entry: dict[str, Any] | None) -> str:
    if entry is None:
        return NONE
    start, end = entry["beginn"], entry["ende"]
    if start and end:
        return f"{start}-{end}"
    if start:
        return f"ab {start}"
    if end:
        return f"bis {end}"
    return entry["wochentag"]


def summarize_care_schedule(raw: Any, today: date | None = None) -> dict[str, Any] | None:
    """Condense the schedule for the sensor.

    ``None`` when ``raw`` is not a dict (failed fetch -> unknown). Otherwise
    ``today`` (``"HH:MM-HH:MM"``, ``"ab HH:MM"``/``"bis HH:MM"`` with only
    one time, the German weekday when the plan lists the day without times,
    ``"keine"`` without an entry) and ``week`` (list of ``wochentag``/
    ``beginn``/``ende``, Monday first). ``rotation_weeks`` only with more
    than one week.
    """
    if not isinstance(raw, dict):
        return None
    today = today or local_today()
    weeks = _weeks(raw)
    if not weeks:
        return {"today": NONE, "week": []}
    week = _current_week(raw, weeks, today)
    days = get_ci(week, "Days")
    entries: dict[int, dict[str, Any]] = {}
    for day in days if isinstance(days, list) else []:
        idx = _weekday(get_ci(day, "DayOfWeek"))
        if idx is None or idx in entries:
            continue
        entries[idx] = {
            "wochentag": _DAYS[idx][2],
            "beginn": _hhmm(get_ci(day, "Arrives")),
            "ende": _hhmm(get_ci(day, "Departs")),
        }
    summary: dict[str, Any] = {
        "today": _today_text(entries.get(today.weekday())),
        "week": [entries[idx] for idx in sorted(entries)],
    }
    if len(weeks) > 1:
        summary["rotation_weeks"] = len(weeks)
    return summary


def describe_care_schedule_structure(raw: Any) -> dict[str, Any]:
    """Structure-only description for the DEBUG log (key names and counts, never values)."""
    info: dict[str, Any] = {"type": type(raw).__name__}
    if not isinstance(raw, dict):
        if isinstance(raw, list):
            info["length"] = len(raw)
        return info
    info["keys"] = sorted(str(k) for k in raw)
    recurring = get_ci(raw, "RecurringAttendance")
    if isinstance(recurring, dict):
        info["recurring_keys"] = sorted(str(k) for k in recurring)
    weeks = _weeks(raw)
    info["weeks"] = len(weeks)
    days = [
        d
        for w in weeks
        for d in (get_ci(w, "Days") if isinstance(get_ci(w, "Days"), list) else [])
        if isinstance(d, dict)
    ]
    info["days"] = len(days)
    if weeks:
        info["week_keys"] = sorted(str(k) for k in weeks[0])
    if days:
        info["day_keys"] = sorted(str(k) for k in days[0])
    return info
