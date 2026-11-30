"""netlist.toml: the parts and what connects to what.

    title = "Vail XIAO netlist"
    intro = "Markdown under the title of netlist.md."

    [codes]            # value codes: a code stands for its value wherever the value is used
    R1 = "10k"

    [[parts]]          # one part, or several of the same value with `refs`
    ref = "U1"
    value = "Seeed XIAO SAMD21"
    footprint = "xiao"
    notes = "on headers"

    [[parts]]
    refs = ["R1a", "R1b"]
    value = "10k"
    footprint = "axial-0.4in"

    [[parts]]          # a body that differs from the footprint's: a circle or a box, in mm
    ref = "BZ1"
    value = "buzzer"
    footprint = "buzzer-12mm"
    body = { circle = 9.25 }

    [[parts]]          # a part with no footprint lists its pins by name
    ref = "J1"
    value = "key jack, TRS"
    pins = ["tip", "ring", "sleeve"]
    offboard = true

    [[nets]]
    name = "DIT"
    pins = ["J1.tip", "U1.D1"]
    current = 1        # mA, optional
    notes = "..."

    [[sections]]       # free-form markdown, after the tables in netlist.md
    title = "Notes"
    text = "..."

`pins` on a part with a footprint is a table of friendly pin names, each to a pad: `pins = { E = "1", B = "2" }`.
`body` is a circle's diameter, `{ circle = 9.25 }`, or a box's width and height, `{ box = [6, 4] }`, in mm, seen from
the top with the part unturned. It sits on the center of the footprint's own body.
uglyboard only reads this file. It never writes it.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

REF = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")


@dataclass(frozen=True)
class Problem:
    file: str
    item: str
    message: str
    line: int | None = None

    def __str__(self) -> str:
        where = f"{self.file}:{self.line}" if self.line else self.file
        return f"{where}: {self.item}: {self.message}" if self.item else f"{where}: {self.message}"


@dataclass
class Part:
    ref: str
    value: str
    footprint: str | None
    # Pin names: from a `pins` list (no footprint), or friendly names to pads (with a footprint).
    pin_list: list[str] | None
    pin_map: dict[str, str]
    offboard: bool
    notes: str
    height: float | None
    line: int | None
    body: dict | None = None  # {"circle": d} or {"box": [w, h]}, mm


@dataclass
class PartEntry:
    """One `[[parts]]` table: one part, or several of the same value."""

    refs: list[str]
    value: str
    footprint: str | None
    offboard: bool
    notes: str
    line: int | None


@dataclass
class Net:
    name: str
    pins: list[str]
    current: float | None
    notes: str
    line: int | None


@dataclass
class Section:
    title: str
    text: str


@dataclass
class Netlist:
    file: str
    title: str = ""
    intro: str = ""
    codes: dict[str, str] = field(default_factory=dict)
    entries: list[PartEntry] = field(default_factory=list)
    parts: dict[str, Part] = field(default_factory=dict)
    nets: list[Net] = field(default_factory=list)
    sections: list[Section] = field(default_factory=list)

    def code_for(self, value: str) -> str | None:
        """The value code that stands for `value`, as "R1" for "10k", or None."""
        for code, v in self.codes.items():
            if v == value:
                return code
        return None


def split_pin(text: str) -> tuple[str, str] | None:
    """("U1", "D10") for "U1.D10". None when the text is not REF.pin."""
    ref, dot, pin = text.partition(".")
    if not dot or not REF.match(ref) or not pin or pin != pin.strip():
        return None
    return ref, pin


def _table_lines(text: str, name: str) -> list[int]:
    """The line of each `[[name]]` header, in order, so a problem can name the line of its table."""
    rx = re.compile(rf"^\s*\[\[\s*{name}\s*\]\]")
    return [i + 1 for i, line in enumerate(text.splitlines()) if rx.match(line)]


TOP_KEYS = {"title", "intro", "codes", "parts", "nets", "sections"}
PART_KEYS = {"ref", "refs", "value", "footprint", "pins", "offboard", "notes", "height", "body"}
NET_KEYS = {"name", "pins", "current", "notes"}
SECTION_KEYS = {"title", "text"}


def load(path: Path, label: str | None = None) -> tuple[Netlist | None, list[Problem]]:
    """Read and check the shape of a netlist file. Returns None in place of the netlist when the file cannot be
    read at all. `label` is how problems name the file."""
    file = label or path.name
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None, [Problem(file, "", "The file is missing.")]
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        m = re.search(r"\(at line (\d+), column \d+\)", str(e))
        msg = re.sub(r"\s*\(at line \d+, column \d+\)", "", str(e))
        return None, [Problem(file, "", f"The file is not valid TOML: {msg}.", int(m.group(1)) if m else None)]
    return parse(data, file, text)


def parse(data: dict, file: str, text: str = "") -> tuple[Netlist, list[Problem]]:
    """A Netlist from parsed TOML, with every problem in its shape."""
    nl = Netlist(file=file)
    problems: list[Problem] = []

    def bad(item: str, message: str, line: int | None = None) -> None:
        problems.append(Problem(file, item, message, line))

    for key in sorted(set(data) - TOP_KEYS):
        bad(key, f"{key} is not a netlist key. The keys are {', '.join(sorted(TOP_KEYS))}.")

    for key in ("title", "intro"):
        v = data.get(key, "")
        if isinstance(v, str):
            setattr(nl, key, v)
        else:
            bad(key, f"{key} must be text.")

    codes = data.get("codes", {})
    if isinstance(codes, dict):
        for code, value in codes.items():
            if isinstance(value, str):
                nl.codes[code] = value
            else:
                bad(f"codes.{code}", f'The value of code {code} must be text, as {code} = "10k".')
    else:
        bad("codes", 'codes must be a table, as [codes] with R1 = "10k" under it.')

    part_lines = _table_lines(text, "parts")
    parts = data.get("parts", [])
    if not isinstance(parts, list):
        bad("parts", "parts must be a list of [[parts]] tables.")
        parts = []
    for i, entry in enumerate(parts):
        line = part_lines[i] if i < len(part_lines) else None
        _part(nl, entry, i, line, bad)

    net_lines = _table_lines(text, "nets")
    nets = data.get("nets", [])
    if not isinstance(nets, list):
        bad("nets", "nets must be a list of [[nets]] tables.")
        nets = []
    seen_nets: dict[str, int | None] = {}
    for i, entry in enumerate(nets):
        line = net_lines[i] if i < len(net_lines) else None
        item = f"nets[{i + 1}]"
        if not isinstance(entry, dict):
            bad(item, "Each net must be a [[nets]] table.", line)
            continue
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            bad(item, 'The net has no name. Add name = "...".', line)
            continue
        item = f"net {name}"
        for key in sorted(set(entry) - NET_KEYS):
            bad(item, f"{key} is not a net key. The keys are {', '.join(sorted(NET_KEYS))}.", line)
        if name in seen_nets:
            bad(item, f"Two nets are named {name}. The other one is at line {seen_nets[name]}.", line)
            continue
        seen_nets[name] = line
        pins = entry.get("pins", [])
        if not isinstance(pins, list) or not all(isinstance(p, str) for p in pins):
            bad(item, 'pins must be a list of text, as pins = ["U1.D10", "R2a.1"].', line)
            pins = []
        current = entry.get("current")
        if current is not None and (isinstance(current, bool) or not isinstance(current, int | float) or current < 0):
            bad(item, "current must be a number of mA, as current = 3.", line)
            current = None
        notes = entry.get("notes", "")
        if not isinstance(notes, str):
            bad(item, "notes must be text.", line)
            notes = ""
        nl.nets.append(Net(name, list(pins), float(current) if current is not None else None, notes, line))

    sections = data.get("sections", [])
    if not isinstance(sections, list):
        bad("sections", "sections must be a list of [[sections]] tables.")
        sections = []
    for i, entry in enumerate(sections):
        item = f"sections[{i + 1}]"
        if not isinstance(entry, dict) or not isinstance(entry.get("title"), str):
            bad(item, "Each section needs a title.")
            continue
        for key in sorted(set(entry) - SECTION_KEYS):
            bad(item, f"{key} is not a section key. The keys are title and text.")
        body = entry.get("text", "")
        nl.sections.append(Section(entry["title"], body if isinstance(body, str) else ""))

    return nl, problems


def _part(nl: Netlist, entry: object, i: int, line: int | None, bad) -> None:
    item = f"parts[{i + 1}]"
    if not isinstance(entry, dict):
        bad(item, "Each part must be a [[parts]] table.", line)
        return
    if "ref" in entry and "refs" in entry:
        bad(item, "A part has ref or refs, not both.", line)
        return
    refs = [entry["ref"]] if "ref" in entry else entry.get("refs")
    if not isinstance(refs, list) or not refs or not all(isinstance(r, str) for r in refs):
        bad(item, 'The part has no ref. Add ref = "U1", or refs = ["R1a", "R1b"] for several.', line)
        return
    item = f"part {refs[0]}" if len(refs) == 1 else f"parts {', '.join(refs)}"
    for key in sorted(set(entry) - PART_KEYS):
        bad(item, f"{key} is not a part key. The keys are {', '.join(sorted(PART_KEYS))}.", line)

    value = entry.get("value")
    if not isinstance(value, str) or not value.strip():
        bad(item, 'The part has no value. Add value = "...", as value = "10k".', line)
        value = ""
    footprint = entry.get("footprint")
    if footprint is not None and not isinstance(footprint, str):
        bad(item, 'footprint must be text, as footprint = "to92".', line)
        footprint = None
    offboard = entry.get("offboard", False)
    if not isinstance(offboard, bool):
        bad(item, "offboard must be true or false.", line)
        offboard = False
    notes = entry.get("notes", "")
    if not isinstance(notes, str):
        bad(item, "notes must be text.", line)
        notes = ""
    height = entry.get("height")
    if height is not None and (isinstance(height, bool) or not isinstance(height, int | float) or height <= 0):
        bad(item, "height must be a number of mm above the board, as height = 8.", line)
        height = None

    body = _body(entry.get("body"))
    if body is False:
        bad(item, "body must be a circle or a box in mm, as body = { circle = 9.25 } or body = { box = [6, 4] }.", line)
        body = None

    pins = entry.get("pins")
    pin_list: list[str] | None = None
    pin_map: dict[str, str] = {}
    if isinstance(pins, list) and all(isinstance(p, str) for p in pins) and pins:
        if footprint:
            bad(
                item,
                "A part with a footprint takes its pins from the footprint. Give pins as a table of "
                'names to pads, as pins = { E = "1", B = "2", C = "3" }.',
                line,
            )
        pin_list = list(pins)
        dupes = sorted({p for p in pins if pins.count(p) > 1})
        if dupes:
            bad(item, f"The pins list has {', '.join(dupes)} more than once.", line)
    elif isinstance(pins, dict) and all(isinstance(v, str) for v in pins.values()):
        pin_map = dict(pins)
    elif pins is not None:
        bad(item, 'pins must be a list of names, as pins = ["tip", "ring"], or a table of names to pads.', line)

    if not footprint and pin_list is None:
        bad(
            item, 'The part has no footprint. Add footprint = "...", or list its pins, as pins = ["tip", "ring"].', line
        )

    good = []
    for ref in refs:
        if not REF.match(ref):
            bad(f"part {ref}", "A ref starts with a letter, then letters, digits, _ or -.", line)
        elif ref in nl.parts:
            bad(f"part {ref}", f"Two parts have the ref {ref}. The other one is at line {nl.parts[ref].line}.", line)
        else:
            nl.parts[ref] = Part(ref, value, footprint, pin_list, pin_map, offboard, notes, height, line, body)
            good.append(ref)
    if good:
        nl.entries.append(PartEntry(good, value, footprint, offboard, notes, line))


def _body(v) -> dict | None | bool:
    """A part's `body`, checked: {"circle": d} or {"box": [w, h]}. None when there is none, False when it is bad."""
    if v is None:
        return None

    def size(x) -> bool:
        return isinstance(x, int | float) and not isinstance(x, bool) and x > 0

    if isinstance(v, dict) and set(v) == {"circle"} and size(v["circle"]):
        return {"circle": float(v["circle"])}
    if isinstance(v, dict) and set(v) == {"box"} and isinstance(v["box"], list) and len(v["box"]) == 2:
        if all(size(x) for x in v["box"]):
            return {"box": [float(x) for x in v["box"]]}
    return False
