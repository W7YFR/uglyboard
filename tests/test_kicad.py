import pytest

from uglyboard.kicad import SexprError, parse_sexpr, read_footprint

MOD = """(footprint "Test_Part"
  (version 20260206)
  (layer "F.Cu")
  (descr "a \\"quoted\\" word")
  (attr through_hole)
  (fp_line (start -2 -1) (end 4 -1) (stroke (width 0.1) (type solid)) (layer "F.Fab"))
  (fp_line (start -2 1.5) (end 4 1.5) (layer "F.Fab"))
  (fp_circle (center 1 0) (end 3 0) (layer "F.Fab"))
  (fp_line (start -9 -9) (end 9 9) (layer "F.CrtYd"))
  (pad "1" thru_hole rect (at 0 0) (size 1.6 1.6) (drill 0.8) (layers "*.Cu" "*.Mask"))
  (pad "2" thru_hole circle (at 2.54 0 90) (size 1.6 1.6) (drill 0.8) (layers "*.Cu" "*.Mask"))
  (pad "2" thru_hole circle (at 2.54 2.54) (size 1.6 1.6) (drill 0.8) (layers "*.Cu" "*.Mask"))
  (pad "" np_thru_hole circle (at 5 5) (size 3 3) (drill 3) (layers "*.Cu"))
  (model "${KICAD10_3DMODEL_DIR}/x.step" (offset (xyz 0 0 0)))
)
"""


def test_sexpr_nests_and_unquotes():
    assert parse_sexpr('(a "b c" (d 1.5) "e\\"f")') == ["a", "b c", ["d", "1.5"], 'e"f']


@pytest.mark.parametrize("text", ["", "(a (b)", "(a))", '(a "b)', "(a) (b)"])
def test_sexpr_refuses_broken_text(text):
    with pytest.raises(SexprError):
        parse_sexpr(text)


def test_reads_pads_including_shared_names():
    fp = read_footprint(MOD, "Lib:Test_Part")
    assert fp.name == "Test_Part"
    assert fp.kicad_id == "Lib:Test_Part"
    assert [(p.name, p.x, p.y) for p in fp.pads] == [("1", 0, 0), ("2", 2.54, 0), ("2", 2.54, 2.54)]
    assert fp.pads[0].drill == 0.8
    assert fp.pad_names == {"1", "2"}
    assert fp.mount == "through-hole"


def test_body_comes_from_the_fab_layer():
    # Lines from x -2 to 4, y -1 to 1.5, and a circle of radius 2 at (1, 0). The courtyard is ignored.
    assert read_footprint(MOD).body == (-2, -2, 4, 2)


def test_body_falls_back_to_the_courtyard_then_the_pads():
    no_fab = MOD.replace('"F.Fab"', '"F.SilkS"')
    assert read_footprint(no_fab).body == (-9, -9, 9, 9)
    pads_only = no_fab.replace('"F.CrtYd"', '"F.SilkS"')
    assert read_footprint(pads_only).body == (-0.8, -0.8, 2.54 + 0.8, 2.54 + 0.8)


def test_smd_footprint():
    fp = read_footprint('(footprint "S" (attr smd) (pad "1" smd rect (at 0 0) (size 1 1) (layers "F.Cu")))')
    assert fp.mount == "smd"
    assert fp.pads[0].drill is None


def test_not_a_footprint():
    with pytest.raises(SexprError):
        read_footprint("(kicad_pcb (version 1))")
