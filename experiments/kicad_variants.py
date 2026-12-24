"""Derive the other styles from a routed KiCad board: arc, iso, arc-iso, poly, arc-poly.

  python experiments/kicad_variants.py airbag.kicad_pcb --out airbag_varianten

The SAT routing fixes how the nets pass each other; nothing is solved again.
Every signal layer is treated separately, planes stay as they are.
  arc       corners of the tracks replaced by tangent arcs
  iso       the whole layer is divided among the nets, borders at 45 degrees
  arc-iso   the same borders with rounded corners
  poly      copper areas with 45-degree edges, at most GROW around the tracks
  arc-poly  the same areas with rounded corners
Borders start as the Voronoi diagram of the copper, i.e. midway between two
nets, and are then straightened to 45-degree lines as long as half of the
clearance of the two net classes is kept on both sides.  The tracks stay in the
file; the areas are copper zones.  verify() repeats all checks on the result.
"""
import argparse
import json
import math
import os
import re
import sys
import time

import numpy as np
import shapely
from scipy.spatial import Voronoi
from shapely import STRtree
from shapely.geometry import LineString, MultiPoint, Point, Polygon
from shapely.ops import linemerge, polygonize, unary_union

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kicad_io as kio
from kicad_route import components, shape

STEP, GROW, THIN = 0.05, 0.5, 0.2                            # mm: sampling, polygon growth, thinnest zone copper
RADII = (4, 3, 2, 1.5, 1, 0.75, 0.5, 0.35, 0.25, 0.15, 0.1)
MITRE = {"join_style": "mitre", "mitre_limit": 1.1}          # 45-degree corners stay, sharp ones are cut


def parts(g):
    return [p for p in getattr(g, "geoms", [g]) if not p.is_empty]


def merged(lines):
    """Chains between branch points."""
    g = unary_union(lines)
    return parts(g if g.geom_type == "LineString" else linemerge(g))


def polygons(g):
    return [p for p in parts(g) if p.geom_type == "Polygon"]


