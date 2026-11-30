"""layout.json: the boards, where each part sits, and the wires between holes.

    {
      "version": 1,
      "boards": [{"id": "A", "preset": "proto-70x30"}],
      "parts": {
        "U1":  {"board": "A", "side": "top", "at": [3, 2], "rotate": 0},
        "VR1": {"board": "A", "side": "bottom", "at": [10, 4], "rotate": 90},
        "TP1": {"board": "A", "offboard": true, "at": [20, 0]}
      },
      "traces": [
        {"type": "bare", "board": "A", "path": [[3, 2], [3, 5], [7, 5]]},
        {"type": "leg", "part": "R1a", "pin": "1", "board": "A", "path": [[4, 4], [4, 6]]}
      ],
      "blobs": [{"board": "A", "holes": [[4, 4], [5, 4], [4, 5], [5, 5]]}]
    }

Every [col, row] is a hole in the top view, counted from the board's top-left hole, for both sides: a part or a
trace on the bottom is still given in top-view holes. Only the bottom-view drawing mirrors.

- A part's `at` is the hole of its anchor pad: the pad named "1" when the footprint has one, else the footprint's
  first pad. `rotate` (0, 90, 180 or 270) turns the part clockwise around that hole, in the top view. `side`
  "bottom" flips the part over, left to right, before it turns. A part with no entry is not placed yet.
- An axial part, a resistor or a diode with leads, can give both ends: pin 1 at `at` and pin 2 at `to`, any hole.
  One hole apart, the part stands up, with the body over the hole of the pin `stand` names (pin 1 when it names
  none). Farther apart, it lies flat between them, at any angle, if its body and a bend at each end fit.
- An off-board part is wired in from outside the board. `at` is the landing hole of its pin 1, the hole its flying
  lead is soldered to. `lands` gives the landing hole of any other pin, as {"2": [5, 0]}. A pin it does not name
  lands in a row to the right of pin 1.
- Trace types. `bare` is bare wire. On a side with copper it touches every pad it passes near, so it joins them all.
  On a side with no copper it joins only its two ends, and must not pass the lead of another net. `leg` is a part's
  own lead bent along the board: bare rules, and it starts at its pin's hole. `insulated` and `jumper` join only
  their two ends and may cross anything. `bridge` is a solder bridge between two neighboring holes. Wires run from
  hole to hole at any angle, with any number of bends. Both sides of a board follow the same rules.
- A trace's `side` defaults to the bottom, a jumper's to the top, and a leg's to the side away from its part's
  body. Write `side` to put it on the other side.
- A blob joins holes that touch: left, right, above or below each other, not on a diagonal.
- A bridge or a blob needs copper on its side.
- Parts, traces and blobs can carry a `note`.
"""

from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from uglyboard.board import Board, make_board
from uglyboard.check import Pins
from uglyboard.kicad import Footprint, Point, Shape, convex_hull, inside
from uglyboard.netlist import Netlist, Part, Problem, split_pin

FILE = "layout.json"
VERSION = 1
SIDES = ("top", "bottom")
TRACE_TYPES = ("bare", "insulated", "bridge", "leg", "jumper")
GRID_TOLERANCE = 0.15  # mm a pad may be off the grid and still round to a hole
WIRE = 0.6  # mm, the width of a wire, for the pads it touches
REACH_PIN = 3.0  # mm of a wire, before a part's pin it ends at, that may run under the part's body
BEND = 1.5  # mm of straight lead past each end of an axial part's body before it bends down
# Axial parts, whose leads bend to any length: a resistor or a diode with a lead out of each end.
AXIAL = re.compile(r"^(Resistor_THT:R_Axial_|Diode_THT:D_(DO-|.*_Axial_))")

TOP_KEYS = {"version", "boards", "parts", "traces", "blobs"}
PART_KEYS = {"board", "side", "at", "rotate", "offboard", "note", "to", "stand", "lands"}
TRACE_KEYS = {"type", "board", "side", "path", "part", "pin", "locked", "note"}
BLOB_KEYS = {"board", "side", "holes", "note"}

Hole = tuple[int, int]
Node = tuple[str, int, int]  # (board id, col, row)


@dataclass
class PlacedPin:
    ref: str
    pin: str  # the pad name
    node: Node
    net: str | None


@dataclass
class PlacedPart:
    ref: str
    board: str
    side: str
    at: Hole
    rotate: int
    offboard: bool
    pins: list[PlacedPin] = field(default_factory=list)
    body: tuple[float, float, float, float] | None = None  # mm box, top view, board coordinates
    shape: Shape | None = None  # the body's outline, mm, top view, board coordinates
    marks: list[tuple[Point, ...]] = field(default_factory=list)
    pose: str = ""  # an axial part's pose in words, as "flat, 6 holes"


@dataclass
class Pose:
    """A part's shape on a board, in one pose: each pin as (pad name, columns, rows) from the anchor hole, and its
    body in mm from the anchor hole's center: a box around the body and its pads, the outline, and the marks."""

    pins: list[tuple[str, int, int]]
    box: tuple[float, float, float, float] | None = None
    shape: Shape | None = None
    marks: list[tuple[Point, ...]] = field(default_factory=list)
    words: str = ""


@dataclass
class Trace:
    index: int
    type: str
    board: str
    side: str
    path: list[Hole]
    part: str | None = None
    pin: str | None = None
    locked: bool = False


@dataclass
class Blob:
    index: int
    board: str
    side: str
    holes: list[Hole]


@dataclass
class Layout:
    boards: dict[str, Board] = field(default_factory=dict)
    parts: dict[str, PlacedPart] = field(default_factory=dict)
    traces: list[Trace] = field(default_factory=list)
    blobs: list[Blob] = field(default_factory=list)
    listed: set[str] = field(default_factory=set)  # refs layout.json names, placed or not

    def name(self, node: Node | list) -> str:
        """A hole's bare name, as C12."""
        return self.boards[node[0]].hole_name((node[1], node[2]))

    def label(self, node: Node | list) -> str:
        """A hole as a message names it, as "hole C12", with its board when there is more than one. "hole" keeps a
        name such as R2 from reading as a part."""
        name = f"hole {self.name(node)}"
        return name if len(self.boards) == 1 else f"{name} on board {node[0]}"


