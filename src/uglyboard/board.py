"""Boards: a grid of holes, its size, its mounting holes, and which sides have copper.

A board is a preset by name, or a definition in layout.json, or a preset with some keys changed. In layout.json
every hole is [col, row] in the top view, counted from the top-left hole. People see a hole by its name, as C12:
by default a letter per row from the top, and a number per column from the left, seen from the top. A hole has one
name on both sides, so in the bottom view the numbers run right to left.
"""

from __future__ import annotations

from dataclasses import dataclass

COPPER = ("both", "bottom")
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")
LABEL_KEYS = {"rows", "cols", "first"}
DEFAULT_LABELS = {"rows": "letters", "cols": "numbers", "first": "top-left"}


def letters(i: int) -> str:
    """A, B, ... Z, AA, AB, ... for 0, 1, ..."""
    out = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        out = LETTERS[r] + out
    return out


@dataclass(frozen=True)
class Board:
    id: str
    name: str
    cols: int
    rows: int
    pitch: float  # mm between holes
    width: float  # mm
    height: float  # mm
    thickness: float  # mm
    first_hole: tuple[float, float]  # mm from the top-left corner to hole [0, 0], top view
    hole: float  # mm, drill
    pad: float  # mm, copper ring
    copper: str  # "both": a plated protoboard. "bottom": a perfboard.
    mounting_holes: tuple[tuple[float, float, float], ...] = ()  # (x mm, y mm, diameter mm), top view
    labels: tuple[tuple[str, str], ...] = tuple(DEFAULT_LABELS.items())
    groups: tuple[tuple[tuple[int, int], ...], ...] = ()  # joined holes, as breadboard-style strips

    def has(self, hole: tuple[int, int]) -> bool:
        return 0 <= hole[0] < self.cols and 0 <= hole[1] < self.rows

    def xy(self, hole: tuple[float, float]) -> tuple[float, float]:
        """The mm position of a hole, top view, from the board's top-left corner."""
        return (self.first_hole[0] + hole[0] * self.pitch, self.first_hole[1] + hole[1] * self.pitch)

    def copper_on(self, side: str) -> bool:
        return self.copper == "both" or side == self.copper

    def row_label(self, row: int) -> str:
        lab = dict(self.labels)
        i = self.rows - 1 - row if lab["first"].startswith("bottom") else row
        return letters(i) if lab["rows"] == "letters" else str(i + 1)

    def col_label(self, col: int) -> str:
        lab = dict(self.labels)
        i = self.cols - 1 - col if lab["first"].endswith("right") else col
        return letters(i) if lab["cols"] == "letters" else str(i + 1)

    def hole_name(self, hole: tuple[int, int]) -> str:
        """The name people use for a hole, as C12, letters first. With numbers both ways, row-column, as 3-12."""
        row, col = self.row_label(hole[1]), self.col_label(hole[0])
        lab = dict(self.labels)
        if lab["rows"] == lab["cols"]:
            return f"{row}-{col}"
        return row + col if lab["rows"] == "letters" else col + row

    def blocked(self, hole: tuple[int, int]) -> tuple[float, float, float] | None:
        """The mounting hole that a pad at this hole would touch, or None."""
        x, y = self.xy(hole)
        for mx, my, d in self.mounting_holes:
            if (x - mx) ** 2 + (y - my) ** 2 < (d / 2 + self.pad / 2) ** 2:
                return (mx, my, d)
        return None


def mounting(width: float, height: float, inset: float = 2.0, diameter: float = 2.5) -> list[list[float]]:
    """A mounting hole at each corner, `inset` mm in from both edges, as on the owner's boards."""
    return [[x, y, diameter] for y in (inset, height - inset) for x in (inset, width - inset)]


def _proto(width: float, height: float, cols: int, rows: int) -> dict:
    """One of the owner's boards: a two-sided protoboard with plated holes, its hole grid centered."""
    return {
        "width": width,
        "height": height,
        "cols": cols,
        "rows": rows,
        "pitch": 2.54,
        "thickness": 1.6,
        "hole": 1.0,
        "pad": 2.0,
        "copper": "both",
    }


# Board presets: the owner's boards. A new preset is one line. Any key can be changed per board in layout.json,
# first_hole most of all, since boards of one size vary.
PRESETS: dict[str, dict] = {
    "proto-60x40": _proto(60, 40, 20, 14),
    "proto-70x30": _proto(70, 30, 24, 10),
    "proto-70x50": _proto(70, 50, 24, 18),
    "proto-80x20": _proto(80, 20, 28, 6),
    "proto-90x70": _proto(90, 70, 31, 26),
}

REQUIRED = ("width", "height", "cols", "rows", "pitch", "thickness", "hole", "pad", "copper")
KEYS = {"id", "preset", "name", "note", *REQUIRED, "first_hole", "mounting_holes", "labels", "groups"}


