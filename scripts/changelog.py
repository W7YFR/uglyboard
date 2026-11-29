"""CHANGELOG.md: the entry a branch adds, and the version it becomes.

A branch writes its entry under `## Unreleased`. `make bump` moves that text
under `## vX.Y.Z — YYYY-MM-DD` in the release commit, so the entry merges
with the version it describes. CI checks that the entry is there, and
`make release` and `make pr` read it back out.

    python3 scripts/changelog.py 1.3.0         # print the v1.3.0 entry
    python3 scripts/changelog.py --unreleased  # print the pending entry
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parent.parent / "CHANGELOG.md"

UNRELEASED = re.compile(r"^## Unreleased\s*$")


@dataclass
class Section:
    heading: str
    version: str | None
    body: str


def sections(text: str) -> list[Section]:
    """Each `## ` section in order, with its body trimmed."""
    found: list[tuple[str, list[str]]] = []
    for line in text.split("\n"):
        m = re.match(r"^## (.+?)\s*$", line)
        if m:
            found.append((m.group(1), []))
        elif found:
            found[-1][1].append(line)
    out = []
    for heading, lines in found:
        v = re.match(r"^v(\d+\.\d+\.\d+)(?:\s|$)", heading)
        out.append(Section(heading, v.group(1) if v else None, "\n".join(lines).strip()))
    return out


def unreleased(text: str) -> str:
    """The pending entry, or "" when there is none."""
    for s in sections(text):
        if UNRELEASED.match(f"## {s.heading}"):
            return s.body
    return ""


def entry(text: str, version: str) -> str | None:
    """One version's entry, or None when the file has no section for it."""
    for s in sections(text):
        if s.version == version:
            return s.body
    return None


def added(base: str, head: str) -> str:
    """The lines of `head` that `base` does not have, under the `###` group
    headings they sit in. `base` is the pending entry on main, so the result is
    the part of an entry that one branch wrote."""
    seen = {line.strip() for line in base.split("\n") if line.strip()}
    groups: list[tuple[str | None, list[str]]] = [(None, [])]
    for line in head.split("\n"):
        if line.startswith("### "):
            groups.append((line, []))
        elif line.strip() and line.strip() not in seen:
            groups[-1][1].append(line)
    return "\n\n".join(
        f"{heading}\n\n" + "\n".join(lines) if heading else "\n".join(lines) for heading, lines in groups if lines
    )


def stamp(text: str, version: str, date: str) -> str:
    """The file with the pending entry moved under a version heading. The
    `## Unreleased` heading stays, empty, for the next branch."""
    lines = text.split("\n")
    start = next((i for i, line in enumerate(lines) if UNRELEASED.match(line)), -1)
    if start < 0:
        raise ValueError("CHANGELOG.md has no '## Unreleased' heading")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))

    body = "\n".join(lines[start + 1 : end]).strip()
    if not body:
        raise ValueError("CHANGELOG.md has nothing under '## Unreleased'; write this branch's entry there first")
    if entry(text, version) is not None:
        raise ValueError(f"CHANGELOG.md already has a v{version} section")

    head = "\n".join(lines[: start + 1])
    rest = "\n".join(lines[end:]).rstrip()
    return f"{head}\n\n## v{version} — {date}\n\n{body}\n" + (f"\n{rest}\n" if rest else "")


def verify_entry(text: str, version: str) -> tuple[bool, str]:
    """Whether the file describes a version that is about to ship: an entry for
    it, and nothing left pending."""
    body = entry(text, version)
    if body is None:
        return False, f"CHANGELOG.md has no v{version} section"
    if not body:
        return False, f"the v{version} section of CHANGELOG.md is empty"
    if unreleased(text):
        return False, f"CHANGELOG.md still has text under '## Unreleased', which v{version} would not carry"
    return True, f"CHANGELOG.md has the v{version} entry"


def today() -> str:
    """Today in UTC, the date a release heading carries."""
    return datetime.now(UTC).strftime("%Y-%m-%d")


def main(argv: list[str]) -> int:
    arg = argv[0] if argv else None
    if not arg or arg in ("-h", "--help"):
        sys.stdout.write("usage: python3 scripts/changelog.py <version> | --unreleased\n")
        return 0 if arg else 1
    text = CHANGELOG.read_text(encoding="utf-8")
    version = arg.removeprefix("v")
    body = unreleased(text) if arg == "--unreleased" else entry(text, version)
    if not body:
        sys.stderr.write("nothing under '## Unreleased'\n" if arg == "--unreleased" else f"no entry for v{version}\n")
        return 1
    sys.stdout.write(f"{body}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
