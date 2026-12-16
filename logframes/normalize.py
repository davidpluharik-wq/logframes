"""Deterministic message-to-signature normalization."""

from __future__ import annotations

import re

UUID_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
IPV4_RE = re.compile(
    r"\b(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
    r"(?:\.(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)){3}\b"
)
SINGLE_QUOTED_RE = re.compile(r"'[^']*'")
DOUBLE_QUOTED_RE = re.compile(r'"[^"]*"')
HEX_WITH_LETTER_RE = re.compile(r"\b(?=[0-9a-f]*[a-f])[0-9a-f]{8,}\b")
PREFIXED_HEX_RE = re.compile(r"\b0x[0-9a-f]+\b")
NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
SPACE_RE = re.compile(r"\s+")


def message_signature(message: str, limit: int = 80) -> str:
    """Collapse a log message into a stable template.

    Variable parts (UUIDs, IPv4 addresses, quoted strings, hex ids and numbers)
    are replaced by placeholders in a fixed order so repeated messages group
    the same way on every run.
    """

    text = SPACE_RE.sub(" ", message).strip().lower()
    text = UUID_RE.sub("<uuid>", text)
    text = IPV4_RE.sub("<ip>", text)
    text = SINGLE_QUOTED_RE.sub("<str>", text)
    text = DOUBLE_QUOTED_RE.sub("<str>", text)
    text = PREFIXED_HEX_RE.sub("<hex>", text)
    text = HEX_WITH_LETTER_RE.sub("<hex>", text)
    text = NUMBER_RE.sub("<n>", text)
    if not text:
        return "(empty)"
    if len(text) > limit:
        return text[: max(1, limit - 3)] + "..."
    return text
