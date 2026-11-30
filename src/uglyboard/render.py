"""The layout as SVG: the top view, and the bottom view, mirrored.

Each board is drawn at its size in mm, scaled up. Boards sit side by side in the order of layout.json. In the
bottom view each board is mirrored left to right on its own, so it reads as the board turned over.
"""

from __future__ import annotations

import json
from importlib.resources import files

from uglyboard import themes
from uglyboard.layout import Layout, Report
from uglyboard.sym import esc

SCALE = 8  # px per mm
GAP = 12  # mm between boards
MARGIN = 6  # mm around the drawing

# Every color comes from a theme, as a CSS custom property such as --board, set on the drawing. A saved SVG carries
# its project's theme, and the layout page can switch theme by setting the properties again. A light line on the
# board has an outline drawn under it, so it also reads where it crosses a pad.

# Each line's width in px. Its outline is OUTLINE px wider, so it shows OUTLINE / 2 on each side.
OUTLINE = 2.4
WIDTHS = {"bare": 3.5, "leg": 4, "insulated": 5, "jumper": 3.5, "bridge": 7, "rat": 2, "body": 1.5, "ghost": 1.5}
DASHES = {"leg": "0.1 6", "jumper": "10 5", "rat": "8 5", "ghost": "6 4"}


def _var(name: str) -> str:
    return f"var(--{name.replace('_', '-')})"


def _line_css(name: str, color: str, outline: str) -> str:
    dash = f";stroke-dasharray:{DASHES[name]}" if name in DASHES else ""
    w = WIDTHS[name]
    return (
        f".{name}{{stroke:{_var(color)};stroke-width:{w}{dash}}}\n"
        f".{name}-o{{stroke:{_var(outline)};stroke-width:{w + OUTLINE}{dash}}}"
    )


def theme_vars(colors: dict[str, str], opacity: float) -> str:
    """CSS declarations that set every color of a theme, in one mode, with the page colors of that mode."""
    return ";".join(f"--{k.replace('_', '-')}:{v}" for k, v in colors.items()) + f";--body-opacity:{opacity}"


def theme_css(theme: themes.Theme, selector: str = ".lay") -> str:
    """The theme's colors on `selector`, light, then dark where they differ."""
    light = theme_vars({**theme.light, **themes.PAGE["light"]}, theme.opacity)
    dark = {**theme.dark, **themes.PAGE["dark"]}
    dark = {k: v for k, v in dark.items() if v != {**theme.light, **themes.PAGE["light"]}[k]}
    return (
        f"{selector}{{{light}}}\n@media (prefers-color-scheme: dark){{{selector}{{{theme_vars(dark, theme.opacity)}}}}}"
    )


