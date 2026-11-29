"""The Vail XIAO schematics: one function per sheet, then the page around them.

Each part names its netlist ref and pins (`ref=`, `pins=`), so `uglyboard check` can compare the drawing with
netlist.toml. A port names the pin or net it stands for (`pin=`, `net=`).
"""

from uglyboard.schematic import Page, Panel, SheetSpec
from uglyboard.sym import Sheet


def buzzer(s, p1, p2, label="", side=None, ref=None):
    """Magnetic buzzer between p1 (+) and p2."""
    d = f'<rect class="{s.cls} box" x="-13" y="-9" width="26" height="18" rx="9"/>'
    cx, cy = s._two(p1, p2, 26, d, label, side)
    s.text(p1[0] + 8, p1[1] + 14, "+", "start", cls="t pin", size=10)
    if ref:
        s.anchor(p1, pin=f"{ref}.+")
        s.anchor(p2, pin=f"{ref}.-")
    return cx, cy


def pot_pins(s, top, bottom, wiper):
    """Pin numbers for a vertical pot used as a variable resistor: 3 at top (in circuit), 1 at bottom (tied to the
    wiper), 2 at the wiper."""
    (x, y1), (_, y2), (wx, wy) = top, bottom, wiper
    s.text(x + 5, y1 + 12, "3", "start", cls="t pin", size=9)
    s.text(x + 5, y2 - 3, "1", "start", cls="t pin", size=9)
    s.text(wx + 4, wy - 4, "2", "start", cls="t pin", size=9)


POT = ("3", "1", "2")  # top, bottom, wiper


def hookup():
    s = Sheet()
    left = ["D0", "D1", "D2", "D3", "D4", "D5", "D6"]
    right = ["5V", "GND", "3V3", "D10", "D9", "D8", "D7"]
    u1 = s.box(
        300, 30, 110, 172, "U1 XIAO SAMD21\n(top view, USB at the top)", left=left, right=right, pitch=22, ref="U1"
    )
    s.raw('<rect class="w box" x="340" y="18" width="30" height="12" rx="2"/>')
    uses_l = {
        "D0": ("DAH · J1 ring1", dict(pin="J1.ring1")),
        "D1": ("DIT / straight key · J1 tip", dict(pin="J1.tip")),
        "D2": ("radio dah → R2 1k → T3", dict(pin="R2c.1")),
        "D3": ("radio dit → R2 1k → T2", dict(pin="R2b.1")),
        "D4": ("free", {}),
        "D5": ("free", {}),
        "D6": ("dah touch pad TP2", dict(pin="TP2.pad")),
    }
    uses_r = {
        "5V": ("buzzer supply → 47Ω → VR1 → BZ1", dict(net="+5V")),
        "GND": ("ground (everything)", dict(net="GND")),
        "3V3": ("button ladder supply", dict(net="+3V3")),
        "D10": ("sidetone → R2 1k → J2", dict(pin="R2a.1")),
        "D9": ("straight key 2 (optional, not wired)", {}),
        "D8": ("button ladder input", dict(net="BTN")),
        "D7": ("dit touch pad TP1", dict(pin="TP1.pad")),
    }
    for n in left:
        x, y = u1[n]
        label, to = uses_l[n]
        s.wire((x, y), (x - 30, y))
        s.port(x - 30, y, label, "left", **to)
    for n in right:
        x, y = u1[n]
        label, to = uses_r[n]
        s.wire((x, y), (x + 30, y))
        s.port(x + 30, y, label, "right", **to)
    s.note(120, 270, "Firmware: Vail Adapter, Advanced PCB build (xad.uf2).")
    s.note(120, 286, "D0, D1 and D9 use internal pull-ups, so the key lines need no resistors.")
    return s


