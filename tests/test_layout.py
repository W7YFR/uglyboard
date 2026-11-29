import json
import shutil

import pytest
from conftest import EXAMPLE

from uglyboard import layout, render
from uglyboard.board import PRESETS, letters, make_board
from uglyboard.check import Pins
from uglyboard.netlist import parse as parse_netlist
from uglyboard.project import Project, build, check

NETLIST = {
    "parts": [
        {"refs": ["R1", "R2"], "value": "10k", "footprint": "axial-0.4in"},
        {"ref": "Q1", "value": "PN2222A", "footprint": "to92", "pins": {"E": "1", "B": "2", "C": "3"}},
        {"ref": "SW1", "value": "button", "footprint": "tactile-6mm"},
        {"ref": "J1", "value": "jack", "pins": ["a", "b"], "offboard": True},
    ],
    "nets": [
        {"name": "N1", "pins": ["R1.1", "Q1.B", "J1.a"]},
        {"name": "N2", "pins": ["R1.2", "SW1.1"]},
        {"name": "GND", "pins": ["Q1.E", "SW1.2", "J1.b"]},
    ],
}

PERF = {"id": "A", "cols": 12, "rows": 8, "pitch": 2.54, "width": 40, "height": 30, "thickness": 1.6, "hole": 1.0,
        "pad": 1.8, "copper": "bottom", "mounting_holes": []}  # fmt: skip

PLACED = {
    "R1": {"board": "A", "at": [2, 2]},  # pins at C3 and C7
    "R2": {"board": "A", "at": [2, 0], "note": "spare"},
    "Q1": {"board": "A", "at": [2, 5]},  # E, B, C at F3, F4, F5
    "SW1": {"board": "A", "at": [7, 4]},  # pin 1 at E8 and E11, pin 2 at G8 and G11
    "J1": {"board": "A", "offboard": True, "at": [0, 7]},  # a, b at H1, H2
}


def run(parts=None, traces=(), blobs=(), boards=None, library=None):
    nl, problems = parse_netlist(NETLIST, "netlist.toml")
    assert problems == []
    pins = Pins(nl, library)
    data = {
        "version": 1,
        "boards": boards or [PERF],
        "parts": PLACED if parts is None else parts,
        "traces": list(traces),
        "blobs": list(blobs),
    }
    lay, problems = layout.parse(data, nl, pins)
    report = layout.check_layout(lay, nl)
    return lay, problems, report


def messages(problems):
    return [str(p) for p in problems]


# ---- boards ------------------------------------------------------------------ #


@pytest.mark.parametrize(("name", "size"), [("proto-60x40", (20, 14)), ("proto-90x70", (31, 26))])
def test_presets_center_their_grid(name, size):
    board, problems = make_board({"id": "A", "preset": name}, "boards[1]")
    assert problems == []
    assert (board.cols, board.rows) == size
    x0, y0 = board.first_hole
    x1, y1 = board.xy((board.cols - 1, board.rows - 1))
    assert x0 == pytest.approx(board.width - x1) and y0 == pytest.approx(board.height - y1)
    assert board.copper == "both" and board.pad == 2.0
    assert board.mounting_holes[0] == (2.0, 2.0, 2.5) and board.mounting_holes[-1] == (
        board.width - 2,
        board.height - 2,
        2.5,
    )


def test_every_preset_is_one_line_of_data():
    for spec in PRESETS.values():
        assert "first_hole" not in spec  # computed, so a new preset needs only its size and grid


def test_a_preset_key_can_be_changed_per_board():
    board, _ = make_board({"id": "B", "preset": "proto-60x40", "first_hole": [5, 3.5], "copper": "bottom"}, "x")
    assert board.first_hole == (5, 3.5) and board.copper == "bottom"


def test_hole_names():
    board, _ = make_board({"id": "A", "preset": "proto-60x40"}, "x")
    assert [board.hole_name(h) for h in [(0, 0), (11, 2), (19, 13)]] == ["A1", "C12", "N20"]
    flipped, _ = make_board(
        {"id": "A", "preset": "proto-60x40", "labels": {"rows": "numbers", "cols": "letters", "first": "bottom-right"}},
        "x",
    )
    assert [flipped.hole_name(h) for h in [(0, 0), (19, 13)]] == ["T14", "A1"]
    assert [letters(i) for i in (0, 25, 26, 27)] == ["A", "Z", "AA", "AB"]


