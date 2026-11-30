"""What version the tool is, decided by how the work arrived.

Every change lands on main as a merge of a prefixed branch — `feat/…`,
`fix/…`, `chore/…` — and that prefix is already a statement about the size
of the change. This reads it back out and turns it into a semver bump, so
the version in pyproject.toml (and therefore the one `uglyboard --version`
prints) moves on its own rather than by somebody remembering to move it.

Nothing here pushes, and no workflow runs it with anything it could push
with. You run `make bump` on your branch before opening the pull request;
the release commit rides in with the change, and CI only checks that it is
there (`--check`). That split is deliberate and it is a security property:
the pipeline needs no token, no deploy key and no write permission on any
job, so a pull request that runs malicious code in CI finds nothing to take.

    make bump                                # on your branch, before the PR
    python3 scripts/version.py -n            # just tell me, change nothing
    python3 scripts/version.py --check ...   # what CI asks: is the bump in here?

The bare version lands on stdout and the reasoning on stderr, so
`V=$(python3 scripts/version.py -n)` is a usable thing to write.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Literal, NoReturn

from changelog import CHANGELOG, stamp, today, unreleased, verify_entry

ROOT = Path(__file__).resolve().parent.parent
PYPROJECT = ROOT / "pyproject.toml"
LOCK = ROOT / "uv.lock"
NAME = "uglyboard"

Level = Literal["major", "minor", "patch"]

# The version while nothing is released.
UNRELEASED = "0.0.0"

# What each branch prefix is worth.
#
# `chore` bumps the patch rather than nothing, which is the one choice here
# worth defending: two different releases sharing a version string makes
# `--version` a lie precisely when somebody is using it to tell you what they
# are running. A dependency bump or a tidy is a different build of the tool,
# so it gets a different number.
#
# Anything unrecognized is a patch. The alternative — refusing to bump on a
# prefix nobody thought of — fails a release for a spelling.
LEVELS: dict[str, Level] = {
    "feat": "minor",
    "fix": "patch",
    "perf": "patch",
    "refactor": "patch",
    "chore": "patch",
    "docs": "patch",
    "test": "patch",
    "build": "patch",
    "ci": "patch",
    "style": "patch",
    "revert": "patch",
}

# Strongest first, so a merge carrying several kinds of commit takes the
# largest claim any of them makes.
RANK: tuple[Level, ...] = ("major", "minor", "patch")

# The subject of a release commit this script wrote, so it can recognize its
# own work and refuse to bump twice. `[skip ci]` is tolerated but never
# written: a release commit carrying that marker is still a release commit,
# and the one thing this pattern must never do is fail to recognize one.
RELEASE_SUBJECT = re.compile(r"^chore: release v\d+\.\d+\.\d+( \[skip ci\])?$")


def is_release_subject(subject: str) -> bool:
    """Whether a subject is one of this script's own release commits. This is
    the idempotency guard that stops a version from climbing by itself."""
    return bool(RELEASE_SUBJECT.match(subject))


# ---- reading the commit ---------------------------------------------------- #


def branch_from_merge(subject: str) -> str | None:
    """The branch name a merge commit's subject mentions, if it mentions one.

    Git writes several shapes and GitHub writes another:

        Merge branch 'feat/foo'                        git merge, local branch
        Merge branch 'feat/foo' into main              ...with a non-default HEAD
        Merge 'feat/foo'                               a hand-written subject
        Merge remote-tracking branch 'origin/feat/foo' git merge of a fetched ref
        Merge pull request #7 from w7yfr/feat/foo      GitHub's merge button

    Returned with any remote or fork owner stripped off the front, because the
    only part that carries meaning is the prefix and what follows it.
    """
    quoted = re.match(r"^Merge (?:[\w-]+ )*?(?:branch|branches) '([^']+)'", subject, re.I)
    bare = re.match(r"^Merge '([^']+)'", subject, re.I)
    pr = re.match(r"^Merge pull request #\d+ from (\S+)", subject, re.I)
    m = quoted or bare or pr
    if not m:
        return None
    raw = m.group(1)

    # `origin/feat/foo` and `w7yfr/feat/foo` both want their first segment
    # dropped, and `feat/foo` does not. One segment only: a looser rule turns
    # `chore/vendor/feat/x` into a minor bump, when the person who named the
    # branch said chore.
    parts = raw.split("/")
    head = parts[0].removesuffix("!")
    if len(parts) > 1 and head not in LEVELS:
        return "/".join(parts[1:])
    return raw


def type_of(text: str) -> tuple[str, bool] | None:
    """The conventional-commit type at the front of a string, and whether it
    was marked breaking with a `!`. Loose about the separator: a branch says
    `feat/foo` and a commit says `feat: foo`."""
    m = re.match(r"^([a-zA-Z]+)(\([^)]*\))?(!)?\s*[/:]", text.strip())
    if not m:
        return None
    return m.group(1).lower(), bool(m.group(3))


def level_for(text: str, major: int) -> Level | None:
    """The bump one branch name or commit subject asks for.

    `major` is special while the major is 0: pre-1.0, the minor IS the breaking
    axis by convention. Going to 1.0.0 is a deliberate act, so it lives behind
    `--release major`.
    """
    t = type_of(text)
    if not t:
        return None
    kind, breaking = t
    if breaking:
        return "minor" if major == 0 else "major"
    return LEVELS.get(kind, "patch")


def is_type(kind: str) -> bool:
    """Whether `kind` is one of the branch prefixes above, as `feat` or
    `chore`. A bot's branch, as `dependabot/…`, is not."""
    return kind.lower() in LEVELS


