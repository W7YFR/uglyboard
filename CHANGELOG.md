# Changelog

What each release of uglyboard changes, newest first. The Development group
lists changes to the build, CI and tooling, which change nothing in the tool.
Unreleased lists changes merged to main that no version holds yet. The next
release carries them.

## Unreleased

### Development

- CI uses `actions/checkout` v7 and `actions/setup-python` v7.

## v0.1.0 — 2026-11-28

### Development

- The first version: the `uglyboard` command with `--version` and `--help`, the release scripts behind `make bump`, `make pr` and `make release`, and CI that lints and tests every pull request.
