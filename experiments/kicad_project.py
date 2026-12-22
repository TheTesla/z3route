"""KiCad project (board, schematic, libraries) from one table of parts.

Board and schematic come from the same table and share uuids, so KiCad can
compare them.  Pins are joined by global labels and power symbols.
"""
import json
import os
import uuid
from dataclasses import dataclass, field

OX, OY, G = 100, 100, 2.54


@dataclass
class Design:
    name: str
    title: str
    note: str
    size: tuple              # mm
    layers: int
    planes: dict             # {number of layers: [(net, layer)]}
    kinds: dict              # footprint name -> {pin: (x, y, width, height)}
    parts: dict              # ref -> (footprint, value, nets by pin, x, y, angle)
    pins: dict               # ref -> {pin number: name} for ICs and connectors
    symbols: dict            # ref -> symbol name for the same parts
    supply: set
    classes: dict            # net class -> ((width, clearance, via, drill), [patterns])
    groups: list             # schematic frames (title, x, y, width, height)
    pos: dict                # ref -> schematic position
    flags: tuple             # position of the power flags
    paper: str = "A3"
    polarized: tuple = ()
    leds: tuple = ()
    no: dict = field(default_factory=dict)

    @property
    def nets(self):
        return sorted({n for p in self.parts.values() for n in p[2] if n})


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


NS = uuid.UUID("6f1c7a52-5a0e-4a55-9d3c-0a1b2c3d4e5f")
uid = lambda *k: str(uuid.uuid5(NS, "/".join(map(str, k))))


def kind_of(d, ref):
    return next(k for k, fp in d.kinds.items() if fp == d.parts[ref][0])


def footprint(d, name, ref=None):
    """KiCad footprint: library version (ref None) or placed on the board."""
    fp, ang, q = d.kinds[name], 0, '"'
    o = []
    if ref:
        _, val, pin_nets, x, y, ang = d.parts[ref]
        o.append(f'(footprint "{d.name}:{name}" (layer "F.Cu") (uuid "{uid("fp", ref)}") (at {OX + x:g} {OY + y:g} {ang})')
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
        o.append(f'  (path "/{uid("sym", ref)}") (sheetname "/") (sheetfile "{d.name}.kicad_sch")')
    o.append(f'  (attr {"through_hole" if th else "smd"})')
    for layer, m, wd in (("F.CrtYd", 0, .05), ("F.Fab", .25, .1)):
        o.append(f'  (fp_rect (start {m - x1:g} {m - y1:g}) (end {x1 - m:g} {y1 - m:g}) (stroke (width {wd}) (type solid)) '
                 f'(fill none) (layer "{layer}") (uuid "{uid(layer, name, ref)}"))')
    for (pin, (dx, dy, w, h)), net in zip(fp.items(), pin_nets):
        nt = f' (net {d.no[net]} "{net}")' if net else f' (net {d.no[nc(d, ref, pin)]} "{nc(d, ref, pin)}")' if ref else ""
        kind, ls = ("thru_hole circle", '(drill 1) (layers "*.Cu" "*.Mask")') if th else ("smd rect", '(layers "F.Cu" "F.Paste" "F.Mask")')
        o.append(f'  (pad "{pin}" {kind} (at {dx:g} {dy:g} {ang}) (size {w:g} {h:g}) {ls}{nt} (uuid "{uid("p", name, ref, pin)}"))')
    return "\n".join(o) + "\n)"


def nc(d, ref, pin):
    """Net name KiCad gives to an unconnected pin."""
    return f"unconnected-({ref}-{d.pins[ref][int(pin)]}-Pad{pin})"


