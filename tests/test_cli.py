"""Unit tests for envguard.cli."""

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from envguard.cli import main


class TestCLI(unittest.TestCase):
    def test_check_clean_project_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_file = root / ".env"
            example_file = root / ".env.example"
            gi_file = root / ".gitignore"

            env_file.write_text("APP_ENV=development\n", encoding="utf-8")
            example_file.write_text("APP_ENV=development\n", encoding="utf-8")
            gi_file.write_text(".env\n", encoding="utf-8")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main([
                    "check",
                    "--env",
                    str(env_file),
                    "--example",
                    str(example_file),
                    "--gitignore",
                    str(gi_file),
                    "--json",
                ])

            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["summary"]["errors"], 0)
            self.assertEqual(payload["summary"]["warnings"], 0)

    def test_diff_strict_flags_extra_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_file = root / ".env"
            example_file = root / ".env.example"

            env_file.write_text("A=1\nB=2\n", encoding="utf-8")
            example_file.write_text("A=1\n", encoding="utf-8")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_normal = main(["diff", "--env", str(env_file), "--example", str(example_file)])
                rc_strict = main(["diff", "--env", str(env_file), "--example", str(example_file), "--strict"])

            self.assertEqual(rc_normal, 0)
            self.assertEqual(rc_strict, 1)

    def test_scan_secrets_clean_example_returns_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ex = Path(tmp) / ".env.example"
            ex.write_text("ANTHROPIC_API_KEY=your_anthropic_key_here\n", encoding="utf-8")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main(["scan-secrets", str(ex)])

            self.assertEqual(rc, 0)
            self.assertIn("No issues found.", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
