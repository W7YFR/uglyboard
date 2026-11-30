# Changelog

What each release of uglyboard changes, newest first. The Development group
lists changes to the build, CI and tooling, which change nothing in the tool.
Unreleased lists changes merged to main that no version holds yet. The next
release carries them.

uglyboard has no release yet. The first one, v0.1.0, comes when the tool works
from netlist to a wired board.

## Unreleased

### Added

- The editor turns the view of a board a quarter turn left or right, with `Q` and `E`. The arrow keys, dragging and placing follow the turn. The browser keeps each board's turn, and `layout.json` does not change.
- `uglyboard serve` has a layout editor at `/edit`. It works part by part: drag a part from the list onto the board, wire its connections, then place the next part. A line at the top says what to do next.
- The editor's parts list marks **Next** the part that connects most to the placed parts, and shows each part's connections to them. **By sheet** groups the list under the schematic sheets. A selected part lists the parts not placed yet that connect to it.
- A part in hand shows where its pins land and dashed lines to the pins they connect to.
- The editor has a **Wire** tool for bare or insulated wire, and a **Solder** tool that joins neighboring holes. Both work on the side in view. A wire that starts at a part's pin can be the pin's own leg. Drag a wire's corner to move it, or its middle to add a corner.
- The editor has zoom, **Fit**, panning, **View connections**, and an eye to hide each part. It shows each part's value and footprint, and each pin's net, under the pointer.
- **Clear the board** takes every part off the board and removes every wire and solder. It asks first, and Undo brings it back.
- The editor has **Undo** and **Redo**, and a view from the top and from the bottom. In the bottom view, the arrow keys and **Turn** go the way they look on screen.
- When `layout.json` changes on disk, the open editor loads it. The file on disk wins over a change the editor has not saved yet. The editor refuses to change a `layout.json` of the wrong shape, and says what is wrong.
- A save that fails is tried again, and the editor page asks before it closes on a change not saved.
- A part's legs move, turn and flip with it. A locked leg stays where it is.
- **Remove board** asks first when the board has parts, wires or blobs on it.
- With no `layout.json`, the editor starts one on the board you pick.
- The schematics page, the layout page and the page list link to the editor while `uglyboard serve` shows them.
- An axial resistor or diode can give both ends in `layout.json`, with `to`. One hole apart it stands up, on the pin `stand` names. Farther apart it lies flat, at any angle. `P` in the editor switches between them.
- An off-board part's leads can each land on their own hole, with `lands`.
- `body` in `netlist.toml` gives a part its own body, a circle or a box in mm.
- `uglyboard check` reports a body on a wire or solder on its own side, a body over a hole a flying lead lands at, and a resistor's leads too close to lie flat. It also reports `to`, `stand` or `rotate` where they would do nothing.
- `out/layout-report.json` has each board's holes, and each part's pins, outline and marks in every pose.
- `uglyboard serve` sends an ETag with each file. A write that sends `If-Match` is made only while the file still matches, and gets a 412 when it changed.
- Four board themes: `green-silver` (the default), `green-gold`, `cream-copper` and `flat`. `flat` follows the system's light or dark mode. Set one with `theme` under `[tool.uglyboard]` in `pyproject.toml`, and change single colors under `[tool.uglyboard.colors]`.
- `uglyboard check` and `uglyboard build` report a theme or a color name that does not exist, and a color that is not `#rrggbb`.
- `uglyboard build` and `layout.html` name each pair of the project's colors that is hard to read, with its contrast ratio. The build still finishes.
- `layout.html` has a **Board colors** picker that switches the theme at once. The browser remembers the choice.
- **Custom** on the picker shows one color picker per color, with each pair's contrast ratio as you change it. **Copy settings** copies the lines for `pyproject.toml`, and **Reset** goes back to the theme Custom started from.
- `layout.json` says which board each part sits on, where, on which side, and which wires, bridges and blobs join the holes.
- Five board presets for 2.54 mm protoboards, from `proto-60x40` to `proto-90x70`, with mounting holes. Any key can be changed per board, and a board can be a one-sided perfboard.
- Holes have names, as `C12`: a letter per row and a number per column. A board's `labels` can change the scheme. Messages say `hole C12`.
- `uglyboard check` reports layout problems by hole name: a short, a bare wire over the pad of another net, a hole with two parts in it, parts that overlap, a body over a lead from the other side, and anything on a mounting hole.
- Connections still to wire and parts not placed are work to do, not problems. `uglyboard check` sums them up in one line and still passes. `--todo` lists them by net, and `--complete` fails while any are left. `uglyboard serve` never shows them in its banner.
- `uglyboard build` writes `layout.html`: each board from the top and from the bottom, with the hole names along the edges and a dashed line for each connection still to wire. Below the views are the problems, then the connections still to wire, by net. The schematics page links to it.
- The board views draw a green board with silver pads, the same in light and dark mode. Part names sit on labels, light lines have a dark outline, and every name and line is easy to read against what it sits on.
- Footprints `trimmer-3386`, and built in, `trrs-breakout` and `smartcool-jack`. On a board, `to92` legs spread to 3 holes and `tactile-6mm` legs to 3 × 2 holes.
- `uglyboard serve` serves a project's pages at `127.0.0.1`, on the first free port from 8765. When a project file changes, it builds again and each open page reloads within about a second.
- When a build finds a problem, each open page shows it at the top and keeps the last good build.
- `uglyboard serve --port` asks for one port, and `--open` opens the pages in the browser.
- `netlist.toml` holds a project's parts, nets, value codes and notes.
- `uglyboard build` writes `netlist.md`, and from a project's `schematic.py`, the schematics page, `schematics.md` and one SVG per sheet.
- `uglyboard check` reports problems in the netlist, each on its own line with the file and the item: an unknown part, a pin the part does not have, a pin on two nets and a net with one pin.
- `uglyboard check` also reports each connection the schematics draw that the netlist does not have.
- Footprints come from KiCad's footprint library, downloaded once into `~/.cache/uglyboard/`. A download over 1 MB is refused. A footprint can be a friendly name, such as `to92`, `header-1x7` or `xiao`.
- `uglyboard check --offline` uses only the footprints already downloaded.

