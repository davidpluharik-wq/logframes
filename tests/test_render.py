from __future__ import annotations

import unittest

from logframes.frames import analyze
from logframes.model import Event, Options, ParseIssue
from logframes.normalize import message_signature
from logframes.render import (
    frames_to_dict,
    plural,
    render_check,
    render_frames,
    render_stats,
    stats_to_dict,
)
from logframes.timeutil import format_timestamp

T0 = 1768471200.0  # 2026-01-15T10:00:00Z


def event(ts: float, level: str = "error", service: str = "api", message: str = "boom") -> Event:
    return Event(
        ts=ts,
        level=level,
        service=service,
        message=message,
        signature=message_signature(message),
        source="a.log",
        line=1,
    )


def issue(line: int = 1, code: str = "invalid-json") -> ParseIssue:
    return ParseIssue(source="a.log", line=line, code=code, message="bad line")


def sample_events():
    return [
        event(T0 + 1, "info", "web", "started"),
        event(T0 + 2, "warning", "web", "slow"),
        event(T0 + 3, "error", "api", "database timeout after 3000ms"),
        event(T0 + 4, "error", "api", "database timeout after 3100ms"),
        event(T0 + 5, "error", "worker", "job failed"),
        event(T0 + 600, "error", "api", "other"),
        event(T0 + 601, "error", "api", "other"),
        event(T0 + 602, "error", "api", "other"),
    ]


class PluralTests(unittest.TestCase):
    def test_regular_and_special_plurals(self):
        self.assertEqual(plural(1, "frame"), "1 frame")
        self.assertEqual(plural(2, "frame"), "2 frames")
        self.assertEqual(plural(0, "window"), "0 windows")
        self.assertEqual(plural(1, "error"), "1 error")
        self.assertEqual(plural(2, "query"), "2 queries")
        self.assertEqual(plural(1, "day"), "1 day")
        self.assertEqual(plural(3, "day"), "3 days")
        self.assertEqual(plural(2, "y"), "2 ys")


class FramesTextTests(unittest.TestCase):
    def test_no_frames_output(self):
        analysis = analyze([], [], ["a.log"], Options())
        text = render_frames(analysis)
        self.assertEqual(
            text,
            "1 file: 0 events (0 errors, 0 warnings, 0 info), 0 malformed\n"
            "window 60s, threshold 3 errors, gap 0s; baseline median 0 errors/window\n"
            "\n"
            "no frames\n",
        )

    def test_frames_text_structure(self):
        analysis = analyze(sample_events(), [issue(9)], ["a.log"], Options(window=60, threshold=3))
        text = render_frames(analysis)
        lines = text.splitlines()
        self.assertEqual(lines[0], "1 file: 8 events (6 errors, 1 warning, 1 info), 1 malformed")
        self.assertEqual(
            lines[1], "window 60s, threshold 3 errors, gap 0s; baseline median 3 errors/window"
        )
        self.assertEqual(lines[2], "")
        self.assertEqual(lines[3], "2 frames")
        self.assertEqual(lines[4], "")
        self.assertTrue(
            lines[5].startswith("frame-1  2026-01-15T10:00:00Z .. 2026-01-15T10:01:00Z")
        )
        self.assertIn("(60s, 1 hot window)", lines[5])
        self.assertEqual(
            lines[6],
            "  events 5: 3 errors, 1 warning; 1 info; peak 3 errors/window; burst factor 1.00x",
        )
        self.assertEqual(lines[7], "  services: api 2, web 2, worker 1")
        self.assertEqual(lines[8], "  signatures:")
        self.assertEqual(lines[9], "    2  database timeout after <n>ms")
        self.assertEqual(lines[10], "    1  job failed")
        self.assertEqual(lines[11], "    1  slow")
        self.assertEqual(lines[12], "    1  started")
        self.assertEqual(
            lines[14], "frame-2  2026-01-15T10:10:00Z .. 2026-01-15T10:11:00Z  (60s, 1 hot window)"
        )
        self.assertEqual(
            lines[15],
            "  events 3: 3 errors, 0 warnings; 0 info; peak 3 errors/window; burst factor 1.00x",
        )
        self.assertEqual(lines[16], "  services: api 3")
        self.assertEqual(lines[17], "  signatures:")
        self.assertEqual(lines[18], "    3  other")
        self.assertEqual(lines[20], "malformed lines:")
        self.assertEqual(lines[21], "  a.log:9: invalid-json: bad line")

    def test_since_until_shown_in_options_line(self):
        options = Options(since=T0, until=T0 + 60)
        analysis = analyze([], [], ["a.log"], options)
        text = render_frames(analysis)
        self.assertIn(
            "window 60s, threshold 3 errors, gap 0s, since 2026-01-15T10:00:00Z, "
            "until 2026-01-15T10:01:00Z; baseline median 0 errors/window",
            text,
        )

    def test_multiple_files_in_header(self):
        analysis = analyze([], [], ["a.log", "b.log", "c.log"], Options())
        self.assertTrue(render_frames(analysis).startswith("3 files: 0 events"))

    def test_frame_signatures_are_ranked_and_capped_by_top(self):
        full = analyze(sample_events()[:5], [], ["a.log"], Options(top=5))
        self.assertEqual(len(full.frames[0].signatures), 4)
        analysis = analyze(sample_events()[:5], [], ["a.log"], Options(top=2))
        frame = analysis.frames[0]
        self.assertEqual(len(frame.signatures), 2)
        self.assertEqual(
            [(entry.signature, entry.count) for entry in frame.signatures],
            [("database timeout after <n>ms", 2), ("job failed", 1)],
        )
        self.assertIn("  signatures:\n", render_frames(analysis))