@pytest.mark.parametrize(
    ("spec", "text"),
    [
        ({"id": "A", "preset": "nope"}, "nope is not a board preset"),
        ({"preset": "proto-60x40"}, "the board has no id"),
        ({"id": "A", "cols": 3}, "the board needs"),
        ({"id": "A", "preset": "proto-60x40", "copper": "top"}, 'copper must be "both"'),
        ({"id": "A", "preset": "proto-60x40", "labels": {"first": "middle"}}, "labels first must be"),
        ({"id": "A", "preset": "proto-60x40", "colour": "red"}, "colour is not a board key"),
    ],
)
def test_board_problems(spec, text):
    _, problems = make_board(spec, "boards[1]")
    assert any(text in p for p in problems), problems


# ---- placing parts ----------------------------------------------------------- #


def test_parts_land_on_their_holes(layout_library):
    lay, problems, _ = run(library=layout_library)
    assert problems == []
    pins = {(q.ref, q.pin): lay.name(q.node) for p in lay.parts.values() for q in p.pins}
    assert pins[("R1", "1")] == "C3" and pins[("R1", "2")] == "C7"
    assert [pins[("Q1", n)] for n in "123"] == ["F3", "F4", "F5"]  # legs spread from 1.27 mm to 3 holes
    sw = sorted(lay.name(q.node) for q in lay.parts["SW1"].pins)
    assert sw == ["E11", "E8", "G11", "G8"]
    assert [lay.name(q.node) for q in lay.parts["J1"].pins] == ["H1", "H2"]
    assert lay.label(lay.parts["J1"].pins[0].node) == "hole H1"


def test_rotate_and_flip(layout_library):
    parts = {"R1": {"board": "A", "at": [5, 2], "rotate": 90}, "R2": {"board": "A", "at": [5, 7], "side": "bottom"}}
    lay, problems, _ = run(parts=parts, library=layout_library)
    assert problems == []
    r1 = {q.pin: q.node[1:] for q in lay.parts["R1"].pins}
    r2 = {q.pin: q.node[1:] for q in lay.parts["R2"].pins}
    assert r1 == {"1": (5, 2), "2": (5, 6)}  # clockwise: along +x becomes along +y
    assert r2 == {"1": (5, 7), "2": (1, 7)}  # flipped over, left to right


def test_the_report_gives_hole_names(layout_library):
    lay, _, report = run(library=layout_library)
    data = json.loads(report.as_json(lay))
    assert data["parts"]["R1"]["pins"][0] == {"pin": "1", "hole": [2, 2], "name": "C3", "net": "N1"}
    assert {"from_name", "to_name", "from_pin", "to_pin"} <= set(data["ratsnest"][0])


@pytest.mark.parametrize(
    ("parts", "text"),
    [
        ({"R9": {"board": "A", "at": [0, 0]}}, "R9 is not a part in the netlist."),
        ({"R1": {"board": "Z", "at": [0, 0]}}, "names board Z"),
        ({"R1": {"board": "A", "at": [0, 0], "rotate": 45}}, "rotate must be 0, 90, 180 or 270."),
        ({"R1": {"board": "A", "at": [0, 0], "rotate": 90.0}}, "rotate must be 0, 90, 180 or 270."),
        ({"R1": {"board": "A", "at": [0, 0], "rotate": True}}, "rotate must be 0, 90, 180 or 270."),
        ({"R1": {"board": "A", "at": [10, 0]}}, "pins off board A: [14, 0]."),
        ({"R1": {"board": "A", "at": [0, 0], "flip": True}}, "flip is not a part key"),
        ({"J1": {"board": "A", "at": [0, 0], "offboard": False}}, "has no footprint, so it cannot sit on a board"),
    ],
)
def test_placement_problems(layout_library, parts, text):
    _, problems, _ = run(parts=parts, library=layout_library)
    assert any(text in m for m in messages(problems)), messages(problems)


def test_a_part_that_cannot_be_placed_is_not_also_unplaced(layout_library):
    _, problems, report = run(parts={"R1": {"board": "A", "at": [10, 0]}}, library=layout_library)
    assert "R1" not in report.unplaced and "R2" in report.unplaced


