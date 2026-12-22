"""The op-amp board in all styles: trace, arc, iso, arc-iso, poly, arc-poly.

The net-wise SAT trace routing (opamp_board.py) fixes how the nets pass each
other; the other styles are derived from it WITHOUT further SAT calls:
  arc       corners of the traces replaced by tangent arcs (discrete radii)
  iso       the whole top side is divided among the nets (45-degree borders)
  arc-iso   the same borders with arcs
  poly      45-degree copper areas, limited to GROW around the traces
  arc-poly  the same areas with rounded corners
A gap-free partition exists exactly if disjoint trees exist, so iso loses
nothing by starting from the trees.  All geometry in units of 0.25 mm; every
result is checked (own copper kept, connected, clearance 0.25 mm).
"""
import argparse
import heapq
import json
import math
import os
import sys
import time

import shapely
from shapely.geometry import LineString, MultiPoint, Polygon, box
from shapely.ops import unary_union

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arc_contours as ac
import isolation_45_proto as iso
import opamp_board as ob

GROW, CLEAR = 3, 1.0
RADII = (6, 4, 3, 2, 1.5, 1, 0.5)
W, H = ob.BOARD


def islands(place, routes, vias):
    """[(net, copper)]: connected copper on the top layer."""
    parts = {}
    for net, x, y, w, h, _ in ob.pads_of(place) + [tuple(v) for v in vias]:
        parts.setdefault(net, []).append(box(x - w, y - h, x + w, y + h))
    for net, ts in routes.items():
        parts.setdefault(net, []).extend(LineString(t).buffer(0.5) for t in ts)
    out = []
    for net, ps in sorted(parts.items()):
        u = unary_union(ps)
        out += [(net, g) for g in (u.geoms if u.geom_type == "MultiPolygon" else [u])]
    return out


def arc_traces(place, routes, vias):
    """{net: [[('line', p, q) | ('arc', p, q, radius, sweep)]]}"""
    pads = ob.pads_of(place) + [tuple(v) for v in vias]
    isl = {}
    for net, g in islands(place, routes, vias):
        isl.setdefault(net, []).append(g)
    foreign = {n: unary_union([g for m, gs in isl.items() if m != n for g in gs]) for n in isl}
    out, n_arcs = {}, 0
    for net, ts in routes.items():
        ends = [p for t in ts for p in (tuple(t[0]), tuple(t[-1]))]
        for i, t in enumerate(ts):
            t, path, cur = [tuple(p) for p in t], [], tuple(t[0])
            room = [math.dist(a, b) for a, b in zip(t, t[1:])]
            for k in range(1, len(t) - 1):
                a, b, c = t[k - 1], t[k], t[k + 1]
                u = ((b[0] - a[0]) / math.dist(a, b), (b[1] - a[1]) / math.dist(a, b))
                v = ((c[0] - b[0]) / math.dist(b, c), (c[1] - b[1]) / math.dist(b, c))
                cross, turn = u[0] * v[1] - u[1] * v[0], math.acos(max(-1, min(1, u[0] * v[0] + u[1] * v[1])))
                if turn < 1e-6 or turn > 3:
                    continue
                for R in (16, 12, 8, 6, 4, 3, 2, 1):
                    d = R * math.tan(turn / 2)
                    # half of each neighbour edge unless the neighbour is an end point
                    la = room[k - 1] / (1 if k == 1 else 2)
                    lc = room[k] / (1 if k == len(t) - 2 else 2)
                    if d > min(la, lc) + 1e-9:
                        continue
                    p, q = (b[0] - u[0] * d, b[1] - u[1] * d), (b[0] + v[0] * d, b[1] + v[1] * d)
                    tri = Polygon([p, b, q])
                    # branches that end on the removed corner would be cut off
                    if any(tri.buffer(1e-6).intersects(shapely.Point(e)) and min(math.dist(e, p), math.dist(e, q)) > 1e-6 for e in ends):
                        continue
                    if tri.buffer(0.5).distance(foreign[net]) < CLEAR - 1e-9:
                        continue
                    if math.dist(cur, p) > 1e-9:
                        path.append(("line", cur, p))
                    path.append(("arc", p, q, R, 1 if cross > 0 else -1))
                    n_arcs += 1
                    cur = q
                    break
                else:
                    path.append(("line", cur, b))
                    cur = b
            if math.dist(cur, t[-1]) > 1e-9:
                path.append(("line", cur, t[-1]))
            out.setdefault(net, []).append(path)
    return out, n_arcs


