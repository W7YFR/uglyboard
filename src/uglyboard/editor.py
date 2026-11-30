"""The layout editor: a page `uglyboard serve` shows at /edit, which places parts and draws wires in layout.json.

The editor works out no geometry and runs no checks. It saves layout.json through the server, the server rebuilds,
and the editor reads `out/layout-report.json` again: the problems, the connections still to wire, each board's
holes, and each part's pins and body in every pose (see layout.editor_data). The page is made here, in the server's
own process, from the project's settings only. It runs none of the project's code.
"""

from __future__ import annotations

import re
from importlib.resources import files
from pathlib import Path

from uglyboard import render
from uglyboard.board import PRESETS
from uglyboard.layout import FILE
from uglyboard.project import Project
from uglyboard.sym import esc

PATH = "/edit"


def _template(name: str) -> str:
    return files("uglyboard").joinpath(f"templates/{name}").read_text(encoding="utf-8")


def page(root: Path) -> str:
    """The editor for the project at `root`."""
    project = Project.at(root)
    theme, _ = project.theme()  # A bad setting is reported by the build. The editor draws the default.
    out = project.out.relative_to(project.root).as_posix() if project.out.is_relative_to(project.root) else None
    data = {
        "layout": f"/{FILE}",
        "report": f"/{out}/layout-report.json" if out else None,
        "layoutPage": f"/{out}/layout.html" if out else None,
        "schematics": f"/{out}/schematics.html" if out and (project.root / "schematic.py").exists() else None,
        "presets": {
            k: {"width": v["width"], "height": v["height"], "cols": v["cols"], "rows": v["rows"]}
            for k, v in PRESETS.items()
        },
    }
    html = _template("editor.html")
    swaps = {
        "<!--THEME-->": f"<style>\n{render.theme_css(theme, '.wrap .lay')}{render.RULES}</style>",
        "<!--PAGE-VARS-->": f":root {{ {render._vars(render.PAGE_LIGHT)} }}\n"
        f"@media (prefers-color-scheme: dark) {{ :root {{ {render._vars(render.PAGE_DARK)} }} }}",
        "<!--OPTIONS-->": render.picker_options(theme),
        "<!--THEME-DATA-->": render.theme_data(theme, data["layoutPage"]),
        "<!--EDITOR-DATA-->": render.script_json(data),
        "<!--TITLE-->": esc(f"Layout editor · {project.root.name}"),
        "<!--PICKER-->": _template("layout.js"),
        "<!--EDITOR-->": _template("editor.js"),
    }
    # One pass, so a marker inside a value is left as it is.
    return re.sub(r"<!--[A-Z-]+-->", lambda m: swaps.get(m.group(0), m.group(0)), html)
