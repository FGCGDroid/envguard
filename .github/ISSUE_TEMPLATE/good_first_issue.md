---
name: Good first issue / enhancement
about: Propose a new .env schema rule, secret pattern, or CLI diagnostic enhancement
title: ""
labels: ["good first issue", "help wanted"]
---

## Goal

Describe the secret rule, typed `.env` schema check, or parser improvement to add.

## Acceptance criteria

- Zero external runtime dependencies (Python 3.10+ stdlib only)
- Raw secret values must never appear unmasked in CLI output, logs, or exceptions
- Tests passing under `python -m unittest discover -s tests -v`
