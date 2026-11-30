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


# ---- body shapes ------------------------------------------------------------------ #


def mod(*lines: str) -> str:
    return '(footprint "X"\n  (attr through_hole)\n' + "\n".join(f"  {x}" for x in lines) + "\n)\n"


def test_a_round_body_stays_a_circle():
    fp = read_footprint(mod('(fp_circle (center 3.8 0) (end 9.8 0) (layer "F.Fab"))',
                            '(fp_circle (center 3.8 0) (end 4.8 0) (layer "F.Fab"))'))  # fmt: skip
    assert fp.shape.circle == pytest.approx((3.8, 0, 6.0))
    assert len(fp.marks) == 1  # the small circle inside, a mark


def test_leads_are_left_out_of_a_body():
    """An axial resistor: a box on the fab layer, and a line to each pad, which is a lead."""
    fp = read_footprint(mod('(fp_rect (start 1.93 -1.25) (end 8.23 1.25) (layer "F.Fab"))',
                            '(fp_line (start 0 0) (end 1.93 0) (layer "F.Fab"))',
                            '(fp_line (start 10.16 0) (end 8.23 0) (layer "F.Fab"))'))  # fmt: skip
    assert fp.shape.box() == (1.93, -1.25, 8.23, 1.25) and fp.marks == ()


def test_a_band_inside_a_body_is_a_mark():
    """A diode: its band is lines across the box, near pin 1."""
    fp = read_footprint(mod('(fp_rect (start 1.81 -1) (end 5.81 1) (layer "F.Fab"))',
                            '(fp_line (start 0 0) (end 1.81 0) (layer "F.Fab"))',
                            '(fp_line (start 2.41 -1) (end 2.41 1) (layer "F.Fab"))'))  # fmt: skip
    assert fp.marks == (((2.41, -1.0), (2.41, 1.0)),)


def test_lines_and_arcs_that_close_make_the_outline():
    """A TO-92: a flat side, and two arcs around the round side. Their ends meet within 0.02 mm, as KiCad draws."""
    fp = read_footprint(mod(
        '(fp_line (start -0.5 1.75) (end 3 1.75) (layer "F.Fab"))',
        '(fp_arc (start -0.483625 1.753625) (mid -1.021221 -0.949055) (end 1.27 -2.48) (layer "F.Fab"))',
        '(fp_arc (start 1.27 -2.48) (mid 3.561221 -0.949055) (end 3.023625 1.753625) (layer "F.Fab"))',
    ))  # fmt: skip
    x0, y0, x1, y1 = fp.shape.box()
    assert y1 == pytest.approx(1.7536, abs=0.01) and y0 == pytest.approx(-2.48, abs=0.01)  # flat at the bottom
    assert x0 == pytest.approx(-1.21, abs=0.02) and len(fp.shape.points) > 8 and fp.marks == ()