class Layer:
    """Copper islands of one layer: net, shape; nets without name stay separate."""

    def __init__(self, board, name, area):
        self.b, self.name, self.area = board, name, area
        self.items = [i for i in board.items if name in i.layers and i.kind in ("pad", "track", "via", "graphic")]
        by = {}
        for k, i in enumerate(self.items):
            by.setdefault(i.net or f"\0{k}", []).append(shape(i))
        self.isl = [(net, g) for net, gs in by.items() for g in polygons(unary_union(gs))]
        self.tree = STRtree([g for _, g in self.isl])
        self.clr = [self.clearance(n) for n, _ in self.isl]
        self.block = unary_union([shape(i).buffer(board.rules.minimum["hole"] if i.kind == "hole" else 0)
                                  for i in board.items if name in i.layers and i.kind in ("hole", "keepout")])
        self.edge = max(board.rules.minimum["edge"], 0.01)

    def clearance(self, net):
        return max(self.b.rules.of("" if net[0] == "\0" else net)["clearance"], self.b.rules.minimum["clearance"])

    # ---- borders ----
    def borders(self):
        """[(chain of points, island a, island b)], midway between different nets."""
        pts, own = [], []
        for k, (_, g) in enumerate(self.isl):
            for ring in [g.exterior, *g.interiors]:
                n = max(8, math.ceil(ring.length / STEP))
                pts.append(shapely.get_coordinates(shapely.line_interpolate_point(ring, np.arange(n) / n, normalized=True)))
                own += [k] * n
        x0, y0, x1, y1 = self.area.bounds
        far = [(x0 - 900, y0 - 910), (x1 + 920, y0 - 930), (x0 - 940, y1 + 950), (x1 + 960, y1 + 970)]
        v = Voronoi(np.vstack(pts + [far]))
        own = np.array(own + [-1] * 4)
        net = np.array([hash(n) for n, _ in self.isl] + [0])
        lines = {}
        for (a, b), (p, q) in zip(own[v.ridge_points], v.ridge_vertices):
            if p >= 0 and q >= 0 and a >= 0 and b >= 0 and net[a] != net[b]:
                key = tuple(sorted((self.isl[a][0], self.isl[b][0])))
                s, t = tuple(v.vertices[p].round(6)), tuple(v.vertices[q].round(6))
                if s != t:
                    lines.setdefault(key, []).append(LineString([s, t]))
        out = []
        for key, ls in lines.items():
            for c in merged(ls):
                for d in parts(c.intersection(self.area)):
                    if d.geom_type == "LineString" and d.length > 1e-6:
                        out.append([[tuple(p) for p in d.coords], key])
        return out

    def straighten(self, chains):
        """45-degree polylines with few corners; returns the number of pieces left as they were."""
        need = [max(self.clearance(n) for n in key) / 2 for _, key in chains]
        self.limit = [self.near(LineString(c), r) for (c, _), r in zip(chains, need)]
        lines, left = [LineString(c) for c, _ in chains], 0
        tree = STRtree(lines)
        for k in sorted(range(len(chains)), key=lambda k: -lines[k].length):
            others = [int(j) for j in tree.query(lines[k].buffer(1.5)) if j != k]
            pts = [tuple(p) for p in lines[k].simplify(0.004).coords]
            if pts[0] == pts[-1]:                            # closed border around a pad: start at a flat point
                m = len(pts) // 2
                half = [pts[:m + 1], pts[m:]]
            else:
                half = [pts]
            out = []
            for h, part in enumerate(half):
                i, new = 0, [part[0]]
                while i < len(part) - 1:
                    j, best, step = i, None, len(part) - 1 - i
                    while step >= 1:                         # farthest reachable vertex, roughly
                        if j + step < len(part):
                            # neither the finished nor the remaining part of this border may be crossed
                            own = [LineString(q) for q in (new, out, part[j + step:], half[1] if len(half) > 1 and not h else []) if len(q) > 1]
                            c = self.knee(part, i, j + step, k, own + [lines[o] for o in others])
                            if c:
                                j, best = j + step, c
                                continue
                        step //= 2
                    if best is None:
                        j, best = i + 1, [part[i], part[i + 1]]
                        left += 1
                    new += best[1:]
                    i = j
                out += new if not out else new[1:]
            lines[k] = LineString(out)
        return [[clean(list(g.coords)), key] for g, (_, key) in zip(lines, chains)], left

    def near(self, line, need):
        """[(copper, distance to keep)]: half of the clearance, less only where the board itself is closer."""
        return [(self.isl[j][1], min(need, self.isl[j][1].distance(line) - 0.002)) for j in self.tree.query(line.buffer(need + 1.5))]

    def ok(self, line, k):
        return all(g.distance(line) >= d - 1e-6 for g, d in self.limit[k]) and self.area.covers(line)

    def knee(self, part, i, j, k, others):
        """At most two 45-degree segments from vertex i to j on the same side of everything."""
        p, q = part[i], part[j]
        dx, dy = q[0] - p[0], q[1] - p[1]
        m, ax, ay = min(abs(dx), abs(dy)), abs(dx), abs(dy)
        if max(ax, ay) < 1e-9:
            return None
        sx, sy = math.copysign(1, dx), math.copysign(1, dy)
        if m < 1e-7 or abs(ax - ay) < 1e-7:
            cand = [[p, q]]
        else:
            r = (sx * (ax - m), sy * (ay - m))
            cand = [[p, (p[0] + sx * m, p[1] + sy * m), q], [p, (p[0] + r[0], p[1] + r[1]), q]]
        old = part[i:j + 1]
        for c in cand:
            line = LineString(c)
            if not self.ok(line, k):
                continue
            if any(crossing(line, o) for o in others):
                continue
            ring = old + c[-2:0:-1]
            # nothing may lie between the old and the new line (they may cross each other)
            if len(ring) > 2 and any(len(self.tree.query(f, predicate="intersects")) for f in polygonize(unary_union(LineString(ring + ring[:1])))):
                continue
            return c
        return None

    def rounded(self, chains):
        """Replace the corners inside the chains by arcs with the largest fitting radius."""
        lines, n = [LineString(c) for c, _ in chains], 0
        tree = STRtree(lines)
        for k, (c, _) in enumerate(chains):
            others = [int(j) for j in tree.query(lines[k].buffer(1)) if j != k]
            new, m = round_corners(c, lambda old, arc: self.ok(arc, k) and not any(crossing(arc, lines[o]) for o in others))
            lines[k] = LineString(new)
            n += m
        return [[list(g.coords), key] for g, (_, key) in zip(lines, chains)], n

    def regions(self, chains):
        """[(net, polygon)] of the partition, or a problem text."""
        cut = unary_union([LineString(c) for c, _ in chains] + [self.area.exterior])
        out, used, slivers = [], set(), []
        for f in polygonize(cut):
            nets = {self.isl[j][0] for j in self.tree.query(f) if self.isl[j][1].intersection(f).area > 1e-6}
            if not nets and f.area < 1e-3:                   # two borders leaving a corner almost in parallel
                slivers.append(f)
                continue
            if len(nets) != 1:
                return f"region with nets {sorted(nets)[:4]} near {f.representative_point().wkt}"
            used.add(next(iter(nets)))
            out.append((next(iter(nets)), f))
        for f in slivers:                                    # belongs to the neighbour with the longest common border
            k = max(range(len(out)), key=lambda k: out[k][1].boundary.intersection(f.boundary).length if out[k][1].distance(f) < 1e-9 else -1)
            g = polygons(unary_union([out[k][1], f]))
            if len(g) == 1:
                out[k] = (out[k][0], g[0])
        if used != {n for n, _ in self.isl}:
            return "net without region"
        if abs(sum(f.area for _, f in out) - self.area.area) > 1e-3:
            return "partition has gaps"
        return out

    # ---- copper ----
    def copper(self, regions, grow=None):
        """[(net, polygon)]: zones inside the regions with the full class clearances."""
        polys, near = [f for _, f in regions], STRtree([f for _, f in regions])
        big = max(self.clr)
        inner = self.area.buffer(-self.edge - 0.001, **MITRE).difference(self.block)
        out = []
        for k, (net, f) in enumerate(regions):
            if net[0] == "\0":
                continue
            mine, g = self.clearance(net), f.intersection(inner)
            for j in near.query(f.buffer(big)):              # half of the clearance on this side of the border
                if j != k and regions[j][0] != net:
                    r = max(mine, self.clearance(regions[j][0]))
                    g = g.difference(polys[j].buffer(r / 2 + 0.001, **MITRE))
            own = [self.isl[j] for j in self.tree.query(f.buffer(2 * big)) if self.isl[j][0] != net]
            g = g.difference(unary_union([octagon(o, max(mine, self.clearance(n)) + 0.001) for n, o in own if o.distance(g) < max(mine, self.clearance(n)) + 0.001]))
            if grow is not None:
                g = g.intersection(unary_union([octagon_item(i, grow) for i in self.items if i.net == net and shape(i).intersects(f)]))
            g = g.buffer(-THIN / 2 - 0.005, **MITRE).buffer(THIN / 2 + 0.005, **MITRE).intersection(g)
            out += [(net, p.simplify(1e-4)) for p in self.touching(g, net)]
        return out

    def touching(self, g, net):
        own = [self.isl[j][1] for j in self.tree.query(g) if self.isl[j][0] == net] if not g.is_empty else []
        return [p for p in polygons(g) if p.area > 0.02 and any(p.intersection(o).area > 1e-3 for o in own)]

    def rounded_copper(self, zones):
        out, used = [], []
        for net, p in zones:
            for r in RADII:
                q = p.buffer(-r, 24).buffer(2 * r, 24).buffer(-r, 24).intersection(p)
                q = self.touching(q, net)
                if len(q) == 1 and q[0].area > 0.93 * p.area:
                    p, _ = q[0], used.append(r)
                    break
            else:
                used.append(0)
            out.append((net, p))
        return out, used

    def verify(self, zones):
        """(problems, smallest distance between two nets as far as zones are involved)"""
        bad, best = [], math.inf
        every = [(n, g) for n, g in zones] + self.isl
        tree = STRtree([g for _, g in every])
        inner = self.area.buffer(-self.edge + 1e-4)
        for k, (net, g) in enumerate(zones):
            if not g.is_valid:
                bad.append(f"{self.name} {net}: invalid polygon")
            if not inner.covers(g) or (not self.block.is_empty and g.intersection(self.block).area > 1e-6):
                bad.append(f"{self.name} {net}: board edge or hole")
            for j in tree.query(g, predicate="dwithin", distance=1.0):
                m, h = every[j]
                if m != net:
                    d, need = g.distance(h), max(self.clearance(net), self.clearance(m))
                    best = min(best, d)
                    if d < need - 1e-4:
                        bad.append(f"{self.name} {net}/{m.strip(chr(0))}: {d:.3f} < {need} mm")
            if not self.touching(g, net):
                bad.append(f"{self.name} {net}: floating copper")
        return bad, best


