# Changelog

All notable changes to `envguard` are documented in this file.

## [Unreleased]

### Added
- Multiline single- and double-quoted `.env` value parsing in `envguard.parser` (e.g. PEM certificates and formatted JSON strings).
- False-positive placeholder regression tests, Docker/CI examples, `SECURITY.md`, and PR template.

## [0.2.0] - 2026-12-17

### Added
- Secret scanning with masked output, `.env` vs `.env.example` parity diff, `generate-example`, pre-commit hook, and GitHub Action (`action.yml`).
