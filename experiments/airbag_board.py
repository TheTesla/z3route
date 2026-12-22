"""Demo board: airbag control unit as an unrouted KiCad project (routing test only).

Block structure of a real unit: 12 V input with reverse protection, boost
converter and energy reserve capacitor, buck regulator 3.3 V, MCU (LQFP-48),
4-loop squib driver (SO-28) on SPI, safing line, accelerometer, CAN
transceiver, watchdog, crash LED, connectors.  Pin assignments are invented,
values are placeholders: NOT a safety design and not for real use.
Placement is by hand.  70 x 50 mm.  Four layers: signals outside, GND plane on
In1, 3.3 V plane on In2; two layers: GND plane on the back.
"""
import argparse
import json
import os
import uuid

W, H, OX, OY = 70, 50, 100, 100


def two(pitch, w, h):
    return {"1": (-pitch / 2, 0, w, h), "2": (pitch / 2, 0, w, h)}


def so(n, pitch, span, w, h):
    k = n // 2
    y = lambda i: (i - (k - 1) / 2) * pitch
    return {**{str(i + 1): (-span / 2, y(i), w, h) for i in range(k)},
            **{str(k + i + 1): (span / 2, -y(i), w, h) for i in range(k)}}


def qfp(n, pitch, span, l, b):
    k, out = n // 4, {}
    t = lambda i: (i - (k - 1) / 2) * pitch
    for i in range(k):
        out[str(i + 1)] = (-span / 2, t(i), l, b)
        out[str(k + i + 1)] = (t(i), span / 2, b, l)
        out[str(2 * k + i + 1)] = (span / 2, -t(i), l, b)
        out[str(3 * k + i + 1)] = (-t(i), -span / 2, b, l)
    return dict(sorted(out.items(), key=lambda p: int(p[0])))      # nets are listed by pin number


C0603, C0805, ELKO = two(1.5, 0.75, 0.9), two(2, 1, 1.5), two(8, 3, 3)
SMA, IND, XTAL = two(4, 1.75, 2), two(5, 2, 4), two(4, 1.75, 2)
SOT23, SOT6 = {"1": (-1, -1, 1, .6), "2": (-1, 1, 1, .6), "3": (1, 0, 1, .6)}, so(6, 1, 2.5, 1, .6)
SO8, SO28, QFP48 = so(8, 1.25, 5.5, 1.5, .6), so(28, 1.25, 9.5, 1.75, .6), qfp(48, .5, 8.5, 1.5, .3)
CON = lambda n: {str(i + 1): ((i - (n - 1) / 2) * 2.5, 0, 1.75, 1.75) for i in range(n)}
# GPIOs are assigned in the order in which the other chips need them
mcu = {1: "V33", 2: "OSC1", 3: "OSC2", 4: "NRST", 5: "GND", 6: "V33", 7: "WDI", 8: "VSENSE",
       17: "ACC_INT", 18: "ACC_MOSI", 19: "ACC_MISO", 20: "ACC_SCK", 21: "ACC_CS", 23: "GND", 24: "V33",
       26: "FIRE_EN", 27: "SAFE_EN", 28: "SQ_MOSI", 29: "SQ_MISO", 30: "SQ_SCK", 31: "SQ_CS", 35: "GND", 36: "V33",
       37: "LED_K", 42: "CAN_RX", 43: "CAN_TX", 44: "CAN_STB", 47: "GND", 48: "V33"}
squib = ["SQ_CS", "SQ_SCK", "SQ_MISO", "SQ_MOSI", "SAFE_EN", "FIRE_EN", "V33", "GND", None, None, None, "VER", "VER", "GND",
         "GND", "SQ4M", "SQ4P", "GND", "SQ3M", "SQ3P", "VER", "VER", "SQ2M", "SQ2P", "GND", "SQ1M", "SQ1P", "GND"]
