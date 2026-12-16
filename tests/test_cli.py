from __future__ import annotations

import json
import unittest

from logframes import __version__
from tests.support import (
    ROOT,
    TempDirTestCase,
    access_line,
    invoke_cli,
    journal_line,
    json_line,
    run_cli,
    run_cli_input,
)

EXAMPLES = [
    "examples/access.log",
    "examples/app.jsonl",
    "examples/journal.jsonl",
]


class VersionAndUsageTests(unittest.TestCase):
    def test_version(self):
        for args in (("--version",),):
            proc = run_cli(*args)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(proc.stdout, "logframes {}\n".format(__version__))
            self.assertEqual(proc.stderr, "")

    def test_no_command_is_a_usage_error(self):
        proc = run_cli()
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertEqual(proc.stderr, "logframes: a command is required (frames, check, stats)\n")

    def test_top_level_help(self):
        proc = run_cli("--help")
        self.assertEqual(proc.returncode, 0)
        for phrase in (
            "frames",
            "check",
            "stats",
            "journald JSON",
            "nginx access/error",
            "JSON-line",
        ):
            self.assertIn(phrase, proc.stdout)

    def test_subcommand_help(self):
        phrases = {
            "frames": "incident frames",
            "check": "Exits 1 when at least one frame",
            "stats": "Print event counts, time range, services, top signatures",
        }
        for command, phrase in phrases.items():
            with self.subTest(command=command):
                proc = run_cli(command, "--help")
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn(phrase, proc.stdout)
                self.assertIn("--window", proc.stdout)
                self.assertIn("--threshold", proc.stdout)
                self.assertIn("--gap", proc.stdout)
                self.assertIn("--top", proc.stdout)
                self.assertIn("--since", proc.stdout)
                self.assertIn("--until", proc.stdout)
                self.assertIn("--format", proc.stdout)
                self.assertIn("--json", proc.stdout)
                self.assertIn("FILE", proc.stdout)

    def test_unknown_command(self):
        proc = run_cli("nope")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertTrue(proc.stderr.startswith("logframes: argument COMMAND: invalid choice"))
        self.assertIn("frames", proc.stderr)

    def test_missing_files_argument(self):
        for command in ("frames", "check", "stats"):
            with self.subTest(command=command):
                proc = run_cli(command)
                self.assertEqual(proc.returncode, 2)
                self.assertEqual(proc.stdout, "")
                self.assertIn("the following arguments are required: FILE", proc.stderr)