@dataclass
class Report:
    """A layout's problems (mistakes), and its work still to do: connections still to wire, and parts not placed."""

    problems: list[Problem] = field(default_factory=list)
    ratsnest: list[dict] = field(default_factory=list)  # {net, from: [board, c, r], to: [board, c, r], text, ...}
    unplaced: list[str] = field(default_factory=list)

    @property
    def has_todo(self) -> bool:
        return bool(self.ratsnest or self.unplaced)

    def todo_summary(self) -> str:
        """One sentence, as "46 connections still to wire and 2 parts not placed." Empty when nothing is left."""
        bits = []
        if self.ratsnest:
            n = len(self.ratsnest)
            bits.append(f"{n} connection{'' if n == 1 else 's'} still to wire")
        if self.unplaced:
            n = len(self.unplaced)
            bits.append(f"{n} part{'' if n == 1 else 's'} not placed")
        return f"{_sentence(' and '.join(bits))}." if bits else ""

    def by_net(self) -> list[tuple[str, list[str]]]:
        """The connections still to wire, grouped by net, in netlist order."""
        groups: dict[str, list[str]] = {}
        for r in self.ratsnest:
            groups.setdefault(r["net"], []).append(r["text"])
        return list(groups.items())

    def as_json(self, layout: Layout | None, editor: dict | None = None) -> str:
        """The report as JSON. `editor` adds what the layout editor draws from: see editor_data."""
        parts = {}
        for ref, p in sorted((layout.parts if layout else {}).items()):
            parts[ref] = {
                "board": p.board,
                "side": p.side,
                "offboard": p.offboard,
                "body": [round(v, 3) for v in p.body] if p.body else None,
                "shape": shape_json(p.shape),
                "pins": [
                    {"pin": q.pin, "hole": [q.node[1], q.node[2]], "name": layout.name(q.node), "net": q.net}
                    for q in p.pins
                ],
            }
        return json.dumps(
            {
                "problems": [str(p) for p in self.problems],
                "todo": self.todo_summary(),
                "ratsnest": self.ratsnest,
                "unplaced": self.unplaced,
                "parts": parts,
                **(editor or {}),
            },
            indent=1,
            ensure_ascii=False,
        )


# ---- the grid --------------------------------------------------------------- #


def anchor_index(fp: Footprint) -> int:
    """The anchor pad: the pad named "1" when there is one, else the first pad."""
    for i, p in enumerate(fp.pads):
        if p.name == "1":
            return i
    return 0


def pad_offsets(fp: Footprint, pitch: float) -> list[tuple[str, int, int]] | None:
    """(pad name, columns, rows) from the anchor pad for each pad, top view, unturned. None when the pads are off
    the grid and the footprint gives no holes."""
    a = anchor_index(fp)
    if fp.holes is not None:
        ac, ar = fp.holes[a]
        return [(p.name, c - ac, r - ar) for p, (c, r) in zip(fp.pads, fp.holes, strict=True)]
    ax, ay = fp.pads[a].x, fp.pads[a].y
    out = []
    for p in fp.pads:
        fc, fr = (p.x - ax) / pitch, (p.y - ay) / pitch
        c, r = round(fc), round(fr)
        if abs(fc - c) * pitch > GRID_TOLERANCE or abs(fr - r) * pitch > GRID_TOLERANCE:
            return None
        out.append((p.name, c, r))
    return out


