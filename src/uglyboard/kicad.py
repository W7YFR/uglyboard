"""Read KiCad footprint files (`.kicad_mod`).

A `.kicad_mod` file is one S-expression. This reads the parts uglyboard uses: the pads (name, position, size,
drill), the body from the fabrication layer (its outline, and marks inside it such as a diode's band), and whether
the part is through-hole or surface mount.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

Node = str | list["Node"]


class SexprError(ValueError):
    pass


def parse_sexpr(text: str) -> Node:
    """One S-expression as nested lists of strings. A quoted string and a bare word both come back as `str`."""
    tokens = _tokens(text)
    if not tokens:
        raise SexprError("the file is empty")
    node, end = _read(tokens, 0)
    if end != len(tokens):
        raise SexprError("there is more text after the first expression")
    return node


def _tokens(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
        elif c in "()":
            out.append((c, c))
            i += 1
        elif c == '"':
            j, buf = i + 1, []
            while True:
                if j >= n:
                    raise SexprError("a quoted string is not closed")
                if text[j] == "\\" and j + 1 < n:
                    buf.append({"n": "\n", "t": "\t"}.get(text[j + 1], text[j + 1]))
                    j += 2
                elif text[j] == '"':
                    break
                else:
                    buf.append(text[j])
                    j += 1
            out.append(("str", "".join(buf)))
            i = j + 1
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in '()"':
                j += 1
            out.append(("atom", text[i:j]))
            i = j
    return out


def _read(tokens: list[tuple[str, str]], i: int) -> tuple[Node, int]:
    kind, value = tokens[i]
    if kind == ")":
        raise SexprError("a closing bracket has no opening bracket")
    if kind != "(":
        return value, i + 1
    items: list[Node] = []
    i += 1
    while True:
        if i >= len(tokens):
            raise SexprError("a bracket is not closed")
        if tokens[i][0] == ")":
            return items, i + 1
        item, i = _read(tokens, i)
        items.append(item)


def _children(node: Node, head: str) -> list[list[Node]]:
    return [c for c in node if isinstance(c, list) and c and c[0] == head] if isinstance(node, list) else []


def _child(node: Node, head: str) -> list[Node] | None:
    found = _children(node, head)
    return found[0] if found else None


def _nums(node: list[Node] | None, count: int) -> tuple[float, ...] | None:
    if node is None or len(node) < count + 1:
        return None
    try:
        return tuple(float(str(v)) for v in node[1 : count + 1])
    except ValueError:
        return None


@dataclass(frozen=True)
class Pad:
    """One pad. Several pads can share a name, as on a 4-leg push button."""

    name: str
    x: float
    y: float
    width: float
    height: float
    drill: float | None


Point = tuple[float, float]


@dataclass(frozen=True)
class Shape:
    """A body's outline in mm: a circle (cx, cy, r), or the points of a convex polygon."""

    points: tuple[Point, ...] = ()
    circle: tuple[float, float, float] | None = None

    def polygon(self, sides: int = 48) -> list[Point]:
        """The outline as points. A circle comes back as a polygon with `sides` sides."""
        if self.circle is None:
            return list(self.points)
        cx, cy, r = self.circle
        return [
            (cx + r * math.cos(2 * math.pi * k / sides), cy + r * math.sin(2 * math.pi * k / sides))
            for k in range(sides)
        ]

    def box(self) -> tuple[float, float, float, float]:
        if self.circle is not None:
            cx, cy, r = self.circle
            return (cx - r, cy - r, cx + r, cy + r)
        xs, ys = [p[0] for p in self.points], [p[1] for p in self.points]
        return (min(xs), min(ys), max(xs), max(ys))

    def moved(self, f) -> Shape:
        """The shape with each point moved by `f`, a turn, a flip or a shift that keeps sizes."""
        if self.circle is not None:
            x, y = f(self.circle[0], self.circle[1])
            return Shape(circle=(x, y, self.circle[2]))
        return Shape(points=tuple(f(x, y) for x, y in self.points))


@dataclass(frozen=True)
class Footprint:
    """What uglyboard needs from a footprint. Lengths are in mm, with y down, as KiCad has them."""

    name: str
    pads: tuple[Pad, ...]
    # The body as a box: (x0, y0, x1, y1). From the fabrication layer, else the courtyard, else the pads.
    body: tuple[float, float, float, float]
    mount: str  # "through-hole" or "smd"
    height: float | None = None
    kicad_id: str | None = None
    # Friendly pin names, each to a pad name, as {"K": "1", "A": "2"} for a diode.
    aliases: dict[str, str] = field(default_factory=dict)
    # The hole of each pad on a 2.54 mm grid, in pad order, as (column, row) from the first pad. Only for a
    # footprint whose pads are off the grid, as a TO-92 with its legs spread. None: round the pads to the grid.
    holes: tuple[tuple[int, int], ...] | None = None
    # The body's real outline, from the fabrication layer, else the courtyard. None: only the box is known.
    shape: Shape | None = None
    # Lines that show which way the part faces, as a diode's band or a board's USB end: each a list of points.
    marks: tuple[tuple[Point, ...], ...] = ()

    @property
    def pad_names(self) -> set[str]:
        return {p.name for p in self.pads}

    def has_pin(self, name: str) -> bool:
        return name in self.pad_names or name in self.aliases


