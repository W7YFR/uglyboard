import json
import re
import shutil

import pytest
from conftest import EXAMPLE

from uglyboard import cli, render, themes
from uglyboard.layout import Report, parse
from uglyboard.project import Project, build


def contrast_ratio(a: str, b: str) -> float:
    """The WCAG 2 contrast ratio of two #rrggbb colors, worked out here apart from the tool's own."""

    def luminance(hex_color: str) -> float:
        r, g, b = (int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5))
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("name", list(themes.THEMES))
@pytest.mark.parametrize("mode", ["light", "dark"])
def test_every_built_in_theme_meets_its_contrast_ratios(name, mode):
    """Text needs 4.5:1 against what it sits on. A line needs 3:1: its color or its outline against what is under
    it, and its color against its own outline."""
    t = themes.theme(name)
    c = {**getattr(t, mode), **themes.PAGE[mode]}
    for through, under in themes.THROUGH.items():
        c[through] = themes.blend(c["body"], c[under], t.opacity)
    low = []
    for fg, under, kind, outline in themes.PAIRS:
        need = 4.5 if kind == "text" else 3
        best = max(contrast_ratio(c[fg], c[under]), contrast_ratio(c[outline], c[under]) if outline else 0)
        if best < need:
            low.append(f"{fg} on {under}: {best:.2f}")
        if outline and contrast_ratio(c[fg], c[outline]) < need:
            low.append(f"{fg} on its outline {outline}: {contrast_ratio(c[fg], c[outline]):.2f}")
    assert low == []
    assert t.low() == []


def test_every_theme_names_every_color():
    for name, t in themes.THEMES.items():
        for mode in ("light", "dark"):
            assert set(t.get(mode, t["light"])) == set(themes.NAMES), (name, mode)


def test_only_flat_changes_in_dark_mode():
    assert themes.theme("green-silver").light == themes.theme("green-silver").dark
    assert themes.theme("green-gold").light == themes.theme("green-gold").dark
    assert themes.theme("cream-copper").light == themes.theme("cream-copper").dark
    assert themes.theme("flat").dark["board"] == "#161b22"


def test_changes_go_on_top_of_the_theme_in_both_modes():
    t, problems = themes.read({"theme": "flat", "colors": {"board": "#123456", "rat": "#ABCDEF"}})
    assert problems == []
    assert t.light["board"] == t.dark["board"] == "#123456"
    assert t.light["rat"] == t.dark["rat"] == "#abcdef"
    assert t.light["pad"] == "#ffffff" and t.dark["pad"] == "#161b22"
    assert themes.read({})[0].name == "green-silver"


def test_bad_settings_are_problems():
    t, problems = themes.read({"theme": "purple", "colors": {"bord": "#123456", "pad": "red", "hole": "#12345"}})
    assert t.name == "green-silver"
    assert problems[0] == "theme: purple is not a theme. The themes are green-silver, green-gold, cream-copper, flat."
    assert problems[1].startswith("colors: bord is not a color name. The names are board, board_edge, pad,")
    assert problems[2:] == [
        'colors: pad must be a color as "#rrggbb", such as "#1d6b35".',
        'colors: hole must be a color as "#rrggbb", such as "#1d6b35".',
    ]
    assert themes.read({"colors": "#123456"})[1][0].startswith("colors: colors must be a table")


def test_low_contrast_is_said_in_words_with_the_mode():
    t = themes.theme("flat", {"label": "#ffffff"})  # white names on a white board, in light mode only
    assert t.low() == ["In light mode: Hole names on the edge on the board: 1.0:1. It needs 4.5:1."]
    t = themes.theme("green-silver", {"rat": "#1d6b35", "rat_outline": "#1d6b35"})
    assert "Connection still to wire on the board: 1.0:1. It needs 3:1." in t.low()


# ---- the drawing and the page -------------------------------------------------- #

LAYOUT = {
    "version": 1,
    "boards": [
        {
            "id": "A",
            "cols": 6,
            "rows": 4,
            "pitch": 2.54,
            "width": 20,
            "height": 14,
            "thickness": 1.6,
            "hole": 1.0,
            "pad": 1.8,
            "copper": "both",
            "mounting_holes": [],
        }
    ],  # fmt: skip
    "parts": {},
}


def drawing(theme=None):
    from uglyboard.netlist import parse as parse_netlist

    nl, _ = parse_netlist({"parts": [], "nets": []}, "netlist.toml")
    lay, _ = parse(LAYOUT, nl, None)
    return render.svg(lay, Report(), "top", theme)


def test_the_svg_carries_the_theme_as_custom_properties():
    gold = drawing(themes.theme("green-gold"))
    assert "--board:#14512a" in gold and "--pad:#d9b45a" in gold and "--body-opacity:0.5" in gold
    assert ".pcb{fill:var(--board);stroke:var(--board-edge)" in gold
    # Every color in the rules is a property. Only the theme's own lines name colors.
    rules = gold.split("</style>")[0].split("}\n", 2)[-1]
    assert not re.search(r"#[0-9a-f]{6}", rules.split("@media")[-1].split("}}", 1)[-1])
    # A physical board keeps its colors in dark mode. Only the page around it changes.
    dark = gold.split("@media (prefers-color-scheme: dark){.lay{", 1)[1].split("}", 1)[0]
    assert dark == "--page:#0d1117;--page-text:#dbe1e8;--body-opacity:0.5"
    flat = drawing(themes.theme("flat"))
    assert "--board:#161b22" in flat.split("@media", 1)[1]
    assert "--board:#1d6b35" in drawing()  # the default, green-silver