def turn(dc: float, dr: float, side: str, rotate: int) -> tuple[float, float]:
    """An offset from the anchor, flipped for the bottom side, then turned clockwise in the top view."""
    if side == "bottom":
        dc = -dc
    for _ in range((rotate // 90) % 4):
        dc, dr = -dr, dc
    return dc, dr


def segment_distance(a: Point, b: Point, p: Point) -> tuple[float, float]:
    """How far p is from the segment a to b, and where along it the nearest point is, from 0 at a to 1 at b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy) if dx or dy else 0.0
    t = max(0.0, min(1.0, t))
    return math.dist((a[0] + t * dx, a[1] + t * dy), p), t


def wire_holes(path: list[Hole], board: Board, reach: float) -> list[Hole]:
    """Every hole whose center is within `reach` mm of a wire along the path, in order along the path."""
    out: list[Hole] = []
    for a, b in zip(path, path[1:], strict=False):
        pa, pb = board.xy(a), board.xy(b)
        near = []
        for c in range(min(a[0], b[0]) - 1, max(a[0], b[0]) + 2):
            for r in range(min(a[1], b[1]) - 1, max(a[1], b[1]) + 2):
                if board.has((c, r)):
                    d, t = segment_distance(pa, pb, board.xy((c, r)))
                    if d <= reach:
                        near.append((t, (c, r)))
        out += [h for _, h in sorted(near)]
    return list(dict.fromkeys(out))


def reach(board: Board, side: str) -> float:
    """How near a wire on a side passes a hole and touches it: the pad on a side with copper, else the lead."""
    return (board.pad if board.copper_on(side) else board.hole) / 2 + WIRE / 2


def touches(a: Hole, b: Hole) -> bool:
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1


# ---- reading ---------------------------------------------------------------- #


def _hole(v) -> Hole | None:
    if isinstance(v, list) and len(v) == 2 and all(isinstance(x, int) and not isinstance(x, bool) for x in v):
        return (v[0], v[1])
    return None


def _path(v) -> list[Hole] | None:
    if not isinstance(v, list):
        return None
    holes = [_hole(h) for h in v]
    return None if any(h is None for h in holes) else holes  # type: ignore[return-value]


def load(path: Path, nl: Netlist, pins: Pins) -> tuple[Layout | None, list[Problem]]:
    """Read layout.json and place each part. Returns None in place of the layout when the file cannot be read."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return None, [Problem(FILE, "", f"The file is not valid JSON: {e.msg}.", e.lineno)]
    if not isinstance(data, dict):
        return None, [Problem(FILE, "", 'The file must hold one JSON object, as {"version": 1, ...}.')]
    return parse(data, nl, pins)


def parse(data: dict, nl: Netlist, pins: Pins) -> tuple[Layout, list[Problem]]:
    lay = Layout()
    problems: list[Problem] = []

    def bad(item: str, message: str) -> None:
        problems.append(Problem(FILE, item, message))

    for key in sorted(set(data) - TOP_KEYS):
        bad(key, f"{key} is not a layout key. The keys are {', '.join(sorted(TOP_KEYS))}.")
    if data.get("version", VERSION) != VERSION:
        bad("version", f"This uglyboard reads layout version {VERSION}. The file says {data.get('version')}.")

    for i, spec in enumerate(data.get("boards", []) if isinstance(data.get("boards", []), list) else []):
        board, messages = make_board(spec, f"boards[{i + 1}]")
        for m in messages:
            item, _, msg = m.partition(": ")
            bad(item, msg)
        if board is not None:
            if board.id in lay.boards:
                bad(f"board {board.id}", f"Two boards have the id {board.id}.")
            else:
                lay.boards[board.id] = board
    if not isinstance(data.get("boards", []), list):
        bad("boards", 'boards must be a list, as [{"id": "A", "preset": "proto-70x30"}].')

    net_of = nets_by_pin(nl, pins)

    parts = data.get("parts", {})
    if not isinstance(parts, dict):
        bad("parts", 'parts must be a table of refs, as {"U1": {"board": "A", "at": [3, 2]}}.')
        parts = {}
    for ref, spec in parts.items():
        lay.listed.add(ref)
        placed = _place(ref, spec, nl, pins, lay, net_of, bad)
        if placed:
            lay.parts[ref] = placed

    traces = data.get("traces", [])
    for i, spec in enumerate(traces if isinstance(traces, list) else []):
        trace = _trace(i, spec, lay, bad)
        if trace:
            lay.traces.append(trace)
    blobs = data.get("blobs", [])
    for i, spec in enumerate(blobs if isinstance(blobs, list) else []):
        blob = _blob(i, spec, lay, bad)
        if blob:
            lay.blobs.append(blob)
    return lay, problems


def nets_by_pin(nl: Netlist, pins: Pins) -> dict[str, str]:
    """The net of each pin, by its canonical name, as "R1.1"."""
    net_of: dict[str, str] = {}
    for net in nl.nets:
        for text in net.pins:
            if parsed := split_pin(text):
                net_of.setdefault(pins.canonical(*parsed), net.name)
    return net_of


def _place(ref, spec, nl: Netlist, pins: Pins, lay: Layout, net_of, bad) -> PlacedPart | None:
    item = f"part {ref}"
    part = nl.parts.get(ref)
    if part is None:
        bad(item, f"{ref} is not a part in the netlist.")
        return None
    if not isinstance(spec, dict):
        bad(item, 'Each part must be a table, as {"board": "A", "at": [3, 2]}.')
        return None
    for key in sorted(set(spec) - PART_KEYS):
        bad(item, f"{key} is not a part key. The keys are {', '.join(sorted(PART_KEYS))}.")
    board = lay.boards.get(spec.get("board"))
    if board is None:
        bad(item, f"The part names board {spec.get('board')}, which is not in boards.")
        return None
    side = spec.get("side", "top")
    rotate = spec.get("rotate", 0)
    at = _hole(spec.get("at"))
    offboard = spec.get("offboard", part.offboard)
    if side not in SIDES:
        bad(item, 'side must be "top" or "bottom".')
        return None
    if type(rotate) is not int or rotate not in (0, 90, 180, 270):
        bad(item, "rotate must be 0, 90, 180 or 270.")
        return None
    if at is None:
        bad(item, "at must be a hole, as [3, 2].")
        return None
    if not isinstance(offboard, bool):
        bad(item, "offboard must be true or false.")
        return None

    to = spec.get("to")
    if to is not None:
        to = _hole(to)
        if to is None:
            bad(item, "to must be a hole, as [7, 2].")
            return None
    if offboard and (to is not None or "stand" in spec):
        bad(
            item,
            "An off-board part has no body on the board, so to and stand do nothing. "
            "Its leads land at at and at the holes lands gives.",
        )
        return None
    if to is not None and "rotate" in spec:
        bad(item, "rotate does nothing when to gives both ends. Take rotate out, or take to out.")
        return None
    stand = spec.get("stand")
    if stand is not None and (to is None or not isinstance(stand, str)):
        bad(item, 'stand names the pin whose end stands over its hole, as "stand": "2", with to.')
        return None
    lands = spec.get("lands")
    if lands is not None:
        if not offboard:
            bad(item, "Only an off-board part takes lands, the holes its flying leads land at.")
            return None
        if not isinstance(lands, dict) or any(_hole(v) is None for v in lands.values()):
            bad(item, 'lands gives a hole for a pin, as {"2": [5, 0]}.')
            return None

    placed = PlacedPart(ref, board.id, side, at, rotate, offboard)
    if to is not None:
        shape = axial_pose(part, pins, board, side, (to[0] - at[0], to[1] - at[1]), stand)
    else:
        shape = pose(part, pins, board, side, rotate, offboard)
    if isinstance(shape, str):
        if shape:
            bad(item, shape)
        return None
    holes = [(name, (at[0] + dc, at[1] + dr)) for name, dc, dr in shape.pins]
    if lands and shape.pins and shape.pins[0][0] in lands:
        bad(item, f"Pin {shape.pins[0][0]} lands at at. lands gives the holes of the other pins only.")
        return None
    if lands:
        unknown = sorted(set(lands) - {name for name, _ in holes})
        if unknown:
            bad(item, f"lands names pin {', '.join(unknown)}, and {ref} has no such pin.")
            return None
        holes = [(name, _hole(lands[name]) if name in lands else h) for name, h in holes]
    off = []
    for name, hole in holes:
        if not board.has(hole):
            off.append(hole)
        placed.pins.append(PlacedPin(ref, name, (board.id, *hole), net_of.get(pins.canonical(ref, name))))
    if off:
        bad(item, f"The part has pins off board {board.id}: {_holes(off)}.")
        return None
    if shape.box:
        ax, ay = board.xy(at)
        placed.body = (ax + shape.box[0], ay + shape.box[1], ax + shape.box[2], ay + shape.box[3])
        placed.shape = shape.shape.moved(lambda x, y: (ax + x, ay + y)) if shape.shape else None
        placed.marks = [tuple((ax + x, ay + y) for x, y in m) for m in shape.marks]
    placed.pose = shape.words
    return placed


def pose(part: Part, pins: Pins, board: Board, side: str, rotate: int, offboard: bool) -> Pose | str:
    """A part's shape on a board, on one side, turned (see Pose). An off-board part has pins only. The layout and the
    editor both place parts with this. A message in place of the shape when the part cannot sit on the board, or ""
    when the netlist already reports why."""
    if offboard:
        names = part.pin_list if part.pin_list is not None else []
        if not names and (fp := pins.footprint(part)):
            names = list(dict.fromkeys(p.name for p in fp.pads))
        return Pose([(n, *_int(turn(i, 0, side, rotate))) for i, n in enumerate(names)])
    fp = pins.footprint(part)
    if fp is None:
        if not part.footprint:
            return (
                f"{part.ref} has no footprint, so it cannot sit on a board. Give it a footprint, or make it off-board."
            )
        return ""  # The netlist check reports a footprint it cannot find.
    offsets = pad_offsets(fp, board.pitch)
    if offsets is None:
        grid = f"{board.pitch} mm grid"
        return f"The pads of {part.footprint} are off the {grid}, and the footprint gives no holes for them."
    turned = [(name, *_int(turn(dc, dr, side, rotate))) for name, dc, dr in offsets]
    a = fp.pads[anchor_index(fp)]
    # A footprint with its own holes, as a TO-92 with its legs spread, keeps its body over the middle of its holes.
    sx = sum(dc for _, dc, _ in offsets) * board.pitch / len(offsets) - sum(p.x - a.x for p in fp.pads) / len(fp.pads)
    sy = sum(dr for _, _, dr in offsets) * board.pitch / len(offsets) - sum(p.y - a.y for p in fp.pads) / len(fp.pads)

    def place(x: float, y: float) -> Point:
        return turn(x - a.x + sx, y - a.y + sy, side, rotate)

    body = body_of(part, fp)
    shape = body.moved(place)
    marks = [tuple(place(x, y) for x, y in m) for m in fp.marks]
    return Pose(turned, _box(shape, turned, board), shape, marks)


def body_of(part: Part, fp: Footprint) -> Shape:
    """The body's outline in the footprint's own mm: the netlist's `body` when it gives one, centered on the
    footprint's body, else the footprint's own outline, else its box."""
    cx, cy = (fp.body[0] + fp.body[2]) / 2, (fp.body[1] + fp.body[3]) / 2
    if part.body and "circle" in part.body:
        return Shape(circle=(cx, cy, part.body["circle"] / 2))
    if part.body:
        w, h = part.body["box"]
        return Shape(
            points=(
                (cx - w / 2, cy - h / 2),
                (cx + w / 2, cy - h / 2),
                (cx + w / 2, cy + h / 2),
                (cx - w / 2, cy + h / 2),
            )
        )
    if fp.shape:
        return fp.shape
    x0, y0, x1, y1 = fp.body
    return Shape(points=((x0, y0), (x1, y0), (x1, y1), (x0, y1)))


def _box(shape: Shape, turned, board: Board) -> tuple[float, float, float, float]:
    """A box around the body and the pads, mm from the anchor hole."""
    x0, y0, x1, y1 = shape.box()
    r = board.pad / 2
    xs = [x0, x1] + [v for _, dc, _ in turned for v in (dc * board.pitch - r, dc * board.pitch + r)]
    ys = [y0, y1] + [v for _, _, dr in turned for v in (dr * board.pitch - r, dr * board.pitch + r)]
    return (min(xs), min(ys), max(xs), max(ys))


def axial(part: Part, fp: Footprint | None) -> tuple[float, float] | None:
    """An axial part's body length and diameter in mm, or None for any other part."""
    if fp is None or not fp.kicad_id or not AXIAL.match(fp.kicad_id) or len(fp.pad_names) != 2 or len(fp.pads) != 2:
        return None
    x0, y0, x1, y1 = body_of(part, fp).box()
    return max(x1 - x0, y1 - y0), min(x1 - x0, y1 - y0)


def flat_holes(size: tuple[float, float], pitch: float) -> int:
    """The fewest holes apart an axial part's pins can be, lying flat."""
    return math.ceil((size[0] + 2 * BEND) / pitch - 1e-6)


def axial_pose(part: Part, pins: Pins, board: Board, side: str, d: Hole, stand: str | None) -> Pose | str:
    """An axial part with pin 1 at the anchor hole and pin 2 `d` holes from it: standing when the pins are next to
    each other, else lying flat between them. A message when it can do neither."""
    fp = pins.footprint(part)
    size = axial(part, fp)
    if size is None:
        if fp is None:
            return ""
        return f"Only a resistor or a diode with leads can give both ends with to. {part.ref} has {part.footprint}."
    one = fp.pads[anchor_index(fp)]
    two = next(p for p in fp.pads if p is not one)
    turned = [(one.name, 0, 0), (two.name, d[0], d[1])]
    length, diameter = size
    apart = math.hypot(*d)
    p = board.pitch
    if d == (0, 0):
        return (
            f"{part.ref}'s pin {one.name} and pin {two.name} are in the same hole. Put pin {two.name} in another hole."
        )
    if max(abs(d[0]), abs(d[1])) == 1:
        up = stand or one.name
        if up not in (one.name, two.name):
            return f"stand names pin {up}, and {part.ref} has pins {one.name} and {two.name}."
        at = (0.0, 0.0) if up == one.name else (d[0] * p, d[1] * p)
        shape = Shape(circle=(at[0], at[1], diameter / 2))
        return Pose(turned, _box(shape, turned, board), shape, [], f"standing on pin {up}")
    least = flat_holes(size, p)
    if stand is not None:
        return (
            f"stand works only when {part.ref} stands up, with to one hole from at. "
            f"{part.ref} lies flat, so take stand out."
        )
    if apart * p < length + 2 * BEND - 1e-6:
        n = f"{apart:.0f}" if abs(apart - round(apart)) < 0.05 else f"{apart:.1f}"
        return (
            f"{part.ref}'s leads are {n} holes apart. Lay it flat {least} holes or more apart, "
            "or stand it up 1 hole apart."
        )
    # Lying flat: the footprint's body, turned to lie along the line from pin 1 to pin 2.
    ux, uy = d[0] / apart, d[1] / apart
    fx, fy = two.x - one.x, two.y - one.y
    fl = math.hypot(fx, fy) or 1.0
    fx, fy = fx / fl, fy / fl
    fmx, fmy = (one.x + two.x) / 2, (one.y + two.y) / 2
    mx, my = d[0] * p / 2, d[1] * p / 2

    def place(x: float, y: float) -> Point:
        t, n = (x - fmx) * fx + (y - fmy) * fy, -(x - fmx) * fy + (y - fmy) * fx
        return (mx + t * ux - n * uy, my + t * uy + n * ux)

    shape = body_of(part, fp).moved(place)
    marks = [tuple(place(x, y) for x, y in m) for m in fp.marks]
    n = f"{apart:.0f}" if abs(apart - round(apart)) < 0.05 else f"{apart:.1f}"
    return Pose(turned, _box(shape, turned, board), shape, marks, f"flat, {n} holes")


def _int(cr: tuple[float, float]) -> tuple[int, int]:
    return int(cr[0]), int(cr[1])


def _trace(i, spec, lay: Layout, bad) -> Trace | None:
    item = f"traces[{i + 1}]"
    if not isinstance(spec, dict):
        bad(item, 'Each trace must be a table, as {"type": "bare", "board": "A", "path": [[0, 0], [0, 3]]}.')
        return None
    for key in sorted(set(spec) - TRACE_KEYS):
        bad(item, f"{key} is not a trace key. The keys are {', '.join(sorted(TRACE_KEYS))}.")
    kind = spec.get("type")
    if kind not in TRACE_TYPES:
        bad(item, f"type must be one of {', '.join(TRACE_TYPES)}.")
        return None
    item = f"traces[{i + 1}] ({kind})"
    board = lay.boards.get(spec.get("board"))
    if board is None:
        bad(item, f"The trace names board {spec.get('board')}, which is not in boards.")
        return None
    path = _path(spec.get("path"))
    if not path or len(path) < 2:
        bad(item, "path must be two or more holes, as [[0, 0], [0, 3]].")
        return None
    off = [h for h in path if not board.has(h)]
    if off:
        bad(item, f"The path has holes off board {board.id}: {_holes(off)}.")
        return None
    part = spec.get("part")
    pin = spec.get("pin")
    if kind == "leg":
        placed = lay.parts.get(part)
        if placed is None or placed.offboard:
            bad(item, 'A leg names a part placed on the board, as "part": "R1a".')
            return None
        holes = [q.node[1:] for q in placed.pins if q.pin == pin]
        if not holes:
            bad(item, f'A leg names a pin of {part}, as "pin": "1". {part} has no pin {pin}.')
            return None
        if path[0] not in holes:
            bad(item, f"The leg must start where {part} pin {pin} is, at {_names(board, holes)}.")
            return None
        default = "bottom" if placed.side == "top" else "top"
    elif part is not None or pin is not None:
        bad(item, "Only a leg names a part and a pin.")
        return None
    else:
        default = "top" if kind == "jumper" else ("bottom" if board.copper_on("bottom") else "top")
    side = spec.get("side", default)
    if side not in SIDES:
        bad(item, 'side must be "top" or "bottom".')
        return None
    for a, b in zip(path, path[1:], strict=False):
        if a == b:
            bad(item, f"The path has {_names(board, [a])} twice in a row. Take one out.")
            return None
    if kind == "bridge":
        if len(path) != 2 or not touches(*path):
            bad(item, "A bridge joins two holes next to each other, left, right, above or below.")
            return None
        if not board.copper_on(side):
            bad(item, f"A bridge needs copper, and board {board.id} has none on the {side}.")
            return None
    locked = spec.get("locked", False)
    return Trace(i, kind, board.id, side, path, part, pin, bool(locked))


def _blob(i, spec, lay: Layout, bad) -> Blob | None:
    item = f"blobs[{i + 1}]"
    if not isinstance(spec, dict):
        bad(item, 'Each blob must be a table, as {"board": "A", "holes": [[4, 4], [5, 4]]}.')
        return None
    for key in sorted(set(spec) - BLOB_KEYS):
        bad(item, f"{key} is not a blob key. The keys are {', '.join(sorted(BLOB_KEYS))}.")
    board = lay.boards.get(spec.get("board"))
    if board is None:
        bad(item, f"The blob names board {spec.get('board')}, which is not in boards.")
        return None
    holes = _path(spec.get("holes"))
    if not holes or len(holes) < 2:
        bad(item, "holes must be two or more holes, as [[4, 4], [5, 4]].")
        return None
    off = [h for h in holes if not board.has(h)]
    if off:
        bad(item, f"The blob has holes off board {board.id}: {_holes(off)}.")
        return None
    side = spec.get("side", "bottom" if board.copper_on("bottom") else "top")
    if side not in SIDES:
        bad(item, 'side must be "top" or "bottom".')
        return None
    if not board.copper_on(side):
        bad(item, f"A blob needs copper, and board {board.id} has none on the {side}.")
        return None
    # The holes must touch, as one piece.
    seen, todo = {holes[0]}, [holes[0]]
    while todo:
        h = todo.pop()
        for n in holes:
            if n not in seen and touches(h, n):
                seen.add(n)
                todo.append(n)
    if len(seen) != len(set(holes)):
        apart = sorted(set(holes) - seen)
        verb = "does" if len(apart) == 1 else "do"
        bad(
            item,
            "The holes of a blob must touch, left, right, above or below. "
            f"{_sentence(_names(board, apart))} {verb} not touch the rest.",
        )
        return None
    return Blob(i, board.id, side, holes)


def _holes(holes) -> str:
    return ", ".join(f"[{c}, {r}]" for c, r in holes)


def _names(board: Board, holes) -> str:
    """ "hole A1", or "holes A1, B2 and C3"."""
    names = [board.hole_name(h) for h in holes]
    if len(names) == 1:
        return f"hole {names[0]}"
    return f"holes {', '.join(names[:-1])} and {names[-1]}"


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:]


def touched_holes(t: Trace, board: Board) -> list[Hole]:
    """The holes a bare wire or a leg passes near enough to touch: its pad, or its lead on a side with no copper."""
    return wire_holes(t.path, board, reach(board, t.side))


def joined_holes(t: Trace, board: Board) -> list[Hole]:
    """The holes a trace joins. A bare wire or a leg on a side with copper joins every pad it touches. Any other
    trace, or one on a side with no copper, joins only its two ends."""
    if t.type in ("bare", "leg") and board.copper_on(t.side):
        return touched_holes(t, board)
    return [t.path[0], t.path[-1]]


# ---- checks ----------------------------------------------------------------- #


class Groups:
    """Union-find over holes."""

    def __init__(self):
        self.parent: dict[Node, Node] = {}

    def find(self, a: Node) -> Node:
        self.parent.setdefault(a, a)
        while self.parent[a] != a:
            self.parent[a] = self.parent[self.parent[a]]
            a = self.parent[a]
        return a

    def union(self, a: Node, b: Node) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)  # the smaller root wins, so the result does not depend on order