def bump(version: str, level: Level) -> str:
    """The next version after applying a bump. Lower fields reset: 0.1.7 +
    minor is 0.2.0, not 0.2.7."""
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)$", version)
    if not m:
        raise ValueError(f"not a plain semver version: {version}")
    major, minor, patch = (int(g) for g in m.groups())
    if level == "major":
        return f"{major + 1}.0.0"
    if level == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def decide(
    subject: str,
    body: str = "",
    branch: str | None = None,
    merged: list[str] | None = None,
    major: int = 0,
) -> tuple[Level, str]:
    """What a commit asks for, and why.

    The branch prefix is the primary source. The fallbacks matter where it
    says nothing: a squash merge has no branch in its subject, and a branch
    named `wip` has a prefix that means nothing, in which case the commits are
    asked instead and the strongest claim among them wins.

    `subject` goes into that set rather than ahead of it: a rebase merge lands
    several commits and no merge commit, so HEAD is simply the last of them,
    not the most important one.

    `branch` is for callers who know the branch name without reading it out of
    a subject. Given one, it wins: it is the thing the author actually chose.
    """
    merged = merged or []

    # A body-level `BREAKING CHANGE:` outranks everything the subject says.
    if re.search(r"^BREAKING[ -]CHANGE:", body, re.M):
        return ("minor" if major == 0 else "major"), "BREAKING CHANGE in the commit body"

    if branch:
        level = level_for(branch, major)
        if level:
            return level, f"branch '{branch}'"

    from_merge = branch_from_merge(subject)
    if from_merge:
        level = level_for(from_merge, major)
        if level:
            return level, f"merge of '{from_merge}'"

    # A `--since` range already contains HEAD, so only prepend the subject when
    # it is not in there; otherwise the same commit is counted twice.
    pool = merged if subject in merged else [subject, *merged]
    claims = [(s, lv) for s in pool if (lv := level_for(s, major))]
    if claims:
        strongest = next(lv for lv in RANK if any(c[1] == lv for c in claims))
        source = truncate(next(s for s, lv in claims if lv == strongest))
        if len(pool) == 1:
            return strongest, f"commit subject '{source}'"
        return strongest, f"strongest of {len(pool)} commit(s) that landed: '{source}'"

    return "patch", f"nothing to go on in '{truncate(subject)}'"


def truncate(s: str) -> str:
    return f"{s[:57]}..." if len(s) > 60 else s


def verify_bump(base: str, actual: str, required: Level) -> tuple[bool, str, str]:
    """Whether a version already carries the bump a change is asking for.

    This is the check CI runs on a pull request, and it is the whole reason the
    pipeline needs no write access: the bump arrives in the branch, made by a
    person, and the machine only says yes or no. A stronger bump than required
    passes. Weaker, equal, or backwards fails.

    Returns (ok, expected, why).
    """
    expected = bump(base, required)
    if actual == base:
        return False, expected, f"the version is still {base}"
    allowed = [bump(base, lv) for lv in RANK[: RANK.index(required) + 1]]
    if actual in allowed:
        return True, expected, f"{base} → {actual}"
    return False, expected, f"the version is {actual}"


# The files a build reads. A change that touches none of them ships the same
# tool, so it needs no version. `tests/` is absent on purpose: tests never
# reach the package.
BUILD_INPUTS = (
    re.compile(r"^src/"),
    re.compile(r"^pyproject\.toml$"),
)