def write_board(d, base, layers=None):
    layers = layers or d.layers
    assert all(list(p[0]) == [str(i + 1) for i in range(len(p[2]))] for p in d.parts.values())
    d.no.update({n: k + 1 for k, n in enumerate(d.nets + [nc(d, r, pin) for r, p in d.parts.items() for pin, n in zip(p[0], p[2]) if not n])})
    o = ['(kicad_pcb (version 20240108) (generator "z3route")', '  (general (thickness 1.6))', '  (paper "A4")',
         '  (layers (0 "F.Cu" signal) ' + "".join(
             f'({k} "In{k}.Cu" {"power" if any(l == f"In{k}.Cu" for _, l in d.planes[layers]) else "signal"}) ' for k in range(1, layers - 1))
         + '(31 "B.Cu" signal) (34 "B.Paste" user) (35 "F.Paste" user) (36 "B.SilkS" user) (37 "F.SilkS" user) '
         '(38 "B.Mask" user) (39 "F.Mask" user) (44 "Edge.Cuts" user) (46 "B.CrtYd" user) (47 "F.CrtYd" user) (49 "F.Fab" user))',
         '  (setup (pad_to_mask_clearance 0))', '  (net 0 "")'] + [f'  (net {k} "{n}")' for n, k in d.no.items()]
    o += [footprint(d, kind_of(d, ref), ref) for ref in d.parts]
    o.append(f'  (gr_rect (start {OX} {OY}) (end {OX + d.size[0]} {OY + d.size[1]}) (stroke (width 0.1) (type solid)) (fill none) (layer "Edge.Cuts"))')
    c = [(OX + .5, OY + .5), (OX + d.size[0] - .5, OY + .5), (OX + d.size[0] - .5, OY + d.size[1] - .5), (OX + .5, OY + d.size[1] - .5)]
    for net, layer in d.planes[layers]:
        o.append(f'  (zone (net {d.no[net]}) (net_name "{net}") (layer "{layer}") (hatch edge 0.5) (connect_pads (clearance 0.2)) '
                 '(min_thickness 0.25) (fill yes (thermal_gap 0.3) (thermal_bridge_width 0.4)) (polygon (pts '
                 + " ".join(f"(xy {x:g} {y:g})" for x, y in c) + ')))')
    with open(base + ".kicad_pcb", "w") as f:
        f.write("\n".join(o) + "\n)\n")
    cls = lambda n, w, clr, via, dr, prio: {"name": n, "clearance": clr, "track_width": w, "via_diameter": via, "via_drill": dr, "priority": prio}
    pro = {"board": {"design_settings": {"rules": {
               "min_clearance": 0.15, "min_track_width": 0.15, "min_via_diameter": 0.45, "min_through_hole_diameter": 0.2,
               "min_copper_edge_clearance": 0.3, "min_hole_to_hole": 0.25, "min_hole_clearance": 0.2}}},
           "meta": {"filename": os.path.basename(base) + ".kicad_pro", "version": 1},
           "net_settings": {"classes": [cls("Default", 0.2, 0.15, 0.6, 0.3, 2147483647)]
                            + [cls(n, *v[0], k) for k, (n, v) in enumerate(d.classes.items())],
                            "netclass_patterns": [{"netclass": c, "pattern": p} for c, v in d.classes.items() for p in v[1]]}}
    with open(base + ".kicad_pro", "w") as f:
        json.dump(pro, f, indent=2)
    folder = os.path.dirname(os.path.abspath(base))
    os.makedirs(f"{folder}/{d.name}.pretty", exist_ok=True)
    for name in d.kinds:
        with open(f"{folder}/{d.name}.pretty/{name}.kicad_mod", "w") as f:
            f.write(footprint(d, name) + "\n")
    for t, ext, typ in (("fp", "pretty", "KiCad"), ("sym", "kicad_sym", "KiCad")):
        with open(f"{folder}/{t}-lib-table", "w") as f:
            f.write(f'({t}_lib_table (version 7)\n  (lib (name "{d.name}") (type "{typ}") (uri "${{KIPRJMOD}}/{d.name}.{ext}") (options "") (descr ""))\n)\n')


snap = lambda v: round(v / 1.27) * 1.27
f = lambda v: f"{v:.4f}".rstrip("0").rstrip(".")
FONT = "(effects (font (size 1.27 1.27)))"
SMALL = "(effects (font (size 1 1)))"