def connect(lay: Layout) -> Groups:
    """Which holes the layout joins: a part's pads with one name, joined hole groups, traces and blobs."""
    g = Groups()
    for part in lay.parts.values():
        by_pin: dict[str, list[Node]] = defaultdict(list)
        for q in part.pins:
            g.find(q.node)
            by_pin[q.pin].append(q.node)
        for nodes in by_pin.values():
            for n in nodes[1:]:
                g.union(nodes[0], n)
    for board in lay.boards.values():
        for group in board.groups:
            for h in group[1:]:
                g.union((board.id, *group[0]), (board.id, *h))
    for t in lay.traces:
        joined = joined_holes(t, lay.boards[t.board])
        for h in joined[1:]:
            g.union((t.board, *joined[0]), (t.board, *h))
    for b in lay.blobs:
        for h in b.holes[1:]:
            g.union((b.board, *b.holes[0]), (b.board, *h))
    # Bare metal that crosses or touches between holes: bare wire, legs and solder bridges on one side.
    for a, b in crossings(lay):
        g.union((a.board, *a.path[0]), (b.board, *b.path[0]))
    return g


METAL = ("bare", "leg", "bridge")


def crossings(lay: Layout) -> list[tuple[Trace, Trace]]:
    """Pairs of bare wires, legs and bridges, on one board and one side, that come within a wire's width of each
    other. They touch, so they join. Insulated wire and jumpers cross freely."""
    metal = [t for t in lay.traces if t.type in METAL]
    out = []
    for i, a in enumerate(metal):
        board = lay.boards[a.board]
        for b in metal[i + 1 :]:
            if b.board != a.board or b.side != a.side:
                continue
            if any(
                segments_distance(board.xy(p), board.xy(q), board.xy(r), board.xy(s)) < WIRE
                for p, q in zip(a.path, a.path[1:], strict=False)
                for r, s in zip(b.path, b.path[1:], strict=False)
            ):
                out.append((a, b))
    return out


