"""Copper contours and isolation boundaries made of lines and tangent arcs.

poly       Contours from the net-wise polygon SAT search with every edge at
           least 2 units long, so each corner can take an arc of tangent >= 1.
isolation  Partition from isolation_paths; boundaries are first shortened by
           moving single triangles between nets (regions stay connected).

Rounding: a corner gets one of the discrete tangent lengths TAN (radius
TAN / tan(turn / 2)); arcs meet both edges tangentially.  Sizes are raised
greedily, and only if the exact checks still hold.  So radii are chosen after
SAT, not by it.  For isolation the size belongs to the boundary VERTEX, which
both neighbouring nets share: the partition stays free of gaps.  Junctions of
three nets, point contacts and the board edge stay sharp.
verify() uses shapely on finely sampled arcs, independent of the solvers.
"""
import argparse
import json
import math
import multiprocessing as mp
import os
import queue
import random
import sys
import time

from shapely.geometry import LineString, Point, Polygon

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolation_45_proto as iso
import isolation_paths as ip
import run_poly_netwise as rp

pr = rp.pr
TAN = {"poly": (1, 1.5, 2, 3, 4, 6), "isolation": (0.25, 0.35, 0.5, 0.7, 1, 1.4, 2, 3)}


def corners(loop):
    """Loop without collinear points."""
    n = len(loop)
    out = []
    for k in range(n):
        a, b, c = loop[k - 1], loop[k], loop[(k + 1) % n]
        if abs((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])) > 1e-9:
            out.append(tuple(b))
    return out


def pieces(loop, tan):
    """[(entry, exit, radius, sweep)] per corner; radius 0 = sharp."""
    out, n = [], len(loop)
    for k, b in enumerate(loop):
        a, c, t = loop[k - 1], loop[(k + 1) % n], tan.get(b, 0)
        if not t:
            out.append((b, b, 0, 0))
            continue
        la, lc = math.dist(a, b), math.dist(b, c)
        u, v = ((b[0] - a[0]) / la, (b[1] - a[1]) / la), ((c[0] - b[0]) / lc, (c[1] - b[1]) / lc)
        cross, dot = u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1]
        turn = math.atan2(abs(cross), dot)
        out.append(((b[0] - u[0] * t, b[1] - u[1] * t), (b[0] + v[0] * t, b[1] + v[1] * t),
                    t / math.tan(turn / 2), 1 if cross > 0 else -1))
    return out


def sample(loop, tan, steps=12):
    pts = []
    for k, (p, q, R, sg) in enumerate(pieces(loop, tan)):
        if not R:
            pts.append(p)
            continue
        a = loop[k - 1]
        n = math.dist(a, loop[k])
        u = ((loop[k][0] - a[0]) / n, (loop[k][1] - a[1]) / n)
        c = (p[0] - sg * u[1] * R, p[1] + sg * u[0] * R)
        w0, w1 = math.atan2(p[1] - c[1], p[0] - c[0]), math.atan2(q[1] - c[1], q[0] - c[0])
        dw = (w1 - w0) % (2 * math.pi) if sg > 0 else -((w0 - w1) % (2 * math.pi))
        pts += [(c[0] + R * math.cos(w0 + dw * i / steps), c[1] + R * math.sin(w0 + dw * i / steps))
                for i in range(steps + 1)]
    # arcs may meet in the middle of an edge: 1e-17 of noise between the two
    # copies of that point would count as a self-intersection
    pts = [(round(x, 9), round(y, 9)) for x, y in pts]
    return [p for k, p in enumerate(pts) if p != pts[k - 1]]


def shape(loops, tan):
    """Region with holes from its loops (largest loop = outer)."""
    ps = sorted((Polygon(sample(lp, tan)) for lp in loops), key=lambda p: -p.area)
    out = ps[0]
    for h in ps[1:]:
        out = out.difference(h)
    return out


