from pathlib import Path

import pytest

from uglyboard.footprints import KICAD_TAG, Library

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "vail-xiao"


def fake_mod(name: str, pads: list[str], attr: str = "through_hole") -> str:
    """A small footprint written for the tests, with the pad names a real one has. Not a copy of a KiCad file."""
    body = "\n".join(
        f'  (pad "{p}" thru_hole circle (at {i * 2.54} 0) (size 1.6 1.6) (drill 0.8) (layers "*.Cu"))'
        for i, p in enumerate(pads)
    )
    return (
        f'(footprint "{name}"\n  (attr {attr})\n'
        f'  (fp_rect (start -1 -1) (end {len(pads) * 2.54} 1) (layer "F.Fab"))\n{body}\n)\n'
    )


# The KiCad footprints the example uses, with their pad names.
EXAMPLE_PADS = {
    "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal": ["1", "2"],
    "Buzzer_Beeper:Buzzer_12x9.5RM7.6": ["1", "2"],
    "Button_Switch_THT:SW_PUSH_6mm": ["1", "1", "2", "2"],
    "Package_TO_SOT_THT:TO-92_Inline": ["1", "2", "3"],
    "Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal": ["1", "2"],
    "Potentiometer_THT:Potentiometer_Bourns_3386P_Vertical": ["1", "2", "3"],
}


def fill_cache(cache: Path, pads: dict[str, list[str]], tag: str = KICAD_TAG) -> None:
    for kicad_id, names in pads.items():
        lib, name = kicad_id.split(":")
        path = cache / "kicad-footprints" / tag / f"{lib}.pretty" / f"{name}.kicad_mod"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(fake_mod(name, names), encoding="utf-8")


@pytest.fixture
def library(tmp_path) -> Library:
    """An offline library whose cache holds stand-ins for the example's footprints."""
    cache = tmp_path / "cache"
    fill_cache(cache, EXAMPLE_PADS)
    return Library(cache=cache, offline=True)


def exact_mod(name: str, pads: list[tuple[str, float, float]], body: tuple[float, float, float, float]) -> str:
    """A stand-in footprint with pads where a real one has them, and a body box on the fab layer."""
    lines = "\n".join(
        f'  (pad "{n}" thru_hole circle (at {x} {y}) (size 1.6 1.6) (drill 0.8) (layers "*.Cu"))' for n, x, y in pads
    )
    x0, y0, x1, y1 = body
    return (
        f'(footprint "{name}"\n  (attr through_hole)\n'
        f'  (fp_rect (start {x0} {y0}) (end {x1} {y1}) (layer "F.Fab"))\n{lines}\n)\n'
    )


# The footprints the layout tests use, with their real pad positions and bodies (mm).
LAYOUT_FOOTPRINTS = {
    "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal": (
        [("1", 0, 0), ("2", 10.16, 0)],
        (1.93, -1.25, 8.23, 1.25),
    ),
    "Package_TO_SOT_THT:TO-92_Inline": ([("1", 0, 0), ("2", 1.27, 0), ("3", 2.54, 0)], (-1.0, -2.5, 3.5, 1.7)),
    "Button_Switch_THT:SW_PUSH_6mm": (
        [("1", 0, 0), ("1", 6.5, 0), ("2", 0, 4.5), ("2", 6.5, 4.5)],
        (0.25, -0.75, 6.25, 5.25),
    ),
}


@pytest.fixture
def layout_library(tmp_path) -> Library:
    cache = tmp_path / "layout-cache"
    for kicad_id, (pads, body) in LAYOUT_FOOTPRINTS.items():
        lib, name = kicad_id.split(":")
        path = cache / "kicad-footprints" / KICAD_TAG / f"{lib}.pretty" / f"{name}.kicad_mod"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(exact_mod(name, pads, body), encoding="utf-8")
    return Library(cache=cache, offline=True)
