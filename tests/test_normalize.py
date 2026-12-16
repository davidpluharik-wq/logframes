from __future__ import annotations

import unittest

from logframes.normalize import message_signature


class SignatureTests(unittest.TestCase):
    def test_lowercase_and_whitespace(self):
        self.assertEqual(
            message_signature("  Connection\tRefused\n Now "), "connection refused now"
        )

    def test_uuid_replaced(self):
        self.assertEqual(
            message_signature("job 550e8400-e29b-41d4-a716-446655440000 failed"),
            "job <uuid> failed",
        )

    def test_ipv4_replaced(self):
        self.assertEqual(
            message_signature("timeout connecting to 10.0.0.9 port 5432"),
            "timeout connecting to <ip> port <n>",
        )

    def test_invalid_ipv4_is_not_replaced(self):
        self.assertEqual(message_signature("version 1.2.3 is old"), "version <n>.<n> is old")
        self.assertNotIn("<ip>", message_signature("address 300.1.2.3"))

    def test_quoted_strings_replaced(self):
        self.assertEqual(message_signature("open '/var/lib/app.db' failed"), "open <str> failed")
        self.assertEqual(message_signature('field "user name" missing'), "field <str> missing")

    def test_hex_values_replaced(self):
        self.assertEqual(message_signature("segfault at 0xdeadbeef"), "segfault at <hex>")
        self.assertEqual(message_signature("request 9f8e7d6c5b4a done"), "request <hex> done")

    def test_plain_numbers_and_decimals_replaced(self):
        self.assertEqual(
            message_signature("timeout after 3000ms on port 5432"),
            "timeout after <n>ms on port <n>",
        )
        self.assertEqual(message_signature("load 0.75 exceeded"), "load <n> exceeded")

    def test_numbers_inside_quotes_become_string(self):
        self.assertEqual(message_signature('token "abc 123" rejected'), "token <str> rejected")

    def test_empty_message(self):
        self.assertEqual(message_signature(""), "(empty)")
        self.assertEqual(message_signature("   \t\n "), "(empty)")

    def test_truncation(self):
        text = "x" * 120
        result = message_signature(text)
        self.assertEqual(len(result), 80)
        self.assertTrue(result.endswith("..."))

    def test_custom_limit(self):
        result = message_signature("abcdefghijklmnopqrstuvwxyz", limit=10)
        self.assertEqual(result, "abcdefg...")
        self.assertEqual(message_signature("short", limit=10), "short")

    def test_limit_at_least_four(self):
        self.assertEqual(message_signature("abcdefgh", limit=3), "a...")

    def test_repeated_messages_group_identically(self):
        first = message_signature("job 9941 failed for order 550e8400-e29b-41d4-a716-446655440000")
        second = message_signature("job 12 failed for order 123e4567-e89b-12d3-a456-426614174000")
        self.assertEqual(first, second)

    def test_signature_is_deterministic(self):
        message = "Upstream 10.0.0.2:8080 timed out after 2500ms (req 0xABC123)"
        self.assertEqual(message_signature(message), message_signature(message))


if __name__ == "__main__":
    unittest.main()
