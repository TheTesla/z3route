"""KiCad project built from the parts of the installed KiCad libraries.

Symbols and footprints are copied unchanged from the libraries (flatpak or
/usr/share/kicad).  The schematic is written first; the net of every pad comes
from KiCad's own netlist export of that schematic, so the board cannot use
another pin assignment than the schematic.
"""
import json
import os
import subprocess
from dataclasses import dataclass, field

import kicad_io as kio
from kicad_drc import command
from kicad_io import Q, kid, kids
from kicad_project import uid

G, OX, OY = 2.54, 100, 100
POWER = ("GND", "+3V3", "+5V")


def library(kind):
    """Folder of the installed libraries: kind = symbols or footprints."""
    for p in ("/var/lib/flatpak", os.path.expanduser("~/.local/share/flatpak")):
        d = f"{p}/runtime/org.kicad.KiCad.Library.{kind.capitalize()}/x86_64/stable/active/files/{kind}"
        if os.path.isdir(d):
            return d
    d = f"/usr/share/kicad/{kind}"
    if os.path.isdir(d):
        return d
    raise FileNotFoundError(f"KiCad {kind} libraries not found")


def dump(e):
    if isinstance(e, list):
        return "(" + " ".join(map(dump, e)) + ")"
    return '"' + e.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"' if isinstance(e, Q) else e


_cache = {}


def _symbols(lib):
    if lib not in _cache:
        with open(f"{library('symbols')}/{lib}.kicad_sym", encoding="utf-8") as f:
            _cache[lib] = {str(s[1]): s for s in kids(kio.parse(f.read()), "symbol")}
    return _cache[lib]


def symbol(lib_id):
    """Complete symbol tree named lib_id; derived symbols are flattened."""
    lib, name = lib_id.split(":")
    s = _symbols(lib)[name]
    ext = kid(s, "extends")
    if ext:
        base, own = symbol(f"{lib}:{ext[1]}"), {p[1]: p for p in kids(s, "property")}
        done = [own.pop(e[1]) if isinstance(e, list) and e[0] == "property" and e[1] in own else e for e in base]
        k = next(i for i, e in enumerate(done) if isinstance(e, list) and e[0] == "symbol")
        s = done[:k] + list(own.values()) + done[k:]
        s = [["symbol", Q(name + e[1][len(ext[1]):]), *e[2:]] if isinstance(e, list) and e[0] == "symbol" else e for e in s]
    return ["symbol", Q(lib_id), *s[2:]]


def pins_of(lib_id):
    """[(number, name, type, x, y, angle, length, alternates)]"""
    out = []
    for u in kids(symbol(lib_id), "symbol"):
        for p in kids(u, "pin"):
            x, y, a = (float(v) for v in kid(p, "at")[1:4])
            out.append((str(kid(p, "number")[1]), str(kid(p, "name")[1]), p[1], x, y, a, float(kid(p, "length")[1]),
                        [str(q[1]) for q in kids(p, "alternate")]))
    return out


@dataclass
class Part:
    symbol: str
    value: str
    footprint: str
    nets: dict               # pin number (int) or pin name (str) -> net
    x: float
    y: float
    angle: float = 0

    def by_number(self):
        """{pin number: net or None}; every given pin must exist."""
        left, out = set(self.nets), {}
        for num, name, *_ in pins_of(self.symbol):
            key = next((k for k in (int(num) if num.isdigit() else num, name) if k in self.nets), None)
            out[num] = self.nets.get(key)
            left.discard(key)
        if left:
            raise KeyError(f"{self.symbol}: no pin {sorted(map(str, left))}")
        return out

    def fp(self):
        return self.footprint or next(str(p[2]) for p in kids(symbol(self.symbol), "property") if p[1] == "Footprint")


@dataclass
class Project:
    name: str
    title: str
    note: str
    size: tuple
    layers: int
    planes: list             # [(net, layer)]
    parts: dict              # ref -> Part
    groups: list             # [(title, [refs])]
    flags: tuple             # nets that need a PWR_FLAG
    classes: dict            # name -> ((width, clearance, via, drill), [patterns])
    paper: tuple = ("A1", 841, 594)
    rules: dict = field(default_factory=lambda: {
        "min_clearance": 0.15, "min_track_width": 0.15, "min_via_diameter": 0.45, "min_through_hole_diameter": 0.2,
        "min_copper_edge_clearance": 0.3, "min_hole_to_hole": 0.25, "min_hole_clearance": 0.2})


snap = lambda v: round(v / 1.27) * 1.27
f = lambda v: f"{v:.4f}".rstrip("0").rstrip(".") if abs(v) > 1e-9 else "0"
DIR = {0: (-1, 0), 180: (1, 0), 90: (0, 1), 270: (0, -1)}       # from the pin outwards, sheet y down


