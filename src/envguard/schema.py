"""Typed environment configuration schema loader and validator (zero-dependency)."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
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
_BLOCK_SCALAR_HEADERS = frozenset({"|", "|-", "|+", ">", ">-", ">+"})


@dataclass(frozen=True)
class VariableSchema:
    """Validation specification for a single environment variable."""

    name: str
    required: bool = False
    var_type: str = "string"
    minimum: Decimal | float | int | None = None
    maximum: Decimal | float | int | None = None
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


def _to_exact_decimal(value: Any, label: str = "value") -> Decimal:
    """Convert non-boolean numeric value to a finite ``Decimal`` without float rounding."""
    if isinstance(value, bool):
        raise ValueError(f"{label} must be a numeric value, got boolean.")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"{label} must be a finite number.")
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{label} must be a finite number.")
        return Decimal(str(value))
    if isinstance(value, str):
        try:
            dec = Decimal(value.strip())
        except InvalidOperation as exc:
            raise ValueError(f"{label} must be a valid number, got {value!r}.") from exc
        if not dec.is_finite():
            raise ValueError(f"{label} must be a finite number.")
        return dec
    raise ValueError(f"{label} must be a numeric value, got {type(value).__name__}.")


def _format_decimal(value: Decimal | float | int) -> str:
    dec = _to_exact_decimal(value, "bound")
    if dec == dec.to_integral_value():
        return str(int(dec))
    return format(dec.normalize(), "f")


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


def _reject_unsupported_yaml_value(raw: str, lineno: int) -> None:
    text = raw.strip()
    if not text:
        return
    if text[0] in ("'", '"'):
        if len(text) < 2 or text[-1] != text[0]:
            raise ValueError(f"Line {lineno}: unclosed quoted scalar in schema YAML.")
        return
    if text.startswith(("&", "*", "!")):
        raise ValueError(
            f"Line {lineno}: unsupported YAML anchor, alias, or tag syntax near {text!r}."
        )
    if text in _BLOCK_SCALAR_HEADERS or (
        len(text) > 1 and text[0] in ("|", ">") and text[1] in (" ", "-", "+", "1", "2", "3", "4", "5", "6", "7", "8", "9")
    ):
        raise ValueError(f"Line {lineno}: unsupported YAML multiline block scalar near {text!r}.")
    if text.startswith("{"):
        raise ValueError(f"Line {lineno}: unsupported inline YAML flow mapping near {text!r}.")
    if text.startswith("[") and not text.endswith("]"):
        raise ValueError(f"Line {lineno}: unclosed inline list in schema YAML.")


def _parse_scalar(raw: str, lineno: int = 0) -> Any:
    text = raw.strip()
    if not text:
        return ""
    if text[0] in ('"', "'"):
        if len(text) >= 2 and text[-1] == text[0]:
            return text[1:-1]
        raise ValueError(f"Line {lineno}: unclosed quoted scalar in schema YAML.")
    _reject_unsupported_yaml_value(text, lineno)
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
        return [_parse_scalar(part, lineno=lineno) for part in _split_inline_list(inner, lineno=lineno)]
    if _INT_RE.match(text):
        return int(text)
    try:
        num = float(text)
        if math.isfinite(num):
            return num
    except ValueError:
        pass
    return text


def _split_inline_list(text: str, lineno: int = 0) -> list[str]:
    items: list[str] = []
    cur: list[str] = []
    in_single = False
    in_double = False
    for idx, ch in enumerate(text):
        if ch == "'" and not in_double:
            in_single = not in_single
            cur.append(ch)
        elif ch == '"' and not in_single and (idx == 0 or text[idx - 1] != "\\"):
            in_double = not in_double
            cur.append(ch)
        elif ch == "," and not in_single and not in_double:
            items.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if in_single or in_double:
        raise ValueError(f"Line {lineno}: unclosed quote inside inline list.")
    if cur:
        items.append("".join(cur).strip())
    return items


def _split_yaml_key_val(content: str, lineno: int = 0) -> tuple[str, str]:
    in_single = False
    in_double = False
    for idx, ch in enumerate(content):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single and (idx == 0 or content[idx - 1] != "\\"):
            in_double = not in_double
        elif ch == ":" and not in_single and not in_double:
            if idx + 1 == len(content) or content[idx + 1].isspace():
                raw_key = content[:idx].strip()
                if raw_key and raw_key[0] in ("&", "*", "!", "{", "["):
                    raise ValueError(
                        f"Line {lineno}: unsupported YAML syntax in mapping key {raw_key!r}."
                    )
                if raw_key.startswith(('"', "'")):
                    if len(raw_key) < 2 or raw_key[-1] != raw_key[0]:
                        raise ValueError(f"Line {lineno}: unclosed quote in mapping key.")
                    raw_key = raw_key[1:-1]
                return raw_key, content[idx + 1 :].strip()
    raise ValueError(f"Line {lineno}: expected 'key: value' mapping entry, got: {content!r}")


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    mapping: dict[str, Any] = {}
    for key, value in pairs:
        if key in mapping:
            raise ValueError(f"Duplicate key '{key}' in JSON schema.")
        mapping[key] = value
    return mapping


def _parse_minimal_yaml(text: str) -> Any:
    """Parse indentation-based YAML subset strictly (rejects duplicates and unsupported YAML features)."""
    raw_lines: list[tuple[int, int, str]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped_comment = _strip_yaml_comment(line.rstrip("\r"))
        if not stripped_comment.strip():
            continue
        indent = len(stripped_comment) - len(stripped_comment.lstrip(" "))
        if "\t" in stripped_comment[:indent]:
            raise ValueError(f"Line {lineno}: tabs are not supported for indentation in schema YAML.")
        content = stripped_comment.strip()
        if content in ("---", "...") or content.startswith("--- "):
            raise ValueError(f"Line {lineno}: unsupported multi-document YAML marker {content!r}.")
        raw_lines.append((lineno, indent, content))

    if not raw_lines:
        return {}

    def _parse_block(idx: int, min_indent: int) -> tuple[Any, int]:
        first_lineno, indent, first = raw_lines[idx]
        if first.startswith("- ") or first == "-":
            items: list[Any] = []
            while idx < len(raw_lines):
                cur_lineno, cur_indent, cur = raw_lines[idx]
                if cur_indent < min_indent or (
                    cur_indent == min_indent and not (cur.startswith("- ") or cur == "-")
                ):
                    break
                if cur_indent != indent:
                    raise ValueError(f"Line {cur_lineno}: unexpected list indentation near {cur!r}.")
                rest = cur[1:].strip() if len(cur) > 1 else ""
                idx += 1
                if rest:
                    items.append(_parse_scalar(rest, lineno=cur_lineno))
                elif idx < len(raw_lines) and raw_lines[idx][1] > indent:
                    nested, idx = _parse_block(idx, raw_lines[idx][1])
                    items.append(nested)
                else:
                    items.append(None)
            return items, idx

        mapping: dict[str, Any] = {}
        while idx < len(raw_lines):
            cur_lineno, cur_indent, cur = raw_lines[idx]
            if cur_indent < indent:
                break
            if cur_indent > indent:
                raise ValueError(f"Line {cur_lineno}: unexpected indentation near {cur!r}.")
            if cur.startswith("- ") or cur == "-":
                break
            key, rest = _split_yaml_key_val(cur, lineno=cur_lineno)
            if key in mapping:
                raise ValueError(f"Line {cur_lineno}: duplicate key '{key}' in schema YAML.")
            idx += 1
            if rest:
                _reject_unsupported_yaml_value(rest, cur_lineno)
                mapping[key] = _parse_scalar(rest, lineno=cur_lineno)
            elif idx < len(raw_lines) and raw_lines[idx][1] > indent:
                child, idx = _parse_block(idx, raw_lines[idx][1])
                mapping[key] = child
            else:
                mapping[key] = {}
        return mapping, idx

    parsed, next_idx = _parse_block(0, raw_lines[0][1])
    if next_idx != len(raw_lines):
        bad_lineno, _, bad_content = raw_lines[next_idx]
        raise ValueError(f"Line {bad_lineno}: unexpected trailing schema content near {bad_content!r}.")
    return parsed


def load_env_schema(path: Path) -> EnvSchema:
    """Load and strictly validate a JSON or YAML typed configuration schema file."""
    text = path.read_text(encoding="utf-8-sig")
    if path.suffix.lower() == ".json":
        raw = json.loads(text, object_pairs_hook=_reject_duplicate_json_keys)
    else:
        stripped = text.lstrip()
        if stripped.startswith("{"):
            raw = json.loads(text, object_pairs_hook=_reject_duplicate_json_keys)
        else:
            raw = _parse_minimal_yaml(text)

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

        raw_req = spec.get("required", False)
        if not isinstance(raw_req, bool):
            raise ValueError(f"'required' for '{var_name}' must be a boolean.")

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
            try:
                re.compile(pattern)
            except re.error as exc:
                raise ValueError(f"Invalid regex pattern for '{var_name}': {exc}") from exc

        minimum = (
            _to_exact_decimal(spec["minimum"], f"'minimum' for '{var_name}'")
            if spec.get("minimum") is not None
            else None
        )
        maximum = (
            _to_exact_decimal(spec["maximum"], f"'maximum' for '{var_name}'")
            if spec.get("maximum") is not None
            else None
        )
        if minimum is not None and maximum is not None and minimum > maximum:
            raise ValueError(
                f"Invalid bounds for '{var_name}': minimum ({_format_decimal(minimum)}) "
                f"> maximum ({_format_decimal(maximum)})."
            )

        min_length_raw = spec.get("min_length")
        max_length_raw = spec.get("max_length")
        for label, raw_len in (("min_length", min_length_raw), ("max_length", max_length_raw)):
            if raw_len is not None:
                if isinstance(raw_len, bool) or not isinstance(raw_len, int):
                    raise ValueError(f"'{label}' for '{var_name}' must be a non-negative integer.")
                if raw_len < 0:
                    raise ValueError(f"'{label}' for '{var_name}' cannot be negative.")
        if min_length_raw is not None and max_length_raw is not None and min_length_raw > max_length_raw:
            raise ValueError(
                f"Invalid length bounds for '{var_name}': min_length ({min_length_raw}) "
                f"> max_length ({max_length_raw})."
            )

        allowed_raw = spec.get("allowed")
        if allowed_raw is not None and not isinstance(allowed_raw, list):
            raise ValueError(f"'allowed' for '{var_name}' must be a list.")
        allowed = tuple(allowed_raw) if allowed_raw is not None else None

        schemes_raw = spec.get("schemes")
        if schemes_raw is not None and not isinstance(schemes_raw, list):
            raise ValueError(f"'schemes' for '{var_name}' must be a list.")
        schemes = tuple(str(s).lower() for s in schemes_raw) if schemes_raw is not None else None

        variables[str(var_name)] = VariableSchema(
            name=str(var_name),
            required=raw_req,
            var_type=var_type,
            minimum=minimum,
            maximum=maximum,
            min_length=min_length_raw,
            max_length=max_length_raw,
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
            dec = Decimal(val)
        except InvalidOperation:
            return None, "expected numeric value"
        if not dec.is_finite():
            return None, "expected finite numeric value"
        return dec, None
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
    if spec.var_type in ("integer", "port"):
        target = int(typed_val)
        for item in spec.allowed:
            if isinstance(item, bool):
                continue
            if isinstance(item, int):
                if target == item:
                    return True
                continue
            try:
                dec = _to_exact_decimal(item)
                if dec == dec.to_integral_value() and int(dec) == target:
                    return True
            except ValueError:
                continue
        return False
    if spec.var_type == "number":
        target_dec = _to_exact_decimal(typed_val)
        for item in spec.allowed:
            if isinstance(item, bool):
                continue
            try:
                if target_dec == _to_exact_decimal(item):
                    return True
            except ValueError:
                continue
        return False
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
            numeric = Decimal(typed_val) if isinstance(typed_val, int) else _to_exact_decimal(typed_val)
            if spec.minimum is not None:
                min_dec = _to_exact_decimal(spec.minimum, "minimum")
                if numeric < min_dec:
                    findings.append(
                        Finding(
                            code="SCHEMA_OUT_OF_RANGE",
                            severity="error",
                            message=(
                                f"Variable '{key}'{env_label} must be >= {_format_decimal(min_dec)}."
                            ),
                            line=entry.line,
                            key=key,
                        )
                    )
            if spec.maximum is not None:
                max_dec = _to_exact_decimal(spec.maximum, "maximum")
                if numeric > max_dec:
                    findings.append(
                        Finding(
                            code="SCHEMA_OUT_OF_RANGE",
                            severity="error",
                            message=(
                                f"Variable '{key}'{env_label} must be <= {_format_decimal(max_dec)}."
                            ),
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