# ---- traces and blobs -------------------------------------------------------- #


@pytest.mark.parametrize(
    ("trace", "text"),
    [
        ({"type": "wire", "board": "A", "path": [[0, 0], [0, 1]]}, "type must be one of"),
        ({"type": "bare", "board": "A", "path": [[0, 0], [1, 1]]}, "From hole A1 to hole B2 is not a straight run."),
        ({"type": "bare", "board": "A", "path": [[0, 0]]}, "path must be two or more holes"),
        ({"type": "bare", "board": "A", "path": [[0, 0], [0, 20]]}, "holes off board A: [0, 20]"),
        ({"type": "bridge", "board": "A", "path": [[0, 0], [2, 0]]}, "two holes next to each other"),
        ({"type": "bridge", "board": "A", "side": "top", "path": [[0, 0], [1, 0]]}, "has none on the top"),
        (
            {"type": "leg", "board": "A", "part": "R1", "pin": "1", "path": [[0, 0], [0, 1]]},
            "must start where R1 pin 1 is, at hole C3.",
        ),  # fmt: skip
        ({"type": "bare", "board": "A", "part": "R1", "path": [[0, 0], [0, 1]]}, "Only a leg names a part"),
    ],
)
def test_trace_problems(layout_library, trace, text):
    _, problems, _ = run(traces=[trace], library=layout_library)
    assert any(text in m for m in messages(problems)), messages(problems)


@pytest.mark.parametrize(
    ("blob", "text"),
    [
        (
            {"board": "A", "holes": [[0, 0], [1, 1]]},
            "must touch, left, right, above or below. Hole B2 does not touch the rest.",
        ),
        ({"board": "A", "side": "top", "holes": [[0, 0], [1, 0]]}, "A blob needs copper"),
    ],
)
def test_blob_problems(layout_library, blob, text):
    _, problems, _ = run(blobs=[blob], library=layout_library)
    assert any(text in m for m in messages(problems)), messages(problems)


def test_notes_are_allowed_everywhere(layout_library):
    _, problems, _ = run(
        traces=[{"type": "insulated", "board": "A", "path": [[0, 0], [3, 3]], "note": "x"}],
        blobs=[{"board": "A", "holes": [[11, 0], [11, 1]], "note": "x"}],
        library=layout_library,
    )
    assert problems == []


# ---- checks ------------------------------------------------------------------ #

# Wires that make every connection: N1 C3-F4 and H1, N2 C7-E8, GND F3-G8 and H2.
ROUTED = [
    {"type": "bare", "board": "A", "path": [[2, 2], [2, 3], [3, 3], [3, 5]]},
    {"type": "insulated", "board": "A", "path": [[3, 5], [0, 7]]},
    {"type": "bare", "board": "A", "path": [[6, 2], [7, 2], [7, 4]]},
    {"type": "insulated", "board": "A", "path": [[2, 5], [7, 6]]},
    {"type": "insulated", "board": "A", "path": [[2, 5], [1, 7]]},
]


def test_a_fully_routed_layout_has_no_problems(layout_library):
    _, problems, report = run(
        parts={k: v for k, v in PLACED.items() if k != "R2"}, traces=ROUTED, library=layout_library
    )
    # R2 is on no net. Unplaced, it is the one piece of work left, and that is not a problem.
    assert problems == [] and report.problems == []
    assert report.ratsnest == [] and report.unplaced == ["R2"]
    assert report.todo_summary() == "1 part not placed."


def test_free_button_legs_are_not_a_problem(layout_library):
    """A button's legs are joined in pairs. Only one leg of each pair is wired here, and that is fine."""
    _, _, report = run(parts={k: v for k, v in PLACED.items() if k != "R2"}, traces=ROUTED, library=layout_library)
    assert not any("SW1" in m for m in messages(report.problems))


def test_unrouted_connections_make_a_ratsnest(layout_library):
    _, _, report = run(library=layout_library)
    nets = sorted(r["net"] for r in report.ratsnest)
    assert nets == ["GND", "GND", "N1", "N1", "N2"]
    assert not any("still" in m or "connected" in m for m in messages(report.problems))  # work to do, not problems
    assert report.todo_summary() == "5 connections still to wire."
    assert ("N2", ["R1.2 at hole C7 to SW1.1 at hole E8"]) in report.by_net()


