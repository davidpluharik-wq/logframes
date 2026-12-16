"""Timestamp parsing, formatting, window bucketing and median helpers."""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone
from typing import List, Sequence

_EPOCH_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")
_ISO_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})"
    r"(?:\.(\d{1,9}))?(?:(Z|z)|([+-])(\d{2}):?(\d{2}))?$"
)

MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}

MIN_EPOCH = -62135596800.0
MAX_EPOCH = 253402300799.0


def _check_range(value: float, raw: str) -> float:
    if not math.isfinite(value) or value < MIN_EPOCH or value > MAX_EPOCH:
        raise ValueError("timestamp out of range: {!r}".format(raw))
    return value


def parse_timestamp(text: str) -> float:
    """Parse an ISO 8601 timestamp or Unix epoch seconds into epoch seconds.

    Naive ISO timestamps are interpreted as UTC. A trailing ``Z`` and compact
    ``+HHMM`` offsets are accepted for compatibility with common log formats.
    """

    if not isinstance(text, str):
        raise ValueError("timestamp must be text")
    raw = text.strip()
    if not raw:
        raise ValueError("empty timestamp")
    if _EPOCH_RE.match(raw):
        try:
            value = float(raw)
        except ValueError as exc:
            raise ValueError("invalid epoch timestamp: {!r}".format(raw)) from exc
        return _check_range(value, raw)
    match = _ISO_RE.match(raw)
    if match is None:
        raise ValueError("invalid timestamp: {!r}".format(raw))
    year, month, day, hour, minute, second, fraction, zulu, sign, off_h, off_m = match.groups()
    microsecond = 0
    if fraction:
        microsecond = int((fraction + "000000")[:6])
    tz = timezone.utc
    if sign is not None:
        offset_hours = int(off_h)
        offset_minutes = int(off_m)
        if offset_hours > 23 or offset_minutes > 59:
            raise ValueError("invalid timestamp: {!r}".format(raw))
        delta = timedelta(hours=offset_hours, minutes=offset_minutes)
        if sign == "-":
            delta = -delta
        tz = timezone(delta)
    try:
        parsed = datetime(
            int(year),
            int(month),
            int(day),
            int(hour),
            int(minute),
            int(second),
            microsecond,
            tzinfo=tz,
        )
    except ValueError as exc:
        raise ValueError("invalid timestamp: {!r}".format(raw)) from exc
    return _check_range(parsed.timestamp(), raw)


def parse_nginx_time(text: str) -> float:
    """Parse an nginx ``$time_local`` value such as ``15/Jan/2026:10:00:01 +0000``."""

    match = re.match(
        r"^(\d{2})/([A-Za-z]{3})/(\d{4}):(\d{2}):(\d{2}):(\d{2}) ([+-])(\d{2})(\d{2})$",
        text.strip(),
    )
    if match is None:
        raise ValueError("invalid nginx timestamp: {!r}".format(text))
    day, mon, year, hour, minute, second, sign, off_h, off_m = match.groups()
    month = MONTHS.get(mon.lower())
    if month is None:
        raise ValueError("invalid nginx timestamp: {!r}".format(text))
    offset_hours = int(off_h)
    offset_minutes = int(off_m)
    if offset_hours > 23 or offset_minutes > 59:
        raise ValueError("invalid nginx timestamp: {!r}".format(text))
    delta = timedelta(hours=offset_hours, minutes=offset_minutes)
    if sign == "-":
        delta = -delta
    try:
        parsed = datetime(
            int(year), month, int(day), int(hour), int(minute), int(second), tzinfo=timezone(delta)
        )
    except ValueError as exc:
        raise ValueError("invalid nginx timestamp: {!r}".format(text)) from exc
    return _check_range(parsed.timestamp(), text)


def format_timestamp(epoch: float) -> str:
    """Format epoch seconds as a UTC ISO 8601 timestamp."""

    parsed = datetime.fromtimestamp(float(epoch), timezone.utc)
    if parsed.microsecond:
        text = parsed.strftime("%Y-%m-%dT%H:%M:%S.%f").rstrip("0").rstrip(".")
        return text + "Z"
    return parsed.strftime("%Y-%m-%dT%H:%M:%SZ")


def floor_window(epoch: float, window: int) -> int:
    """Return the start of the fixed window containing ``epoch``."""

    return int(math.floor(float(epoch) / window)) * window


def median(values: Sequence[float]) -> float:
    """Return the median of ``values`` (0.0 for an empty sequence)."""

    if not values:
        return 0.0
    ordered: List[float] = sorted(float(value) for value in values)
    count = len(ordered)
    middle = count // 2
    if count % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0