def make_board(spec: dict, where: str) -> tuple[Board | None, list[str]]:
    """A Board from a layout.json board entry. Returns (None, messages) when it cannot be made."""
    problems: list[str] = []
    if not isinstance(spec, dict):
        return None, [f'{where}: each board must be a table, as {{"id": "A", "preset": "proto-70x30"}}.']
    for key in sorted(set(spec) - KEYS):
        problems.append(f"{where}: {key} is not a board key. The keys are {', '.join(sorted(KEYS))}.")
    bid = spec.get("id")
    if not isinstance(bid, str) or not bid:
        return None, [*problems, f'{where}: the board has no id. Add "id": "A".']
    data: dict = {}
    preset = spec.get("preset")
    if preset is not None:
        if preset not in PRESETS:
            return None, [
                *problems,
                f"board {bid}: {preset} is not a board preset. The presets are {', '.join(PRESETS)}.",
            ]
        data.update(PRESETS[preset])
    data.update({k: v for k, v in spec.items() if k not in ("id", "preset", "note")})
    missing = [k for k in REQUIRED if k not in data]
    if missing:
        return None, [*problems, f"board {bid}: the board needs {', '.join(missing)}, or a preset."]

    def num(key: str, whole: bool = False) -> bool:
        v = data[key]
        ok = _is_num(v) and (isinstance(v, int) or not whole) and v > 0
        if not ok:
            problems.append(f"board {bid}: {key} must be a {'whole ' if whole else ''}number above 0.")
        return ok

    checks = [num(k, k in ("cols", "rows")) for k in REQUIRED if k != "copper"]
    good = all(checks)
    if data["copper"] not in COPPER:
        problems.append(f'board {bid}: copper must be "both" (a protoboard) or "bottom" (a perfboard).')
        good = False
    if not good:
        return None, problems

    pitch = float(data["pitch"])
    fh = data.get("first_hole")
    if fh is None:  # the grid centered on the board
        fh = [(data["width"] - (data["cols"] - 1) * pitch) / 2, (data["height"] - (data["rows"] - 1) * pitch) / 2]
    if not (isinstance(fh, list) and len(fh) == 2 and all(_is_num(v) for v in fh)):
        problems.append(f"board {bid}: first_hole must be two numbers in mm, as [3.73, 3.57].")
        good = False
    mounts = data.get("mounting_holes", mounting(data["width"], data["height"]))
    if not (
        isinstance(mounts, list)
        and all(isinstance(m, list) and len(m) == 3 and all(_is_num(v) for v in m) for m in mounts)
    ):
        problems.append(f"board {bid}: mounting_holes must be a list of [x mm, y mm, diameter mm].")
        good = False
    labels = dict(DEFAULT_LABELS)
    given = data.get("labels", {})
    if not isinstance(given, dict) or set(given) - LABEL_KEYS:
        problems.append(
            f'board {bid}: labels takes rows, cols and first, as {{"rows": "letters", "cols": "numbers", '
            f'"first": "top-left"}}.'
        )
        good = False
    else:
        labels.update(given)
        if labels["rows"] not in ("letters", "numbers") or labels["cols"] not in ("letters", "numbers"):
            problems.append(f'board {bid}: labels rows and cols must each be "letters" or "numbers".')
            good = False
        if labels["first"] not in CORNERS:
            problems.append(f"board {bid}: labels first must be one of {', '.join(CORNERS)}.")
            good = False
    groups: list[tuple[tuple[int, int], ...]] = []
    for i, g in enumerate(data.get("groups", [])):
        holes = _holes(g)
        if holes is None:
            problems.append(f"board {bid}: groups[{i + 1}] must be a list of holes, as [[0, 0], [1, 0]].")
            good = False
        else:
            groups.append(holes)
    if not good:
        return None, problems
    board = Board(
        id=bid,
        name=data.get("name") or preset or bid,
        cols=data["cols"],
        rows=data["rows"],
        pitch=pitch,
        width=float(data["width"]),
        height=float(data["height"]),
        thickness=float(data["thickness"]),
        first_hole=(float(fh[0]), float(fh[1])),
        hole=float(data["hole"]),
        pad=float(data["pad"]),
        copper=data["copper"],
        mounting_holes=tuple((float(x), float(y), float(d)) for x, y, d in mounts),
        labels=tuple(labels.items()),
        groups=tuple(groups),
    )
    for i, g in enumerate(board.groups):
        off = [h for h in g if not board.has(h)]
        if off:
            problems.append(f"board {bid}: groups[{i + 1}] has holes off the board: {_list(off)}.")
    return board, problems


def _is_num(v) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def _holes(value) -> tuple[tuple[int, int], ...] | None:
    if not isinstance(value, list):
        return None
    out = []
    for h in value:
        if not (isinstance(h, list) and len(h) == 2 and all(isinstance(v, int) and not isinstance(v, bool) for v in h)):
            return None
        out.append((h[0], h[1]))
    return tuple(out)


def _list(holes) -> str:
    return ", ".join(f"[{c}, {r}]" for c, r in holes)
