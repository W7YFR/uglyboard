import json
import re
import shutil

import pytest
from conftest import EXAMPLE, EXAMPLE_PADS, fill_cache
from test_serve import request

from uglyboard import editor, layout
from uglyboard.check import Pins
from uglyboard.project import Project, build
from uglyboard.serve import RELOAD_JS, SCRIPT_TAG, Server

PLACED = {
    "R1a": {"board": "A", "at": [5, 5]},
    "R1b": {"board": "A", "at": [5, 7], "rotate": 90},
    "R1c": {"board": "A", "at": [15, 2], "side": "bottom", "rotate": 270},
    "T1": {"board": "A", "at": [10, 6], "side": "bottom"},
    "TP1": {"board": "A", "at": [20, 9]},
}


@pytest.fixture
def project(tmp_path, monkeypatch):
    fill_cache(tmp_path / "cache", EXAMPLE_PADS)
    monkeypatch.setenv("UGLYBOARD_CACHE", str(tmp_path / "cache"))
    root = tmp_path / "vail-xiao"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("out", "__pycache__"))
    return root.resolve()


def built(root, parts=PLACED, boards=({"id": "A", "preset": "proto-70x30"},)):
    (root / "layout.json").write_text(json.dumps({"version": 1, "boards": list(boards), "parts": parts}))
    project = Project.at(root)
    _, problems = build(project)
    assert problems == []
    return json.loads((project.out / "layout-report.json").read_text())


# ---- the report the editor reads ------------------------------------------------ #


def test_the_report_has_every_part_of_the_netlist_in_every_pose(project):
    report = built(project)
    catalog = report["catalog"]["A"]
    assert set(catalog) == set(Project.at(project).netlist()[0].parts)
    r1a = catalog["R1a"]
    assert r1a["value"] == "10k" and r1a["offboard"] is False
    assert set(r1a["poses"]) == {f"{s} {r}" for s in ("top", "bottom") for r in (0, 90, 180, 270)}
    assert r1a["poses"]["top 0"]["pins"] == [["1", 0, 0], ["2", 1, 0]]  # the stand-in footprint's pads
    assert r1a["poses"]["bottom 0"]["pins"] == [["1", 0, 0], ["2", -1, 0]]  # flipped over, left to right
    assert r1a["poses"]["top 90"]["pins"] == [["1", 0, 0], ["2", 0, 1]]  # a quarter turn clockwise
    assert r1a["nets"] == {"1": "BUZ_DRIVE", "2": "GND"}


def catalog_of(library):
    """The editor's catalog for board A of the layout tests, with footprints that have their real pad positions."""
    from test_layout import NETLIST, run

    from uglyboard.netlist import parse as parse_netlist

    nl, _ = parse_netlist(NETLIST, "netlist.toml")
    lay, _, _ = run(parts={}, library=library)
    return layout.editor_data(lay, nl, Pins(nl, library))["catalog"]["A"]


@pytest.mark.parametrize(
    ("ref", "pose", "pins"),
    [
        ("R1", "top 90", [["1", 0, 0], ["2", 0, 4]]),  # a resistor 4 holes long, a quarter turn clockwise
        ("Q1", "bottom 0", [["1", 0, 0], ["2", -1, 0], ["3", -2, 0]]),  # a TO-92 flipped over: its pins run left
        ("SW1", "top 180", [["1", 0, 0], ["1", -3, 0], ["2", 0, -2], ["2", -3, -2]]),  # a tactile switch turned over
    ],
)
def test_a_pose_puts_each_pin_in_a_known_hole(layout_library, ref, pose, pins):
    catalog = catalog_of(layout_library)
    assert catalog[ref]["poses"][pose]["pins"] == pins


def test_a_pose_has_the_body_around_its_pads(layout_library):
    """A resistor's body box, from its pin 1, in mm: the footprint's body, grown to cover both pads (0.9 mm around
    each, on this board), then a quarter turn clockwise."""
    r1 = catalog_of(layout_library)["R1"]
    assert r1["poses"]["top 0"]["body"] == [-0.9, -1.25, 11.06, 1.25]
    assert r1["poses"]["top 90"]["body"] == [-1.25, -0.9, 1.25, 11.06]


def test_a_part_with_no_footprint_says_why_it_cannot_sit_on_the_board(project):
    tp1 = built(project)["catalog"]["A"]["TP1"]
    assert tp1["offboard"] is True and "poses" not in tp1
    assert (
        tp1["problem"]
        == "TP1 has no footprint, so it cannot sit on a board. Give it a footprint, or make it off-board."
    )
    assert tp1["offboard_poses"]["top 0"]["pins"] == [["pad", 0, 0]]


