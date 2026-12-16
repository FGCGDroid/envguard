"""Unit tests for envguard.rules."""

import sys
from pathlib import Path
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from envguard.parser import EnvEntry
from envguard.rules import (
    audit_env,
    diff_env_files,
    is_env_gitignored,
    is_placeholder,
    mask_secret,
    scan_entry_for_secret,
    scan_for_secrets,
)


def _synth(*parts: str) -> str:
    """Assemble synthetic test tokens without literal secret strings in source."""
    return "".join(parts)


class TestRules(unittest.TestCase):
    def test_mask_secret_hides_middle(self) -> None:
        masked = mask_secret("1234567890abcdef")
        self.assertEqual(masked, "123456...cdef")
        self.assertEqual(mask_secret("short"), "*****")

    def test_placeholder_values_are_ignored(self) -> None:
        self.assertTrue(is_placeholder("your_api_key_here"))
        self.assertTrue(is_placeholder("sk-ant-example_placeholder_1234567890"))
        self.assertTrue(is_placeholder("xxxxxxxx"))
        self.assertFalse(is_placeholder("realValueWithEntropy123"))

    def test_detects_synthetic_credentials_and_masks_output(self) -> None:
        anthropic_token = _synth("sk-", "ant-", "api03-", "AbCdEfGhIjKlMnOpQrStUvWxYz1234")
        github_token = _synth("gh", "p_", "1234567890abcdefGHIJ123456")
        aws_token = _synth("AK", "IA", "9999888877776666")

        f1 = scan_entry_for_secret(EnvEntry("ANTHROPIC_API_KEY", anthropic_token, 1))
        f2 = scan_entry_for_secret(EnvEntry("GH_TOKEN", github_token, 2))
        f3 = scan_entry_for_secret(EnvEntry("AWS_ACCESS_KEY_ID", aws_token, 3))

        self.assertIsNotNone(f1)
        self.assertEqual(f1.code, "SECRET_ANTHROPIC_KEY")
        self.assertNotIn(anthropic_token, f1.message)

        self.assertIsNotNone(f2)
        self.assertEqual(f2.code, "SECRET_GITHUB_TOKEN")

        self.assertIsNotNone(f3)
        self.assertEqual(f3.code, "SECRET_AWS_ACCESS_KEY")

    def test_diff_and_full_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_path = root / ".env"
            example_path = root / ".env.example"
            gitignore_path = root / ".gitignore"

            env_path.write_text("PORT=8000\nEXTRA_VAR=yes\nEMPTY_VAR=\n", encoding="utf-8")
            example_path.write_text("PORT=3000\nREQUIRED_KEY=your_key_here\nEMPTY_VAR=default\n", encoding="utf-8")
            gitignore_path.write_text("__pycache__/\n*.pyc\n", encoding="utf-8")

            diff = diff_env_files(env_path, example_path)
            self.assertEqual(diff.missing_in_env, ["REQUIRED_KEY"])
            self.assertEqual(diff.extra_in_env, ["EXTRA_VAR"])
            self.assertEqual(diff.empty_in_env, ["EMPTY_VAR"])

            report = audit_env(env_path, example_path, gitignore_path)
            codes = {f.code for f in report.findings}
            self.assertIn("MISSING_REQUIRED_KEY", codes)
            self.assertIn("UNDOCUMENTED_KEY", codes)
            self.assertIn("EMPTY_VALUE", codes)
            self.assertIn("ENV_NOT_GITIGNORED", codes)
            self.assertTrue(report.has_errors)

    def test_is_env_gitignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            gi = Path(tmp) / ".gitignore"
            gi.write_text("# python\n.env\n", encoding="utf-8")
            self.assertTrue(is_env_gitignored(gi, ".env"))
            self.assertFalse(is_env_gitignored(Path(tmp) / "missing.gitignore", ".env"))

    def test_scan_for_secrets_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / ".env.example"
            fake_openai = _synth("sk-", "proj-", "AbCdEfGhIjKlMnOpQrStUvWxYz123456")
            target.write_text(
                f"OPENAI_API_KEY={fake_openai}\nSAFE_KEY=your_api_key_here\n",
                encoding="utf-8",
            )
            findings = scan_for_secrets(target)
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0].code, "SECRET_OPENAI_KEY")


if __name__ == "__main__":
    unittest.main()
