"""Read and write KiCad boards (.kicad_pcb, .kicad_pro) without KiCad.

Every copper item is "convex hull of points, grown by radius r" in mm, which is
exact for rect, roundrect, circle and oval pads, tracks and vias.  Custom and
trapezoid pads and copper graphics use their hull (conservative).
Design rules: net classes (width, clearance, via size, name patterns) and board
minimums.  Custom rules (.kicad_dru) are NOT evaluated; a warning says so.
"""
import fnmatch
import json
import math
import os
import re
from dataclasses import dataclass, field

from shapely.geometry import LineString, MultiPoint, Point

TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([()])|([^\s()"]+)')


class Q(str):
    """quoted string"""


def parse(text):
    stack = [[]]
    for m in TOKEN.finditer(text):
        s, par, atom = m.groups()
        if par == "(":
            stack.append([])
        elif par == ")":
            top = stack.pop()
            stack[-1].append(top)
        else:
            stack[-1].append(Q(re.sub(r"\\(.)", lambda c: {"n": "\n", "t": "\t", "r": "\r"}.get(c[1], c[1]), s)) if s is not None else atom)
    if len(stack) != 1 or len(stack[0]) != 1:
        raise ValueError("unbalanced S-expression")
    return stack[0][0]


def kids(e, name):
    return [x for x in e if isinstance(x, list) and x and x[0] == name]


def kid(e, name, default=None):
    k = kids(e, name)
    return k[0] if k else default


def nums(e, name, default=None):
    k = kid(e, name)
    return [float(v) for v in k[1:] if not isinstance(v, list) and re.fullmatch(r"-?[\d.]+(e-?\d+)?", v)] if k else default


@dataclass
class Item:
    kind: str                # pad, track, via, hole, graphic, keepout
    net: str                 # "" = no net
    layers: frozenset
    pts: list
    r: float
    name: str = ""
    clr: float = 0.0         # own clearance if larger than the class value
    drill: float = 0.0
    centre: tuple = None
    smd: bool = False
    connect: int = -1        # zone_connect of a pad: 0 none, 1 thermal, 2 solid, 3 thermal if drilled, -1 as the zone says


@dataclass
class Rules:
    classes: dict
    patterns: list
    minimum: dict
    cache: dict = field(default_factory=dict)

    def of(self, net):
        """{'width','clearance','via','drill'} for a net (mm)."""
        if net not in self.cache:
            name = next((c for pat, c in self.patterns if fnmatch.fnmatchcase(net, pat) and c in self.classes), "Default")
            c, m = self.classes[name], self.minimum
            self.cache[net] = {"class": name, "width": max(c["width"], m["width"]),
                               "clearance": max(c["clearance"], m["clearance"]),
                               "via": max(c["via"], m["via"]), "drill": max(c["drill"], m["drill"])}
        return self.cache[net]


@dataclass
class Zone:
    net: str
    layers: frozenset
    pts: list
    clearance: float
    width: float             # minimum width of the copper
    priority: int
    pads: str = "yes"        # own pads: yes = solid, thermal, thru = thermal for drilled pads, no
    gap: float = 0.5         # thermal relief: ring around the pad and width of the bridges
    bridge: float = 0.5


@dataclass
class Board:
    text: str
    copper: list             # copper layer names, front to back
    nets: dict               # name -> number (None in formats without numbers)
    items: list
    edges: list              # [(p, q)]
    planes: list             # [(net, layer)]
    rules: Rules
    warnings: list
    zones: list = field(default_factory=list)     # [Zone], all copper zones with a net


STD = {"width": 0.2, "clearance": 0.2, "via": 0.6, "drill": 0.3}
STD_MIN = {"width": 0.0, "clearance": 0.0, "via": 0.0, "drill": 0.0, "edge": 0.5, "hole_hole": 0.25, "hole": 0.25}


def load_rules(pcb_path, tree, warnings):
    classes, patterns, minimum = {"Default": dict(STD)}, [], dict(STD_MIN)
    for c in kids(tree, "net_class"):                        # KiCad 5
        get = lambda k, d: (nums(c, k) or [d])[0]
        classes[str(c[1])] = {"width": get("trace_width", 0.2), "clearance": get("clearance", 0.2),
                              "via": get("via_dia", 0.6), "drill": get("via_drill", 0.3)}
        patterns += [(re.sub(r"([\[*?])", r"[\1]", str(n[1])), str(c[1])) for n in kids(c, "add_net")]
    base = os.path.splitext(pcb_path)[0]
    if os.path.exists(base + ".kicad_pro"):
        with open(base + ".kicad_pro", encoding="utf-8") as f:
            pro = json.load(f)
        ns = pro.get("net_settings") or {}
        default = next((c for c in ns.get("classes", []) if c.get("name") == "Default"), {})
        for c in ns.get("classes", []):
            g = lambda k, d: c[k] if c.get(k) is not None else default[k] if default.get(k) is not None else d
            classes[c["name"]] = {"width": g("track_width", 0.2), "clearance": g("clearance", 0.2),
                                  "via": g("via_diameter", 0.6), "drill": g("via_drill", 0.3)}
        esc = lambda n: re.sub(r"([\[*?])", r"[\1]", n)
        for net, c in (ns.get("netclass_assignments") or {}).items():
            patterns += [(esc(net), x) for x in ([c] if isinstance(c, str) else c)]
        patterns += [(p["pattern"], p["netclass"]) for p in ns.get("netclass_patterns") or []]
        prio = {c["name"]: c.get("priority", 0) for c in ns.get("classes", [])}
        patterns.sort(key=lambda p: prio.get(p[1], 0))
        r = ((pro.get("board") or {}).get("design_settings") or {}).get("rules") or {}
        for k, name in (("width", "min_track_width"), ("clearance", "min_clearance"), ("via", "min_via_diameter"),
                        ("drill", "min_through_hole_diameter"), ("edge", "min_copper_edge_clearance"),
                        ("hole_hole", "min_hole_to_hole"), ("hole", "min_hole_clearance")):
            if r.get(name) is not None:
                minimum[k] = float(r[name])
    else:
        warnings.append("no .kicad_pro: default rules" if not kids(tree, "net_class") else "rules from net_class entries")
    dru = base + ".kicad_dru"
    if os.path.exists(dru) and "(rule" in open(dru).read():
        warnings.append("custom rules in .kicad_dru are ignored")
    return Rules(classes, patterns, minimum)


def place(p, at):
    """Footprint coordinates -> board (KiCad: y down, angles counter-clockwise)."""
    a = math.radians(at[2] if len(at) > 2 else 0)
    x, y = p
    return at[0] + x * math.cos(a) + y * math.sin(a), at[1] - x * math.sin(a) + y * math.cos(a)


def arc_points(s, m, e, n=16):
    """n + 1 points on the circle through start, mid, end."""
    ax, ay, bx, by, cx, cy = *s, *m, *e
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9:
        return [s, e]
    a2, b2, c2 = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
    ox = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    oy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    R, w = math.hypot(ax - ox, ay - oy), [math.atan2(p[1] - oy, p[0] - ox) for p in (s, m, e)]
    t = 2 * math.pi
    sweep = (w[2] - w[0]) % t
    if (w[1] - w[0]) % t > sweep:
        sweep -= t
    return [tuple(s)] + [(ox + R * math.cos(w[0] + sweep * k / n), oy + R * math.sin(w[0] + sweep * k / n)) for k in range(1, n)] + [tuple(e)]      # exact ends, so outlines close


def outline(e, at=(0, 0, 0)):
    """Polyline of a gr_/fp_ shape."""
    kind, P = e[0].split("_")[1], lambda n: place(nums(e, n)[:2], at)
    if kind == "line":
        return [P("start"), P("end")]
    if kind == "rect":
        (a, b), (c, d) = nums(e, "start")[:2], nums(e, "end")[:2]
        return [place(p, at) for p in ((a, b), (c, b), (c, d), (a, d), (a, b))]
    if kind == "arc":
        return arc_points(P("start"), P("mid"), P("end"))
    if kind == "circle":
        c, q = P("center"), P("end")
        R = math.dist(c, q)
        return [(c[0] + R * math.cos(k * math.pi / 24), c[1] + R * math.sin(k * math.pi / 24)) for k in range(49)]
    if kind == "poly":
        ps = [place([float(v) for v in xy[1:3]], at) for xy in kids(kid(e, "pts"), "xy")]
        return ps + ps[:1]
    raise ValueError(kind)


def text_box(e, at, text):
    """Corners of a box around a text, rather too large (the fonts are not read)."""
    pos, eff = nums(e, "at"), kid(e, "effects") or []
    font = kid(eff, "font") or []
    h, w = (nums(font, "size") or [1.27, 1.27])[:2]
    t = (nums(font, "thickness") or [0.15 * h])[0]
    just = {str(v) for v in (kid(eff, "justify") or [])[1:]}
    lines = text.split("\n")
    W, H = max(map(len, lines)) * 1.1 * w + t, (1.7 * len(lines) - 0.3) * h + t
    x = 0 if "left" in just else -W if "right" in just else -W / 2
    y = 0 if "top" in just else -H if "bottom" in just else -H / 2
    if "mirror" in just:
        x = -W - x
    here = (*place(pos[:2], at), pos[2] if len(pos) > 2 else 0)      # the angle of footprint texts is absolute
    return [place(q, here) for q in ((x - t, y - t), (x + W + t, y - t), (x + W + t, y + H + t), (x - t, y + H + t))]


def pad_item(p, at, ref, copper, net):
    number, kind, shape = str(p[1]), p[2], p[3]
    pos = nums(p, "at")
    c, (w, h) = place(pos[:2], at), nums(p, "size")[:2]
    ang = pos[2] if len(pos) > 2 else 0                      # already absolute
    drill = kid(p, "drill")
    dv = [float(v) for v in drill[1:] if not isinstance(v, list) and v != "oval"] if drill else []
    off = (nums(drill, "offset") or [0, 0]) if drill else [0, 0]
    here = lambda q: place((q[0] + off[0], q[1] + off[1]), (*c, ang))
    if shape in ("circle", "oval"):
        r, dx, dy = min(w, h) / 2, max(0, (w - h) / 2), max(0, (h - w) / 2)
        pts = [here((0, 0))] if dx == dy == 0 else [here((-dx, -dy)), here((dx, dy))]
    else:
        r = min(w, h) * (nums(p, "roundrect_rratio") or [0.25])[0] if shape == "roundrect" else 0
        ex = ey = 0
        if shape == "trapezoid":
            ey, ex = (abs(v) / 2 for v in (nums(p, "rect_delta") or [0, 0])[:2])
        a, b = w / 2 - r + ex, h / 2 - r + ey
        pts = [here(q) for q in ((-a, -b), (a, -b), (a, b), (-a, b))]
        for prim in kid(p, "primitives", []):
            if shape == "custom" and isinstance(prim, list) and prim[0].startswith("gr_"):
                lw = (nums(prim, "width") or [0])[0] / 2
                for q in outline(prim):
                    pts += [here((q[0] + sx * lw, q[1] + sy * lw)) for sx in (-1, 1) for sy in (-1, 1)]
    ls = [str(v) for v in kid(p, "layers")[1:]]
    layers = frozenset(l for l in copper if l in ls or "*.Cu" in ls or ("F&B.Cu" in ls and l in ("F.Cu", "B.Cu")))
    if kind == "np_thru_hole":
        return Item("hole", "", frozenset(copper), [c], max(dv) / 2, f"{ref}.{number}", (nums(p, "clearance") or [0])[0], drill=max(dv), centre=c)
    return Item("pad", net, layers, pts, r, f"{ref}.{number}", (nums(p, "clearance") or [0])[0],
                max(dv) if dv else 0.0, here((0, 0)), kind == "smd", int((nums(p, "zone_connect") or [-1])[0]))


def drill_shape(p, it):
    """The hole of a pad; long holes lie along the pad."""
    dv = [float(v) for v in kid(p, "drill")[1:] if not isinstance(v, list) and v != "oval"]
    pos = nums(p, "at")
    w, h = dv[0] / 2, dv[-1] / 2
    r, dx, dy = min(w, h), max(0, w - h), max(0, h - w)
    off = (nums(kid(p, "drill"), "offset") or [0, 0])[:2]    # the copper is shifted, not the hole
    ends = [place((sx * dx - off[0], sx * dy - off[1]), (*it.centre, pos[2] if len(pos) > 2 else 0)) for sx in (-1, 1)]
    return (Point(ends[0]) if dx == dy == 0 else LineString(ends)).buffer(r)


def pad_shape(it):
    return MultiPoint(it.pts).convex_hull.buffer(max(it.r, 1e-6))


def load(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    t, warn, items, edges, planes = parse(text), [], [], [], []
    rules = load_rules(path, t, warn)
    copper = [str(l[1]) for l in kid(t, "layers")[1:] if str(l[1]).endswith(".Cu")]
    copper.sort(key=lambda l: (l == "B.Cu", l != "F.Cu", int(re.sub(r"\D", "", l) or 0)))
    nets = {str(n[2]): int(n[1]) for n in kids(t, "net") if len(n) > 2}
    by_no = {str(v): k for k, v in nets.items()}

    def net_of(e):
        n = kid(e, "net")
        if not n:
            return str(kid(e, "net_name", ["", ""])[1])
        name = str(n[2]) if len(n) > 2 else str(n[1]) if isinstance(n[1], Q) else by_no.get(str(n[1]), "")
        if name:
            nets.setdefault(name, None)
        return name

    def graphic(e, at, ref=""):
        layer = str((kid(e, "layer") or ["", ""])[1])
        if e[0] in ("gr_text", "fp_text", "property"):       # letters on copper are copper
            hide = kid(e, "hide")
            if layer in copper and not (hide and str(hide[1]) != "no") and "hide" not in e:
                text = str(e[1] if e[0] == "gr_text" else e[2]).replace("${REFERENCE}", ref)
                if text.strip():
                    items.append(Item("graphic", "", frozenset([layer]), text_box(e, at, text), 0.0, "text"))
            return
        if e[0].split("_")[1] not in ("line", "rect", "arc", "circle", "poly"):
            if layer.endswith(".Cu"):
                warn.append(f"{e[0]} on {layer} ignored")
            return
        if layer == "Edge.Cuts":
            ps = outline(e, at)
            edges.extend(zip(ps, ps[1:]))
        elif layer in copper:
            st = kid(e, "stroke")
            w = ((nums(st, "width") if st else nums(e, "width")) or [0])[0]
            items.append(Item("graphic", net_of(e), frozenset([layer]), outline(e, at), w / 2, e[0]))
    for e in t:
        if isinstance(e, list) and e and e[0].startswith("gr_"):
            graphic(e, (0, 0, 0))
    for fp in kids(t, "footprint") + kids(t, "module"):
        at = nums(fp, "at")
        ref = next((str(p[2]) for p in kids(fp, "property") if p[1] == "Reference"), None) or \
            next((str(p[2]) for p in kids(fp, "fp_text") if p[1] == "reference"), "?")
        for p in kids(fp, "pad"):
            it = pad_item(p, at, ref, copper, net_of(p))
            it.clr = it.clr or (nums(fp, "clearance") or [0])[0]
            if it.layers:
                items.append(it)
            if it.kind == "pad" and it.drill:
                rest = frozenset(copper) - it.layers
                if rest:                                     # plated, but not on every layer: KiCad keeps its full shape free there, too
                    items.append(Item("hole", "", rest, it.pts, it.r, it.name, drill=it.drill, centre=it.centre))
                # copper of other nets also keeps off the hole; where the ring is thin this is the larger distance
                hole, ring = drill_shape(p, it), pad_shape(it)
                it.clr = max(it.clr, rules.minimum["hole"] - (hole.distance(ring.exterior) if ring.contains(hole) else 0))
        for e in fp:
            if isinstance(e, list) and e and (e[0].startswith("fp_") or (e[0] == "property" and kid(e, "at"))):
                graphic(e, at, ref)
    for s in kids(t, "segment") + kids(t, "arc"):
        a, b = tuple(nums(s, "start")[:2]), tuple(nums(s, "end")[:2])
        pts = arc_points(a, tuple(nums(s, "mid")[:2]), b) if s[0] == "arc" else [a, b]
        for p, q in zip(pts, pts[1:]):
            items.append(Item("track", net_of(s), frozenset([str(kid(s, "layer")[1])]), [p, q], nums(s, "width")[0] / 2))
    for v in kids(t, "via"):
        c = tuple(nums(v, "at")[:2])
        if len(v) > 1 and v[1] in ("blind", "micro"):
            warn.append("blind/micro via treated as through via")
        items.append(Item("via", net_of(v), frozenset(copper), [c], nums(v, "size")[0] / 2, "via",
                          drill=(nums(v, "drill") or [0.3])[0], centre=c))
    xs, ys = [p[0] for e in edges for p in e], [p[1] for e in edges for p in e]
    if not edges:
        raise ValueError("board has no outline on Edge.Cuts")
    size = (max(xs) - min(xs)) * (max(ys) - min(ys))
    count = {}
    for p in (p for e in edges if e[0] != e[1] for p in e):
        count[p] = count.get(p, 0) + 1
    loose, same = [p for p, c in count.items() if c % 2], {}
    for k, p in enumerate(loose):                            # KiCad closes tiny gaps in the outline, too
        for q in loose[:k]:
            if q not in same and p not in same and math.dist(p, q) <= 0.01:
                same[p] = q
    edges = [(same.get(p, p), same.get(q, q)) for p, q in edges]
    zones = []
    for z in kids(t, "zone"):
        ls = [str(v) for v in (kid(z, "layers") or kid(z, "layer"))[1:]]
        ls = [l for l in copper if l in ls or "*.Cu" in ls or ("F&B.Cu" in ls and l in ("F.Cu", "B.Cu"))]
        ps = [tuple(float(v) for v in xy[1:3]) for xy in kids(kid(kid(z, "polygon"), "pts"), "xy")]
        area = abs(sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(ps, ps[1:] + ps[:1]))) / 2
        if net_of(z) and not kid(z, "keepout"):
            cp, fill = kid(z, "connect_pads") or [], kid(z, "fill") or []
            zones.append(Zone(net_of(z), frozenset(ls), ps, (nums(cp, "clearance") or [0])[0], (nums(z, "min_thickness") or [0.25])[0], int((nums(z, "priority") or [0])[0]),
                              {"yes": "yes", "no": "no", "thru_hole_only": "thru"}.get(str(cp[1]) if len(cp) > 1 else "", "thermal"),
                              (nums(fill, "thermal_gap") or [0.5])[0], (nums(fill, "thermal_bridge_width") or [0.5])[0]))
        if kid(z, "keepout"):
            rule = {str(r[0]): str(r[1]) for r in kid(z, "keepout")[1:] if isinstance(r, list) and len(r) > 1}
            if rule.get("tracks") == rule.get("vias") == "allowed":
                continue                                     # forbids only pads, footprints or zones
            items.append(Item("keepout", "", frozenset(ls), ps, 0.0, "keepout"))
        elif net_of(z) and area > 0.8 * size:
            planes += [(net_of(z), l) for l in ls]
        else:
            warn.append(f"zone of {net_of(z) or 'no net'} is not used as a connection")
    return Board(text, copper, nets, items, edges, planes, rules, warn, zones)


def fmt(v):
    return f"{v:.6f}".rstrip("0").rstrip(".")


def add_routes(board, tracks, vias, arcs=(), zones=()):
    """New file text with tracks [(net, layer, p, q, width)], vias [(net, p, size,
    drill)], arcs [(net, layer, start, mid, end, width)] and copper zones
    [(net, layer, points, clearance)] added."""
    esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
    net = lambda n: f"(net {board.nets[n]})" if board.nets.get(n) is not None else f'(net "{esc(n)}")'
    xy = lambda k, p: f"({k} {fmt(p[0])} {fmt(p[1])})"
    out = [f'  (segment {xy("start", p)} {xy("end", q)} (width {fmt(w)}) (layer "{l}") {net(n)})'
           for n, l, p, q, w in tracks]
    out += [f'  (arc {xy("start", a)} {xy("mid", m)} {xy("end", b)} (width {fmt(w)}) (layer "{l}") {net(n)})'
            for n, l, a, m, b, w in arcs]
    out += [f'  (via {xy("at", p)} (size {fmt(d)}) (drill {fmt(h)}) (layers "F.Cu" "B.Cu") {net(n)})'
            for n, p, d, h in vias]
    for prio, (n, l, pts, clr) in enumerate(zones):          # later = higher priority
        name = f' (net_name "{esc(n)}")' if board.nets.get(n) is not None else ""
        out.append(f'  (zone {net(n)}{name} (layer "{l}") (hatch edge 0.5) (priority {prio + 1}) (connect_pads yes (clearance {fmt(clr)})) '
                   f'(min_thickness 0.2) (fill yes) (polygon (pts {" ".join(xy("xy", p) for p in pts)})))')
    body = board.text.rstrip()
    assert body.endswith(")")
    return body[:-1].rstrip() + "\n" + "\n".join(out) + "\n)\n"