def arc_mid(p, q, R, sg):
    m, d = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2), math.dist(p, q)
    n = ((q[1] - p[1]) / d, -(q[0] - p[0]) / d)          # right-hand side of p -> q
    s = R - math.sqrt(max(0, R * R - d * d / 4))
    return m[0] + sg * n[0] * s, m[1] + sg * n[1] * s


def sample_path(path, n=16):
    pts = [path[0][1]]
    for e in path:
        if e[0] == "arc":
            _, p, q, R, sg = e
            m, d = arc_mid(p, q, R, sg), math.dist(p, q)
            mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
            s = math.dist(m, mid)
            c = (m[0] + (mid[0] - m[0]) / s * R, m[1] + (mid[1] - m[1]) / s * R)
            w0, w1 = (math.atan2(z[1] - c[1], z[0] - c[0]) for z in (p, q))
            dw = (w1 - w0 + math.pi) % (2 * math.pi) - math.pi
            pts += [(c[0] + R * math.cos(w0 + dw * k / n), c[1] + R * math.sin(w0 + dw * k / n)) for k in range(1, n)]
        pts.append(e[2])
    return pts


def partition(isl):
    """Face labels: grow every island by distance; regions stay connected."""
    faces, _, _, edges, nbrs = iso.build_faces(W, H)
    tri = shapely.polygons([list(f) for f in faces])
    dist, labels, heap = [], [None] * len(faces), []
    for t, (_, g) in enumerate(isl):
        shapely.prepare(g)
        dist.append(shapely.distance(tri, g))
        inner = shapely.intersects(tri, g.buffer(-1e-6))
        for f in inner.nonzero()[0]:
            if labels[f] is not None:
                raise ValueError("copper too close for the partition grid")
            labels[f] = t
    fixed = [f for f, x in enumerate(labels) if x is not None]
    cent = shapely.centroid(tri)
    cd = [shapely.distance(cent, g) for _, g in isl]
    push = lambda f: [heapq.heappush(heap, (cd[labels[f]][g], g, labels[f])) for g in nbrs[f] if labels[g] is None]
    for f in fixed:
        push(f)
    while heap:
        _, f, t = heapq.heappop(heap)
        if labels[f] is None:
            labels[f] = t
            push(f)
    return labels, fixed


def merge_same_net(isl, labels):
    """Neighbouring regions of one net (GND islands) become one region."""
    _, _, _, edges, _ = iso.build_faces(W, H)
    par = list(range(len(isl)))

    def find(i):
        while par[i] != i:
            i = par[i]
        return i
    for fs in edges.values():
        if len(fs) == 2:
            a, b = (labels[f] for f in fs)
            if a != b and isl[a][0] == isl[b][0]:
                par[find(a)] = find(b)
    roots = sorted({find(i) for i in range(len(isl))})
    return [(isl[t][0], unary_union([g for i, (_, g) in enumerate(isl) if find(i) == t])) for t in roots], \
        [roots.index(find(x)) for x in labels]


def copper_from(regions, isl, grow=None):
    """Copper with full clearance inside the regions (own traces always kept)."""
    near = [g.buffer(CLEAR, join_style="mitre") for _, g in isl]
    out = []
    for t, (_, own) in enumerate(isl):
        c = regions[t].buffer(-CLEAR / 2, join_style="mitre")
        if grow:
            c = c.intersection(octagon_grow(own, grow))
        c = c.difference(unary_union([n for j, n in enumerate(near) if j != t]))
        c = c.intersection(box(1, 1, W - 1, H - 1)).union(own)
        # no slivers < 0.9; the mitre overshoots at corners, hence the intersection
        c = c.buffer(-0.45, join_style="mitre").buffer(0.45, join_style="mitre").intersection(c).union(own)
        out.append(unary_union([g for g in getattr(c, "geoms", [c]) if g.area > 1e-6 and g.intersection(own).area > 1e-3]))
    return out


