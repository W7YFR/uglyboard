# Changelog

What each release of uglyboard changes, newest first. The Development group
lists changes to the build, CI and tooling, which change nothing in the tool.
Unreleased lists changes merged to main that no version holds yet. The next
release carries them.

## Unreleased

## v0.5.0 — 2026-11-29

### Added

- Four board themes: `green-silver` (the default), `green-gold`, `cream-copper` and `flat`. `flat` follows the system's light or dark mode. Set one with `theme` under `[tool.uglyboard]` in `pyproject.toml`, and change single colors under `[tool.uglyboard.colors]`.
- `uglyboard check` and `uglyboard build` report a theme or a color name that does not exist, and a color that is not `#rrggbb`.
- `uglyboard build` and `layout.html` name each pair of the project's colors that is hard to read, with its contrast ratio. The build still finishes.
- `layout.html` has a **Board colors** picker that switches the theme at once. The browser remembers the choice.
- **Custom** on the picker shows one color picker per color, with each pair's contrast ratio as you change it. **Copy settings** copies the lines for `pyproject.toml`, and **Reset** goes back to the theme Custom started from.

## v0.4.0 — 2026-11-29

### Added

- `layout.json` says which board each part sits on, where, on which side, and which wires, bridges and blobs join the holes.
- Five board presets for 2.54 mm protoboards, from `proto-60x40` to `proto-90x70`, with mounting holes. Any key can be changed per board, and a board can be a one-sided perfboard.
- Holes have names, as `C12`: a letter per row and a number per column. A board's `labels` can change the scheme. Messages say `hole C12`.
- `uglyboard check` reports layout problems by hole name: a short, a bare wire over the pad of another net, a hole with two parts in it, parts that overlap, a body over a lead from the other side, and anything on a mounting hole.
- Connections still to wire and parts not placed are work to do, not problems. `uglyboard check` sums them up in one line and still passes. `--todo` lists them by net, and `--complete` fails while any are left. `uglyboard serve` never shows them in its banner.
- `uglyboard build` writes `layout.html`: each board from the top and from the bottom, with the hole names along the edges and a dashed line for each connection still to wire. Below the views are the problems, then the connections still to wire, by net. The schematics page links to it.
- The board views draw a green board with silver pads, the same in light and dark mode. Part names sit on labels, light lines have a dark outline, and every name and line is easy to read against what it sits on.
- Footprints `trimmer-3386`, and built in, `trrs-breakout` and `smartcool-jack`. On a board, `to92` legs spread to 3 holes and `tactile-6mm` legs to 3 × 2 holes.

### Development

- CI checks and builds the example with the cached footprints in every step.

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
