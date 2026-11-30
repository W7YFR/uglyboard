"""What a project's `schematic.py` gives uglyboard: its sheets, and the page around them.

A project's `schematic.py` draws each sheet with `uglyboard.sym` and ends with one `Page`:

    from uglyboard.schematic import Page, Panel, SheetSpec
    from uglyboard.sym import Sheet

    def sidetone():
        s = Sheet()
        ...
        return s

    PAGE = Page(
        title="Vail XIAO Schematics",
        sheets=[SheetSpec("sidetone", "Sidetone and headphones", sidetone, parts="J2 · T1", text="...")],
    )

A sheet with proposals draws each one when its key is in `on`: `def latch(on=frozenset())`, with
`proposals=[("poweron", "Power-on from the Mega")]`. uglyboard draws every combination of a sheet's proposals.
Text fields are plain text. A word in `backticks` shows as code.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from importlib.resources import files

from uglyboard.netlist import Netlist
from uglyboard.sym import standalone


@dataclass
class SheetSpec:
    id: str
    title: str
    draw: Callable[..., object]
    parts: str = ""  # the parts on the sheet, for its title block
    text: str = ""  # what the sheet shows
    nav: str | None = None  # a shorter title for the list of sheets at the top
    proposals: Sequence[tuple[str, str]] = ()  # (key, label)


@dataclass
class Panel:
    """A table or a note beside the sheets, as a pin map."""

    id: str
    title: str
    text: str = ""
    columns: Sequence[str] = ()
    rows: Sequence[Sequence[str]] = ()
    code_columns: Sequence[int] = ()  # columns shown in the code font
    nav: str | None = None
    after: bool = False  # after the sheets, not before them


@dataclass
class Page:
    title: str
    intro: str = ""  # under the title of the page
    sheets: Sequence[SheetSpec] = ()
    panels: Sequence[Panel] = ()
    changes: Sequence[tuple[str, str]] = ()  # proposed changes: (where, what)
    markdown_intro: str = ""  # under the title of schematics.md
    parts_text: str = ""  # above the parts table
    footer: str = ""


# ---- variants -------------------------------------------------------------- #


def combos(props: Sequence[tuple[str, str]]) -> list[tuple[str, ...]]:
    """Every subset of a sheet's proposal keys, as sorted tuples: (), ('a',), ('a', 'b'), ..."""
    keys = sorted(k for k, _ in props)
    out: list[tuple[str, ...]] = [()]
    for k in keys:
        out += [c + (k,) for c in out]
    return sorted(out, key=lambda c: (len(c), c))


def variant_name(sheet: str, combo: tuple[str, ...]) -> str:
    return "+".join((sheet, *combo))


def variants(spec: SheetSpec) -> list[tuple[tuple[str, ...], str]]:
    """[(combo, name)] for a sheet: as built first, then each proposal, then combinations."""
    return [(c, variant_name(spec.id, c)) for c in combos(spec.proposals)]


def draw(spec: SheetSpec, combo: tuple[str, ...] = ()):
    return spec.draw(frozenset(combo)) if spec.proposals else spec.draw()


def sheet_parts(page: Page) -> list[dict]:
    """Each sheet's title and the refs its as-built drawing draws a symbol for, in the order of the page. A sheet
    that gives its symbols no ref has no parts here."""
    return [{"title": spec.title, "refs": list(draw(spec).refs)} for spec in page.sheets]


# ---- text ------------------------------------------------------------------ #


def esc(s: str) -> str:
    return html.escape(s, quote=False)


def inline(s: str) -> str:
    """Plain text as HTML, with `backticks` as code."""
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", esc(s))


def entry_label(nl: Netlist, refs: Sequence[str], value: str) -> str:
    """How the parts table names a parts entry: its value code, else its ref, else its first and last refs."""
    return nl.code_for(value) or (refs[0] if len(refs) == 1 else f"{refs[0]}–{refs[-1]}")


# ---- the page -------------------------------------------------------------- #