def inputs():
    s = Sheet()
    j1 = s.box(
        40, 30, 60, 98, "J1 key jack\n(TRRS board)", right=["tip", "ring1", "ring2", "sleeve"], pitch=22, ref="J1"
    )
    s.wire(j1["tip"], (260, j1["tip"][1]))
    s.port(260, j1["tip"][1], "U1 D1 (dit / straight key)", "right", pin="U1.D1")
    s.wire(j1["ring1"], (260, j1["ring1"][1]))
    s.port(260, j1["ring1"][1], "U1 D0 (dah)", "right", pin="U1.D0")
    s.wire(j1["ring2"], (140, j1["ring2"][1]), (140, j1["sleeve"][1]))
    s.dot(140, j1["sleeve"][1])
    s.wire(j1["sleeve"], (140, j1["sleeve"][1]), (140, j1["sleeve"][1] + 10))
    s.ground(140, j1["sleeve"][1] + 10)
    # touch pads
    tp1 = s.box(40, 170, 60, 30, "TP1 dit pad", right=["pad"], top=15, ref="TP1")
    s.wire(tp1["pad"], (260, tp1["pad"][1]))
    s.port(260, tp1["pad"][1], "U1 D7 (dit touch)", "right", pin="U1.D7")
    tp2 = s.box(40, 240, 60, 30, "TP2 dah pad", right=["pad"], top=15, ref="TP2")
    s.wire(tp2["pad"], (260, tp2["pad"][1]))
    s.port(260, tp2["pad"][1], "U1 D6 (dah touch)", "right", pin="U1.D6")
    s.note(
        -20,
        330,
        "Touch pads need no ground. Keep their leads short: long wires add capacitance and cause false touches.",
    )
    s.note(-20, 346, "A mono straight-key plug works in J1: the firmware notices the ring is shorted to the sleeve.")
    s.note(-20, 362, "A TRS plug touches ring2 with its sleeve. Ring2 is tied to ground for a second ground contact.")
    return s


def sidetone():
    s = Sheet()
    s.port(40, 80, "U1 D10\n(sidetone)", "left", pin="U1.D10")
    s.res((40, 80), (140, 80), "R2 1k", ref="R2a")
    j2 = s.box(
        230,
        60,
        200,
        60,
        "J2 headphones (switched)\nT and R tied at the jack",
        left=["T, R (both ears)", "sleeve"],
        right=["T′ or R′ (no plug)"],
        pitch=24,
        ref="J2",
        pins={"T, R (both ears)": ("tip", "ring"), "T′ or R′ (no plug)": "ring_sw"},
    )
    s.wire((140, 80), j2["T, R (both ears)"])
    # headphone volume: variable resistor in the sleeve return
    s.wire(j2["sleeve"], (200, j2["sleeve"][1]), (200, 130))
    w = s.pot((200, 130), (200, 200), "VR2 headphones\nB50k", side="left", wiper_side="right", ref="VR2", pins=POT)
    pot_pins(s, (200, 130), (200, 200), w)
    s.wire(w, (w[0], 200), (200, 200))
    s.dot(200, 200)
    s.wire((200, 200), (200, 214))
    s.ground(200, 214)
    # buzzer driver
    t = s.npn(520, 150, "T1\nPN2222A", ref="T1")
    s.wire(j2["T′ or R′ (no plug)"], (460, 80), (460, 150), t["B"])
    s.dot(460, 150)
    s.res((460, 150), (460, 220), "R1 10k", side="left", ref="R1a")
    s.ground(460, 220)
    s.ground(*t["E"])
    # supply, buzzer volume, buzzer and flyback diode
    x = t["C"][0]
    s.rail(x, -200, "+5V (U1 5V pin)", net="+5V")
    s.res((x, -200), (x, -130), "47Ω", side="left", ref="R47_a")
    w = s.pot((x, -130), (x, -50), "VR1 buzzer\nB10k, 0.5 W", side="left", wiper_side="right", ref="VR1", pins=POT)
    pot_pins(s, (x, -130), (x, -50), w)
    s.wire(w, (w[0], -40))
    s.dot(w[0], -40)
    s.wire((x, -50), (x, -40))
    s.dot(x, -40)
    s.dot(x, 40)
    buzzer(s, (x, -40), (x, 40), "BZ1 buzzer\n16.5Ω", side="left", ref="BZ1")
    s.wire((x, 40), t["C"])
    s.wire((x, -40), (x + 70, -40))
    s.wire((x, 40), (x + 70, 40))
    s.diode((x + 70, 40), (x + 70, -40), "D1\n1N4148", ref="D1")
    s.note(-60, 290, "No plug in: D10 reaches T1 through the T′ or R′ contact, and the buzzer sounds.")
    s.note(
        -60,
        306,
        "Headphones in: that contact opens, R1 holds T1 off, and the headphones get D10 through R2 (about 3 mA).",
    )
    s.note(-60, 322, "The buzzer runs from 5V through T1. At 16.5Ω it would pull far more current than D10 can give.")
    s.note(
        -60,
        338,
        "VR1 adds up to 10k to the buzzer (down about 44 dB). VR2 adds up to 50k to the headphones (down about 34 dB).",
    )
    s.note(-60, 354, "Pot pins seen from the front, shaft toward you, pins down: 1 left, 2 middle (wiper), 3 right.")
    s.note(-60, 370, "Pin 3 goes in the circuit and pin 1 is tied to the wiper, so clockwise is louder.")
    s.note(-60, 386, "VR2 is in the headphone return, so it never changes T1’s drive. Neither knob goes fully silent.")
    return s