def body(d, ref):
    """(graphics, [(number, name, x, y, angle, type)]) with y up, as in KiCad symbols."""
    nets = dict(zip(d.parts[ref][0], d.parts[ref][2]))
    if ref in d.pins:
        n = len(nets)
        left = n if ref[0] == "J" else (n + 1) // 2
        rows, half = max(left, n - left), 10.16 if len(nets) < 40 else 12.7
        top, out = snap((rows - 1) / 2 * G), []
        for k, num in enumerate(nets):
            typ = "no_connect" if not nets[num] else "power_in" if ref[0] == "U" and nets[num] in d.supply else "passive"
            nm = d.pins[ref][int(num)]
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
        g = lead + line((-.635, -2), (-.635, 2)) + line((.635, -2), (.635, 2)) + (line((-2, 1.2), (-2, 2.2)) + line((-2.5, 1.7), (-1.5, 1.7)) if ref in d.polarized else "")
    elif ref[0] == "L":
        g = "".join(f"(arc (start {x} 0) (mid {x + .635} 0.635) (end {x + 1.27} 0) (stroke (width 0.254) (type default)) (fill (type none)))" for x in (-2.54, -1.27, 0, 1.27))
    elif ref[0] == "Y":
        g = lead.replace("0.635", "1.27") + line((-1.27, -1.5), (-1.27, 1.5)) + line((1.27, -1.5), (1.27, 1.5)) + rect(-.6, -1.8, .6, 1.8)
    else:                                                    # pin 1 = cathode for D1/D2, anode for the LED
        s = 1 if ref in d.leds else -1
        g = line((-2.54, 0), (2.54, 0)) + line((-1.27 * s, 1.27), (-1.27 * s, -1.27), (1.27 * s, 0), (-1.27 * s, 1.27)) + line((1.27 * s, 1.27), (1.27 * s, -1.27))
        if ref in d.leds:
            g += line((0, 1.8), (1, 2.8)) + line((1, 1.8), (2, 2.8))
    names = "AK" if ref in d.leds else "KA" if ref[0] == "D" else "12"
    return g, [("1", names[0], -5.08, 0, 0, "passive"), ("2", names[1], 5.08, 0, 180, "passive")], 2.54


def symbol_name(d, ref):
    if ref in d.symbols:
        return d.symbols[ref]
    return "C_Polarized" if ref in d.polarized else "LED" if ref in d.leds else {"R": "R", "C": "C", "L": "L", "D": "D", "Y": "Crystal"}[ref[0]]


def lib_symbol(d, ref, prefix=""):
    name, (g, pins, top) = symbol_name(d, ref), body(d, ref)
    hide = "" if ref in d.pins else " hide"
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


