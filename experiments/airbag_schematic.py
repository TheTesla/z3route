"""KiCad schematic of the airbag demo board, from the same PARTS table as the PCB.

Parts are grouped by function; pins are joined by global labels and power
symbols.  Symbol uuids equal the footprint paths on the board, so KiCad can
check the board against the schematic.
"""
import airbag_board as ab
from airbag_board import PARTS, uid

G = 2.54
PINS = {
    "U1": {i + 1: n or f"GPIO{i + 1}" for i, n in enumerate(PARTS["U1"][2])},
    "U2": dict(enumerate(["CS", "SCK", "MISO", "MOSI", "SAFE", "FIRE", "VDD", "GND", "NC1", "NC2", "NC3", "VER", "VER", "GND", "GND",
                          "SQ4-", "SQ4+", "GND", "SQ3-", "SQ3+", "VER", "VER", "SQ2-", "SQ2+", "GND", "SQ1-", "SQ1+", "GND"], 1)),
    "U3": dict(enumerate(["TXD", "GND", "VCC", "RXD", "NC", "CANL", "CANH", "STB"], 1)),
    "U4": dict(enumerate(["VIN", "GND", "EN", "FB", "SW", "NC"], 1)),
    "U5": dict(enumerate(["SW", "GND", "FB", "EN", "VIN", "NC"], 1)),
    "U6": dict(enumerate(["CS", "SCK", "MISO", "MOSI", "INT", "GND", "GND", "VDD"], 1)),
    "U7": dict(enumerate(["WDI", "GND", "RESET"], 1)),
    "J1": dict(enumerate(["VBAT", "CANH", "CANL", "GND"], 1)),
    "J2": dict(enumerate(["SQ4-", "SQ4+", "SQ3-", "SQ3+", "SQ2-", "SQ2+", "SQ1-", "SQ1+"], 1)),
}
SUPPLY = {"GND", "V33", "VER", "VIN"}
# group: (title, x, y, width, height) in mm; ref: (x, y)
GROUPS = [("Eingang, Verpolschutz, Boost 25 V, Energiereserve", 12, 12, 176, 88), ("Buck 3,3 V", 12, 104, 176, 60),
          ("Mikrocontroller, Quarz, Watchdog", 192, 12, 116, 152), ("CAN", 312, 12, 96, 70), ("Beschleunigungssensor", 312, 86, 96, 78),
          ("Zuendkreise", 12, 168, 280, 116), ("Crash-LED", 312, 168, 96, 56)]
POS = {"J1": (42, 44), "D1": (72, 30), "C1": (78, 48), "L1": (108, 30), "U5": (114, 56), "D2": (145, 30), "R1": (150, 50), "R2": (150, 66),
       "C2": (150, 81), "U4": (45, 130), "L2": (85, 120), "C3": (120, 120), "R3": (120, 136), "R4": (120, 150),
       "U1": (250, 68), "Y1": (214, 126), "C4": (214, 140), "C5": (214, 154), "C6": (252, 126), "C7": (252, 140), "C8": (252, 154),
       "U7": (288, 130), "R6": (288, 154), "U3": (360, 36), "R5": (340, 66), "C10": (380, 66), "U6": (360, 116),
       "U2": (100, 222), "J2": (200, 215), "C9": (250, 215), "D3": (380, 195), "R7": (340, 195)}
snap = lambda v: round(v / 1.27) * 1.27
f = lambda v: f"{v:.4f}".rstrip("0").rstrip(".")
FONT = "(effects (font (size 1.27 1.27)))"
SMALL = "(effects (font (size 1 1)))"


