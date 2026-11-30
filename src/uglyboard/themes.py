"""The board's colors: four built-in themes, a project's own changes to one, and the contrast every color needs.

A theme names every color on the board drawing. "green-silver", "green-gold" and "cream-copper" are physical boards,
so they keep their colors in light and dark mode. "flat" follows the system, with a light and a dark set. The page
around the board follows the system in every theme.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from math import floor

DEFAULT = "green-silver"

# Every named color, in the groups the layout page shows them in, with the words the page uses for each.
GROUPS: dict[str, dict[str, str]] = {
    "Board": {
        "board": "Board",
        "board_edge": "Board edge",
        "pad": "Pad",
        "pad_edge": "Pad edge",
        "hole": "Hole",
    },
    "Parts": {
        "body": "Part body",
        "body_edge": "Part body edge",
        "body_outline": "Outline around a part",
        "ghost": "Part on the other side",
        "lead": "Part pin",
        "lead_outline": "Ring around a part pin",
    },
    "Wires": {
        "bare": "Bare wire and leg",
        "bare_outline": "Outline around a bare wire",
        "wire": "Insulated wire and jumper",
        "wire_outline": "Outline around an insulated wire",
        "blob": "Solder",
        "blob_edge": "Solder edge",
        "rat": "Connection still to wire",
        "rat_outline": "Outline around a connection still to wire",
    },
    "Labels": {
        "label": "Hole names on the edge",
        "chip": "Part name label",
        "chip_text": "Part name text and edge",
        "offb": "Off-board part label",
        "offb_text": "Off-board part text and edge",
    },
}
NAMES: dict[str, str] = {k: v for group in GROUPS.values() for k, v in group.items()}

# The page around the board, the same in every theme.
PAGE = {
    "light": {"page": "#ffffff", "page_text": "#1f2630"},
    "dark": {"page": "#0d1117", "page_text": "#dbe1e8"},
}
PAGE_NAMES = {"page": "Page", "page_text": "Page text"}

_PARTS_A = {"chip": "#ffffff", "chip_text": "#1f2630", "offb": "#fff5f9", "offb_text": "#7a0f45"}

# Each theme: its title on the page, how see-through a part body is, and its colors in light mode, then in dark mode
# when they differ.
THEMES: dict[str, dict] = {
    "green-silver": {
        "title": "Green & silver",
        "opacity": 0.55,
        "light": {
            "board": "#1d6b35",
            "board_edge": "#0f3d1e",
            "pad": "#c7ccd2",
            "pad_edge": "#8c939b",
            "hole": "#15181b",
            "body": "#ffffff",
            "body_edge": "#f7faf8",
            "body_outline": "#0b1f12",
            "ghost": "#eaf5ec",
            "lead": "#0b1f12",
            "lead_outline": "#f4f6f8",
            "bare": "#c9ced4",
            "bare_outline": "#0b1f12",
            "wire": "#f4f6f8",
            "wire_outline": "#0b1f12",
            "blob": "#b0b6bd",
            "blob_edge": "#0b1f12",
            "rat": "#ffc83d",
            "rat_outline": "#1a1206",
            "label": "#eaf5ec",
            **_PARTS_A,
        },
    },
    "green-gold": {
        "title": "Green & gold",
        "opacity": 0.5,
        "light": {
            "board": "#14512a",
            "board_edge": "#0a2c16",
            "pad": "#d9b45a",
            "pad_edge": "#9c7a26",
            "hole": "#15181b",
            "body": "#ffffff",
            "body_edge": "#f7faf8",
            "body_outline": "#08170d",
            "ghost": "#eef6ef",
            "lead": "#08170d",
            "lead_outline": "#f4f6f8",
            "bare": "#c9ced4",
            "bare_outline": "#08170d",
            "wire": "#f4f6f8",
            "wire_outline": "#08170d",
            "blob": "#9aa1a9",
            "blob_edge": "#08170d",
            "rat": "#7fd0ff",
            "rat_outline": "#06121a",
            "label": "#eef6ef",
            **_PARTS_A,
        },
    },
    "cream-copper": {
        "title": "Cream & copper",
        "opacity": 0.6,
        "light": {
            "board": "#efe4c2",
            "board_edge": "#8a7a4a",
            "pad": "#d29a45",
            "pad_edge": "#a86f25",
            "hole": "#2b2520",
            "body": "#f6f3ea",
            "body_edge": "#1f2630",
            "body_outline": "#efe4c2",
            "ghost": "#4a3a17",
            "lead": "#1f2630",
            "lead_outline": "#efe4c2",
            "bare": "#8e959d",
            "bare_outline": "#2b2f35",
            "wire": "#3a4048",
            "wire_outline": "#efe4c2",
            "blob": "#c7ccd2",
            "blob_edge": "#3a4048",
            "rat": "#7a0f45",
            "rat_outline": "#efe4c2",
            "label": "#4a3a17",
            **_PARTS_A,
        },
    },
    "flat": {
        "title": "Flat",
        "opacity": 0.7,
        "light": {
            "board": "#ffffff",
            "board_edge": "#9aa3ad",
            "pad": "#ffffff",
            "pad_edge": "#8d96a1",
            "hole": "#c3c9d0",
            "body": "#e8eef6",
            "body_edge": "#1f2630",
            "body_outline": "#ffffff",
            "ghost": "#4b5563",
            "lead": "#1f2630",
            "lead_outline": "#ffffff",
            "bare": "#7d8692",
            "bare_outline": "#ffffff",
            "wire": "#1f2630",
            "wire_outline": "#ffffff",
            "blob": "#b8bfc7",
            "blob_edge": "#1f2630",
            "rat": "#c2185b",
            "rat_outline": "#ffffff",
            "label": "#4b5563",
            "chip": "#ffffff",
            "chip_text": "#1f2630",
            "offb": "#fff5f9",
            "offb_text": "#7a0f45",
        },
        "dark": {
            "board": "#161b22",
            "board_edge": "#4b5563",
            "pad": "#161b22",
            "pad_edge": "#6b7685",
            "hole": "#2d3440",
            "body": "#2a3340",
            "body_edge": "#dbe1e8",
            "body_outline": "#161b22",
            "ghost": "#aeb7c2",
            "lead": "#dbe1e8",
            "lead_outline": "#161b22",
            "bare": "#aeb7c2",
            "bare_outline": "#161b22",
            "wire": "#dbe1e8",
            "wire_outline": "#161b22",
            "blob": "#6b7685",
            "blob_edge": "#dbe1e8",
            "rat": "#f06a9b",
            "rat_outline": "#161b22",
            "label": "#aeb7c2",
            "chip": "#2a3340",
            "chip_text": "#dbe1e8",
            "offb": "#3a1626",
            "offb_text": "#f06a9b",
        },
    },
}

# What shows through a part body at its worst, as more things a color must read against.
THROUGH = {"body_over_pad": "pad", "body_over_hole": "hole", "body_over_board": "board"}
THROUGH_NAMES = {
    "body_over_pad": "Part body over a pad",
    "body_over_hole": "Part body over a hole",
    "body_over_board": "Part body over the board",
}

# What must read against what: (foreground, background, "text" or "line", outline or None). Text needs 4.5:1 (WCAG).
# A line needs 3:1. A line with an outline passes when its color or its outline reaches 3:1 against what is under it,
# and its color reaches 3:1 against its outline. A filled shape with an edge counts as a line with an outline.
PAIRS: list[tuple[str, str, str, str | None]] = [
    ("label", "board", "text", None),
    ("chip_text", "chip", "text", None),
    ("offb_text", "offb", "text", None),
    ("page_text", "page", "text", None),
    *[("wire", u, "line", "wire_outline") for u in ("board", "pad")],
    *[("bare", u, "line", "bare_outline") for u in ("board", "pad")],
    *[("rat", u, "line", "rat_outline") for u in ("board", "pad")],
    *[("ghost", u, "line", "body_outline") for u in ("board", "pad")],
    *[("body_edge", u, "line", "body_outline") for u in ("board", "pad", "page")],
    *[("lead", u, "line", "lead_outline") for u in ("pad", "hole", *THROUGH)],
    *[("blob", u, "line", "blob_edge") for u in ("board", "pad")],
    *[("chip", u, "line", "chip_text") for u in ("board", "pad")],
    *[("offb", u, "line", "offb_text") for u in ("board", "pad")],
]
NEEDS = {"text": 4.5, "line": 3.0}

HEX = re.compile(r"#[0-9a-fA-F]{6}")


def blend(top: str, under: str, alpha: float) -> str:
    """The color `top` makes at `alpha` over `under`."""
    a, b = (int(top[i : i + 2], 16) for i in (1, 3, 5)), (int(under[i : i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(alpha * x + (1 - alpha) * y):02x}" for x, y in zip(a, b, strict=True))


def contrast(a: str, b: str) -> float:
    """The WCAG 2 contrast ratio of two #rrggbb colors, from 1 to 21."""

    def lum(c: str) -> float:
        out = []
        for i in (1, 3, 5):
            v = int(c[i : i + 2], 16) / 255
            out.append(v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4)
        return 0.2126 * out[0] + 0.7152 * out[1] + 0.0722 * out[2]

    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@dataclass(frozen=True)