def write_schematic(d, path):
    root, o = uid("sheet"), []
    first = {}
    for ref in d.parts:
        first.setdefault(symbol_name(d, ref), ref)
    power = ("GND", "V33", "PWR_FLAG")
    o.append(f'(kicad_sch (version 20231120) (generator "z3route") (generator_version "8.0") (uuid "{root}") (paper "{d.paper}")\n'
             f'(title_block (title "{d.title}") (comment 1 "{d.note}"))')
    o.append("(lib_symbols " + "\n".join([lib_symbol(d, r, d.name + ":") for r in first.values()] + [power_symbol(n, d.name + ":") for n in power]) + ")")
    inst = lambda ref: f'(instances (project "{d.name}" (path "/{root}" (reference "{ref}") (unit 1))))'
    npwr = 0

    def place_power(net, x, y, rot=0):
        nonlocal npwr
        npwr += 1
        ref, dy = ("#FLG" if net == "PWR_FLAG" else "#PWR") + f"{npwr:03d}", 3.81 if net == "GND" else -3.556
        o.append(f'(symbol (lib_id "{d.name}:{net}") (at {f(x)} {f(y)} {rot}) (unit 1) (exclude_from_sim no) (in_bom no) (on_board no) (dnp no) (uuid "{uid("pwr", npwr)}")\n'
                 f'(property "Reference" "{ref}" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) hide))\n(property "Value" "{net}" (at {f(x)} {f(y + dy)} 0) {SMALL})\n'
                 f'(property "Footprint" "" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) hide))\n(property "Datasheet" "" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) hide))\n'
                 f'(property "Description" "" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) hide))\n(pin "1" (uuid "{uid("pwrpin", npwr)}")) {inst(ref)})')

    def wire(a, b):
        o.append(f'(wire (pts (xy {f(a[0])} {f(a[1])}) (xy {f(b[0])} {f(b[1])})) (stroke (width 0) (type default)) (uuid "{uid("w", *a, *b)}"))')

    def label(net, x, y, left):
        o.append(f'(global_label "{net}" (shape passive) (at {f(x)} {f(y)} {180 if left else 0}) (fields_autoplaced yes) '
                 f'(effects (font (size 1.1 1.1)) (justify {"right" if left else "left"})) (uuid "{uid("l", net, x, y)}")\n'
                 f'(property "Intersheetrefs" "${{INTERSHEET_REFS}}" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) hide)))')
    for t, x, y, w, h in d.groups:
        o.append(f'(rectangle (start {x} {y}) (end {x + w} {y + h}) (stroke (width 0) (type dash)) (fill (type none)) (uuid "{uid("box", t)}"))')
        o.append(f'(text "{t}" (exclude_from_sim no) (at {x + 2} {y + 4} 0) (effects (font (size 2 2) bold) (justify left)) (uuid "{uid("t", t)}"))')
    for ref, (fp, val, pin_nets, *_) in d.parts.items():
        x, y = (snap(v) for v in d.pos[ref])
        _, pins, top = body(d, ref)
        bottom = max(-p[3] for p in pins) + G if ref in d.pins else 2.54
        o.append(f'(symbol (lib_id "{d.name}:{symbol_name(d, ref)}") (at {f(x)} {f(y)} 0) (unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid "{uid("sym", ref)}")\n'
                 f'(property "Reference" "{ref}" (at {f(x)} {f(y - top - 1.27)} 0) {FONT})\n(property "Value" "{val}" (at {f(x)} {f(y + bottom + 1.27)} 0) {FONT})\n'
                 f'(property "Footprint" "{d.name}:{kind_of(d, ref)}" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) hide))\n'
                 f'(property "Datasheet" "" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) hide))\n(property "Description" "" (at {f(x)} {f(y)} 0) (effects (font (size 1.27 1.27)) hide))\n'
                 + " ".join(f'(pin "{p[0]}" (uuid "{uid("pin", ref, p[0])}"))' for p in pins) + f"\n{inst(ref)})")
        for (num, _, px, py, ang, _), net in zip(pins, pin_nets):
            ax, ay, left = x + px, y - py, ang == 0
            if not net:
                o.append(f'(no_connect (at {f(ax)} {f(ay)}) (uuid "{uid("nc", ref, num)}"))')
                continue
            bx = ax + (-G if left else G)
            wire((ax, ay), (bx, ay))
            if net in ("GND", "V33") and ref not in d.pins:
                place_power(net, bx, ay)
            else:
                label(net, bx, ay, left)
    fx, fy = d.flags                                          # supplies come from passive parts
    for k, net in enumerate(sorted(d.supply)):
        x, y = snap(fx + 30 * k), snap(fy)
        place_power("PWR_FLAG", x, y)
        wire((x, y), (x + G, y))
        label(net, x + G, y, False)
    for k, net in enumerate(("GND", "V33")):
        x, y = snap(fx + 30 * (len(d.supply) + k)), snap(fy)
        place_power(net, x, y)
        label(net, x, y, False)
    o.append('(sheet_instances (path "/" (page "1"))))')
    with open(path, "w") as fh:
        fh.write("\n".join(o) + "\n")
    with open(path.rsplit("/", 1)[0] + "/" + d.name + ".kicad_sym", "w") as fh:
        fh.write('(kicad_symbol_lib (version 20231120) (generator "z3route") (generator_version "8.0")\n'
                 + "\n".join([lib_symbol(d, r) for r in first.values()] + [power_symbol(n) for n in power]) + ")\n")
