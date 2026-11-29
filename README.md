# uglyboard

Plan hand-wired perfboard and protoboard builds from a netlist. uglyboard is a command-line tool and a browser
editor. It takes a build from a list of parts and connections to a finished board:

- **Netlist.** `netlist.toml` lists the parts and what connects to what. Everything else is checked against it.
- **Schematics.** Drafting-sheet drawings as SVG, a web page and markdown, in light and dark.
- **Layout.** Place parts on one or two boards, on either side, and draw the wires hole to hole.
- **Routing.** An autorouter finds wires for the connections not yet made.
- **Wire list.** Each connection's wire type, length, gauge and strip length, with a checklist for the build.
- **Live pages.** The pages in your browser update as you or an agent edit the project files.

**Status:** early. `uglyboard --version` and `uglyboard --help` work. `build`, `check` and `serve` are not built
yet. [ROADMAP.md](ROADMAP.md) has the plan.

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
| `uglyboard build [project]` | Writes the netlist page, the schematics and the board views. |
| `uglyboard check [project]` | Prints each problem in the netlist and the drawing on its own line. |
| `uglyboard serve [project]` | Serves the project's pages at `127.0.0.1` and reloads them when a file changes. |

`project` is the project folder. The default is the current folder. Every command gives the same output for the
same files, and prints problems as plain text.

## A project

A project holds only its own data:

```
my-build/
  pyproject.toml   # uglyboard as a dependency, pinned to a tag
  netlist.toml     # parts and nets
  schematic.py     # the drawing: sheets of parts placed by coordinates
  layout.json      # boards, part positions and wires (from the editor, or by hand)
  build.json       # which wires are done
  out/             # generated pages and SVGs
```

A short `netlist.toml`:

```toml
[[parts]]
ref = "U1"
footprint = "xiao"
value = "Seeed XIAO SAMD21"

[[parts]]
ref = "R2"
footprint = "axial-0.4in"
value = "1k"

[[parts]]
ref = "J2"
footprint = "jack-3.5mm"
offboard = true

[[nets]]
name = "SIDETONE"
pins = ["U1.D10", "R2.1"]

[[nets]]
name = "HP"
pins = ["R2.2", "J2.T"]
current = 3  # mA
```

uglyboard only reads `netlist.toml`. It never writes it.

The netlist format is not final until the first release that reads it.

## Footprints

Part footprints come from [KiCad's footprint library](https://gitlab.com/kicad/libraries/kicad-footprints). The
library is licensed under CC-BY-SA 4.0 with the KiCad libraries exception, which lets you use the footprints in
your own designs under any license. uglyboard does not ship the library. It downloads the footprints a project uses
from one pinned KiCad release into a cache folder (`~/.cache/uglyboard/`).

## Contributing

`make help` lists the targets. `make check` runs what CI runs. [CLAUDE.md](CLAUDE.md) has the workflow and the
writing rules.

## License

MIT. See [LICENSE](LICENSE).