class Low:
    """A pair of colors below the contrast it needs."""

    fg: str
    under: str
    ratio: float
    need: float

    def __str__(self) -> str:
        names = {**NAMES, **PAGE_NAMES, **THROUGH_NAMES}
        shown = floor(self.ratio * 10) / 10  # rounded down, so a ratio just under the need never reads as the need
        return f"{names[self.fg]} on the {names[self.under].lower()}: {shown:.1f}:1. It needs {self.need:g}:1."


def low_pairs(colors: dict[str, str], opacity: float, mode: str) -> list[Low]:
    """Every pair below its contrast in one mode, "light" or "dark"."""
    c = {**colors, **PAGE[mode]}
    for through, under in THROUGH.items():
        c[through] = blend(c["body"], c[under], opacity)
    out: list[Low] = []
    seen: set[tuple[str, str]] = set()
    for fg, under, kind, outline in PAIRS:
        need = NEEDS[kind]
        best = max(contrast(c[fg], c[under]), contrast(c[outline], c[under]) if outline else 0)
        if best < need:
            out.append(Low(fg, under, best, need))
        if outline and (fg, outline) not in seen:
            seen.add((fg, outline))
            if contrast(c[fg], c[outline]) < need:
                out.append(Low(fg, outline, contrast(c[fg], c[outline]), need))
    return out