class ExampleCommandTests(unittest.TestCase):
    def test_frames_on_examples(self):
        proc = run_cli("frames", *EXAMPLES)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        self.assertIn(
            "3 files: 41 events (21 errors, 4 warnings, 16 info), 0 malformed\n", proc.stdout
        )
        self.assertIn("2 frames\n", proc.stdout)
        self.assertIn(
            "frame-1  2026-01-15T10:01:00Z .. 2026-01-15T10:03:00Z  (120s, 2 hot windows)",
            proc.stdout,
        )
        self.assertIn(
            "frame-2  2026-01-15T10:20:00Z .. 2026-01-15T10:21:00Z  (60s, 1 hot window)",
            proc.stdout,
        )
        self.assertIn("burst factor 7.00x", proc.stdout)
        self.assertIn("burst factor 6.00x", proc.stdout)
        self.assertIn("postgresql.service 2", proc.stdout)
        self.assertIn("  6  get /api/orders/<n> -> <n>", proc.stdout)

    def test_check_on_examples_exits_one(self):
        proc = run_cli("check", *EXAMPLES)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(proc.stderr, "")
        lines = proc.stdout.splitlines()
        self.assertEqual(
            lines[0],
            "frame-1 2026-01-15T10:01:00Z..2026-01-15T10:03:00Z: 14 errors in 2 hot windows (peak 7, burst 7.00x)",
        )
        self.assertEqual(
            lines[1],
            "frame-2 2026-01-15T10:20:00Z..2026-01-15T10:21:00Z: 6 errors in 1 hot window (peak 6, burst 6.00x)",
        )
        self.assertEqual(lines[2], "2 frames: 20 errors in 3 hot windows")

    def test_check_clean_exits_zero(self):
        proc = run_cli("check", "examples/clean.jsonl")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, "no frames\n")
        self.assertEqual(proc.stderr, "")

    def test_stats_on_examples(self):
        proc = run_cli("stats", *EXAMPLES)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, "")
        self.assertIn("range: 2026-01-15T10:00:02Z .. 2026-01-15T10:20:40Z\n", proc.stdout)
        self.assertIn("windows: 10 active, 3 hot; frames: 2\n", proc.stdout)
        self.assertIn("  nginx               19\n", proc.stdout)
        self.assertIn("  12  get /api/orders/<n> -> <n>\n", proc.stdout)

    def test_stats_clean_example(self):
        proc = run_cli("stats", "examples/clean.jsonl")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("1 file: 4 events (0 errors, 0 warnings, 4 info), 0 malformed\n", proc.stdout)
        self.assertIn("range: 2026-01-15T10:10:00Z .. 2026-01-15T10:11:30Z\n", proc.stdout)
        self.assertIn("frames: 0\n", proc.stdout)

    def test_broken_example_reported_and_still_exits_zero_for_frames(self):
        proc = run_cli("frames", "examples/broken.log")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("1 file: 1 event (0 errors, 0 warnings, 1 info), 2 malformed\n", proc.stdout)
        self.assertIn("malformed lines:\n", proc.stdout)
        self.assertIn("examples/broken.log:2: invalid-json: invalid JSON:", proc.stdout)
        self.assertIn(
            "examples/broken.log:3: unrecognized-line: line does not match any supported log format",
            proc.stdout,
        )
        self.assertIn("no frames\n", proc.stdout)

    def test_check_broken_example_exits_zero_when_only_issues(self):
        proc = run_cli("check", "examples/broken.log")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(proc.stdout.startswith("no frames\nmalformed lines:\n"))

    def test_explicit_format_flag(self):
        proc = run_cli("frames", "--format", "nginx-access", "examples/access.log")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("19 events", proc.stdout)
        proc = run_cli("frames", "--format", "json", "examples/app.jsonl")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("12 events", proc.stdout)
        proc = run_cli("frames", "--format", "journald", "examples/journal.jsonl")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("10 events", proc.stdout)

    def test_threshold_gap_and_window_change_result(self):
        high = run_cli("check", "--threshold", "100", *EXAMPLES)
        self.assertEqual(high.returncode, 0, high.stderr)
        self.assertEqual(high.stdout, "no frames\n")
        split = run_cli("check", "--gap", "1019", *EXAMPLES)
        self.assertIn("2 frames: 20 errors in 3 hot windows", split.stdout)
        merged = run_cli("check", "--gap", "1020", *EXAMPLES)
        self.assertEqual(merged.returncode, 1, merged.stderr)
        self.assertIn("1 frame: 20 errors in 3 hot windows", merged.stdout)
        wide = run_cli("check", "--window", "1200", "--threshold", "10", *EXAMPLES)
        self.assertEqual(wide.returncode, 1, wide.stderr)
        self.assertIn("1 frame:", wide.stdout)

    def test_top_limits_signatures(self):
        proc = run_cli("frames", "--top", "1", *EXAMPLES)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.count("    1  retrying order"), 0)
        self.assertEqual(proc.stdout.count("  signatures:"), 2)

    def test_since_until_filter(self):
        proc = run_cli(
            "check", "--since", "2026-01-15T10:15:00Z", "--until", "2026-01-15T10:25:00Z", *EXAMPLES
        )
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("frame-1 2026-01-15T10:20:00Z..2026-01-15T10:21:00Z", proc.stdout)
        self.assertNotIn("frame-2", proc.stdout)
        proc = run_cli("check", "--since", "2026-01-15T10:15:00Z", *EXAMPLES)
        self.assertIn("1 frame:", proc.stdout)

    def test_options_with_numeric_epoch(self):
        proc = run_cli(
            "check",
            "--since",
            "1768472100",
            "--until",
            "1768472700",
            *EXAMPLES,
        )
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertIn("frame-1 2026-01-15T10:20:00Z..2026-01-15T10:21:00Z", proc.stdout)


