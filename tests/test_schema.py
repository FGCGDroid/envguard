"""Unit tests for envguard typed configuration schema validation."""

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from envguard.cli import main
from envguard.parser import parse_env_file
from envguard.rules import audit_env
from envguard.schema import load_env_schema, validate_against_schema


class TestTypedSchemaValidation(unittest.TestCase):
    def test_yaml_typed_schema_valid_and_invalid_production_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schema_path = root / "env.schema.yaml"
            schema_path.write_text(
                "environment: production\n"
                "variables:\n"
                "  DATABASE_URL:\n"
                "    required: true\n"
                "    type: url\n"
                "  TIMEOUT_SECONDS:\n"
                "    required: true\n"
                "    type: integer\n"
                "    minimum: 1\n"
                "    maximum: 60\n"
                "  DEBUG:\n"
                "    type: boolean\n"
                "    allowed: [false]\n",
                encoding="utf-8",
            )
            schema = load_env_schema(schema_path)
            self.assertEqual(schema.environment, "production")

            good_env = root / ".env.good"
            good_env.write_text(
                "DATABASE_URL=postgres://user:pass@db.internal:5432/prod\n"
                "TIMEOUT_SECONDS=30\n"
                "DEBUG=false\n",
                encoding="utf-8",
            )
            report_ok = audit_env(good_env, schema=schema)
            self.assertFalse(report_ok.has_errors, msg=report_ok.findings)

            bad_env = root / ".env.bad"
            bad_env.write_text(
                "DATABASE_URL=not_a_url_secret_token\n"
                "TIMEOUT_SECONDS=120\n"
                "DEBUG=true\n",
                encoding="utf-8",
            )
            report_bad = audit_env(bad_env, schema=schema)
            codes = {f.key: f.code for f in report_bad.findings}
            self.assertEqual(codes["DATABASE_URL"], "SCHEMA_INVALID_TYPE")
            self.assertEqual(codes["TIMEOUT_SECONDS"], "SCHEMA_OUT_OF_RANGE")
            self.assertEqual(codes["DEBUG"], "SCHEMA_DISALLOWED_VALUE")
            # Raw invalid values never appear in schema diagnostics.
            for finding in report_bad.findings:
                self.assertNotIn("not_a_url_secret_token", finding.message)

    def test_json_schema_ports_patterns_length_and_allow_extra_false(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schema_path = root / "schema.json"
            schema_path.write_text(
                json.dumps(
                    {
                        "environment": "staging",
                        "allow_extra": False,
                        "variables": {
                            "PORT": {"required": True, "type": "port"},
                            "API_KEY": {
                                "required": True,
                                "type": "string",
                                "min_length": 8,
                                "pattern": "^key_[a-z0-9]+$",
                            },
                            "LOG_LEVEL": {
                                "type": "string",
                                "allowed": ["info", "warning", "error"],
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )
            schema = load_env_schema(schema_path)
            env_path = root / ".env"
            env_path.write_text(
                "PORT=70000\nAPI_KEY=short\nLOG_LEVEL=verbose\nROGUE_VAR=1\n",
                encoding="utf-8",
            )
            parsed = parse_env_file(env_path)
            findings = validate_against_schema(parsed, schema)
            pairs = {(f.key, f.code) for f in findings}
            self.assertIn(("PORT", "SCHEMA_INVALID_TYPE"), pairs)
            self.assertIn(("API_KEY", "SCHEMA_INVALID_LENGTH"), pairs)
            self.assertIn(("API_KEY", "SCHEMA_PATTERN_MISMATCH"), pairs)
            self.assertIn(("LOG_LEVEL", "SCHEMA_DISALLOWED_VALUE"), pairs)
            self.assertIn(("ROGUE_VAR", "SCHEMA_UNEXPECTED_KEY"), pairs)

            # Also verify CLI integration returns exit code 1 and clean JSON output.
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = main(["check", "--env", str(env_path), "--schema", str(schema_path), "--json"])
            self.assertEqual(rc, 1)
            payload = json.loads(out.getvalue())
            self.assertGreaterEqual(payload["summary"]["errors"], 4)

    def test_missing_or_invalid_schema_returns_exit_code_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_path = root / ".env"
            env_path.write_text("PORT=8000\n", encoding="utf-8")
            bad_schema = root / "bad.yaml"
            bad_schema.write_text("variables:\n  PORT:\n    type: unsupported_kind\n", encoding="utf-8")

            err1, err2 = io.StringIO(), io.StringIO()
            with contextlib.redirect_stderr(err1):
                rc_missing = main(["check", "--env", str(env_path), "--schema", str(root / "missing.yaml")])
            with contextlib.redirect_stderr(err2):
                rc_invalid = main(["check", "--env", str(env_path), "--schema", str(bad_schema)])

            self.assertEqual(rc_missing, 2)
            self.assertEqual(rc_invalid, 2)


if __name__ == "__main__":
    unittest.main()
