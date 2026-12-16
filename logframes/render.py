"""Deterministic text and JSON renderers for logframes analyses."""

from __future__ import annotations

from typing import Any, Dict, List, Sequence

from logframes.model import Analysis, ParseIssue
from logframes.timeutil import format_timestamp


def plural(count: int, word: str) -> str:
    if count == 1:
        return "1 {}".format(word)
    if len(word) > 1 and word.endswith("y") and word[-2].lower() not in "aeiou":
        return "{} {}ies".format(count, word[:-1])
    return "{} {}s".format(count, word)


def _issue_lines(issues: Sequence[ParseIssue]) -> List[str]:
    if not issues:
        return []
    lines = ["malformed lines:"]
    for issue in issues:
        lines.append("  {}:{}: {}: {}".format(issue.source, issue.line, issue.code, issue.message))
    return lines


def _options_line(analysis: Analysis) -> str:
    options = analysis.options
    parts = [
        "window {}s".format(options.window),
        "threshold {} errors".format(options.threshold),
        "gap {}s".format(options.gap),
    ]
    if options.since is not None:
        parts.append("since {}".format(format_timestamp(options.since)))
    if options.until is not None:
        parts.append("until {}".format(format_timestamp(options.until)))
    return "{}; baseline median {:g} errors/window".format(
        ", ".join(parts), analysis.baseline_median
    )


def _input_summary(analysis: Analysis) -> str:
    return "{}: {} ({}), {} malformed".format(
        plural(len(analysis.files), "file"),
        plural(analysis.total_events, "event"),
        "{}, {}, {} info".format(
            plural(analysis.errors, "error"),
            plural(analysis.warnings, "warning"),
            analysis.info,
        ),
        analysis.malformed,
    )


def render_frames(analysis: Analysis) -> str:
    lines = [_input_summary(analysis), _options_line(analysis), ""]
    if not analysis.frames:
        lines.append("no frames")
    else:
        lines.append(plural(len(analysis.frames), "frame"))
        for frame in analysis.frames:
            lines.append("")
            lines.append(
                "{}  {} .. {}  ({}s, {} hot {})".format(
                    frame.id,
                    format_timestamp(frame.start),
                    format_timestamp(frame.end),
                    frame.duration_seconds,
                    frame.windows,
                    "window" if frame.windows == 1 else "windows",
                )
            )
            lines.append(
                "  events {}: {}, {}; {} info; peak {} errors/window; burst factor {:.2f}x".format(
                    frame.events,
                    plural(frame.errors, "error"),
                    plural(frame.warnings, "warning"),
                    frame.info,
                    frame.peak_window_errors,
                    frame.burst_factor,
                )
            )
            lines.append(
                "  services: {}".format(
                    ", ".join(
                        "{} {}".format(entry.service, entry.count) for entry in frame.services
                    )
                    or "(none)"
                )
            )
            if frame.signatures:
                lines.append("  signatures:")
                for entry in frame.signatures:
                    lines.append("    {}  {}".format(entry.count, entry.signature))
            else:
                lines.append("  signatures: (none)")
    issue_lines = _issue_lines(analysis.issues)
    if issue_lines:
        lines.append("")
        lines.extend(issue_lines)
    return "\n".join(lines) + "\n"


def render_check(analysis: Analysis) -> str:
    lines: List[str] = []
    if not analysis.frames:
        lines.append("no frames")
    else:
        for frame in analysis.frames:
            lines.append(
                "{} {}..{}: {} in {} hot {} (peak {}, burst {:.2f}x)".format(
                    frame.id,
                    format_timestamp(frame.start),
                    format_timestamp(frame.end),
                    plural(frame.errors, "error"),
                    frame.windows,
                    "window" if frame.windows == 1 else "windows",
                    frame.peak_window_errors,
                    frame.burst_factor,
                )
            )
        total_errors = sum(frame.errors for frame in analysis.frames)
        total_windows = sum(frame.windows for frame in analysis.frames)
        lines.append(
            "{}: {} in {} hot {}".format(
                plural(len(analysis.frames), "frame"),
                plural(total_errors, "error"),
                total_windows,
                "window" if total_windows == 1 else "windows",
            )
        )
    issue_lines = _issue_lines(analysis.issues)
    if issue_lines:
        lines.extend(issue_lines)
    return "\n".join(lines) + "\n"


def render_stats(analysis: Analysis) -> str:
    lines = [_input_summary(analysis), _options_line(analysis)]
    if analysis.first_ts is not None and analysis.last_ts is not None:
        lines.append(
            "range: {} .. {}".format(
                format_timestamp(analysis.first_ts), format_timestamp(analysis.last_ts)
            )
        )
    else:
        lines.append("range: (no events)")
    lines.append(
        "windows: {} active, {} hot; frames: {}".format(
            analysis.active_windows,
            analysis.hot_windows,
            len(analysis.frames),
        )
    )
    lines.append("services:")
    if analysis.services:
        width = max(len(entry.service) for entry in analysis.services)
        for entry in analysis.services:
            lines.append("  {:<{}}  {}".format(entry.service, width, entry.count))
    else:
        lines.append("  (none)")
    lines.append("top signatures:")
    if analysis.signatures:
        for entry in analysis.signatures:
            lines.append("  {}  {}".format(entry.count, entry.signature))
    else:
        lines.append("  (none)")
    issue_lines = _issue_lines(analysis.issues)
    if issue_lines:
        lines.append("")
        lines.extend(issue_lines)
    return "\n".join(lines) + "\n"


def frames_to_dict(analysis: Analysis) -> Dict[str, Any]:
    options = analysis.options.to_dict()
    return {
        "ok": analysis.ok,
        "files": list(analysis.files),
        "format": options["format"],
        "window": options["window"],
        "threshold": options["threshold"],
        "gap": options["gap"],
        "top": options["top"],
        "since": options["since"],
        "until": options["until"],
        "total_events": analysis.total_events,
        "errors": analysis.errors,
        "warnings": analysis.warnings,
        "info": analysis.info,
        "malformed": analysis.malformed,
        "baseline_median": analysis.baseline_median,
        "frames": [frame.to_dict() for frame in analysis.frames],
        "issues": [issue.to_dict() for issue in analysis.issues],
    }


def stats_to_dict(analysis: Analysis) -> Dict[str, Any]:
    options = analysis.options.to_dict()
    return {
        "ok": analysis.ok,
        "files": list(analysis.files),
        "format": options["format"],
        "window": options["window"],
        "threshold": options["threshold"],
        "gap": options["gap"],
        "top": options["top"],
        "since": options["since"],
        "until": options["until"],
        "total_events": analysis.total_events,
        "errors": analysis.errors,
        "warnings": analysis.warnings,
        "info": analysis.info,
        "malformed": analysis.malformed,
        "first_ts": format_timestamp(analysis.first_ts) if analysis.first_ts is not None else None,
        "last_ts": format_timestamp(analysis.last_ts) if analysis.last_ts is not None else None,
        "active_windows": analysis.active_windows,
        "hot_windows": analysis.hot_windows,
        "baseline_median": analysis.baseline_median,
        "frame_count": len(analysis.frames),
        "services": [entry.to_dict() for entry in analysis.services],
        "signatures": [entry.to_dict() for entry in analysis.signatures],
        "issues": [issue.to_dict() for issue in analysis.issues],
    }
