import shutil

from conftest import EXAMPLE

from uglyboard.check import Pins, check_drawing, check_netlist, drawn_groups
from uglyboard.netlist import parse
from uglyboard.project import Project, build, check
from uglyboard.sym import Sheet


def netlist(parts, nets):
    data = {"parts": parts, "nets": [{"name": n, "pins": p} for n, p in nets.items()]}
    nl, problems = parse(data, "netlist.toml")
    assert problems == []
    return nl


PARTS = [
    {"ref": "U1", "value": "module", "footprint": "xiao"},
    {"refs": ["R1", "R2"], "value": "10k", "footprint": "axial-0.4in"},
    {"ref": "D1", "value": "1N4148", "footprint": "do35-0.3in"},
    {"ref": "T1", "value": "PN2222A", "footprint": "to92", "pins": {"E": "1", "B": "2", "C": "3"}},
    {"ref": "J1", "value": "jack", "pins": ["tip", "sleeve"], "offboard": True},
]


def items(problems):
    return [(p.item, p.message) for p in problems]


def test_a_clean_netlist(library):
    nl = netlist(PARTS, {"A": ["U1.D0", "R1.1"], "B": ["R1.2", "D1.K", "T1.B"], "GND": ["J1.sleeve", "T1.E"]})
    assert check_netlist(nl, Pins(nl, library)) == []


def test_each_netlist_problem(library):
    nl = netlist(
        PARTS,
        {
            "A": ["U1.D0", "R9.1"],  # unknown part
            "B": ["U1.D99", "R1.1"],  # no such pin on the footprint
            "C": ["J1.ring", "R1.2"],  # no such pin in the pins list
            "D": ["D1.K", "D1.1"],  # the same pin twice, by alias and by pad
            "E": ["T1.B", "R2.1"],
            "F": ["T1.2", "R2.2"],  # T1.2 is T1.B, already on E
            "G": ["U1.D1"],  # one pin
            "H": ["nodot", "U1.D2"],
        },
    )
    got = items(check_netlist(nl, Pins(nl, library)))
    assert got == [
        ("net A", "R9.1 names part R9, which is not in the netlist."),
        (
            "net B",
            "U1.D99 names pin D99, which part U1 does not have. Its pins are 3V3, 5V, D0, D1, D10, D2, D3, "
            "D4, D5, D6, D7, D8, D9, GND.",
        ),
        ("net C", "J1.ring names pin ring, which part J1 does not have. Its pins are tip, sleeve."),
        ("net D", "D1.1 is in this net twice."),
        ("net F", "T1.2 is also on net E. A pin can be on one net only."),
        ("net G", "The net has one pin, so it connects nothing."),
        ("net H", '"nodot" is not a part pin. Write it as REF.pin, as U1.D10.'),
    ]


def test_unknown_footprint_and_bad_pin_map(library):
    parts = PARTS + [
        {"ref": "Q1", "value": "x", "footprint": "to93"},
        {"ref": "Q2", "value": "x", "footprint": "to92", "pins": {"E": "7"}},
    ]
    nl = netlist(parts, {"A": ["Q1.1", "Q2.E"]})
    got = items(check_netlist(nl, Pins(nl, library)))
    assert ("part Q1", "to93 is not a footprint name uglyboard knows.") in got
    assert ("part Q2", "Pin E is pad 7, but footprint to92 has no pad 7.") in got


# ---- the drawing ----------------------------------------------------------- #


def test_wires_join_corners_and_t_junctions_but_not_crossings():
    s = Sheet()
    s.wire((0, 0), (100, 0))  # a
    s.wire((50, -50), (50, 50))  # crosses a, no junction
    s.wire((80, 0), (80, 40))  # ends on a: a T junction
    s.anchor((0, 0), pin="X.1")
    s.anchor((80, 40), pin="Y.1")
    s.anchor((50, -50), pin="Z.1")
    s.anchor((50, 50), pin="W.1")
    groups = sorted(sorted(g.pins) for g in drawn_groups(s))
    assert groups == [["W.1", "Z.1"], ["X.1", "Y.1"]]


def test_a_dot_joins_a_crossing():
    s = Sheet()
    s.wire((0, 0), (100, 0))
    s.wire((50, -50), (50, 50))
    s.dot(50, 0)
    s.anchor((0, 0), pin="X.1")
    s.anchor((50, 50), pin="Y.1")
    assert [sorted(g.pins) for g in drawn_groups(s)] == [["X.1", "Y.1"]]


def test_part_leads_do_not_join_their_own_pins():
    s = Sheet()
    s.res((0, 0), (0, 80), ref="R1")
    t = s.npn(100, 100, ref="T1")
    s.wire((0, 80), t["B"])
    s.ground(*t["E"])
    groups = sorted((sorted(g.pins), sorted(g.nets)) for g in drawn_groups(s))
    assert groups == [(["R1.2", "T1.B"], []), (["T1.E"], ["GND"])]