RULES = f"""
.lay{{font-family:-apple-system,"Segoe UI",Helvetica,Arial,sans-serif}}
.bg{{fill:var(--page)}}
.title{{fill:var(--page-text);font-size:12px;font-weight:600}}
.pcb{{fill:var(--board);stroke:var(--board-edge);stroke-width:1}}
.pad{{fill:var(--pad);stroke:var(--pad-edge);stroke-width:0.6}}
.hole{{fill:var(--hole)}}
.strip{{stroke:var(--pad);stroke-width:5;stroke-linecap:round}}
.mount{{fill:var(--hole);stroke:var(--board-edge);stroke-width:1}}
.lab{{fill:var(--label);font-size:9px;font-weight:600}}
.lab-o{{fill:var(--board);stroke:var(--board);stroke-width:3px;stroke-linejoin:round;font-size:9px;font-weight:600}}
.body{{fill:var(--body);fill-opacity:var(--body-opacity);stroke:var(--body-edge);stroke-width:{WIDTHS["body"]}}}
.body-o{{fill:none;stroke:var(--body-outline);stroke-width:{WIDTHS["body"] + OUTLINE}}}
.ghost,.ghost-o{{fill:none}}
{_line_css("ghost", "ghost", "body_outline")}
.lead{{fill:var(--lead);stroke:var(--lead-outline);stroke-width:1}}
.chip{{fill:var(--chip);stroke:var(--chip-text);stroke-width:0.8}}
.chip-t{{fill:var(--chip-text);font-size:11px;font-weight:600}}
.offb{{fill:var(--offb);stroke:var(--offb-text);stroke-width:1.2}}
.offb-t{{fill:var(--offb-text);font-size:11px;font-weight:600}}
.fly{{fill:none;stroke:var(--offb-text);stroke-width:1.5;stroke-dasharray:1 3;stroke-linecap:round}}
.mark{{fill:none;stroke:var(--body-edge);stroke-width:1.2;stroke-linejoin:round}}
.pin1{{fill:var(--lead);stroke:var(--lead-outline);stroke-width:1}}
.tr{{fill:none;stroke-linecap:round;stroke-linejoin:round}}
{_line_css("bare", "bare", "bare_outline")}
{_line_css("leg", "bare", "bare_outline")}
{_line_css("insulated", "wire", "wire_outline")}
.core{{stroke:var(--wire-outline);stroke-width:1.6}}
{_line_css("jumper", "wire", "wire_outline")}
{_line_css("bridge", "blob", "blob_edge")}
.blob{{fill:var(--blob);stroke:var(--blob-edge);stroke-width:1}}
{_line_css("rat", "rat", "rat_outline")}
.rat,.rat-o{{fill:none;stroke-linecap:round}}
.other{{opacity:.35}}
"""


def css(theme: themes.Theme) -> str:
    return f"<style>\n{theme_css(theme)}{RULES}</style>"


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
    rows = tray(lay, board)
    if rows:
        bottom = max(bottom, max(y for _, y in rows.values()) + 4)
    for part in lay.parts.values():
        if part.board == board.id and part.body:
            x0, y0, x1, y1 = part.body
            if view == "bottom":
                x0, x1 = board.width - x1, board.width - x0
            left, top, right, bottom = min(left, x0), min(top, y0), max(right, x1), max(bottom, y1)
    return left, top, right, bottom


def svg(lay: Layout, report: Report, view: str, theme: themes.Theme | None = None) -> str:
    """One view of every board, "top" or "bottom", in a theme: by default, the default theme."""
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
        f'class="lay">{css(theme or themes.theme())}<rect class="bg" width="{px:.0f}" height="{py:.0f}" rx="6"/>'
        + "".join(parts)
        + "</svg>"
    )


TRAY = 8.0  # mm below a board, or below the lowest body that hangs off it, to its row of off-board parts


def tray(lay: Layout, board) -> dict[str, tuple[float, float]]:
    """Where each off-board part's box sits, in a row below the board and below any body that hangs off it: its
    middle, mm, top view. The editor has the same row."""
    low = max([board.height] + [p.shape.box()[3] for p in lay.parts.values() if p.board == board.id and p.shape])
    out, x = {}, board.first_hole[0]
    for part in sorted(lay.parts.values(), key=lambda p: p.ref):
        if part.board == board.id and part.offboard:
            w = (len(part.ref) * 6.8 + 14) / SCALE
            out[part.ref] = (x + w / 2, low + TRAY)
            x += w + 2
    return out


