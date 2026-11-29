"""`uglyboard check`: problems in the netlist, and places where the drawing and the netlist disagree."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from uglyboard.footprints import BUILT_IN, FootprintError, Library, resolve
from uglyboard.kicad import Footprint
from uglyboard.netlist import Netlist, Part, Problem, split_pin


class Pins:
    """Which pin names each part has, from its footprint or its pins list. Footprints load once."""

    def __init__(self, nl: Netlist, library: Library):
        self.nl = nl
        self.library = library
        self.footprints: dict[str, Footprint | None] = {}
        self.problems: list[Problem] = []

    def footprint(self, part: Part) -> Footprint | None:
        name = part.footprint
        if not name:
            return None
        if name not in self.footprints:
            self.footprints[name] = None
            if resolve(name) is None:
                self.problems.append(
                    Problem(
                        self.nl.file, f"part {part.ref}", f"{name} is not a footprint name uglyboard knows.", part.line
                    )
                )
            else:
                try:
                    self.footprints[name] = self.library.get(name)
                except FootprintError as e:
                    self.problems.append(Problem(self.nl.file, f"part {part.ref}", f"{e}.", part.line))
        return self.footprints[name]

    def has(self, part: Part, pin: str) -> bool | None:
        """Whether the part has this pin. None when that cannot be told, as when its footprint did not load."""
        if part.pin_list is not None:
            return pin in part.pin_list
        if pin in part.pin_map:
            return True
        fp = self.footprint(part)
        return None if fp is None else fp.has_pin(pin)

    def canonical(self, ref: str, pin: str) -> str:
        """The pad a pin name stands for, so `D1.K` and `D1.1` are the same pin. Uses no download."""
        part = self.nl.parts.get(ref)
        if part is None:
            return f"{ref}.{pin}"
        if pin in part.pin_map:
            return f"{ref}.{part.pin_map[pin]}"
        found = resolve(part.footprint) if part.footprint else None
        if found:
            aliases = dict(found[1].aliases)
            if found[0] is None and part.footprint in BUILT_IN:  # a built-in footprint keeps its own aliases
                aliases = BUILT_IN[part.footprint]().aliases
            if pin in aliases:
                return f"{ref}.{aliases[pin]}"
        return f"{ref}.{pin}"


def check_netlist(nl: Netlist, pins: Pins) -> list[Problem]:
    """Unknown parts, pins a part does not have, a pin on two nets, and nets with one pin."""
    problems: list[Problem] = []

    for ref, part in nl.parts.items():
        fp = pins.footprint(part)
        if fp is not None:
            for name, pad in part.pin_map.items():
                if pad not in fp.pad_names:
                    problems.append(
                        Problem(
                            nl.file,
                            f"part {ref}",
                            f"Pin {name} is pad {pad}, but footprint {part.footprint} has no pad {pad}.",
                            part.line,
                        )
                    )

    where: dict[str, str] = {}  # canonical pin -> net name
    for net in nl.nets:
        item = f"net {net.name}"
        seen: set[str] = set()
        for text in net.pins:
            parsed = split_pin(text)
            if parsed is None:
                problems.append(
                    Problem(nl.file, item, f'"{text}" is not a part pin. Write it as REF.pin, as U1.D10.', net.line)
                )
                continue
            ref, pin = parsed
            part = nl.parts.get(ref)
            if part is None:
                problems.append(
                    Problem(nl.file, item, f"{text} names part {ref}, which is not in the netlist.", net.line)
                )
                continue
            if pins.has(part, pin) is False:
                problems.append(
                    Problem(
                        nl.file,
                        item,
                        f"{text} names pin {pin}, which part {ref} does not have.{_pin_hint(pins, part)}",
                        net.line,
                    )
                )
                continue
            key = pins.canonical(ref, pin)
            if key in seen:
                problems.append(Problem(nl.file, item, f"{text} is in this net twice.", net.line))
            elif key in where:
                problems.append(
                    Problem(
                        nl.file, item, f"{text} is also on net {where[key]}. A pin can be on one net only.", net.line
                    )
                )
            seen.add(key)
            where.setdefault(key, net.name)
        if len(net.pins) == 1:
            problems.append(Problem(nl.file, item, "The net has one pin, so it connects nothing.", net.line))
        elif not net.pins:
            problems.append(Problem(nl.file, item, "The net has no pins.", net.line))

    return pins.problems + problems


def _pin_hint(pins: Pins, part: Part) -> str:
    if part.pin_list is not None:
        names = part.pin_list
    else:
        fp = pins.footprint(part)
        names = sorted(set(part.pin_map) | (set(fp.aliases) | fp.pad_names if fp else set()), key=_natural)
    return f" Its pins are {', '.join(names)}." if names else ""


def _natural(s: str) -> tuple:
    return (0, int(s), "") if s.isdigit() else (1, 0, s)


# ---- the drawing ----------------------------------------------------------- #


@dataclass
class Group:
    """Points the drawing joins with wires, and the pins and nets on them."""

    pins: set[str] = field(default_factory=set)
    nets: set[str] = field(default_factory=set)


def drawn_groups(sheet) -> list[Group]:
    """What a sym.Sheet connects: wires join their own corners, any point a wire passes through (a pin, a dot,
    another wire's end), and points at the same place. Two wires that only cross are not joined."""

    def key(p):
        return (round(float(p[0]), 3), round(float(p[1]), 3))

    parent: dict = {}

    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        parent[find(a)] = find(b)

    segments = []
    points = set()
    for wire in sheet.wires:
        ks = [key(p) for p in wire]
        points.update(ks)
        for a, b in zip(ks, ks[1:], strict=False):
            union(a, b)
            segments.append((a, b))
        if ks:
            find(ks[0])
    points.update(key(p) for p in sheet.dots)
    points.update(key(p) for p, _, _ in sheet.anchors)

    for p in points:
        find(p)
        for a, b in segments:
            if _on_segment(p, a, b):
                union(p, a)

    groups: dict = defaultdict(Group)
    for p, kind, value in sheet.anchors:
        g = groups[find(key(p))]
        (g.pins if kind == "pin" else g.nets).add(value)
    return [g for g in groups.values() if len(g.pins) + len(g.nets) > 1]


def _on_segment(p, a, b) -> bool:
    (px, py), (ax, ay), (bx, by) = p, a, b
    if abs((bx - ax) * (py - ay) - (by - ay) * (px - ax)) > 1e-6:
        return False
    return min(ax, bx) - 1e-6 <= px <= max(ax, bx) + 1e-6 and min(ay, by) - 1e-6 <= py <= max(ay, by) + 1e-6


def check_drawing(nl: Netlist, pins: Pins, sheets: list[tuple[str, object]], file: str) -> list[Problem]:
    """Each connection the as-built drawing makes must be in the netlist. `sheets` is (sheet id, sym.Sheet)."""
    problems: list[Problem] = []
    net_of: dict[str, str] = {}
    for net in nl.nets:
        for text in net.pins:
            if parsed := split_pin(text):
                net_of.setdefault(pins.canonical(*parsed), net.name)
    net_names = {n.name for n in nl.nets}

    for sid, sheet in sheets:
        item = f"sheet {sid}"
        if not sheet.anchors:
            continue
        for g in drawn_groups(sheet):
            nets: set[str] = set()
            loose: list[str] = []
            for text in sorted(g.pins):
                parsed = split_pin(text)
                if parsed is None:
                    problems.append(Problem(file, item, f'"{text}" is not a part pin. Write it as REF.pin.'))
                    continue
                ref, pin = parsed
                part = nl.parts.get(ref)
                if part is None:
                    problems.append(
                        Problem(file, item, f"The drawing has {text}, but part {ref} is not in the netlist.")
                    )
                    continue
                if pins.has(part, pin) is False:
                    problems.append(Problem(file, item, f"The drawing has {text}, but part {ref} has no pin {pin}."))
                    continue
                net = net_of.get(pins.canonical(ref, pin))
                if net is None:
                    loose.append(text)
                else:
                    nets.add(net)
            for net in sorted(g.nets):
                if net not in net_names:
                    problems.append(Problem(file, item, f"The drawing names net {net}, which is not in the netlist."))
                else:
                    nets.add(net)
            members = ", ".join(sorted(g.pins | g.nets))
            for text in loose:
                problems.append(
                    Problem(
                        file,
                        item,
                        f"The drawing connects {text} to {_others(g, text)}, but {text} is on no net in the netlist.",
                    )
                )
            if len(nets) > 1:
                problems.append(
                    Problem(
                        file,
                        item,
                        f"The drawing joins nets {' and '.join(sorted(nets))}. The joined points are {members}.",
                    )
                )
    return problems


def _others(g: Group, text: str) -> str:
    return ", ".join(sorted((g.pins | g.nets) - {text}))
