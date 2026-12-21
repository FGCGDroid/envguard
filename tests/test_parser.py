"""Unit tests for envguard.parser."""

import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from envguard.parser import parse_env_text


class TestParser(unittest.TestCase):
    def test_parses_basic_and_quoted_entries(self) -> None:
        payload = (
            "# comment\n"
            "PORT=8080\n"
            'APP_NAME="My Service"\n'
            "SINGLE='hello # world'\n"
            "export REGION=us-east-1\n"
            "MULTILINE=\"line1\\nline2\"\n"
        )
        res = parse_env_text(payload)
        self.assertEqual(res.entries["PORT"].value, "8080")
        self.assertEqual(res.entries["APP_NAME"].value, "My Service")
        self.assertEqual(res.entries["SINGLE"].value, "hello # world")
        self.assertEqual(res.entries["REGION"].value, "us-east-1")
        self.assertEqual(res.entries["MULTILINE"].value, "line1\nline2")
        self.assertEqual([f.code for f in res.findings], [])

    def test_reports_malformed_and_invalid_keys(self) -> None:
        payload = "NO_EQUALS_HERE\n123_BAD=val\nGOOD_KEY=ok\n"
        res = parse_env_text(payload)
        codes = [f.code for f in res.findings]
        self.assertIn("MALFORMED_LINE", codes)
        self.assertIn("INVALID_KEY", codes)
        self.assertIn("GOOD_KEY", res.entries)

    def test_reports_duplicate_keys_and_unclosed_quotes(self) -> None:
        payload = 'KEY=first\nKEY=second\nBROKEN="unclosed\n'
        res = parse_env_text(payload)
        codes = [f.code for f in res.findings]
        self.assertIn("DUPLICATE_KEY", codes)
        self.assertIn("UNCLOSED_QUOTE", codes)
        self.assertEqual(res.entries["KEY"].value, "second")

    def test_strips_inline_comment_on_unquoted_value(self) -> None:
        payload = "HOST=localhost # local dev\n"
        res = parse_env_text(payload)
        self.assertEqual(res.entries["HOST"].value, "localhost")
        self.assertEqual([f.code for f in res.findings], ["INLINE_COMMENT"])

    def test_parses_true_multiline_quoted_values(self) -> None:
        payload = (
            'SERVICE_CERT="-----BEGIN CERTIFICATE-----\n'
            "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8A\n"
            '-----END CERTIFICATE-----"\n'
            "JSON_CFG='{\n"
            '  "mode": "strict"\n'
            "}'\n"
            "AFTER=ok\n"
        )
        res = parse_env_text(payload)
        self.assertEqual([f.code for f in res.findings], [])
        self.assertIn("-----BEGIN CERTIFICATE-----", res.entries["SERVICE_CERT"].value)
        self.assertEqual(res.entries["SERVICE_CERT"].line, 1)
        self.assertIn('"mode": "strict"', res.entries["JSON_CFG"].value)
        self.assertEqual(res.entries["AFTER"].value, "ok")

    def test_unterminated_multiline_and_large_multiline_input(self) -> None:
        large_lines = "\n".join(f"line_{i:04d}_payload" for i in range(1500))
        payload = f'LARGE_CERT="{large_lines}"\nTRAILING=done\nUNCLOSED="still_open\nsecond_line\n'
        res = parse_env_text(payload)
        self.assertEqual(res.entries["TRAILING"].value, "done")
        self.assertIn("line_1499_payload", res.entries["LARGE_CERT"].value)
        self.assertIn("UNCLOSED_QUOTE", [f.code for f in res.findings])


if __name__ == "__main__":
    unittest.main()