def octagon(g, r):
    """Grown by r with 45-degree edges (contains the round version)."""
    k = r * (math.sqrt(2) - 1)
    o = [(r, k), (k, r), (-k, r), (-r, k), (-r, -k), (-k, -r), (k, -r), (r, -k)]
    out = []
    for p in polygons(g):
        c = np.array(p.simplify(1e-3).exterior.coords)
        out += [MultiPoint([(x + a, y + b) for x, y in s for a, b in o]).convex_hull for s in zip(c, c[1:])] + [p]
    return unary_union(out)


def octagon_item(i, grow):
    r = i.r + grow
    k = r * (math.sqrt(2) - 1)
    o = [(r, k), (k, r), (-k, r), (-r, k), (-r, -k), (-k, -r), (k, -r), (r, -k)]
    return MultiPoint([(x + a, y + b) for x, y in i.pts for a, b in o]).convex_hull


def crossing(a, b):
    """Do two borders meet anywhere except in a common end point?"""
    if not a.intersects(b):
        return False
    x = a.intersection(b)
    if x.geom_type not in ("Point", "MultiPoint"):
        return True
    ends = [Point(p) for p in (b.coords[0], b.coords[-1])]
    return any(min(e.distance(p) for e in ends) > 1e-6 or min(p.distance(Point(q)) for q in (a.coords[0], a.coords[-1])) > 1e-6 for p in parts(x))