def page_html(page: Page, nl: Netlist, layout: bool = False) -> str:
    """schematics.html. With `layout`, the list of sheets also links to layout.html."""
    figs = []
    for i, spec in enumerate(page.sheets):
        body = "".join(
            f'<div class="plate" data-combo="{"+".join(c)}"{"" if not c else " hidden"}>{draw(spec, c).svg()}</div>'
            for c, _ in variants(spec)
        )
        tag = ""
        if spec.proposals:
            tag = (
                '<div class="props" role="group" aria-label="Proposed changes on this sheet">'
                '<span class="props-lab">Show proposed:</span>'
                + "".join(
                    f'<button type="button" data-k="{esc(k)}" aria-pressed="false">{esc(label)}</button>'
                    for k, label in spec.proposals
                )
                + "</div>"
            )
        boards = f'<span class="tb-boards">{esc(spec.parts)}</span>'
        figs.append(f"""<section class="sheet" id="{esc(spec.id)}">
  <header class="tb">
    <span class="tb-sheet">Sheet {i + 1}</span><h2>{esc(spec.title)}</h2>{boards}{tag}
  </header>
  <p class="desc">{inline(spec.text)}</p>
  <div class="scroll">{body}</div>
</section>""")

    before = [_panel(p) for p in page.panels if not p.after]
    if page.changes:
        items = "".join(
            f'<li><span class="where">{esc(w)}</span><span>{inline(t)}</span></li>' for w, t in page.changes
        )
        before.insert(
            0,
            f'  <section class="panel" id="changes">\n    <h3>Proposed changes</h3>\n'
            f'    <ol class="changes">{items}</ol>\n  </section>',
        )
    after = [_panel(p) for p in page.panels if p.after]

    toc = [(p.id, p.nav or p.title) for p in page.panels if not p.after]
    toc += [(s.id, s.nav or s.title) for s in page.sheets]
    toc += [(p.id, p.nav or p.title) for p in page.panels if p.after]
    toc.append(("parts", "Parts"))
    links = [(f"#{i}", text) for i, text in toc]
    if layout:
        links.append(("layout.html", "Layout"))

    bom = "".join(
        f'<tr><td class="code">{esc(entry_label(nl, e.refs, e.value))}</td><td>{esc(e.value)}</td>'
        f'<td class="num">{len(e.refs)}</td><td>{inline(e.notes)}</td></tr>'
        for e in nl.entries
    )

    out = files("uglyboard").joinpath("templates/schematics.html").read_text(encoding="utf-8")
    swaps = {
        "TITLE": esc(page.title),
        "INTRO": f"<p>{inline(page.intro)}</p>" if page.intro else "",
        # The editor link shows only when uglyboard serve shows the page: its reload script unhides it.
        "TOC": "".join(f'<a href="{esc(href)}">{esc(text)}</a>' for href, text in links)
        + '<a id="edit-link" href="/edit" hidden>Edit the layout</a>',
        "BEFORE": "\n\n".join(before),
        "FIGS": "\n".join(figs),
        "AFTER": "\n\n".join(after),
        "PARTS_TEXT": f"<p>{inline(page.parts_text)}</p>" if page.parts_text else "",
        "BOM": bom,
        "FOOTER": f'<p class="foot">{inline(page.footer)}</p>' if page.footer else "",
    }
    # One pass, so a marker inside a value is left as it is.
    return re.sub(r"\{\{([A-Z_]+)\}\}", lambda m: swaps.get(m.group(1), m.group(0)), out)


def _panel(p: Panel) -> str:
    text = f"\n    <p>{inline(p.text)}</p>" if p.text else ""
    table = ""
    if p.columns:
        head = "".join(f"<th>{esc(c)}</th>" for c in p.columns)
        code = ' class="code"'
        rows = "".join(
            "<tr>"
            + "".join(f"<td{code if j in p.code_columns else ''}>{inline(v)}</td>" for j, v in enumerate(r))
            + "</tr>"
            for r in p.rows
        )
        table = f'\n    <div class="tablewrap"><table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table></div>'
    return f'  <section class="panel" id="{esc(p.id)}">\n    <h3>{esc(p.title)}</h3>{text}{table}\n  </section>'


# ---- markdown -------------------------------------------------------------- #