def edge_limit(loops):
    """Neighbouring corners: {vertex: {neighbour: length}} over all loops."""
    nb = {}
    for lp in loops:
        for k, v in enumerate(lp):
            for w in (lp[k - 1], lp[(k + 1) % len(lp)]):
                nb.setdefault(v, {})[w] = math.dist(v, w)
    return nb


def grow(nb, sizes, start, allowed, check):
    """Raise tangent lengths round by round while check(vertex, tan) holds."""
    tan = dict(start)
    active = set(allowed)
    for t in sizes:
        for v in sorted(active):
            if t <= tan.get(v, 0):
                continue
            old = tan.get(v)
            tan[v] = t
            if any(t + tan.get(w, 0) > ln + 1e-9 for w, ln in nb[v].items()) or not check(v, tan):
                active.discard(v)
                if old is None:
                    del tan[v]
                else:
                    tan[v] = old
    return tan


# -- polygon ---------------------------------------------------------------
def poly_loops(sol, T, n, W):
    return [[(pr.sgn8(sol[f"p{i}_{k}_x"], W), pr.sgn8(sol[f"p{i}_{k}_y"], W)) for k in range(n)]
            for i in range(T)]


def verify_poly(lay, loops, tan, gap, margin):
    """(problems, min distance between nets)"""
    bad, best = [], 1e9
    sh = [Polygon(sample(lp, tan)) for lp in loops]
    for i, s in enumerate(sh):
        if not s.is_valid:
            bad.append(f"net {i}: contour not simple")
        for j, net in enumerate(lay.nets):
            for p in net.pads:
                q = Point(p.x, p.y)
                if i == j and not (s.contains(q) and s.exterior.distance(q) >= margin - 1e-6):
                    bad.append(f"net {i}: pad not inside")
                if i != j and s.distance(q) < gap - 1e-6:
                    bad.append(f"net {i}: too close to pad of net {j}")
        for j in range(i):
            best = min(best, s.distance(sh[j]))
    if best < gap - 1e-6:
        bad.append(f"distance {best:.3f}")
    return bad, best


def round_poly(lay, loops, gap, margin):
    nb, owner = {}, {}
    for i, lp in enumerate(loops):
        nb.update(edge_limit([lp]))
        owner.update({v: i for v in lp})
    start = {v: TAN["poly"][0] for v in owner}
    cache = [Polygon(sample(lp, start)) for lp in loops]

    def check(v, tan):
        i = owner[v]
        s = Polygon(sample(loops[i], tan))
        ok = s.is_valid and all(s.contains(Point(p.x, p.y)) and s.exterior.distance(Point(p.x, p.y)) >= margin
                                for p in lay.nets[i].pads) \
            and all(j == i or s.distance(c) >= gap for j, c in enumerate(cache))
        if ok:
            cache[i] = s
        return ok
    return grow(nb, TAN["poly"][1:], start, owner, check)


def run_poly(a):
    lay = (pr.bus_layout if a.layout == "bus" else pr.staggered_layout)(a.nets, pitch=a.pitch)
    q = mp.Queue()
    t0 = time.perf_counter()
    p = mp.Process(target=rp.search, args=(lay, a.n_seg, a.box_first, 15, a.seed, time.time() + a.timeout, q, 2))
    p.start()
    hit = None
    while hit is None:
        alive = p.is_alive()
        try:
            hit = q.get(timeout=0.1)
        except queue.Empty:
            if not alive:
                break
    p.join(5)
    t_sat = time.perf_counter() - t0
    res = {"board": f"{a.layout}{a.nets}_s{a.n_seg}_p{a.pitch}", "mode": "poly_arcs", "T": a.nets,
           "result": "unknown", "verify_ok": None}
    if hit:
        loops = poly_loops(hit["sol"], a.nets, a.n_seg, pr.Problem(lay, a.n_seg).W)
        rep = pr.verify(lay, a.n_seg, hit["sol"], W=pr.Problem(lay, a.n_seg).W)
        tan = round_poly(lay, loops, a.gap, a.margin)
        bad, best = verify_poly(lay, loops, tan, a.gap, a.margin)
        bad += rep.problems
        res.update(result="error" if bad else "sat", verify_ok=not bad, problems=bad[:5], min_distance=round(best, 3),
                   loops=[[lp] for lp in loops], xlim=lay.xlim, ylim=lay.ylim, gap=a.gap,
                   pads=[[(p.x, p.y) for p in n.pads] for n in lay.nets])
        res["corners"] = [[*v, t] for v, t in tan.items()]
        res["n_arcs"] = len(tan)
    res.update(t_sat_s=round(t_sat, 3), t_total_s=round(time.perf_counter() - t0, 3))
    return res