def extent(part):
    """Room on the sheet around the symbol origin, labels included."""
    box = [-3, -3, 3, 3]
    nets = part.by_number()
    for num, _, _, x, y, a, ln, _ in pins_of(part.symbol):
        dx, dy = DIR[int(a)]
        n = nets[num]
        reach = 0 if not n else G + (6 if n in POWER and dy else 3 + 1.05 * len(n))
        px, py = x + dx * reach, -y + dy * reach
        box = [min(box[0], px), min(box[1], py), max(box[2], px), max(box[3], py)]
    if len(nets) <= 4:
        box[2] = max(box[2], 4 + 1.2 * max(len(part.value), 4))
    return box[0] - 3, box[1] - 6, box[2] + 3, box[3] + 5


def arrange(d):
    """{ref: (x, y)}, [(title, x, y, w, h)]: parts in rows, frames in columns."""
    pos, frames = {}, []
    W, H = d.paper[1] - 24, d.paper[2] - 24
    x0, y0, colw = 14, 14, 0
    for title, refs in d.groups:
        ext = {r: extent(d.parts[r]) for r in refs}
        size = {r: (e[2] - e[0], e[3] - e[1]) for r, e in ext.items()}
        width = max(150, max(s[0] for s in size.values()) + 60)
        cx, cy, row, place = 2, 8, 0, {}
        for r in sorted(refs, key=lambda r: -size[r][1]):
            if cx + size[r][0] > width:
                cx, cy, row = 2, cy + row, 0
            place[r] = (cx - ext[r][0], cy - ext[r][1])
            cx += size[r][0]
            row = max(row, size[r][1])
        h = cy + row + 2
        if y0 + h > H - (45 if x0 + width > W - 190 else 0):
            x0, y0, colw = x0 + colw + 5, 14, 0
        if x0 + width > W + 5:
            raise ValueError("sheet too small")
        for r, (x, y) in place.items():
            pos[r] = snap(x0 + x), snap(y0 + y)
        frames.append((title, x0, y0, width, h))
        y0, colw = y0 + h + 5, max(colw, width)
    return pos, frames