def segments_distance(a: Point, b: Point, c: Point, d: Point) -> float:
    """The least distance between the segments a to b and c to d, mm."""

    def side(p: Point, q: Point, r: Point) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    d1, d2, d3, d4 = side(c, d, a), side(c, d, b), side(a, b, c), side(a, b, d)
    if d1 * d2 < 0 and d3 * d4 < 0:
        return 0.0  # they cross
    return min(
        segment_distance(c, d, a)[0],
        segment_distance(c, d, b)[0],
        segment_distance(a, b, c)[0],
        segment_distance(a, b, d)[0],
    )


def check_layout(lay: Layout, nl: Netlist) -> Report:
    """Every layout problem, the connections still to make (the ratsnest), and the parts not placed yet."""
    report = Report()

    def bad(item: str, message: str) -> None:
        report.problems.append(Problem(FILE, item, message))

    # A part layout.json names but cannot place has its own problem already.
    report.unplaced = sorted(ref for ref in nl.parts if ref not in lay.listed)  # work to do, not a problem

    # A hole used twice: two part pins in one hole.
    at_hole: dict[Node, PlacedPin] = {}
    for part in sorted(lay.parts.values(), key=lambda p: p.ref):
        for q in part.pins:
            other = at_hole.get(q.node)
            if other and (other.ref, other.pin) != (q.ref, q.pin):
                bad(
                    f"{lay.label(q.node)}",
                    f"{other.ref} pin {other.pin} and {q.ref} pin {q.pin} are both in this hole.",
                )
            at_hole.setdefault(q.node, q)

    g = connect(lay)
    group_nets: dict[Node, set[str]] = defaultdict(set)
    group_loose: dict[Node, list[PlacedPin]] = defaultdict(list)
    for q in at_hole.values():
        root = g.find(q.node)
        if q.net:
            group_nets[root].add(q.net)
        else:
            group_loose[root].append(q)

    # Shorts.
    for root in sorted(group_nets):
        nets = group_nets[root]
        if len(nets) > 1:
            bad(f"{lay.label(root)}", f"Nets {' and '.join(sorted(nets))} are joined here. That is a short.")
        if nets and group_loose[root]:
            loose = ", ".join(f"{q.ref} pin {q.pin}" for q in group_loose[root])
            bad(
                f"{lay.label(root)}",
                f"{loose} is on no net, but the layout joins it to {', '.join(sorted(nets))}.",
            )

    # A bare wire or a leg passing a pad of another net.
    for t in lay.traces:
        if t.type not in ("bare", "leg"):
            continue
        board = lay.boards[t.board]
        joined = set(joined_holes(t, board))
        nets = group_nets.get(g.find((t.board, *t.path[0])), set())
        for h in touched_holes(t, board):
            q = at_hole.get((t.board, *h))
            if h in joined or q is None or (q.net and q.net in nets):
                continue
            bad(
                f"traces[{t.index + 1}] ({t.type})",
                f"The wire passes over {q.ref} pin {q.pin} at {lay.label(q.node)}, "
                f"which is on {'net ' + q.net if q.net else 'no net'}.",
            )

    # Bodies.
    placed = sorted((p for p in lay.parts.values() if p.shape), key=lambda p: p.ref)
    outline = {p.ref: convex_hull(p.shape.polygon()) for p in placed}
    for i, a in enumerate(placed):
        for b in placed[i + 1 :]:
            if a.board == b.board and a.side == b.side and _overlap(outline[a.ref], outline[b.ref]):
                bad(f"part {a.ref}", f"{a.ref} and {b.ref} overlap on the {a.side} of board {a.board}.")
    for a in placed:
        board = lay.boards[a.board]
        for b in lay.parts.values():
            if b.board != a.board or b.ref == a.ref or (b.side == a.side and not b.offboard):
                continue
            for q in b.pins:
                if inside(outline[a.ref], board.xy(q.node[1:]), 0.05):
                    where = "where its flying lead lands" if b.offboard else "where its lead comes through"
                    bad(
                        f"part {a.ref}",
                        f"The body of {a.ref} on the {a.side} covers the hole of {b.ref} pin {q.pin} "
                        f"at {lay.label(q.node)}, {where}.",
                    )
                    break
        # A wire or a blob on the body's own side, under it. The part's own legs are its own. A wire that ends at
        # one of its pins is meant to meet it, so the last stretch to that pin, up to REACH_PIN mm, is its own too.
        own_holes = {q.node[1:] for q in a.pins}
        own = [board.xy(h) for h in own_holes]

        def under(pt: Point, a=a, own=own, pad=board.pad) -> bool:
            return inside(outline[a.ref], pt, 0.05) and all(math.dist(pt, o) > pad / 2 for o in own)

        for t in lay.traces:
            if t.board != a.board or t.side != a.side or (t.type == "leg" and t.part == a.ref):
                continue
            ends = [board.xy(h) for h in (t.path[0], t.path[-1]) if h in own_holes]
            hit = [
                h for h in _wire_points(t.path, board) if under(h) and all(math.dist(h, e) > REACH_PIN for e in ends)
            ]
            if hit:
                bad(
                    f"part {a.ref}",
                    f"The body of {a.ref} on the {a.side} sits on {TRACE_WORDS[t.type]} "
                    f"near {lay.label((t.board, *_nearest(board, hit[0])))}.",
                )
        for blob in lay.blobs:
            if blob.board == a.board and blob.side == a.side:
                hit = [h for h in blob.holes if under(board.xy(h))]
                if hit:
                    bad(
                        f"part {a.ref}",
                        f"The body of {a.ref} on the {a.side} sits on a solder blob "
                        f"at {lay.label((blob.board, *hit[0]))}.",
                    )

    # Mounting holes: no pin, wire or body on them.
    for part in sorted(lay.parts.values(), key=lambda p: p.ref):
        board = lay.boards[part.board]
        for q in part.pins:
            if board.blocked(q.node[1:]):
                bad(f"part {part.ref}", f"{part.ref} pin {q.pin} at {lay.label(q.node)} is on a mounting hole.")
        if part.shape and any(_meets_circle(outline[part.ref], m) for m in board.mounting_holes):
            bad(f"part {part.ref}", f"The body of {part.ref} covers a mounting hole of board {part.board}.")
    for t in lay.traces:
        board = lay.boards[t.board]
        hit = []
        for mx, my, d in board.mounting_holes:
            for a, b in zip(t.path, t.path[1:], strict=False):
                if segment_distance(board.xy(a), board.xy(b), (mx, my))[0] < d / 2 + WIRE / 2:
                    hit.append(_nearest(board, (mx, my)))
                    break
        if hit:
            bad(f"traces[{t.index + 1}] ({t.type})", f"The wire touches a mounting hole near {_names(board, hit)}.")
    for blob in lay.blobs:
        board = lay.boards[blob.board]
        hit = [h for h in blob.holes if board.blocked(h)]
        if hit:
            bad(f"blobs[{blob.index + 1}]", f"The blob is on a mounting hole at {_names(board, hit)}.")

    report.ratsnest = _ratsnest(lay, nl, g, at_hole)  # work to do, not a problem
    return report


