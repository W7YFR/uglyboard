"""The layout as SVG: the top view, and the bottom view (the side you solder), mirrored.

Each board is drawn at its size in mm, scaled up. Boards sit side by side in the order of layout.json. In the
bottom view each board is mirrored left to right on its own, so it reads as the board turned over.
"""

from __future__ import annotations

from uglyboard.layout import Layout, Report
from uglyboard.sym import esc

SCALE = 8  # px per mm
GAP = 12  # mm between boards
MARGIN = 6  # mm around the drawing

# Every color, in one place: theme A, "green-silver", a green board with silver pads. The board is a physical thing, so
# the board and everything on it keep their colors in both themes. Only the drawing's background and the board titles,
# which sit on it, follow the light or dark theme. A light line on the board has a dark outline drawn under it, so it
# also reads where it crosses a silver pad.
COLORS = {
    # the board
    "board": "#1d6b35",
    "board_edge": "#0f3d1e",
    "pad": "#c7ccd2",
    "pad_edge": "#8c939b",
    "hole": "#15181b",
    "label": "#eaf5ec",  # the hole names along the edges, with a halo in the board color
    # parts
    "body": "#ffffff",
    "body_edge": "#f7faf8",
    "body_outline": "#0b1f12",  # under the body's edge, so a body over the edge of the board shows on a white page
    "ghost": "#eaf5ec",  # the outline of a part on the other side
    "ghost_outline": "#0b1f12",
    "lead": "#0b1f12",
    "lead_outline": "#f4f6f8",
    "chip": "#ffffff",  # behind a part's name
    "chip_edge": "#1f2630",
    "chip_text": "#1f2630",
    "offb": "#fff5f9",  # an off-board part's pads and the chip behind its name
    "offb_edge": "#7a0f45",
    "offb_text": "#7a0f45",
    # wires: each type differs by width or dash, not by color
    "bare": "#f4f6f8",
    "leg": "#f4f6f8",
    "insulated": "#f4f6f8",
    "insulated_core": "#0b1f12",
    "jumper": "#f4f6f8",
    "bridge": "#f4f6f8",
    "wire_outline": "#0b1f12",
    "blob": "#e1e5e9",
    "blob_edge": "#0b1f12",
    "rat": "#ffc83d",  # a connection still to wire
    "rat_outline": "#1a1206",
    # around the board
    "page": "#ffffff",
    "page_text": "#1f2630",
    "page_dark": "#0d1117",
    "page_text_dark": "#dbe1e8",
}

# A part's body is see-through, so the pads and holes under it still show. Its edge, its pin dots and its name chip
# stay opaque.
BODY_OPACITY = 0.55