def wire_class(t) -> str:
    """A wire's color, as its CSS class. It comes from here only, so a color per net or per wire can be added in one
    place. The editor has the same function, wireClass."""
    return t.type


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

    boxes = tray(lay, board)
    for part in sorted(lay.parts.values(), key=lambda p: p.ref):
        if part.board != board.id:
            continue
        if part.offboard:
            # Off the board: a box in the row below it, and a flying lead to the hole each pin lands at.
            bx, by = at(*boxes[part.ref])
            for q in part.pins:
                hx, hy = hole_at(*q.node[1:])
                out.append(f'<line class="fly" x1="{bx:.1f}" y1="{by:.1f}" x2="{hx:.1f}" y2="{hy:.1f}"/>')
                tag = part.ref if len(part.pins) == 1 else f"{part.ref} {q.pin}"
                # The tag goes beside the hole, toward the middle of the board, clear of the hole names on the edges.
                step = 0.5 * board.pitch * SCALE
                left = hx < (hole_at(0, 0)[0] + hole_at(board.cols - 1, 0)[0]) / 2
                names.append(chip(hx + step if left else hx - step, hy - step, tag, "start" if left else "end", "offb"))
            names.append(chip(bx, by, part.ref, "middle", "offb"))
            continue
        middle = None
        if part.shape:
            cls = "body" if part.side == view else "ghost"
            outline = _shape(part.shape, at)
            # The outline first, under the edge, so the edge reads on the board, on a pad and on the page.
            out.append(outline.format(cls=f"{cls}-o") + outline.format(cls=cls))
            if part.side == view:
                for m in part.marks:
                    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in (at(*p) for p in m))
                    out.append(f'<polyline class="mark" points="{pts}"/>')
            # The name in the middle of the body, or above a body too small to hold it, so its marks still show.
            left, top, right, bottom = part.shape.box()
            small = (bottom - top) * SCALE < 28 or (right - left) * SCALE < len(part.ref) * 6.8 + 16
            middle = at((left + right) / 2, top) if small else at((left + right) / 2, (top + bottom) / 2)
            if small:
                middle = (middle[0], middle[1] - 11)
        for i, q in enumerate(part.pins):
            hx, hy = hole_at(*q.node[1:])
            if q.pin == "1" or (i == 0 and not any(p.pin == "1" for p in part.pins)):
                s1 = hr * 1.8
                box = f'x="{hx - s1 / 2:.1f}" y="{hy - s1 / 2:.1f}" width="{s1:.1f}" height="{s1:.1f}"'
                out.append(f'<rect class="pin1" {box}/>')
            else:
                out.append(f'<circle class="lead" cx="{hx:.1f}" cy="{hy:.1f}" r="{hr * 0.9:.1f}"/>')
        if middle and part.side == view:
            names.append(chip(middle[0], middle[1], part.ref, "middle"))

    for t in lay.traces:
        if t.board != board.id:
            continue
        pts = " ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in (hole_at(*h) for h in t.path))
        group = "<g>" if t.side == view else '<g class="other">'
        kind = wire_class(t)
        drawn = f'<polyline class="tr {kind}-o" points="{pts}"/><polyline class="tr {kind}" points="{pts}"/>'
        if t.type == "insulated":  # a dark core, so insulated wire reads as a sleeve, not by its color alone
            drawn += f'<polyline class="tr core" points="{pts}"/>'
        out.append(f"{group}{drawn}</g>")

    for r in report.ratsnest:
        if r["from"][0] == board.id and r["to"][0] == board.id:
            (ax, ay), (cx, cy) = hole_at(*r["from"][1:]), hole_at(*r["to"][1:])
            seg = f'x1="{ax:.1f}" y1="{ay:.1f}" x2="{cx:.1f}" y2="{cy:.1f}"'
            out.append(f'<line class="rat-o" {seg}/><line class="rat" {seg}/>')
    return "".join(out + names)  # the names last, on top of every wire and outline


def _shape(shape, at) -> str:
    """A body outline as SVG, with {cls} left for its class. `at` takes mm on the board to px."""
    if shape.circle is not None:
        cx, cy = at(shape.circle[0], shape.circle[1])
        return f'<circle class="{{cls}}" cx="{cx:.1f}" cy="{cy:.1f}" r="{shape.circle[2] * SCALE:.1f}"/>'
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in (at(*p) for p in shape.points))
    return f'<polygon class="{{cls}}" points="{pts}"/>'


# The colors of layout.html around the views, light and dark.
PAGE_LIGHT = {"paper": "#f6f7f4", "plate": "#ffffff", "ink": "#1f2630", "ink-2": "#5d6673", "rule": "#d9ddd6",
              "new": "#c2185b", "pass": "#1d6b35"}  # fmt: skip
