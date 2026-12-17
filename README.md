# envguard

[![CI](https://github.com/anjalisrgi/envguard/actions/workflows/ci.yml/badge.svg)](https://github.com/anjalisrgi/envguard/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A lightweight, **zero-dependency** Python CLI and library to audit `.env` files, detect accidentally exposed API keys/secrets, verify `.env` vs `.env.example` parity, and generate safe templates before anything hits Git.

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