def blend(top: str, under: str, alpha: float) -> str:
    """The color `top` makes at `alpha` over `under`."""
    a, b = (int(top[i : i + 2], 16) for i in (1, 3, 5)), (int(under[i : i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(alpha * x + (1 - alpha) * y):02x}" for x, y in zip(a, b, strict=True))


# What shows through a body, at its worst: over a pad, over a hole, and over the board.
COLORS["body_over_pad"] = blend(COLORS["body"], COLORS["pad"], BODY_OPACITY)
COLORS["body_over_hole"] = blend(COLORS["body"], COLORS["hole"], BODY_OPACITY)
COLORS["body_over_board"] = blend(COLORS["body"], COLORS["board"], BODY_OPACITY)

# What must read against what: (foreground, background, "text" or "line", outline or None). Text needs 4.5:1 (WCAG).
# A line needs 3:1. A line with an outline passes when its color or its outline reaches 3:1 against what is under it,
# and its color reaches 3:1 against its outline. tests/test_layout.py measures every pair.
WIRES = ("bare", "leg", "insulated", "jumper", "bridge")
CONTRAST = [
    ("label", "board", "text", None),
    ("chip_text", "chip", "text", None),
    ("offb_text", "offb", "text", None),
    ("page_text", "page", "text", None),
    ("page_text_dark", "page_dark", "text", None),
    *[(w, u, "line", "wire_outline") for w in WIRES for u in ("board", "pad")],
    *[("rat", u, "line", "rat_outline") for u in ("board", "pad")],
    *[("ghost", u, "line", "ghost_outline") for u in ("board", "pad")],
    *[("body_edge", u, "line", "body_outline") for u in ("board", "pad", "page", "page_dark")],
    *[
        ("lead", u, "line", "lead_outline")
        for u in ("pad", "hole", "body_over_pad", "body_over_hole", "body_over_board")
    ],
    *[("chip", u, "line", "chip_edge") for u in ("board", "pad")],
    *[("offb", u, "line", "offb_edge") for u in ("board", "pad")],
]

# Each line's width in px. Its outline is OUTLINE px wider, so it shows OUTLINE / 2 on each side.
OUTLINE = 2.4
WIDTHS = {"bare": 3.5, "leg": 4, "insulated": 5, "jumper": 3.5, "bridge": 7, "rat": 2, "body": 1.5, "ghost": 1.5}
DASHES = {"leg": "0.1 6", "jumper": "10 5", "rat": "8 5", "ghost": "6 4"}

C = COLORS


def _line_css(name: str, color: str, outline: str) -> str:
    dash = f";stroke-dasharray:{DASHES[name]}" if name in DASHES else ""
    w = WIDTHS[name]
    return (
        f".{name}{{stroke:{C[color]};stroke-width:{w}{dash}}}\n"
        f".{name}-o{{stroke:{C[outline]};stroke-width:{w + OUTLINE}{dash}}}"
    )


CSS = f"""<style>
.lay{{font-family:-apple-system,"Segoe UI",Helvetica,Arial,sans-serif}}
.bg{{fill:{C["page"]}}}
.title{{fill:{C["page_text"]};font-size:12px;font-weight:600}}
.pcb{{fill:{C["board"]};stroke:{C["board_edge"]};stroke-width:1}}
.pad{{fill:{C["pad"]};stroke:{C["pad_edge"]};stroke-width:0.6}}
.hole{{fill:{C["hole"]}}}
.strip{{stroke:{C["pad"]};stroke-width:5;stroke-linecap:round}}
.mount{{fill:{C["hole"]};stroke:{C["board_edge"]};stroke-width:1}}
.lab{{fill:{C["label"]};font-size:9px;font-weight:600}}
.lab-o{{fill:{C["board"]};stroke:{C["board"]};stroke-width:3px;stroke-linejoin:round;font-size:9px;font-weight:600}}
.body{{fill:{C["body"]};fill-opacity:{BODY_OPACITY};stroke:{C["body_edge"]};stroke-width:{WIDTHS["body"]}}}
.body-o{{fill:none;stroke:{C["body_outline"]};stroke-width:{WIDTHS["body"] + OUTLINE}}}
.ghost,.ghost-o{{fill:none}}
{_line_css("ghost", "ghost", "ghost_outline")}
.lead{{fill:{C["lead"]};stroke:{C["lead_outline"]};stroke-width:1}}
.chip{{fill:{C["chip"]};stroke:{C["chip_edge"]};stroke-width:0.8}}
.chip-t{{fill:{C["chip_text"]};font-size:11px;font-weight:600}}
.offb{{fill:{C["offb"]};stroke:{C["offb_edge"]};stroke-width:1.2}}
.offb-t{{fill:{C["offb_text"]};font-size:11px;font-weight:600}}
.tr{{fill:none;stroke-linecap:round;stroke-linejoin:round}}
{_line_css("bare", "bare", "wire_outline")}
{_line_css("leg", "leg", "wire_outline")}
{_line_css("insulated", "insulated", "wire_outline")}
.core{{stroke:{C["insulated_core"]};stroke-width:1.6}}
{_line_css("jumper", "jumper", "wire_outline")}
{_line_css("bridge", "bridge", "wire_outline")}
.blob{{fill:{C["blob"]};stroke:{C["blob_edge"]};stroke-width:1}}
{_line_css("rat", "rat", "rat_outline")}
.rat,.rat-o{{fill:none;stroke-linecap:round}}
.other{{opacity:.35}}
@media (prefers-color-scheme: dark){{
.bg{{fill:{C["page_dark"]}}}
.title{{fill:{C["page_text_dark"]}}}
}}
</style>"""


def _label(x: float, y: float, anchor: str, text: str) -> str:
    """A hole name on the board's edge, over a copy of itself stroked in the board color: a halo that keeps any line
    under it from touching the letters."""
    at = f'x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}"'
    return f'<text class="lab-o" {at}>{text}</text><text class="lab" {at}>{text}</text>'


def chip(x: float, y: float, text: str, anchor: str, kind: str = "chip") -> str:
    """A name on an opaque rounded label, so it never sits on pads or holes. (x, y) is the text's anchor point at
    its middle height."""
    w, h = len(text) * 6.8 + 10, 16
    left = x - w / 2 if anchor == "middle" else (x - w if anchor == "end" else x)
    tx = left + w / 2
    return (
        f'<rect class="{kind}" x="{left:.1f}" y="{y - h / 2:.1f}" width="{w:.1f}" height="{h}" rx="4"/>'
        f'<text class="{kind}-t" x="{tx:.1f}" y="{y + 4:.1f}" text-anchor="middle">{esc(text)}</text>'
    )


def extent(lay: Layout, board, view: str) -> tuple[float, float, float, float]:
    """(left, top, right, bottom) in mm around a board and every part body on it, in this view, from the board's
    top-left corner. A part can hang over the edge, as a jack board does."""
    left, top, right, bottom = 0.0, 0.0, board.width, board.height
    for part in lay.parts.values():
        if part.board == board.id and part.body:
            x0, y0, x1, y1 = part.body
            if view == "bottom":
                x0, x1 = board.width - x1, board.width - x0
            left, top, right, bottom = min(left, x0), min(top, y0), max(right, x1), max(bottom, y1)
    return left, top, right, bottom


def svg(lay: Layout, report: Report, view: str) -> str:
    """One view of every board: "top" or "bottom"."""
    boxes = {b.id: extent(lay, b, view) for b in lay.boards.values()}
    top = min((e[1] for e in boxes.values()), default=0.0)
    bottom = max((e[3] for e in boxes.values()), default=0.0)
    parts: list[str] = []
    x = 0.0
    for board in lay.boards.values():
        left, _, right, _ = boxes[board.id]
        parts.append(_board(lay, report, board, view, x - left, -top))
        x += right - left + GAP
    w = max(x - GAP, 0) + 2 * MARGIN
    h = bottom - top + 2 * MARGIN + 6
    px, py = w * SCALE, h * SCALE
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {px:.0f} {py:.0f}" width="{px:.0f}" height="{py:.0f}" '
        f'class="lay">{CSS}<rect class="bg" width="{px:.0f}" height="{py:.0f}" rx="6"/>' + "".join(parts) + "</svg>"
    )


def _board(lay: Layout, report: Report, board, view: str, x0: float, y0: float) -> str:
    """One board, its top-left corner at (x0, y0) mm in the drawing."""

    def at(x: float, y: float) -> tuple[float, float]:
        """mm on the board, top view, to px in this view."""
        if view == "bottom":
            x = board.width - x
        return ((MARGIN + x0 + x) * SCALE, (MARGIN + 6 + y0 + y) * SCALE)

    def hole_at(c: int, r: int) -> tuple[float, float]:
        return at(*board.xy((c, r)))

    out: list[str] = []
    names: list[str] = []
    bx, by = at(0, 0)
    if view == "bottom":
        bx -= board.width * SCALE
    out.append(
        f'<text class="title" x="{bx:.1f}" y="{(MARGIN + 3) * SCALE:.1f}">Board {esc(board.id)} · '
        f"{esc(board.name)} · {'top' if view == 'top' else 'bottom, mirrored'}</text>"
    )
    out.append(
        f'<rect class="pcb" x="{bx:.1f}" y="{by:.1f}" width="{board.width * SCALE:.1f}" '
        f'height="{board.height * SCALE:.1f}" rx="{1.5 * SCALE:.1f}"/>'
    )

    copper = board.copper_on(view)
    for group in board.groups:
        pts = " ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in (hole_at(*h) for h in group))
        out.append(f'<polyline class="strip" points="{pts}"/>')
    pr, hr = board.pad / 2 * SCALE, board.hole / 2 * SCALE
    for r in range(board.rows):
        for c in range(board.cols):
            hx, hy = hole_at(c, r)
            if copper:
                out.append(f'<circle class="pad" cx="{hx:.1f}" cy="{hy:.1f}" r="{pr:.1f}"/>')
            out.append(f'<circle class="hole" cx="{hx:.1f}" cy="{hy:.1f}" r="{hr:.1f}"/>')

    # Mounting holes, and the hole names along the edges: columns above and below, rows left and right.
    for mx, my, d in board.mounting_holes:
        hx, hy = at(mx, my)
        out.append(f'<circle class="mount" cx="{hx:.1f}" cy="{hy:.1f}" r="{d / 2 * SCALE:.1f}"/>')
    top_y, bottom_y = hole_at(0, 0)[1] - 0.75 * board.pitch * SCALE, hole_at(0, board.rows - 1)[1]
    for c in range(board.cols):
        hx = hole_at(c, 0)[0]
        for y in (top_y, bottom_y + 0.75 * board.pitch * SCALE + 6):
            names.append(_label(hx, y, "middle", board.col_label(c)))
    step = 0.6 * board.pitch * SCALE
    for r in range(board.rows):
        xs = (hole_at(0, r)[0], hole_at(board.cols - 1, r)[0])
        hy = hole_at(0, r)[1] + 3.5
        names.append(_label(min(xs) - step, hy, "end", board.row_label(r)))
        names.append(_label(max(xs) + step, hy, "start", board.row_label(r)))

    for blob in lay.blobs:
        if blob.board != board.id:
            continue
        cls = "blob" if blob.side == view else "blob other"
        for h in blob.holes:
            hx, hy = hole_at(*h)
            out.append(f'<circle class="{cls}" cx="{hx:.1f}" cy="{hy:.1f}" r="{pr * 1.25:.1f}"/>')
        for a in blob.holes:
            for b in blob.holes:
                if a < b and abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1:
                    (ax, ay), (cx, cy) = hole_at(*a), hole_at(*b)
                    seg = f'x1="{ax:.1f}" y1="{ay:.1f}" x2="{cx:.1f}" y2="{cy:.1f}"'
                    out.append(
                        f"<g{'' if blob.side == view else ' class="other"'}>"
                        f'<line class="tr bridge-o" {seg}/><line class="tr bridge" {seg}/></g>'
                    )

    for part in sorted(lay.parts.values(), key=lambda p: p.ref):
        if part.board != board.id:
            continue
        if part.offboard:
            for q in part.pins:
                hx, hy = hole_at(*q.node[1:])
                s = 0.9 * board.pitch * SCALE
                out.append(
                    f'<rect class="offb" x="{hx - s / 2:.1f}" y="{hy - s / 2:.1f}" width="{s:.1f}" '
                    f'height="{s:.1f}" rx="2"/>'
                )
            # The name goes beside the pads, toward the middle of the board, so it stays clear of the hole names
            # along the edges.
            spots = [hole_at(*q.node[1:]) for q in part.pins] or [hole_at(*part.at)]
            xs, hy = [s[0] for s in spots], spots[0][1] + 3.5
            middle = (hole_at(0, 0)[0] + hole_at(board.cols - 1, 0)[0]) / 2
            gap = 0.7 * board.pitch * SCALE
            if sum(xs) / len(xs) > middle:
                x, anchor = min(xs) - gap, "end"
            else:
                x, anchor = max(xs) + gap, "start"
            names.append(chip(x, hy - 3.5, f"{part.ref} (off the board)", anchor, "offb"))
            continue
        box = None
        if part.body:
            (x1, y1), (x2, y2) = at(part.body[0], part.body[1]), at(part.body[2], part.body[3])
            cls = "body" if part.side == view else "ghost"
            box_attrs = (
                f'x="{min(x1, x2):.1f}" y="{min(y1, y2):.1f}" '
                f'width="{abs(x2 - x1):.1f}" height="{abs(y2 - y1):.1f}" rx="3"'
            )
            # The outline first, under the edge, so the edge reads on the board, on a pad and on the page.
            out.append(f'<rect class="{cls}-o" {box_attrs}/><rect class="{cls}" {box_attrs}/>')
            box = ((x1 + x2) / 2, (y1 + y2) / 2)
        for q in part.pins:
            hx, hy = hole_at(*q.node[1:])
            out.append(f'<circle class="lead" cx="{hx:.1f}" cy="{hy:.1f}" r="{hr * 0.9:.1f}"/>')
        if box and part.side == view:
            names.append(chip(box[0], box[1], part.ref, "middle"))

    for t in lay.traces:
        if t.board != board.id:
            continue
        pts = " ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in (hole_at(*h) for h in t.path))
        group = "<g>" if t.side == view else '<g class="other">'
        drawn = f'<polyline class="tr {t.type}-o" points="{pts}"/><polyline class="tr {t.type}" points="{pts}"/>'
        if t.type == "insulated":  # a dark core, so insulated wire reads as a sleeve, not by its color alone
            drawn += f'<polyline class="tr core" points="{pts}"/>'
        out.append(f"{group}{drawn}</g>")

    for r in report.ratsnest:
        if r["from"][0] == board.id and r["to"][0] == board.id:
            (ax, ay), (cx, cy) = hole_at(*r["from"][1:]), hole_at(*r["to"][1:])
            seg = f'x1="{ax:.1f}" y1="{ay:.1f}" x2="{cx:.1f}" y2="{cy:.1f}"'
            out.append(f'<line class="rat-o" {seg}/><line class="rat" {seg}/>')
    return "".join(out + names)  # the names last, on top of every wire and outline


# The colors of layout.html around the views, light and dark.
PAGE_LIGHT = {"paper": "#f6f7f4", "plate": "#ffffff", "ink": "#1f2630", "ink-2": "#5d6673", "rule": "#d9ddd6",
              "new": "#c2185b"}  # fmt: skip
PAGE_DARK = {"paper": "#14181d", "plate": "#1a1f25", "ink": "#dbe1e8", "ink-2": "#98a2ae", "rule": "#2d343c",
             "new": "#f06a9b"}  # fmt: skip
# (foreground, background, kind, name) for every text on the page, in both themes. Measured by the tests.
PAGE_CONTRAST = [
    (theme[f], theme[b], "text", f"{name} {f} on {b}")
    for name, theme in (("light", PAGE_LIGHT), ("dark", PAGE_DARK))
    for f, b in (("ink", "paper"), ("ink", "plate"), ("ink-2", "paper"), ("ink-2", "plate"), ("new", "plate"))
]


def _vars(theme: dict) -> str:
    return " ".join(f"--{k}: {v};" for k, v in theme.items())


PAGE = """<!doctype html>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
:root {{ {light} }}
@media (prefers-color-scheme: dark) {{ :root {{ {dark} }} }}
body {{ margin: 0; background: var(--paper); color: var(--ink); font: 15px/1.55 system-ui, -apple-system, sans-serif; }}
.wrap {{ max-width: 1240px; margin: 0 auto; padding: 28px 16px 64px; display: grid; gap: 24px; }}
h1 {{ font-size: 1.9rem; margin: 0; }}
h2 {{ font-size: 1.2rem; margin: 0 0 8px; }}
nav a {{ color: var(--ink); margin-right: 14px; }}
section {{ background: var(--plate); border: 1px solid var(--rule); border-radius: 4px; padding: 14px 16px; }}
section {{ min-width: 0; }}
.scroll {{ overflow-x: auto; }}
.scroll svg {{ display: block; max-width: none; height: auto; }}
ul {{ margin: 0; padding-left: 1.2em; }}
li {{ margin: 2px 0; }}
.none {{ color: var(--ink-2); margin: 0; }}
.count {{ color: var(--new); }}
details {{ margin: 4px 0; }}
summary {{ cursor: pointer; }}
details ul {{ margin: 4px 0 8px; }}
</style>
<div class="wrap">
  <h1>{title}</h1>
  <nav>{links}</nav>
  <section id="top"><h2>From the top</h2><div class="scroll">{top}</div></section>
  <section id="bottom"><h2>From the bottom, the side you solder (mirrored)</h2>
    <div class="scroll">{bottom}</div></section>
  {problems}
  {todo}
</div>
"""


def page(lay: Layout, report: Report, title: str, schematics: bool) -> str:
    """layout.html: both views, then the layout's problems, then its work still to do, by net and hole name."""
    links = '<a href="#top">Top</a><a href="#bottom">Bottom</a>'
    if report.problems:
        items = "".join(f"<li>{esc(f'{p.item}: {p.message}')}</li>" for p in report.problems)
        problems = (
            f'<section id="problems"><h2>Problems <span class="count">({len(report.problems)})</span></h2>'
            f"<ul>{items}</ul></section>"
        )
        links += '<a href="#problems">Problems</a>'
    else:
        problems = '<p class="none">The layout has no problems.</p>'
    todo = ""
    if report.has_todo:
        n = len(report.ratsnest)
        nets = "".join(
            f"<details><summary>{esc(net)}: {len(lines)} connection{'' if len(lines) == 1 else 's'}</summary>"
            f"<ul>{''.join(f'<li>{esc(line)}</li>' for line in lines)}</ul></details>"
            for net, lines in report.by_net()
        )
        unplaced = f"<p>Not placed: {esc(', '.join(report.unplaced))}</p>" if report.unplaced else ""
        todo = (
            f'<section id="todo"><details><summary><h2 style="display:inline">Still to wire ({n})</h2></summary>'
            f"<p>{esc(report.todo_summary())}</p>{nets}{unplaced}</details></section>"
        )
        links += '<a href="#todo">Still to wire</a>'
    if schematics:
        links += '<a href="schematics.html">Schematics</a>'
    return PAGE.format(
        light=_vars(PAGE_LIGHT),
        dark=_vars(PAGE_DARK),
        title=esc(title),
        links=links,
        problems=problems,
        todo=todo,
        top=svg(lay, report, "top"),
        bottom=svg(lay, report, "bottom"),
    )
