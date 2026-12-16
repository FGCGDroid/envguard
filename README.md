# envguard

A lightweight, **zero-dependency** Python CLI and library to audit `.env` files, detect accidentally exposed API keys/secrets, verify `.env` vs `.env.example` parity, and catch common configuration issues before they hit Git.

## Features

- **Secret detection (masked output):** Flags real-looking credentials for Anthropic, OpenAI, GitHub, AWS, Google Cloud, Stripe, Slack, and generic high-risk token prefixes while ignoring common placeholders (`changeme`, `your_api_key_here`, `<YOUR_KEY>`, etc.). Secret values are always masked in output.
- **Schema parity (`diff`):** Compares `.env` against `.env.example` to find missing required keys or undocumented extra keys.
- **Syntax & hygiene checks:** Detects duplicate keys, malformed lines, unquoted values with inline `#` comments, empty values, and checks whether `.env` is ignored in `.gitignore`.
- **CI-friendly:** Supports `--json` output and `--strict` mode (non-zero exit code on warnings/errors).
- **Zero runtime dependencies:** Uses only the Python 3.10+ standard library.

## Installation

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

### Scan any dotenv or example file for real-looking secrets
```bash
envguard scan-secrets .env.example --json
```

## Python Library Usage

```python
from pathlib import Path
from envguard import audit_env, diff_env_files, scan_for_secrets

report = audit_env(
    env_path=Path(".env"),
    example_path=Path(".env.example"),
    gitignore_path=Path(".gitignore"),
)

for finding in report.findings:
    print(f"[{finding.severity}] line {finding.line}: {finding.code} - {finding.message}")
```

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

## License

MIT License — see [LICENSE](LICENSE) for details.