# -- isolation --------------------------------------------------------------
def smooth(W, H, T, pads, labels, seed=0, sweeps=12, fixed_faces=()):
    """Shorten the boundaries by relabelling single faces; keeps connectivity."""
    faces, fsq, _, edges, nbrs = iso.build_faces(W, H)
    fixed = {tuple(q) for ps in pads.values() for q in ps}
    rng, labels = random.Random(seed), list(labels)
    length = {}
    for (p, q), fs in edges.items():
        if len(fs) == 2:
            length[fs[0], fs[1]] = length[fs[1], fs[0]] = math.dist(p, q)
    fixed_faces = set(fixed_faces)
    free = [f for f in range(len(faces)) if fsq[f] not in fixed and f not in fixed_faces]

    def still_connected(f):
        """same-net neighbours of f stay connected without f"""
        same = [g for g in nbrs[f] if labels[g] == labels[f]]
        if len(same) < 2:
            return bool(same)
        seen, stack = {f, same[0]}, [same[0]]
        while stack:
            for g in nbrs[stack.pop()]:
                if g not in seen and labels[g] == labels[f]:
                    seen.add(g)
                    stack.append(g)
        return all(g in seen for g in same)
    for k in range(sweeps):
        rng.shuffle(free)
        moved = 0
        for f in free:
            cost = lambda lab: sum(length[f, g] for g in nbrs[f] if labels[g] != lab)
            cand = {labels[g] for g in nbrs[f]} - {labels[f]}
            if not cand:
                continue
            new = min(sorted(cand), key=cost)
            gain = cost(labels[f]) - cost(new)
            if (gain > 1e-9 or (abs(gain) < 1e-9 and k < sweeps - 4 and rng.random() < 0.5)) and still_connected(f):
                labels[f] = new
                moved += 1
        if not moved:
            break
    return labels


def iso_loops(W, H, T, labels):
    faces, _, _, edges, _ = iso.build_faces(W, H)
    b = iso.extract_region_boundaries(faces, edges, labels, T)
    return [[corners([(x / 2, y / 2) for x, y in lp]) for lp in b[t]["loops"]] for t in range(T)]


def verify_iso(W, H, pads, loops, tan, margin):
    """Regions valid, disjoint, gap-free, pads well inside. (problems, area error)"""
    bad, sh = [], [shape(lp, tan) for lp in loops]
    for t, s in enumerate(sh):
        if not s.is_valid or s.geom_type != "Polygon":
            bad.append(f"net {t}: region {s.geom_type}, valid={s.is_valid}")
        for u, ps in pads.items():
            for x, y in ps:
                q = Point(x + 0.5, y + 0.5)
                if u == t and not (s.contains(q) and s.boundary.distance(q) >= margin - 1e-6):
                    bad.append(f"net {t}: pad not inside")
        for u in range(t):
            if s.intersection(sh[u]).area > 1e-6:
                bad.append(f"nets {u}/{t} overlap")
    err = abs(sum(s.area for s in sh) - W * H)
    if err > 1e-6 * W * H:
        bad.append(f"gap area {err:.4f}")
    return bad, err