def test_a_short(layout_library):
    _, _, report = run(traces=[{"type": "bridge", "board": "A", "path": [[2, 5], [2, 4]]},
                               {"type": "bare", "board": "A", "path": [[2, 4], [2, 2]]}],
                       library=layout_library)  # fmt: skip
    assert "layout.json: hole C3: Nets GND and N1 are joined here. That is a short." in messages(report.problems)


def test_a_bare_wire_touches_every_pad_along_its_run(layout_library):
    """On a side with copper, a bare wire touches each pad it runs over, not only its corners."""
    trace = {"type": "bare", "board": "A", "path": [[1, 5], [5, 5]]}  # F2 to F6, over Q1's E, B and C
    lay, _, report = run(traces=[trace], library=layout_library)
    g = layout.connect(lay)
    assert g.find(("A", 1, 5)) == g.find(("A", 3, 5))  # Q1 pin 2, in the middle of the run, is joined
    assert "layout.json: hole F2: Nets GND and N1 are joined here. That is a short." in messages(report.problems)
    assert not any("passes over" in m for m in messages(report.problems))


def test_a_pin_mid_run_of_its_own_net_is_joined(layout_library):
    trace = {"type": "bare", "board": "A", "path": [[2, 1], [2, 4]]}  # B3 to E3, through R1 pin 1 at C3
    lay, _, _ = run(traces=[trace], library=layout_library)
    g = layout.connect(lay)
    assert g.find(("A", 2, 2)) == g.find(("A", 2, 1)) == g.find(("A", 2, 4))


def test_bare_wire_passing_a_pad_on_a_side_without_copper(layout_library):
    board = dict(PERF)  # copper on the bottom only
    trace = {"type": "bare", "board": "A", "side": "top", "path": [[1, 5], [5, 5]]}
    _, _, report = run(traces=[trace], boards=[board], library=layout_library)
    text = messages(report.problems)
    assert any("The wire passes over Q1 pin 1 at hole F3, which is on net GND." in m for m in text), text
    trace = {"type": "bare", "board": "A", "side": "top", "path": [[2, 6], [6, 6], [6, 2]]}
    _, _, report = run(traces=[trace], boards=[board], library=layout_library)
    assert not any("passes over" in m for m in messages(report.problems))  # G3 to G7 and D7 to F7 are free


def test_bare_wire_on_a_side_without_copper_joins_only_its_ends(layout_library):
    trace = {"type": "bare", "board": "A", "side": "top", "path": [[2, 2], [2, 3], [3, 3], [3, 5]]}
    lay, _, _ = run(traces=[trace], library=layout_library)
    g = layout.connect(lay)
    assert g.find(("A", 2, 2)) == g.find(("A", 3, 5))
    assert g.find(("A", 2, 3)) != g.find(("A", 2, 2))  # a corner, not soldered


def test_a_hole_used_twice(layout_library):
    parts = dict(PLACED, R2={"board": "A", "at": [2, 2]})
    _, _, report = run(parts=parts, library=layout_library)
    assert any("R1 pin 1 and R2 pin 1 are both in this hole." in m for m in messages(report.problems))


def test_bodies_overlap_on_one_side_but_not_across_the_board(layout_library):
    parts = dict(PLACED, R2={"board": "A", "at": [4, 2]})  # pins at C5 and C9, its body over R1's
    _, _, report = run(parts=parts, library=layout_library)
    assert any("R1 and R2 overlap on the top of board A." in m for m in messages(report.problems))
    parts = dict(PLACED, R2={"board": "A", "at": [6, 3], "side": "bottom"})  # under R1, no shared holes
    _, _, report = run(parts=parts, library=layout_library)
    assert not any("overlap" in m for m in messages(report.problems))


def test_a_body_over_a_lead_from_the_other_side(layout_library):
    parts = dict(PLACED, R2={"board": "A", "at": [8, 2], "side": "bottom", "rotate": 0})  # pins at C9, C5
    _, _, report = run(parts=parts, library=layout_library)
    assert any(
        "The body of R1 on the top covers the hole of R2 pin 2 at hole C5" in m for m in messages(report.problems)
    )