def test_the_report_names_each_boards_holes(project):
    boards = built(project, boards=({"id": "A", "preset": "proto-70x30"}, {"id": "B", "preset": "proto-60x40"}))[
        "boards"
    ]
    assert list(boards) == ["A", "B"]
    a = boards["A"]
    assert (a["cols"], a["rows"], a["pitch"]) == (24, 10, 2.54)
    assert a["names"][2][11] == "C12" and a["col_labels"][0] == "1" and a["row_labels"][0] == "A"
    assert len(a["mounting_holes"]) == 4 and boards["B"]["cols"] == 20


# ---- the editor page ------------------------------------------------------------ #


def test_the_editor_page(project):
    html = editor.page(project)
    assert not re.search(r"<!--[A-Z-]+-->", html)  # every marker is filled
    data = json.loads(html.split('<script type="application/json" id="editor-data">')[1].split("</script>")[0])
    assert data["layout"] == "/layout.json" and data["report"] == "/out/layout-report.json"
    assert data["schematics"] == "/out/schematics.html" and "proto-70x30" in data["presets"]
    theme = json.loads(html.split('<script type="application/json" id="theme-data">')[1].split("</script>")[0])
    assert theme["storeAs"] == "/out/layout.html"  # the same remembered theme as the layout page
    assert '<label for="theme">Board colors</label>' in html and "--board:" in html and ".pcb{fill:var(--board)" in html
    assert SCRIPT_TAG not in html  # the editor follows the builds itself


def test_the_editor_has_a_labeled_button_for_each_tool_and_for_undo(project):
    html = editor.page(project)
    for name, key in (("Select", "V"), ("Wire", "W"), ("Solder", "S")):
        assert re.search(rf'aria-keyshortcuts="{key}">{name} <kbd>{key}</kbd></button>', html), name
    assert '<button type="button" data-kind="bare" aria-pressed="true">Bare</button>' in html
    assert '<button type="button" data-kind="insulated" aria-pressed="false">Insulated</button>' in html
    assert '<button type="button" id="undo"' in html and '<button type="button" id="redo"' in html
    toolbar = html.split('role="toolbar" aria-label="Tools"')[1].split("</div>\n  <p")[0]
    canvas = html.split('<div class="viewbar" id="viewbar" role="toolbar" aria-label="View">')[1].split("</div>")[0]
    # The view controls float on the canvas, not in the toolbar.
    assert '<button type="button" id="view" aria-keyshortcuts="T"></button>' in canvas  # its word set by the script
    for name, key in (("turn-left", "Turn the view left (Q)"), ("turn-right", "Turn the view right (E)")):
        assert f'id="{name}" aria-keyshortcuts="{key[-2]}" aria-label="{key}" title="{key}"' in canvas
    for name, label in (("zoom-out", "Zoom out"), ("zoom-in", "Zoom in"), ("fit", "Fit the boards in view")):
        assert f'id="{name}" aria-label="{label}' in canvas
    assert 'data-tool="select"' in toolbar and 'id="undo"' in toolbar and 'id="lines"' in toolbar
    for name in ("view", "turn-left", "turn-right", "zoom-out", "zoom-in", "fit"):
        assert f'id="{name}"' not in toolbar


def test_an_out_folder_outside_the_project_leaves_the_editor_without_a_report(project, tmp_path):
    pyproject = project / "pyproject.toml"
    pyproject.write_text(pyproject.read_text().replace('out = "out"', f'out = "{(tmp_path / "elsewhere").as_posix()}"'))
    data = json.loads(editor.page(project).split('id="editor-data">')[1].split("</script>")[0])
    assert data["report"] is None and data["layoutPage"] is None


# ---- the server ----------------------------------------------------------------- #


@pytest.fixture
def server(project):
    s = Server(project, project / "out", port=0, log=lambda line: None, poll=0.05)
    s.start()
    yield s
    s.close()


def test_the_server_shows_the_editor(server):
    status, kind, body = request(server, "GET", "/edit")
    assert status == 200 and kind.startswith("text/html")
    assert "Layout editor" in body and SCRIPT_TAG not in body


def test_served_pages_link_to_the_editor(server, project):
    built(project)
    for page in ("layout.html", "schematics.html"):
        text = (project / "out" / page).read_text()
        assert '<a id="edit-link" href="/edit" hidden>Edit the layout</a>' in text, page
    assert 'getElementById("edit-link")' in RELOAD_JS and "edit.hidden = false" in RELOAD_JS
    assert f'<a href="{editor.PATH}">Edit the layout</a>' in request(server, "GET", "/")[2]  # the page list


