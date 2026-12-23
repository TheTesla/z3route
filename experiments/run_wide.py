"""Tracks with width and copper polygons with the exact solver (exact_route.cpp).

A track covers the octagon |x|, |y| <= a, |x|+|y| <= b around its centre line.
"unsat" is a proof for tracks of this width and at most n-1 segments.  For the
polygon model of polyroute.py this is one way to find a solution (contours of
constant width: s segments give 2s+6 edges), it says nothing about contours of
other shapes.  Every polygon solution must pass polyroute.verify().
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import polyroute as pr
from run_exact import binary

DIRS = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]


def solve(pads, n, w, h, a=2, b=3, timeout=60.0, seed=1):
    """pads: [(start, end)] on the board 0..w x 0..h; result dict of the solver."""
    text = f"{len(pads)} {n} {w} {h}\n" + "".join("%d %d %d %d\n" % (*s, *e) for s, e in pads)
    return json.loads(subprocess.run([binary(), str(timeout), str(seed), str(a), str(b)], input=text, capture_output=True, text=True, check=True).stdout)


def direction(p, q):
    m = max(abs(q[0] - p[0]), abs(q[1] - p[1]))
    return DIRS.index(((q[0] - p[0]) // m, (q[1] - p[1]) // m))


def contour(path, a=2, b=3):
    """Corner points of the area of one centre line, clockwise; None if the
    track comes so close to itself that the contour is no simple 45-degree one."""
    # the edge with direction d lies on the line offset to the left of d
    off = lambda d: a if d % 2 == 0 else b              # distance along the normal (n = left of d), diagonals scaled
    ds = [direction(p, q) for p, q in zip(path, path[1:])]
    lines = [(d, path[k]) for k, d in enumerate(ds)]                         # left side forward
    lines += [((ds[-1] + t) & 7, path[-1]) for t in (1, 2, 3)]               # round the end, clockwise
    lines += [((d + 4) & 7, path[k + 1]) for k, d in reversed(list(enumerate(ds)))]
    lines += [((ds[0] + 4 + t) & 7, path[0]) for t in (1, 2, 3)]
    eq = []
    for d, (x, y) in lines:                                 # n . p = c with n = left normal (dy negated)
        nx, ny = -DIRS[d][1], DIRS[d][0]
        eq.append((nx, ny, nx * x + ny * y + off(d)))
    pts = []
    for (a1, b1, c1), (a2, b2, c2) in zip([eq[-1]] + eq[:-1], eq):
        det = a1 * b2 - a2 * b1
        x, y = c1 * b2 - c2 * b1, a1 * c2 - a2 * c1
        if det == 0 or x % det or y % det:
            return None
        pts.append((x // det, y // det))
    n = len(pts)
    for k in range(n):
        p, q = pts[k], pts[(k + 1) % n]
        if p == q or ((q[0] - p[0]) * DIRS[lines[k][0]][0] + (q[1] - p[1]) * DIRS[lines[k][0]][1]) <= 0:
            return None                                     # an edge vanished between two bends
    for i in range(n):
        for j in range(i + 2, n):
            if (i, j) != (0, n - 1) and pr.seg_touch(pts[i], pts[i + 1], pts[j], pts[(j + 1) % n]):
                return None
    return pts


def model(conts, W):
    """Variables of polyroute.Problem for given contours."""
    m, out = (1 << W) - 1, {}
    for i, pts in enumerate(conts):
        ds = [direction(p, q) for p, q in zip(pts, pts[1:] + pts[:1])]
        for k, p in enumerate(pts):
            q = pts[(k + 1) % len(pts)]
            turn = 1 if (ds[(k + 1) % len(ds)] - ds[k]) & 7 == 1 else -1
            ln = max(abs(q[0] - p[0]), abs(q[1] - p[1]))
            out.update({f"p{i}_{k}_x": p[0] & m, f"p{i}_{k}_y": p[1] & m, f"d{i}_{k}": ds[k], f"l{i}_{k}": (turn * ln) & m})
    return out


def polygons(layout, edges, a=2, b=3, timeout=60.0, seed=1):
    """Contours with at most `edges` edges for a layout with two fixed pads per net."""
    x0, y0 = layout.xlim[0], layout.ylim[0]
    pads = [tuple((p.x - x0, p.y - y0) for p in net.pads) for net in layout.nets]
    r = solve(pads, (edges - 6) // 2 + 1, layout.xlim[1] - x0, layout.ylim[1] - y0, a, b, timeout, seed)
    if r["result"] != "sat":
        return r
    conts = [contour([tuple(q) for q in p], a, b) for p in r["paths"]]
    if None in conts:
        return {**r, "result": "unknown", "why": "a track touches itself"}
    r["contours"] = [[(x + x0, y + y0) for x, y in c] for c in conts]
    W = pr.Problem(layout, edges).W
    rep = pr.verify(layout, [len(c) for c in conts], model(r["contours"], W), W=W)
    return {**r, "verify_ok": rep.ok, "problems": rep.problems[:3], "edges": [len(c) for c in conts]}


def shuffle_layout(T, pitch=8, length=40):
    """Pads on both sides in reversed order, with room to go around."""
    return pr.Layout([pr.Net(f"R{i}", [(0, pitch * i, 0), (length, pitch * (T - 1 - i), 0)], layers=(0,)) for i in range(T)],
                     xlim=(-6 * T, length + 6 * T), ylim=(-6 * T, pitch * (T - 1) + 6 * T))


def layout(name):
    kind, T = name.rstrip("0123456789"), int(name[len(name.rstrip("0123456789")):])
    return {"bus": pr.bus_layout, "staggered": pr.staggered_layout, "reversed": shuffle_layout}[kind](T)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("layouts", nargs="+", help="bus8, staggered6, reversed3, ...")
    ap.add_argument("--edges", type=int, default=12)
    ap.add_argument("--octagon", type=int, nargs=2, default=(2, 3), metavar=("A", "B"))
    ap.add_argument("--timeout", type=float, default=60)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    for name in a.layouts:
        r = polygons(layout(name), a.edges, *a.octagon, a.timeout, a.seed)
        print(json.dumps({"layout": name, **{k: v for k, v in r.items() if k not in ("paths", "contours")}}), flush=True)