# ref: (footprint, value, nets by pin, x, y, angle)
PARTS = {
    "J1": (CON(4), "Fahrzeug", ["VBAT", "CANH", "CANL", "GND"], 12, 4, 0),
    "J2": (CON(8), "Zuendkreise", ["SQ4M", "SQ4P", "SQ3M", "SQ3P", "SQ2M", "SQ2P", "SQ1M", "SQ1P"], 66, 26, 90),
    "D1": (SMA, "Verpolschutz", ["VIN", "VBAT"], 5, 11, 90),
    "C1": (C0805, "10u", ["VIN", "GND"], 9, 15, 0),
    "L1": (IND, "47u", ["VIN", "SW1"], 6, 21, 0),
    "U5": (SOT6, "Boost 25V", ["SW1", "GND", "FB1", "VIN", "VIN", None], 6, 27, 0),
    "D2": (SMA, "Schottky", ["VER", "SW1"], 7, 32, 180),
    "R1": (C0603, "200k", ["VER", "FB1"], 12, 27, 90),
    "R2": (C0603, "10k", ["FB1", "GND"], 14.5, 23, 90),
    "C2": (ELKO, "2200u", ["VER", "GND"], 10, 44, 0),
    "U4": (SOT6, "Buck 3V3", ["VER", "GND", "VER", "V33", "SW2", None], 20, 38, 0),
    "L2": (IND, "22u", ["SW2", "V33"], 27, 43, 0),
    "C3": (C0805, "22u", ["V33", "GND"], 34, 43, 0),
    "R3": (C0603, "100k", ["VER", "VSENSE"], 20, 31, 90),
    "R4": (C0603, "10k", ["VSENSE", "GND"], 20, 27, 90),
    "U1": (QFP48, "MCU", [mcu.get(i + 1) for i in range(48)], 33, 25, 0),
    "Y1": (XTAL, "16 MHz", ["OSC1", "OSC2"], 22, 20, 90),
    "C4": (C0603, "12p", ["OSC1", "GND"], 18, 17, 180),
    "C5": (C0603, "12p", ["OSC2", "GND"], 18, 22.5, 180),
    "C6": (C0603, "100n", ["V33", "GND"], 25.5, 16, 180),
    "C7": (C0603, "100n", ["V33", "GND"], 40.5, 16.5, 0),
    "C8": (C0603, "100n", ["V33", "GND"], 40, 34, 0),
    "U2": (SO28, "4x Zuendtreiber", squib, 52, 27, 0),
    "C9": (C0805, "1u", ["VER", "GND"], 47, 40, 0),
    "C10": (C0603, "100n", ["V33", "GND"], 44, 11, 0),
    "U3": (SO8, "CAN", ["CAN_TX", "GND", "V33", "CAN_RX", None, "CANL", "CANH", "CAN_STB"], 30, 9, 90),
    "R5": (C0603, "120", ["CANH", "CANL"], 22, 7, 90),
    "U6": (so(8, .75, 3, 1, .4), "Accel", ["ACC_CS", "ACC_SCK", "ACC_MISO", "ACC_MOSI", "ACC_INT", "GND", "GND", "V33"], 29, 36, 90),
    "U7": (SOT23, "Watchdog", ["WDI", "GND", "NRST"], 26, 30.5, 90),
    "R6": (C0603, "10k", ["NRST", "V33"], 22, 34, 90),
    "D3": (C0805, "LED", ["LED_A", "LED_K"], 58, 5, 0),
    "R7": (C0603, "1k", ["V33", "LED_A"], 52, 5, 0),
}
PARTS["U6"] = (*PARTS["U6"][:3], 40, 40, 0)
PARTS["C9"] = (*PARTS["C9"][:3], 50, 39, 0)


KIND = {"C0603": C0603, "C0805": C0805, "ELKO_8": ELKO, "SMA": SMA, "IND_5": IND, "XTAL_4": XTAL, "SOT23": SOT23, "SOT23-6": SOT6,
        "SO-8": SO8, "SO-28": SO28, "LQFP-48": QFP48, "CON_4": CON(4), "CON_8": CON(8), "LGA_8": so(8, .75, 3, 1, .4)}
