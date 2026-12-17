"""envguard: Zero-dependency dotenv auditor and secret scanner."""

from envguard.parser import EnvEntry, Finding, ParseResult, parse_env_file, parse_env_text
from envguard.rules import (
    AuditReport,
    DiffResult,
    audit_env,
    diff_env_files,
    generate_example,
    is_env_gitignored,
    mask_secret,
    scan_for_secrets,
)

__all__ = [
    "AuditReport",
    "DiffResult",
    "EnvEntry",
    "Finding",
    "ParseResult",
    "audit_env",
    "diff_env_files",
    "generate_example",
    "is_env_gitignored",
    "mask_secret",
    "parse_env_file",
    "parse_env_text",
    "scan_for_secrets",
]

__version__ = "0.2.0"