def octagon_grow(g, r):
    """Minkowski sum with an octagon of inradius r (keeps 45-degree edges)."""
    k = r * (math.sqrt(2) - 1)
    o = [(r, k), (k, r), (-k, r), (-r, k), (-r, -k), (-k, -r), (k, -r), (r, -k)]
    parts = [MultiPoint([(p[0] + a, p[1] + b) for p in s for a, b in o]).convex_hull
             for q in getattr(g, "geoms", [g]) for ring in [q.exterior, *q.interiors] for s in zip(ring.coords, ring.coords[1:])]
    return unary_union(parts + [g])


def round_copper(cop, isl):
    """Largest radius per net that keeps clearance, own copper and 93 % of the area."""
    cop, used = list(cop), []
    for t, (_, own) in enumerate(isl):
        rest = unary_union([c for j, c in enumerate(cop) if j != t])
        for R in RADII:
            c = cop[t].buffer(-R, 32).buffer(2 * R, 32).buffer(-R, 32)
            c = c.union(own.buffer(0.3, 32).buffer(-0.3, 32))
            if len(pieces(c)) <= len(pieces(cop[t])) and c.area > 0.93 * cop[t].area and c.distance(rest) >= CLEAR - 1e-6 and box(1, 1, W - 1, H - 1).covers(c):
                cop[t] = c
                used.append(R)
                break
        else:
            used.append(0)
    return cop, used


def pieces(g):
    return list(getattr(g, "geoms", [g]))


def verify_copper(cop, isl):
    bad, best = [], math.inf
    for i, a in enumerate(cop):
        if not a.is_valid or len(pieces(a)) > len(pieces(isl[i][1])) or any(q.intersection(isl[i][1]).area < 1e-3 for q in pieces(a)):
            bad.append(f"{isl[i][0]}: floating copper")
        if isl[i][1].difference(a.buffer(1e-3)).area > 1e-6:
            bad.append(f"{isl[i][0]}: own copper lost")
        for j in range(i):
            best = min(best, a.distance(cop[j]))
    if best < CLEAR - 1e-3:
        bad.append(f"clearance {best * 0.25:.3f} mm")
    return bad, best * 0.25