def radio():
    s = Sheet()
    j3 = s.box(
        330, 20, 70, 98, "J3 radio jack\n(TRRS board)", left=["tip", "ring1", "ring2", "sleeve"], pitch=22, ref="J3"
    )
    for pin, lab, y, tn, rn in (("D3", "radio dit", 80, "T2", "R2b"), ("D2", "radio dah", 200, "T3", "R2c")):
        s.port(40, y, f"U1 {pin}\n({lab})", "left", pin=f"U1.{pin}")
        s.res((40, y), (130, y), "R2 1k", ref=rn)
        t = s.npn(156, y, f"{tn}\nPN2222A", ref=tn)
        s.ground(*t["E"])
        if tn == "T2":
            s.wire(t["C"], (164, j3["tip"][1]), j3["tip"])
        else:
            s.wire(t["C"], (164, 150), (280, 150), (280, j3["ring1"][1]), j3["ring1"])
    s.wire(j3["ring2"], (300, j3["ring2"][1]), (300, j3["sleeve"][1]))
    s.dot(300, j3["sleeve"][1])
    s.wire(j3["sleeve"], (300, j3["sleeve"][1]), (300, 136))
    s.ground(300, 136)
    s.note(-80, 280, "A high pin turns its transistor on, which pulls that jack contact to ground and keys the rig.")
    s.note(-80, 296, "That suits most modern rigs (RADIO_KEYING_ACTIVE_LOW false, the default).")
    s.note(-80, 312, "Not for tube rigs with a high or negative keying voltage: use a reed relay or an optocoupler.")
    s.note(
        -80,
        328,
        "Radio mode: 10 quick taps on the dah touch pad. Hold dah 5 s in radio mode to key everything on the tip.",
    )
    return s


def buttons():
    s = Sheet()
    s.port(20, 160, "U1 D8\n(button input)", "left", pin="U1.D8")
    s.wire((20, 160), (100, 160))
    s.rail(100, -40, "+3V3 (U1 3V3 pin)", net="+3V3")
    s.wire((100, -40), (340, -40))
    s.dot(220, -40)
    for i, x in enumerate((100, 220, 340)):
        s.dot(x, 160)
        s.res((x, 160), (x, 90), "20k", ref=f"R20k_{'abc'[i]}")
        s.button((x, 90), (x, -40), f"SW{i + 1}\nbutton {i + 1}", ref=f"SW{i + 1}")
    s.res((100, 160), (220, 160), "R1 10k", side="down", ref="R1b")
    s.res((220, 160), (340, 160), "R1 10k", side="down", ref="R1c")
    s.wire((340, 160), (430, 160))
    s.res((430, 160), (430, 240), "20k", ref="R20k_d")
    s.ground(430, 240)
    s.text(94, 152, "N0", "end", cls="t pin", size=9)
    s.text(214, 152, "N1", "end", cls="t pin", size=9)
    s.text(334, 152, "N2", "end", cls="t pin", size=9)
    s.note(
        -60,
        300,
        "Same R-2R ladder as the upstream button hat. Only the 2:1 ratio matters: a 20k can be two R1 10k in series.",
    )
    s.note(-60, 316, "With no button pressed, D8 reaches ground through the ladder, so D8 needs no other pull-down.")
    s.note(
        -60, 332, "D8 reads (out of 1023): none 0, button 3 512, button 2 614, button 1 683, 2+3 769, 1+3 820, 1+2 830."
    )
    return s