PAGE_DARK = {"paper": "#14181d", "plate": "#1a1f25", "ink": "#dbe1e8", "ink-2": "#98a2ae", "rule": "#2d343c",
             "new": "#f06a9b", "pass": "#7fd39a"}  # fmt: skip
# (foreground, background, kind, name) for every text on the page, in both themes. Measured by the tests.
PAGE_CONTRAST = [
    (theme[f], theme[b], "text", f"{name} {f} on {b}")
    for name, theme in (("light", PAGE_LIGHT), ("dark", PAGE_DARK))
    for f, b in (
        ("ink", "paper"),
        ("ink", "plate"),
        ("ink-2", "paper"),
        ("ink-2", "plate"),
        ("new", "plate"),
        ("pass", "plate"),
        ("new", "paper"),
    )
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
.notice {{ border-color: var(--new); }}
.colors {{ display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }}
select, button, input {{ font: inherit; color: var(--ink); background: var(--plate); border: 1px solid var(--ink-2);
  border-radius: 4px; padding: 4px 8px; }}
/* The chevron is drawn here, 10px in from the right edge, so it never sits on the edge. */
select {{ appearance: none; -webkit-appearance: none; padding-right: 28px;
  background-image: linear-gradient(45deg, transparent 50%, currentColor 50%),
    linear-gradient(135deg, currentColor 50%, transparent 50%);
  background-position: right 15px center, right 10px center; background-size: 5px 5px; background-repeat: no-repeat; }}
:focus-visible {{ outline: 3px solid var(--new); outline-offset: 2px; }}
.groups {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 12px; }}
fieldset {{ border: 1px solid var(--rule); border-radius: 4px; margin: 0; padding: 8px 12px; }}
legend {{ font-weight: 600; padding: 0 4px; }}
.pick {{ display: grid; grid-template-columns: 44px 1fr 6.5em; gap: 8px; align-items: center; margin: 4px 0; }}
.pick input[type=color] {{ width: 44px; height: 30px; padding: 2px; }}
.pick input[type=text] {{ font-family: ui-monospace, monospace; font-size: 0.9em; padding: 3px 6px; width: 100%;
  box-sizing: border-box; }}
.pick input[aria-invalid] {{ border-color: var(--new); }}
h3 {{ font-size: 1rem; margin: 16px 0 4px; }}
.pass, .fail {{ font-weight: 600; display: inline-block; min-width: 4.5em; }}
.pass {{ color: var(--pass); }}
.fail {{ color: var(--new); }}
ul.ratios {{ list-style: none; padding: 0; columns: 2 380px; }}
.actions {{ display: flex; gap: 8px; margin: 12px 0 4px; }}
pre {{ background: var(--paper); border: 1px solid var(--rule); border-radius: 4px; padding: 8px 12px;
  overflow-x: auto; }}
</style>
<style id="theme-now"></style>
<div class="wrap">
  <h1>{title}</h1>
  <nav>{links}</nav>
  {notice}
  <div class="colors" id="colors" hidden>
    <label for="theme">Board colors</label>
    <select id="theme">{options}</select>
  </div>
  <section id="top"><h2>From the top</h2><div class="scroll">{top}</div></section>
  {custom}
  <section id="bottom"><h2>From the bottom (mirrored)</h2>
    <div class="scroll">{bottom}</div></section>
  {problems}
  {todo}