def verify_regions(regions, isl):
    bad = [f"{isl[t][0]}: region" for t, r in enumerate(regions)
           if r.geom_type != "Polygon" or not r.is_valid or isl[t][1].difference(r.buffer(1e-6)).area > 1e-6]
    area = sum(r.area for r in regions)
    if abs(area - W * H) > 1e-3 or abs(unary_union(regions).area - W * H) > 1e-3:
        bad.append(f"partition area {area:.3f}")
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("result", help="JSON of opamp_board.py")
    ap.add_argument("--out", required=True, help="path prefix")
    ap.add_argument("--kicad", help="unrouted board of the same placement: also write .kicad_pcb files")
    a = ap.parse_args()
    with open(a.result) as f:
        src = json.load(f)
    place, routes, vias = src["place"], src["routes"], src["vias"]
    isl = islands(place, routes, vias)
    col = dict(zip(ob.NETS, ob.COL))
    stats = {}

    def done(name, t0, bad, extra, shapes=None, traces=None, border=False):
        dt = time.perf_counter() - t0
        stats[name] = {"verify_ok": not bad, "problems": bad[:5], "t_extra_s": round(dt, 2),
                       "t_total_s": round(src["t_total_s"] + dt, 2), **extra}
        if not bad:
            render(a.out + name.replace("-", "_") + ".svg", name, stats[name], place, vias, isl, col, shapes, traces, border)

    t0 = time.perf_counter()
    arcs, n = arc_traces(place, routes, vias)
    cop = [(net, unary_union([LineString(sample_path(p)).buffer(0.5) for p in ps])) for net, ps in arcs.items()]
    parts = {}
    for net, g in cop + [(p[0], box(p[1] - p[3], p[2] - p[4], p[1] + p[3], p[2] + p[4]))
                         for p in ob.pads_of(place) + [tuple(v) for v in vias]]:
        parts.setdefault(net, []).append(g)
    shp, bad, best = {net: unary_union(g) for net, g in parts.items()}, [], math.inf
    for net, g in shp.items():
        if len(getattr(g, "geoms", [g])) != sum(m == net for m, _ in isl):
            bad.append(f"{net}: not connected")
        best = min([best] + [g.distance(h) for m, h in shp.items() if m != net])
    if best < CLEAR - 1e-3:
        bad.append(f"clearance {best * 0.25:.3f} mm")
    done("arc", t0, bad, {"arcs": n, "min_clearance_mm": round(best * 0.25, 3)}, traces=arcs)

    t0 = time.perf_counter()
    labels, fixed = partition(isl)
    isl, labels = merge_same_net(isl, labels)
    labels = ac.smooth(W, H, len(isl), {}, labels, 0, fixed_faces=fixed)
    loops = ac.iso_loops(W, H, len(isl), labels)
    regions = [ac.shape(lp, {}) for lp in loops]
    t_part = time.perf_counter() - t0
    done("iso", t0, verify_regions(regions, isl), {"regions": len(isl)}, shapes=regions, border=True)

    t1 = time.perf_counter()
    tan = ac.round_iso(W, H, {}, loops, labels, 0, keep=unary_union([g for _, g in isl]).buffer(-1e-3))
    rounded = [ac.shape(lp, tan) for lp in loops]
    done("arc-iso", t1 - t_part, verify_regions(rounded, isl), {"regions": len(isl), "arcs": len(tan)}, shapes=rounded, border=True)

    t1 = time.perf_counter()
    poly = copper_from(regions, isl, GROW)
    bad, best = verify_copper(poly, isl)
    done("poly", t1 - t_part, bad, {"edges": sum(len(ac.corners(list(r.coords)[:-1])) for q in poly for p in pieces(q) for r in [p.exterior, *p.interiors]),
                                    "min_clearance_mm": round(best, 3)}, shapes=poly)
    t2 = time.perf_counter()
    rp, used = round_copper(poly, isl)
    bad, best = verify_copper(rp, isl)
    done("arc-poly", t2 - (t2 - t1) - t_part, bad, {"radii_mm": [r * 0.25 for r in used], "min_clearance_mm": round(best, 3)}, shapes=rp)

    if a.kicad:
        import kicad_io as kio
        import opamp_to_kicad as ok
        b = kio.load(a.kicad)
        xy = lambda p: (ok.OX + ok.U * p[0], ok.OY + ok.U * (H - p[1]))
        vs = [("GND", xy(v[1:3]), 0.6, 0.3) for v in vias]
        lines = [(n, "F.Cu", xy(p), xy(q), 0.25) for n, ts in routes.items() for t in ts for p, q in zip(t, t[1:])]
        al = [(n, "F.Cu", xy(e[1]), xy(e[2]), 0.25) for n, ps in arcs.items() for p in ps for e in p if e[0] == "line"]
        aa = [(n, "F.Cu", xy(e[1]), xy(arc_mid(*e[1:])), xy(e[2]), 0.25)
              for n, ps in arcs.items() for p in ps for e in p if e[0] == "arc"]
        zone = lambda shapes: [(n, "F.Cu", [xy(p) for p in q.exterior.coords[:-1]], 0.25) for n, q in
                               sorted(((isl[t][0], q) for t, g in enumerate(shapes) for q in pieces(g)), key=lambda e: -Polygon(e[1].exterior).area)]
        for name, args in (("arc", (al, vs, aa)), ("iso", (lines, vs, (), zone(regions))), ("arc_iso", (lines, vs, (), zone(rounded))),
                           ("poly", (lines, vs, (), zone(poly))), ("arc_poly", (lines, vs, (), zone(rp)))):
            if not stats[name.replace("_", "-")]["verify_ok"]:
                continue
            with open(f"{os.path.splitext(a.kicad)[0]}_{name}.kicad_pcb", "w") as f:
                f.write(kio.add_routes(b, *args))
            with open(os.path.splitext(a.kicad)[0] + ".kicad_pro") as f, \
                    open(f"{os.path.splitext(a.kicad)[0]}_{name}.kicad_pro", "w") as g:
                g.write(f.read())
    with open(a.out + "varianten.json", "w") as f:
        json.dump({"source": os.path.basename(a.result), "variants": stats}, f, indent=1)
    print(json.dumps(stats, indent=0))