TRACE_WORDS = {
    "bare": "a bare wire",
    "insulated": "an insulated wire",
    "jumper": "a jumper",
    "leg": "a leg",
    "bridge": "a solder bridge",
}


def _wire_points(path: list[Hole], board: Board, step: float = 0.25) -> list[Point]:
    """Points every `step` mm along a wire, mm, top view."""
    out = []
    for a, b in zip(path, path[1:], strict=False):
        pa, pb = board.xy(a), board.xy(b)
        n = max(1, math.ceil(math.dist(pa, pb) / step))
        out += [(pa[0] + (pb[0] - pa[0]) * k / n, pa[1] + (pb[1] - pa[1]) * k / n) for k in range(n + 1)]
    return out


def _nearest(board: Board, pt: Point) -> Hole:
    """The hole nearest a point, mm, top view."""
    c = round((pt[0] - board.first_hole[0]) / board.pitch)
    r = round((pt[1] - board.first_hole[1]) / board.pitch)
    return (min(max(c, 0), board.cols - 1), min(max(r, 0), board.rows - 1))


def _meets_circle(poly: list[Point], circle) -> bool:
    x, y, d = circle
    n = len(poly)
    return inside(poly, (x, y)) or any(
        segment_distance(poly[i], poly[(i + 1) % n], (x, y))[0] < d / 2 for i in range(n)
    )