def write_schematic(d, folder):
    root, o = uid(d.name, "sheet"), []
    pos, frames = arrange(d)
    used = sorted({p.symbol for p in d.parts.values()}) + [f"power:{n}" for n in (*POWER, "PWR_FLAG")]
    o.append(f'(kicad_sch (version 20250114) (generator "z3route") (generator_version "9.0") (uuid "{root}") (paper "{d.paper[0]}")\n'
             f'(title_block (title "{d.title}") (comment 1 "{d.note}"))')
    o.append("(lib_symbols " + "\n".join(dump(symbol(s)) for s in used) + ")")
    inst = lambda ref: f'(instances (project "{d.name}" (path "/{root}" (reference "{ref}") (unit 1))))'
    hidden = "(effects (font (size 1.27 1.27)) (hide yes))"
    n_power = 0

    def prop(k, v, x, y, eff):
        return f'(property "{k}" {dump(Q(v))} (at {f(x)} {f(y)} 0) {eff})\n'

    def power(net, x, y):
        nonlocal n_power
        n_power += 1
        lib_id = f"power:{net}"
        ref, dy = ("#FLG" if net == "PWR_FLAG" else "#PWR") + f"{n_power:03d}", 5.08 if net == "GND" else -3.81
        o.append(f'(symbol (lib_id "{lib_id}") (at {f(x)} {f(y)} 0) (unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid "{uid(d.name, "pwr", n_power)}")\n'
                 + prop("Reference", ref, x, y, hidden) + prop("Value", net, x, y + dy, "(effects (font (size 1 1)))")
                 + f'(pin "1" (uuid "{uid(d.name, "pwrpin", n_power)}")) {inst(ref)})')

    def label(net, x, y, dx, dy):
        ang = {(-1, 0): 180, (1, 0): 0, (0, 1): 270, (0, -1): 90}[dx, dy]
        o.append(f'(global_label "{net}" (shape passive) (at {f(x)} {f(y)} {ang}) (effects (font (size 1.1 1.1)) (justify {"right" if ang in (180, 270) else "left"})) '
                 f'(uuid "{uid(d.name, "l", net, f(x), f(y))}"))')

    def wire(x, y, u, v):
        o.append(f'(wire (pts (xy {f(x)} {f(y)}) (xy {f(u)} {f(v)})) (stroke (width 0) (type default)) (uuid "{uid(d.name, "w", f(x), f(y), f(u), f(v))}"))')
    for t, x, y, w, h in frames:
        o.append(f'(rectangle (start {f(x)} {f(y)}) (end {f(x + w)} {f(y + h)}) (stroke (width 0) (type dash)) (fill (type none)) (uuid "{uid(d.name, "box", t)}"))')
        o.append(f'(text "{t}" (exclude_from_sim no) (at {f(x + 2)} {f(y + 4)} 0) (effects (font (size 2.5 2.5) (bold yes)) (justify left)) (uuid "{uid(d.name, "t", t)}"))')
    for ref, p in d.parts.items():
        x, y = pos[ref]
        pins, nets = pins_of(p.symbol), p.by_number()
        left = "(effects (font (size 1.27 1.27)) (justify left))"
        if len(pins) <= 4:
            tx, ty, vy = x + 3.3, y - 1.27, y + 1.27
            if any(q[5] in (0, 180) for q in pins):
                tx, ty, vy = x + 2, y - 5.08, y + 5.08
        else:
            tx = x + min(q[3] for q in pins) + G
            ty = y - max(q[4] for q in pins) - (0 if any(q[5] == 270 for q in pins) else G) - 1.27
            vy = y - min(q[4] for q in pins) + (0 if any(q[5] == 90 for q in pins) else G) + 1.27
        o.append(f'(symbol (lib_id "{p.symbol}") (at {f(x)} {f(y)} 0) (unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid "{uid(d.name, "sym", ref)}")\n'
                 + prop("Reference", ref, tx, ty, left) + prop("Value", p.value, tx, vy, left) + prop("Footprint", p.fp(), x, y, hidden)
                 + " ".join(f'(pin "{q[0]}" (uuid "{uid(d.name, "pin", ref, q[0])}"))' for q in pins) + f"\n{inst(ref)})")
        seen = {}
        for num, _, typ, px, py, a, _, _ in pins:
            net, at = nets[num], (x + px, y - py)
            if at in seen:                                   # stacked pins share one connection
                if seen[at] != net:
                    raise ValueError(f"{ref}: stacked pins with different nets")
                continue
            seen[at] = net
            if not net:
                o.append(f'(no_connect (at {f(at[0])} {f(at[1])}) (uuid "{uid(d.name, "nc", ref, num)}"))')
                continue
            dx, dy = DIR[int(a)]
            end = at[0] + dx * G, at[1] + dy * G
            wire(*at, *end)
            if net in POWER and dy == (1 if net == "GND" else -1):
                power(net, *end)
            else:
                label(net, *end, dx, dy)
    x0, y0 = snap(frames[0][1] + 10), snap(max(fr[2] + fr[4] for fr in frames if fr[1] == frames[0][1]) + 14)
    for k, net in enumerate(d.flags):                        # supplies behind passive parts
        x, y = x0 + snap(22 * k), y0
        power("PWR_FLAG", x, y)
        wire(x, y, x, y + G)
        power(net, x, y + G) if net == "GND" else label(net, x, y + G, 0, 1)
    o.append('(sheet_instances (path "/" (page "1"))))')
    with open(f"{folder}/{d.name}.kicad_sch", "w", encoding="utf-8") as fh:
        fh.write("\n".join(o) + "\n")


def netlist(d, folder):
    """{(ref, pad): net name} as exported by KiCad; checked against the table."""
    out = f"{os.path.abspath(folder)}/{d.name}.net"
    r = subprocess.run(command(os.path.abspath(folder)) + ["sch", "export", "netlist", "--format", "kicadsexpr", "-o", out,
                                                           f"{os.path.abspath(folder)}/{d.name}.kicad_sch"], capture_output=True, text=True)
    if not os.path.exists(out):
        raise RuntimeError(r.stdout + r.stderr)
    with open(out, encoding="utf-8") as fh:
        t = kio.parse(fh.read())
    os.remove(out)
    nets = {(str(kid(n, "ref")[1]), str(kid(n, "pin")[1])): str(kid(net, "name")[1]) for net in kids(kid(t, "nets"), "net") for n in kids(net, "node")}
    for ref, p in d.parts.items():
        for num, net in p.by_number().items():
            if net and nets.get((ref, num)) != net:
                raise ValueError(f"{ref}.{num}: schematic has {nets.get((ref, num))}, table {net}")
    return nets


