# uglyboard

Plan hand-wired perfboard and protoboard builds from a netlist. uglyboard is a command-line tool and a browser
editor. It takes a build from a list of parts and connections to a finished board:

- **Netlist.** `netlist.toml` lists the parts and what connects to what. Everything else is checked against it.
- **Schematics.** Drafting-sheet drawings as SVG, a web page and markdown, in light and dark.
- **Layout.** Place parts on one or two boards, on either side, and draw the wires hole to hole.
- **Routing.** An autorouter finds wires for the connections not yet made.
- **Wire list.** Each connection's wire type, length, gauge and strip length, with a checklist for the build.
- **Live pages.** The pages in your browser update as you or an agent edit the project files.

**Status:** early. `build`, `check` and `serve` work on the netlist, the schematics and `layout.json`, and
`uglyboard serve` has a layout editor. The autorouter and the wire list are not built yet. [ROADMAP.md](ROADMAP.md) has
the plan.

## Install

uglyboard needs Python 3.12 or newer. It uses only the Python standard library.

As a command, with [uv](https://docs.astral.sh/uv/):

```sh
uv tool install git+https://github.com/W7YFR/uglyboard
```

In a project:

```sh
uv add "uglyboard @ git+https://github.com/W7YFR/uglyboard"
```

uglyboard has no release yet, so this installs the latest main. Once there is a release, pin its tag, such as `@v0.1.0`, so every build of the project uses the same version of the tool.

## Commands

| Command | What it does |
|---|---|
| `uglyboard build [project]` | Writes `netlist.md`, and from `schematic.py`, `schematics.html`, `schematics.md` and one SVG per sheet. From `layout.json`, `layout.html`: the board from the top and from the bottom. |
| `uglyboard check [project]` | Prints each problem in the netlist, the drawing and the layout on its own line. `--todo` lists the work still to do in the layout. `--complete` fails while any is left. `--offline` downloads nothing. |
| `uglyboard serve [project]` | Serves the project's pages at `127.0.0.1`, and rebuilds and reloads them as files change. |

`project` is the project folder. The default is the current folder. Every command gives the same output for the
same files. A command that finds a problem prints it as `file:line: item: what is wrong` and exits with status 1.

## A project

A project holds only its own data:

```
my-build/
  pyproject.toml   # uglyboard as a dependency, pinned to a tag
  netlist.toml     # parts and nets
  schematic.py     # the drawing: sheets of parts placed by coordinates
  out/             # generated pages and SVGs
```

Generated files go to `out/`. To use another folder, set it in the project's `pyproject.toml`:

```toml
[tool.uglyboard]
out = "hardware"
```

[examples/vail-xiao](examples/vail-xiao) is a whole project: a Vail Adapter on a Seeed XIAO.

```sh
uglyboard check examples/vail-xiao
uglyboard build examples/vail-xiao
```

## Live pages

```sh
uglyboard serve examples/vail-xiao --open
```

`uglyboard serve` builds the project, then serves its pages at `http://127.0.0.1:8765/`. When port 8765 is in
use, as by another project's server, it takes the next free port, up to 8864, and prints the address it uses.
`--port` asks for one port, and stops with an error when that port is in use.

When you or an agent save a project file, the server builds again, and each open page reloads within about a
second. A page keeps its place on the page when it reloads. When the build finds a problem, each open page shows the
problem at the top and keeps the last good build. After each good build the server also runs `uglyboard check`, and
each page shows the problems that check finds over the new build. The server prints every problem too.

The server downloads footprints when it starts. A footprint first used after that is reported as not in the cache:
run `uglyboard check` once, or restart the server, to download it.

- The server listens on `127.0.0.1` only. No other machine can reach it.
- It answers only to `127.0.0.1` and `localhost`, so a web page cannot reach it through a name that points at your
  machine.
- It serves files inside the project folder only, and no hidden files, such as `.git`.
- It writes only `layout.json` and `build.json`, at the top of the project folder, sent as JSON with `PUT`. It
  refuses a write sent from a page on another site.
- Each file it sends has an ETag. A write that sends `If-Match` with that tag is made only while the file is
  unchanged. When the file changed, the server writes nothing and answers 412. The editor uses this, so it never
  writes over an edit it has not seen.
- The pages on disk do not change. The server adds the reload script as it sends each page, so a page opened from
  disk works as before.

## netlist.toml

uglyboard only reads `netlist.toml`. It never writes it.

```toml
title = "Vail XIAO netlist"
intro = "Markdown under the title of netlist.md."

[codes]               # value codes: a code stands for its value wherever the value is used
R2 = "1k"

[[parts]]
ref = "U1"
value = "Seeed XIAO SAMD21"
footprint = "xiao"
notes = "on headers"

[[parts]]             # several parts of one value: one ref each
refs = ["R2a", "R2b", "R2c"]
value = "1k"
footprint = "axial-0.4in"

[[parts]]             # pin names for a footprint's pads
ref = "T1"
value = "PN2222A"
footprint = "to92"
pins = { E = "1", B = "2", C = "3" }

[[parts]]             # a part with no footprint lists its pins
ref = "J2"
value = "headphone jack"
pins = ["tip", "ring", "sleeve"]
offboard = true

[[nets]]
name = "SIDETONE"
pins = ["U1.D10", "R2a.1"]

[[nets]]
name = "HP"
pins = ["R2a.2", "J2.tip", "J2.ring"]
current = 3           # mA
notes = "T and R are tied at the jack"

[[sections]]          # markdown, after the tables in netlist.md
title = "Notes"
text = "PN2222A pins, flat face toward you, legs down: E, B, C."
```

| Key | What it holds |
|---|---|
| `title`, `intro` | The title and the opening text of `netlist.md`. |
| `[codes]` | Value codes. The parts table names a group of parts by its code. |
| `[[parts]]` | `ref` (or `refs` for several of one value), `value`, `footprint`, `pins`, `offboard`, `notes`, `height` in mm, and `body`. A ref starts with a letter, then letters, digits, `_` or `-`. |
| `[[nets]]` | `name`, `pins` as `REF.pin`, `current` in mA, and `notes`. A pin can be on one net only. |
| `[[sections]]` | `title` and `text`, as markdown. |

A part needs a `footprint`, or a `pins` list when it has none. With a footprint, a pin is a pad name (`T1.2`), a
name from the part's `pins` table (`T1.B`), or a name the footprint gives (`D1.K` on `do35-0.3in`).

A part's body is the outline the footprint draws. For a part that differs, `body` gives its own: a circle's
diameter, as `body = { circle = 9.25 }`, or a box's width and height, as `body = { box = [6, 4] }`, in mm. It sits
on the middle of the footprint's body. The layout draws and checks that body.

## schematic.py

`schematic.py` draws each sheet with `uglyboard.sym`, at explicit coordinates, and ends with a `Page`. Each part can
name its netlist ref, and each port the pin or net it stands for. `uglyboard check` then reports each connection
the drawing makes that the netlist does not have.

`schematic.py` is Python, and `uglyboard build` and `uglyboard check` run it. Build and check only projects you trust.

```python
from uglyboard.schematic import Page, SheetSpec
from uglyboard.sym import Sheet


def sidetone():
    s = Sheet()
    s.port(40, 80, "U1 D10", "left", pin="U1.D10")
    s.res((40, 80), (140, 80), "R2 1k", ref="R2a")  # pins 1 and 2, in that order
    s.port(140, 80, "headphones", "right", net="HP")
    return s


PAGE = Page(
    title="Vail XIAO Schematics",
    sheets=[SheetSpec("sidetone", "Sidetone", sidetone, parts="R2a", text="D10 feeds the headphones through 1k.")],
)
```

A sheet can show proposed changes in pink. `SheetSpec(..., proposals=[("amp", "Amp drives headphones")])` draws
the sheet once for each set of proposals, as `draw(on)` with the keys in `on`.

## layout.json

`layout.json` says which board each part sits on, where, and which wires join the holes. The layout editor writes it,
and you or an agent can edit it by hand.

```json
{
  "version": 1,
  "boards": [{"id": "A", "preset": "proto-70x30"}],
  "parts": {
    "U1": {"board": "A", "at": [3, 2]},
    "R2a": {"board": "A", "at": [12, 1], "rotate": 90},
    "VR1": {"board": "A", "side": "bottom", "at": [18, 4]},
    "TP1": {"board": "A", "offboard": true, "at": [20, 9]}
  },
  "traces": [
    {"type": "bare", "board": "A", "path": [[12, 5], [14, 5], [14, 7]]},
    {"type": "insulated", "board": "A", "path": [[9, 8], [20, 9]], "note": "U1 D7 to the dit pad"}
  ],
  "blobs": [{"board": "A", "holes": [[15, 7], [16, 7], [15, 8], [16, 8]]}]
}
```

- **Holes.** In the file a hole is `[col, row]`, counted from the top-left hole, always as seen from the top, for
  parts and wires on either side. People see a hole by its name, as `C12`: row C, column 12. A hole has one name
  on both sides, so in the bottom view the column numbers run right to left. A message names a hole as `hole C12`,
  so `R2` never reads as a part.
- **Boards.** Each board has an `id`, and a `preset` or its own size. Any key of a preset can be changed per board,
  as `"first_hole": [5.9, 3.5]`.
- **Parts.** `at` is the hole of the part's pad 1 (or its first pad when it has no pad 1). `rotate` turns the part
  clockwise around that hole: 0, 90, 180 or 270. `"side": "bottom"` puts the part under the board, flipped over.
  A part with no entry is not placed yet.
- **Resistors and diodes.** A part whose footprint is an axial resistor or diode (KiCad `Resistor_THT:R_Axial_...`
  or `Diode_THT:D_DO-...`) can give both ends: pin 1 at `at` and pin 2 at `to`, any hole. One hole apart, the part
  stands up, with its body over pin 1, or over the pin `stand` names, as `"stand": "2"`. Farther apart, it lies flat
  between the two holes, at any angle. A 1/4 W resistor lies flat 4 holes apart or more.
- **Off-board parts.** `"offboard": true` makes a part that is wired in from outside the board, as a jack on the
  case. `at` is the landing hole of its pin 1: the hole its flying lead is soldered to. `lands` gives the landing
  hole of any other pin, as `"lands": {"2": [5, 0]}`. A pin it does not name lands in a row to the right of pin 1.
  An off-board part has no body on the board, so it takes no `to` or `stand`.
- **Traces.** A wire runs from hole to hole, at any angle, with any number of bends. Its `type` says what it is:
  - `bare` is bare wire. It joins every pad it touches along the way.
  - `insulated` is insulated wire. It joins only its two ends, and may cross anything.
  - `jumper` is a wire that arches over the board. It joins only its two ends.
  - `leg` is a part's own lead, bent along the board, with `part` and `pin`. It joins every pad it touches, as bare
    wire does, and starts at its pin.
  - `bridge` is solder between two holes next to each other. It joins them.

  `side` is the bottom unless you say otherwise. Both sides of a board follow the same rules. Bare wire, legs and
  bridges on one side that cross or touch between holes join. On a side with no copper, a bare wire joins only its
  two ends, and must not pass a lead of another net.
- **Blobs.** A blob is solder over holes that touch, left, right, above or below. It joins them. It needs copper on
  its side.
- `parts`, `traces` and `blobs` can each carry a `note`. Any other key is an error.

`uglyboard check` reports the layout's problems: a short, a bare wire too near the pad of another net, a hole with
two parts in it, parts that overlap, a body over a lead coming through from the other side or over a hole a flying
lead lands at, a body on a wire or solder on its own side, a resistor's leads too close to lie flat, and anything on
a mounting hole. A wire may run under a body for its last 3 mm to the body's own pin. A problem makes
`check` fail. A wire touches a pad when it passes within the pad's radius and half the wire's width, 0.3 mm, of the
pad's center.

Connections still to wire and parts not placed yet are not problems. They are the work left in a layout you are
still building. `check` sums them up in one line, such as `46 connections still to wire and 2 parts not placed.`,
and still passes. `uglyboard check --todo` lists them, grouped by net, by hole name. `uglyboard check --complete`
fails while any are left, for a project that should be finished. `uglyboard serve` shows problems at the top of each
page, and never the work still to do.

`uglyboard build` draws the board from the top and from the bottom, with a dashed line for each connection still to
wire. It writes both views to `out/layout.html`, which the schematics page links to. Below the views, the page lists
the problems, then the connections still to wire, by net. `out/layout-report.json` holds both lists.

### The layout editor

`uglyboard serve` has a layout editor at `http://127.0.0.1:8765/edit`. The schematics page and the layout page link
to it while the server shows them. When the project has no `layout.json`, the editor starts one on the board you
pick.

The editor works part by part. The line at the top always says what to do next.

1. **Place a part.** The parts not placed are a to-do list. The part that connects most to the placed parts is on
   top, marked **Next**. Each part shows how many connections it has to the placed parts. **Order** can group the
   list **By sheet**, under the schematic sheets that draw each part. Drag a part onto the board. While you hold it, a bright dot
   shows each hole its pins land on, and a dashed line runs from each pin to the nearest placed pin it connects to.
   `R` turns it, and `F` puts it on the other side of the board.
2. **Wire it.** Its connections to the placed parts show as dashed lines, and the rest of the board fades back.
   Pick **Wire**, click the hole where the wire starts, click a hole at each bend, and press Enter or click the last
   hole again. A wire that starts at a placed part's pin can be that pin's own leg: the editor offers it.
3. **Place the next part.** When everything placed is wired, the line at the top names the next part. A selected
   part lists the parts not placed yet that connect to it, most connections first. Click one to pick it up.

- **Wire** puts bare or insulated wire on the side you see. **Bare** and **Insulated** beside it pick the kind, and
  `W` again switches between them.
- **Solder** joins holes next to each other. Drag across holes. Solder on a hole next to other solder joins it.
- **Select** picks a part, a wire or solder. Drag a part from anywhere on its body to move it. Drag a wire's corner
  to move it, or the middle of a wire to add a corner. Drag pin 2 of a resistor or a diode to move that end alone.
  `P` lays a resistor or a diode flat, stands it on pin 1, or stands it on pin 2. Drag an off-board part's tag to
  move the hole its lead lands at.
- **Clear the board** takes every part off the board and removes every wire and solder. The boards stay. It asks
  first, and Undo brings it all back.
- **Seeing the board.** The view controls float in the top-right corner of the board's space. **Top** or
  **Bottom** says the side in view, and a click shows the other side. The turn buttons turn the view of a board a
  quarter turn left or right: the board of the selection or the cursor, else the first board. Hole names stay with
  the board, and `layout.json` does not change. The browser keeps each board's turn. Zoom with the wheel, a pinch or
  the **+** and **−** buttons. Drag the empty space around the board, or hold Space and drag, to move the view. With
  **Select**, an empty part of the board moves the view too. **Fit** shows every board and every part that hangs
  off one, below the view controls.
  **View connections** shows the dashed lines for all parts, for the selected part or the part in hand, or none.
  The eye beside a placed part hides it.
- **Parts.** Each part shows its real outline, a square on pin 1, and what shows which way it faces: the USB end of
  a XIAO, the opening of a jack, the flat side of a TO-92, the band of a diode. Point at a part to see its value and
  footprint, and at a pin to see its net. An off-board part sits below the board, with a tag on each landing hole.
  A part's legs move, turn and flip with it. A leg with `"locked": true` stays where it is.
- **Saving.** Each change saves `layout.json` about 0.3 seconds later. The server then builds and checks the
  layout, and the editor shows the problems. A save that fails is tried again, and the page asks before it closes
  on a change not saved. Undo and Redo take back changes since the editor opened.
- **Edits outside the editor.** When `layout.json` changes on disk, from a text editor or an agent, the open editor
  loads it. The file on disk wins over a change the editor has not saved yet, and the editor says so. Undo then
  starts again from the file. When `layout.json` has the wrong shape, as a list where a table belongs, the editor
  says what is wrong and changes nothing until the file is fixed.
- **Colors.** The editor uses the board colors you picked on the layout page.

| Key | What it does |
|---|---|
| `V` `W` `S` | Pick a tool: Select, Wire, Solder. `W` again switches between bare and insulated wire. |
| Arrow keys | With Select, move the selected part, wire or solder one hole, the way it looks on screen, at any turn. Otherwise, move the cursor. |
| `Enter`, Space | Act on the hole at the cursor. While you draw a wire, Space adds a bend and `Enter` finishes it. |
| `R` | Turn the selected part a quarter turn, clockwise as you see it. |
| `F` | Put the selected part on the other side of the board. |
| `P` | Lay a resistor or a diode flat, stand it on pin 1, or stand it on pin 2. |
| `T` | See the board from the top or from the bottom. |
| `Q`, `E` | Turn the view of the board a quarter turn left or right. |
| `Delete` | Remove the selection. A part goes back to the parts not placed. |
| `Esc` | Stop drawing, or clear the selection. |
| Space and drag | Move the view. A drag on the empty space around the board does too. |
| `⌘ Z`, `⇧ ⌘ Z` | Undo and Redo. On Windows and Linux, use Ctrl. |

Every tool, Undo, Redo, the view and zoom also has a button. Point at a view button to see what it does and its
key.

### Board colors

The board views come in four themes:

| Theme | Board |
|---|---|
| `green-silver` | A green board with silver pads. The default. |
| `green-gold` | A green board with gold pads. |
| `cream-copper` | A cream board with copper pads. |
| `flat` | A plain drawing. It is light in light mode and dark in dark mode. |

`green-silver`, `green-gold` and `cream-copper` look like a real board, so they stay the same in dark mode. Only the
page around the board changes. Pick a theme, and change single colors, in the project's `pyproject.toml`:

```toml
[tool.uglyboard]
theme = "green-gold"

[tool.uglyboard.colors]
rat = "#ff8800"
```

A color is `"#rrggbb"`. A changed color applies in light and dark mode. The color names are `board`, `board_edge`,
`pad`, `pad_edge`, `hole`, `body`, `body_edge`, `body_outline`, `ghost` (a part on the other side), `lead` (a part
pin), `lead_outline`, `bare` and `bare_outline` (bare wire and legs), `wire` and `wire_outline` (insulated wire
and jumpers), `blob` and `blob_edge` (solder), `rat` (a connection still to wire),
`rat_outline`, `label` (the hole names on the edge), `chip`, `chip_text`, `offb` and `offb_text` (the label of a
part off the board). A name or a value that is not one of these is a problem in `uglyboard check` and
`uglyboard build`.

Text needs a contrast ratio of 4.5:1 or more against what it sits on, and a line needs 3:1. The built-in themes
pass every pair. When the project's colors fail a pair, `uglyboard build` says which and still finishes, and
`layout.html` lists the pair at the top.

On `layout.html`, the **Board colors** picker switches the theme at once. The browser remembers the choice, and the
page writes no files. **Custom** shows a color picker for each color, starting from the theme on show, with each
pair's contrast ratio as you change it. **Copy settings** copies the `pyproject.toml` lines for those colors.
**Reset** starts again from the theme Custom started from.

### Boards

| Preset | Board | Holes |
|---|---|---|
| `proto-60x40` | 60 × 40 mm | 20 × 14 |
| `proto-70x30` | 70 × 30 mm | 24 × 10 |
| `proto-70x50` | 70 × 50 mm | 24 × 18 |
| `proto-80x20` | 80 × 20 mm | 28 × 6 |
| `proto-90x70` | 90 × 70 mm | 31 × 26 |

Each is a two-sided protoboard with plated holes: 2.54 mm apart, 1.0 mm across, with 2.0 mm pads, on a 1.6 mm board.
The holes sit centered on the board. A mounting hole 2.5 mm across sits 2 mm in from both edges at each corner.

A board can also set `copper` to `"bottom"` (a perfboard), `mounting_holes` (a list of `[x, y, diameter]` in mm),
`groups` (holes joined on the board, as breadboard strips), and `labels`, which names the holes:
`{"rows": "letters", "cols": "numbers", "first": "top-left"}` is the default. `rows` and `cols` are each
`"letters"` or `"numbers"`. `first` is the corner, seen from the top, where the names start.

## Footprints

A footprint is a friendly name, or a KiCad ID such as `Package_TO_SOT_THT:TO-92_Inline`.

| Name | Footprint |
|---|---|
| `axial-0.3in`, `axial-0.4in` | Resistor, 7.62 or 10.16 mm between the holes |
| `do35-0.3in` | DO-35 diode, pins `K` and `A` |
| `to92` | TO-92, pads 1 to 3 in a row. On a board its legs spread to 3 holes in a row. |
| `tactile-6mm` | 6 mm push button. Its legs bend to 3 × 2 holes. Each pin has two legs, joined inside. |
| `trimmer-3386` | 3386 trimmer, vertical. Pins 1 and 3 two holes apart, the wiper (2) one hole to the side. |
| `buzzer-12mm` | 12 mm buzzer, pins `+` and `-` |
| `pot-9mm` | 9 mm pot, vertical |
| `header-1xN`, `socket-1xN` | One row of N pins at 2.54 mm, as `header-1x7` |
| `xiao` | Seeed XIAO, built in: pins `D0` to `D10`, `5V`, `GND` and `3V3` |
| `trrs-breakout` | TRRS jack breakout board on a 1 × 4 header, built in: pins `sleeve`, `ring2`, `ring1`, `tip` |
| `smartcool-jack` | Switched jack breakout board on a 1 × 5 header, built in: pins `sleeve`, `ring`, `ring_sw`, `tip_sw`, `tip` (1 to 5) |

Footprints come from [KiCad's footprint library](https://gitlab.com/kicad/libraries/kicad-footprints), release
10.0.8. The library is licensed under CC-BY-SA 4.0 with the KiCad libraries exception, which lets you use the
footprints in your own designs under any license. uglyboard does not ship the library. It downloads each footprint
a project uses once, into `~/.cache/uglyboard/` (or `$UGLYBOARD_CACHE`).

## Contributing

`make help` lists the targets. `make check` runs what CI runs. [CLAUDE.md](CLAUDE.md) has the workflow and the
writing rules.

## License

MIT. See [LICENSE](LICENSE).