def _overlap(a: list[Point], b: list[Point]) -> bool:
    """Whether two convex outlines overlap by more than 0.05 mm."""
    for poly in (a, b):
        n = len(poly)
        for i in range(n):
            ex, ey = poly[(i + 1) % n][0] - poly[i][0], poly[(i + 1) % n][1] - poly[i][1]
            length = math.hypot(ex, ey)
            if not length:
                continue
            nx, ny = -ey / length, ex / length
            pa = [x * nx + y * ny for x, y in a]
            pb = [x * nx + y * ny for x, y in b]
            if min(max(pa), max(pb)) - max(min(pa), min(pb)) <= 0.05:
                return False
    return True


def shape_json(shape: Shape | None) -> dict | None:
    """A body outline for the report: {"circle": [x, y, r]} or {"points": [[x, y], ...]}, mm."""
    if shape is None:
        return None
    if shape.circle is not None:
        return {"circle": [round(v, 3) for v in shape.circle]}
    return {"points": [[round(x, 3), round(y, 3)] for x, y in shape.points]}


def _ratsnest(lay: Layout, nl: Netlist, g: Groups, at_hole: dict[Node, PlacedPin]) -> list[dict]:
    """The connections each net still needs: a shortest tree between the groups of its placed pins."""
    by_net: dict[str, dict[Node, list[PlacedPin]]] = defaultdict(lambda: defaultdict(list))
    for q in at_hole.values():
        if q.net:
            by_net[q.net][g.find(q.node)].append(q)
    order = {n.name: i for i, n in enumerate(nl.nets)}
    out = []
    for net in sorted(by_net, key=lambda n: order.get(n, 1 << 30)):
        groups = [sorted(v, key=lambda q: q.node) for _, v in sorted(by_net[net].items())]
        if len(groups) < 2:
            continue
        joined = [0]
        while len(joined) < len(groups):
            best = None
            for i in joined:
                for j in range(len(groups)):
                    if j in joined:
                        continue
                    for a in groups[i]:
                        for b in groups[j]:
                            d = _distance(lay, a.node, b.node)
                            key = (d, a.node, b.node)
                            if best is None or key < best[0]:
                                best = (key, j, a, b)
            _, j, a, b = best
            joined.append(j)
            out.append(
                {
                    "net": net,
                    "from": list(a.node),
                    "to": list(b.node),
                    "from_name": lay.name(a.node),
                    "to_name": lay.name(b.node),
                    "from_pin": f"{a.ref}.{a.pin}",
                    "to_pin": f"{b.ref}.{b.pin}",
                    "text": f"{a.ref}.{a.pin} at {lay.label(a.node)} to {b.ref}.{b.pin} at {lay.label(b.node)}",
                }
            )
    return out


