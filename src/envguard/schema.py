"""Typed environment configuration schema loader and validator (zero-dependency)."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlsplit

from envguard.parser import Finding, ParseResult

_SUPPORTED_TYPES = frozenset({"string", "integer", "number", "boolean", "url", "port"})
_INT_RE = re.compile(r"^[+-]?\d+$")
_BOOL_TRUE = frozenset({"true", "1", "yes", "on"})
_BOOL_FALSE = frozenset({"false", "0", "no", "off"})


@dataclass(frozen=True)
class VariableSchema:
    """Validation specification for a single environment variable."""

    name: str
    required: bool = False
    var_type: str = "string"
    minimum: float | None = None
    maximum: float | None = None
    min_length: int | None = None
    max_length: int | None = None
    pattern: str | None = None
    allowed: tuple[Any, ...] | None = None
    schemes: tuple[str, ...] | None = None


@dataclass(frozen=True)
class EnvSchema:
    """Typed schema specification for a target deployment environment."""

    environment: str | None = None
    allow_extra: bool = True
    variables: dict[str, VariableSchema] = field(default_factory=dict)


def _strip_yaml_comment(line: str) -> str:
    in_single = False
    in_double = False
    for idx, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single and (idx == 0 or line[idx - 1] != "\\"):
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
                return line[:idx]
    return line


def _parse_scalar(raw: str) -> Any:
    text = raw.strip()
    if not text:
        return ""
    if (text.startswith('"') and text.endswith('"') and len(text) >= 2) or (
        text.startswith("'") and text.endswith("'") and len(text) >= 2
    ):
        return text[1:-1]
    lowered = text.lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    if lowered in ("null", "~"):
        return None
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(part) for part in _split_inline_list(inner)]
    if _INT_RE.match(text):
        return int(text)
    try:
        num = float(text)
        if math.isfinite(num):
            return num
    except ValueError:
        pass
    return text


def _split_inline_list(text: str) -> list[str]:
    items: list[str] = []
    cur: list[str] = []
    in_single = False
    in_double = False
    for ch in text:
        if ch == "'" and not in_double:
            in_single = not in_single
            cur.append(ch)
        elif ch == '"' and not in_single:
            in_double = not in_double
            cur.append(ch)
        elif ch == "," and not in_single and not in_double:
            items.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        items.append("".join(cur).strip())
    return items


def _split_yaml_key_val(content: str) -> tuple[str, str]:
    in_single = False
    in_double = False
    for idx, ch in enumerate(content):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            if idx + 1 == len(content) or content[idx + 1].isspace():
                return content[:idx].strip().strip("\"'"), content[idx + 1 :].strip()
    raise ValueError(f"Expected 'key: value' mapping entry, got: {content!r}")


def _parse_minimal_yaml(text: str) -> Any:
    """Parse indentation-based YAML subset (dicts, block/inline lists, scalars)."""
    raw_lines: list[tuple[int, str]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped_comment = _strip_yaml_comment(line.rstrip("\r"))
        if not stripped_comment.strip():
            continue
        indent = len(stripped_comment) - len(stripped_comment.lstrip(" "))
        if "\t" in stripped_comment[:indent]:
            raise ValueError(f"Line {lineno}: tabs are not supported for indentation in schema YAML.")
        raw_lines.append((indent, stripped_comment.strip()))

    if not raw_lines:
        return {}

    def _parse_block(idx: int, min_indent: int) -> tuple[Any, int]:
        indent, first = raw_lines[idx]
        if first.startswith("- ") or first == "-":
            items: list[Any] = []
            while idx < len(raw_lines):
                cur_indent, cur = raw_lines[idx]
                if cur_indent < min_indent or (cur_indent == min_indent and not (cur.startswith("- ") or cur == "-")):
                    break
                if cur_indent != indent:
                    break
                rest = cur[1:].strip() if len(cur) > 1 else ""
                idx += 1
                if rest:
                    items.append(_parse_scalar(rest))
                elif idx < len(raw_lines) and raw_lines[idx][0] > indent:
                    nested, idx = _parse_block(idx, raw_lines[idx][0])
                    items.append(nested)
                else:
                    items.append(None)
            return items, idx

        mapping: dict[str, Any] = {}
        while idx < len(raw_lines):
            cur_indent, cur = raw_lines[idx]
            if cur_indent < indent:
                break
            if cur_indent > indent:
                raise ValueError(f"Unexpected indentation near {cur!r}.")
            if cur.startswith("- "):
                break
            key, rest = _split_yaml_key_val(cur)
            idx += 1
            if rest:
                mapping[key] = _parse_scalar(rest)
            elif idx < len(raw_lines) and raw_lines[idx][0] > indent:
                child, idx = _parse_block(idx, raw_lines[idx][0])
                mapping[key] = child
            else:
                mapping[key] = {}
        return mapping, idx

    parsed, next_idx = _parse_block(0, raw_lines[0][0])
    if next_idx != len(raw_lines):
        raise ValueError(f"Unexpected trailing schema content near {raw_lines[next_idx][1]!r}.")
    return parsed


def load_env_schema(path: Path) -> EnvSchema:
    """Load a JSON or YAML typed configuration schema file."""
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        raw = json.loads(text)
    else:
        stripped = text.lstrip()
        raw = json.loads(text) if stripped.startswith("{") else _parse_minimal_yaml(text)

    if not isinstance(raw, dict):
        raise ValueError(f"Schema root must be an object/mapping in {path}.")

    environment = raw.get("environment")
    if environment is not None and not isinstance(environment, str):
        raise ValueError("'environment' must be a string when specified.")

    allow_extra = raw.get("allow_extra", True)
    if not isinstance(allow_extra, bool):
        raise ValueError("'allow_extra' must be a boolean.")

    raw_vars = raw.get("variables")
    if raw_vars is None:
        raw_vars = {}
    if not isinstance(raw_vars, dict):
        raise ValueError("'variables' must be a mapping of variable names to rule objects.")

    variables: dict[str, VariableSchema] = {}
    for var_name, spec in raw_vars.items():
        if not isinstance(spec, dict):
            raise ValueError(f"Rule spec for '{var_name}' must be an object/mapping.")
        var_type = str(spec.get("type", "string")).lower()
        if var_type not in _SUPPORTED_TYPES:
            raise ValueError(
                f"Unsupported type {var_type!r} for '{var_name}'. "
                f"Supported: {', '.join(sorted(_SUPPORTED_TYPES))}."
            )
        pattern = spec.get("pattern")
        if pattern is not None:
            if not isinstance(pattern, str):
                raise ValueError(f"'pattern' for '{var_name}' must be a regex string.")
            re.compile(pattern)

        allowed_raw = spec.get("allowed")
        allowed = tuple(allowed_raw) if isinstance(allowed_raw, list) else None
        schemes_raw = spec.get("schemes")
        schemes = tuple(str(s).lower() for s in schemes_raw) if isinstance(schemes_raw, list) else None

        variables[str(var_name)] = VariableSchema(
            name=str(var_name),
            required=bool(spec.get("required", False)),
            var_type=var_type,
            minimum=float(spec["minimum"]) if spec.get("minimum") is not None else None,
            maximum=float(spec["maximum"]) if spec.get("maximum") is not None else None,
            min_length=int(spec["min_length"]) if spec.get("min_length") is not None else None,
            max_length=int(spec["max_length"]) if spec.get("max_length") is not None else None,
            pattern=pattern,
            allowed=allowed,
            schemes=schemes,
        )

    return EnvSchema(environment=environment, allow_extra=allow_extra, variables=variables)


def _coerce_value(raw_val: str, spec: VariableSchema) -> tuple[Any, str | None]:
    val = raw_val.strip()
    if spec.var_type == "string":
        return raw_val, None
    if spec.var_type in ("integer", "port"):
        if not _INT_RE.match(val):
            return None, "expected integer"
        num = int(val)
        if spec.var_type == "port" and not (1 <= num <= 65535):
            return None, "expected TCP/UDP port in range 1..65535"
        return num, None
    if spec.var_type == "number":
        lowered = val.lower()
        if lowered in _BOOL_TRUE or lowered in _BOOL_FALSE:
            return None, "expected numeric value"
        try:
            num = float(val)
        except ValueError:
            return None, "expected numeric value"
        if not math.isfinite(num):
            return None, "expected finite numeric value"
        return num, None
    if spec.var_type == "boolean":
        lowered = val.lower()
        if lowered in _BOOL_TRUE:
            return True, None
        if lowered in _BOOL_FALSE:
            return False, None
        return None, "expected boolean (true/false/1/0/yes/no)"
    if spec.var_type == "url":
        parts = urlsplit(val)
        if not parts.scheme or not re.match(r"^[A-Za-z][A-Za-z0-9+.-]*$", parts.scheme):
            return None, "expected valid URL with scheme (e.g. https:// or postgres://)"
        scheme = parts.scheme.lower()
        if spec.schemes is not None and scheme not in spec.schemes:
            return None, f"URL scheme '{scheme}' not in allowed schemes {list(spec.schemes)!r}"
        if scheme not in ("file", "sqlite") and not parts.netloc:
            return None, "expected URL with host/authority component"
        if scheme in ("file", "sqlite") and not (parts.netloc or parts.path):
            return None, "expected URL with target path"
        return val, None
    return raw_val, None


def _matches_allowed(typed_val: Any, spec: VariableSchema) -> bool:
    assert spec.allowed is not None
    if spec.var_type == "boolean":
        normalized: list[bool] = []
        for item in spec.allowed:
            if isinstance(item, bool):
                normalized.append(item)
            elif str(item).strip().lower() in _BOOL_TRUE:
                normalized.append(True)
            elif str(item).strip().lower() in _BOOL_FALSE:
                normalized.append(False)
        return typed_val in normalized
    if spec.var_type in ("integer", "number", "port"):
        numeric_allowed: list[float] = []
        for item in spec.allowed:
            if not isinstance(item, bool):
                try:
                    numeric_allowed.append(float(item))
                    continue
                except (TypeError, ValueError):
                    pass
        return float(typed_val) in numeric_allowed
    return typed_val in spec.allowed or str(typed_val) in [str(x) for x in spec.allowed]


def validate_against_schema(parsed: ParseResult, schema: EnvSchema) -> list[Finding]:
    """Validate parsed dotenv entries against a typed ``EnvSchema``.

    Error messages intentionally never echo raw values so credentials cannot leak.
    """
    findings: list[Finding] = []
    env_label = f" for environment '{schema.environment}'" if schema.environment else ""

    for key, spec in schema.variables.items():
        entry = parsed.entries.get(key)
        if entry is None or not entry.value.strip():
            if spec.required:
                findings.append(
                    Finding(
                        code="SCHEMA_MISSING_REQUIRED",
                        severity="error",
                        message=f"Required variable '{key}'{env_label} is missing or empty.",
                        line=entry.line if entry is not None else 0,
                        key=key,
                    )
                )
            continue

        typed_val, type_err = _coerce_value(entry.value, spec)
        if type_err is not None:
            findings.append(
                Finding(
                    code="SCHEMA_INVALID_TYPE",
                    severity="error",
                    message=f"Variable '{key}'{env_label} failed type check ({spec.var_type}): {type_err}.",
                    line=entry.line,
                    key=key,
                )
            )
            continue

        if spec.var_type in ("integer", "number", "port"):
            numeric = float(typed_val)
            if spec.minimum is not None and numeric < spec.minimum:
                findings.append(
                    Finding(
                        code="SCHEMA_OUT_OF_RANGE",
                        severity="error",
                        message=f"Variable '{key}'{env_label} must be >= {spec.minimum:g}.",
                        line=entry.line,
                        key=key,
                    )
                )
            if spec.maximum is not None and numeric > spec.maximum:
                findings.append(
                    Finding(
                        code="SCHEMA_OUT_OF_RANGE",
                        severity="error",
                        message=f"Variable '{key}'{env_label} must be <= {spec.maximum:g}.",
                        line=entry.line,
                        key=key,
                    )
                )

        if spec.min_length is not None and len(entry.value) < spec.min_length:
            findings.append(
                Finding(
                    code="SCHEMA_INVALID_LENGTH",
                    severity="error",
                    message=f"Variable '{key}'{env_label} length must be >= {spec.min_length}.",
                    line=entry.line,
                    key=key,
                )
            )
        if spec.max_length is not None and len(entry.value) > spec.max_length:
            findings.append(
                Finding(
                    code="SCHEMA_INVALID_LENGTH",
                    severity="error",
                    message=f"Variable '{key}'{env_label} length must be <= {spec.max_length}.",
                    line=entry.line,
                    key=key,
                )
            )

        if spec.pattern is not None and re.search(spec.pattern, entry.value) is None:
            findings.append(
                Finding(
                    code="SCHEMA_PATTERN_MISMATCH",
                    severity="error",
                    message=f"Variable '{key}'{env_label} does not match pattern /{spec.pattern}/.",
                    line=entry.line,
                    key=key,
                )
            )

        if spec.allowed is not None and not _matches_allowed(typed_val, spec):
            findings.append(
                Finding(
                    code="SCHEMA_DISALLOWED_VALUE",
                    severity="error",
                    message=f"Variable '{key}'{env_label} must be one of {list(spec.allowed)!r}.",
                    line=entry.line,
                    key=key,
                )
            )

    if not schema.allow_extra:
        for entry in parsed.ordered_entries:
            if entry.key not in schema.variables:
                findings.append(
                    Finding(
                        code="SCHEMA_UNEXPECTED_KEY",
                        severity="error",
                        message=f"Variable '{entry.key}'{env_label} is not declared in schema.",
                        line=entry.line,
                        key=entry.key,
                    )
                )

    return findings
