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
- An off-board part is a row of pads, one per pin, where its wires leave the board.
- Trace types. `bare` is bare wire. On a side with copper it touches the pad of every hole along its path, so it
  joins them all. On a side with no copper it joins only its two ends, and must not pass the pad of another net.
  `leg` is a part's own lead bent along the board: bare rules, it starts at its pin's hole, and it is on the side
  opposite the part's body. `insulated` and `jumper` join only their two ends and may cross anything. `bridge` is a
  solder bridge between two neighboring holes. `bare` and `leg` run in straight lines along rows and columns.
- A trace's `side` defaults to the board's copper side (the bottom), a jumper's to the top, and a leg's to the side
  opposite its part.
- A blob joins holes that touch: left, right, above or below each other, not on a diagonal.
- A bridge or a blob needs copper on its side.
- Parts, traces and blobs can carry a `note`.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from uglyboard.board import Board, make_board
from uglyboard.check import Pins
from uglyboard.kicad import Footprint
from uglyboard.netlist import Netlist, Problem, split_pin

FILE = "layout.json"
VERSION = 1
SIDES = ("top", "bottom")
TRACE_TYPES = ("bare", "insulated", "bridge", "leg", "jumper")
GRID_TOLERANCE = 0.15  # mm a pad may be off the grid and still round to a hole