class CheckTextTests(unittest.TestCase):
    def test_no_frames_is_clean(self):
        analysis = analyze([], [], ["a.log"], Options())
        self.assertEqual(render_check(analysis), "no frames\n")
        self.assertTrue(analysis.ok)

    def test_check_lines_and_summary(self):
        analysis = analyze(sample_events(), [issue(2)], ["a.log"], Options(threshold=3))
        lines = render_check(analysis).splitlines()
        self.assertEqual(
            lines[0],
            "frame-1 2026-01-15T10:00:00Z..2026-01-15T10:01:00Z: "
            "3 errors in 1 hot window (peak 3, burst 1.00x)",
        )
        self.assertEqual(
            lines[1],
            "frame-2 2026-01-15T10:10:00Z..2026-01-15T10:11:00Z: "
            "3 errors in 1 hot window (peak 3, burst 1.00x)",
        )
        self.assertEqual(lines[2], "2 frames: 6 errors in 2 hot windows")
        self.assertEqual(lines[3], "malformed lines:")
        self.assertEqual(lines[4], "  a.log:2: invalid-json: bad line")

    def test_single_window_uses_singular(self):
        analysis = analyze(sample_events()[:5], [], ["a.log"], Options())
        lines = render_check(analysis).splitlines()
        self.assertIn("1 hot window", lines[0])
        self.assertEqual(lines[1], "1 frame: 3 errors in 1 hot window")

    def test_issues_only(self):
        analysis = analyze([], [issue(1)], ["a.log"], Options())
        self.assertEqual(
            render_check(analysis),
            "no frames\nmalformed lines:\n  a.log:1: invalid-json: bad line\n",
        )
        self.assertTrue(analysis.ok)


class StatsTextTests(unittest.TestCase):
    def test_empty_stats(self):
        analysis = analyze([], [], ["a.log"], Options())
        text = render_stats(analysis)
        self.assertIn("range: (no events)\n", text)
        self.assertIn("windows: 0 active, 0 hot; frames: 0\n", text)
        self.assertIn("services:\n  (none)\n", text)
        self.assertIn("top signatures:\n  (none)\n", text)

    def test_stats_with_data(self):
        analysis = analyze(
            sample_events(),
            [issue(4)],
            ["a.log", "b.log"],
            Options(window=60, threshold=3, top=2),
        )
        text = render_stats(analysis)
        lines = text.splitlines()
        self.assertEqual(lines[0], "2 files: 8 events (6 errors, 1 warning, 1 info), 1 malformed")
        self.assertEqual(lines[2], "range: 2026-01-15T10:00:01Z .. 2026-01-15T10:10:02Z")
        self.assertEqual(lines[3], "windows: 2 active, 2 hot; frames: 2")
        self.assertEqual(lines[4], "services:")
        self.assertEqual(lines[5], "  api     5")
        self.assertEqual(lines[6], "  web     2")
        self.assertEqual(lines[7], "  worker  1")
        self.assertEqual(lines[8], "top signatures:")
        self.assertEqual(lines[9], "  3  other")
        self.assertEqual(lines[10], "  2  database timeout after <n>ms")
        self.assertEqual(lines[11], "")
        self.assertEqual(lines[12], "malformed lines:")
        self.assertEqual(lines[13], "  a.log:4: invalid-json: bad line")