def test_mounting_holes(layout_library):
    plain = make_board(PERF, "x")[0]
    x, y = plain.xy((5, 0))
    board = dict(PERF, mounting_holes=[[x, y - 1.0, 2.5]])  # just above hole A6
    first = make_board(board, "x")[0]
    blocked = [first.hole_name((c, 0)) for c in range(first.cols) if first.blocked((c, 0))]
    assert blocked  # some holes in row A touch it
    col = next(c for c in range(first.cols) if first.blocked((c, 0)))
    parts = {"R1": {"board": "A", "at": [col, 0]}}
    _, _, report = run(parts=parts, boards=[board], library=layout_library)
    text = messages(report.problems)
    assert any(f"R1 pin 1 at hole A{col + 1} is on a mounting hole." in m for m in text), text
    mid = plain.xy((col + 2, 0))  # under the middle of R1's body, clear of every pad
    board = dict(PERF, mounting_holes=[[mid[0], mid[1] - 1.5, 1.0]])
    _, _, report = run(parts=parts, boards=[board], library=layout_library)
    text = messages(report.problems)
    assert any("The body of R1 covers a mounting hole of board A." in m for m in text), text
    assert not any("is on a mounting hole" in m for m in text)


def test_a_layout_that_is_not_json(tmp_path, layout_library):
    (tmp_path / "layout.json").write_text("{ nope")
    nl, _ = parse_netlist(NETLIST, "netlist.toml")
    lay, problems = layout.load(tmp_path / "layout.json", nl, Pins(nl, layout_library))
    assert lay is None and messages(problems)[0].startswith("layout.json:1: The file is not valid JSON")


# ---- drawing and building ----------------------------------------------------- #


def test_the_views_name_the_holes_and_mirror_the_bottom(layout_library):
    lay, _, report = run(library=layout_library)
    top, bottom = render.svg(lay, report, "top"), render.svg(lay, report, "bottom")
    assert "Board A · A · top" in top and "bottom, mirrored" in bottom
    assert ">12</text>" in top and ">H</text>" in bottom

    # Column 1 is at the left in the top view, at the right in the bottom view.
    def x_of(svg, label):
        i = svg.index(f'text-anchor="middle">{label}</text>')
        return float(svg[svg.rindex('x="', 0, i) + 3 : svg.index('"', svg.rindex('x="', 0, i) + 3)])

    assert x_of(top, "1") < x_of(top, "12") and x_of(bottom, "1") > x_of(bottom, "12")


def test_build_writes_the_layout_and_removes_it_again(tmp_path, library):
    root = tmp_path / "vail-xiao"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("out", "__pycache__"))
    (root / "layout.json").write_text(json.dumps({"version": 1, "boards": [{"id": "A", "preset": "proto-70x30"}],
                                                  "parts": {"R1a": {"board": "A", "at": [5, 5]}}}))  # fmt: skip
    project = Project.at(root)
    written, problems = build(project, library)
    assert problems == []
    names = {p.name for p in written}
    assert {"layout-top.svg", "layout-bottom.svg", "layout-report.json"} <= names
    report = json.loads((project.out / "layout-report.json").read_text())
    assert "U1" in report["unplaced"] and report["todo"].endswith("parts not placed.")
    assert not any("not placed" in m for m in messages(check(project, library)))
    (root / "layout.json").unlink()
    build(project, library)
    assert not (project.out / "layout-top.svg").exists()


def test_a_body_covers_legs_spread_beyond_its_pads(layout_library):
    """A TO-92's legs spread to 3 holes, wider than its pads. Its body box covers all three."""
    lay, _, _ = run(parts={"Q1": {"board": "A", "at": [5, 2]}}, library=layout_library)
    board = lay.boards["A"]
    x0, _, x1, _ = lay.parts["Q1"].body
    for c in (5, 6, 7):
        assert x0 < board.xy((c, 2))[0] < x1