@dataclass(frozen=True)
class Theme:
    """A theme with a project's changes on top: its colors in light and dark mode."""

    name: str
    light: dict[str, str]
    dark: dict[str, str]
    opacity: float
    changes: dict[str, str] = field(default_factory=dict)

    def low(self) -> list[str]:
        """Every pair below its contrast, in words, with the mode when only one mode has it."""
        by_mode = {m: [str(x) for x in low_pairs(getattr(self, m), self.opacity, m)] for m in ("light", "dark")}
        out = [x for x in by_mode["light"] if x in by_mode["dark"]]
        for m in ("light", "dark"):
            out += [f"In {m} mode: {x}" for x in by_mode[m] if x not in out]
        return out


def theme(name: str = DEFAULT, changes: dict[str, str] | None = None) -> Theme:
    """A built-in theme, with `changes` on top in both modes. The names and values must be good: see `read`."""
    t = THEMES[name]
    changes = changes or {}
    return Theme(name, {**t["light"], **changes}, {**t.get("dark", t["light"]), **changes}, t["opacity"], changes)


def read(config: dict) -> tuple[Theme, list[str]]:
    """The theme that `[tool.uglyboard]` in pyproject.toml asks for, and a message for each bad setting in it."""
    problems: list[str] = []
    name = config.get("theme", DEFAULT)
    if name not in THEMES:
        problems.append(f"theme: {name} is not a theme. The themes are {', '.join(THEMES)}.")
        name = DEFAULT
    given = config.get("colors", {})
    if not isinstance(given, dict):
        problems.append('colors: colors must be a table, as [tool.uglyboard.colors] with board = "#1d6b35".')
        given = {}
    changes: dict[str, str] = {}
    for key, value in given.items():
        if key not in NAMES:
            problems.append(f"colors: {key} is not a color name. The names are {', '.join(NAMES)}.")
        elif not (isinstance(value, str) and HEX.fullmatch(value)):
            problems.append(f'colors: {key} must be a color as "#rrggbb", such as "#1d6b35".')
        else:
            changes[key] = value.lower()
    return theme(name, changes), problems