def clean(pts):
    """Without repeated and collinear points."""
    out = []
    for p in pts:
        if out and math.dist(out[-1], p) < 1e-9:
            continue
        while len(out) > 1:
            (ax, ay), (bx, by) = out[-2], out[-1]
            c = (bx - ax) * (p[1] - by) - (by - ay) * (p[0] - bx)
            if abs(c) < 1e-9 * max(1, math.dist(out[-2], out[-1])) and (bx - ax) * (p[0] - bx) + (by - ay) * (p[1] - by) > 0:
                out.pop()
            else:
                break
        out.append(p)
    return out


def tangent_arc(a, b, c, r):
    """(start, middle, end, points) of the arc in corner b, or None if straight."""
    la, lc = math.dist(a, b), math.dist(b, c)
    u, v = ((b[0] - a[0]) / la, (b[1] - a[1]) / la), ((c[0] - b[0]) / lc, (c[1] - b[1]) / lc)
    turn = math.acos(max(-1, min(1, u[0] * v[0] + u[1] * v[1])))
    if turn < 1e-3 or turn > 3:
        return None
    d = r * math.tan(turn / 2)
    p, q = (b[0] - u[0] * d, b[1] - u[1] * d), (b[0] + v[0] * d, b[1] + v[1] * d)
    w = (v[0] - u[0], v[1] - u[1])                           # towards the centre
    n, h = math.hypot(*w), r / math.cos(turn / 2)
    m = (b[0] + w[0] / n * (h - r), b[1] + w[1] / n * (h - r))
    return p, m, q, kio.arc_points(p, m, q, 8), d


