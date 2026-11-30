import pytest

from uglyboard.netlist import load, split_pin

GOOD = """\
title = "Test"

[codes]
R1 = "10k"

[[parts]]
ref = "U1"
value = "module"
footprint = "xiao"

[[parts]]
refs = ["R1a", "R1b"]
value = "10k"
footprint = "axial-0.4in"

[[parts]]
ref = "J1"
value = "jack"
pins = ["tip", "sleeve"]
offboard = true

[[nets]]
name = "A"
pins = ["U1.D0", "R1a.1"]
current = 3

[[sections]]
title = "Notes"
text = "Hello."
"""


def write(tmp_path, text):
    path = tmp_path / "netlist.toml"
    path.write_text(text, encoding="utf-8")
    return load(path)


def messages(problems):
    return [str(p) for p in problems]


def test_a_good_netlist(tmp_path):
    nl, problems = write(tmp_path, GOOD)
    assert problems == []
    assert list(nl.parts) == ["U1", "R1a", "R1b", "J1"]
    assert [e.refs for e in nl.entries] == [["U1"], ["R1a", "R1b"], ["J1"]]
    assert nl.parts["J1"].offboard and nl.parts["J1"].pin_list == ["tip", "sleeve"]
    assert nl.nets[0].current == 3
    assert nl.code_for("10k") == "R1"
    assert nl.sections[0].title == "Notes"


def test_invalid_toml_names_the_line(tmp_path):
    nl, problems = write(tmp_path, 'title = "x"\n[[parts]\n')
    assert nl is None
    assert messages(problems) == [
        "netlist.toml:2: The file is not valid TOML: Expected ']]' at the end of an array declaration."
    ]


def test_missing_file(tmp_path):
    nl, problems = load(tmp_path / "netlist.toml")
    assert nl is None and "missing" in str(problems[0])


@pytest.mark.parametrize(
    ("change", "item", "line"),
    [
        (('ref = "U1"', 'ref = "R1a"'), "part R1a", 11),  # two parts, one ref
        (('value = "module"\n', ""), "part U1", 6),  # no value
        (('footprint = "xiao"\n', ""), "part U1", 6),  # no footprint and no pins
        (("offboard = true", 'offboard = "yes"'), "part J1", 16),
        (('ref = "U1"', 'ref = "1U"'), "part 1U", 6),
        (('[[parts]]\nref = "U1"', '[[parts]]\nref = "U1"\ncolour = "red"'), "part U1", 6),
        (("current = 3", 'current = "lots"'), "net A", 22),
        (('name = "A"', 'nam = "A"'), "nets[1]", 22),
        (('pins = ["tip", "sleeve"]', 'pins = ["tip", "tip"]'), "part J1", 16),
        (('title = "Test"', 'title = "Test"\nwhatever = 1'), "whatever", None),
    ],
)
def test_shape_problems_name_the_item_and_line(tmp_path, change, item, line):
    text = GOOD.replace(*change)
    assert text != GOOD
    _, problems = write(tmp_path, text)
    assert problems, "expected a problem"
    assert any(p.item == item and p.line == line for p in problems), messages(problems)


def test_two_nets_with_one_name(tmp_path):
    _, problems = write(tmp_path, GOOD + '\n[[nets]]\nname = "A"\npins = ["J1.tip", "R1b.1"]\n')
    assert messages(problems) == ["netlist.toml:31: net A: Two nets are named A. The other one is at line 22."]


def test_a_part_with_a_footprint_and_a_pins_list(tmp_path):
    _, problems = write(tmp_path, GOOD.replace('footprint = "xiao"', 'footprint = "xiao"\npins = ["a"]'))
    assert "takes its pins from the footprint" in messages(problems)[0]


@pytest.mark.parametrize(
    ("text", "parsed"),
    [
        ("U1.D10", ("U1", "D10")),
        ("BZ1.+", ("BZ1", "+")),
        ("J2.T.1", ("J2", "T.1")),
        ("U1", None),
        ("U1.", None),
        (".D1", None),
        ("1U.D1", None),
        ("U1. D1", None),
    ],
)
def test_split_pin(text, parsed):
    assert split_pin(text) == parsed


@pytest.mark.parametrize(
    ("body", "read"),
    [("{ circle = 9.25 }", {"circle": 9.25}), ("{ box = [6, 4] }", {"box": [6.0, 4.0]})],
)
def test_a_part_body_from_the_netlist(tmp_path, body, read):
    nl, problems = write(tmp_path, GOOD.replace('footprint = "xiao"\n', f'footprint = "xiao"\nbody = {body}\n'))
    assert problems == [] and nl.parts["U1"].body == read


@pytest.mark.parametrize("body", ["9.25", "{ circle = -1 }", "{ box = [6] }", "{ square = 6 }"])
def test_a_bad_part_body_says_what_to_write(tmp_path, body):
    _, problems = write(tmp_path, GOOD.replace('footprint = "xiao"\n', f'footprint = "xiao"\nbody = {body}\n'))
    assert any(
        "body must be a circle or a box in mm, as body = { circle = 9.25 } or body = { box = [6, 4] }." in m
        for m in messages(problems)
    ), messages(problems)
