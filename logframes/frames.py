"""Windowed burst statistics and deterministic incident frame grouping."""

from __future__ import annotations

from bisect import bisect_left
from collections import Counter
from typing import List, Optional, Sequence, Tuple

from logframes.model import (
    Analysis,
    Event,
    Frame,
    Options,
    ParseIssue,
    ServiceCount,
    SignatureCount,
)
from logframes.timeutil import floor_window, median


def _ranked(counter: Counter, limit: Optional[int] = None) -> List[Tuple[str, int]]:
    ordered = sorted(counter.items(), key=lambda item: (-item[1], item[0]))
    if limit is not None:
        ordered = ordered[:limit]
    return ordered


def analyze(
    events: Sequence[Event],
    issues: Sequence[ParseIssue],
    files: Sequence[str],
    options: Options,
) -> Analysis:
    """Group error events into incident frames and compute summary statistics.

    Events are filtered by ``since`` (inclusive) and ``until`` (exclusive)
    before analysis. Each event is assigned to a fixed window aligned to epoch
    multiples of ``options.window``. A window is hot when its error count is at
    least ``options.threshold``. Consecutive hot windows (allowing up to
    ``options.gap`` seconds of quiet time between them) are merged into one
    frame. The baseline median is the median error count across windows that
    contain at least one parsed event; the burst factor is the frame's peak
    hot-window error count divided by ``max(1, baseline_median)``.
    """

    filtered: List[Event] = []
    for event in events:
        if options.since is not None and event.ts < options.since:
            continue
        if options.until is not None and event.ts >= options.until:
            continue
        filtered.append(event)
    filtered.sort(key=lambda event: (event.ts, event.source, event.line))
    issue_list = sorted(
        issues, key=lambda issue: (issue.source, issue.line, issue.code, issue.message)
    )

    analysis = Analysis(
        files=list(files),
        options=options,
        events=filtered,
        issues=issue_list,
        total_events=len(filtered),
        errors=sum(1 for event in filtered if event.level == "error"),
        warnings=sum(1 for event in filtered if event.level == "warning"),
        info=sum(1 for event in filtered if event.level == "info"),
    )
    if filtered:
        analysis.first_ts = filtered[0].ts
        analysis.last_ts = filtered[-1].ts

    slot_total: Counter = Counter()
    slot_errors: Counter = Counter()
    for event in filtered:
        slot = floor_window(event.ts, options.window)
        slot_total[slot] += 1
        if event.level == "error":
            slot_errors[slot] += 1
    analysis.active_windows = len(slot_total)
    if slot_total:
        analysis.baseline_median = round(
            median([slot_errors.get(slot, 0) for slot in slot_total]), 2
        )

    overall_services: Counter = Counter(event.service for event in filtered)
    overall_signatures: Counter = Counter(event.signature for event in filtered)
    analysis.services = [ServiceCount(name, count) for name, count in _ranked(overall_services)]
    analysis.signatures = [
        SignatureCount(signature, count)
        for signature, count in _ranked(overall_signatures, options.top)
    ]

    hot_slots = sorted(
        slot for slot, count in slot_errors.items() if count >= options.threshold and count > 0
    )
    analysis.hot_windows = len(hot_slots)
    runs: List[List[int]] = []
    for slot in hot_slots:
        if runs and slot - (runs[-1][-1] + options.window) <= options.gap:
            runs[-1].append(slot)
        else:
            runs.append([slot])

    timestamps = [event.ts for event in filtered]
    baseline = analysis.baseline_median
    frames: List[Frame] = []
    for number, run in enumerate(runs, 1):
        start = run[0]
        end = run[-1] + options.window
        lo = bisect_left(timestamps, start)
        hi = bisect_left(timestamps, end)
        frame_events = filtered[lo:hi]
        services: Counter = Counter(event.service for event in frame_events)
        signatures: Counter = Counter(event.signature for event in frame_events)
        peak = max(slot_errors[slot] for slot in run)
        burst_factor = round(peak / max(1.0, baseline), 2)
        frames.append(
            Frame(
                id="frame-{}".format(number),
                start=start,
                end=end,
                windows=len(run),
                events=len(frame_events),
                errors=sum(1 for event in frame_events if event.level == "error"),
                warnings=sum(1 for event in frame_events if event.level == "warning"),
                info=sum(1 for event in frame_events if event.level == "info"),
                peak_window_errors=peak,
                baseline_median=baseline,
                burst_factor=burst_factor,
                services=[ServiceCount(name, count) for name, count in _ranked(services)],
                signatures=[
                    SignatureCount(signature, count)
                    for signature, count in _ranked(signatures, options.top)
                ],
            )
        )
    analysis.frames = frames
    return analysis