def footprint(d, ref, nets, number):
    p = d.parts[ref]
    lib, name = p.fp().split(":")
    with open(f"{library('footprints')}/{lib}.pretty/{name}.kicad_mod", encoding="utf-8") as fh:
        t = kio.parse(fh.read())
    drop = ("version", "generator", "generator_version", "tedit")
    count = 0

    def walk(e):
        nonlocal count
        if e and e[0] == "uuid":
            count += 1
            return ["uuid", Q(uid(d.name, "fp", ref, count))]
        return [walk(x) if isinstance(x, list) else x for x in e]
    out = ["footprint", Q(p.fp()), kid(t, "layer"), ["uuid", Q(uid(d.name, "fp", ref))], ["at", f(OX + p.x), f(OY + p.y), f(p.angle)]]
    placed = False
    for e in t[2:]:
        if isinstance(e, list) and (e[0] in drop or e[0] == "layer"):
            continue
        e = walk(e) if isinstance(e, list) else e
        if isinstance(e, list) and e[0] == "property" and e[1] in ("Reference", "Value"):
            e[2] = Q(ref if e[1] == "Reference" else p.value)
            if e[1] == "Reference" and not kid(e, "hide"):
                k = next(i for i, x in enumerate(e) if isinstance(x, list) and x[0] == "layer")
                e.insert(k + 1, ["hide", "yes"])
        if isinstance(e, list) and e[0] == "pad":
            at = kid(e, "at")
            at[:] = at[:3] + [f(((float(at[3]) if len(at) > 3 else 0) + p.angle) % 360)]
            net = nets.get((ref, str(e[1])))
            if net and any(str(l).endswith(".Cu") for l in kid(e, "layers")[1:]):
                e.append(["net", str(number[net]), Q(net)])
        if isinstance(e, list) and e[0] == "attr" and not placed:
            out += [["path", Q(f"/{uid(d.name, 'sym', ref)}")], ["sheetname", Q("/")], ["sheetfile", Q(f"{d.name}.kicad_sch")]]
            placed = True
        out.append(e)
    return dump(out)


def write_board(d, folder, base):
    nets = netlist(d, folder)
    number = {n: k + 1 for k, n in enumerate(sorted(set(nets.values())))}
    kind = lambda l: "power" if any(l == x for _, x in d.planes) else "signal"
    o = ['(kicad_pcb (version 20240108) (generator "z3route")', '  (general (thickness 1.6))', '  (paper "A4")',
         '  (layers (0 "F.Cu" signal) ' + "".join(f'({k} "In{k}.Cu" {kind(f"In{k}.Cu")}) ' for k in range(1, d.layers - 1))
         + '(31 "B.Cu" signal) (32 "B.Adhes" user) (33 "F.Adhes" user) (34 "B.Paste" user) (35 "F.Paste" user) (36 "B.SilkS" user) (37 "F.SilkS" user) '
         '(38 "B.Mask" user) (39 "F.Mask" user) (40 "Dwgs.User" user) (41 "Cmts.User" user) (44 "Edge.Cuts" user) (46 "B.CrtYd" user) (47 "F.CrtYd" user) '
         '(48 "B.Fab" user) (49 "F.Fab" user))', '  (setup (pad_to_mask_clearance 0))', '  (net 0 "")']
    o += [f"  (net {k} {dump(Q(n))})" for n, k in number.items()] + [footprint(d, r, nets, number) for r in d.parts]
    W, H = d.size
    o.append(f'  (gr_rect (start {OX} {OY}) (end {OX + W} {OY + H}) (stroke (width 0.1) (type solid)) (fill none) (layer "Edge.Cuts"))')
    c = [(OX + .5, OY + .5), (OX + W - .5, OY + .5), (OX + W - .5, OY + H - .5), (OX + .5, OY + H - .5)]
    for net, layer in d.planes:
        o.append(f'  (zone (net {number[net]}) (net_name "{net}") (layer "{layer}") (hatch edge 0.5) (connect_pads (clearance 0.2)) '
                 '(min_thickness 0.25) (fill yes (thermal_gap 0.3) (thermal_bridge_width 0.4)) (polygon (pts '
                 + " ".join(f"(xy {x:g} {y:g})" for x, y in c) + ')))')
    with open(f"{folder}/{base}.kicad_pcb", "w", encoding="utf-8") as fh:
        fh.write("\n".join(o) + "\n)\n")
    cls = lambda n, w, clr, via, dr, prio: {"name": n, "clearance": clr, "track_width": w, "via_diameter": via, "via_drill": dr, "priority": prio}
    pro = {"board": {"design_settings": {"rules": d.rules}}, "meta": {"filename": base + ".kicad_pro", "version": 1},
           "net_settings": {"classes": [cls("Default", 0.2, 0.15, 0.6, 0.3, 2147483647)] + [cls(n, *v[0], k) for k, (n, v) in enumerate(d.classes.items())],
                            "netclass_patterns": [{"netclass": c, "pattern": p} for c, v in d.classes.items() for p in v[1]]}}
    with open(f"{folder}/{base}.kicad_pro", "w") as fh:
        json.dump(pro, fh, indent=2)
