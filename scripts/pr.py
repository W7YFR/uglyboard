"""Open the pull request for the branch you are standing on.

Bumps the version (`make bump`, which does nothing when the bump is already
there), pushes the branch, and opens the pull request, or updates the one
already open. The title is `[TYPE] vX.Y.Z`. The body is the part of the
CHANGELOG.md entry that this branch wrote, without the pending lines other
branches merged before it. A branch that touches no build input releases no
version, so its title comes from the branch name and its entry stays under
`## Unreleased` for the next release.

    make pr
    make pr TITLE="Tidy CI"   # title for a branch that releases nothing
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import NoReturn

from changelog import CHANGELOG, added, entry, unreleased
from version import PYPROJECT, UNRELEASED, is_release_subject, is_type, read_version

ROOT = Path(__file__).resolve().parent.parent
VERSION = Path(__file__).resolve().parent / "version.py"


def title(branch: str, version: str | None, name: str | None = None) -> str:
    """`[FEAT] v1.3.0`, or `[CHORE] Tidy Ci` for a branch with no version. A
    branch whose prefix is not a type, as Dependabot's, is a chore."""
    slash = branch.find("/")
    prefix = "" if slash < 0 else branch[:slash].removesuffix("!")
    kind = prefix.upper() if is_type(prefix) else "CHORE"
    if version:
        return f"[{kind}] v{version}"
    rest = branch if slash < 0 else branch[slash + 1 :]
    words = [w for w in rest.replace("_", "-").replace("/", "-").split("-") if w]
    return f"[{kind}] {name or ' '.join(w[0].upper() + w[1:] for w in words)}"


def run(cmd: str, *args: str, input: str | None = None) -> str:
    return subprocess.run(
        [cmd, *args],
        cwd=ROOT,
        check=True,
        text=True,
        input=input,
        stdin=None if input is not None else sys.stdin,
        stdout=subprocess.PIPE,
    ).stdout.strip()


def die(message: str) -> NoReturn:
    sys.stderr.write(f"{message}\n")
    sys.exit(1)


def main(argv: list[str]) -> None:
    name: str | None = None
    it = iter(argv)
    for a in it:
        if a == "--title":
            name = next(it, None) or None
        else:
            die(f"unknown option: {a}\n\nusage: python3 scripts/pr.py [--title <text>]")

    branch = run("git", "rev-parse", "--abbrev-ref", "HEAD")
    if branch in ("main", "HEAD"):
        die("make pr runs on a branch, not on main")

    # While nothing is released (0.0.0), no branch bumps the version.
    unreleased_yet = read_version(PYPROJECT.read_text(encoding="utf-8")) == UNRELEASED
    ships = not unreleased_yet and run(sys.executable, str(VERSION), "--ships") == "true"

    # The pending entry on main when this branch started; "" before CHANGELOG.md existed.
    base = ""
    try:
        at = run("git", "merge-base", "HEAD", "main")
        shown = subprocess.run(
            ["git", "show", f"{at}:CHANGELOG.md"], cwd=ROOT, check=True, capture_output=True, text=True
        ).stdout
        base = unreleased(shown)
    except subprocess.CalledProcessError:
        pass  # No CHANGELOG.md at the merge base.

    version: str | None = None
    if ships:
        bumped = any(is_release_subject(s) for s in run("git", "log", "--format=%s", "main..HEAD").split("\n"))
        if not bumped:
            run(sys.executable, str(VERSION), "--commit", "--branch", branch)
        version = read_version(PYPROJECT.read_text(encoding="utf-8"))
        logged = entry(CHANGELOG.read_text(encoding="utf-8"), version)
        if not logged:
            die(f"CHANGELOG.md has no v{version} entry; write it under '## Unreleased' and run make pr again")
        body = added(base, logged)
    else:
        body = added(base, unreleased(CHANGELOG.read_text(encoding="utf-8")))
    if not body:
        die(
            "this branch adds nothing to CHANGELOG.md; write its entry under '## Unreleased', "
            "commit it, and run make pr again"
        )
    body = f"{body}\n"

    dirty = run("git", "status", "--porcelain")
    if dirty:
        die(f"the tree has uncommitted changes; commit or stash them first:\n{dirty}")

    run("git", "push", "--set-upstream", "origin", branch)

    heading = title(branch, version, name)
    try:
        state = run("gh", "pr", "view", branch, "--json", "state", "--jq", ".state")
    except subprocess.CalledProcessError:
        state = ""  # No pull request for this branch yet.
    if state == "OPEN":
        run("gh", "pr", "edit", branch, "--title", heading, "--body-file", "-", input=body)
        print(run("gh", "pr", "view", branch, "--json", "url", "--jq", ".url"))
    else:
        create = ["pr", "create", "--base", "main", "--head", branch, "--title", heading, "--body-file", "-"]
        print(run("gh", *create, input=body))


if __name__ == "__main__":
    main(sys.argv[1:])
