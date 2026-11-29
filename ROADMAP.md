# Roadmap

Future work on uglyboard, in build order. When an item is done, move it into `CHANGELOG.md` and delete it here.

Each item has:
- **What:** the problem or the feature, as you'd notice it using the tool.
- **How:** what to change, and anything already known about where.
- **Done when:** how to tell it works.

## Live server

- **What:** `uglyboard serve` shows the project's pages in a browser, and they update a second after a file
  changes.
- **How:** Serve the project folder at `http://127.0.0.1:<port>`, never `0.0.0.0`. Poll file times (stdlib only),
  rebuild on change, and push a reload to open pages over Server-Sent Events. Every served page gets a small reload
  script, and still works when opened from disk. The server writes only `layout.json` and `build.json`, only
  inside the project folder, and refuses any path that resolves outside it.
- **Done when:** editing `netlist.toml` updates the open schematics page within about a second, a request to write
  `../anything` is refused, and the server cannot be reached from another machine.

## Boards and the layout editor

- **What:** A browser editor places parts on one or two boards, on either side, and draws typed traces. `uglyboard
  build` draws the board from the top and from the solder side.
- **How:**
  - Board definitions: hole grid, pitch (2.54 mm by default), size, thickness, edge offsets, hole and pad size,
    copper on one side or both, and optional joined hole groups (breadboard-style rows and rails). Presets for the
    owner's boards.
  - The editor is plain JS on an SVG canvas, served by `uglyboard serve`. Parts snap to holes. R rotates a part.
    F moves a part to the other side. Off-board parts become a pad block with wires leaving the board. Two boards,
    A and B, side by side.
  - Ratsnest lines for every connection not yet made.
  - Trace types, each with a color and its own rules: bare wire, insulated wire, solder bridge, bent component
    leg and top-side jumper. Solder blobs join neighboring holes into one node.
  - Live checks: unrouted connections, shorts, a bare wire passing a pad of another net, a hole used twice,
    overlapping parts on one side, and parts on opposite sides that collide.
  - Saves to `layout.json` through the server, and reloads when `layout.json` changes on disk.
- **Done when:** the Vail XIAO parts can be placed on a 70 × 30 mm preset, wired by hand, saved, reloaded and
  drawn. Every check fires on a deliberate example. An edit to `layout.json` in a text editor shows in the open
  editor.

## Autorouter

- **What:** `uglyboard route`, and a button in the editor, route the connections not yet made.
- **How:** A* on the hole grid, one net at a time, shortest first, with rip-up and retry. A cost for each trace
  type and each bend, a penalty for each crossing (insulated wire only) and a larger one for each jumper. Locked
  traces stay. Blobs and joined hole groups count as connected.
- **Done when:** it routes the Vail XIAO layout with no shorts and reports any connection it could not route.
  Running it twice gives the same result.

## A second board and headers

- **What:** A net that crosses from board A to board B gets a header pin.
- **How:** The tool proposes the header and its pin order, male on one board and female on the other. For a
  stacked board, board B's header is mirrored so the headers meet when B is flipped on top. The overlap check
  covers parts under the stacked board.
- **Done when:** moving the Vail XIAO buttons to board B gives a header, its pin list and both board views.

## Wire list and build checklist

- **What:** `uglyboard wires`, and a page, list every connection with its wire, length, gauge and strip length.
  Each row can be ticked as it is built.
- **How:** Length is the path on the layout, plus slack, bends and the board thickness where a wire passes
  through. Gauge comes from the trace type and the net's `current` (30 AWG for signals by default). Strip length is
  given for each end. Progress saves to `build.json` through the server. The layout view highlights the selected
  connection. The page prints cleanly.
- **Done when:** the Vail XIAO wire list is complete and the owner can build from it, ticking rows as they go.

## Suggest footprint names

- **What:** When `uglyboard check` finds a footprint name it does not know, it suggests the closest names it does.
- **How:** `difflib.get_close_matches` over the friendly names in `footprints.py`, in the message the check
  already prints.
- **Done when:** `to93` gets "Did you mean to92?", and a name with no close match gets no suggestion.

## Later

Not in the first version. The data keeps heights, sides and KiCad footprint IDs so these fit in later.

- KiCad netlist and `.kicad_pcb` export.
- STEP through KiCad's own exporter, with an OBJ or STL fallback.
- Custom parts drawn in TOML.
- Stripboard.
- A 3D view.
