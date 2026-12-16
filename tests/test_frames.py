from __future__ import annotations

import unittest

from logframes.frames import analyze
from logframes.model import Event, Options, ParseIssue
from logframes.normalize import message_signature


def event(
    ts: float,
    level: str = "error",
    service: str = "api",
    message: str = "boom",
    source: str = "a.log",
    line: int = 1,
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


def issue(line: int = 1, code: str = "invalid-json", source: str = "a.log") -> ParseIssue:
    return ParseIssue(source=source, line=line, code=code, message="bad line")


T0 = 1768471200.0  # 2026-01-15T10:00:00Z


class WindowTests(unittest.TestCase):
    def test_no_events(self):
        result = analyze([], [], ["a.log"], Options())
        self.assertTrue(result.ok)
        self.assertEqual(result.total_events, 0)
        self.assertEqual(result.frames, [])
        self.assertEqual(result.active_windows, 0)
        self.assertEqual(result.hot_windows, 0)
        self.assertEqual(result.baseline_median, 0.0)
        self.assertIsNone(result.first_ts)
        self.assertIsNone(result.last_ts)
        self.assertEqual(result.services, [])
        self.assertEqual(result.signatures, [])

    def test_threshold_marks_hot_window(self):
        events = [
            event(T0 + 1),
            event(T0 + 2),
            event(T0 + 3),
            event(T0 + 60),
            event(T0 + 61),
        ]
        result = analyze(events, [], ["a.log"], Options(window=60, threshold=3))
        self.assertFalse(result.ok)
        self.assertEqual(result.active_windows, 2)
        self.assertEqual(result.hot_windows, 1)
        self.assertEqual(len(result.frames), 1)
        frame = result.frames[0]
        self.assertEqual(frame.id, "frame-1")
        self.assertEqual(frame.start, T0)
        self.assertEqual(frame.end, T0 + 60)
        self.assertEqual(frame.windows, 1)
        self.assertEqual(frame.events, 3)
        self.assertEqual(frame.errors, 3)
        self.assertEqual(frame.peak_window_errors, 3)

    def test_window_boundary_belongs_to_next_window(self):
        events = [event(T0 + 1), event(T0 + 2), event(T0 + 3), event(T0 + 60)]
        result = analyze(events, [], ["a.log"], Options(window=60, threshold=3))
        self.assertEqual(result.frames[0].start, T0)
        self.assertEqual(result.frames[0].end, T0 + 60)
        self.assertEqual(result.frames[0].events, 3)
        self.assertEqual(result.active_windows, 2)

    def test_warnings_and_info_do_not_count_as_hot_errors(self):
        events = [event(T0 + i, level="warning") for i in range(1, 5)]
        events += [event(T0 + 10 + i, level="info") for i in range(1, 5)]
        result = analyze(events, [], ["a.log"], Options(threshold=1))
        self.assertEqual(result.frames, [])
        self.assertEqual(result.warnings, 4)
        self.assertEqual(result.info, 4)
        self.assertEqual(result.errors, 0)
        self.assertTrue(result.ok)

    def test_frame_includes_all_levels_inside_its_span(self):
        events = [
            event(T0 + 1, "info", "web", "started"),
            event(T0 + 2, "warning", "web", "slow request"),
            event(T0 + 3, "error", "api", "boom"),
            event(T0 + 4, "error", "api", "boom"),
            event(T0 + 5, "error", "api", "boom"),
        ]
        result = analyze(events, [], ["a.log"], Options(window=60, threshold=3))
        frame = result.frames[0]
        self.assertEqual(frame.events, 5)
        self.assertEqual(frame.errors, 3)
        self.assertEqual(frame.warnings, 1)
        self.assertEqual(frame.info, 1)
        self.assertEqual(frame.services[0].service, "api")
        self.assertEqual(frame.services[0].count, 3)

    def test_frames_are_separated_when_gap_is_zero(self):
        events = []
        for slot in (0, 1, 3):
            for offset in range(3):
                events.append(event(T0 + slot * 60 + offset))
        result = analyze(events, [], ["a.log"], Options(window=60, threshold=3))
        self.assertEqual(len(result.frames), 2)
        self.assertEqual([frame.id for frame in result.frames], ["frame-1", "frame-2"])
        self.assertEqual([frame.windows for frame in result.frames], [2, 1])
        self.assertEqual([frame.start for frame in result.frames], [T0, T0 + 180])

    def test_adjacent_hot_windows_merge(self):
        events = []
        for slot in (0, 1):
            for offset in range(3):
                events.append(event(T0 + slot * 60 + offset))
        result = analyze(events, [], ["a.log"], Options(window=60, threshold=3))
        self.assertEqual(len(result.frames), 1)
        frame = result.frames[0]
        self.assertEqual(frame.windows, 2)
        self.assertEqual(frame.start, T0)
        self.assertEqual(frame.end, T0 + 120)
        self.assertEqual(frame.duration_seconds, 120)
        self.assertEqual(frame.events, 6)

    def test_gap_merges_across_quiet_window(self):
        events = []
        for slot in (0, 2):
            for offset in range(3):
                events.append(event(T0 + slot * 60 + offset))
        result = analyze(events, [], ["a.log"], Options(window=60, threshold=3, gap=60))
        self.assertEqual(len(result.frames), 1)
        frame = result.frames[0]
        self.assertEqual(frame.windows, 2)
        self.assertEqual(frame.start, T0)
        self.assertEqual(frame.end, T0 + 180)
        self.assertEqual(frame.events, 6)
        self.assertEqual(frame.peak_window_errors, 3)

    def test_gap_too_small_keeps_frames_separate(self):
        events = []
        for slot in (0, 2):
            for offset in range(3):
                events.append(event(T0 + slot * 60 + offset))
        result = analyze(events, [], ["a.log"], Options(window=60, threshold=3, gap=59))
        self.assertEqual(len(result.frames), 2)

    def test_gap_merges_smaller_quiet_interval(self):
        events = []
        # window 60, hot at T0 and T0+120; quiet window at T0+60 (one info event)
        for offset in range(3):
            events.append(event(T0 + offset))
            events.append(event(T0 + 120 + offset))
        events.append(event(T0 + 70, "info"))
        result = analyze(events, [], ["a.log"], Options(window=60, threshold=3, gap=60))
        self.assertEqual(len(result.frames), 1)
        self.assertEqual(result.frames[0].events, 7)
        self.assertEqual(result.frames[0].info, 1)


class BaselineTests(unittest.TestCase):
    def test_baseline_median_and_burst_factor(self):
        events = []
        # 5 active windows: error counts 1, 1, 2, 5, 1 -> median 1
        events.append(event(T0 + 1))
        events.append(event(T0 + 60 + 1))
        events.append(event(T0 + 120 + 1))
        events.append(event(T0 + 120 + 2))
        for i in range(5):
            events.append(event(T0 + 180 + i + 1))
        events.append(event(T0 + 240 + 1))
        result = analyze(events, [], ["a.log"], Options(window=60, threshold=3))
        self.assertEqual(result.active_windows, 5)
        self.assertEqual(result.baseline_median, 1.0)
        self.assertEqual(len(result.frames), 1)
        self.assertEqual(result.frames[0].burst_factor, 5.0)
        self.assertEqual(result.frames[0].baseline_median, 1.0)

    def test_zero_baseline_uses_one_as_divisor(self):
        events = [event(T0 + i) for i in range(1, 4)]
        events += [event(T0 + 600 * slot, "info") for slot in (1, 2, 3)]
        result = analyze(events, [], ["a.log"], Options(window=60, threshold=3))
        self.assertEqual(result.active_windows, 4)
        self.assertEqual(result.baseline_median, 0.0)
        self.assertEqual(result.frames[0].burst_factor, 3.0)

    def test_fractional_baseline_rounding(self):
        events = []
        for slot, count in ((0, 1), (1, 2)):
            for i in range(count):
                events.append(event(T0 + slot * 60 + i + 1))
        for i in range(4):
            events.append(event(T0 + 120 + i + 1))
        result = analyze(events, [], ["a.log"], Options(window=60, threshold=4))
        # windows: 1,2,4 -> median 2
        self.assertEqual(result.baseline_median, 2.0)
        self.assertEqual(result.frames[0].burst_factor, 2.0)


class FilterTests(unittest.TestCase):
    def test_since_is_inclusive(self):
        events = [event(T0), event(T0 + 1), event(T0 + 2)]
        result = analyze(events, [], ["a.log"], Options(since=T0 + 1))
        self.assertEqual([e.ts for e in result.events], [T0 + 1, T0 + 2])
        self.assertEqual(result.frames, [])

    def test_until_is_exclusive(self):
        events = [event(T0), event(T0 + 1), event(T0 + 2)]
        result = analyze(events, [], ["a.log"], Options(until=T0 + 2))
        self.assertEqual([e.ts for e in result.events], [T0, T0 + 1])

    def test_since_and_until_window(self):
        events = [event(T0 + i) for i in range(10)]
        result = analyze(events, [], ["a.log"], Options(since=T0 + 2, until=T0 + 5))
        self.assertEqual([e.ts for e in result.events], [T0 + 2, T0 + 3, T0 + 4])
        self.assertEqual(len(result.frames), 1)
        self.assertEqual(result.frames[0].events, 3)
        result = analyze(events, [], ["a.log"], Options(since=T0 + 2, until=T0 + 5, threshold=4))
        self.assertEqual(result.frames, [])

    def test_filtered_out_events_are_not_counted(self):
        events = [event(T0, "error"), event(T0 + 1, "warning"), event(T0 + 5, "info")]
        result = analyze(events, [], ["a.log"], Options(since=T0 + 5))
        self.assertEqual(result.total_events, 1)
        self.assertEqual(result.errors, 0)
        self.assertEqual(result.warnings, 0)
        self.assertEqual(result.info, 1)

    def test_events_are_sorted_by_timestamp_then_source_line(self):
        events = [
            event(T0 + 5, source="b.log", line=3),
            event(T0 + 1, source="z.log", line=9),
            event(T0 + 5, source="a.log", line=7),
            event(T0 + 5, source="a.log", line=2),
        ]
        result = analyze(events, [], ["b.log"], Options())
        self.assertEqual(
            [(e.source, e.line) for e in result.events],
            [("z.log", 9), ("a.log", 2), ("a.log", 7), ("b.log", 3)],
        )
        self.assertEqual(result.first_ts, T0 + 1)
        self.assertEqual(result.last_ts, T0 + 5)

    def test_issues_are_sorted(self):
        issues = [
            issue(5, "unrecognized-line"),
            issue(1, "invalid-json"),
            issue(1, "broken", "b.log"),
        ]
        result = analyze([], issues, ["a.log"], Options())
        self.assertEqual(
            [(i.source, i.line, i.code) for i in result.issues],
            [
                ("a.log", 1, "invalid-json"),
                ("a.log", 5, "unrecognized-line"),
                ("b.log", 1, "broken"),
            ],
        )
        self.assertEqual(result.malformed, 3)


class RankingTests(unittest.TestCase):
    def test_services_and_signatures_ranked_deterministically(self):
        events = [
            event(T0 + 1, service="web", message="alpha 1"),
            event(T0 + 2, service="api", message="beta 1"),
            event(T0 + 3, service="api", message="alpha 2"),
            event(T0 + 4, service="db", message="gamma 1"),
            event(T0 + 5, service="api", message="alpha 3"),
        ]
        result = analyze(events, [], ["a.log"], Options(threshold=10, top=2))
        self.assertEqual(
            [(s.service, s.count) for s in result.services], [("api", 3), ("db", 1), ("web", 1)]
        )
        # alpha has 3 tokens; beta and gamma tie at 1 and are ordered alphabetically
        self.assertEqual(
            [(s.signature, s.count) for s in result.signatures],
            [("alpha <n>", 3), ("beta <n>", 1)],
        )

    def test_frame_services_and_signatures_limit(self):
        events = []
        for i in range(3):
            events.append(event(T0 + i, service="api", message="error code 500"))
        for i in range(4):
            events.append(event(T0 + 10 + i, service="web", message="error code 503"))
        for i in range(5):
            events.append(event(T0 + 20 + i, service="db", message="error code 501"))
        result = analyze(events, [], ["a.log"], Options(window=60, threshold=3, top=1))
        frame = result.frames[0]
        self.assertEqual([s.service for s in frame.services], ["db", "web", "api"])
        self.assertEqual(len(frame.signatures), 1)
        self.assertEqual(frame.signatures[0].count, 12)

    def test_files_and_options_recorded(self):
        options = Options(
            format="json", window=30, threshold=2, gap=10, top=3, since=T0, until=T0 + 100
        )
        result = analyze([], [], ["a.log", "b.log"], options)
        self.assertEqual(result.files, ["a.log", "b.log"])
        self.assertIs(result.options, options)


if __name__ == "__main__":
    unittest.main()