TITLE = {"arc": "Leiterbahnen mit Bögen", "iso": "Isolation", "arc-iso": "Isolation mit Bögen", "poly": "Kupferpolygone",
         "arc-poly": "Kupferpolygone mit Bögen"}


def render(path, name, st, place, vias, isl, col, shapes, traces, border):
    s = 8
    X, Y = (lambda x: f"{20 + s * x:.2f}"), (lambda y: f"{76 + s * (H - y):.2f}")
    de = lambda v: f"{v:.1f}".replace(".", ",")
    info = {"arc": f"{st.get('arcs')} Bögen", "iso": f"{len(isl)} Flächen ohne Lücke", "arc-iso": f"{len(isl)} Flächen ohne Lücke, {st.get('arcs')} Bögen",
            "poly": "45-Grad-Konturen", "arc-poly": "gerundete Konturen"}[name]
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {s * W + 200} {s * H + 96}" font-family="sans-serif">',
         '<rect width="100%" height="100%" fill="#fff"/>',
         f'<text x="20" y="30" font-size="22" font-weight="bold">Audio-Vorverstärker, {TITLE[name]}: {de(st["t_total_s"])} s</text>',
         f'<text x="20" y="56" font-size="15" fill="#444">{info}. Davon {de(st["t_extra_s"])} s für diese Variante, der Rest ist '
         'Platzierung und SAT-Routing. Geprüft. GND-Fläche unten.</text>',
         f'<rect x="20" y="76" width="{s * W}" height="{s * H}" fill="#f4f7f4" stroke="#333" stroke-width="2"/>']
    for t, g in enumerate(shapes or []):
        d = " ".join("M" + " L".join(f"{X(x)},{Y(y)}" for x, y in r.coords[:-1]) + " Z" for q in pieces(g) for r in [q.exterior, *q.interiors])
        c = col[isl[t][0]]
        o.append(f'<path d="{d}" fill="{c}" fill-opacity="{0.45 if border else 0.6}" fill-rule="evenodd" stroke="{"#222" if border else c}" stroke-width="1.5"/>')
    for net, ps in (traces or {}).items():
        for p in ps:
            if not p:
                continue
            d = f"M{X(p[0][1][0])},{Y(p[0][1][1])}"
            for e in p:
                d += f" L{X(e[2][0])},{Y(e[2][1])}" if e[0] == "line" else f" A{e[3] * s} {e[3] * s} 0 0 {int(e[4] < 0)} {X(e[2][0])},{Y(e[2][1])}"
            o.append(f'<path d="{d}" fill="none" stroke="{col[net]}" stroke-width="{s}" stroke-linecap="round" stroke-linejoin="round"/>')
    for n, x, y, w, h, pin in ob.pads_of(place) + [tuple(v) for v in vias]:
        o.append(f'<rect x="{X(x - w)}" y="{Y(y + h)}" width="{2 * w * s}" height="{2 * h * s}" fill="{col[n]}" stroke="#222"><title>{pin} {n}</title></rect>')
        o.append(f'<text x="{X(x)}" y="{float(Y(y)) + 4:.1f}" font-size="11" fill="#fff" text-anchor="middle">{pin.split(".")[1]}</text>')
    for ref, (_, val, _, _) in ob.PARTS.items():
        x0, y0, x1, y1 = ob.bbox(ref, place[ref])
        o.append(f'<text x="{X((x0 + x1) / 2)}" y="{float(Y(y1)) - 4:.1f}" font-size="13" font-weight="bold" text-anchor="middle" '
                 f'stroke="#fff" stroke-width="3" paint-order="stroke">{ref} {val}</text>')
    for k, n in enumerate(ob.NETS):
        o.append(f'<rect x="{s * W + 40}" y="{90 + 26 * k}" width="18" height="14" fill="{col[n]}"/><text x="{s * W + 66}" y="{102 + 26 * k}" font-size="14">{n}</text>')
    with open(path, "w") as f:
        f.write("\n".join(o + ["</svg>"]) + "\n")


if __name__ == "__main__":
    main()