def read_footprint(text: str, kicad_id: str | None = None) -> Footprint:
    """A Footprint from the text of a `.kicad_mod` file."""
    root = parse_sexpr(text)
    if not isinstance(root, list) or not root or root[0] not in ("footprint", "module"):
        raise SexprError("this is not a KiCad footprint")
    name = str(root[1]) if len(root) > 1 and isinstance(root[1], str) else ""

    pads = []
    for p in _children(root, "pad"):
        if len(p) < 4 or not isinstance(p[1], str):
            continue
        at = _nums(_child(p, "at"), 2) or (0.0, 0.0)
        size = _nums(_child(p, "size"), 2) or (0.0, 0.0)
        drill = _nums(_child(p, "drill"), 1)
        if p[1] == "":
            continue  # A pad with no name is a mounting or mechanical pad, not a pin.
        pads.append(Pad(p[1], at[0], at[1], size[0], size[1], drill[0] if drill else None))

    attr = _child(root, "attr")
    if attr and "smd" in attr:
        mount = "smd"
    elif attr and "through_hole" in attr:
        mount = "through-hole"
    else:
        mount = "through-hole" if any(p.drill for p in pads) else "smd"

    body = _outline(root, "F.Fab") or _outline(root, "F.CrtYd") or _pad_box(pads)
    shape, marks = _shape(root, "F.Fab")
    if shape is None:
        shape, _ = _shape(root, "F.CrtYd")
    return Footprint(
        name=name, pads=tuple(pads), body=body, mount=mount, kicad_id=kicad_id, shape=shape, marks=tuple(marks)
    )


TOLERANCE = 0.05  # mm. Two line ends this close are one point.


def _shape(root: list[Node], layer: str) -> tuple[Shape | None, list[tuple[Point, ...]]]:
    """The body's outline on a layer, and the marks inside it.

    The outline is the convex hull of the closed shapes: rectangles, polygons, circles, and lines and arcs that close
    a loop. A body drawn only with circles is the largest circle. A line or arc with an end outside the outline is a
    lead, and is left out. Lines inside it, and closed shapes inside it, are marks."""
    closed: list[list[Point]] = []
    circles: list[tuple[float, float, float]] = []
    pieces: list[list[Point]] = []  # lines and arcs, each as points from one end to the other
    for kind in ("fp_line", "fp_rect", "fp_circle", "fp_arc", "fp_poly"):
        for g in _children(root, kind):
            lay = _child(g, "layer")
            if not lay or len(lay) < 2 or lay[1] != layer:
                continue
            if kind == "fp_circle":
                c, e = _nums(_child(g, "center"), 2), _nums(_child(g, "end"), 2)
                if c and e and math.dist(c, e) > 0:
                    circles.append((c[0], c[1], math.dist(c, e)))
            elif kind == "fp_rect":
                a, b = _nums(_child(g, "start"), 2), _nums(_child(g, "end"), 2)
                if a and b:
                    closed.append([(a[0], a[1]), (b[0], a[1]), (b[0], b[1]), (a[0], b[1])])
            elif kind == "fp_poly":
                pts = [(v[0], v[1]) for xy in _children(_child(g, "pts") or [], "xy") if (v := _nums(xy, 2))]
                if len(pts) >= 3:
                    closed.append(pts)
            elif kind == "fp_line":
                a, b = _nums(_child(g, "start"), 2), _nums(_child(g, "end"), 2)
                if a and b:
                    pieces.append([(a[0], a[1]), (b[0], b[1])])
            else:
                a, m, b = (_nums(_child(g, k), 2) for k in ("start", "mid", "end"))
                if a and m and b:
                    pieces.append(_arc(a, m, b))
    loops, loose = _loops(pieces)
    closed += loops
    if not closed and not circles:
        return None, []
    if not closed:
        big = max(circles, key=lambda c: c[2])
        shape = Shape(circle=big)
        marks = [tuple(Shape(circle=c).polygon(24)) for c in circles if c is not big]
        return shape, marks + [tuple(p) for p in loose if all(_in_circle(big, q) for q in p)]
    pts = [q for c in closed for q in c] + [q for c in circles for q in Shape(circle=c).polygon(24)]
    hull = convex_hull(pts)
    shape = Shape(points=tuple(hull))
    marks = [tuple(p) for p in loose if all(inside(hull, q, -TOLERANCE) for q in p)]
    for c in closed:
        if not all(_on_edge(hull, q) for q in c):
            marks.append((*c, c[0]))
    for c in circles:
        marks.append(tuple(Shape(circle=c).polygon(24)))
    return shape, marks


