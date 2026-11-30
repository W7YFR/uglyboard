"""Footprints: friendly names, KiCad downloads and the cache.

A part's `footprint` is a friendly name from `FRIENDLY` (`to92`, `header-1x7`), or a KiCad ID
(`Package_TO_SOT_THT:TO-92_Inline`). KiCad footprints come from one pinned release of KiCad's library and are kept
in a cache folder, so each is downloaded once. A few parts KiCad does not have are built in (`BUILT_IN`).
"""

from __future__ import annotations

import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, replace
from pathlib import Path

from uglyboard.kicad import Footprint, Pad, SexprError, Shape, read_footprint

# The KiCad library release the footprints come from. Change it on purpose: a new release can move pads.
KICAD_TAG = "10.0.8"
# The shape a tag must have before it goes into the download URL and the cache path.
TAG_SHAPE = re.compile(r"[0-9]+(\.[0-9]+){1,3}")
KICAD_URL = "https://gitlab.com/kicad/libraries/kicad-footprints/-/raw/{tag}/{lib}.pretty/{name}.kicad_mod"
TIMEOUT = 30  # seconds
MAX_SIZE = 1_000_000  # bytes. A footprint is a few kB.

KICAD_ID = re.compile(r"^[A-Za-z0-9_.+-]+:[A-Za-z0-9_.,+-]+$")


@dataclass(frozen=True)
class Friendly:
    kicad_id: str | None  # None for a built-in footprint
    aliases: tuple[tuple[str, str], ...] = ()
    height: float | None = None  # mm above the board, where the footprint name gives it
    holes: tuple[tuple[int, int], ...] | None = None  # see Footprint.holes


# Friendly names. `{n}` in a name stands for a pin count, as `header-1x7`.
FRIENDLY: dict[str, Friendly] = {
    "axial-0.3in": Friendly("Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal", height=2.5),
    "axial-0.4in": Friendly("Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal", height=2.5),
    "do35-0.3in": Friendly("Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal", aliases=(("K", "1"), ("A", "2"))),
    # On perfboard, a TO-92's legs spread from 1.27 mm to three holes in a row.
    "to92": Friendly("Package_TO_SOT_THT:TO-92_Inline", holes=((0, 0), (1, 0), (2, 0)), height=5.0),
    # A 6 mm button's legs, 6.5 × 4.5 mm apart, bend to 3 × 2 holes.
    "tactile-6mm": Friendly("Button_Switch_THT:SW_PUSH_6mm", holes=((0, 0), (3, 0), (0, 2), (3, 2)), height=5.0),
    # A 3386 trimmer, vertical, top adjust. Pins 1 and 3 two holes apart, the wiper (2) one hole to the side.
    "trimmer-3386": Friendly("Potentiometer_THT:Potentiometer_Bourns_3386P_Vertical", height=4.95),
    "buzzer-12mm": Friendly("Buzzer_Beeper:Buzzer_12x9.5RM7.6", aliases=(("+", "1"), ("-", "2")), height=9.5),
    "pot-9mm": Friendly("Potentiometer_THT:Potentiometer_Alps_RK09K_Single_Vertical"),
    "header-1x{n}": Friendly("Connector_PinHeader_2.54mm:PinHeader_1x{n:02d}_P2.54mm_Vertical"),
    "socket-1x{n}": Friendly("Connector_PinSocket_2.54mm:PinSocket_1x{n:02d}_P2.54mm_Vertical"),
    "xiao": Friendly(None),
    "trrs-breakout": Friendly(None),
    "smartcool-jack": Friendly(None),
}


