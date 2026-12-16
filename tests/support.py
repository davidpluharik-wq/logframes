"""Shared helpers for logframes tests: CLI runners and temporary inputs."""

from __future__ import annotations

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Tuple

ROOT = Path(__file__).resolve().parent.parent


def run_tool(*args: str, timeout: float = 25.0) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def run_cli(*args: str) -> subprocess.CompletedProcess:
    return run_tool("-m", "logframes", *args)


def run_cli_input(stdin_text: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "logframes", *args],
        cwd=str(ROOT),
        input=stdin_text,
        capture_output=True,
        text=True,
        timeout=25.0,
        check=False,
    )


def invoke_cli(*args: str) -> Tuple[int, str, str]:
    from logframes.cli import main

    stdout = io.StringIO()
    stderr = io.StringIO()
    try:
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(list(args))
    except SystemExit as exc:
        code = int(exc.code or 0)
    return code, stdout.getvalue(), stderr.getvalue()


class TempDirTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory(prefix="logframes-test-")
        self.addCleanup(self._temp.cleanup)
        self.tmp = Path(self._temp.name)

    def write(self, name: str, content: str) -> Path:
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def write_bytes(self, name: str, content: bytes) -> Path:
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path


def access_line(
    clock: str,
    target: str = "/health",
    status: int = 200,
    method: str = "GET",
    size: int = 2,
    day: str = "15/Jan/2026",
    zone: str = "+0000",
) -> str:
    return '10.0.0.5 - - [{}:{} {}] "{} {} HTTP/1.1" {} {} "-" "curl/8.0"'.format(
        day, clock, zone, method, target, status, size
    )


def json_line(clock: str, level: str = "error", service: str = "api", message: str = "boom") -> str:
    import json

    return json.dumps(
        {
            "ts": "2026-01-15T{}Z".format(clock),
            "level": level,
            "service": service,
            "message": message,
        },
        separators=(",", ":"),
    )


def journal_line(
    clock: str,
    priority: int = 3,
    unit: str = "api.service",
    message: str = "failure",
) -> str:
    import json
    from datetime import datetime, timezone

    parsed = datetime.strptime("2026-01-15T{}Z".format(clock), "%Y-%m-%dT%H:%M:%SZ")
    micros = str(int(parsed.replace(tzinfo=timezone.utc).timestamp()) * 1000000)
    return json.dumps(
        {
            "__REALTIME_TIMESTAMP": micros,
            "PRIORITY": str(priority),
            "_SYSTEMD_UNIT": unit,
            "MESSAGE": message,
        },
        separators=(",", ":"),
    )
