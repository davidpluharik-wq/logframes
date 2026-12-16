"""Read log files and parse every line into events and parse issues."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Sequence, Tuple

from logframes.errors import InputError
from logframes.model import Event, ParseIssue
from logframes.parsers import parse_line


def _read_path(path_text: str) -> str:
    if path_text == "-":
        try:
            return sys.stdin.read()
        except OSError as exc:
            raise InputError("cannot read standard input: {}".format(exc.strerror or exc)) from exc
    path = Path(path_text)
    if not path.exists():
        raise InputError("cannot read {}: no such file".format(path))
    if path.is_dir():
        raise InputError("cannot read {}: is a directory".format(path))
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise InputError("cannot read {}: {}".format(path, exc.strerror or exc)) from exc
    except UnicodeDecodeError as exc:
        raise InputError("{}: not valid UTF-8 text".format(path)) from exc


def load_files(paths: Sequence[str], fmt: str = "auto") -> Tuple[List[Event], List[ParseIssue]]:
    """Parse every line of every input path.

    ``source`` labels keep the path as given (or ``-`` for standard input) so
    parse issues and output refer to exactly what the caller passed.
    """

    events: List[Event] = []
    issues: List[ParseIssue] = []
    for path_text in paths:
        text = _read_path(path_text)
        for number, line in enumerate(text.splitlines(), 1):
            result = parse_line(line, path_text, number, fmt)
            if result is None:
                continue
            if isinstance(result, Event):
                events.append(result)
            else:
                issues.append(result)
    issues.sort(key=lambda issue: (issue.source, issue.line, issue.code, issue.message))
    return events, issues
