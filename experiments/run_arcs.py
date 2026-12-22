"""Routing with straight lines and tangent circular arcs (net-wise SAT).

Model per net: straight, corner, straight, ..., straight.  Straights run in
the 8 grid directions (length >= 0).  A corner turns by 45 or 90 degrees and
is one of a few discrete sizes: it leaves the incoming line t steps before the
(virtual) corner and joins the outgoing line s steps after it.
  90 degrees: s = t, quarter circle with radius t (t * sqrt 2 on diagonals)
  45 degrees: t : s ~ sqrt 2, e.g. 7 : 5; the arc uses the shorter tangent, the
              tiny remainder is straight, so the path is tangent-continuous.
All corner end points are grid points, so the state stays (x, y, direction).

Collision: every element is enclosed by its hull in the four SA9 projections
x, y, x+y, x-y (rounded outwards for arcs).  Separated hulls imply disjoint
elements, so a hit is always valid, but the test is conservative for arcs.
verify() measures true distances on finely sampled arcs.  Incomplete search:
"unknown" is not UNSAT.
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

import bitwuzla
from bitwuzla import Kind

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_custom_cnf import DIRS, make_board, signed

AX = [(1, 0), (0, 1), (1, 1), (1, -1)]
T45 = {0: [(3, 2), (7, 5), (14, 10)], 1: [(2, 3), (5, 7), (10, 14)]}      # by parity of incoming direction
T90 = [2, 5, 10]


def corner_shapes(d, sizes):
    """[(turn, t, s)] with turn in eighths of a circle."""
    out = []
    for sign in (1, -1):
        out += [(sign, t, s) for t, s in T45[d % 2][:sizes]]
        out += [(2 * sign, t, t) for t in T90[:sizes]]
    return out


def arc(p, d, turn, t, s, step=0.05):
    """(points on the corner from p, radius); starts/ends with exact tangents."""
    u, v = DIRS[d], DIRS[(d + turn) & 7]
    nu, nv = math.hypot(*u), math.hypot(*v)
    corner = (p[0] + u[0] * t, p[1] + u[1] * t)
    tan = min(t * nu, s * nv)
    beta = abs(turn) * math.pi / 4
    R = tan / math.tan(beta / 2)
    a = (corner[0] - u[0] / nu * tan, corner[1] - u[1] / nu * tan)
    # DIRS runs clockwise, so a positive turn has its centre to the right
    sg = 1 if turn > 0 else -1
    c = (a[0] + sg * u[1] / nu * R, a[1] - sg * u[0] / nu * R)
    n = max(2, int(R * beta / step))
    w0 = math.atan2(a[1] - c[1], a[0] - c[0])
    pts = [(c[0] + R * math.cos(w0 - sg * beta * k / n), c[1] + R * math.sin(w0 - sg * beta * k / n))
           for k in range(n + 1)]
    end = (corner[0] + v[0] * s, corner[1] + v[1] * s)
    return [tuple(p)] + pts + [end], R


def hull(d, turn, t, s):
    """Offsets ((lo, hi) per axis) of the corner relative to its start point."""
    pts, _ = arc((0, 0), d, turn, t, s, 0.01)
    out = []
    for ax, ay in AX:
        v = [x * ax + y * ay for x, y in pts]
        out.append((math.floor(min(v) + 1e-6), math.ceil(max(v) - 1e-6)))
    return out


HULL = {}


def iv_points(p, q):
    return [tuple(sorted((p[0] * ax + p[1] * ay, q[0] * ax + q[1] * ay))) for ax, ay in AX]


def elements(path):
    """Constant hull intervals of a finished path [(kind, point, d, ...)]"""
    out = []
    for e in path:
        if e[0] == "line":
            out.append(iv_points(e[1], e[2]))
        else:
            _, p, d, turn, t, s = e
            out.append([(p[0] * ax + p[1] * ay + lo, p[0] * ax + p[1] * ay + hi)
                        for (ax, ay), (lo, hi) in zip(AX, HULL[d, turn, t, s])])
    return out


def route(board, net, obstacles, corners, sizes, gap, seed, limit_ms):
    """Path with exactly `corners` corners, or None."""
    tm, opts = bitwuzla.TermManager(), bitwuzla.Options()
    opts.set(bitwuzla.Option.PRODUCE_MODELS, True)
    opts.set(bitwuzla.Option.SEED, seed)
    opts.set(bitwuzla.Option.TIME_LIMIT_PER, limit_ms)
    bw = bitwuzla.Bitwuzla(tm, opts)
    T, add = tm.mk_term, bw.assert_formula
    s10, s3, s5 = tm.mk_bv_sort(10), tm.mk_bv_sort(3), tm.mk_bv_sort(5)
    c10, c3 = (lambda v: tm.mk_bv_value(s10, v & 1023)), (lambda v: tm.mk_bv_value(s3, v & 7))
    plus, eq = (lambda a, b: T(Kind.BV_ADD, [a, b])), (lambda a, b: T(Kind.EQUAL, [a, b]))
    imp, conj = (lambda a, b: T(Kind.IMPLIES, [a, b])), (lambda xs: xs[0] if len(xs) == 1 else T(Kind.AND, xs))
    size = max(board.xlim[1], board.ylim[1])

    def point(name):
        x, y = tm.mk_const(s10, "x" + name), tm.mk_const(s10, "y" + name)
        for v, (lo, hi) in ((x, board.xlim), (y, board.ylim)):
            add(T(Kind.BV_SGE, [v, c10(lo)]))
            add(T(Kind.BV_SLE, [v, c10(hi)]))
        return x, y
    proj = lambda p: (p[0], p[1], plus(p[0], p[1]), T(Kind.BV_SUB, [p[0], p[1]]))

    def clear(lo, hi):
        """hull [lo, hi] (lists of alternative terms) separated from all obstacles"""
        for iv in obstacles:
            parts = []
            for k, (a, b) in enumerate(iv):
                g = gap[k]
                parts.append(conj([T(Kind.BV_SLE, [h, c10(a - g)]) for h in hi[k]]))
                parts.append(conj([T(Kind.BV_SGE, [h, c10(b + g)]) for h in lo[k]]))
            add(T(Kind.OR, parts))
    cur = tuple(c10(v) for v in board.starts[net])
    d = tm.mk_const(s3, "d0")
    trace = []
    for j in range(corners + 1):
        ln = tm.mk_const(s10, f"l{j}")
        add(T(Kind.BV_ULE, [ln, c10(size)]))
        nxt = point(f"a{j}")
        zero, neg = c10(0), T(Kind.BV_NEG, [ln])
        for k, (dx, dy) in enumerate(DIRS):
            add(imp(eq(d, c3(k)), conj([eq(nxt[0], plus(cur[0], (neg, zero, ln)[dx + 1])),
                                        eq(nxt[1], plus(cur[1], (neg, zero, ln)[dy + 1]))])))
        pa, pb = proj(cur), proj(nxt)
        both = [(a, b) for a, b in zip(pa, pb)]
        clear(both, both)
        trace.append(("line", cur, nxt))
        cur = nxt
        if j == corners:
            break
        n_shape = len(corner_shapes(0, sizes))
        sh = tm.mk_const(s5, f"s{j}")
        add(T(Kind.BV_ULT, [sh, tm.mk_bv_value(s5, n_shape)]))
        nxt, nd = point(f"b{j}"), tm.mk_const(s3, f"d{j + 1}")
        pc = proj(cur)
        lo = [tm.mk_const(s10, f"lo{j}_{k}") for k in range(4)]
        hi = [tm.mk_const(s10, f"hi{j}_{k}") for k in range(4)]
        for k in range(8):
            for i, (turn, t, s) in enumerate(corner_shapes(k, sizes)):
                u, v, h = DIRS[k], DIRS[(k + turn) & 7], HULL[k, turn, t, s]
                add(imp(conj([eq(d, c3(k)), eq(sh, tm.mk_bv_value(s5, i))]), conj(
                    [eq(nd, c3(k + turn)), eq(nxt[0], plus(cur[0], c10(u[0] * t + v[0] * s))),
                     eq(nxt[1], plus(cur[1], c10(u[1] * t + v[1] * s)))]
                    + [eq(lo[a], plus(pc[a], c10(h[a][0]))) for a in range(4)]
                    + [eq(hi[a], plus(pc[a], c10(h[a][1]))) for a in range(4)])))
        # the arc itself has to stay on the board
        for a, (l0, h0) in enumerate((board.xlim, board.ylim)):
            add(T(Kind.BV_SGE, [lo[a], c10(l0)]))
            add(T(Kind.BV_SLE, [hi[a], c10(h0)]))
        clear([(x,) for x in lo], [(x,) for x in hi])
        trace.append(("arc", cur, d, sh))
        cur, d = nxt, nd
    add(eq(cur[0], c10(board.ends[net][0])))
    add(eq(cur[1], c10(board.ends[net][1])))
    if bw.check_sat() != bitwuzla.Result.SAT:
        return None
    raw = lambda t: int(str(bw.get_value(t).value()), 2)
    pt = lambda p: tuple(signed(raw(c), 10) for c in p)
    out = []
    for e in trace:
        if e[0] == "line":
            if pt(e[1]) != pt(e[2]) or corners == 0:
                out.append(("line", pt(e[1]), pt(e[2])))
        else:
            k = raw(e[2])
            out.append(("arc", pt(e[1]), k, *corner_shapes(k, sizes)[raw(e[3])]))
    return out


def sample(path):
    pts = []
    for e in path:
        pts += [e[1], e[2]] if e[0] == "line" else arc(*e[1:])[0]
    return [p for k, p in enumerate(pts) if k == 0 or p != pts[k - 1]]


def seg_dist(a, b, c, d):
    def pt(p, u, v):
        dx, dy = v[0] - u[0], v[1] - u[1]
        n = dx * dx + dy * dy
        t = max(0, min(1, ((p[0] - u[0]) * dx + (p[1] - u[1]) * dy) / n)) if n else 0
        return math.hypot(p[0] - u[0] - t * dx, p[1] - u[1] - t * dy)
    o = lambda p, q, r: (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    if o(a, b, c) * o(a, b, d) < 0 and o(c, d, a) * o(c, d, b) < 0:
        return 0.0
    return min(pt(a, c, d), pt(b, c, d), pt(c, a, b), pt(d, a, b))


def verify(board, paths, need):
    """Independent check on sampled geometry: (problems, min distance)."""
    bad, polys = [], [sample(p) for p in paths]
    for i, p in enumerate(polys):
        if tuple(p[0]) != tuple(board.starts[i]) or math.dist(p[-1], board.ends[i]) > 1e-9:
            bad.append(f"net {i}: end points")
        if any(not (board.xlim[0] - 1e-6 <= x <= board.xlim[1] + 1e-6
                    and board.ylim[0] - 1e-6 <= y <= board.ylim[1] + 1e-6) for x, y in p):
            bad.append(f"net {i}: off board")
        dirs = [math.atan2(b[1] - a[1], b[0] - a[0]) for a, b in zip(p, p[1:]) if math.dist(a, b) > 1e-6]
        kink = max((abs((b - a + math.pi) % (2 * math.pi) - math.pi) for a, b in zip(dirs, dirs[1:])), default=0)
        if kink > 0.1:                      # sampling step 0.05 on radius >= 2
            bad.append(f"net {i}: kink {math.degrees(kink):.1f} deg")
    best = 1e9
    for i in range(len(polys)):
        for j in range(i + 1, len(polys)):
            B = list(zip(polys[j], polys[j][1:]))
            for a, b in zip(polys[i], polys[i][1:]):
                for c, d in B:
                    if max(abs(a[0] - c[0]), abs(a[1] - c[1])) - math.dist(a, b) - math.dist(c, d) < best:
                        best = min(best, seg_dist(a, b, c, d))
    if best < need - 1e-3:
        bad.append(f"distance {best:.3f}")
    return bad, best


def init_hulls():
    for d in range(8):
        for turn, t, s in corner_shapes(d, 3):
            HULL[d, turn, t, s] = hull(d, turn, t, s)


def search(a, seed, deadline, out):
    rng, board, calls = random.Random(seed), make_board(a.family, a.T, 8), 0
    gap = (a.gap, a.gap, math.ceil(a.gap * 2 ** 0.5), math.ceil(a.gap * 2 ** 0.5))
    while time.time() < deadline:
        todo, placed = rng.sample(range(a.T), a.T), {}
        for _ in range(8 * a.T):
            if not todo:
                out.put({"paths": [placed[i] for i in range(a.T)], "seed": seed, "calls": calls})
                return
            net, rip, path = todo.pop(0), [], None
            pads = [iv_points(p, p) for j in range(a.T) if j != net for p in (board.starts[j], board.ends[j])]
            while path is None and time.time() < deadline:
                obs = pads + [iv for j, q in placed.items() if j not in rip for iv in elements(q)]
                for c in range(a.corners + 1):
                    calls += 1
                    path = route(board, net, obs, c, a.sizes, gap, rng.randrange(1 << 30), a.call_ms)
                    if path:
                        break
                if path is None:
                    rest = [j for j in placed if j not in rip]
                    if not rest:
                        break
                    rip.append(rng.choice(rest))
            if path is None:
                break
            for j in rip:
                del placed[j]
            placed[net] = path
            todo += rip


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="shuffle")
    ap.add_argument("--T", type=int, default=4)
    ap.add_argument("--corners", type=int, default=5, help="max corners per net")
    ap.add_argument("--sizes", type=int, default=3, choices=[1, 2, 3], help="number of discrete arc sizes")
    ap.add_argument("--gap", type=int, default=2, help="min centre-line distance in grid units")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--call-ms", type=int, default=5000)
    ap.add_argument("--timeout", type=float, default=50)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    t0 = time.perf_counter()
    init_hulls()
    q = mp.Queue()
    ps = [mp.Process(target=search, daemon=True, args=(a, 1000 * a.seed + k, time.time() + a.timeout, q))
          for k in range(a.jobs)]
    for p in ps:
        p.start()
    hit = None
    while hit is None:
        alive = any(p.is_alive() for p in ps)
        try:
            hit = q.get(timeout=0.05)
        except queue.Empty:
            if not alive or time.perf_counter() - t0 > a.timeout + 5:
                break
    dt = time.perf_counter() - t0
    for p in ps:
        p.kill()
    board = make_board(a.family, a.T, 8)
    res = {"board": f"arcs_{a.family}{a.T}", "family": a.family, "T": a.T, "mode": "netwise_arcs", "jobs": a.jobs,
           "gap": a.gap, "result": "unknown", "verify_ok": None, "t_total_s": round(dt, 3)}
    if hit:
        bad, best = verify(board, hit["paths"], a.gap)
        res.update(hit, result="error" if bad else "sat", verify_ok=not bad, problems=bad[:5],
                   min_distance=round(best, 3), n_arcs=sum(e[0] == "arc" for p in hit["paths"] for e in p))
    with open(a.out, "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != "paths"}), flush=True)


if __name__ == "__main__":
    main()
