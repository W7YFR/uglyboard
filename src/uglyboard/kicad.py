"""Read KiCad footprint files (`.kicad_mod`).

A `.kicad_mod` file is one S-expression. This reads the parts uglyboard uses: the pads (name, position, size,
drill), the body outline from the fabrication layer, and whether the part is through-hole or surface mount.
"""

from __future__ import annotations

import math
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
    return Footprint(name=name, pads=tuple(pads), body=body, mount=mount, kicad_id=kicad_id)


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