def ships(paths: list[str]) -> bool:
    """Whether any of these paths is a build input."""
    return any(rx.match(p) for p in paths for rx in BUILD_INPUTS)


def touched_paths(log: str) -> list[str]:
    """The paths that non-release commits touched, out of `git log --name-only
    --format=%x00%s`. Release commits are dropped because their pyproject.toml
    edit is the bump, not a change that asks for one."""
    out: list[str] = []
    for chunk in filter(None, log.split("\0")):
        subject, *paths = chunk.split("\n")
        if not is_release_subject(subject):
            out.extend(p for p in paths if p)
    return out


# ---- writing it down ------------------------------------------------------- #


def with_version(text: str, version: str) -> str:
    """pyproject.toml with the project's version changed and nothing else
    touched. Text surgery rather than a parse and rewrite: the diff of a
    release should be one line. The version is the one in `[project]`."""
    m = re.search(r'(?ms)^\[project\]\s*$.*?^version\s*=\s*"[^"]*"', text)
    if not m:
        raise ValueError("no version field under [project] in pyproject.toml")
    line = re.search(r'^version\s*=\s*"[^"]*"', m.group(0), re.M)
    assert line
    start = m.start() + line.start()
    return f'{text[:start]}version = "{version}"{text[m.end() :]}'


def lock_with_version(text: str, version: str) -> str:
    """uv.lock with this project's own version updated.

    uv compares it with pyproject.toml, and `uv sync --locked` fails when they
    disagree, so a release that left it behind breaks the install step of
    every CI run after it.
    """
    pattern = re.compile(rf'(\[\[package\]\]\nname = "{NAME}"\nversion = ")[^"]*(")')
    if not pattern.search(text):
        raise ValueError(f"no {NAME} package in uv.lock")
    return pattern.sub(rf"\g<1>{version}\g<2>", text, count=1)


def read_version(text: str) -> str:
    m = re.search(r'(?ms)^\[project\]\s*$.*?^version\s*=\s*"([^"]*)"', text)
    if not m:
        raise ValueError("no version field under [project] in pyproject.toml")
    return m.group(1)


# ---- the CLI --------------------------------------------------------------- #


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


USAGE = """Move the version, or check that a branch already has.

  python3 scripts/version.py [options]

The bump comes from a branch prefix — feat/ is a minor, fix/ and chore/ are
patches. Run it on your branch before the pull request (`make bump`); CI runs
it with --check and writes nothing. A release moves the entry under
'## Unreleased' in CHANGELOG.md to the new version, and refuses without one.

  -n, --dry-run       print the next version; write nothing
      --commit        make the release commit (needs an otherwise clean tree)
      --tag           annotate a tag vX.Y.Z at the release commit
      --check         verify the bump is already here; make no changes
      --ships         print whether the change touches a build input
      --base <rev>    what --check compares against (the branch being merged into)
      --ref <rev>     read this commit instead of HEAD
      --branch <name> take the prefix from this branch name, not the subject
      --since <rev>   also consider every commit in <rev>..HEAD
      --release <l>   force the level: major | minor | patch
  -h, --help          this

The version goes to stdout; the reasoning goes to stderr."""