NS = uuid.UUID("6f1c7a52-5a0e-4a55-9d3c-0a1b2c3d4e5f")
uid = lambda *k: str(uuid.uuid5(NS, "/".join(map(str, k))))


def kind_of(ref):
    return next(k for k, fp in KIND.items() if fp == PARTS[ref][0])


def footprint(name, ref=None):
    """KiCad footprint: library version (ref None) or placed on the board."""
    fp, ang, q = KIND[name], 0, '"'
    o = []
    if ref:
        _, val, pin_nets, x, y, ang = PARTS[ref]
        o.append(f'(footprint "airbag:{name}" (layer "F.Cu") (uuid "{uid("fp", ref)}") (at {OX + x:g} {OY + y:g} {ang})')
    else:
        val, pin_nets = name, [None] * len(fp)
        o.append(f'(footprint "{name}" (version 20240108) (generator "z3route") (layer "F.Cu")')
    x1 = max(abs(dx) + w / 2 for dx, dy, w, h in fp.values()) + .25
    y1 = max(abs(dy) + h / 2 for dx, dy, w, h in fp.values()) + .25
    font = "(effects (font (size 0.8 0.8) (thickness 0.12)))"
    o.append(f'  (property "Reference" {q}{ref or "REF**"}{q} (at 0 {-y1 - .7:g} {ang}) (layer "F.Fab") (uuid "{uid("r", name, ref)}") {font})')
    o.append(f'  (property "Value" "{val}" (at 0 {y1 + .7:g} {ang}) (layer "F.Fab") (uuid "{uid("v", name, ref)}") {font})')
    th = name.startswith("CON")
    if ref:
        o.append(f'  (path "/{uid("sym", ref)}") (sheetname "/") (sheetfile "airbag.kicad_sch")')
    o.append(f'  (attr {"through_hole" if th else "smd"})')
    for layer, m, wd in (("F.CrtYd", 0, .05), ("F.Fab", .25, .1)):
        o.append(f'  (fp_rect (start {m - x1:g} {m - y1:g}) (end {x1 - m:g} {y1 - m:g}) (stroke (width {wd}) (type solid)) '
                 f'(fill none) (layer "{layer}") (uuid "{uid(layer, name, ref)}"))')
    for (pin, (dx, dy, w, h)), net in zip(fp.items(), pin_nets):
        nt = f' (net {NO[net]} "{net}")' if net else f' (net {NO[nc(ref, pin)]} "{nc(ref, pin)}")' if ref else ""
        kind, ls = ("thru_hole circle", '(drill 1) (layers "*.Cu" "*.Mask")') if th else ("smd rect", '(layers "F.Cu" "F.Paste" "F.Mask")')
        o.append(f'  (pad "{pin}" {kind} (at {dx:g} {dy:g} {ang}) (size {w:g} {h:g}) {ls}{nt} (uuid "{uid("p", name, ref, pin)}"))')
    return "\n".join(o) + "\n)"


def nc(ref, pin):
    """Net name KiCad gives to an unconnected pin."""
    from airbag_schematic import PINS
    return f"unconnected-({ref}-{PINS[ref][int(pin)]}-Pad{pin})"


NETS = sorted({n for p in PARTS.values() for n in p[2] if n})
NO = {}