</div>
<script type="application/json" id="theme-data">{data}</script>
<script>
{script}
</script>
"""


CUSTOM = """<section id="custom" hidden aria-labelledby="custom-title">
    <h2 id="custom-title">Custom colors</h2>
    <p class="none">Each change shows on the board at once.</p>
    <div class="groups">{groups}</div>
    <h3>Contrast</h3>
    <p class="none">Text needs a ratio of 4.5:1 or more. A line needs 3:1 or more.
      A higher number is easier to read.</p>
    <p id="ratio-sum" role="status"></p>
    <ul id="ratios-low" class="ratios"></ul>
    <details><summary id="ratios-ok-sum">Pairs that pass</summary><ul id="ratios-ok" class="ratios"></ul></details>
    <div class="actions"><button type="button" id="copy">Copy settings</button>
      <button type="button" id="reset">Reset</button></div>
    <p class="none">Copy settings puts the lines below on the clipboard. Paste them into the project's pyproject.toml.
      If pyproject.toml has a [tool.uglyboard] table already, put the theme line in that table.</p>
    <p class="none" id="reset-note"></p>
    <p id="copied" role="status"></p>
    <pre id="settings"></pre>
  </section>"""


def _custom() -> str:
    groups = []
    for group, names in themes.GROUPS.items():
        picks = "".join(
            f'<div class="pick"><input type="color" id="c-{k}" data-name="{k}" aria-label="{esc(label)}">'
            f'<label for="c-{k}">{esc(label)}</label>'
            f'<input type="text" id="t-{k}" data-name="{k}" aria-label="{esc(label)}, as #rrggbb" maxlength="7" '
            f'spellcheck="false" autocomplete="off"></div>'
            for k, label in names.items()
        )
        groups.append(f"<fieldset><legend>{group}</legend>{picks}</fieldset>")
    return CUSTOM.format(groups="".join(groups))


def theme_data(theme: themes.Theme, store_as: str | None = None) -> str:
    """The data the theme picker reads, as JSON for a script tag. `store_as` is the path of the layout page whose
    remembered choice to share, for a page at another path."""
    data = {
        "storeAs": store_as,
        "start": "project" if theme.changes else theme.name,
        "project": {"light": theme.light, "dark": theme.dark, "opacity": theme.opacity, "base": theme.name},
        "themes": themes.THEMES,
        "page": themes.PAGE,
        "names": {**themes.NAMES, **themes.PAGE_NAMES, **themes.THROUGH_NAMES},
        "through": themes.THROUGH,
        "pairs": themes.PAIRS,
        "needs": themes.NEEDS,
    }
    return script_json(data)


def script_json(data) -> str:
    """JSON to put inside a <script> tag. Every < is escaped, so no value can end the tag or start a comment."""
    return json.dumps(data, separators=(",", ":")).replace("<", "\\u003c")


def picker_options(theme: themes.Theme) -> str:
    """The theme picker's options: the project's own colors when it has any, each theme, and Custom."""
    options = (
        "".join(f'<option value="{k}">{esc(t["title"])}</option>' for k, t in themes.THEMES.items())
        + '<option value="custom">Custom</option>'
    )
    if theme.changes:
        options = '<option value="project">This project\'s colors</option>' + options
    return options


def page(lay: Layout, report: Report, title: str, schematics: bool, theme: themes.Theme | None = None) -> str:
    """layout.html: both views, then the layout's problems, then its work still to do, by net and hole name. A
    picker above the views switches the board's colors, and a Custom panel sets each one."""
    theme = theme or themes.theme()
    options = picker_options(theme)
    notice = ""
    low = theme.low()
    if low:
        items = "".join(f"<li>{esc(x)}</li>" for x in low)
        notice = (
            f'<section class="notice" id="contrast"><h2>The project\'s colors are hard to read in '
            f"{len(low)} place{'' if len(low) == 1 else 's'}</h2>"
            f"<p>These colors come from pyproject.toml.</p><ul>{items}</ul></section>"
        )
    links = (
        '<a href="#top">Top</a><a href="#bottom">Bottom</a><a id="edit-link" href="/edit" hidden>Edit the layout</a>'
    )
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
        top=svg(lay, report, "top", theme),
        bottom=svg(lay, report, "bottom", theme),
        notice=notice,
        options=options,
        custom=_custom(),
        data=theme_data(theme),
        script=files("uglyboard").joinpath("templates/layout.js").read_text(encoding="utf-8"),
    )