def test_a_part_over_the_edge_widens_the_drawing(layout_library):
    tight = dict(PERF, first_hole=[0.5, 0.5])  # hole A1 0.5 mm from the corner
    lay, _, report = run(parts={"R1": {"board": "A", "at": [0, 0]}}, boards=[tight], library=layout_library)
    left, top, _, _ = render.extent(lay, lay.boards["A"], "top")
    assert left < 0 and top < 0
    _, _, report_alone = run(parts={}, boards=[tight], library=layout_library)
    lay_alone, _, _ = run(parts={}, boards=[tight], library=layout_library)

    def width(svg):
        return float(svg.split('width="', 1)[1].split('"', 1)[0])

    assert width(render.svg(lay, report, "top")) > width(render.svg(lay_alone, report_alone, "top"))
    # Mirrored, the overhang is on the right.
    _, _, right, _ = render.extent(lay, lay.boards["A"], "bottom")
    assert right > lay.boards["A"].width


@pytest.mark.parametrize(("at", "side"), [([0, 7], "right"), ([10, 7], "left")])
def test_off_board_names_point_into_the_board(layout_library, at, side):
    lay, _, report = run(parts={"J1": {"board": "A", "offboard": True, "at": at}}, library=layout_library)
    top = render.svg(lay, report, "top")

    def x_after(marker):
        i = top.index(marker)
        return float(top[i:].split('x="', 1)[1].split('"', 1)[0])

    pad, name = x_after('<rect class="offb"'), x_after('<text class="offb-t"')
    assert (name > pad) if side == "right" else (name < pad)


def test_names_sit_on_opaque_chips_drawn_last(layout_library):
    lay, _, report = run(traces=ROUTED, library=layout_library)
    top = render.svg(lay, report, "top")
    i = top.index('<text class="chip-t"')
    assert top[top.rindex("<rect", 0, i) :].startswith('<rect class="chip"')
    assert top.rindex('class="tr ') < top.index('<rect class="chip"')  # every wire is under every name


def contrast_ratio(a: str, b: str) -> float:
    """The WCAG 2 contrast ratio of two #rrggbb colors."""

    def luminance(hex_color: str) -> float:
        r, g, b = (int(hex_color[i : i + 2], 16) / 255 for i in (1, 3, 5))
        lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
        return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]

    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_every_color_pair_meets_its_contrast_ratio():
    """Text needs 4.5:1 against what it sits on. A line needs 3:1: its color or its outline against what is under
    it, and its color against its own outline. Both themes of the page around the board too."""
    c = render.COLORS
    low = []
    for fg, under, kind, outline in render.CONTRAST:
        name = f"{fg} on {under}"
        if kind == "text":
            if contrast_ratio(c[fg], c[under]) < 4.5:
                low.append(f"{name}: {contrast_ratio(c[fg], c[under]):.2f}")
            continue
        best = max(contrast_ratio(c[fg], c[under]), contrast_ratio(c[outline], c[under]) if outline else 0)
        if best < 3:
            low.append(f"{name}: {best:.2f}")
        if outline and contrast_ratio(c[fg], c[outline]) < 3:
            low.append(f"{fg} on its outline {outline}: {contrast_ratio(c[fg], c[outline]):.2f}")
    for fg, under, kind, name in render.PAGE_CONTRAST:
        if contrast_ratio(fg, under) < (4.5 if kind == "text" else 3):
            low.append(f"page {name}: {contrast_ratio(fg, under):.2f}")
    assert low == []
    assert len(render.CONTRAST) > 25


def test_the_outlines_are_real_strokes_under_the_lines(layout_library):
    """An outline is a wider stroke drawn first, not a CSS filter, so every SVG viewer shows it."""
    lay, _, report = run(traces=ROUTED[:2], library=layout_library)
    top = render.svg(lay, report, "top")
    assert "filter" not in top and "drop-shadow" not in top
    assert top.index('class="tr bare-o"') < top.index('class="tr bare"')
    assert top.index('class="rat-o"') < top.index('class="rat"')
    assert top.index('class="body-o"') < top.index('class="body"')
    assert top.index('class="lab-o"') < top.index('class="lab"')


def test_the_layout_page(tmp_path, library):
    root = tmp_path / "vail-xiao"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("out", "__pycache__"))
    (root / "layout.json").write_text(json.dumps({"version": 1, "boards": [{"id": "A", "preset": "proto-70x30"}],
                                                  "parts": {"R1a": {"board": "A", "at": [5, 5]}}}))  # fmt: skip
    project = Project.at(root)
    build(project, library)
    html = (project.out / "layout.html").read_text()
    assert html.count("<svg") == 2 and "From the top" in html and "the side you solder" in html
    # The views come first, then the lists. Nothing here is a problem, only work still to do.
    assert html.index("<svg") < html.index("The layout has no problems.") < html.index("Still to wire (")
    assert 'id="problems"' not in html
    assert "<details><summary>" in html and "Not placed: " in html and ">U1" not in html.split("Not placed: ")[0]
    assert 'href="schematics.html"' in html
    assert 'href="layout.html"' in (project.out / "schematics.html").read_text()