class JsonOutputTests(unittest.TestCase):
    def test_json_before_and_after_subcommand(self):
        before = run_cli("--json", "check", *EXAMPLES)
        after = run_cli("check", "--json", *EXAMPLES)
        self.assertEqual(before.returncode, 1)
        self.assertEqual(after.returncode, 1)
        self.assertEqual(before.stdout, after.stdout)
        data = json.loads(before.stdout)
        self.assertFalse(data["ok"])
        self.assertEqual(data["total_events"], 41)
        self.assertEqual(data["errors"], 21)
        self.assertEqual(data["warnings"], 4)
        self.assertEqual(data["info"], 16)
        self.assertEqual(data["malformed"], 0)
        self.assertEqual(len(data["frames"]), 2)
        first = data["frames"][0]
        self.assertEqual(first["id"], "frame-1")
        self.assertEqual(first["start"], "2026-01-15T10:01:00Z")
        self.assertEqual(first["end"], "2026-01-15T10:03:00Z")
        self.assertEqual(first["duration_seconds"], 120)
        self.assertEqual(first["windows"], 2)
        self.assertEqual(first["events"], 17)
        self.assertEqual(first["errors"], 14)
        self.assertEqual(first["warnings"], 3)
        self.assertEqual(first["info"], 0)
        self.assertEqual(first["peak_window_errors"], 7)
        self.assertEqual(first["baseline_median"], 0.0)
        self.assertEqual(first["burst_factor"], 7.0)
        self.assertEqual(first["services"][0], {"service": "nginx", "count": 7})
        self.assertEqual(
            first["signatures"][0], {"signature": "get /api/orders/<n> -> <n>", "count": 6}
        )
        self.assertEqual(data["issues"], [])

    def test_json_frames_and_stats_shapes(self):
        frames = json.loads(run_cli("--json", "frames", *EXAMPLES).stdout)
        stats = json.loads(run_cli("stats", "--json", *EXAMPLES).stdout)
        self.assertFalse(frames["ok"])
        self.assertFalse(stats["ok"])
        self.assertEqual(len(frames["frames"]), 2)
        self.assertEqual(stats["first_ts"], "2026-01-15T10:00:02Z")
        self.assertEqual(stats["last_ts"], "2026-01-15T10:20:40Z")
        self.assertEqual(stats["active_windows"], 10)
        self.assertEqual(stats["hot_windows"], 3)
        self.assertEqual(stats["frame_count"], 2)
        self.assertEqual(stats["baseline_median"], 0.0)
        self.assertEqual(stats["services"][0], {"service": "nginx", "count": 19})
        self.assertEqual(
            stats["signatures"][0], {"signature": "get /api/orders/<n> -> <n>", "count": 12}
        )
        self.assertEqual(len(stats["signatures"]), 5)

    def test_json_issues(self):
        proc = run_cli("--json", "check", "examples/broken.log")
        self.assertEqual(proc.returncode, 0)
        data = json.loads(proc.stdout)
        self.assertEqual(data["malformed"], 2)
        self.assertEqual([issue["line"] for issue in data["issues"]], [2, 3])
        self.assertEqual(
            [issue["code"] for issue in data["issues"]], ["invalid-json", "unrecognized-line"]
        )
        self.assertEqual(list(data["issues"][0]), ["file", "line", "code", "message"])
        self.assertEqual(data["issues"][0]["file"], "examples/broken.log")

    def test_json_options_present(self):
        proc = run_cli(
            "--json",
            "frames",
            "--window",
            "30",
            "--threshold",
            "2",
            "--gap",
            "5",
            "--top",
            "3",
            "--since",
            "2026-01-15T10:00:00Z",
            "--until",
            "2026-01-15T10:30:00Z",
            "--format",
            "json",
            "examples/app.jsonl",
        )
        data = json.loads(proc.stdout)
        self.assertEqual(data["format"], "json")
        self.assertEqual(data["window"], 30)
        self.assertEqual(data["threshold"], 2)
        self.assertEqual(data["gap"], 5)
        self.assertEqual(data["top"], 3)
        self.assertEqual(data["since"], "2026-01-15T10:00:00Z")
        self.assertEqual(data["until"], "2026-01-15T10:30:00Z")
        self.assertEqual(data["files"], ["examples/app.jsonl"])

    def test_json_is_pretty_printed_with_trailing_newline(self):
        proc = run_cli("--json", "stats", "examples/clean.jsonl")
        self.assertTrue(proc.stdout.endswith("\n"))
        self.assertTrue(proc.stdout.startswith('{\n  "ok": true,\n'))
        self.assertEqual(json.loads(proc.stdout)["total_events"], 4)


