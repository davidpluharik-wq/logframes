"""Error types for logframes."""

from __future__ import annotations


class LogFramesError(Exception):
    """Base error that maps to exit code 2."""

    exit_code = 2


class InputError(LogFramesError):
    """Unreadable input or invalid command-line option."""
