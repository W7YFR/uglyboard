# Contributing

## Ground rules

- **Identity.** This is a W7YFR project. Commits are authored
  `W7YFR <331321620+W7YFR@users.noreply.github.com>`, which the repo's git config sets. Never name, credit or
  mention any other identity of the owner, in files, commits, pull requests or issues.
- **Nothing private.** No personal email, local path, hostname or username in a committed file. Example projects
  use generic paths.
- **gh.** Run `gh` from inside this repo. If a command is refused, run it as
  `GH_TOKEN="$(gh auth token -u W7YFR)" gh ...`. Never run `gh auth switch`.
- **Images.** Strip all metadata (`exiftool -all= -overwrite_original`) before adding an image, then check it with
  `exiftool`.
- **The runtime is the standard library only.** The tool depends on nothing outside Python itself. Development
  tools (pytest, ruff) go in the `dev` dependency group in `pyproject.toml`, locked in `uv.lock`. Ask before adding
  any dependency.
- **The server binds 127.0.0.1 only.** Never `0.0.0.0` or another address. The server writes only a project's own
  data files (`layout.json`, `build.json`), only inside the project folder, and refuses any path that resolves
  outside it.
- **No network access** except the download of KiCad footprints from the pinned release. Ask before adding any
  other.
- **No KiCad files in this repo.** The tool downloads them to a cache.
- **The editor is plain HTML, CSS and JS** served by the tool. No build step, and no scripts from a CDN.

## Workflow

The contributor runs the release steps, and may ask Claude to run `make pr`,
merge the pull request or run `make release`. Claude may create the branch,
since starting a task starts there. Claude commits only when the contributor
asks for a commit in that message, never on its own: every commit needs human
review first. An earlier ask does not carry over. Claude runs `make pr`,
merges the pull request and runs `make release` on the same terms: only when
the contributor asks for it in that message. Claude merges only when CI is
green. Otherwise Claude never pushes, and never opens, edits or merges a pull
request. Claude never runs `make bump` or `make tag`.

`make release` asks to delete the local branch, and it cannot read an answer
when Claude runs it. After it fails at that prompt, Claude deletes the merged
branch with `git branch -d`.

When asked, Claude stages work for review. Work on several changes at once
can then be committed in parts: Claude stages the hunks for one part, and the
contributor reviews and commits it, or asks Claude to. Staging changes only
the index. Claude never resets or moves the branch. A commit message, by
Claude or suggested by Claude, is one line: a type prefix and a summary,
such as `fix: report a pin on two nets`. It has no body and no trailer.

1. Claude or the contributor branches from `main` with a type prefix:
   `feat/` (minor), `fix/` or `chore/` (patch). The prefix sets the version
   bump, so pick it from what the change is.
2. Claude implements the change and writes the `CHANGELOG.md` entry as the
   work lands. The contributor reviews each piece, and commits it or asks
   Claude to.
3. The contributor may ask for `/changelog-check`, which verifies the entry
   against the diff.
4. The contributor runs `make pr`, or asks Claude to. It bumps the version,
   pushes, and opens the pull request. The title is `[TYPE] vX.Y.Z`. The body
   is the branch's changelog entry. A second run updates the pull request.
5. The contributor merges when CI is green, or asks Claude to.
6. The contributor runs `make release`, or asks Claude to. It updates `main`,
   tags and pushes the version with the entry as its notes, and deletes the
   merged branch.

A branch that touches no build input releases no version and needs no bump.
The contributor names its pull request with `make pr TITLE="..."`. The build
inputs are `BUILD_INPUTS` in `scripts/version.py`.

Before asking for a commit, run `make check`. It runs ruff and the tests, as
CI does.

### Dependency updates

Do not commit on a Dependabot branch. When Dependabot commits again, it can
force-push over your commits, and its branch name gives no type. Take the
update to a `chore/deps-<name>` branch from `main` instead. Cherry-pick the
Dependabot commit, or run `uv add --group dev <name>==<version>` (or
`uv lock --upgrade-package <name>`). Updates open at the same time can go on
one branch. Write the Development entry, such as `- ruff is 0.15.2.`, then run
`make pr`. Dependabot closes its own pull request when the update reaches
`main`.

## Changelog

Every branch adds an entry to `CHANGELOG.md`. The entry is also the pull
request body, so it is the only description the change gets.

### When

Write or update the entry as the work lands, in the same session. Do not wait
for the end of the branch. Before the contributor runs `make pr`, the entry
must match the final diff.

### Where

Under `## Unreleased`, at the top. Never write a version heading. `make bump`
moves the text under `## vX.Y.Z — YYYY-MM-DD` in the release commit.

Other branches may have merged entries under `## Unreleased` that no release
has carried yet. Add to those groups. Do not edit their bullets.

### Shape

```
### Added

- `uglyboard check` reports a pin that is on two nets.

### Fixed

- A part with no notes no longer leaves an empty column in `netlist.md`.

### Development

- `make lint` checks the code with ruff without changing it.
```

- Groups in this order, each only if it has items: Added, Changed, Removed,
  Fixed, Development.
- Added, Changed, Removed and Fixed are for people who use the tool.
- Development is for contributors: the build, CI, `make` targets and
  tooling. A branch that touches no build input writes only here.
- One bullet per change. One or two short sentences.
- Name a command, option or file as the user types it, in backticks. Bold a
  control in the editor as the editor labels it.
- A fix says what the user saw go wrong, not the cause.

### Brevity

- No tests, refactors, module names or function names outside Development.
- No reasons, mechanisms or history. Say what changed, not how.
- No numbers unless the reader sees them (a default, a size, a port).
- One term per concept, the term the tool uses.
- If a bullet needs a third sentence, cut it.
- Merge small related changes into one bullet.

## Writing style

For comments, commit messages and changelog entries. Model it on ASD-STE100
simplified technical English:

- One idea per sentence.
- Short declarative sentences.
- Active voice, present tense.
- No filler, no hedging, no preamble.
- One term per concept. Reuse the same word for the same thing.

## Words in the tool

Any text a user reads in the tool (command output, help, labels, hints, empty
states, readouts in the editor and the pages) is plain and direct:

- Name the subject every time ("the latest file's size", not "its size"). Use
  "it" or "its" only when one thing could be meant.
- Say what a value means for the user ("A longer wire needs more slack"). Do
  not write an abstract definition.
- Use everyday words over stiff ones. Spell out symbols ("A + sign means ...",
  not "+ is ...").
- Say the scope when a value does not apply to everything ("For board B: ...").
- Give a concrete number as an anchor where it helps.
- Use short sentences with one idea each, and no semicolons. Do not chain
  definitions with colons.
- Avoid LLM-sounding constructions: "X as the Y that has it", "how far X is
  under Y", "the share of", stacked clauses.