class StdinTests(unittest.TestCase):
    def test_frames_from_stdin(self):
        content = "\n".join(
            [
                json_line("10:00:01", "error", "api", "boom"),
                json_line("10:00:02", "error", "api", "boom"),
                json_line("10:00:03", "error", "api", "boom"),
            ]
        )
        proc = run_cli_input(content + "\n", "check", "-")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        self.assertEqual(
            proc.stdout.splitlines()[0],
            "frame-1 2026-01-15T10:00:00Z..2026-01-15T10:01:00Z: 3 errors in 1 hot window (peak 3, burst 1.00x)",
        )

    def test_json_from_stdin(self):
        content = journal_line("10:00:01", 3, "db.service", "connection lost")
        proc = run_cli_input(content + "\n", "--json", "stats", "-")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["files"], ["-"])
        self.assertEqual(data["total_events"], 1)
        self.assertEqual(data["services"], [{"service": "db.service", "count": 1}])

    def test_stdin_mixed_with_file(self):
        content = access_line("10:00:01", status=500)
        proc = run_cli_input(content + "\n", "stats", "examples/clean.jsonl", "-")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(
            run_cli_input(content + "\n", "--json", "stats", "examples/clean.jsonl", "-").stdout
        )
        self.assertEqual(data["files"], ["examples/clean.jsonl", "-"])
        self.assertEqual(data["total_events"], 5)
        self.assertEqual(data["errors"], 1)


class ErrorHandlingTests(TempDirTestCase):
    def assert_usage_error(self, proc, fragment):
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertTrue(proc.stderr.startswith("logframes: "), proc.stderr)
        self.assertIn(fragment, proc.stderr)

    def test_missing_file(self):
        proc = run_cli("frames", str(self.tmp / "nope.log"))
        self.assert_usage_error(proc, "cannot read {}: no such file".format(self.tmp / "nope.log"))

    def test_directory_input(self):
        proc = run_cli("stats", str(self.tmp))
        self.assert_usage_error(proc, "cannot read {}: is a directory".format(self.tmp))

    def test_invalid_utf8(self):
        path = self.write_bytes("bad.log", b"\xff\n")
        proc = run_cli("check", str(path))
        self.assert_usage_error(proc, "{}: not valid UTF-8 text".format(path))

    def test_invalid_numeric_options(self):
        cases = [
            ("--window", "0", "must be at least 1"),
            ("--window", "-5", "must be at least 1"),
            ("--window", "abc", "must be an integer"),
            ("--threshold", "0", "must be at least 1"),
            ("--gap", "-1", "must be at least 0"),
            ("--gap", "x", "must be an integer"),
            ("--top", "0", "must be at least 1"),
        ]
        for option, value, fragment in cases:
            with self.subTest(option=option, value=value):
                proc = run_cli("frames", option, value, "examples/clean.jsonl")
                self.assert_usage_error(proc, fragment)

    def test_invalid_format(self):
        proc = run_cli("frames", "--format", "xml", "examples/clean.jsonl")
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertIn("invalid choice", proc.stderr)

    def test_invalid_since_and_until(self):
        for option in ("--since", "--until"):
            with self.subTest(option=option):
                proc = run_cli("frames", option, "not-a-time", "examples/clean.jsonl")
                self.assert_usage_error(proc, "invalid {} value:".format(option))

    def test_since_must_be_before_until(self):
        proc = run_cli(
            "frames",
            "--since",
            "2026-01-15T10:05:00Z",
            "--until",
            "2026-01-15T10:05:00Z",
            "examples/clean.jsonl",
        )
        self.assert_usage_error(proc, "--since must be earlier than --until")
        proc = run_cli(
            "frames",
            "--since",
            "2026-01-15T10:06:00Z",
            "--until",
            "2026-01-15T10:05:00Z",
            "examples/clean.jsonl",
        )
        self.assert_usage_error(proc, "--since must be earlier than --until")

    def test_valid_since_until_ok(self):
        proc = run_cli(
            "frames",
            "--since",
            "2026-01-15T10:00:00Z",
            "--until",
            "2026-01-15T10:10:00Z",
            "examples/clean.jsonl",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_in_process_main_returns_error_code(self):
        code, out, err = invoke_cli("frames", "examples/does-not-exist.log")
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertTrue(err.startswith("logframes: cannot read"))

    def test_in_process_main_success(self):
        code, out, err = invoke_cli("check", "examples/clean.jsonl")
        self.assertEqual(code, 0)
        self.assertEqual(out, "no frames\n")
        self.assertEqual(err, "")

    def test_in_process_missing_command(self):
        code, out, err = invoke_cli()
        self.assertEqual(code, 2)
        self.assertEqual(err, "logframes: a command is required (frames, check, stats)\n")

    def test_examples_exist(self):
        for name in ("access.log", "app.jsonl", "journal.jsonl", "clean.jsonl", "broken.log"):
            self.assertTrue((ROOT / "examples" / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()