def page(theme=None):
    from uglyboard.netlist import parse as parse_netlist

    nl, _ = parse_netlist({"parts": [], "nets": []}, "netlist.toml")
    lay, _ = parse(LAYOUT, nl, None)
    return render.page(lay, Report(), "Test · layout", False, theme)


def test_the_page_carries_the_picker_and_the_custom_panel():
    html = page()
    assert '<label for="theme">Board colors</label>' in html
    options = re.findall(r'<option value="([^"]+)">([^<]+)</option>', html)
    assert options == [("green-silver", "Green &amp; silver"), ("green-gold", "Green &amp; gold"),
                       ("cream-copper", "Cream &amp; copper"), ("flat", "Flat"), ("custom", "Custom")]  # fmt: skip
    for name, label in themes.NAMES.items():
        assert f'<input type="color" id="c-{name}" data-name="{name}"' in html
        assert f'<label for="c-{name}">{label.replace("&", "&amp;")}</label>' in html
    for group in themes.GROUPS:
        assert f"<legend>{group}</legend>" in html
    assert '<button type="button" id="copy">Copy settings</button>' in html and ">Reset</button>" in html
    data = json.loads(html.split('<script type="application/json" id="theme-data">')[1].split("</script>")[0])
    assert data["start"] == "green-silver" and set(data["themes"]) == set(themes.THEMES)
    assert "localStorage" in html and "try {" in html
    assert 'id="contrast"' not in html  # the built-in theme reads well


def test_the_page_starts_on_the_projects_own_colors():
    html = page(themes.theme("green-gold", {"rat": "#ff8800"}))
    options = re.findall(r'<option value="([^"]+)">', html)
    assert options == ["project", "green-silver", "green-gold", "cream-copper", "flat", "custom"]
    assert '<option value="project">This project\'s colors</option>' in html
    data = json.loads(html.split('id="theme-data">')[1].split("</script>")[0])
    assert data["start"] == "project" and data["project"]["light"]["rat"] == "#ff8800"
    assert data["project"]["base"] == "green-gold"


def test_the_page_names_colors_that_are_hard_to_read():
    html = page(themes.theme("green-silver", {"label": "#1d6b35"}))
    assert "The project's colors are hard to read in 1 place</h2>" in html
    assert "Hole names on the edge on the board: 1.0:1. It needs 4.5:1." in html


# ---- the project ---------------------------------------------------------------- #


@pytest.fixture
def themed(tmp_path, library, monkeypatch):
    """The example with a layout, and [tool.uglyboard] settings added to its pyproject.toml."""
    from conftest import EXAMPLE_PADS, fill_cache

    fill_cache(tmp_path / "cache", EXAMPLE_PADS)
    monkeypatch.setenv("UGLYBOARD_CACHE", str(tmp_path / "cache"))
    root = tmp_path / "vail-xiao"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("out", "__pycache__"))
    (root / "layout.json").write_text(json.dumps({"version": 1, "boards": [{"id": "A", "preset": "proto-70x30"}],
                                                  "parts": {"R1a": {"board": "A", "at": [5, 5]}}}))  # fmt: skip

    def settings(text):
        pyproject = root / "pyproject.toml"
        pyproject.write_text(pyproject.read_text().replace('out = "out"\n', f'out = "out"\n{text}\n'))
        return root

    return settings


def test_build_writes_the_projects_theme(themed, library):
    root = themed('theme = "green-gold"\n\n[tool.uglyboard.colors]\nrat = "#ff8800"')
    project = Project.at(root)
    _, problems = build(project, library)
    assert problems == []
    top = (project.out / "layout-top.svg").read_text()
    assert "--board:#14512a" in top and "--rat:#ff8800" in top
    assert "--rat:#ff8800" in (project.out / "layout.html").read_text()


def test_bad_settings_stop_build_and_fail_check(themed, capsys):
    root = str(themed('theme = "purple"'))
    assert cli.main(["build", root]) == 1
    assert "pyproject.toml: tool.uglyboard: theme: purple is not a theme." in capsys.readouterr().out
    assert cli.main(["check", "--offline", root]) == 1
    assert "purple is not a theme" in capsys.readouterr().out


def test_build_warns_about_colors_that_are_hard_to_read(themed, capsys):
    root = str(themed('[tool.uglyboard.colors]\nlabel = "#1d6b35"'))
    assert cli.main(["build", root]) == 0
    out = capsys.readouterr().out
    assert "The board colors from pyproject.toml are hard to read in 1 place:" in out
    assert "  Hole names on the edge on the board: 1.0:1. It needs 4.5:1." in out
