# Roadmap

Future work on uglyboard, in build order. When an item is done, move it into `CHANGELOG.md` and delete it here.

Each item has:
- **What:** the problem or the feature, as you'd notice it using the tool.
- **How:** what to change, and anything already known about where.
- **Done when:** how to tell it works.

## The layout editor

- **What:** A browser editor places parts on one or two boards, on either side, and draws the wires, blobs and
  bridges. It writes `layout.json`.
- **How:**
  - Plain JS on an SVG canvas, served by `uglyboard serve`. Parts snap to holes. R rotates a part. F moves a part
    to the other side. Off-board parts are a row of pads. Two boards, A and B, side by side.
  - Ratsnest lines for every connection not yet made, from `out/layout-report.json`.
  - Each trace type with its color, drawn hole to hole.
  - The checks live in Python only. The editor saves `layout.json`, the server rebuilds, and the editor reads the
    problems and the ratsnest from `out/layout-report.json` on the "built" event.
  - Reloads when `layout.json` changes on disk, but not after its own save.
- **Done when:** the Vail XIAO parts can be placed on a 70 × 30 mm board, wired by hand, saved, reloaded and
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

## Wire colors by net and by wire

- **What:** Wires on the screen match the wire stock on the bench. All grounds can be black and all 5V red, and one
  wire can have its own color.
- **How:**
  - A color per net in the project, such as GND black and 5V red. Every wire on that net takes it.
  - An optional `color` key on a trace in `layout.json`, which wins over the net's color. It is a new key, so
    layouts written before it still load.
  - Colors by everyday name (black, red, yellow, white and the other common wire colors) or `#rrggbb`.
  - Each colored wire gets a light or dark outline, picked for contrast with the board. `check` warns when a wire
    color is still hard to see on the project's theme.
  - Wire types still differ by width and dash. Connections still to wire keep the theme's color, so they never
    look like a wire that is in place.
  - The wire list uses the same color names.
- **Done when:** the Vail XIAO layout draws GND black and 5V red, one wire with its own color wins over its net,
  and a wire color that is hard to see on the board gets a warning.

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
