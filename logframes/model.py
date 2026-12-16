"""Data types shared by the log parsers, frame analysis and renderers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class Event:
    ts: float
    level: str
    service: str
    message: str
    signature: str
    source: str
    line: int


@dataclass(frozen=True)
class ParseIssue:
    source: str
    line: int
    code: str
    message: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "file": self.source,
            "line": self.line,
            "code": self.code,
            "message": self.message,
        }


@dataclass(frozen=True)
class SignatureCount:
    signature: str
    count: int

    def to_dict(self) -> Dict[str, Any]:
        return {"signature": self.signature, "count": self.count}


@dataclass(frozen=True)
class ServiceCount:
    service: str
    count: int

    def to_dict(self) -> Dict[str, Any]:
        return {"service": self.service, "count": self.count}


@dataclass(frozen=True)
class Frame:
    id: str
    start: int
    end: int
    windows: int
    events: int
    errors: int
    warnings: int
    info: int
    peak_window_errors: int
    baseline_median: float
    burst_factor: float
    services: List[ServiceCount]
    signatures: List[SignatureCount]

    @property
    def duration_seconds(self) -> int:
        return self.end - self.start

    def to_dict(self) -> Dict[str, Any]:
        from logframes.timeutil import format_timestamp

        return {
            "id": self.id,
            "start": format_timestamp(self.start),
            "end": format_timestamp(self.end),
            "duration_seconds": self.duration_seconds,
            "windows": self.windows,
            "events": self.events,
            "errors": self.errors,
            "warnings": self.warnings,
            "info": self.info,
            "peak_window_errors": self.peak_window_errors,
            "baseline_median": self.baseline_median,
            "burst_factor": self.burst_factor,
            "services": [entry.to_dict() for entry in self.services],
            "signatures": [entry.to_dict() for entry in self.signatures],
        }


@dataclass
class Options:
    format: str = "auto"
    window: int = 60
    threshold: int = 3
    gap: int = 0
    top: int = 5
    since: Optional[float] = None
    until: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        from logframes.timeutil import format_timestamp

        return {
            "format": self.format,
            "window": self.window,
            "threshold": self.threshold,
            "gap": self.gap,
            "top": self.top,
            "since": format_timestamp(self.since) if self.since is not None else None,
            "until": format_timestamp(self.until) if self.until is not None else None,
        }


@dataclass
class Analysis:
    files: List[str]
    options: Options
    events: List[Event] = field(default_factory=list)
    issues: List[ParseIssue] = field(default_factory=list)
    total_events: int = 0
    errors: int = 0
    warnings: int = 0
    info: int = 0
    first_ts: Optional[float] = None
    last_ts: Optional[float] = None
    active_windows: int = 0
    hot_windows: int = 0
    baseline_median: float = 0.0
    services: List[ServiceCount] = field(default_factory=list)
    signatures: List[SignatureCount] = field(default_factory=list)
    frames: List[Frame] = field(default_factory=list)

    @property
    def malformed(self) -> int:
        return len(self.issues)

    @property
    def ok(self) -> bool:
        return not self.frames
