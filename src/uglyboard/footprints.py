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

from uglyboard.kicad import Footprint, Pad, SexprError, read_footprint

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


# Friendly names. `{n}` in a name stands for a pin count, as `header-1x7`.
FRIENDLY: dict[str, Friendly] = {
    "axial-0.3in": Friendly("Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal", height=2.5),
    "axial-0.4in": Friendly("Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal", height=2.5),
    "do35-0.3in": Friendly("Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal", aliases=(("K", "1"), ("A", "2"))),
    "to92": Friendly("Package_TO_SOT_THT:TO-92_Inline"),
    "tactile-6mm": Friendly("Button_Switch_THT:SW_PUSH_6mm"),
    "buzzer-12mm": Friendly("Buzzer_Beeper:Buzzer_12x9.5RM7.6", aliases=(("+", "1"), ("-", "2")), height=9.5),
    "pot-9mm": Friendly("Potentiometer_THT:Potentiometer_Alps_RK09K_Single_Vertical"),
    "header-1x{n}": Friendly("Connector_PinHeader_2.54mm:PinHeader_1x{n:02d}_P2.54mm_Vertical"),
    "socket-1x{n}": Friendly("Connector_PinSocket_2.54mm:PinSocket_1x{n:02d}_P2.54mm_Vertical"),
    "xiao": Friendly(None),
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
    return Footprint("XIAO", tuple(pads), (x0, y0, x0 + w, y0 + h), "through-hole")


BUILT_IN = {"xiao": _xiao}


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
        fp = replace(fp, aliases=dict(entry.aliases), height=entry.height)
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