PAGE = Page(
    title="Vail XIAO Schematics",
    intro=(
        "A hand-built Vail Adapter on a Seeed XIAO SAMD21, running the Advanced PCB firmware: paddle and straight "
        "key, two touch pads, a buzzer with a switched headphone jack, and a two-line radio output, and the "
        "three-button ladder. Drawn from the netlist so the breadboard can move to proto board without tracing "
        "wires. Designators use the value codes (R1 = 10k, R2 = 1k)."
    ),
    markdown_intro=(
        "One sheet per circuit, drawn from [netlist.md](netlist.md). The same sheets, with the pin map and a parts "
        "list, are in [schematics.html](schematics.html) (open it in a browser). Where a change is proposed, the "
        "as-built sheet comes first, then the proposal; new parts are pink.\n\n"
        "Designators use the value codes (R1 = 10k, R2 = 1k), so a code appears wherever that value is used."
    ),
    sheets=[
        SheetSpec(
            "hookup",
            "XIAO hookup",
            hookup,
            parts="U1",
            nav="Hookup",
            text="Every XIAO pin and where it goes, laid out the way the board sits with the USB at the top. "
            "Use this to place parts on the proto board.",
        ),
        SheetSpec(
            "inputs",
            "Key jack and touch pads",
            inputs,
            parts="J1 · TP1 · TP2",
            nav="Key and touch",
            text="The paddle or straight key on J1, and the two touch pads.",
        ),
        SheetSpec(
            "sidetone",
            "Sidetone and headphones",
            sidetone,
            parts="J2 · T1 · BZ1",
            nav="Sidetone",
            text="D10 feeds the headphones through 1k. With no plug in, the jack’s switched contact turns on "
            "T1, which runs the buzzer from 5V. VR1 sets the buzzer volume and VR2 the headphone volume.",
        ),
        SheetSpec(
            "radio",
            "Radio output",
            radio,
            parts="J3 · T2 · T3",
            nav="Radio",
            text="Two transistors pull the radio jack’s tip (dit) and ring (dah) to ground. The rig’s own "
            "keyer works with this, or the adapter keys everything on the tip.",
        ),
        SheetSpec(
            "buttons",
            "Button ladder",
            buttons,
            parts="SW1–SW3",
            nav="Buttons",
            text="Three buttons on one analog pin. Each button connects its 20k leg to 3.3V, and the firmware "
            "tells them apart by the voltage on D8.",
        ),
    ],
    panels=[
        Panel(
            "pins",
            "XIAO pin map",
            nav="Pin map",
            text="Top view, USB at the top. Left and right are the two rows of pins.",
            columns=("Left", "Use", "Right", "Use"),
            code_columns=(0, 2),
            rows=[
                ("D0", "DAH, J1 ring1", "5V", "47Ω → VR1 → BZ1 +"),
                ("D1", "DIT or straight key, J1 tip", "GND", "ground"),
                ("D2", "radio dah → R2 1k → T3 base", "3V3", "button ladder supply"),
                ("D3", "radio dit → R2 1k → T2 base", "D10", "sidetone → R2 1k → J2"),
                ("D4", "free", "D9", "second straight key jack (optional, not wired)"),
                ("D5", "free", "D8", "button ladder input"),
                ("D6", "dah touch pad TP2", "D7", "dit touch pad TP1"),
            ],
        ),
    ],
    footer="Source: `netlist.toml`. Pins from the Vail Adapter `config.h` (Advanced_PCB). PN2222A pins, flat face "
    "toward you, legs down: E, B, C.",
)