def main(argv: list[str]) -> None:
    dry = commit = tag = check_only = ships_only = False
    ref = "HEAD"
    base: str | None = None
    branch: str | None = None
    since: str | None = None
    force: Level | None = None

    it = iter(argv)
    for a in it:
        if a in ("-n", "--dry-run"):
            dry = True
        elif a == "--commit":
            commit = True
        elif a == "--tag":
            tag = True
        elif a == "--check":
            check_only = True
        elif a == "--ships":
            ships_only = True
        elif a == "--base":
            base = next(it, None)
        elif a == "--ref":
            ref = next(it, None) or "HEAD"
        elif a == "--branch":
            branch = next(it, None)
        elif a == "--since":
            since = next(it, None)
        elif a == "--release":
            level = next(it, "")
            if level not in RANK:
                die(f"--release wants one of {', '.join(RANK)}")
            force = level  # type: ignore[assignment]
        elif a in ("-h", "--help"):
            print(USAGE)
            return
        else:
            die(f"unknown option: {a}\n\n{USAGE}")

    # A tag names the commit that IS version X.Y.Z. Tagging without committing
    # would point it at a commit whose pyproject.toml says something else.
    if tag and not commit:
        die("--tag needs --commit: a tag marks the release commit")

    # In --check the range is the pull request: base..HEAD is exactly what
    # would land, so --base doubles as --since.
    since = since or (base if check_only else None)
    shipping = ships_in(ref, since)

    if ships_only:
        sys.stdout.write(f"{str(shipping).lower()}\n")
        out = os.environ.get("GITHUB_OUTPUT")
        if out:
            with open(out, "a", encoding="utf-8") as f:
                f.write(f"ships={str(shipping).lower()}\n")
        return

    py_text = PYPROJECT.read_text(encoding="utf-8")
    current = read_version(py_text)
    major = int(current.split(".")[0])

    subject = git("log", "-1", "--format=%s", ref)
    body = git("log", "-1", "--format=%b", ref)

    landed = landed_commits(ref, since)
    merged = [c for c in landed if not is_release_subject(c)]

    if force:
        level, reason = force, "--release on the command line"
    else:
        level, reason = decide(subject, body, branch, merged, major)
    nxt = bump(current, level)

    # Its own release commit is not a change to release. HEAD IS the release
    # commit (you ran `make bump` twice), or the release commit came in with
    # the change (you are standing on main after the merge).
    already = None
    if is_release_subject(subject):
        already = f"{ref} is already a release commit ({subject})"
    elif any(is_release_subject(c) for c in landed):
        already = f"this change already carries {next(c for c in landed if is_release_subject(c))}"

    # 0.0.0 means nothing is released yet. Changes merge without a bump, and
    # their entries stay under Unreleased. The first release is forced:
    # `python3 scripts/version.py --commit --release minor` makes it 0.1.0.
    if current == UNRELEASED and not force:
        sys.stderr.write("version 0.0.0: not released yet, so no bump\n")
        sys.stdout.write(f"{current}\n")
        report(current, "none", current)
        return

    if not shipping and not force:
        sys.stderr.write("no build input changed; nothing to release\n")
        sys.stdout.write(f"{current}\n")
        report(current, "none", current)
        return

    if already and not force and not check_only:
        # Another branch may have merged first and taken the version this one
        # had reserved. The second line is the way out of that dead end.
        sys.stderr.write(
            f"{already}; nothing to bump\n"
            f"if {'the base branch' if branch else 'main'} has moved on since, the bump needs redoing:\n"
            "  move this branch's CHANGELOG.md entry back under '## Unreleased', then\n"
            f"  python3 scripts/version.py --commit --release {level}\n"
        )
        sys.stdout.write(f"{current}\n")
        report(current, "none", current)
        return

    if check_only:
        check(base, current, level, reason)
        return

    sys.stderr.write(f"{current} → {nxt}  ({level}: {reason})\n")
    sys.stdout.write(f"{nxt}\n")
    report(nxt, level, current)

    log_text = CHANGELOG.read_text(encoding="utf-8")
    if dry:
        pending = unreleased(log_text)
        sys.stderr.write(
            f"\nCHANGELOG.md entry:\n{pending}\n" if pending else "CHANGELOG.md has nothing under '## Unreleased'\n"
        )
        return

    # Checked before anything is written, so a run that refuses to commit
    # leaves nothing behind.
    if commit:
        assert_nothing_else_pending()

    try:
        stamped = stamp(log_text, nxt, today())
    except ValueError as e:
        die(str(e))

    PYPROJECT.write_text(with_version(py_text, nxt), encoding="utf-8")
    LOCK.write_text(lock_with_version(LOCK.read_text(encoding="utf-8"), nxt), encoding="utf-8")
    CHANGELOG.write_text(stamped, encoding="utf-8")
    sys.stderr.write("wrote pyproject.toml, uv.lock, CHANGELOG.md\n")

    if commit:
        subject_line = f"chore: release v{nxt}"
        git("add", "--", str(PYPROJECT), str(LOCK), str(CHANGELOG))
        git("commit", "-m", subject_line)
        sys.stderr.write(f"committed {subject_line}\n")

    if tag:
        # A re-run reaches here with the tag already made. That is only an
        # error when the tag exists and means something else.
        at = tag_point(f"v{nxt}")
        head = git("rev-parse", "HEAD")
        if at == head:
            sys.stderr.write(f"v{nxt} is already tagged here\n")
        elif at:
            die(f"v{nxt} already exists and points at {at[:9]}, not this commit")
        else:
            git("tag", "-a", f"v{nxt}", "-m", f"v{nxt}")
            sys.stderr.write(f"tagged v{nxt} (not pushed — `git push --follow-tags` when you mean it)\n")