def test_the_server_writes_layout_json_only_while_it_has_the_tag_the_page_read(server, project):
    """The editor's round trip: read the tag, write with If-Match, and get a 412 once the file changed."""
    own = {"Origin": f"http://127.0.0.1:{server.port}"}
    status, missing, _ = tagged(server, "GET", "/layout.json")
    assert (status, missing) == (404, '"missing"')
    first = json.dumps({"version": 1, "boards": [{"id": "A", "preset": "proto-70x30"}], "parts": {}})
    status, tag, _ = tagged(server, "PUT", "/layout.json", first, {**own, "If-Match": missing})
    assert status == 204 and (project / layout.FILE).read_text() == first
    assert tagged(server, "GET", "/layout.json")[1] == tag
    (project / layout.FILE).write_text(first.replace("70x30", "60x40"))  # an edit outside the editor
    status, _, body = tagged(server, "PUT", "/layout.json", first, {**own, "If-Match": tag})
    assert status == 412 and "changed on disk" in body
    assert "60x40" in (project / layout.FILE).read_text()


def test_a_tag_for_a_missing_file_does_not_match_a_file(server, project):
    (project / layout.FILE).write_text("{}")
    own = {"Origin": f"http://127.0.0.1:{server.port}", "If-Match": '"missing"'}
    assert tagged(server, "PUT", "/layout.json", "{}", own)[0] == 412


def test_a_write_without_if_match_is_made_as_before(server, project):
    (project / layout.FILE).write_text("{}")
    own = {"Origin": f"http://127.0.0.1:{server.port}"}
    assert tagged(server, "PUT", "/layout.json", '{"version": 1}', own)[0] == 204
    assert tagged(server, "PUT", "/build.json", "{}", own)[0] == 204


def test_every_file_read_carries_its_tag(server, project):
    status, tag, _ = tagged(server, "GET", "/netlist.toml")
    assert status == 200 and re.fullmatch(r'"[0-9a-f]{32}"', tag)


def tagged(server, method, path, body=None, headers=None):
    """A request, and the ETag of the answer: (status, ETag, body)."""
    import http.client

    conn = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
    h = {"Host": f"127.0.0.1:{server.port}", **(headers or {})}
    if body is not None:
        h["Content-Type"] = "application/json"
    conn.request(method, path, body=body, headers=h)
    r = conn.getresponse()
    out = (r.status, r.getheader("ETag"), r.read().decode())
    conn.close()
    return out


def test_json_in_a_page_holds_no_less_than_sign():
    from uglyboard.render import script_json

    text = script_json({"out": "</script><!--EDITOR--><b>"})
    assert "<" not in text and json.loads(text)["out"] == "</script><!--EDITOR--><b>"


def test_a_marker_in_a_value_is_left_as_it_is(project, tmp_path):
    odd = tmp_path / "<!--EDITOR-->"
    shutil.copytree(project, odd)
    html = editor.page(odd)
    assert html.count("// The layout editor.") == 1  # the script is put in once, not again in the title
    assert "<title>Layout editor · &lt;!--EDITOR--&gt;</title>" in html


def test_the_editor_says_what_is_wrong_with_a_bad_out_setting(server, project):
    (project / "pyproject.toml").write_text("[tool.uglyboard]\nout = 3\n")
    status, _, body = request(server, "GET", "/edit")
    assert status == 500 and 'out must be a folder name in quotes, as out = "out".' in body


def test_the_catalog_gives_each_pose_its_outline_and_an_axial_part_its_size(layout_library):
    catalog = catalog_of(layout_library)
    r1 = catalog["R1"]
    assert r1["footprint"] == "axial-0.4in"
    assert r1["axial"] == {"length": 6.3, "diameter": 2.5, "flat": 4, "span": 9.3, "pins": ["1", "2"]}
    assert r1["poses"]["top 0"]["shape"] == {"points": [[1.93, -1.25], [8.23, -1.25], [8.23, 1.25], [1.93, 1.25]]}
    assert "axial" not in catalog["Q1"] and catalog["Q1"]["poses"]["top 0"]["marks"] == []


def test_the_report_groups_the_parts_by_the_sheets_that_draw_them(project):
    sheets = built(project)["sheets"]
    assert [s["title"] for s in sheets] == [
        "XIAO hookup",
        "Key jack and touch pads",
        "Sidetone and headphones",
        "Radio output",
        "Button ladder",
    ]
    assert sheets[0]["refs"] == ["U1"]  # the other parts on the hookup sheet are ports, not symbols
    assert sheets[1]["refs"] == ["J1", "TP1", "TP2"]
    assert "BZ1" in sheets[2]["refs"]  # a symbol the project draws itself, with anchors


def test_a_project_with_no_schematic_has_no_sheets(project):
    (project / "schematic.py").unlink()
    assert built(project)["sheets"] == []


def test_a_sheet_lists_only_the_parts_it_draws():
    from uglyboard.sym import Sheet

    s = Sheet()
    s.res((0, 0), (0, 40), ref="R1")
    s.port(0, 60, "D0", pin="U1.D0")  # U1's pin, but U1 is drawn on another sheet
    s.anchor((20, 0), pin="BZ1.+")
    assert s.refs == ["R1", "BZ1"]