def _xiao() -> Footprint:
    """A Seeed XIAO on two rows of 7 pins, 2.54 mm apart, top view with the USB at the top.

    The pad names are the pin names printed on the board. The left row runs D0 to D6 from the top. The right row
    runs 5V, GND, 3V3, D10, D9, D8, D7 from the top. The rows are 15.24 mm apart, and the board is 17.8 × 21 mm."""
    pitch, rows = 2.54, 15.24
    left = ["D0", "D1", "D2", "D3", "D4", "D5", "D6"]
    right = ["5V", "GND", "3V3", "D10", "D9", "D8", "D7"]
    pads = [Pad(n, 0.0, i * pitch, 1.7, 1.7, 1.0) for i, n in enumerate(left)]
    pads += [Pad(n, rows, i * pitch, 1.7, 1.7, 1.0) for i, n in enumerate(right)]
    w, h = 17.8, 21.0
    x0, y0 = (rows - w) / 2, (6 * pitch - h) / 2
    # The USB-C socket, 9 mm wide, at the top edge, standing 1.5 mm past it.
    usb = _rect(rows / 2 - 4.5, y0 - 1.5, rows / 2 + 4.5, y0 + 6.0)
    return Footprint("XIAO", tuple(pads), (x0, y0, x0 + w, y0 + h), "through-hole", **_boxed(x0, y0, w, h, usb))


def _rect(x0: float, y0: float, x1: float, y1: float) -> tuple[tuple[float, float], ...]:
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))


def _boxed(x0: float, y0: float, w: float, h: float, *marks) -> dict:
    """A built-in footprint's shape, a box, and its marks."""
    return {"shape": Shape(points=_rect(x0, y0, x0 + w, y0 + h)[:4]), "marks": marks}


def _trrs_breakout() -> Footprint:
    """A red TRRS 3.5 mm jack breakout board, standing on a 1 × 4 header with its pins down into the board.

    Pads, in a row from pad "sleeve": sleeve, ring2, ring1, tip. The board is 12 × 17 mm. The header is centered
    across the 12 mm width, with its pin row 1.27 mm in from one 12 mm end. The jack sits at the other end, with its
    barrel across the board, parallel to the header row. The plug goes in from the 17 mm edge on the sleeve side,
    at the end away from the header. The jack is 6 mm wide, and its far side is about 1.5 mm in from the far end.
    The jack runs about the width of the board, and its opening stands about 1 mm past the edge. The 1.5 mm and the
    length are estimates from photos, not measurements."""
    pitch = 2.54
    pads = tuple(Pad(n, i * pitch, 0.0, 1.7, 1.7, 1.0) for i, n in enumerate(("sleeve", "ring2", "ring1", "tip")))
    x0 = (3 * pitch - 12.0) / 2
    far = 15.73
    # The jack: from 1 mm past the sleeve-side edge across to 1 mm short of the other edge, 6 mm wide, 1.5 mm in
    # from the far end.
    jack = _rect(x0 - 1.0, far - 7.5, x0 + 11.0, far - 1.5)
    return Footprint(
        "TRRS breakout",
        pads,
        (x0, -1.27, x0 + 12.0, 15.73),
        "through-hole",
        height=16.0,
        **_boxed(x0, -1.27, 12.0, 17.0, jack),
    )


def _smartcool_jack() -> Footprint:
    """A SmartCool switched 3.5 mm jack breakout, standing on a 1 × 5 header with its pins down into the board.

    Header pins 1 to 5: sleeve, ring, ring switch (R′), tip switch (T′), tip. The board is 25 × 16 mm. The header
    runs along one 16 mm side, pin 1 3.52 mm from the end, pins 2.54 mm apart. The pin column is about 2 mm in from
    that side: the 2 mm is an estimate, not a measurement. The jack's opening is drawn at the far 16 mm side, also an
    estimate."""
    pitch = 2.54
    pads = tuple(Pad(str(i + 1), i * pitch, 0.0, 1.7, 1.7, 1.0) for i in range(5))
    aliases = {"sleeve": "1", "ring": "2", "ring_sw": "3", "tip_sw": "4", "tip": "5"}
    x0, y0 = -3.52, -2.0
    jack = _rect(x0 + 5.0, y0 + 13.0, x0 + 11.0, y0 + 26.0)
    return Footprint(
        "SmartCool jack",
        pads,
        (x0, y0, x0 + 16.0, y0 + 25.0),
        "through-hole",
        height=16.0,
        aliases=aliases,
        **_boxed(x0, y0, 16.0, 25.0, jack),
    )