def test_anchors_do_not_change_the_drawing():
    def draw(**kw):
        s = Sheet()
        s.res((0, 0), (0, 80), "R1 10k", **({"ref": "R1"} if kw else {}))
        s.box(100, 0, 60, 60, "J1", right=["tip", "sleeve"], **({"ref": "J1"} if kw else {}))
        s.port(200, 0, "U1 D1", **({"pin": "U1.D1"} if kw else {}))
        s.ground(0, 90)
        return s.svg()

    assert draw() == draw(ref=True)


def test_drawing_problems(library):
    nl = netlist(PARTS, {"A": ["U1.D0", "R1.1"], "B": ["R1.2", "T1.B"], "GND": ["J1.sleeve", "T1.E"]})
    s = Sheet()
    s.port(0, 0, "U1 D0", pin="U1.D0")
    s.res((0, 0), (0, 80), ref="R1")
    t = s.npn(100, 100, ref="T1")
    s.wire((0, 80), t["B"], t["C"])  # B and C joined: C is on no net
    s.ground(*t["E"], net="EARTH")  # a net the netlist does not have
    s.port(300, 0, "R1 2", pin="R1.2")
    s.wire((300, 0), (300, 50))
    s.port(300, 50, "U1 D0", pin="U1.D0")  # joins nets A and B
    got = items(check_drawing(nl, Pins(nl, library), [("one", s)], "schematic.py"))
    assert got == [
        ("sheet one", "The drawing connects T1.C to R1.2, T1.B, but T1.C is on no net in the netlist."),
        ("sheet one", "The drawing names net EARTH, which is not in the netlist."),
        ("sheet one", "The drawing joins nets A and B. The joined points are R1.2, U1.D0."),
    ]


# ---- the example project ---------------------------------------------------- #


def copy_example(tmp_path):
    dest = tmp_path / "vail-xiao"
    shutil.copytree(EXAMPLE, dest, ignore=shutil.ignore_patterns("out", "__pycache__"))
    return dest


def test_the_example_checks_clean(tmp_path, library):
    assert [str(p) for p in check(Project.at(copy_example(tmp_path)), library)] == []


def test_the_example_builds_the_same_files_twice(tmp_path):
    project = Project.at(copy_example(tmp_path))
    written, problems = build(project)
    assert problems == []
    names = sorted(p.relative_to(project.out).as_posix() for p in written)
    assert names == [
        "netlist.md",
        "schematics.html",
        "schematics.md",
        "schematics/buttons.svg",
        "schematics/hookup.svg",
        "schematics/inputs.svg",
        "schematics/radio.svg",
        "schematics/sidetone.svg",
    ]
    first = {p: p.read_bytes() for p in written}
    build(project)
    assert {p: p.read_bytes() for p in written} == first


def test_a_deliberate_error_in_the_example(tmp_path, library):
    root = copy_example(tmp_path)
    path = root / "netlist.toml"
    path.write_text(path.read_text().replace('pins = ["J1.tip", "U1.D1"]', 'pins = ["J1.tip", "U1.D11"]'))
    got = [str(p) for p in check(Project.at(root), library)]
    assert got[0].startswith("netlist.toml:")
    assert "net DIT: U1.D11 names pin D11, which part U1 does not have." in got[0]
    # The drawing still joins J1.tip and U1.D1, and U1.D1 is now on no net.
    assert any(p.startswith("schematic.py: sheet inputs: The drawing connects U1.D1") for p in got)


def test_a_sheet_that_draws_a_wrong_connection(tmp_path, library):
    root = copy_example(tmp_path)
    path = root / "schematic.py"
    # Both radio lines now draw R2b, so the dah line joins R2b to U1.D2 and T3.B.
    path.write_text(path.read_text().replace("ref=rn)", 'ref="R2b")'))
    got = [str(p) for p in check(Project.at(root), library)]
    assert any("schematic.py: sheet radio: The drawing joins nets" in p for p in got), got


def test_build_refuses_a_broken_netlist(tmp_path):
    root = copy_example(tmp_path)
    (root / "netlist.toml").write_text("[[parts]\n")
    written, problems = build(Project.at(root))
    assert written == [] and problems[0].line == 1
    assert not (root / "out").exists()


def test_a_schematic_that_raises(tmp_path, library):
    root = copy_example(tmp_path)
    (root / "schematic.py").write_text("raise RuntimeError('boom')\n")
    got = [str(p) for p in check(Project.at(root), library)]
    assert got == ["schematic.py: schematic.py stopped with an error: RuntimeError: boom"]
