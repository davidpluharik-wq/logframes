#!/usr/bin/env python3
"""Generate the deterministic logframes example log files.

Usage:
    python tools/make_demo.py           # write examples/
    python tools/make_demo.py --check   # verify examples/ without writing
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "examples"


def _epoch_micros(text: str) -> str:
    parsed = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return str(int(parsed.timestamp()) * 1000000)


def access(clock: str, method: str, target: str, status: int, size: int) -> str:
    return '10.0.0.5 - - [15/Jan/2026:{} +0000] "{} {} HTTP/1.1" {} {} "-" "curl/8.0"'.format(
        clock, method, target, status, size
    )


def nginx_error(clock: str, level: str, message: str) -> str:
    return "2026/01/15 {} [{}] 1234#0: *7 {}".format(clock, level, message)


def json_line(obj: Dict[str, Any]) -> str:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=True)


def app_event(clock: str, level: str, service: str, message: str) -> str:
    return json_line(
        {
            "ts": "2026-01-15T{}Z".format(clock),
            "level": level,
            "service": service,
            "message": message,
        }
    )


def journal_event(
    clock: str,
    priority: int,
    unit: str,
    message: Any,
) -> str:
    return json_line(
        {
            "__REALTIME_TIMESTAMP": _epoch_micros("2026-01-15T{}Z".format(clock)),
            "PRIORITY": str(priority),
            "_SYSTEMD_UNIT": unit,
            "MESSAGE": message,
        }
    )


ACCESS_LOG = (
    "\n".join(
        [
            '10.0.0.5 - - [15/Jan/2026:10:00:05 +0000] "GET /health HTTP/1.1" 200 2 "-" "curl/8.0"',
            '10.0.0.5 - - [15/Jan/2026:10:00:25 +0000] "GET /api/orders/1041 HTTP/1.1" 200 418 "-" "curl/8.0"',
            access("10:00:40", "GET", "/api/orders/1042", 502, 157),
            access("10:01:02", "GET", "/api/orders/1043", 502, 157),
            access("10:01:18", "GET", "/api/orders/1044", 502, 157),
            access("10:01:41", "GET", "/api/orders/1045", 502, 157),
            access("10:02:05", "GET", "/api/orders/1046", 502, 157),
            access("10:02:22", "GET", "/api/orders/1047", 502, 157),
            access("10:02:44", "GET", "/api/orders/1048", 502, 157),
            access("10:02:50", "GET", "/missing-page", 404, 12),
            access("10:03:10", "GET", "/health", 200, 2),
            access("10:04:30", "GET", "/health", 200, 2),
            access("10:05:10", "GET", "/health", 200, 2),
            access("10:05:30", "GET", "/api/orders/1049", 200, 418),
            access("10:06:30", "GET", "/health", 200, 2),
            access("10:12:00", "POST", "/api/orders", 201, 64),
            access("10:20:05", "GET", "/api/orders/2051", 503, 109),
            access("10:20:15", "GET", "/api/orders/2052", 503, 109),
            access("10:20:35", "GET", "/api/orders/2053", 503, 109),
        ]
    )
    + "\n"
)

APP_JSONL = (
    "\n".join(
        [
            app_event("10:00:10", "info", "api", "request started id=8821"),
            app_event("10:01:05", "error", "api", "database timeout after 3000ms"),
            app_event("10:01:25", "error", "api", "database timeout after 3000ms"),
            app_event("10:01:45", "warning", "api", "retrying order 1044 attempt 1"),
            app_event(
                "10:02:10", "error", "worker", "job 77 failed: database timeout after 3000ms"
            ),
            app_event(
                "10:02:30", "error", "worker", "job 78 failed: database timeout after 3000ms"
            ),
            app_event("10:03:20", "info", "api", "request completed in 42ms"),
            app_event("10:05:00", "info", "worker", "queue drained"),
            app_event("10:12:05", "info", "api", "request completed in 42ms"),
            app_event("10:20:08", "warning", "api", "retrying order 2051 attempt 1"),
            app_event("10:20:18", "error", "api", "upstream connect failed after 250ms"),
            app_event("10:20:40", "error", "api", "upstream connect failed after 250ms"),
        ]
    )
    + "\n"
)

JOURNAL_JSONL = (
    "\n".join(
        [
            journal_event(
                "10:00:02",
                6,
                "sshd.service",
                "Accepted publickey for deploy from 10.0.0.5 port 51234 ssh2",
            ),
            journal_event(
                "10:01:10",
                3,
                "postgresql.service",
                "FATAL:  remaining connection slots are reserved for non-replication superuser connections",
            ),
            journal_event(
                "10:01:50",
                3,
                "postgresql.service",
                "FATAL:  remaining connection slots are reserved for non-replication superuser connections",
            ),
            journal_event(
                "10:02:15",
                3,
                "nginx.service",
                list(b"connect() failed (111: Connection refused) while connecting to upstream"),
            ),
            journal_event(
                "10:02:35",
                4,
                "nginx.service",
                "upstream server temporarily disabled while connecting to upstream",
            ),
            journal_event(
                "10:02:50",
                3,
                "nginx.service",
                "connect() failed (111: Connection refused) while connecting to upstream",
            ),
            journal_event(
                "10:04:15",
                6,
                "cron.service",
                "pam_unix(cron:session): session opened for user root",
            ),
            journal_event(
                "10:05:20",
                6,
                "cron.service",
                "pam_unix(cron:session): session closed for user root",
            ),
            journal_event(
                "10:07:10", 6, "systemd.service", "Started Daily apt download activities."
            ),
            journal_event(
                "10:20:20",
                3,
                "nginx.service",
                "upstream timed out (110: Connection timed out) while reading response header",
            ),
        ]
    )
    + "\n"
)

CLEAN_JSONL = (
    "\n".join(
        [
            app_event("10:10:00", "info", "api", "server started on port 8080"),
            app_event("10:10:30", "info", "api", "request completed in 12ms"),
            app_event("10:11:00", "info", "worker", "queue drained"),
            app_event("10:11:30", "info", "api", "shutdown requested"),
        ]
    )
    + "\n"
)

BROKEN_LOG = "\n".join(
    [
        app_event("10:06:00", "info", "api", "healthy"),
        "{broken json",
        "this line is not a supported log entry",
        "",
    ]
)

FILES: Dict[str, str] = {
    "access.log": ACCESS_LOG,
    "app.jsonl": APP_JSONL,
    "journal.jsonl": JOURNAL_JSONL,
    "clean.jsonl": CLEAN_JSONL,
    "broken.log": BROKEN_LOG,
}


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate the logframes example fixtures.")
    parser.add_argument("--check", action="store_true", help="verify files without writing")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="output directory")
    args = parser.parse_args(argv)
    out = Path(args.out)
    stale = []
    for name, content in FILES.items():
        path = out / name
        data = content.encode("utf-8")
        if args.check:
            if not path.is_file() or path.read_bytes() != data:
                stale.append(name)
        else:
            out.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    if args.check:
        if stale:
            print("examples/ is out of date: {}".format(", ".join(sorted(stale))))
            return 1
        print("examples/ is up to date ({} files)".format(len(FILES)))
        return 0
    print("wrote {} files to {}".format(len(FILES), out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
