from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone

from logframes.model import Event, ParseIssue
from logframes.normalize import message_signature
from logframes.parsers import FORMATS, parse_line


def journal_obj(
    clock="2026-01-15T10:00:00Z", priority="3", unit="api.service", message="boom", **extra
):
    parsed = datetime.strptime(clock, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    micros = str(int(parsed.timestamp()) * 1000000)
    obj = {
        "__REALTIME_TIMESTAMP": micros,
        "PRIORITY": priority,
        "_SYSTEMD_UNIT": unit,
        "MESSAGE": message,
    }
    obj.update(extra)
    return json.dumps(obj)


def json_obj(**fields):
    return json.dumps(fields)


def access(
    clock="10:00:00",
    status="200",
    request="GET / HTTP/1.1",
    extra="",
    day="15/Jan/2026",
    zone="+0000",
):
    return '10.0.0.5 - - [{}:{} {}] "{}" {} 2{}'.format(day, clock, zone, request, status, extra)


class JournaldTests(unittest.TestCase):
    def test_valid_error_event(self):
        result = parse_line(journal_obj(), "j.log", 1)
        self.assertIsInstance(result, Event)
        assert isinstance(result, Event)
        self.assertEqual(result.ts, 1768471200.0)
        self.assertEqual(result.level, "error")
        self.assertEqual(result.service, "api.service")
        self.assertEqual(result.message, "boom")
        self.assertEqual(result.signature, "boom")
        self.assertEqual(result.source, "j.log")
        self.assertEqual(result.line, 1)

    def test_microsecond_precision(self):
        obj = json.loads(journal_obj())
        obj["__REALTIME_TIMESTAMP"] = "1768471200123456"
        result = parse_line(json.dumps(obj), "j.log", 1)
        assert isinstance(result, Event)
        self.assertAlmostEqual(result.ts, 1768471200.123456, places=6)

    def test_priority_mapping(self):
        expected = {
            "0": "error",
            "1": "error",
            "2": "error",
            "3": "error",
            "4": "warning",
            "5": "info",
            "6": "info",
            "7": "info",
        }
        for priority, level in expected.items():
            with self.subTest(priority=priority):
                result = parse_line(journal_obj(priority=priority), "j.log", 1)
                assert isinstance(result, Event)
                self.assertEqual(result.level, level)

    def test_integer_priority_and_missing_priority_default_to_info(self):
        obj = json.loads(journal_obj())
        obj["PRIORITY"] = 3
        result = parse_line(json.dumps(obj), "j.log", 1)
        assert isinstance(result, Event)
        self.assertEqual(result.level, "error")
        del obj["PRIORITY"]
        result = parse_line(json.dumps(obj), "j.log", 1)
        assert isinstance(result, Event)
        self.assertEqual(result.level, "info")

    def test_invalid_priorities(self):
        for value in ("8", "-1", "x", "", True, 8, [], {}):
            with self.subTest(value=value):
                result = parse_line(journal_obj(priority=value), "j.log", 1)
                self.assertIsInstance(result, ParseIssue)
                assert isinstance(result, ParseIssue)
                self.assertEqual(result.code, "invalid-priority")

    def test_message_byte_array_decoded(self):
        result = parse_line(journal_obj(message=list(b"hello \xc3\xa9")), "j.log", 1)
        assert isinstance(result, Event)
        self.assertEqual(result.message, "hello é")

    def test_message_byte_array_invalid_utf8_replaced(self):
        result = parse_line(journal_obj(message=[0xFF, 0xFE, 65]), "j.log", 1)
        assert isinstance(result, Event)
        self.assertEqual(result.message, "\ufffd\ufffdA")

    def test_message_byte_array_rejects_non_bytes(self):
        for value in ([256], [-1], ["a"], [True], [1.5]):
            with self.subTest(value=value):
                result = parse_line(journal_obj(message=value), "j.log", 1)
                self.assertIsInstance(result, ParseIssue)
                assert isinstance(result, ParseIssue)
                self.assertEqual(result.code, "invalid-field")

    def test_message_other_types_rejected(self):
        for value in (123, {"a": 1}, True):
            with self.subTest(value=value):
                result = parse_line(journal_obj(message=value), "j.log", 1)
                self.assertIsInstance(result, ParseIssue)
                assert isinstance(result, ParseIssue)
                self.assertEqual(result.code, "invalid-field")

    def test_missing_fields(self):
        obj = json.loads(journal_obj())
        del obj["__REALTIME_TIMESTAMP"]
        result = parse_line(json.dumps(obj), "j.log", 1)
        assert isinstance(result, ParseIssue)
        self.assertEqual(result.code, "missing-field")
        obj = json.loads(journal_obj())
        del obj["MESSAGE"]
        result = parse_line(json.dumps(obj), "j.log", 1)
        assert isinstance(result, ParseIssue)
        self.assertEqual(result.code, "missing-field")

    def test_invalid_timestamps(self):
        for value in ("abc", "12.5", True, 12.5, [], -999999999999999999):
            with self.subTest(value=value):
                result = parse_line(
                    journal_obj(**{"__REALTIME_TIMESTAMP": value})
                    if False
                    else _journal_raw(value),
                    "j.log",
                    1,
                )
                self.assertIsInstance(result, ParseIssue)
                assert isinstance(result, ParseIssue)
                self.assertEqual(result.code, "invalid-timestamp")

    def test_service_fallbacks(self):
        obj = json.loads(journal_obj())
        del obj["_SYSTEMD_UNIT"]
        obj["SYSLOG_IDENTIFIER"] = "sshd"
        obj["_COMM"] = "sshd"
        result = parse_line(json.dumps(obj), "j.log", 1)
        assert isinstance(result, Event)
        self.assertEqual(result.service, "sshd")
        del obj["SYSLOG_IDENTIFIER"]
        result = parse_line(json.dumps(obj), "j.log", 1)
        assert isinstance(result, Event)
        self.assertEqual(result.service, "sshd")
        del obj["_COMM"]
        obj["_TRANSPORT"] = "kernel"
        result = parse_line(json.dumps(obj), "j.log", 1)
        assert isinstance(result, Event)
        self.assertEqual(result.service, "kernel")
        del obj["_TRANSPORT"]
        obj["_SYSTEMD_UNIT"] = ""
        result = parse_line(json.dumps(obj), "j.log", 1)
        assert isinstance(result, Event)
        self.assertEqual(result.service, "journald")

    def test_auto_detection(self):
        result = parse_line(journal_obj(), "j.log", 1, "auto")
        self.assertIsInstance(result, Event)
        result = parse_line(journal_obj(only="x"), "j.log", 1, "auto")
        self.assertIsInstance(result, Event)


def _journal_raw(timestamp_value):
    return json.dumps(
        {
            "__REALTIME_TIMESTAMP": timestamp_value,
            "PRIORITY": "3",
            "MESSAGE": "boom",
            "_SYSTEMD_UNIT": "api.service",
        }
    )


class JsonLogTests(unittest.TestCase):
    def test_basic_event(self):
        result = parse_line(
            json_obj(ts="2026-01-15T10:00:00Z", level="error", service="api", message="failed"),
            "a.jsonl",
            2,
        )
        assert isinstance(result, Event)
        self.assertEqual(result.ts, 1768471200.0)
        self.assertEqual(result.level, "error")
        self.assertEqual(result.service, "api")
        self.assertEqual(result.message, "failed")
        self.assertEqual(result.line, 2)

    def test_alias_fields(self):
        for ts_key in ("ts", "time", "timestamp"):
            for msg_key in ("message", "msg", "text"):
                with self.subTest(ts_key=ts_key, msg_key=msg_key):
                    raw = json_obj(**{ts_key: 1768471200, msg_key: "hello"})
                    result = parse_line(raw, "a.jsonl", 1)
                    assert isinstance(result, Event)
                    self.assertEqual(result.ts, 1768471200.0)
                    self.assertEqual(result.message, "hello")
                    self.assertEqual(result.level, "info")
                    self.assertEqual(result.service, "unknown")

    def test_numeric_and_string_epoch(self):
        for value in (1768471200, 1768471200.5, "1768471200", "1768471200.5"):
            with self.subTest(value=value):
                result = parse_line(json_obj(ts=value, message="x"), "a.jsonl", 1)
                assert isinstance(result, Event)
                self.assertEqual(result.ts, float(value))

    def test_level_aliases_and_mapping(self):
        mapping = {
            "emerg": "error",
            "emergency": "error",
            "alert": "error",
            "crit": "error",
            "critical": "error",
            "fatal": "error",
            "error": "error",
            "err": "error",
            "warn": "warning",
            "warning": "warning",
            "notice": "info",
            "info": "info",
            "debug": "info",
            "trace": "info",
        }
        for key in ("level", "severity", "lvl"):
            for token, level in mapping.items():
                with self.subTest(key=key, token=token):
                    result = parse_line(
                        json_obj(ts="2026-01-15T10:00:00Z", message="x", **{key: token.upper()}),
                        "a.jsonl",
                        1,
                    )
                    assert isinstance(result, Event)
                    self.assertEqual(result.level, level)

    def test_invalid_levels(self):
        for value in ("loud", "", 3, True, []):
            with self.subTest(value=value):
                result = parse_line(
                    json_obj(ts="2026-01-15T10:00:00Z", message="x", level=value), "a.jsonl", 1
                )
                self.assertIsInstance(result, ParseIssue)
                assert isinstance(result, ParseIssue)
                self.assertEqual(result.code, "invalid-field")

    def test_service_aliases(self):
        for key in ("service", "app", "logger", "component", "subsystem"):
            with self.subTest(key=key):
                result = parse_line(
                    json_obj(ts=1768471200, message="x", **{key: "worker"}), "a.jsonl", 1
                )
                assert isinstance(result, Event)
                self.assertEqual(result.service, "worker")

    def test_service_empty_or_invalid(self):
        result = parse_line(json_obj(ts=1768471200, message="x", service="   "), "a.jsonl", 1)
        assert isinstance(result, Event)
        self.assertEqual(result.service, "unknown")
        result = parse_line(json_obj(ts=1768471200, message="x", service=5), "a.jsonl", 1)
        assert isinstance(result, ParseIssue)
        self.assertEqual(result.code, "invalid-field")

    def test_missing_and_invalid_fields(self):
        cases = [
            (json_obj(message="x"), "missing-field"),
            (json_obj(ts=1768471200), "missing-field"),
            (json_obj(ts=True, message="x"), "invalid-timestamp"),
            (json_obj(ts=[], message="x"), "invalid-timestamp"),
            (json_obj(ts="not-a-time", message="x"), "invalid-timestamp"),
            (json_obj(ts=1768471200, message=5), "invalid-field"),
            (json_obj(ts=1768471200, msg="ok", text="second"), "missing-field"),
        ]
        for raw, code in cases[:6]:
            with self.subTest(raw=raw):
                result = parse_line(raw, "a.jsonl", 1)
                self.assertIsInstance(result, ParseIssue)
                assert isinstance(result, ParseIssue)
                self.assertEqual(result.code, code)
        result = parse_line(cases[6][0], "a.jsonl", 1)
        assert isinstance(result, Event)
        self.assertEqual(result.message, "ok")

    def test_null_fields_are_skipped_as_missing(self):
        raw = json_obj(ts=None, time="2026-01-15T10:00:00Z", msg=None, message="ok", level=None)
        result = parse_line(raw, "a.jsonl", 1)
        assert isinstance(result, Event)
        self.assertEqual(result.level, "info")

    def test_invalid_json(self):
        result = parse_line("{broken json", "a.jsonl", 1)
        self.assertIsInstance(result, ParseIssue)
        assert isinstance(result, ParseIssue)
        self.assertEqual(result.code, "invalid-json")
        self.assertTrue(result.message.startswith("invalid JSON: "))

    def test_non_object_json(self):
        for raw in ("[1, 2]", '"text"', "42", "null"):
            with self.subTest(raw=raw):
                result = parse_line(raw, "a.jsonl", 1, "json")
                self.assertIsInstance(result, ParseIssue)
                assert isinstance(result, ParseIssue)
                self.assertEqual(result.code, "invalid-field")

    def test_auto_detect_generic_json(self):
        result = parse_line(json_obj(ts=1768471200, message="x"), "a.jsonl", 1, "auto")
        self.assertIsInstance(result, Event)


class NginxAccessTests(unittest.TestCase):
    def test_status_levels(self):
        cases = [
            ("200", "info"),
            ("301", "info"),
            ("404", "warning"),
            ("499", "warning"),
            ("500", "error"),
            ("503", "error"),
        ]
        for status, level in cases:
            with self.subTest(status=status):
                result = parse_line(access(status=status), "a.log", 1)
                assert isinstance(result, Event)
                self.assertEqual(result.level, level)
                self.assertEqual(result.service, "nginx")

    def test_parsed_message_and_timestamp(self):
        line = access(
            clock="12:00:00", zone="+0200", request="GET /api/orders/1042 HTTP/1.1", status="502"
        )
        result = parse_line(line, "a.log", 1)
        assert isinstance(result, Event)
        self.assertEqual(result.ts, 1768471200.0)
        self.assertEqual(result.message, "GET /api/orders/1042 -> 502")
        self.assertEqual(result.signature, message_signature("GET /api/orders/1042 -> 502"))

    def test_common_format_without_referer_and_agent(self):
        line = '10.0.0.5 - - [15/Jan/2026:10:00:00 +0000] "GET /health HTTP/1.1" 200 2'
        result = parse_line(line, "a.log", 1)
        assert isinstance(result, Event)
        self.assertEqual(result.message, "GET /health -> 200")

    def test_dash_request(self):
        result = parse_line(access(request="-", status="400"), "a.log", 1)
        assert isinstance(result, Event)
        self.assertEqual(result.message, "- -> 400")

    def test_single_token_request(self):
        result = parse_line(access(request="PRI", status="200"), "a.log", 1)
        assert isinstance(result, Event)
        self.assertEqual(result.message, "PRI -> 200")

    def test_query_string_kept_in_message(self):
        result = parse_line(access(request="GET /search?q=abc HTTP/1.1"), "a.log", 1)
        assert isinstance(result, Event)
        self.assertEqual(result.message, "GET /search?q=abc -> 200")
        self.assertEqual(result.signature, "get /search?q=abc -> <n>")

    def test_escaped_quote_in_user_agent(self):
        line = access(extra=' "-" "agent \\"quoted\\""')
        result = parse_line(line, "a.log", 1)
        self.assertIsInstance(result, Event)

    def test_invalid_timestamp(self):
        result = parse_line(access(day="31/Feb/2026"), "a.log", 1)
        self.assertIsInstance(result, ParseIssue)
        assert isinstance(result, ParseIssue)
        self.assertEqual(result.code, "invalid-timestamp")

    def test_status_out_of_range(self):
        for status in ("099", "600", "999"):
            with self.subTest(status=status):
                result = parse_line(access(status=status), "a.log", 1)
                self.assertIsInstance(result, ParseIssue)
                assert isinstance(result, ParseIssue)
                self.assertEqual(result.code, "invalid-field")

    def test_malformed_lines(self):
        for line in (
            "hello world",
            '10.0.0.5 - - [15/Jan/2026:10:00:00 +0000] "GET / HTTP/1.1" 200',
            "10.0.0.5 - - [15/Jan/2026:10:00:00 +0000] GET / HTTP/1.1 200 2",
        ):
            with self.subTest(line=line):
                result = parse_line(line, "a.log", 1)
                self.assertIsInstance(result, ParseIssue)
                assert isinstance(result, ParseIssue)
                self.assertEqual(result.code, "unrecognized-line")


class NginxErrorTests(unittest.TestCase):
    def test_valid_error_line(self):
        line = "2026/01/15 10:00:00 [error] 1234#0: *7 connect() failed (111: Connection refused)"
        result = parse_line(line, "e.log", 3)
        assert isinstance(result, Event)
        self.assertEqual(result.ts, 1768471200.0)
        self.assertEqual(result.level, "error")
        self.assertEqual(result.service, "nginx")
        self.assertEqual(result.message, "*7 connect() failed (111: Connection refused)")
        self.assertEqual(result.line, 3)

    def test_levels(self):
        mapping = {
            "emerg": "error",
            "alert": "error",
            "crit": "error",
            "error": "error",
            "warn": "warning",
            "notice": "info",
            "info": "info",
            "debug": "info",
        }
        for token, level in mapping.items():
            with self.subTest(token=token):
                line = "2026/01/15 10:00:00 [{}] 42#42: message".format(token)
                result = parse_line(line, "e.log", 1)
                assert isinstance(result, Event)
                self.assertEqual(result.level, level)

    def test_unknown_level(self):
        line = "2026/01/15 10:00:00 [banana] 42#42: message"
        result = parse_line(line, "e.log", 1)
        self.assertIsInstance(result, ParseIssue)
        assert isinstance(result, ParseIssue)
        self.assertEqual(result.code, "invalid-field")

    def test_invalid_timestamp(self):
        line = "2026/02/30 10:00:00 [error] 42#42: message"
        result = parse_line(line, "e.log", 1)
        self.assertIsInstance(result, ParseIssue)
        assert isinstance(result, ParseIssue)
        self.assertEqual(result.code, "invalid-timestamp")

    def test_malformed(self):
        for line in (
            "2026/01/15 10:00:00 [error] message",
            "2026/01/15 10:00:00 [error] 1234#0:",
            "2026-01-15T10:00:00Z [error] 1#1: message",
            "hello",
        ):
            with self.subTest(line=line):
                result = parse_line(line, "e.log", 1)
                self.assertIsInstance(result, ParseIssue)
                assert isinstance(result, ParseIssue)
                self.assertEqual(result.code, "unrecognized-line")

    def test_auto_detection(self):
        line = "2026/01/15 10:00:00 [warn] 42#0: upstream problem"
        result = parse_line(line, "e.log", 1, "auto")
        self.assertIsInstance(result, Event)
        assert isinstance(result, Event)
        self.assertEqual(result.level, "warning")


class AutoAndExplicitFormatTests(unittest.TestCase):
    def test_blank_lines_are_skipped(self):
        for line in ("", "   ", "\t"):
            self.assertIsNone(parse_line(line, "x.log", 1, "auto"))

    def test_formats_constant(self):
        self.assertEqual(FORMATS, ("auto", "journald", "nginx-access", "nginx-error", "json"))

    def test_auto_unrecognized(self):
        result = parse_line("random text", "x.log", 1, "auto")
        self.assertIsInstance(result, ParseIssue)
        assert isinstance(result, ParseIssue)
        self.assertEqual(result.code, "unrecognized-line")

    def test_explicit_formats_reject_other_lines(self):
        cases = [
            ("journald", access()),
            ("journald", "not json"),
            ("json", access()),
            ("json", journal_obj()),
            ("nginx-access", journal_obj()),
            ("nginx-access", "2026/01/15 10:00:00 [error] 1#1: x"),
            ("nginx-error", access()),
            ("nginx-error", journal_obj()),
        ]
        for fmt, line in cases:
            with self.subTest(fmt=fmt, line=line[:20]):
                result = parse_line(line, "x.log", 1, fmt)
                self.assertIsInstance(result, ParseIssue)
                assert isinstance(result, ParseIssue)
                self.assertIn(result.code, ("unrecognized-line", "missing-field", "invalid-json"))

    def test_explicit_parses_matching_formats(self):
        self.assertIsInstance(parse_line(journal_obj(), "x.log", 1, "journald"), Event)
        self.assertIsInstance(parse_line(access(), "x.log", 1, "nginx-access"), Event)
        self.assertIsInstance(
            parse_line("2026/01/15 10:00:00 [error] 1#1: x", "x.log", 1, "nginx-error"), Event
        )
        self.assertIsInstance(
            parse_line(json_obj(ts=1768471200, message="x"), "x.log", 1, "json"), Event
        )

    def test_trimmed_line(self):
        result = parse_line("   " + access() + "   ", "x.log", 1)
        self.assertIsInstance(result, Event)


if __name__ == "__main__":
    unittest.main()
