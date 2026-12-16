from __future__ import annotations

import io
import sys
import unittest
from unittest import mock

from logframes.errors import InputError
from logframes.loader import load_files
from logframes.model import Event, ParseIssue
from tests.support import TempDirTestCase, access_line, json_line


class LoaderTests(TempDirTestCase):
    def test_multiple_files_preserve_order_and_sources(self):
        first = self.write(
            "a.log", access_line("10:00:00") + "\n" + access_line("10:00:01", status=500)
        )
        second = self.write("b.jsonl", json_line("10:00:02", "error", "api", "boom") + "\n")
        events, issues = load_files([str(first), str(second)])
        self.assertEqual(issues, [])
        self.assertEqual([event.source for event in events], [str(first), str(first), str(second)])
        self.assertEqual([event.line for event in events], [1, 2, 1])
        self.assertEqual(events[2].service, "api")

    def test_blank_lines_skipped_but_line_numbers_kept(self):
        path = self.write(
            "a.jsonl", "\n\n" + json_line("10:00:00") + "\n   \n" + json_line("10:00:01")
        )
        events, issues = load_files([str(path)])
        self.assertEqual([event.line for event in events], [3, 5])
        self.assertEqual(issues, [])

    def test_issues_sorted_by_source_line_code_message(self):
        first = self.write("b.log", "bad one\nbad two\n")
        second = self.write("a.log", "bad zero\n")
        events, issues = load_files([str(first), str(second)])
        self.assertEqual(events, [])
        self.assertEqual(
            [(issue.source, issue.line) for issue in issues],
            [(str(second), 1), (str(first), 1), (str(first), 2)],
        )

    def test_issue_message_and_code(self):
        path = self.write("a.jsonl", "{oops\n")
        _, issues = load_files([str(path)])
        self.assertEqual(len(issues), 1)
        self.assertIsInstance(issues[0], ParseIssue)
        self.assertEqual(issues[0].code, "invalid-json")
        self.assertEqual(issues[0].source, str(path))

    def test_explicit_format_applies_to_all_files(self):
        path = self.write("a.log", access_line("10:00:00") + "\n" + json_line("10:00:01") + "\n")
        events, issues = load_files([str(path)], "nginx-access")
        self.assertEqual(len(events), 1)
        self.assertIsInstance(events[0], Event)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].code, "unrecognized-line")

    def test_empty_file(self):
        path = self.write("empty.log", "")
        events, issues = load_files([str(path)])
        self.assertEqual(events, [])
        self.assertEqual(issues, [])

    def test_missing_file(self):
        missing = self.tmp / "nope.log"
        with self.assertRaises(InputError) as caught:
            load_files([str(missing)])
        self.assertEqual(str(caught.exception), "cannot read {}: no such file".format(missing))

    def test_directory_input(self):
        with self.assertRaises(InputError) as caught:
            load_files([str(self.tmp)])
        self.assertEqual(str(caught.exception), "cannot read {}: is a directory".format(self.tmp))

    def test_invalid_utf8(self):
        path = self.write_bytes("bad.log", b"\xff\xfe\n")
        with self.assertRaises(InputError) as caught:
            load_files([str(path)])
        self.assertEqual(str(caught.exception), "{}: not valid UTF-8 text".format(path))

    def test_unreadable_file(self):
        path = self.write("secret.log", "x\n")
        with mock.patch(
            "logframes.loader.Path.read_text", side_effect=PermissionError(13, "Permission denied")
        ):
            with self.assertRaises(InputError) as caught:
                load_files([str(path)])
        self.assertIn("cannot read {}: Permission denied".format(path), str(caught.exception))

    def test_stdin_reading(self):
        stdin = io.StringIO(json_line("10:00:00", "error", "api", "from stdin") + "\n")
        with mock.patch.object(sys, "stdin", stdin):
            events, issues = load_files(["-"])
        self.assertEqual(issues, [])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].source, "-")
        self.assertEqual(events[0].message, "from stdin")

    def test_stdin_error_maps_to_input_error(self):
        stdin = mock.Mock()
        stdin.read.side_effect = OSError(5, "Input/output error")
        with mock.patch.object(sys, "stdin", stdin):
            with self.assertRaises(InputError) as caught:
                load_files(["-"])
        self.assertEqual(str(caught.exception), "cannot read standard input: Input/output error")

    def test_mixed_events_and_issues_from_same_file(self):
        content = "\n".join(
            [
                json_line("10:00:00", "info", "api", "started"),
                "garbage line",
                access_line("10:00:05", status=500),
            ]
        )
        path = self.write("mix.log", content + "\n")
        events, issues = load_files([str(path)])
        self.assertEqual(len(events), 2)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].line, 2)
        self.assertEqual(issues[0].code, "unrecognized-line")


if __name__ == "__main__":
    unittest.main()