def round_corners(c, fits):
    """Polyline with arcs; half of every inner edge belongs to each corner."""
    out, n = [c[0]], 0
    for k in range(1, len(c) - 1):
        la = math.dist(c[k - 1], c[k]) / (1 if k == 1 else 2)
        lc = math.dist(c[k], c[k + 1]) / (1 if k == len(c) - 2 else 2)
        for r in RADII:
            t = tangent_arc(c[k - 1], c[k], c[k + 1], r)
            if t and t[4] <= min(la, lc) - 1e-6 and fits(c[k], LineString([c[k - 1], *t[3], c[k + 1]])):
                out += t[3]
                n += 1
                break
        else:
            out.append(c[k])
    return out + [c[-1]], n


def arc_tracks(board, layers, tracks):
    """Tracks with rounded corners: (straight pieces, arcs, checked items)."""
    lay = {l.name: l for l in layers}
    group, straight, arcs, items = {}, [], [], []
    for t in tracks:
        group.setdefault((t.net, next(iter(t.layers)), t.r), []).append(LineString(t.pts))
    for (net, name, r), ls in sorted(group.items()):
        L = lay[name]
        # branch points and pad or via centres stay where they are
        fixed = MultiPoint([i.centre for i in L.items if i.net == net and i.centre] + [p for t in tracks if t.net == net and t.r != r and name in t.layers for p in t.pts])
        foreign = [(g, max(L.clearance(net), L.clearance(n))) for n, g in L.isl if n != net]
        tree = STRtree([g for g, _ in foreign])
        for chain in merged(ls):
            c, run = clean([tuple(p) for p in chain.coords]), []
            start = c[0]
            for k in range(1, len(c)):
                hit = None
                if k < len(c) - 1 and fixed.distance(Point(c[k])) > 0.05:
                    la = math.dist(c[k - 1], c[k]) / (1 if k == 1 else 2)
                    lc = math.dist(c[k], c[k + 1]) / (1 if k == len(c) - 2 else 2)
                    for R in RADII:
                        t = tangent_arc(c[k - 1], c[k], c[k + 1], R)
                        if not t or R < r or t[4] > min(la, lc) - 1e-6 or fixed.distance(Polygon([t[0], c[k], t[2]])) < 1e-6:
                            continue
                        g = LineString(t[3]).buffer(r)
                        if all(foreign[j][0].distance(g) >= foreign[j][1] - 1e-4 for j in tree.query(g.buffer(0.6))):
                            hit = t
                            break
                end = hit[0] if hit else c[k]
                if math.dist(start, end) > 1e-6:
                    run.append((start, end))
                if hit:
                    arcs.append((net, name, hit[0], hit[1], hit[2], 2 * r))
                    items += [kio.Item("track", net, frozenset([name]), [p, q], r) for p, q in zip(hit[3], hit[3][1:])]
                start = hit[2] if hit else c[k]
            straight += [(net, name, p, q, 2 * r) for p, q in run]
            items += [kio.Item("track", net, frozenset([name]), [p, q], r) for p, q in run]
    return straight, arcs, items


def strip_tracks(text):
    """Board text without tracks: one per line (add_routes) or over several lines (saved by KiCad)."""
    text = re.sub(r"^\t\(segment\n.*?^\t\)\n", "", text, flags=re.S | re.M)
    text = re.sub(r"^ *\(segment .*\n", "", text, flags=re.M)
    if "(segment" in text:
        raise ValueError("unknown track format in the board file")
    return text


def write(path, board, zones=None, tracks=None, arcs=()):
    b = board
    if tracks is not None:
        b = kio.Board(strip_tracks(board.text), *[getattr(board, k) for k in ("copper", "nets", "items", "edges", "planes", "rules", "warnings", "zones")])
    zs = sorted(zones or [], key=lambda z: -Polygon(z[2].exterior).area)      # inner areas get the higher priority
    text = kio.add_routes(b, tracks or [], [], arcs, [(n, l, list(g.exterior.coords)[:-1], b.rules.of(n)["clearance"]) for n, l, g in zs])
    with open(path + ".kicad_pcb", "w", encoding="utf-8") as f:
        f.write(text)


def color(net):
    h = sum(ord(c) * 37 ** (k % 5) for k, c in enumerate(net)) % 360
    return "#d9d9d9" if net[0] == "\0" else f"hsl({h},60%,{45 + h % 3 * 8}%)"