def check(base_rev: str | None, actual: str, level: Level, reason: str) -> None:
    """CI's half of the bargain: the bump is made by a person on a branch, and
    this says whether it is actually there."""
    if not base_rev:
        die("--check needs --base <rev>: the branch this would be merged into")
    base = version_at(base_rev)
    ok, expected, why = verify_bump(base, actual, level)

    if ok:
        logged, logged_why = verify_entry(CHANGELOG.read_text(encoding="utf-8"), actual)
        if not logged:
            die(
                f"The version moved to {actual}, but {logged_why}.\n\n"
                f"The release commit carries the entry. Put it under '## v{actual} — <date>' at the top of "
                "CHANGELOG.md, below an empty '## Unreleased'."
            )
        sys.stderr.write(f"{why} — {level}, {reason}; {logged_why}\n")
        sys.stdout.write(f"{actual}\n")
        report(actual, level, base)
        return

    # The message is the whole user interface of a failing check, so it says
    # what was wanted, what is there, and the one command that fixes it.
    die(
        f"This change needs a {level} bump — {reason}.\n"
        f"{short(base_rev)} is at {base}, so merging should land {expected}, but {why}.\n\n"
        "Write the entry under '## Unreleased' in CHANGELOG.md, run `make bump` on the branch, "
        "then push the release commit it makes."
    )


def version_at(rev: str) -> str:
    """The project version as of some commit."""
    try:
        text = git("show", f"{rev}:pyproject.toml")
    except subprocess.CalledProcessError:
        # Nearly always a shallow clone: the base commit is not in it.
        die(f"cannot read pyproject.toml at {short(rev)} — is the clone deep enough? (fetch-depth: 0)")
    return read_version(text)


def short(rev: str) -> str:
    return rev[:9] if re.fullmatch(r"[0-9a-f]{40}", rev) else rev


def assert_nothing_else_pending() -> None:
    """Refuse to release on top of unrelated work. pyproject.toml, uv.lock and
    CHANGELOG.md are exempt because they are what this script changes."""
    dirty = [
        line
        for line in git("status", "--porcelain").split("\n")
        if line and not re.search(r"(pyproject\.toml|uv\.lock|CHANGELOG\.md)$", line)
    ]
    if dirty:
        die("the tree has other changes; commit or stash them first:\n" + "\n".join(dirty))


def landed_commits(ref: str, since: str | None) -> list[str]:
    """The commit subjects that arrived with this change: <since>..ref when a
    range is given, else a merge commit's second-parent side. Returned with
    release commits included, since their presence answers whether this
    change has already been versioned."""
    subjects: list[str] = []
    if since and rev_exists(since):
        subjects = git("log", "--no-merges", "--format=%s", f"{since}..{ref}").split("\n")
    else:
        if since:
            sys.stderr.write(f"--since {since} is not a commit here; ignoring it\n")
        if is_merge(ref):
            subjects = git("log", "--format=%s", f"{ref}^1..{ref}^2").split("\n")
    return [s for s in subjects if s]


def ships_in(ref: str, since: str | None) -> bool:
    """Whether the change up to `ref` touches a build input. With no range to
    read, the answer is yes, so a release is never skipped by accident. A
    `since` that is not in the clone is an error, not a fallback."""
    if since and not rev_exists(since):
        die(
            f"{since} is not a commit here, so what this change touched cannot be read.\n"
            "History was rewritten, or the clone is too shallow to hold it.\n"
            "Nothing was decided."
        )
    if since:
        rng = f"{since}..{ref}"
    elif is_merge(ref):
        rng = f"{ref}^1..{ref}"
    elif rev_exists("main"):
        rng = f"main..{ref}"
    else:
        return True
    return ships(touched_paths(git("log", "--no-merges", "--name-only", "--format=%x00%s", rng)))


def rev_exists(rev: str) -> bool:
    try:
        git("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}")
        return True
    except subprocess.CalledProcessError:
        return False


def tag_point(tag: str) -> str | None:
    """The commit a tag points at, or None if there is no such tag. Asked as
    two questions so the normal "no tag yet" case logs no fatal error."""
    if git("tag", "--list", tag) == "":
        return None
    return git("rev-list", "-1", f"refs/tags/{tag}")


def is_merge(ref: str) -> bool:
    return len(git("rev-list", "--parents", "-1", ref).split(" ")) > 2


def report(version: str, level: str, previous: str) -> None:
    """Hand the answer to the workflow that asked. Does nothing outside Actions."""
    out = os.environ.get("GITHUB_OUTPUT")
    if not out:
        return
    with open(out, "a", encoding="utf-8") as f:
        f.write(f"version={version}\nlevel={level}\nprevious={previous}\n")


def die(message: str) -> NoReturn:
    sys.stderr.write(f"{message}\n")
    sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