BUILT_IN = {"xiao": _xiao, "trrs-breakout": _trrs_breakout, "smartcool-jack": _smartcool_jack}


class FootprintError(Exception):
    pass


def resolve(name: str) -> tuple[str | None, Friendly] | None:
    """The KiCad ID and table entry a footprint name stands for, or None when the name means nothing.

    A built-in footprint has no KiCad ID. A KiCad ID given directly has an empty entry."""
    if name in FRIENDLY:
        entry = FRIENDLY[name]
        return entry.kicad_id, entry
    for pattern, entry in FRIENDLY.items():
        if "{n}" not in pattern:
            continue
        m = re.fullmatch(re.escape(pattern).replace(r"\{n\}", r"(\d+)"), name)
        if m and 1 <= int(m.group(1)) <= 40 and entry.kicad_id:
            return entry.kicad_id.format(n=int(m.group(1))), entry
    if KICAD_ID.match(name):
        return name, Friendly(name)
    return None


def cache_dir() -> Path:
    """Where downloaded footprints are kept: $UGLYBOARD_CACHE, else $XDG_CACHE_HOME/uglyboard, else
    ~/.cache/uglyboard."""
    if env := os.environ.get("UGLYBOARD_CACHE"):
        return Path(env)
    base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base) / "uglyboard"


class Library:
    """Footprints by name, read once per run. Downloads what the cache does not have."""

    def __init__(self, cache: Path | None = None, offline: bool = False):
        self.cache = cache or cache_dir()
        self.offline = offline
        self._seen: dict[str, Footprint] = {}

    def get(self, name: str) -> Footprint:
        if name in self._seen:
            return self._seen[name]
        found = resolve(name)
        if found is None:
            raise FootprintError(f"{name} is not a footprint name uglyboard knows")
        kicad_id, entry = found
        if kicad_id is None:
            fp = BUILT_IN[name]()
        else:
            path = self._path(kicad_id)
            try:
                fp = read_footprint(path.read_text(encoding="utf-8"), kicad_id)
            except SexprError as e:
                raise FootprintError(
                    f"{kicad_id} in the cache cannot be read ({e}). Delete {path} to download it again."
                ) from e
        fp = replace(
            fp,
            aliases=dict(entry.aliases) or fp.aliases,
            height=entry.height if entry.height is not None else fp.height,
            holes=entry.holes or fp.holes,
        )
        self._seen[name] = fp
        return fp

    def _path(self, kicad_id: str) -> Path:
        if not TAG_SHAPE.fullmatch(KICAD_TAG):
            raise FootprintError("KICAD_TAG must be a KiCad release number such as 10.0.8")
        lib, name = kicad_id.split(":", 1)
        path = self.cache / "kicad-footprints" / KICAD_TAG / f"{lib}.pretty" / f"{name}.kicad_mod"
        if not path.exists():
            if self.offline:
                raise FootprintError(f"{kicad_id} is not in the cache, and downloads are off")
            url = KICAD_URL.format(tag=KICAD_TAG, lib=lib, name=name)
            try:
                with urllib.request.urlopen(url, timeout=TIMEOUT) as r:
                    data = r.read(MAX_SIZE + 1)
                if len(data) > MAX_SIZE:
                    raise FootprintError(
                        f"{kicad_id} is larger than 1 MB, so it was not saved. A footprint is a few kB"
                    )
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    raise FootprintError(f"KiCad {KICAD_TAG} has no footprint {kicad_id}") from e
                raise FootprintError(f"{kicad_id} could not be downloaded: {e}") from e
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                raise FootprintError(f"{kicad_id} could not be downloaded: {e}") from e
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(path)
        return path
