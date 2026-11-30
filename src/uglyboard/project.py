"""A project folder, and the `build` and `check` commands that run on it.

A project holds `netlist.toml`, an optional `schematic.py`, and an optional `pyproject.toml`. Generated files go
to `out/`, or to the folder `[tool.uglyboard] out` names in `pyproject.toml`. `[tool.uglyboard]` also picks the
board's colors: `theme`, and `[tool.uglyboard.colors]` for single colors.
"""

from __future__ import annotations

import importlib.util
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from uglyboard import check as checks
from uglyboard import layout, render, themes
from uglyboard.footprints import Library
from uglyboard.netlist import Netlist, Problem, load
from uglyboard.schematic import Page, draw, netlist_md, page_html, schematics_md, sheet_parts

NETLIST = "netlist.toml"
SCHEMATIC = "schematic.py"
SVG_DIR = "schematics"


class ProjectError(ValueError):
    """A project setting the tool cannot use. The message says what to change."""


@dataclass
class Project:
    root: Path
    out: Path
    config: dict = field(default_factory=dict)  # [tool.uglyboard] in pyproject.toml

    @classmethod
    def at(cls, folder: str | Path) -> Project:
        root = Path(folder).resolve()
        config: dict = {}
        pyproject = root / "pyproject.toml"
        if pyproject.exists():
            try:
                config = tomllib.loads(pyproject.read_text(encoding="utf-8")).get("tool", {}).get("uglyboard", {})
            except tomllib.TOMLDecodeError:
                pass
        if not isinstance(config, dict):
            config = {}
        out = config.get("out", "out")
        if not isinstance(out, str) or not out:
            raise ProjectError(
                'In pyproject.toml, [tool.uglyboard] out must be a folder name in quotes, as out = "out".'
            )
        return cls(root, (root / out).resolve(), config)

    def theme(self) -> tuple[themes.Theme, list[Problem]]:
        """The board's colors from pyproject.toml, and a problem for each bad setting."""
        theme, messages = themes.read(self.config)
        return theme, [Problem("pyproject.toml", "tool.uglyboard", m) for m in messages]

    def netlist(self) -> tuple[Netlist | None, list[Problem]]:
        return load(self.root / NETLIST, NETLIST)

    def page(self) -> tuple[Page | None, list[Problem]]:
        """The project's Page from schematic.py, or None when the project has no schematic.py."""
        path = self.root / SCHEMATIC
        if not path.exists():
            return None, []
        name = f"_uglyboard_schematic_{abs(hash(str(path)))}"
        spec = importlib.util.spec_from_file_location(name, path)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        # No __pycache__ folder in the user's project.
        cache, sys.dont_write_bytecode = sys.dont_write_bytecode, True
        try:
            spec.loader.exec_module(module)
        except Exception as e:  # The project's own code: report it, do not crash.
            return None, [Problem(SCHEMATIC, "", f"schematic.py stopped with an error: {type(e).__name__}: {e}")]
        finally:
            sys.modules.pop(name, None)
            sys.dont_write_bytecode = cache
        page = getattr(module, "PAGE", None)
        if not isinstance(page, Page):
            return None, [Problem(SCHEMATIC, "", "schematic.py has no PAGE. End it with PAGE = Page(...).")]
        return page, []

    def layout(self, nl: Netlist, pins: checks.Pins) -> tuple[layout.Layout | None, layout.Report]:
        """The placed layout and its report. None in place of the layout when layout.json cannot be read."""
        lay, problems = layout.load(self.root / layout.FILE, nl, pins)
        if lay is None:
            return None, layout.Report(problems=problems)
        report = layout.check_layout(lay, nl)
        report.problems[:0] = problems
        return lay, report


LAYOUT_FILES = ("layout.html", "layout-top.svg", "layout-bottom.svg", "layout-report.json")


def build(project: Project, library: Library | None = None) -> tuple[list[Path], list[Problem]]:
    """Write netlist.md, and with a schematic.py, schematics.html, schematics.md and one SVG per sheet. With a
    layout.json, also the top and bottom views of the boards and out/layout-report.json.

    The layout's own problems, such as a connection not made yet, do not stop the build. They go in the report."""
    nl, problems = project.netlist()
    if nl is None or problems:
        return [], problems
    page, problems = project.page()
    theme, theme_problems = project.theme()
    problems += theme_problems
    if problems:
        return [], problems

    files: dict[Path, str] = {project.out / "netlist.md": netlist_md(nl)}
    svg_dir = project.out / SVG_DIR
    sheets: list[dict] = []
    if page is not None:
        try:
            md, svgs = schematics_md(page, nl, SVG_DIR)
            sheets = sheet_parts(page)
            files[project.out / "schematics.md"] = md
            files[project.out / "schematics.html"] = page_html(page, nl, (project.root / layout.FILE).exists())
        except Exception as e:  # A sheet's draw function is the project's code.
            return [], [Problem(SCHEMATIC, "", f"A sheet stopped with an error: {type(e).__name__}: {e}")]
        for name, svg in svgs.items():
            files[svg_dir / name] = svg

    if (project.root / layout.FILE).exists():
        pins = checks.Pins(nl, library or Library())
        lay, report = project.layout(nl, pins)
        if lay is None:
            return [], report.problems
        files[project.out / "layout-top.svg"] = render.svg(lay, report, "top", theme)
        files[project.out / "layout-bottom.svg"] = render.svg(lay, report, "bottom", theme)
        # The editor groups its parts list by these sheets. With no sheets, the list has one order only.
        editor = {**layout.editor_data(lay, nl, pins), "sheets": sheets}
        files[project.out / "layout-report.json"] = report.as_json(lay, editor)
        title = f"{nl.title} · layout" if nl.title else "Layout"
        files[project.out / "layout.html"] = render.page(lay, report, title, page is not None, theme)

    project.out.mkdir(parents=True, exist_ok=True)
    for name in LAYOUT_FILES:
        old = project.out / name
        if old.exists() and old not in files:
            old.unlink()  # The layout is gone, so its views go too.
    if svg_dir.is_dir():
        for old in svg_dir.glob("*.svg"):
            if old not in files:
                old.unlink()  # A sheet that is gone takes its SVG with it.
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
    return sorted(files), []


def check(project: Project, library: Library | None = None) -> list[Problem]:
    """Every problem in the netlist, then every place the as-built drawing disagrees with it, then every problem in
    the layout. Work still to do in the layout is not a problem: see check_all."""
    return check_all(project, library)[0]


def check_all(project: Project, library: Library | None = None) -> tuple[list[Problem], layout.Report | None]:
    """The problems, and the layout's report of work still to do (None with no layout.json)."""
    nl, problems = project.netlist()
    if nl is None:
        return problems, None
    pins = checks.Pins(nl, library or Library())
    problems += checks.check_netlist(nl, pins)
    page, page_problems = project.page()
    problems += page_problems
    problems += project.theme()[1]
    if page is not None:
        sheets = []
        for spec in page.sheets:
            try:
                sheets.append((spec.id, draw(spec)))
            except Exception as e:
                problems.append(
                    Problem(SCHEMATIC, f"sheet {spec.id}", f"The sheet stopped with an error: {type(e).__name__}: {e}")
                )
        problems += checks.check_drawing(nl, pins, sheets, SCHEMATIC)
    report = None
    if (project.root / layout.FILE).exists():
        _, report = project.layout(nl, pins)
        problems += report.problems
    return problems, report
