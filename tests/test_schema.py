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
from envguard.parser import parse_env_file, parse_env_text
from envguard.rules import audit_env
from envguard.schema import diff_env_schemas, load_env_schema, validate_against_schema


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

    def test_exact_large_integer_precision_beyond_float53(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schema_path = root / "big.yaml"
            schema_path.write_text(
                "variables:\n"
                "  EXACT_ID:\n"
                "    type: integer\n"
                "    allowed: [9007199254740992]\n"
                "    minimum: 9007199254740992\n"
                "    maximum: 9007199254740992\n",
                encoding="utf-8",
            )
            schema = load_env_schema(schema_path)

            ok_env = parse_env_text("EXACT_ID=9007199254740992\n")
            self.assertEqual(validate_against_schema(ok_env, schema), [])

            off_by_one_env = parse_env_text("EXACT_ID=9007199254740993\n")
            findings = validate_against_schema(off_by_one_env, schema)
            codes = {f.code for f in findings}
            self.assertIn("SCHEMA_DISALLOWED_VALUE", codes)
            self.assertIn("SCHEMA_OUT_OF_RANGE", codes)

    def test_port_upper_boundaries_accept_65535_and_reject_65536_and_zero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schema_path = root / "ports.yaml"
            schema_path.write_text(
                "variables:\n"
                "  LOW_PORT:\n"
                "    type: port\n"
                "  HIGH_PORT:\n"
                "    type: port\n",
                encoding="utf-8",
            )
            schema = load_env_schema(schema_path)

            valid = parse_env_text("LOW_PORT=1\nHIGH_PORT=65535\n")
            self.assertEqual(validate_against_schema(valid, schema), [])

            invalid = parse_env_text("LOW_PORT=0\nHIGH_PORT=65536\n")
            findings = validate_against_schema(invalid, schema)
            self.assertEqual(
                [(f.key, f.code) for f in findings],
                [("LOW_PORT", "SCHEMA_INVALID_TYPE"), ("HIGH_PORT", "SCHEMA_INVALID_TYPE")],
            )

    def test_rejects_duplicate_schema_variable_keys_yaml_and_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dup_yaml = root / "dup.yaml"
            dup_yaml.write_text(
                "variables:\n"
                "  PORT:\n"
                "    type: port\n"
                "  PORT:\n"
                "    type: string\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "duplicate key"):
                load_env_schema(dup_yaml)

            dup_json = root / "dup.json"
            dup_json.write_text(
                '{"variables": {"PORT": {"type": "port"}, "PORT": {"type": "string"}}}',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "Duplicate key"):
                load_env_schema(dup_json)

            env_file = root / ".env"
            env_file.write_text("PORT=8080\n", encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["check", "--env", str(env_file), "--schema", str(dup_yaml)]), 2)

    def test_rejects_inverted_and_negative_bounds(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            inv_num = root / "inverted_num.yaml"
            inv_num.write_text(
                "variables:\n"
                "  TIMEOUT:\n"
                "    type: integer\n"
                "    minimum: 60\n"
                "    maximum: 10\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "minimum"):
                load_env_schema(inv_num)

            inv_len = root / "inverted_len.yaml"
            inv_len.write_text(
                "variables:\n"
                "  TOKEN:\n"
                "    type: string\n"
                "    min_length: 20\n"
                "    max_length: 5\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "min_length"):
                load_env_schema(inv_len)

            neg_len = root / "neg_len.yaml"
            neg_len.write_text(
                "variables:\n"
                "  TOKEN:\n"
                "    type: string\n"
                "    min_length: -1\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "negative"):
                load_env_schema(neg_len)

    def test_rejects_invalid_regex_pattern_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad_regex = root / "bad_regex.yaml"
            bad_regex.write_text(
                "variables:\n"
                "  API_KEY:\n"
                "    type: string\n"
                '    pattern: "[unclosed"\n',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "Invalid regex pattern"):
                load_env_schema(bad_regex)

            env_file = root / ".env"
            env_file.write_text("API_KEY=abc\n", encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["check", "--env", str(env_file), "--schema", str(bad_regex)]), 2)

    def test_rejects_unsupported_yaml_constructs_while_allowing_quoted_symbols(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad_samples = {
                "anchor": "variables:\n  A: &ref\n    type: string\n",
                "alias": "variables:\n  A:\n    type: *ref\n",
                "tag": "variables:\n  A:\n    type: !custom string\n",
                "block_scalar": "variables:\n  A:\n    pattern: |\n      hello\n",
                "multidoc": "---\nvariables:\n  A:\n    type: string\n",
                "unclosed_list": "variables:\n  A:\n    allowed: [a, b\n",
            }
            for name, payload in bad_samples.items():
                p = root / f"{name}.yaml"
                p.write_text(payload, encoding="utf-8")
                with self.subTest(construct=name):
                    with self.assertRaises(ValueError):
                        load_env_schema(p)

            # Quoted special characters (like regex quantifiers/stars/bangs) must still load cleanly.
            quoted_ok = root / "quoted_ok.yaml"
            quoted_ok.write_text(
                "variables:\n"
                "  SPECIAL:\n"
                "    type: string\n"
                '    pattern: "^[a-z*!&#|]+$"\n',
                encoding="utf-8",
            )
            loaded = load_env_schema(quoted_ok)
            self.assertEqual(loaded.variables["SPECIAL"].pattern, "^[a-z*!&#|]+$")

    def test_invalid_typed_field_redacts_sensitive_value(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schema_path = root / "schema.yaml"
            schema_path.write_text(
                "variables:\n"
                "  DB_PORT:\n"
                "    required: true\n"
                "    type: port\n"
                "  SERVICE_SECRET:\n"
                "    required: true\n"
                "    type: string\n"
                '    pattern: "^sec_[0-9]+$"\n'
                "    min_length: 12\n",
                encoding="utf-8",
            )
            secret_a = "SensitiveInvalidPortSecret999"
            secret_b = "RawSensitiveSecretWith#HashAndStuff"
            env_path = root / ".env"
            env_path.write_text(
                f'DB_PORT="{secret_a}"\nSERVICE_SECRET="{secret_b}"\n',
                encoding="utf-8",
            )

            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = main(["check", "--env", str(env_path), "--schema", str(schema_path), "--json"])
            self.assertEqual(rc, 1)
            rendered = out.getvalue()
            self.assertNotIn(secret_a, rendered)
            self.assertNotIn(secret_b, rendered)

    def test_quoted_hash_preserves_literal_content_across_parser_and_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schema_path = root / "schema.yaml"
            schema_path.write_text(
                "variables:\n"
                "  API_PASS:\n"
                "    required: true\n"
                "    type: string\n"
                '    pattern: "^abc#123#xyz$"\n'
                "  SINGLE_TAG:\n"
                "    required: true\n"
                "    type: string\n"
                "    allowed: ['x # y']\n",
                encoding="utf-8",
            )
            schema = load_env_schema(schema_path)
            parsed = parse_env_text("API_PASS=\"abc#123#xyz\"\nSINGLE_TAG='x # y'\n")
            self.assertEqual(parsed.entries["API_PASS"].value, "abc#123#xyz")
            self.assertEqual(parsed.entries["SINGLE_TAG"].value, "x # y")
            self.assertEqual(validate_against_schema(parsed, schema), [])

    def test_exact_decimal_boundary_comparison(self) -> None:
        """Numeric limits retain precision."""
        with tempfile.TemporaryDirectory() as tmp:
            schema_path = Path(tmp) / "decimal.yaml"
            schema_path.write_text(
                "variables:\n"
                "  THRESHOLD:\n"
                "    required: true\n"
                "    type: number\n"
                "    minimum: 0.3\n"
                "    maximum: 0.3\n"
                "  BIG_ID:\n"
                "    required: true\n"
                "    type: integer\n"
                "    minimum: 9007199254740992\n"
                "    maximum: 9007199254740992\n",
                encoding="utf-8",
            )
            schema = load_env_schema(schema_path)
            self.assertEqual(
                validate_against_schema(
                    parse_env_text("THRESHOLD=0.3000\nBIG_ID=9007199254740992\n"), schema
                ),
                [],
            )
            bad = validate_against_schema(
                parse_env_text("THRESHOLD=0.30000000000000001\nBIG_ID=9007199254740993\n"),
                schema,
            )
            self.assertEqual(
                [(f.key, f.code) for f in bad],
                [("THRESHOLD", "SCHEMA_OUT_OF_RANGE"), ("BIG_ID", "SCHEMA_OUT_OF_RANGE")],
            )

    def test_secret_never_leaks_through_validation_errors(self) -> None:
        """Schema failures must not expose original values."""
        with tempfile.TemporaryDirectory() as tmp:
            schema_path = Path(tmp) / "strict.yaml"
            schema_path.write_text(
                "allow_extra: false\n"
                "variables:\n"
                "  SECRET_PORT:\n"
                "    required: true\n"
                "    type: port\n"
                "  SECRET_TOKEN:\n"
                "    required: true\n"
                "    type: string\n"
                "    min_length: 40\n"
                '    pattern: "^tok_[0-9]+$"\n'
                "    allowed: [tok_12345]\n",
                encoding="utf-8",
            )
            schema = load_env_schema(schema_path)
            leaked_a = "SensitiveBadPort99999"
            leaked_b = "RawSecretTokenPayload_XYZ"
            leaked_c = "ExtraSecretKeyValue_ABC"
            parsed = parse_env_text(
                f"SECRET_PORT={leaked_a}\n"
                f"SECRET_TOKEN={leaked_b}\n"
                f"ROGUE={leaked_c}\n"
            )
            findings = validate_against_schema(parsed, schema)
            self.assertGreaterEqual(len(findings), 4)
            for finding in findings:
                self.assertNotIn(leaked_a, finding.message)
                self.assertNotIn(leaked_b, finding.message)
                self.assertNotIn(leaked_c, finding.message)

    def test_required_variable_dependency_rules(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            schema_path = Path(tmp) / "deps.yaml"
            schema_path.write_text(
                "variables:\n"
                "  STRIPE_API_KEY:\n"
                "    type: string\n"
                "    requires: [STRIPE_WEBHOOK_SECRET]\n"
                "  STRIPE_WEBHOOK_SECRET:\n"
                "    type: string\n",
                encoding="utf-8",
            )
            schema = load_env_schema(schema_path)
            # Neither set -> ok.
            self.assertEqual(validate_against_schema(parse_env_text(""), schema), [])
            # Trigger set without dependency -> SCHEMA_MISSING_DEPENDENCY.
            bad = validate_against_schema(parse_env_text("STRIPE_API_KEY=sk_test_123\n"), schema)
            self.assertEqual([(f.key, f.code) for f in bad], [("STRIPE_WEBHOOK_SECRET", "SCHEMA_MISSING_DEPENDENCY")])
            # Both set -> ok.
            ok = validate_against_schema(
                parse_env_text("STRIPE_API_KEY=sk_test_123\nSTRIPE_WEBHOOK_SECRET=whsec_456\n"),
                schema,
            )
            self.assertEqual(ok, [])

    def test_schema_versioning_and_change_classification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            v1_path = root / "v1.yaml"
            v2_compat_path = root / "v2_compat.yaml"
            v2_break_path = root / "v2_break.yaml"
            v1_path.write_text(
                "schema_version: 1.0\n"
                "variables:\n"
                "  PORT:\n"
                "    required: true\n"
                "    type: integer\n"
                "    minimum: 1000\n",
                encoding="utf-8",
            )
            v2_compat_path.write_text(
                "schema_version: 1.1\n"
                "variables:\n"
                "  PORT:\n"
                "    required: true\n"
                "    type: number\n"
                "    minimum: 500\n"
                "  LOG_LEVEL:\n"
                "    type: string\n",
                encoding="utf-8",
            )
            v2_break_path.write_text(
                "schema_version: 2.0\n"
                "allow_extra: false\n"
                "variables:\n"
                "  PORT:\n"
                "    required: true\n"
                "    type: integer\n"
                "    minimum: 8000\n"
                "    requires: [HOST]\n"
                "  HOST:\n"
                "    required: true\n"
                "    type: string\n",
                encoding="utf-8",
            )
            v1 = load_env_schema(v1_path)
            v2_ok = load_env_schema(v2_compat_path)
            v2_bad = load_env_schema(v2_break_path)

            ok_report = diff_env_schemas(v1, v2_ok)
            self.assertTrue(ok_report.is_compatible)
            self.assertEqual(ok_report.old_version, "1.0")
            self.assertEqual(ok_report.new_version, "1.1")

            bad_report = diff_env_schemas(v1, v2_bad)
            self.assertFalse(bad_report.is_compatible)
            codes = {c.code for c in bad_report.changes if c.classification == "breaking"}
            self.assertIn("SCHEMA_EXTRA_DISALLOWED", codes)
            self.assertIn("SCHEMA_BOUND_TIGHTENED", codes)
            self.assertIn("SCHEMA_DEPENDENCY_ADDED", codes)
            self.assertIn("SCHEMA_VAR_ADDED", codes)


if __name__ == "__main__":
    unittest.main()