def _distance(lay: Layout, a: Node, b: Node) -> float:
    if a[0] != b[0]:
        return 1e6  # another board: a header, later
    return math.dist(a[1:], b[1:])


# ---- for the editor --------------------------------------------------------- #


def editor_data(lay: Layout, nl: Netlist, pins: Pins) -> dict:
    """What the layout editor draws from, so it never works out geometry on its own.

    "boards": each board's size, holes and hole names. "catalog": for each board, each part of the netlist in every
    pose, on the board and off it. A pose is "top 0" to "bottom 270": its pins as [pad name, columns, rows] from the
    anchor hole, and its body in mm from the anchor hole's center: a box around it and its pads, its outline, and
    the marks that show which way it faces. A part that cannot sit on the board has a "problem" in place of its
    poses. An axial part has "axial": its body's length and diameter in mm, the fewest holes apart it lies flat, the
    fewest mm apart its pins can be lying flat, and its two pins."""
    net_of = nets_by_pin(nl, pins)
    boards = {}
    catalog: dict[str, dict] = {}
    for b in lay.boards.values():
        boards[b.id] = {
            "name": b.name,
            "cols": b.cols,
            "rows": b.rows,
            "pitch": b.pitch,
            "width": b.width,
            "height": b.height,
            "first_hole": list(b.first_hole),
            "hole": b.hole,
            "pad": b.pad,
            "copper": b.copper,
            "mounting_holes": [list(m) for m in b.mounting_holes],
            "groups": [[list(h) for h in g] for g in b.groups],
            "col_labels": [b.col_label(c) for c in range(b.cols)],
            "row_labels": [b.row_label(r) for r in range(b.rows)],
            "names": [[b.hole_name((c, r)) for c in range(b.cols)] for r in range(b.rows)],
        }
        parts: dict[str, dict] = {}
        for ref, part in nl.parts.items():
            entry: dict = {"value": part.value, "footprint": part.footprint or "", "offboard": part.offboard}
            size = axial(part, pins.footprint(part))
            if size:
                fp = pins.footprint(part)
                one = fp.pads[anchor_index(fp)].name
                two = next(p.name for p in fp.pads if p.name != one)
                entry["axial"] = {
                    "length": round(size[0], 3),
                    "diameter": round(size[1], 3),
                    "flat": flat_holes(size, b.pitch),
                    "span": round(size[0] + 2 * BEND, 3),
                    "pins": [one, two],
                }
            poses = _poses(part, pins, b, offboard=False)
            if isinstance(poses, str):
                entry["problem"] = poses or f"uglyboard check cannot find the footprint of {ref}."
            else:
                entry["poses"] = poses
            entry["offboard_poses"] = _poses(part, pins, b, offboard=True)
            names = {n for p in entry.get("poses", entry["offboard_poses"]).values() for n, _, _ in p["pins"]}
            entry["nets"] = {n: net_of.get(pins.canonical(ref, n)) for n in sorted(names)}
            parts[ref] = entry
        catalog[b.id] = parts
    return {"boards": boards, "catalog": catalog}


def _poses(part: Part, pins: Pins, board: Board, offboard: bool) -> dict[str, dict] | str:
    """A part in every pose, by "side rotate", or the message pose gives when it cannot sit on the board."""
    poses = {}
    for side in SIDES:
        for rotate in (0, 90, 180, 270):
            shape = pose(part, pins, board, side, rotate, offboard)
            if isinstance(shape, str):
                return shape
            poses[f"{side} {rotate}"] = {
                "pins": [[n, c, r] for n, c, r in shape.pins],
                "body": [round(v, 3) for v in shape.box] if shape.box else None,
                "shape": shape_json(shape.shape),
                "marks": [[[round(x, 3), round(y, 3)] for x, y in m] for m in shape.marks],
            }
    return poses