def render(path, board, layers, title, sub, shapes, border):
    """All signal layers side by side, two per row."""
    x0, y0, x1, y1 = layers[0].area.bounds
    s, gap = 700 / max(x1 - x0, y1 - y0), 24
    w, h = s * (x1 - x0), s * (y1 - y0)
    rows = (len(layers) + 1) // 2
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {2 * w + 3 * gap:.0f} {rows * (h + 40) + 90:.0f}" font-family="sans-serif">',
         '<rect width="100%" height="100%" fill="#fff"/>', f'<text x="{gap}" y="32" font-size="24" font-weight="bold">{title}</text>',
         f'<text x="{gap}" y="58" font-size="16" fill="#444">{sub}</text>']
    esc = lambda t: t.strip("\0").replace("&", "&amp;").replace("<", "&lt;")
    for k, L in enumerate(layers):
        ox, oy = gap + k % 2 * (w + gap), 100 + k // 2 * (h + 40)
        P = lambda c: " L".join(f"{ox + s * (x - x0):.1f},{oy + s * (y - y0):.1f}" for x, y in c)
        d = lambda g: " ".join("M" + P(r.coords[:-1]) + "Z" for r in [g.exterior, *g.interiors])
        o += [f'<text x="{ox:.0f}" y="{oy - 8:.0f}" font-size="15" font-weight="bold">{L.name}</text>', f'<path d="{d(L.area)}" fill="#f4f7f4" stroke="#333" stroke-width="1.5"/>']
        for net, g in sorted(shapes[L.name], key=lambda z: -z[1].area):
            o.append(f'<path d="{d(g.simplify(0.004))}" fill="{color(net)}" fill-rule="evenodd"' + (' stroke="#222" stroke-width="0.8"' if border else "") + f'><title>{esc(net)}</title></path>')
        for i in L.items:
            if i.kind in ("pad", "via"):
                o.append(f'<path d="{d(shape(i).simplify(0.01))}" fill="{color(i.net or chr(0))}" stroke="#222" stroke-width="0.5"><title>{esc(i.name + " " + i.net)}</title></path>')
                if i.drill:
                    o.append(f'<circle cx="{ox + s * (i.centre[0] - x0):.1f}" cy="{oy + s * (i.centre[1] - y0):.1f}" r="{s * i.drill / 2:.1f}" fill="#fff"/>')
    with open(path + ".svg", "w") as f:
        f.write("\n".join(o + ["</svg>"]) + "\n")