def write(base, layers=4):
    assert all(list(p[0]) == [str(i + 1) for i in range(len(p[2]))] for p in PARTS.values())
    NO.update({n: k + 1 for k, n in enumerate(NETS + [nc(r, pin) for r, p in PARTS.items() for pin, n in zip(p[0], p[2]) if not n])})
    o = ['(kicad_pcb (version 20240108) (generator "z3route")', '  (general (thickness 1.6))', '  (paper "A4")',
         '  (layers (0 "F.Cu" signal) ' + ('(1 "In1.Cu" power) (2 "In2.Cu" power) ' if layers == 4 else '')
         + '(31 "B.Cu" signal) (34 "B.Paste" user) (35 "F.Paste" user) (36 "B.SilkS" user) (37 "F.SilkS" user) '
         '(38 "B.Mask" user) (39 "F.Mask" user) (44 "Edge.Cuts" user) (46 "B.CrtYd" user) (47 "F.CrtYd" user) (49 "F.Fab" user))',
         '  (setup (pad_to_mask_clearance 0))', '  (net 0 "")'] + [f'  (net {k} "{n}")' for n, k in NO.items()]
    o += [footprint(kind_of(ref), ref) for ref in PARTS]
    o.append(f'  (gr_rect (start {OX} {OY}) (end {OX + W} {OY + H}) (stroke (width 0.1) (type solid)) (fill none) (layer "Edge.Cuts"))')
    c = [(OX + .5, OY + .5), (OX + W - .5, OY + .5), (OX + W - .5, OY + H - .5), (OX + .5, OY + H - .5)]
    for net, layer in (("GND", "In1.Cu"), ("V33", "In2.Cu")) if layers == 4 else (("GND", "B.Cu"),):
        o.append(f'  (zone (net {NO[net]}) (net_name "{net}") (layer "{layer}") (hatch edge 0.5) (connect_pads (clearance 0.2)) '
                 '(min_thickness 0.25) (fill yes (thermal_gap 0.3) (thermal_bridge_width 0.4)) (polygon (pts '
                 + " ".join(f"(xy {x:g} {y:g})" for x, y in c) + ')))')
    with open(base + ".kicad_pcb", "w") as f:
        f.write("\n".join(o) + "\n)\n")
    cls = lambda n, w, clr, via, dr, prio: {"name": n, "clearance": clr, "track_width": w, "via_diameter": via, "via_drill": dr, "priority": prio}
    pat = {"Zuendung": ["SQ[1-4]*", "VER"], "Power": ["VBAT", "VIN", "SW?"]}
    pro = {"board": {"design_settings": {"rules": {
               "min_clearance": 0.15, "min_track_width": 0.15, "min_via_diameter": 0.45, "min_through_hole_diameter": 0.2,
               "min_copper_edge_clearance": 0.3, "min_hole_to_hole": 0.25, "min_hole_clearance": 0.2}}},
           "meta": {"filename": os.path.basename(base) + ".kicad_pro", "version": 1},
           "net_settings": {"classes": [cls("Default", 0.2, 0.15, 0.6, 0.3, 2147483647), cls("Zuendung", 0.5, 0.2, 0.8, 0.4, 0),
                                        cls("Power", 0.5, 0.2, 0.8, 0.4, 1)],
                            "netclass_patterns": [{"netclass": c, "pattern": p} for c, ps in pat.items() for p in ps]}}
    with open(base + ".kicad_pro", "w") as f:
        json.dump(pro, f, indent=2)
    folder = os.path.dirname(os.path.abspath(base))
    os.makedirs(folder + "/airbag.pretty", exist_ok=True)
    for name in KIND:
        with open(f"{folder}/airbag.pretty/{name}.kicad_mod", "w") as f:
            f.write(footprint(name) + "\n")
    for t, ext, typ in (("fp", "pretty", "KiCad"), ("sym", "kicad_sym", "KiCad")):
        with open(f"{folder}/{t}-lib-table", "w") as f:
            f.write(f'({t}_lib_table (version 7)\n  (lib (name "airbag") (type "{typ}") (uri "${{KIPRJMOD}}/airbag.{ext}") (options "") (descr ""))\n)\n')


if __name__ == "__main__":
    import airbag_schematic
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="project folder")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    write(a.out + "/airbag_ungeroutet", 4)
    write(a.out + "/airbag_2lagen_ungeroutet", 2)
    airbag_schematic.write(a.out + "/airbag.kicad_sch")
    print(len(NETS), "nets,", len(PARTS), "parts")