### Changed

- The editor's view controls float in a corner of the board's space: **Top** or **Bottom**, the turn buttons, zoom and **Fit**. **Fit** leaves room for them.
- Parts show their real outline from the footprint, a square on pin 1, and the mark that shows which way they face, such as a diode's band. Overlaps are checked against the real outline.
- Wires run from hole to hole at any angle. A bare wire joins every pad it passes near, and passing near a pad of another net is a short. Bare wires, legs and bridges that cross between holes join too.
- Both sides of a board follow the same rules for wires and solder.
- An off-board part sits in a row below the board, with a lead to the hole it lands at, in place of a label over the holes.
- Bare wire and legs are silver, and solder is grey, in every theme. The new colors are `bare` and `bare_outline`.
- Each drop-down's arrow sits clear of the right edge, in the editor and on the layout page.

### Fixed

- An `out` setting that is not text, as `out = 3`, now says what to write, in place of a Python error.
- `trrs-breakout` draws the jack across the board, with the plug opening on the long edge by pin `sleeve`. Before, the jack was turned a quarter turn.
- `uglyboard serve` no longer misses a change saved while it starts.
- The problems banner in `uglyboard serve` no longer covers the top of the page. **Hide** tucks it into a button in the corner until the problems change.
- `uglyboard serve` now shows the problems that `uglyboard check` finds, such as a pin the part does not have, at the top of each page and in the terminal. Before, it showed only a build that failed.
- `uglyboard build` and `check` no longer leave a `__pycache__` folder in the project.

### Development

- The layout editor's JavaScript tests in `tests/js` run under node, from pytest. CI checks that node is there.
- CI checks and builds the example with the cached footprints in every step.
- `examples/vail-xiao` is the Vail XIAO build as an uglyboard project. CI checks and builds it, with the footprints cached under the pinned KiCad release number.
- CI uses `actions/checkout` v7 and `actions/setup-python` v7.
- The first version: the `uglyboard` command with `--version` and `--help`, the release scripts behind `make bump`, `make pr` and `make release`, and CI that lints and tests every pull request.