TITLE = {"arc": "Leiterbahnen mit Bögen", "iso": "Isolation", "arc-iso": "Isolation mit Bögen", "poly": "Kupferpolygone", "arc-poly": "Kupferpolygone mit Bögen"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pcb", help="routed board")
    ap.add_argument("--out", required=True, help="path prefix, _iso etc. is appended")
    ap.add_argument("--title", default="")
    ap.add_argument("--only", choices=list(TITLE), help="one style, written as OUT.items.json (for the KiCad plugin)")
    a = ap.parse_args()
    b = kio.load(a.pcb)
    area = max(polygonize(unary_union([LineString(e) for e in b.edges])), key=lambda p: p.area)
    used = {next(iter(i.layers)) for i in b.items if i.kind == "track"}
    planes = {l for _, l in b.planes}
    layers = [Layer(b, n, area) for n in b.copper if n not in planes and (n in used or n in ("F.Cu", "B.Cu"))]
    tracks = [i for i in b.items if i.kind == "track"]
    stats, pro = {}, os.path.splitext(a.pcb)[0] + ".kicad_pro"

    def done(name, t0, bad, extra, shapes, border=False, **kw):
        st = stats[name] = {"verify_ok": not bad, "problems": bad[:6], "t_s": round(time.perf_counter() - t0, 2), **extra}
        print(name, json.dumps(st), flush=True)
        if bad:
            return
        if a.only:
            if name == a.only:
                zs = sorted(kw.get("zones") or [], key=lambda z: -Polygon(z[2].exterior).area)
                with open(a.out + ".items.json", "w") as f:
                    json.dump({"tracks": kw.get("tracks"), "arcs": kw.get("arcs", []),
                               "zones": [[n, l, list(g.exterior.coords)[:-1], b.rules.of(n)["clearance"]] for n, l, g in zs]}, f)
                sys.exit(0)
            return
        out = f"{a.out}_{name.replace('-', '_')}"
        write(out, b, **kw)
        with open(pro) as f, open(out + ".kicad_pro", "w") as g:
            g.write(f.read())
        info = ", ".join(f"{v} {k}" for k, v in (("Flächen", extra.get("areas")), ("Bögen", extra.get("arcs"))) if v)
        render(out, b, layers, f"{a.title or os.path.basename(a.out)}: {TITLE[name]}", f"{info}. Aus dem SAT-Routing abgeleitet in {st['t_s']:.1f} s, geprüft.".replace(".", ",", 0), shapes, border)

    t0 = time.perf_counter()
    # tracks inside a plane's layer can get arcs; for the other styles they stay tracks
    every = layers + [Layer(b, n, area) for n in b.copper if n in planes and n in used]
    straight, arcs, items = arc_tracks(b, every, tracks)
    import kicad_route as kr
    vias = [i for i in b.items if i.kind == "via"]
    rest = kio.Board(b.text, b.copper, b.nets, [i for i in b.items if i.kind not in ("track", "via")], b.edges, b.planes, b.rules, b.warnings, b.zones)
    bad, best = kr.check(rest, items + vias)
    shp = {L.name: [(n, g) for n in {i.net for i in items if L.name in i.layers} for g in polygons(unary_union([shape(i) for i in items if i.net == n and L.name in i.layers]))] for L in every}
    done("arc", t0, bad, {"arcs": len(arcs), "min_clearance_mm": round(best, 3)}, shp, tracks=straight, arcs=arcs)

    t0 = time.perf_counter()
    lines, reg, left, bad = {}, {}, 0, []
    for L in layers:
        lines[L.name], n = L.straighten(L.borders())
        left += n
        reg[L.name] = L.regions(lines[L.name])
        if isinstance(reg[L.name], str):
            bad.append(f"{L.name}: {reg[L.name]}")
    if bad:
        sys.exit(f"partition failed: {bad}")
    t_part = time.perf_counter() - t0

    def zones(name, t0, make, extra, border=None):
        zs, bad, best = {}, [], math.inf
        for L in layers:
            zs[L.name] = make(L)
            x, d = L.verify(zs[L.name])
            bad, best = bad + x, min(best, d)
        n = sum(map(len, zs.values()))
        done(name, t0, bad, {"areas": n, "min_clearance_mm": round(best, 3), **extra}, border or zs, border is not None,
             zones=[(net, l, g) for l, z in zs.items() for net, g in z])
        return zs

    zones("iso", t0, lambda L: L.copper(reg[L.name]), {"regions": sum(map(len, reg.values())), "pieces_not_45": left}, reg)
    t1, n, rreg = time.perf_counter() - t_part, 0, {}
    for L in layers:
        c, m = L.rounded(lines[L.name])
        n += m
        rreg[L.name] = L.regions(c)
        if isinstance(rreg[L.name], str):
            sys.exit(f"rounded partition failed: {rreg[L.name]}")
    zones("arc-iso", t1, lambda L: L.copper(rreg[L.name]), {"arcs": n}, rreg)
    t1 = time.perf_counter() - t_part
    pol = zones("poly", t1, lambda L: L.copper(reg[L.name], GROW), {})
    radii = []

    def rnd(L):
        z, r = L.rounded_copper(pol[L.name])
        radii.extend(r)
        return z
    zones("arc-poly", t1, rnd, {})
    stats["arc-poly"]["rounded_areas"] = sum(r > 0 for r in radii)
    with open(a.out + ".json", "w") as f:
        json.dump({"source": os.path.basename(a.pcb), "variants": stats}, f, indent=1)
    sys.exit(any(not s["verify_ok"] for s in stats.values()))


if __name__ == "__main__":
    main()
