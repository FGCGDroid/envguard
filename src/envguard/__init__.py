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
from envguard.schema import (
    EnvSchema,
    VariableSchema,
    load_env_schema,
    validate_against_schema,
)

__all__ = [
    "AuditReport",
    "DiffResult",
    "EnvEntry",
    "EnvSchema",
    "Finding",
    "ParseResult",
    "VariableSchema",
    "audit_env",
    "diff_env_files",
    "generate_example",
    "is_env_gitignored",
    "load_env_schema",
    "mask_secret",
    "parse_env_file",
    "parse_env_text",
    "scan_for_secrets",
    "validate_against_schema",
]

__version__ = "0.3.0"
