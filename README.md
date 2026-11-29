# uglyboard

Plan hand-wired perfboard and protoboard builds from a netlist. uglyboard is a command-line tool and a browser
editor. It takes a build from a list of parts and connections to a finished board:

- **Netlist.** `netlist.toml` lists the parts and what connects to what. Everything else is checked against it.
- **Schematics.** Drafting-sheet drawings as SVG, a web page and markdown, in light and dark.
- **Layout.** Place parts on one or two boards, on either side, and draw the wires hole to hole.
- **Routing.** An autorouter finds wires for the connections not yet made.
- **Wire list.** Each connection's wire type, length, gauge and strip length, with a checklist for the build.
- **Live pages.** The pages in your browser update as you or an agent edit the project files.

**Status:** early. `build`, `check` and `serve` work on the netlist, the schematics and a hand-written
`layout.json`. The layout editor, the autorouter and the wire list are not built yet. [ROADMAP.md](ROADMAP.md) has
the plan.

## Install

uglyboard needs Python 3.12 or newer. It uses only the Python standard library.

As a command, with [uv](https://docs.astral.sh/uv/):

```sh
uv tool install git+https://github.com/W7YFR/uglyboard
```

In a project, pinned to a release tag so every build of the project uses the same version of the tool:

```sh
uv add "uglyboard @ git+https://github.com/W7YFR/uglyboard@v0.1.0"
```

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
| `[[parts]]` | `ref` (or `refs` for several of one value), `value`, `footprint`, `pins`, `offboard`, `notes`, and `height` in mm. A ref starts with a letter, then letters, digits, `_` or `-`. |
| `[[nets]]` | `name`, `pins` as `REF.pin`, `current` in mA, and `notes`. A pin can be on one net only. |
| `[[sections]]` | `title` and `text`, as markdown. |

A part needs a `footprint`, or a `pins` list when it has none. With a footprint, a pin is a pad name (`T1.2`), a
name from the part's `pins` table (`T1.B`), or a name the footprint gives (`D1.K` on `do35-0.3in`).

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

`layout.json` says which board each part sits on, where, and which wires join the holes. uglyboard reads it, and the
editor (not built yet) will write it.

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
  `offboard` makes a row of pads where the part's wires leave the board. A part with no entry is not placed yet.
- **Traces.** `type` is `bare` (bare wire, soldered at each corner), `insulated`, `jumper` (on the top), `bridge`
  (a solder bridge between two neighboring holes) or `leg` (a part's own lead bent along the board, with `part`
  and `pin`). `side` is the bottom unless you say otherwise. On a side with no copper, a bare wire joins only its
  two ends. Bare wires and legs run along rows and columns.
- **Blobs.** A blob joins holes that touch, left, right, above or below, with solder. It needs copper on its side.
- `parts`, `traces` and `blobs` can each carry a `note`. Any other key is an error.

`uglyboard check` reports the layout's problems: a short, a bare wire over the pad of another net, a hole with two
parts in it, parts that overlap, a body over a lead coming through from the other side, and anything on a mounting
hole. A problem makes `check` fail.

Connections still to wire and parts not placed yet are not problems. They are the work left in a layout you are
still building. `check` sums them up in one line, such as `46 connections still to wire and 2 parts not placed.`,
and still passes. `uglyboard check --todo` lists them, grouped by net, by hole name. `uglyboard check --complete`
fails while any are left, for a project that should be finished. `uglyboard serve` shows problems at the top of each
page, and never the work still to do.

`uglyboard build` draws the board from the top and from the bottom, with a dashed line for each connection still to
wire. It writes both views to `out/layout.html`, which the schematics page links to. Below the views, the page lists
the problems, then the connections still to wire, by net. `out/layout-report.json` holds both lists.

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
pin), `lead_outline`, `wire`, `wire_outline`, `blob`, `blob_edge`, `rat` (a connection still to wire),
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
