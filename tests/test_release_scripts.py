from pathlib import Path

import pytest
from changelog import added, entry, stamp, unreleased, verify_entry
from pr import title
from version import (
    branch_from_merge,
    bump,
    decide,
    level_for,
    lock_with_version,
    read_version,
    ships,
    touched_paths,
    verify_bump,
    with_version,
)

ROOT = Path(__file__).resolve().parent.parent

LOG = """# Changelog

Intro.

## Unreleased

### Added

- A thing.

## v0.1.0 — 2026-11-28

### Added

- The first thing.
"""


def test_branch_from_merge_reads_every_shape():
    assert branch_from_merge("Merge branch 'feat/foo'") == "feat/foo"
    assert branch_from_merge("Merge branch 'feat/foo' into main") == "feat/foo"
    assert branch_from_merge("Merge 'fix/bar'") == "fix/bar"
    assert branch_from_merge("Merge remote-tracking branch 'origin/feat/foo'") == "feat/foo"
    assert branch_from_merge("Merge pull request #7 from w7yfr/feat/foo") == "feat/foo"
    assert branch_from_merge("Merge branch 'chore/vendor/feat/x'") == "chore/vendor/feat/x"
    assert branch_from_merge("feat: no merge") is None


def test_levels():
    assert level_for("feat/foo", 0) == "minor"
    assert level_for("fix: bar", 0) == "patch"
    assert level_for("feat!/foo", 0) == "minor"
    assert level_for("feat!/foo", 1) == "major"
    assert level_for("weird/foo", 0) == "patch"
    assert level_for("wip", 0) is None


def test_bump_resets_lower_fields():
    assert bump("0.1.7", "minor") == "0.2.0"
    assert bump("0.1.7", "patch") == "0.1.8"
    assert bump("0.1.7", "major") == "1.0.0"


def test_decide_takes_the_strongest_commit_when_the_branch_says_nothing():
    level, _ = decide("chore: tidy", merged=["chore: rename", "feat: zen mode", "chore: tidy"])
    assert level == "minor"


def test_decide_prefers_the_given_branch():
    assert decide("feat: x", branch="fix/y")[0] == "patch"


def test_verify_bump():
    assert verify_bump("0.1.0", "0.2.0", "minor")[0]
    assert verify_bump("0.1.0", "1.0.0", "minor")[0]
    assert not verify_bump("0.1.0", "0.1.1", "minor")[0]
    assert not verify_bump("0.1.0", "0.1.0", "patch")[0]


def test_ships_only_on_build_inputs():
    assert ships(["src/uglyboard/cli.py"])
    assert ships(["pyproject.toml"])
    assert not ships(["tests/test_cli.py", "README.md", "uv.lock", ".github/workflows/ci.yml"])


def test_touched_paths_skips_release_commits():
    log = "\0chore: release v0.2.0\npyproject.toml\n\0feat: x\nsrc/a.py\n"
    assert touched_paths(log) == ["src/a.py"]


def test_with_version_changes_one_line():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    out = with_version(text, "9.8.7")
    assert read_version(out) == "9.8.7"
    changed = [(a, b) for a, b in zip(text.split("\n"), out.split("\n"), strict=True) if a != b]
    assert len(changed) == 1
    assert changed[0][1] == 'version = "9.8.7"'


def test_lock_with_version_changes_only_this_package():
    text = (ROOT / "uv.lock").read_text(encoding="utf-8")
    out = lock_with_version(text, "9.8.7")
    changed = [(a, b) for a, b in zip(text.split("\n"), out.split("\n"), strict=True) if a != b]
    assert len(changed) == 1
    assert changed[0][1] == 'version = "9.8.7"'


def test_changelog_sections():
    assert unreleased(LOG) == "### Added\n\n- A thing."
    assert entry(LOG, "0.1.0") == "### Added\n\n- The first thing."
    assert entry(LOG, "0.2.0") is None


def test_stamp_moves_the_pending_entry():
    out = stamp(LOG, "0.2.0", "2026-12-01")
    assert unreleased(out) == ""
    assert entry(out, "0.2.0") == "### Added\n\n- A thing."
    assert entry(out, "0.1.0") == "### Added\n\n- The first thing."
    assert verify_entry(out, "0.2.0")[0]


def test_stamp_refuses_an_empty_entry():
    with pytest.raises(ValueError):
        stamp(stamp(LOG, "0.2.0", "2026-12-01"), "0.3.0", "2026-12-02")


def test_added_keeps_only_the_branch_lines():
    base = "### Development\n\n- Old line."
    head = "### Added\n\n- New thing.\n\n### Development\n\n- Old line.\n- New line."
    assert added(base, head) == "### Added\n\n- New thing.\n\n### Development\n\n- New line."


def test_pr_title():
    assert title("feat/live-server", "0.2.0") == "[FEAT] v0.2.0"
    assert title("chore/tidy-ci", None) == "[CHORE] Tidy Ci"
    assert title("dependabot/uv/pytest-9", None, "Pytest 9") == "[CHORE] Pytest 9"
