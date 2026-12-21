# envguard

[![CI](https://github.com/anjalisrgi/envguard/actions/workflows/ci.yml/badge.svg)](https://github.com/anjalisrgi/envguard/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A lightweight, **zero-dependency** Python CLI and library to audit `.env` files, detect accidentally exposed API keys/secrets, verify `.env` vs `.env.example` parity, and generate safe templates before anything hits Git.

## Why `envguard` vs Existing Tools?

- **Why not `dotenv-linter` or `gitleaks` separately?** `dotenv-linter` checks syntax formatting without secret detection or safe example generation; Git history secret scanners miss `.env` vs `.env.example` schema drift and missing `.gitignore` entries. `envguard` combines **syntax + secret masking + schema parity + template generation** in one zero-dependency Python CLI.
- **Who should use it:** Python/backend teams, CI maintainers, and AI app builders sharing `.env.example` contracts cleanly without risking key leaks.

## Features

- **Secret detection (masked output):** Flags real-looking credentials for Anthropic, OpenAI, GitHub, AWS, Google Cloud, Stripe, Slack, and generic high-risk token prefixes while ignoring common placeholders (`changeme`, `your_api_key_here`, `<YOUR_KEY>`, etc.). Secret values are always masked in output.
- **Schema parity (`diff`):** Compares `.env` against `.env.example` to find missing required keys or undocumented extra keys.
- **Safe template generation (`generate-example`):** Turns an existing `.env` file into a clean `.env.example`, redacting secrets and sensitive keys (`*_KEY`, `*_SECRET`, `*_TOKEN`, `*PASSWORD*`, credentials-in-URLs) into placeholders while preserving safe defaults.
- **Syntax & hygiene checks:** Detects duplicate keys, malformed lines, unquoted values with inline `#` comments, empty values, and checks whether `.env` is ignored in `.gitignore`.
- **CI & pre-commit native:** Supports `--json`, `--format github` workflow annotations, `--strict`, multi-file scanning, `.pre-commit-hooks.yaml`, and a composite GitHub Action (`action.yml`).
- **Zero runtime dependencies:** Uses only the Python 3.10+ standard library.

## Installation

Install directly from the `v0.2.0` GitHub Release:

```bash
pip install git+https://github.com/anjalisrgi/envguard.git@v0.2.0
```

Or run without installing globally via `uvx`:

```bash
uvx --from git+https://github.com/anjalisrgi/envguard.git@v0.2.0 envguard --help
```

From a local checkout:

```bash
pip install -e .
```

## Quick Start (CLI)

### Run a full audit on `.env`
```bash
envguard check --env .env --example .env.example --gitignore .gitignore
```

### Compare `.env` against `.env.example`
```bash
envguard diff --env .env --example .env.example
```

### Scan one or more dotenv/example files for real-looking secrets
```bash
envguard scan-secrets .env.example .env.staging --strict --json
```

### Generate a redacted `.env.example` from `.env`
```bash
envguard generate-example --env .env --out .env.example
```

### Working Demo & CI Failure Output

Running `envguard check --env .env --example .env.example` catches leaked secrets alongside missing or undocumented keys while masking secret values:

```text
[ERROR] (line 1) SECRET_OPENAI_KEY: Potential OpenAI API key detected in 'OPENAI_API_KEY' (sk-pro...3456).
[ERROR] (global) MISSING_REQUIRED_KEY: Key 'DATABASE_URL' is defined in .env.example but missing from .env.
[WARNING] (global) UNDOCUMENTED_KEY: Key 'DEBUG' exists in .env but is not documented in .env.example.
```

Sample CI workflow annotation output (`envguard check --format github`):

```text
::error file=.env,line=1::[SECRET_GITHUB_TOKEN] Potential GitHub personal access token detected in 'GITHUB_TOKEN' (ghp_12...1234).
::error file=.env::[MISSING_REQUIRED_KEY] Key 'DATABASE_URL' is defined in .env.example but missing from .env.
```

### Docker Integration Example

Validate production environment files in a lightweight CI container before starting Docker Compose services:

```dockerfile
FROM python:3.12-slim
RUN pip install --no-cache-dir git+https://github.com/anjalisrgi/envguard.git@v0.2.0
WORKDIR /app
COPY .env.example .gitignore ./
```

```bash
docker run --rm -v "$PWD:/app:ro" my-envguard-image envguard check --env .env --example .env.example --strict
```

## Architecture

```mermaid
flowchart LR
    CLI["cli.py (check / diff / scan-secrets / generate-example)"] --> PARSER["parser.py (syntax, duplicate keys, quotes, inline comments)"]
    PARSER --> RULES["rules.py (secret patterns, entropy/prefix checks, .gitignore & parity diff)"]
    RULES --> REPORT["AuditReport (masked findings, text / json / github annotations)"]
```

## Design Decisions & Limitations

- **Zero runtime dependencies:** Uses Python 3.10+ standard library only so CI and pre-commit hooks run with fast cold start and zero supply-chain bloat.
- **Pattern + placeholder filtering:** Built-in detectors cover common provider prefixes while ignoring explicit placeholders (`changeme`, `your_api_key_here`, `<YOUR_KEY>`); project-specific internal token formats that don't match known prefixes or `*KEY`/`*SECRET`/`*TOKEN` heuristics are out of scope unless flagged via schema parity.
- **Masked output by default:** Secret values are truncated (`prefix...suffix`) across terminal, JSON, and GitHub workflow outputs to prevent log re-exposure.

## Performance & Test Coverage

Measured locally on Python 3.12.10 (Windows 11) with `pytest --cov=envguard`:

| Metric | Measured Result |
|---|---|
| Unit test suite | **19 passed in 1.37s** |
| Statement coverage (`src/envguard`) | **89%** (`379` stmts — `parser.py` 99%, `rules.py` 94%, `cli.py` 78%) |
| 500-key `.env` full audit | **65.56 ms** |
| 500 non-secret synthetic config entries | **0 false positives** in **0.84 ms** |

```bash
pytest --cov=envguard --cov-report=term-missing -q
```

## Pre-commit Hook

Add to `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/anjalisrgi/envguard
    rev: v0.2.0
    hooks:
      - id: envguard-scan-secrets
```

## GitHub Actions

Run directly in any workflow:

```yaml
- uses: anjalisrgi/envguard@v0.2.0
  with:
    mode: scan-secrets
    files: .env.example
    strict: "true"
```

## Python Library Usage

```python
from pathlib import Path
from envguard import audit_env, diff_env_files, generate_example, scan_for_secrets

report = audit_env(
    env_path=Path(".env"),
    example_path=Path(".env.example"),
    gitignore_path=Path(".gitignore"),
)

for finding in report.findings:
    print(f"[{finding.severity}] line {finding.line}: {finding.code} - {finding.message}")

template_text = generate_example(Path(".env"))
```

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

## License

MIT License — see [LICENSE](LICENSE) for details.