TOP_KEYS = {"version", "boards", "parts", "traces", "blobs"}
PART_KEYS = {"board", "side", "at", "rotate", "offboard", "note"}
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

    def as_json(self, layout: Layout | None) -> str:
        parts = {}
        for ref, p in sorted((layout.parts if layout else {}).items()):
            parts[ref] = {
                "board": p.board,
                "side": p.side,
                "offboard": p.offboard,
                "body": [round(v, 3) for v in p.body] if p.body else None,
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


def segment_points(a: Hole, b: Hole) -> list[Hole]:
    """Every hole on a straight run from a to b, both ends included."""
    (c1, r1), (c2, r2) = a, b
    n = max(abs(c2 - c1), abs(r2 - r1))
    if n == 0:
        return [a]
    return [(c1 + (c2 - c1) * i // n, r1 + (r2 - r1) * i // n) for i in range(n + 1)]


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

    net_of: dict[str, str] = {}
    for net in nl.nets:
        for text in net.pins:
            if parsed := split_pin(text):
                net_of.setdefault(pins.canonical(*parsed), net.name)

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

    placed = PlacedPart(ref, board.id, side, at, rotate, offboard)
    if offboard:
        names = part.pin_list if part.pin_list is not None else []
        if not names and (fp := pins.footprint(part)):
            names = list(dict.fromkeys(p.name for p in fp.pads))
        offsets = [(n, i, 0) for i, n in enumerate(names)]
    else:
        fp = pins.footprint(part)
        if fp is None:
            if not part.footprint:
                bad(
                    item,
                    f"{ref} has no footprint, so it cannot sit on a board. Give it a footprint, or make it off-board.",
                )
            return None
        offsets = pad_offsets(fp, board.pitch)
        if offsets is None:
            bad(
                item,
                f"The pads of {part.footprint} are off the {board.pitch} mm grid, and the footprint gives no "
                "holes for them.",
            )
            return None
        a = fp.pads[anchor_index(fp)]
        corners = [
            turn((x - a.x) / board.pitch, (y - a.y) / board.pitch, side, rotate)
            for x in fp.body[0:3:2]
            for y in fp.body[1:4:2]
        ]
        ax, ay = board.xy(at)
        xs = [ax + c * board.pitch for c, _ in corners]
        ys = [ay + r * board.pitch for _, r in corners]
        placed.body = (min(xs), min(ys), max(xs), max(ys))

    off = []
    for name, dc, dr in offsets:
        c, r = turn(dc, dr, side, rotate)
        hole = (at[0] + int(c), at[1] + int(r))
        if not board.has(hole):
            off.append(hole)
        placed.pins.append(PlacedPin(ref, name, (board.id, *hole), net_of.get(pins.canonical(ref, name))))
    if off:
        bad(item, f"The part has pins off board {board.id}: {_holes(off)}.")
        return None
    if placed.body:
        # The body covers its leads too, as a TO-92's legs spread wider than its pads.
        x0, y0, x1, y1 = placed.body
        r = board.pad / 2
        for q in placed.pins:
            x, y = board.xy(q.node[1:])
            x0, y0, x1, y1 = min(x0, x - r), min(y0, y - r), max(x1, x + r), max(y1, y + r)
        placed.body = (x0, y0, x1, y1)
    return placed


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
    if kind in ("bare", "leg"):
        for a, b in zip(path, path[1:], strict=False):
            if a == b or (a[0] != b[0] and a[1] != b[1]):
                bad(
                    item,
                    f"A {kind} wire runs along a row or a column. "
                    f"From {_names(board, [a])} to {_names(board, [b])} is not a straight run.",
                )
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


def joined_holes(t: Trace, board: Board) -> list[Hole]:
    """The holes a trace joins. A bare wire or a leg on a side with copper touches every pad along its path. Any
    other trace, or one on a side with no copper, joins only its two ends."""
    if t.type in ("bare", "leg") and board.copper_on(t.side):
        return list(dict.fromkeys(h for a, b in zip(t.path, t.path[1:], strict=False) for h in segment_points(a, b)))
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
    return g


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
        touched = []
        for a, b in zip(t.path, t.path[1:], strict=False):
            touched += segment_points(a, b)
        for h in dict.fromkeys(touched):
            q = at_hole.get((t.board, *h))
            if h in joined or q is None or (q.net and q.net in nets):
                continue
            bad(
                f"traces[{t.index + 1}] ({t.type})",
                f"The wire passes over {q.ref} pin {q.pin} at {lay.label(q.node)}, "
                f"which is on {'net ' + q.net if q.net else 'no net'}.",
            )

    # Bodies.
    placed = sorted((p for p in lay.parts.values() if p.body), key=lambda p: p.ref)
    for i, a in enumerate(placed):
        for b in placed[i + 1 :]:
            if a.board == b.board and a.side == b.side and _overlap(a.body, b.body):
                bad(f"part {a.ref}", f"{a.ref} and {b.ref} overlap on the {a.side} of board {a.board}.")
    for a in placed:
        board = lay.boards[a.board]
        for b in lay.parts.values():
            if b.board != a.board or b.side == a.side or b.offboard:
                continue
            for q in b.pins:
                x, y = board.xy(q.node[1:])
                if _inside(a.body, x, y):
                    bad(
                        f"part {a.ref}",
                        f"The body of {a.ref} on the {a.side} covers the hole of {b.ref} pin {q.pin} "
                        f"at {lay.label(q.node)}, where its lead comes through.",
                    )
                    break

    # Mounting holes: no pin, wire or body on them.
    for part in sorted(lay.parts.values(), key=lambda p: p.ref):
        board = lay.boards[part.board]
        for q in part.pins:
            if board.blocked(q.node[1:]):
                bad(f"part {part.ref}", f"{part.ref} pin {q.pin} at {lay.label(q.node)} is on a mounting hole.")
        if part.body and any(_box_meets_circle(part.body, m) for m in board.mounting_holes):
            bad(f"part {part.ref}", f"The body of {part.ref} covers a mounting hole of board {part.board}.")
    for t in lay.traces:
        board = lay.boards[t.board]
        points = [h for a, b in zip(t.path, t.path[1:], strict=False) for h in segment_points(a, b)]
        hit = [h for h in dict.fromkeys(points) if board.blocked(h)]
        if hit:
            bad(f"traces[{t.index + 1}] ({t.type})", f"The wire touches a mounting hole at {_names(board, hit)}.")
    for blob in lay.blobs:
        board = lay.boards[blob.board]
        hit = [h for h in blob.holes if board.blocked(h)]
        if hit:
            bad(f"blobs[{blob.index + 1}]", f"The blob is on a mounting hole at {_names(board, hit)}.")

    report.ratsnest = _ratsnest(lay, nl, g, at_hole)  # work to do, not a problem
    return report


def _box_meets_circle(box, circle) -> bool:
    x, y, d = circle
    nx, ny = min(max(x, box[0]), box[2]), min(max(y, box[1]), box[3])
    return (x - nx) ** 2 + (y - ny) ** 2 < (d / 2) ** 2


def _overlap(a, b) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > 0.05 and min(a[3], b[3]) - max(a[1], b[1]) > 0.05


def _inside(box, x, y) -> bool:
    return box[0] + 0.05 < x < box[2] - 0.05 and box[1] + 0.05 < y < box[3] - 0.05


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
