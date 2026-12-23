"""Small pure helpers shared by the optional read-only summary modules."""
from __future__ import annotations

import re
from datetime import date, datetime, time as dt_time
from html.parser import HTMLParser
from typing import Any

from homeassistant.util import dt as dt_util


def parse_dt(value: Any) -> datetime | None:
    """Parse an API date/datetime into a timezone-aware datetime, or None.

    The API sends naive local wall-clock strings (``2026-12-10T08:00:00``);
    like calendar.py's ``_parse_dt`` they are localized to HA's configured
    time zone (attached, not shifted). Never raises.
    """
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
    return parsed


def get_ci(mapping: Any, *names: str, default: Any = None) -> Any:
    """Case-insensitive dict lookup with aliases (live API: PascalCase).

    Returns the value of the first name in ``names`` that is present with a
    non-``None`` value; an exact key match wins over a case variant. Non-dict
    input, missing keys and ``None`` values yield ``default`` (never raises).
    """
    if not isinstance(mapping, dict):
        return default
    lowered: dict[str, Any] | None = None
    for name in names:
        value = mapping.get(name)
        if value is not None:
            return value
        if lowered is None:
            lowered = {}
            for key, val in mapping.items():
                if isinstance(key, str) and val is not None:
                    lowered.setdefault(key.lower(), val)
        value = lowered.get(name.lower())
        if value is not None:
            return value
    return default


def text(value: Any) -> str | None:
    """Scalar -> stripped str; None/bool/containers/empty -> None."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (str, int, float)):
        out = str(value).strip()
        return out or None
    return None


def local_today() -> date:
    """Today's date in Home Assistant's configured time zone."""
    return dt_util.now().date()


_BLOCK_TAGS = frozenset(
    {"p", "div", "br", "li", "ul", "ol", "tr", "table", "section", "article",
     "blockquote", "h1", "h2", "h3", "h4", "h5", "h6"}
)
_SKIP_TAGS = frozenset({"script", "style"})


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in _SKIP_TAGS:
            self._skip += 1
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n- " if tag == "li" else "\n")

    def handle_startendtag(self, tag: str, attrs: Any) -> None:
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
        elif tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(value: Any) -> str:
    """HTML -> readable plain text; ``""`` for anything unusable (fail-open).

    Block tags and ``<br>`` become line breaks, other tags are dropped, entities
    decoded, runs of whitespace collapsed and empty lines removed. Standard
    library only, never raises.
    """
    if not isinstance(value, str) or not value:
        return ""
    try:
        parser = _TextExtractor()
        parser.feed(value)
        parser.close()
        raw = "".join(parser.parts)
    except Exception:  # noqa: BLE001 - fail-open on malformed markup
        raw = re.sub(r"<[^>]*>", " ", value)
    lines = (re.sub(r"[ \t\r\f\v\u00a0]+", " ", line).strip() for line in raw.split("\n"))
    return "\n".join(line for line in lines if line and line != "-")


def format_hhmm(value: Any) -> str | None:
    """``datetime.time`` -> ``"HH:MM"`` (strings pass through, empty -> None)."""
    if isinstance(value, dt_time):
        return value.strftime("%H:%M")
    if isinstance(value, str):
        return value or None
    return None
