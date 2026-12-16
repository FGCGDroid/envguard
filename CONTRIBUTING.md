# Contributing to envguard

Thank you for your interest in contributing to `envguard`!

## Local Setup

1. Fork the repository and clone your fork:
   ```bash
   git clone https://github.com/anjalisrgi/envguard.git
   cd envguard
   ```
2. Create and activate a virtual environment (Python 3.10+):
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .venv\Scripts\Activate.ps1
   # macOS/Linux:
   source .venv/bin/activate
   ```
3. Install in editable mode:
   ```bash
   pip install -e ".[dev]"
   ```

## Running Tests

`envguard` tests use the standard library `unittest` module and are also compatible with `pytest`:

```bash
python -m unittest discover -s tests -v
```

## Pull Request Guidelines

- Keep runtime dependencies at zero (Python standard library only).
- Add unit tests for any new rule, parser fix, or CLI flag.
- Never print unmasked secret values in CLI output, logs, or error messages.
- Link related issues in your PR description (`Fixes #<issue>`).