class JsonDictTests(unittest.TestCase):
    def test_frames_to_dict_keys_and_values(self):
        analysis = analyze(sample_events()[:5], [issue(2)], ["a.log"], Options(top=2))
        data = frames_to_dict(analysis)
        self.assertEqual(
            list(data),
            [
                "ok",
                "files",
                "format",
                "window",
                "threshold",
                "gap",
                "top",
                "since",
                "until",
                "total_events",
                "errors",
                "warnings",
                "info",
                "malformed",
                "baseline_median",
                "frames",
                "issues",
            ],
        )
        self.assertFalse(data["ok"])
        self.assertEqual(data["files"], ["a.log"])
        self.assertEqual(data["total_events"], 5)
        self.assertEqual(data["errors"], 3)
        self.assertEqual(data["warnings"], 1)
        self.assertEqual(data["info"], 1)
        self.assertEqual(data["malformed"], 1)
        self.assertIsNone(data["since"])
        self.assertIsNone(data["until"])
        self.assertEqual(len(data["frames"]), 1)
        frame = data["frames"][0]
        self.assertEqual(
            list(frame),
            [
                "id",
                "start",
                "end",
                "duration_seconds",
                "windows",
                "events",
                "errors",
                "warnings",
                "info",
                "peak_window_errors",
                "baseline_median",
                "burst_factor",
                "services",
                "signatures",
            ],
        )
        self.assertEqual(frame["id"], "frame-1")
        self.assertEqual(frame["start"], "2026-01-15T10:00:00Z")
        self.assertEqual(frame["end"], "2026-01-15T10:01:00Z")
        self.assertEqual(frame["duration_seconds"], 60)
        self.assertEqual(frame["windows"], 1)
        self.assertEqual(frame["events"], 5)
        self.assertEqual(frame["errors"], 3)
        self.assertEqual(frame["warnings"], 1)
        self.assertEqual(frame["info"], 1)
        self.assertEqual(frame["peak_window_errors"], 3)
        self.assertEqual(frame["burst_factor"], 1.0)
        self.assertEqual(frame["services"][0], {"service": "api", "count": 2})
        self.assertEqual(len(frame["signatures"]), 2)
        self.assertEqual(
            data["issues"],
            [{"file": "a.log", "line": 2, "code": "invalid-json", "message": "bad line"}],
        )

    def test_frames_to_dict_ok_when_no_frames(self):
        analysis = analyze([], [], ["a.log"], Options())
        data = frames_to_dict(analysis)
        self.assertTrue(data["ok"])
        self.assertEqual(data["frames"], [])

    def test_frames_to_dict_with_range(self):
        analysis = analyze([], [], ["a.log"], Options(since=T0, until=T0 + 60, format="json"))
        data = frames_to_dict(analysis)
        self.assertEqual(data["since"], "2026-01-15T10:00:00Z")
        self.assertEqual(data["until"], "2026-01-15T10:01:00Z")
        self.assertEqual(data["format"], "json")

    def test_stats_to_dict_keys_and_values(self):
        analysis = analyze(sample_events(), [], ["a.log"], Options(top=2))
        data = stats_to_dict(analysis)
        self.assertEqual(
            list(data),
            [
                "ok",
                "files",
                "format",
                "window",
                "threshold",
                "gap",
                "top",
                "since",
                "until",
                "total_events",
                "errors",
                "warnings",
                "info",
                "malformed",
                "first_ts",
                "last_ts",
                "active_windows",
                "hot_windows",
                "baseline_median",
                "frame_count",
                "services",
                "signatures",
                "issues",
            ],
        )
        self.assertFalse(data["ok"])
        self.assertEqual(data["first_ts"], "2026-01-15T10:00:01Z")
        self.assertEqual(data["last_ts"], "2026-01-15T10:10:02Z")
        self.assertEqual(data["active_windows"], 2)
        self.assertEqual(data["hot_windows"], 2)
        self.assertEqual(data["frame_count"], 2)
        self.assertEqual(data["services"][0], {"service": "api", "count": 5})
        self.assertEqual(data["signatures"][0], {"signature": "other", "count": 3})
        self.assertEqual(len(data["signatures"]), 2)
        self.assertEqual(data["issues"], [])

    def test_stats_to_dict_empty(self):
        analysis = analyze([], [], ["a.log"], Options())
        data = stats_to_dict(analysis)
        self.assertTrue(data["ok"])
        self.assertIsNone(data["first_ts"])
        self.assertIsNone(data["last_ts"])
        self.assertEqual(data["active_windows"], 0)
        self.assertEqual(data["services"], [])
        self.assertEqual(data["signatures"], [])
        self.assertEqual(data["issues"], [])

    def test_options_to_dict_round_trip(self):
        options = Options(
            format="journald",
            window=30,
            threshold=2,
            gap=5,
            top=4,
            since=T0,
            until=T0 + 60,
        )
        data = options.to_dict()
        self.assertEqual(
            data,
            {
                "format": "journald",
                "window": 30,
                "threshold": 2,
                "gap": 5,
                "top": 4,
                "since": "2026-01-15T10:00:00Z",
                "until": "2026-01-15T10:01:00Z",
            },
        )
        self.assertEqual(format_timestamp(T0), data["since"])

    def test_frame_duration_property(self):
        analysis = analyze(sample_events()[:5], [], ["a.log"], Options())
        self.assertEqual(analysis.frames[0].duration_seconds, 60)


if __name__ == "__main__":
    unittest.main()