def body(ref):
    """(graphics, [(number, name, x, y, angle, type)]) with y up, as in KiCad symbols."""
    nets = dict(zip(PARTS[ref][0], PARTS[ref][2]))
    if ref in PINS:
        n = len(nets)
        left = n if ref[0] == "J" else (n + 1) // 2
        rows, half = max(left, n - left), 10.16 if ref != "U1" else 12.7
        top, out = snap((rows - 1) / 2 * G), []
        for k, num in enumerate(nets):
            typ = "no_connect" if not nets[num] else "power_in" if ref[0] == "U" and nets[num] in SUPPLY else "passive"
            nm = PINS[ref][int(num)]
            if k < left:
                out.append((num, nm, -half - G, top - G * k, 0, typ))
            else:
                out.append((num, nm, half + G, top - G * (rows - 1) + G * (k - left), 180, typ))
        g = f'(rectangle (start {f(-half)} {f(top + G)}) (end {f(half)} {f(top - G * rows)}) (stroke (width 0.254) (type default)) (fill (type background)))'
        return g, out, top + G
    line = lambda *p: "(polyline (pts " + " ".join(f"(xy {x} {y})" for x, y in p) + ") (stroke (width 0.254) (type default)) (fill (type none)))"
    rect = lambda x, y, u, v: f"(rectangle (start {x} {y}) (end {u} {v}) (stroke (width 0.254) (type default)) (fill (type none)))"
    lead = line((-2.54, 0), (-0.635, 0)) + line((0.635, 0), (2.54, 0))
    if ref[0] == "R":
        g = rect(-2.54, -1.016, 2.54, 1.016)
    elif ref[0] == "C":
        g = lead + line((-.635, -2), (-.635, 2)) + line((.635, -2), (.635, 2)) + (line((-2, 1.2), (-2, 2.2)) + line((-2.5, 1.7), (-1.5, 1.7)) if ref == "C2" else "")
    elif ref[0] == "L":
        g = "".join(f"(arc (start {x} 0) (mid {x + .635} 0.635) (end {x + 1.27} 0) (stroke (width 0.254) (type default)) (fill (type none)))" for x in (-2.54, -1.27, 0, 1.27))
    elif ref[0] == "Y":
        g = lead.replace("0.635", "1.27") + line((-1.27, -1.5), (-1.27, 1.5)) + line((1.27, -1.5), (1.27, 1.5)) + rect(-.6, -1.8, .6, 1.8)
    else:                                                    # pin 1 = cathode for D1/D2, anode for the LED
        s = 1 if ref == "D3" else -1
        g = line((-2.54, 0), (2.54, 0)) + line((-1.27 * s, 1.27), (-1.27 * s, -1.27), (1.27 * s, 0), (-1.27 * s, 1.27)) + line((1.27 * s, 1.27), (1.27 * s, -1.27))
        if ref == "D3":
            g += line((0, 1.8), (1, 2.8)) + line((1, 1.8), (2, 2.8))
    names = {"D1": "KA", "D2": "KA", "D3": "AK"}.get(ref, "12")
    return g, [("1", names[0], -5.08, 0, 0, "passive"), ("2", names[1], 5.08, 0, 180, "passive")], 2.54


def symbol_name(ref):
    return {"C2": "C_Polarized", "D3": "LED"}.get(ref) or {"R": "R", "C": "C", "L": "L", "D": "D", "Y": "Crystal"}.get(ref[0]) or \
        {"U1": "MCU_LQFP48", "U2": "Squib_Driver", "U3": "CAN_Transceiver", "U4": "Buck", "U5": "Boost", "U6": "Accelerometer",
         "U7": "Watchdog", "J1": "Conn_4", "J2": "Conn_8"}[ref]


def lib_symbol(ref, prefix=""):
    name, (g, pins, top) = symbol_name(ref), body(ref)
    hide = "" if ref in PINS else " hide"
    length = G
    o = [f'(symbol "{prefix}{name}" (pin_names (offset 1.016){hide}) (exclude_from_sim no) (in_bom yes) (on_board yes)',
         f'(property "Reference" "{ref[0]}" (at 0 {f(top + 1.27)} 0) {FONT})', f'(property "Value" "{name}" (at 0 {f(-top - 1.27)} 0) {FONT})',
         f'(property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))',
         f'(property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))',
         f'(property "Description" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))', f'(symbol "{name}_0_1" {g})', f'(symbol "{name}_1_1"']
    for num, nm, x, y, ang, typ in pins:
        o.append(f'(pin {typ} line (at {f(x)} {f(y)} {ang}) (length {length}) (name "{nm}" {SMALL}) (number "{num}" {SMALL}))')
    return "\n".join(o) + "))"


def power_symbol(net, prefix=""):
    flag = net == "PWR_FLAG"
    if net == "GND":
        g = "(polyline (pts (xy -1.27 -1.27) (xy 1.27 -1.27) (xy 0 -2.54) (xy -1.27 -1.27)) (stroke (width 0.254) (type default)) (fill (type none)))" \
            "(polyline (pts (xy 0 0) (xy 0 -1.27)) (stroke (width 0.254) (type default)) (fill (type none)))"
        vy, ang = -3.81, 270
    else:
        g = "(polyline (pts (xy 0 0) (xy 0 1.27) (xy -0.762 1.27) (xy 0 2.54) (xy 0.762 1.27) (xy 0 1.27)) (stroke (width 0.254) (type default)) (fill (type none)))"
        vy, ang = 3.556, 90
    return (f'(symbol "{prefix}{net}" (power) (pin_numbers hide) (pin_names (offset 0) hide) (exclude_from_sim no) (in_bom no) (on_board no)\n'
            f'(property "Reference" "{"#FLG" if flag else "#PWR"}" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))\n(property "Value" "{net}" (at 0 {vy} 0) {FONT})\n'
            '(property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))\n(property "Datasheet" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))\n'
            '(property "Description" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))\n'
            f'(symbol "{net}_0_1" {g})\n(symbol "{net}_1_1" (pin {"power_out" if flag else "power_in"} line (at 0 0 {ang}) (length 0) (name "{net}" {SMALL}) (number "1" {SMALL}))))')