def test_the_layout_page_lists_problems_and_work_by_net(layout_library):
    parts = dict(PLACED, R2={"board": "A", "at": [2, 2]})  # R2 in R1's hole: a problem
    lay, _, report = run(parts=parts, library=layout_library)
    html = render.page(lay, report, "Test · layout", schematics=False)
    assert html.index("<svg") < html.index('id="problems"') < html.index('id="todo"')
    assert "R1 pin 1 and R2 pin 1 are both in this hole." in html
    assert "<summary>N2: 1 connection</summary>" in html and "R1.2 at hole C7 to SW1.1 at hole E8" in html
    for link in ("#top", "#bottom", "#problems", "#todo"):
        assert f'href="{link}"' in html


# ---- the command --------------------------------------------------------------- #


@pytest.fixture
def project_with_layout(tmp_path, monkeypatch):
    from conftest import EXAMPLE_PADS, fill_cache

    fill_cache(tmp_path / "cache", EXAMPLE_PADS)
    monkeypatch.setenv("UGLYBOARD_CACHE", str(tmp_path / "cache"))
    root = tmp_path / "vail-xiao"
    shutil.copytree(EXAMPLE, root, ignore=shutil.ignore_patterns("out", "__pycache__"))

    def write(parts, traces=()):
        layout_json = {"version": 1, "boards": [{"id": "A", "preset": "proto-70x30"}], "parts": parts,
                       "traces": list(traces)}  # fmt: skip
        (root / "layout.json").write_text(json.dumps(layout_json))
        return str(root)

    return write


def test_work_still_to_do_alone_does_not_fail(project_with_layout, capsys):
    from uglyboard import cli

    root = project_with_layout({"R1a": {"board": "A", "at": [5, 5]}, "T1": {"board": "A", "at": [5, 8]}})
    assert cli.main(["check", "--offline", root]) == 0
    out = capsys.readouterr()
    assert out.out.strip() == "No problems found."
    assert "connection" in out.err and "parts not placed. Run uglyboard check --todo to list them." in out.err


def test_complete_makes_work_still_to_do_fail(project_with_layout, capsys):
    from uglyboard import cli

    root = project_with_layout({"R1a": {"board": "A", "at": [5, 5]}, "T1": {"board": "A", "at": [5, 8]}})
    assert cli.main(["check", "--offline", "--complete", root]) == 1
    assert "--complete asks for a finished one" in capsys.readouterr().err


def test_todo_lists_the_work_by_net(project_with_layout, capsys):
    from uglyboard import cli

    root = project_with_layout({"R1a": {"board": "A", "at": [5, 5]}, "T1": {"board": "A", "at": [5, 8]}})
    assert cli.main(["check", "--offline", "--todo", root]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].endswith("parts not placed.")
    assert "BUZ_DRIVE: 1 connection" in out and "  R1a.1 at hole F6 to T1.2 at hole I7" in out
    assert out[-2] == "No problems found." or out[-1] == "No problems found."
    assert any(line.startswith("Not placed: ") and "U1" in line for line in out)


def test_a_short_still_fails(project_with_layout, capsys):
    from uglyboard import cli

    parts = {"R1a": {"board": "A", "at": [5, 5]}, "T1": {"board": "A", "at": [5, 8]}}
    trace = {"type": "bare", "board": "A", "path": [[9, 5], [9, 8], [5, 8]]}  # R1a.2 (GND) to T1.1 (E, GND) is fine
    short = {"type": "bare", "board": "A", "path": [[5, 5], [5, 8]]}  # R1a.1 (BUZ_DRIVE) to T1.1 (GND)
    root = project_with_layout(parts, [trace, short])
    assert cli.main(["check", "--offline", root]) == 1
    out = capsys.readouterr()
    assert any("That is a short." in line for line in out.out.splitlines())