def _arc(a, m, b, steps: int = 12) -> list[Point]:
    """Points along the arc from a through m to b."""
    (ax, ay), (mx, my), (bx, by) = a, m, b
    d = 2 * (ax * (my - by) + mx * (by - ay) + bx * (ay - my))
    if abs(d) < 1e-9:
        return [(ax, ay), (bx, by)]
    ux = ((ax**2 + ay**2) * (my - by) + (mx**2 + my**2) * (by - ay) + (bx**2 + by**2) * (ay - my)) / d
    uy = ((ax**2 + ay**2) * (bx - mx) + (mx**2 + my**2) * (ax - bx) + (bx**2 + by**2) * (mx - ax)) / d
    r = math.dist((ux, uy), a)
    t0, tm, t1 = (math.atan2(y - uy, x - ux) for x, y in (a, m, b))
    # Go from t0 to t1 the way that passes tm.
    span = (t1 - t0) % (2 * math.pi)
    if (tm - t0) % (2 * math.pi) > span:
        span -= 2 * math.pi
    return [
        (ux + r * math.cos(t0 + span * k / steps), uy + r * math.sin(t0 + span * k / steps)) for k in range(steps + 1)
    ]


def _loops(pieces: list[list[Point]]) -> tuple[list[list[Point]], list[list[Point]]]:
    """Lines and arcs that close loops, each loop as its points, and the pieces left over."""
    ends: list[Point] = []

    def key(p: Point) -> int:
        for i, q in enumerate(ends):
            if math.dist(p, q) <= TOLERANCE:
                return i
        ends.append(p)
        return len(ends) - 1

    edges = [(key(p[0]), key(p[-1]), p) for p in pieces]
    live = set(range(len(edges)))
    while True:  # Take away pieces with a free end, until none is left: what stays closes loops.
        degree: dict[int, int] = defaultdict(int)
        for i in live:
            degree[edges[i][0]] += 1
            degree[edges[i][1]] += 1
        free = {i for i in live if degree[edges[i][0]] < 2 or degree[edges[i][1]] < 2}
        if not free:
            break
        live -= free
    loose = [edges[i][2] for i in range(len(edges)) if i not in live]
    loops, used = [], set()
    for start in sorted(live):
        if start in used:
            continue
        a, b, pts = edges[start]
        used.add(start)
        loop, here = list(pts), b
        while here != a:
            nxt = next((i for i in live if i not in used and here in edges[i][:2]), None)
            if nxt is None:
                break
            used.add(nxt)
            s, e, p = edges[nxt]
            loop += p[1:] if s == here else list(reversed(p))[1:]
            here = e if s == here else s
        loops.append(loop)
    return loops, loose


def convex_hull(points: list[Point]) -> list[Point]:
    """The convex hull, anticlockwise with y down, as KiCad has it."""
    pts = sorted(set((round(x, 4), round(y, 4)) for x, y in points))
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[Point] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper: list[Point] = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def inside(poly: list[Point], p: Point, margin: float = 0.0) -> bool:
    """Whether p is inside a convex polygon, and at least `margin` mm in from every edge. A negative margin lets a
    point that far outside count as inside."""
    n = len(poly)
    if n < 3:
        return False
    area = sum(poly[i][0] * poly[(i + 1) % n][1] - poly[(i + 1) % n][0] * poly[i][1] for i in range(n))
    turn = 1.0 if area >= 0 else -1.0
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        cross = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
        # The distance from the edge, inward positive, whichever way the points run.
        if turn * cross / (math.dist(a, b) or 1.0) < margin:
            return False
    return True


def _on_edge(poly: list[Point], p: Point) -> bool:
    return inside(poly, p, -TOLERANCE) and not inside(poly, p, TOLERANCE)


def _in_circle(c: tuple[float, float, float], p: Point) -> bool:
    return math.dist(c[:2], p) <= c[2] + TOLERANCE


def _outline(root: list[Node], layer: str) -> tuple[float, float, float, float] | None:
    pts: list[tuple[float, float]] = []
    for kind in ("fp_line", "fp_rect", "fp_circle", "fp_arc", "fp_poly"):
        for g in _children(root, kind):
            lay = _child(g, "layer")
            if not lay or len(lay) < 2 or lay[1] != layer:
                continue
            if kind == "fp_circle":
                c, e = _nums(_child(g, "center"), 2), _nums(_child(g, "end"), 2)
                if c and e:
                    r = math.dist(c, e)
                    pts += [(c[0] - r, c[1] - r), (c[0] + r, c[1] + r)]
            elif kind == "fp_poly":
                for xy in _children(_child(g, "pts") or [], "xy"):
                    if v := _nums(xy, 2):
                        pts.append((v[0], v[1]))
            else:
                for key in ("start", "mid", "end"):
                    if v := _nums(_child(g, key), 2):
                        pts.append((v[0], v[1]))
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _pad_box(pads: list[Pad]) -> tuple[float, float, float, float]:
    if not pads:
        return (0.0, 0.0, 0.0, 0.0)
    return (
        min(p.x - p.width / 2 for p in pads),
        min(p.y - p.height / 2 for p in pads),
        max(p.x + p.width / 2 for p in pads),
        max(p.y + p.height / 2 for p in pads),
    )
