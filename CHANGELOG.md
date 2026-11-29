# Changelog

What each release of uglyboard changes, newest first. The Development group
lists changes to the build, CI and tooling, which change nothing in the tool.
Unreleased lists changes merged to main that no version holds yet. The next
release carries them.

## Unreleased

## v0.3.2 — 2026-11-29

### Fixed

- The problems banner in `uglyboard serve` no longer covers the top of the page. **Hide** tucks it into a button in the corner until the problems change.

## v0.3.1 — 2026-11-29

### Fixed

- `uglyboard serve` now shows the problems that `uglyboard check` finds, such as a pin the part does not have, at the top of each page and in the terminal. Before, it showed only a build that failed.

## v0.3.0 — 2026-11-29

### Added

- `uglyboard serve` serves a project's pages at `127.0.0.1`, on the first free port from 8765. When a project file changes, it builds again and each open page reloads within about a second.
- When a build finds a problem, each open page shows it at the top and keeps the last good build.
- `uglyboard serve --port` asks for one port, and `--open` opens the pages in the browser.

### Fixed

- `uglyboard build` and `check` no longer leave a `__pycache__` folder in the project.

## v0.2.0 — 2026-11-29

### Added

- `netlist.toml` holds a project's parts, nets, value codes and notes.
- `uglyboard build` writes `netlist.md`, and from a project's `schematic.py`, the schematics page, `schematics.md` and one SVG per sheet.
- `uglyboard check` reports problems in the netlist, each on its own line with the file and the item: an unknown part, a pin the part does not have, a pin on two nets and a net with one pin.
- `uglyboard check` also reports each connection the schematics draw that the netlist does not have.
- Footprints come from KiCad's footprint library, downloaded once into `~/.cache/uglyboard/`. A download over 1 MB is refused. A footprint can be a friendly name, such as `to92`, `header-1x7` or `xiao`.
- `uglyboard check --offline` uses only the footprints already downloaded.

### Development

- `examples/vail-xiao` is the Vail XIAO build as an uglyboard project. CI checks and builds it, with the footprints cached under the pinned KiCad release number.
- CI uses `actions/checkout` v7 and `actions/setup-python` v7.

## v0.1.0 — 2026-11-28

### Development

- The first version: the `uglyboard` command with `--version` and `--help`, the release scripts behind `make bump`, `make pr` and `make release`, and CI that lints and tests every pull request.
