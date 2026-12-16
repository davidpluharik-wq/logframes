"""Line parsers for journald JSON, nginx access/error logs and JSON lines."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple, Union

from logframes.model import Event, ParseIssue
from logframes.normalize import message_signature
from logframes.timeutil import parse_nginx_time, parse_timestamp

FORMATS = ("auto", "journald", "nginx-access", "nginx-error", "json")

JOURNALD_MARKERS = ("__REALTIME_TIMESTAMP", "_SYSTEMD_UNIT", "SYSLOG_IDENTIFIER", "_TRANSPORT")

NGINX_TIME_RE = re.compile(r"^\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2} \[[a-z]+\] [0-9]+#[0-9]+: ")
NGINX_ACCESS_RE = re.compile(
    r"^(?P<remote>\S+) (?P<ident>\S+) (?P<user>\S+) \[(?P<time>[^\]]+)\] "
    r'"(?P<request>(?:\\.|[^"])*)" (?P<status>\d{3}) (?P<bytes>\d+|-)'
    r'(?: "(?P<referer>(?:\\.|[^"])*)" "(?P<agent>(?:\\.|[^"])*)")?$'
)
NGINX_ERROR_RE = re.compile(
    r"^(?P<time>\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}) "
    r"\[(?P<level>[a-z]+)\] [0-9]+#[0-9]+: (?P<message>.*)$"
)

JOURNAL_ERROR = {"0", "1", "2", "3"}
JOURNAL_WARNING = {"4"}

NGINX_ERROR_LEVELS = {
    "emerg": "error",
    "alert": "error",
    "crit": "error",
    "error": "error",
    "warn": "warning",
    "notice": "info",
    "info": "info",
    "debug": "info",
}

JSON_LEVELS = {
    "emerg": "error",
    "emergency": "error",
    "alert": "error",
    "crit": "error",
    "critical": "error",
    "fatal": "error",
    "error": "error",
    "err": "error",
    "warn": "warning",
    "warning": "warning",
    "notice": "info",
    "info": "info",
    "debug": "info",
    "trace": "info",
}

Result = Union[Event, ParseIssue, None]


def _issue(source: str, line: int, code: str, message: str) -> ParseIssue:
    return ParseIssue(source=source, line=line, code=code, message=message)


def _short(text: str, limit: int = 60) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _event(
    source: str,
    line: int,
    ts: float,
    level: str,
    service: str,
    message: str,
) -> Event:
    return Event(
        ts=ts,
        level=level,
        service=service,
        message=message,
        signature=message_signature(message),
        source=source,
        line=line,
    )


def _load_object(text: str, source: str, line: int) -> Tuple[Optional[Dict[str, Any]], Result]:
    try:
        parsed = json.loads(text)
    except ValueError as exc:
        return None, _issue(
            source, line, "invalid-json", "invalid JSON: {}".format(_short(str(exc), 50))
        )
    if not isinstance(parsed, dict):
        return None, _issue(source, line, "invalid-field", "expected a JSON object")
    return parsed, None


def _is_journald_object(obj: Dict[str, Any]) -> bool:
    if "__REALTIME_TIMESTAMP" in obj:
        return True
    if "PRIORITY" in obj and "MESSAGE" in obj:
        return True
    return any(marker in obj for marker in JOURNALD_MARKERS)


def _parse_journald_object(obj: Dict[str, Any], source: str, line: int) -> Result:
    if "__REALTIME_TIMESTAMP" not in obj or obj.get("__REALTIME_TIMESTAMP") is None:
        return _issue(source, line, "missing-field", "missing __REALTIME_TIMESTAMP")
    raw_ts = obj.get("__REALTIME_TIMESTAMP")
    if isinstance(raw_ts, bool) or not isinstance(raw_ts, (str, int)):
        return _issue(source, line, "invalid-timestamp", "__REALTIME_TIMESTAMP is not an integer")
    raw_ts_text = str(raw_ts).strip()
    if not re.match(r"^-?\d+$", raw_ts_text):
        return _issue(source, line, "invalid-timestamp", "__REALTIME_TIMESTAMP is not an integer")
    microseconds = int(raw_ts_text)
    try:
        ts = parse_timestamp("{:.6f}".format(microseconds / 1000000.0))
    except ValueError:
        return _issue(source, line, "invalid-timestamp", "__REALTIME_TIMESTAMP out of range")
    if "MESSAGE" not in obj or obj.get("MESSAGE") is None:
        return _issue(source, line, "missing-field", "missing MESSAGE")
    raw_message = obj.get("MESSAGE")
    if isinstance(raw_message, str):
        message = raw_message
    elif isinstance(raw_message, list):
        if not all(
            isinstance(byte, int) and not isinstance(byte, bool) and 0 <= byte <= 255
            for byte in raw_message
        ):
            return _issue(
                source, line, "invalid-field", "MESSAGE byte array contains a non-byte value"
            )
        message = bytes(raw_message).decode("utf-8", errors="replace")
    else:
        return _issue(source, line, "invalid-field", "MESSAGE must be text or a byte array")
    raw_priority = obj.get("PRIORITY")
    if raw_priority is None:
        priority = 6
    else:
        if isinstance(raw_priority, bool):
            return _issue(source, line, "invalid-priority", "PRIORITY must be 0 through 7")
        priority_text = str(raw_priority).strip()
        if priority_text not in {"0", "1", "2", "3", "4", "5", "6", "7"}:
            return _issue(source, line, "invalid-priority", "PRIORITY must be 0 through 7")
        priority = int(priority_text)
    if str(priority) in JOURNAL_ERROR:
        level = "error"
    elif str(priority) in JOURNAL_WARNING:
        level = "warning"
    else:
        level = "info"
    service = "journald"
    for key in ("_SYSTEMD_UNIT", "SYSLOG_IDENTIFIER", "_COMM", "_TRANSPORT"):
        value = obj.get(key)
        if isinstance(value, str) and value.strip():
            service = value.strip()
            break
    return _event(source, line, ts, level, service, message)


def _parse_json_object(obj: Dict[str, Any], source: str, line: int) -> Result:
    raw_ts: Any = None
    ts_key: Optional[str] = None
    for key in ("ts", "time", "timestamp"):
        if key in obj and obj[key] is not None:
            raw_ts = obj[key]
            ts_key = key
            break
    if ts_key is None:
        return _issue(source, line, "missing-field", "missing timestamp (ts, time or timestamp)")
    if isinstance(raw_ts, bool) or not isinstance(raw_ts, (str, int, float)):
        return _issue(source, line, "invalid-timestamp", "{} is not a timestamp".format(ts_key))
    if isinstance(raw_ts, (int, float)):
        raw_ts_text = repr(raw_ts)
    else:
        raw_ts_text = raw_ts
    try:
        ts = parse_timestamp(raw_ts_text)
    except ValueError:
        return _issue(
            source,
            line,
            "invalid-timestamp",
            "invalid {} value: {}".format(ts_key, _short(str(raw_ts))),
        )
    raw_message: Any = None
    msg_key: Optional[str] = None
    for key in ("message", "msg", "text"):
        if key in obj and obj[key] is not None:
            raw_message = obj[key]
            msg_key = key
            break
    if msg_key is None:
        return _issue(source, line, "missing-field", "missing message (message, msg or text)")
    if not isinstance(raw_message, str):
        return _issue(source, line, "invalid-field", "{} must be a string".format(msg_key))
    level_key: Optional[str] = None
    level_text = "info"
    for key in ("level", "severity", "lvl"):
        if key in obj and obj[key] is not None:
            raw_level = obj[key]
            level_key = key
            break
    else:
        raw_level = None
    if level_key is not None:
        if not isinstance(raw_level, str):
            return _issue(source, line, "invalid-field", "{} must be a string".format(level_key))
        level_token = raw_level.strip().lower()
        if level_token not in JSON_LEVELS:
            return _issue(
                source,
                line,
                "invalid-field",
                "unknown {} value: {}".format(level_key, _short(raw_level)),
            )
        level_text = JSON_LEVELS[level_token]
    service = "unknown"
    for key in ("service", "app", "logger", "component", "subsystem"):
        if key in obj and obj[key] is not None:
            value = obj[key]
            if not isinstance(value, str):
                return _issue(source, line, "invalid-field", "{} must be a string".format(key))
            if value.strip():
                service = value.strip()
                break
    return _event(source, line, ts, level_text, service, raw_message)


def _parse_nginx_access(text: str, source: str, line: int) -> Result:
    match = NGINX_ACCESS_RE.match(text)
    if match is None:
        return _issue(
            source, line, "unrecognized-line", "line does not match a combined nginx access entry"
        )
    try:
        ts = parse_nginx_time(match.group("time"))
    except ValueError:
        return _issue(
            source,
            line,
            "invalid-timestamp",
            "invalid nginx timestamp: {}".format(_short(match.group("time"))),
        )
    status = int(match.group("status"))
    if status < 100 or status > 599:
        return _issue(source, line, "invalid-field", "HTTP status out of range: {}".format(status))
    if status >= 500:
        level = "error"
    elif status >= 400:
        level = "warning"
    else:
        level = "info"
    request = match.group("request").strip()
    if request in ("", "-"):
        message = "- -> {}".format(status)
    else:
        parts = request.split()
        if len(parts) >= 2:
            message = "{} {} -> {}".format(parts[0], parts[1], status)
        else:
            message = "{} -> {}".format(request, status)
    return _event(source, line, ts, level, "nginx", message)


def _parse_nginx_error(text: str, source: str, line: int) -> Result:
    match = NGINX_ERROR_RE.match(text)
    if match is None:
        return _issue(source, line, "unrecognized-line", "line does not match an nginx error entry")
    try:
        parsed = datetime.strptime(match.group("time"), "%Y/%m/%d %H:%M:%S")
    except ValueError:
        return _issue(
            source,
            line,
            "invalid-timestamp",
            "invalid nginx timestamp: {}".format(_short(match.group("time"))),
        )
    ts = parsed.replace(tzinfo=timezone.utc).timestamp()
    raw_level = match.group("level")
    level = NGINX_ERROR_LEVELS.get(raw_level)
    if level is None:
        return _issue(
            source, line, "invalid-field", "unknown nginx level: {}".format(_short(raw_level))
        )
    message = match.group("message").strip() or "(empty)"
    return _event(source, line, ts, level, "nginx", message)


def parse_line(text: str, source: str, line: int, fmt: str = "auto") -> Result:
    """Parse one log line. Blank lines return None; bad lines return ParseIssue."""

    stripped = text.strip()
    if not stripped:
        return None
    if fmt == "auto":
        if stripped.startswith("{"):
            obj, issue = _load_object(stripped, source, line)
            if issue is not None:
                return issue
            assert obj is not None
            if _is_journald_object(obj):
                return _parse_journald_object(obj, source, line)
            return _parse_json_object(obj, source, line)
        if NGINX_TIME_RE.match(stripped):
            return _parse_nginx_error(stripped, source, line)
        if NGINX_ACCESS_RE.match(stripped):
            return _parse_nginx_access(stripped, source, line)
        return _issue(
            source, line, "unrecognized-line", "line does not match any supported log format"
        )
    if fmt == "journald":
        obj, issue = _load_object(stripped, source, line)
        if issue is not None:
            return issue
        assert obj is not None
        return _parse_journald_object(obj, source, line)
    if fmt == "json":
        obj, issue = _load_object(stripped, source, line)
        if issue is not None:
            return issue
        assert obj is not None
        return _parse_json_object(obj, source, line)
    if fmt == "nginx-access":
        return _parse_nginx_access(stripped, source, line)
    if fmt == "nginx-error":
        return _parse_nginx_error(stripped, source, line)
    return _issue(source, line, "unrecognized-line", "unknown format: {}".format(fmt))
