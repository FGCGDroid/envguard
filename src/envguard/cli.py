"""Command-line interface for envguard."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from envguard import __version__
from envguard.parser import Finding
from envguard.rules import AuditReport, audit_env, diff_env_files, scan_for_secrets


def _format_findings(findings: list[Finding]) -> str:
    """Format diagnostic findings for terminal output."""
    if not findings:
        return "No issues found."
    lines = []
    for item in findings:
        loc = f"line {item.line}" if item.line > 0 else "global"
        lines.append(f"[{item.severity.upper()}] ({loc}) {item.code}: {item.message}")
    return "\n".join(lines)


def _exit_code_for_report(report: AuditReport, strict: bool) -> int:
    """Determine CLI exit code from audit report and strict flag."""
    if strict:
        return 1 if report.has_warnings_or_errors else 0
    return 1 if report.has_errors else 0


def _cmd_check(args: argparse.Namespace) -> int:
    """Execute the 'check' subcommand."""
    report = audit_env(
        env_path=Path(args.env),
        example_path=Path(args.example) if args.example else None,
        gitignore_path=Path(args.gitignore) if args.gitignore else None,
    )
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(_format_findings(report.findings))
    return _exit_code_for_report(report, args.strict)


def _cmd_diff(args: argparse.Namespace) -> int:
    """Execute the 'diff' subcommand."""
    env_path = Path(args.env)
    example_path = Path(args.example)
    if not env_path.exists() or not example_path.exists():
        missing = env_path if not env_path.exists() else example_path
        print(f"Error: file not found: {missing}", file=sys.stderr)
        return 2

    diff = diff_env_files(env_path, example_path)
    if args.json:
        print(json.dumps(diff.to_dict(), indent=2))
    else:
        print(f"Missing in {env_path.name}: {', '.join(diff.missing_in_env) or 'none'}")
        print(f"Extra in {env_path.name}: {', '.join(diff.extra_in_env) or 'none'}")
        print(f"Empty in {env_path.name}: {', '.join(diff.empty_in_env) or 'none'}")

    if diff.missing_in_env or (args.strict and (diff.extra_in_env or diff.empty_in_env)):
        return 1
    return 0


def _cmd_scan_secrets(args: argparse.Namespace) -> int:
    """Execute the 'scan-secrets' subcommand."""
    target = Path(args.file)
    if not target.exists():
        print(f"Error: file not found: {target}", file=sys.stderr)
        return 2

    findings = scan_for_secrets(target)
    if args.json:
        print(json.dumps({"findings": [f.to_dict() for f in findings]}, indent=2))
    else:
        print(_format_findings(findings))

    has_errors = any(f.severity == "error" for f in findings)
    has_warn = any(f.severity in ("error", "warning") for f in findings)
    if args.strict:
        return 1 if has_warn else 0
    return 1 if has_errors else 0


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="envguard",
        description="Audit .env files, catch leaked secrets, and check .env.example parity.",
    )
    parser.add_argument("--version", action="version", version=f"envguard {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    check_p = subparsers.add_parser("check", help="Run full audit on a .env file.")
    check_p.add_argument("--env", default=".env", help="Path to .env file (default: .env)")
    check_p.add_argument("--example", default=None, help="Optional path to .env.example")
    check_p.add_argument("--gitignore", default=None, help="Optional path to .gitignore")
    check_p.add_argument("--strict", action="store_true", help="Exit 1 on warnings as well as errors")
    check_p.add_argument("--json", action="store_true", help="Output JSON report")
    check_p.set_defaults(func=_cmd_check)

    diff_p = subparsers.add_parser("diff", help="Compare keys in .env against .env.example.")
    diff_p.add_argument("--env", default=".env", help="Path to .env file (default: .env)")
    diff_p.add_argument("--example", default=".env.example", help="Path to .env.example (default: .env.example)")
    diff_p.add_argument("--strict", action="store_true", help="Exit 1 on extra or empty keys too")
    diff_p.add_argument("--json", action="store_true", help="Output JSON report")
    diff_p.set_defaults(func=_cmd_diff)

    scan_p = subparsers.add_parser("scan-secrets", help="Scan a file for leaked credentials.")
    scan_p.add_argument("file", help="Path to file to scan (e.g. .env.example)")
    scan_p.add_argument("--strict", action="store_true", help="Exit 1 on warnings as well as errors")
    scan_p.add_argument("--json", action="store_true", help="Output JSON report")
    scan_p.set_defaults(func=_cmd_scan_secrets)

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point returning process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