def md_cell(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", " ")


def schematics_md(page: Page, nl: Netlist, svg_dir: str) -> tuple[str, dict[str, str]]:
    """schematics.md, and {file name: standalone SVG} for each sheet and proposal, for viewing on GitHub."""
    svgs: dict[str, str] = {}
    md = [f"# {page.title}", ""]
    if page.markdown_intro:
        md += [page.markdown_intro, ""]
    if page.changes:
        md += ["## Proposed changes", ""]
        md += [f"- **{w}:** {t}" for w, t in page.changes]
        md.append("")
    for p in (p for p in page.panels if not p.after):
        md += _panel_md(p)
    for i, spec in enumerate(page.sheets):
        props = dict(spec.proposals)
        md += [f"## Sheet {i + 1}: {spec.title}", "", f"*{spec.parts}.* {spec.text}" if spec.parts else spec.text, ""]
        for c, name in variants(spec):
            svgs[f"{name}.svg"] = standalone(draw(spec, c))
            cap = None if not props else ("As built" if not c else "Proposed: " + " + ".join(props[k] for k in c))
            if cap:
                md += [f"**{cap}**", ""]
            md += [f"![{spec.title}{' (' + cap + ')' if cap else ''}]({svg_dir}/{name}.svg)", ""]
    for p in (p for p in page.panels if p.after):
        md += _panel_md(p)
    md += ["## Parts", ""]
    if page.parts_text:
        md += [page.parts_text, ""]
    md += ["| Ref | Value | Count | Used for |", "|---|---|---|---|"]
    md += [
        f"| {md_cell(entry_label(nl, e.refs, e.value))} | {md_cell(e.value)} | {len(e.refs)} | {md_cell(e.notes)} |"
        for e in nl.entries
    ]
    md.append("")
    return "\n".join(md), svgs


def _panel_md(p: Panel) -> list[str]:
    md = [f"## {p.title}", ""]
    if p.text:
        md += [p.text, ""]
    if p.columns:
        md += ["| " + " | ".join(md_cell(c) for c in p.columns) + " |", "|" + "---|" * len(p.columns)]
        md += ["| " + " | ".join(md_cell(v) for v in r) + " |" for r in p.rows]
        md.append("")
    return md


# ---- netlist.md ------------------------------------------------------------ #


def netlist_md(nl: Netlist) -> str:
    """netlist.md: the parts and nets tables, then the netlist's own sections."""
    md = [f"# {nl.title or 'Netlist'}", ""]
    md += ["Generated from `netlist.toml` by uglyboard. Change that file, not this one.", ""]
    if nl.intro:
        md += [nl.intro.strip(), ""]
    if nl.codes:
        md += ["Value codes: " + ", ".join(f"{c} = {v}" for c, v in nl.codes.items()) + ".", ""]

    md += ["## Parts", "", "| Ref | Part | Footprint | Notes |", "|---|---|---|---|"]
    for e in nl.entries:
        label = entry_label(nl, e.refs, e.value)
        if len(e.refs) > 1:
            label = f"{label} ({', '.join(e.refs)})" if nl.code_for(e.value) else ", ".join(e.refs)
        where = e.footprint or ""
        if e.offboard:
            where = f"{where}, off the board" if where else "off the board"
        md.append(f"| {md_cell(label)} | {md_cell(e.value)} | {md_cell(where)} | {md_cell(e.notes)} |")
    md.append("")

    current = any(n.current is not None for n in nl.nets)
    md += ["## Nets", ""]
    md += (
        ["| Net | Connects | Current | Notes |", "|---|---|---|---|"]
        if current
        else ["| Net | Connects | Notes |", "|---|---|---|"]
    )
    for n in nl.nets:
        cells = [f"**{md_cell(n.name)}**", md_cell(", ".join(n.pins))]
        if current:
            cells.append(f"{n.current:g} mA" if n.current is not None else "")
        cells.append(md_cell(n.notes))
        md.append("| " + " | ".join(cells) + " |")
    md.append("")

    for s in nl.sections:
        md += [f"## {s.title}", "", s.text.strip(), ""]
    return "\n".join(md)
