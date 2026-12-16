from __future__ import annotations

import unittest

from logframes.timeutil import (
    floor_window,
    format_timestamp,
    median,
    parse_nginx_time,
    parse_timestamp,
)


class ParseTimestampTests(unittest.TestCase):
    def test_iso_utc_with_z(self):
        self.assertEqual(parse_timestamp("2026-01-15T10:00:00Z"), 1768471200.0)

    def test_iso_offset(self):
        self.assertEqual(parse_timestamp("2026-01-15T12:00:00+02:00"), 1768471200.0)
        self.assertEqual(parse_timestamp("2026-01-15T05:00:00-05:00"), 1768471200.0)

    def test_iso_compact_offset(self):
        self.assertEqual(parse_timestamp("2026-01-15T12:00:00+0200"), 1768471200.0)
        self.assertEqual(parse_timestamp("2026-01-15T05:00:00-0500"), 1768471200.0)

    def test_naive_iso_is_utc(self):
        self.assertEqual(parse_timestamp("2026-01-15T10:00:00"), 1768471200.0)
        self.assertEqual(parse_timestamp("2026-01-15 10:00:00"), 1768471200.0)

    def test_fractional_seconds(self):
        self.assertAlmostEqual(parse_timestamp("2026-01-15T10:00:00.250Z"), 1768471200.25)
        self.assertAlmostEqual(parse_timestamp("1768471200.5"), 1768471200.5)

    def test_numeric_epoch_seconds(self):
        self.assertEqual(parse_timestamp("1768471200"), 1768471200.0)
        self.assertEqual(parse_timestamp("0"), 0.0)
        self.assertEqual(parse_timestamp("1768471200.25"), 1768471200.25)
        self.assertEqual(parse_timestamp("0.5"), 0.5)
        self.assertEqual(parse_timestamp(".5"), 0.5)

    def test_strips_whitespace(self):
        self.assertEqual(parse_timestamp("  2026-01-15T10:00:00Z  "), 1768471200.0)
        self.assertEqual(parse_timestamp(" 1768471200 "), 1768471200.0)

    def test_lowercase_z(self):
        self.assertEqual(parse_timestamp("2026-01-15T10:00:00z"), 1768471200.0)

    def test_fraction_longer_than_microseconds_is_truncated(self):
        self.assertEqual(parse_timestamp("2026-01-15T10:00:00.1234569Z"), 1768471200.123456)

    def test_date_only_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_timestamp("2026-01-15")

    def test_invalid_values(self):
        for text in (
            "",
            "   ",
            "yesterday",
            "2026-13-01T00:00:00Z",
            "2026-01-15T25:00:00Z",
            "nan",
            "inf",
            "-inf",
            "999999999999999999999999",
            "-999999999999999999999999",
            123,
            None,
        ):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    parse_timestamp(text)  # type: ignore[arg-type]

    def test_range_boundaries(self):
        self.assertEqual(parse_timestamp("0"), 0.0)
        with self.assertRaises(ValueError):
            parse_timestamp("-62135596801")
        with self.assertRaises(ValueError):
            parse_timestamp("253402300800")


class NginxTimeTests(unittest.TestCase):
    def test_positive_offset(self):
        self.assertEqual(parse_nginx_time("15/Jan/2026:12:00:00 +0200"), 1768471200.0)

    def test_negative_offset(self):
        self.assertEqual(parse_nginx_time("15/Jan/2026:05:00:00 -0500"), 1768471200.0)

    def test_utc(self):
        self.assertEqual(parse_nginx_time("15/Jan/2026:10:00:00 +0000"), 1768471200.0)

    def test_month_names_are_case_insensitive(self):
        self.assertEqual(parse_nginx_time("15/jan/2026:10:00:00 +0000"), 1768471200.0)
        self.assertEqual(parse_nginx_time("15/DEC/2026:10:00:00 +0000"), 1797328800.0)

    def test_half_hour_offset(self):
        self.assertEqual(parse_nginx_time("15/Jan/2026:15:30:00 +0530"), 1768471200.0)

    def test_invalid_values(self):
        for text in (
            "",
            "15/XXX/2026:10:00:00 +0000",
            "31/Feb/2026:10:00:00 +0000",
            "15/Jan/2026:24:00:00 +0000",
            "15/Jan/2026:10:00:00 +2400",
            "15/Jan/2026:10:00:00 +0060",
            "2026-01-15T10:00:00Z",
            "15/Jan/26:10:00:00 +0000",
        ):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    parse_nginx_time(text)


class FormatTimestampTests(unittest.TestCase):
    def test_whole_seconds(self):
        self.assertEqual(format_timestamp(1768471200), "2026-01-15T10:00:00Z")

    def test_fractional_seconds(self):
        self.assertEqual(format_timestamp(1768471200.25), "2026-01-15T10:00:00.25Z")
        self.assertEqual(format_timestamp(1768471200.123456), "2026-01-15T10:00:00.123456Z")

    def test_round_trip(self):
        for value in (0, 1768471200, 1768460459.5):
            self.assertEqual(parse_timestamp(format_timestamp(value)), float(value))

    def test_epoch_zero(self):
        self.assertEqual(format_timestamp(0), "1970-01-01T00:00:00Z")


class WindowAndMedianTests(unittest.TestCase):
    def test_floor_window_aligns_to_epoch_multiples(self):
        self.assertEqual(floor_window(1768471200, 60), 1768471200)
        self.assertEqual(floor_window(1768471201, 60), 1768471200)
        self.assertEqual(floor_window(1768471259.99, 60), 1768471200)
        self.assertEqual(floor_window(1768471260, 60), 1768471260)
        self.assertEqual(floor_window(1768471261, 300), 1768471200)

    def test_floor_window_negative(self):
        self.assertEqual(floor_window(-1, 60), -60)

    def test_median_odd(self):
        self.assertEqual(median([3, 1, 2]), 2.0)

    def test_median_even(self):
        self.assertEqual(median([1, 4]), 2.5)
        self.assertEqual(median([7, 1, 4, 2]), 3.0)

    def test_median_empty(self):
        self.assertEqual(median([]), 0.0)

    def test_median_does_not_mutate_input(self):
        values = [3, 1, 2]
        median(values)
        self.assertEqual(values, [3, 1, 2])


if __name__ == "__main__":
    unittest.main()