def write(path):
    root, o = uid("sheet"), []
    first = {}
    for ref in PARTS:
        first.setdefault(symbol_name(ref), ref)
    power = ("GND", "V33", "PWR_FLAG")
    o.append(f'(kicad_sch (version 20231120) (generator "z3route") (generator_version "8.0") (uuid "{root}") (paper "A3")\n'
             '(title_block (title "Airbag-Steuergeraet (Routing-Beispiel)") (comment 1 "Kein Sicherheitsentwurf, Pinbelegung erfunden"))')
    o.append("(lib_symbols " + "\n".join([lib_symbol(r, "airbag:") for r in first.values()] + [power_symbol(n, "airbag:") for n in power]) + ")")
    inst = lambda ref: f'(instances (project "airbag" (path "/{root}" (reference "{ref}") (unit 1))))'
    npwr = 0

    def place_power(net, x, y, rot=0):
        nonlocal npwr
        npwr += 1
        ref, dy = ("#FLG" if net == "PWR_FLAG" else "#PWR") + f"{npwr:03d}", 3.81 if net == "GND" else -3.556
        o.append(f'(symbol (lib_id "airbag:{net}") (at {f(x)} {f(y)} {rot}) (unit 1) (exclude_from_sim no) (in_bom no) (on_board no) (dnp no) (uuid "{uid("pwr", npwr)}")\n'
                 f'(property "Reference" "{ref}" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) hide))\n(property "Value" "{net}" (at {f(x)} {f(y + dy)} 0) {SMALL})\n'
                 f'(property "Footprint" "" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) hide))\n(property "Datasheet" "" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) hide))\n'
                 f'(property "Description" "" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) hide))\n(pin "1" (uuid "{uid("pwrpin", npwr)}")) {inst(ref)})')

    def wire(a, b):
        o.append(f'(wire (pts (xy {f(a[0])} {f(a[1])}) (xy {f(b[0])} {f(b[1])})) (stroke (width 0) (type default)) (uuid "{uid("w", *a, *b)}"))')

    def label(net, x, y, left):
        o.append(f'(global_label "{net}" (shape passive) (at {f(x)} {f(y)} {180 if left else 0}) (fields_autoplaced yes) '
                 f'(effects (font (size 1.1 1.1)) (justify {"right" if left else "left"})) (uuid "{uid("l", net, x, y)}")\n'
                 f'(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) hide)))')
    for t, x, y, w, h in GROUPS:
        o.append(f'(rectangle (start {x} {y}) (end {x + w} {y + h}) (stroke (width 0) (type dash)) (fill (type none)) (uuid "{uid("box", t)}"))')
        o.append(f'(text "{t}" (exclude_from_sim no) (at {x + 2} {y + 4} 0) (effects (font (size 2 2) bold) (justify left)) (uuid "{uid("t", t)}"))')
    for ref, (fp, val, pin_nets, *_) in PARTS.items():
        x, y = (snap(v) for v in POS[ref])
        _, pins, top = body(ref)
        bottom = max(-p[3] for p in pins) + G if ref in PINS else 2.54
        o.append(f'(symbol (lib_id "airbag:{symbol_name(ref)}") (at {f(x)} {f(y)} 0) (unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid "{uid("sym", ref)}")\n'
                 f'(property "Reference" "{ref}" (at {f(x)} {f(y - top - 1.27)} 0) {FONT})\n(property "Value" "{val}" (at {f(x)} {f(y + bottom + 1.27)} 0) {FONT})\n'
                 f'(property "Footprint" "airbag:{ab.kind_of(ref)}" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) hide))\n'
                 f'(property "Datasheet" "" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) hide))\n(property "Description" "" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) hide))\n'
                 + " ".join(f'(pin "{p[0]}" (uuid "{uid("pin", ref, p[0])}"))' for p in pins) + f"\n{inst(ref)})")
        for (num, _, px, py, ang, _), net in zip(pins, pin_nets):
            ax, ay, left = x + px, y - py, ang == 0
            if not net:
                o.append(f'(no_connect (at {f(ax)} {f(ay)}) (uuid "{uid("nc", ref, num)}"))')
                continue
            bx = ax + (-G if left else G)
            wire((ax, ay), (bx, ay))
            if net in ("GND", "V33") and ref not in PINS:
                place_power(net, bx, ay)
            else:
                label(net, bx, ay, left)
    for k, net in enumerate(("GND", "V33", "VER", "VIN")):   # supplies come from passive parts
        x, y = snap(30 + 34 * k), snap(94)
        x = snap(24 + 30 * k)
        place_power("PWR_FLAG", x, y)
        wire((x, y), (x + G, y))
        label(net, x + G, y, False)
    place_power("GND", snap(150), snap(94)); label("GND", snap(150), snap(94), False)
    place_power("V33", snap(170), snap(94)); label("V33", snap(170), snap(94), False)
    o.append('(sheet_instances (path "/" (page "1"))))')
    with open(path, "w") as fh:
        fh.write("\n".join(o) + "\n")
    with open(path.rsplit("/", 1)[0] + "/airbag.kicad_sym", "w") as fh:
        fh.write('(kicad_symbol_lib (version 20231120) (generator "z3route") (generator_version "8.0")\n'
                 + "\n".join([lib_symbol(r) for r in first.values()] + [power_symbol(n) for n in power]) + ")\n")