def round_iso(W, H, pads, loops, labels, margin, keep=None):
    """keep: geometry (copper) that no arc may touch."""
    faces, _, _, edges, _ = iso.build_faces(W, H)
    deg = {}
    for (p, q), fs in edges.items():
        if len(fs) == 2 and labels[fs[0]] != labels[fs[1]]:
            for v in (p, q):
                deg[v] = deg.get(v, 0) + 1
    all_loops = [lp for reg in loops for lp in reg]
    nb = edge_limit(all_loops)
    allowed = [v for v in nb if deg.get(v) == 2 and 0 < v[0] < W and 0 < v[1] < H]
    centres = [Point(x + 0.5, y + 0.5) for ps in pads.values() for x, y in ps]
    cur = {}

    def lines(tan, idx):
        pts = sample(all_loops[idx], tan)
        return LineString(pts + pts[:1])
    of = {}
    for i, lp in enumerate(all_loops):
        for v in lp:
            of.setdefault(v, set()).add(i)

    def check(v, tan):
        new = {i: lines(tan, i) for i in of[v]}
        # an arc lies inside its corner triangle; that must hold nothing else
        for i, ln in new.items():
            if any(ln.distance(c) < margin for c in centres):
                return False
        k = next(iter(of[v]))
        lp = all_loops[k]
        j = lp.index(v)
        p, q, _, _ = pieces(lp, tan)[j]
        tri = Polygon([p, v, q]).buffer(-1e-6)
        if keep is not None and keep.intersects(tri):
            return False
        return not any(tri.intersects(cur.get(i) or lines(tan, i)) for i in range(len(all_loops)) if i not in of[v])
    for i in range(len(all_loops)):
        cur[i] = lines({}, i)
    return grow(nb, TAN["isolation"], {}, allowed, check)


def run_iso(a):
    W, H, T, pads = ip.make_case(a.case)
    t0 = time.perf_counter()
    st, labels, t_sat, _ = ip.solve(W, H, T, pads, False, a.timeout)
    res = {"board": a.case, "mode": "isolation_arcs", "T": T, "result": st, "verify_ok": None}
    if labels:
        length = lambda lab: sum(math.dist(p, q) for (p, q), fs in iso.build_faces(W, H)[3].items()
                                 if len(fs) == 2 and lab[fs[0]] != lab[fs[1]])
        before = length(labels)
        labels = min((smooth(W, H, T, pads, labels, s) for s in range(a.smooth_seeds)), key=length)
        bad = ip.verify(W, H, T, pads, labels, False)
        loops = iso_loops(W, H, T, labels)
        tan = round_iso(W, H, pads, loops, labels, a.margin)
        b2, err = verify_iso(W, H, pads, loops, tan, a.margin)
        bad += b2
        res.update(result="error" if bad else "sat", verify_ok=not bad, problems=bad[:5], area_error=round(err, 9),
                   boundary_length=[round(before, 1), round(length(labels), 1)], loops=loops,
                   corners=[[*v, t] for v, t in tan.items()], n_arcs=len(tan), xlim=(0, W), ylim=(0, H),
                   pads=[[(x + 0.5, y + 0.5) for x, y in pads[t]] for t in range(T)])
    res.update(t_sat_s=round(t_sat, 3), t_total_s=round(time.perf_counter() - t0, 3))
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=["poly", "isolation"])
    ap.add_argument("--layout", choices=["bus", "staggered"], default="bus")
    ap.add_argument("--nets", type=int, default=4)
    ap.add_argument("--n-seg", type=int, default=8)
    ap.add_argument("--pitch", type=int, default=12)
    ap.add_argument("--box-first", type=int, default=5)
    ap.add_argument("--gap", type=float, default=0.7, help="poly: min distance between contours")
    ap.add_argument("--margin", type=float, default=0.3, help="min distance pad centre to contour")
    ap.add_argument("--case", default="shuffle3_big")
    ap.add_argument("--smooth-seeds", type=int, default=4)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--timeout", type=float, default=50)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    res = run_poly(a) if a.kind == "poly" else run_iso(a)
    with open(a.out, "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k not in ("loops", "corners", "pads")}), flush=True)


if __name__ == "__main__":
    main()
