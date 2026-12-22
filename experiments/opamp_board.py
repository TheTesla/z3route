"""Real circuit demo: audio preamp + Sallen-Key low-pass with a dual op-amp.

Signals on the top layer, GND as a plane on the back (every SMD GND pad gets a
stub and a via; --single-layer routes GND on top as well, which is much harder).
1 grid unit = 0.25 mm.  Trace width 0.25 mm, clearance
0.25 mm.  Placement: simulated annealing (heuristic).  Routing: net-wise SAT
with Bitwuzla; each query connects one pad to ANY point of the copper its net
already has.  Clearance is exact-or-conservative: obstacles are inflated by 2
units on x/y and 3 on x+y/x-y.  If a net is blocked, the UNSAT core names the
nets in the way and one of them is ripped up.  A separate verifier checks
connectivity and Euclidean distances.  The search is incomplete.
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
from run_custom_cnf import DIRS, inter, signed

BOARD = (120, 100)
EDGE = 2                      # centre line to board edge
GAP = (2, 2, 3, 3)            # centre-line separation on x, y, x+y, x-y
R0805 = {"1": (-4, 0, 2, 3), "2": (4, 0, 2, 3)}       # dx, dy, half w, half h
HDR = {"1": (0, 5, 3, 3), "2": (0, -5, 3, 3)}
SOIC8 = {**{str(k + 1): (-11, 7 - 5 * k, 3, 1) for k in range(4)},
         **{str(k + 5): (11, -8 + 5 * k, 3, 1) for k in range(4)}}
# ref: (footprint, value, {pin: net}, fixed (x, y) or None)
PARTS = {
    "U1": (SOIC8, "Dual-OPV", {"1": "OUTA", "2": "INA-", "3": "INA+", "4": "GND",
                               "5": "INB+", "6": "OUTB", "7": "OUTB", "8": "VCC"}, (60, 50)),
    "J1": (HDR, "5 V", {"1": "VCC", "2": "GND"}, (6, 86)),
    "J2": (HDR, "IN", {"1": "IN", "2": "GND"}, (6, 30)),
    "J3": (HDR, "OUT", {"1": "OUT", "2": "GND"}, (114, 30)),
    "C1": (R0805, "1u", {"1": "IN", "2": "INA+"}, None),
    "R1": (R0805, "100k", {"1": "INA+", "2": "VREF"}, None),
    "R2": (R0805, "10k", {"1": "VCC", "2": "VREF"}, None),
    "R3": (R0805, "10k", {"1": "VREF", "2": "GND"}, None),
    "C2": (R0805, "10u", {"1": "VREF", "2": "GND"}, None),
    "R4": (R0805, "100k", {"1": "OUTA", "2": "INA-"}, None),
    "R5": (R0805, "10k", {"1": "INA-", "2": "NG"}, None),
    "C3": (R0805, "10u", {"1": "NG", "2": "GND"}, None),
    "R6": (R0805, "10k", {"1": "OUTA", "2": "NX"}, None),
    "R7": (R0805, "10k", {"1": "NX", "2": "INB+"}, None),
    "C4": (R0805, "2n2", {"1": "NX", "2": "OUTB"}, None),
    "C5": (R0805, "1n", {"1": "INB+", "2": "GND"}, None),
    "C6": (R0805, "10u", {"1": "OUTB", "2": "OUT"}, None),
    "R8": (R0805, "100k", {"1": "OUT", "2": "GND"}, None),
    "C7": (R0805, "100n", {"1": "VCC", "2": "GND"}, None),
}
NETS = sorted({n for p in PARTS.values() for n in p[2].values()})


# The two amplifiers of the package are interchangeable (OUT, IN-, IN+).
# place["U1"] stores r + 4 for the exchanged assignment; r + 4 is the same
# rotation, so only the pin -> net map changes.
UNIT_SWAP = {"1": "7", "2": "6", "3": "5", "7": "1", "6": "2", "5": "3"}


def nets_of(ref, r):
    nets = PARTS[ref][2]
    return {p: nets[UNIT_SWAP.get(p, p)] for p in nets} if ref == "U1" and r >= 4 else nets


def rot(x, y, r):
    for _ in range(r):
        x, y = -y, x
    return x, y


def pads_of(place):
    """[(net, x, y, half_w, half_h, 'ref.pin')]"""
    out = []
    for ref, (fp, *_) in PARTS.items():
        cx, cy, r = place[ref]
        nets = nets_of(ref, r)
        for pin, (dx, dy, hw, hh) in fp.items():
            x, y = rot(dx, dy, r)
            out.append((nets[pin], cx + x, cy + y, *((hh, hw) if r % 2 else (hw, hh)), f"{ref}.{pin}"))
    return out


def bbox(ref, pos):
    cx, cy, r = pos
    xs, ys = [], []
    for dx, dy, hw, hh in PARTS[ref][0].values():
        x, y = rot(dx, dy, r)
        w, h = (hh, hw) if r % 2 else (hw, hh)
        xs += [cx + x - w, cx + x + w]
        ys += [cy + y - h, cy + y + h]
    return min(xs), min(ys), max(xs), max(ys)


def anneal(rng, gap=5, steps=25000, gnd=0.4, swap=False):
    """Placement with short nets, courtyard gap and all parts on the board.

    gnd: weight of the GND net; swap: may exchange the two amplifiers.
    """
    W, H = BOARD
    free = [r for r, p in PARTS.items() if p[3] is None]
    place = {r: (*p[3], 0) for r, p in PARTS.items() if p[3]}

    def rnd(old=None, t=1.0):
        if old is None or rng.random() < 0.1:
            return rng.randint(10, W - 10), rng.randint(10, H - 10), rng.randrange(4)
        d = max(2, int(30 * t))
        return (old[0] + rng.randint(-d, d), old[1] + rng.randint(-d, d),
                rng.randrange(4) if rng.random() < 0.3 else old[2])
    for r in free:
        place[r] = rnd()

    def cost(pl):
        c = 0.0
        pts = {}
        for net, x, y, *_ in pads_of(pl):
            pts.setdefault(net, []).append((x, y))
        # decoupling: C7 pin 1 close to the supply pin of the op-amp
        at = {p[5]: p[1:3] for p in pads_of(pl) if p[5] in ("U1.8", "C7.1")}
        c += 4 * max(abs(at["U1.8"][k] - at["C7.1"][k]) for k in (0, 1))
        for net, ps in pts.items():
            c += (gnd if net == "GND" else 1) * (max(p[0] for p in ps) - min(p[0] for p in ps)
                                                 + max(p[1] for p in ps) - min(p[1] for p in ps))
        bb = [bbox(r, pl[r]) for r in pl]
        for i, a in enumerate(bb):
            c += 20 * (max(0, 5 - a[0]) + max(0, 5 - a[1]) + max(0, a[2] - W + 5) + max(0, a[3] - H + 5)
                       if i > 3 else 0)
            for b in bb[i + 1:]:
                ox = min(a[2], b[2]) - max(a[0], b[0]) + gap
                oy = min(a[3], b[3]) - max(a[1], b[1]) + gap
                if ox > 0 and oy > 0:
                    c += 20 + 10 * min(ox, oy)
        return c
    cur = cost(place)
    for k in range(steps):
        t = 1 - k / steps
        r = "U1" if swap and rng.random() < 0.02 else rng.choice(free)
        old = place[r]
        place[r] = (*old[:2], old[2] ^ 4) if r == "U1" else rnd(old, t)
        new = cost(place)
        if new <= cur or rng.random() < math.exp((cur - new) / (25 * t * t + 0.05)):
            cur = new
        else:
            place[r] = old
    bb = [bbox(r, place[r]) for r in place]
    legal = all(min(a[2], b[2]) - max(a[0], b[0]) + gap <= 0 or min(a[3], b[3]) - max(a[1], b[1]) + gap <= 0
                for i, a in enumerate(bb) for b in bb[i + 1:]) and \
        all(a[0] >= 3 and a[1] >= 3 and a[2] <= W - 3 and a[3] <= H - 3 for a in bb)
    return place if legal else None


def seg_iv(p, q):
    f = lambda a, b: (min(a, b), max(a, b))
    return [f(p[0], q[0]), f(p[1], q[1]), f(p[0] + p[1], q[0] + q[1]), f(p[0] - p[1], q[0] - q[1])]


def pad_iv(x, y, w, h):
    return [(x - w, x + w), (y - h, y + h), (x + y - w - h, x + y + w + h), (x - y - w - h, x - y + w + h)]


def ground_vias(pads):
    """Stub + via (0.5 mm) for each SMD GND pad; None if one does not fit.

    Returns (via pads, stub traces).  Picks the free spot with most distance.
    """
    vias, stubs = [], []
    for net, x, y, w, h, name in pads:
        if net != "GND" or name[0] == "J":
            continue
        best = None
        for dx, dy in DIRS:
            for d in range(4, 9):
                v = (x + dx * d, y + dy * d)
                if not all(EDGE + 2 <= v[k] <= BOARD[k] - EDGE - 2 for k in (0, 1)):
                    continue
                room = min([min(rect_dist((x, y), v, p) - 1.5, rect_dist(v, v, p) - 2)
                            for p in pads if p[0] != net]
                           + [rect_dist(v, v, p) - 2 for p in pads if p[0] == net])
                score = min(room, 2) - 0.2 * d
                if room >= 0 and (best is None or score > best[0]):
                    best = (score, v)
        if best is None:
            return None
        vias.append(("GND", *best[1], 1, 1, f"V{len(vias) + 1}.V"))
        stubs.append([(x, y), best[1]])
    return vias, stubs


def connect(start, tree, obstacles, m, max_len, limit_ms, nulls=False):
    """Path with m points from `start` to any point of `tree` (list of segments).

    nulls=True also allows fewer segments (null segments at the end), so one
    UNSAT answer covers every smaller m.
    obstacles: {owner: [intervals]}; owner None = pads (never removable).
    Returns (points, None) or (None, set of blocking owners).
    """
    tm, opts = bitwuzla.TermManager(), bitwuzla.Options()
    opts.set(bitwuzla.Option.PRODUCE_MODELS, True)
    opts.set(bitwuzla.Option.PRODUCE_UNSAT_ASSUMPTIONS, True)
    opts.set(bitwuzla.Option.TIME_LIMIT_PER, limit_ms)
    bw = bitwuzla.Bitwuzla(tm, opts)
    T, add = tm.mk_term, bw.assert_formula
    s8, s9, s3, s11, sb = (*(tm.mk_bv_sort(w) for w in (8, 9, 3, 11)), tm.mk_bool_sort())
    c8, c9, c3 = (lambda v: tm.mk_bv_value(s8, v & 255)), (lambda v: tm.mk_bv_value(s9, v & 511)), \
        (lambda v: tm.mk_bv_value(s3, v & 7))
    X, Y = [c8(start[0])], [c8(start[1])]
    for j in range(1, m):
        X.append(tm.mk_const(s8, f"x{j}"))
        Y.append(tm.mk_const(s8, f"y{j}"))
        for v, hi in ((X[j], BOARD[0]), (Y[j], BOARD[1])):
            add(T(Kind.BV_SGE, [v, c8(EDGE)]))
            add(T(Kind.BV_SLE, [v, c8(hi - EDGE)]))
    proj = []
    for x, y in zip(X, Y):
        x9, y9 = (T(Kind.BV_SIGN_EXTEND, [v], [1]) for v in (x, y))
        proj.append((x9, y9, T(Kind.BV_ADD, [x9, y9]), T(Kind.BV_SUB, [x9, y9])))
    ends = []
    for p, q in tree:
        ends.append(T(Kind.AND, [t for v, (lo, hi) in zip(proj[-1], seg_iv(p, q)) for t in
                                 (T(Kind.BV_SGE, [v, c9(lo)]), T(Kind.BV_SLE, [v, c9(hi)]))]))
    add(ends[0] if len(ends) == 1 else T(Kind.OR, ends))
    sel = {o: tm.mk_const(sb, f"o{k}") for k, o in enumerate(o for o in obstacles if o is not None)}
    dr, total = tm.mk_const(s3, "dr"), tm.mk_bv_value(s11, 0)
    for j in range(m - 1):
        ln = tm.mk_const(s8, f"l{j}")
        add(T(Kind.BV_SGE, [ln, c8(0 if nulls and j else 1)]))
        add(T(Kind.BV_SLE, [ln, c8(max(BOARD))]))
        if nulls and j > 1:
            add(T(Kind.IMPLIES, [T(Kind.EQUAL, [prev, c8(0)]), T(Kind.EQUAL, [ln, c8(0)])]))
        prev = ln
        total = T(Kind.BV_ADD, [total, T(Kind.BV_ZERO_EXTEND, [ln], [3])])
        xp, xm = T(Kind.BV_ADD, [X[j], ln]), T(Kind.BV_SUB, [X[j], ln])
        yp, ym = T(Kind.BV_ADD, [Y[j], ln]), T(Kind.BV_SUB, [Y[j], ln])
        for k, (dx, dy) in enumerate(DIRS):
            add(T(Kind.IMPLIES, [T(Kind.EQUAL, [dr, c3(k)]), T(Kind.AND, [
                T(Kind.EQUAL, [X[j + 1], (xm, X[j], xp)[dx + 1]]),
                T(Kind.EQUAL, [Y[j + 1], (ym, Y[j], yp)[dy + 1]])])]))
        for owner, ivs in obstacles.items():
            for iv in ivs:
                parts = [] if owner is None else [T(Kind.NOT, [sel[owner]])]
                for k, (lo, hi) in enumerate(iv):
                    a, b, g = proj[j][k], proj[j + 1][k], GAP[k]
                    parts.append(T(Kind.AND, [T(Kind.BV_SLE, [a, c9(lo - g)]), T(Kind.BV_SLE, [b, c9(lo - g)])]))
                    parts.append(T(Kind.AND, [T(Kind.BV_SGE, [a, c9(hi + g)]), T(Kind.BV_SGE, [b, c9(hi + g)])]))
                add(T(Kind.OR, parts))
        if j < m - 2:
            turn = tm.mk_const(sb, f"t{j}")
            dr = T(Kind.ITE, [turn, T(Kind.BV_ADD, [dr, c3(1)]), T(Kind.BV_SUB, [dr, c3(1)])])
    add(T(Kind.BV_ULE, [total, tm.mk_bv_value(s11, max_len)]))
    r = bw.check_sat(*sel.values())
    if r == bitwuzla.Result.SAT:
        val = lambda t: signed(int(str(bw.get_value(t).value()), 2), 8)
        pts = [(val(x), val(y)) for x, y in zip(X, Y)]
        return [p for k, p in enumerate(pts) if k == 0 or p != pts[k - 1]], None
    if r == bitwuzla.Result.UNSAT:
        core = {str(t) for t in bw.get_unsat_assumptions()}
        return None, {o for o, t in sel.items() if str(t) in core}
    return None, set(sel)


def route_net(net, pads, routed, max_points, limit_ms, stats, fixed=()):
    """All pads of `net` as one tree; returns (traces, None) or (None, blockers)."""
    own = [(p[1], p[2]) for p in pads if p[0] == net]
    obs = {None: [pad_iv(*p[1:5]) for p in pads if p[0] != net]}
    for o, traces in routed.items():
        if o in fixed:
            obs[None] += [seg_iv(p, q) for t in traces for p, q in zip(t, t[1:])]
            continue
        obs[o] = [seg_iv(p, q) for t in traces for p, q in zip(t, t[1:])]
    tree, traces, todo = [(own[0], own[0])], [], own[1:]

    def dist(p):
        best = 10 ** 6
        for a, b in tree:
            n = max(abs(a[0] - b[0]), abs(a[1] - b[1]), 1)
            for k in range(n + 1):
                qx, qy = a[0] + (b[0] - a[0]) * k // n, a[1] + (b[1] - a[1]) * k // n
                best = min(best, max(abs(p[0] - qx), abs(p[1] - qy)))
        return best
    while todo:
        p = min(todo, key=dist)
        d = dist(p)
        path, core = None, set()
        # few segments and short detours first, then one query for everything
        for m, bound, nulls in [(m, d + 6 + d // 4, False) for m in (2, 3, 4)] + [
                (5, 2 * d + 40, True), (max_points, 400, True)]:
            stats["calls"] += 1
            path, core = connect(p, tree, obs, m, bound, limit_ms, nulls)
            if path:
                break
        if not path:
            return None, core
        todo.remove(p)
        traces.append(path)
        tree += list(zip(path, path[1:]))
    return traces, None


def seg_dist(a, b, c, d):
    if inter(a, b, c, d):
        return 0.0

    def pt(p, u, v):
        dx, dy = v[0] - u[0], v[1] - u[1]
        n = dx * dx + dy * dy
        t = max(0, min(1, ((p[0] - u[0]) * dx + (p[1] - u[1]) * dy) / n)) if n else 0
        return math.hypot(p[0] - u[0] - t * dx, p[1] - u[1] - t * dy)
    return min(pt(a, c, d), pt(b, c, d), pt(c, a, b), pt(d, a, b))


def rect_dist(a, b, pad):
    _, x, y, w, h, _ = pad
    if abs(a[0] - x) <= w and abs(a[1] - y) <= h:
        return 0.0
    c = [(x - w, y - h), (x + w, y - h), (x + w, y + h), (x - w, y + h)]
    return min(seg_dist(a, b, c[k], c[(k + 1) % 4]) for k in range(4))


def verify(place, routes, vias=()):
    """Independent geometric check. Returns (problems, min clearance in mm)."""
    pads, bad = pads_of(place) + [tuple(v) for v in vias], []
    segs = [(n, p, q) for n, ts in routes.items() for t in ts for p, q in zip(t, t[1:])]
    if set(routes) != set(NETS):
        bad.append("missing nets")
    best = 99.0
    for i, (n, p, q) in enumerate(segs):
        dx, dy = q[0] - p[0], q[1] - p[1]
        if not (dx or dy) or not (dx == 0 or dy == 0 or abs(dx) == abs(dy)):
            bad.append(f"{n}: illegal segment {p}->{q}")
        if not all(EDGE <= v[k] <= BOARD[k] - EDGE for v in (p, q) for k in (0, 1)):
            bad.append(f"{n}: off board")
        for o, c, d in segs[i + 1:]:
            if o != n:
                best = min(best, seg_dist(p, q, c, d) - 1)        # minus trace width
        for pad in pads:
            if pad[0] != n:
                best = min(best, rect_dist(p, q, pad) - 0.5)      # minus half width
    for i, a in enumerate(pads):
        for b in pads[i + 1:]:
            if a[0] != b[0]:
                best = min(best, math.hypot(max(0, abs(a[1] - b[1]) - a[3] - b[3]),
                                            max(0, abs(a[2] - b[2]) - a[4] - b[4])))
    if best < 1:
        bad.append(f"clearance {best * 0.25:.3f} mm")
    for n in NETS:
        items = [(p, q) for o, p, q in segs if o == n] + [((p[1], p[2]),) * 2 for p in pads if p[0] == n]
        seen, stack = {0}, [0]
        while stack:
            i = stack.pop()
            for j in range(len(items)):
                plane = vias and n == "GND" and all(
                    any(it[0] == it[1] == (p[1], p[2]) for p in pads if p[0] == n and p[5][0] in "JV")
                    for it in (items[i], items[j]))      # both go through to the back plane
                if j not in seen and (plane or inter(*items[i], *items[j])):
                    seen.add(j)
                    stack.append(j)
        if len(seen) != len(items):
            bad.append(f"{n}: not connected")
    return bad, best * 0.25


def worker(seed, args, deadline, out):
    rng, tries = random.Random(seed), 0
    while time.time() < deadline:
        tries += 1
        t0 = time.time()
        if args.place == "sat":
            import opamp_place
            place = opamp_place.place_sat(rng, args.place_s, not args.no_swap)
        else:
            place = anneal(rng) if args.place == "anneal" else anneal(rng, gnd=0, swap=not args.no_swap)
        t_place = time.time() - t0
        if place is None:
            continue
        pads, routed, stats, rips = pads_of(place), {}, {"calls": 0}, dict.fromkeys(NETS, 0)
        vias, fixed = [], ()
        if not args.single_layer:
            gnd = ground_vias(pads)
            if gnd is None:
                continue
            vias, routed["GND"], fixed = gnd[0], gnd[1], ("GND",)
            pads = pads + vias
        todo = sorted((n for n in NETS if n not in fixed), key=lambda n: (sum(p[0] == n for p in pads), rng.random()))
        t0, n_rip = time.time(), 0
        while todo and n_rip < args.max_rips and time.time() < deadline:
            net = todo.pop(0)
            drop = set()
            while True:
                rest = {o: t for o, t in routed.items() if o not in drop}
                traces, core = route_net(net, pads, rest, args.max_points, args.call_ms, stats, fixed)
                if traces or not core or time.time() > deadline:
                    break
                victim = min(core, key=lambda o: (rips[o], rng.random()))
                rips[victim] += 1
                n_rip += 1
                drop.add(victim)
            if not traces:
                break                       # blocked by pads alone: new placement
            for o in drop:
                del routed[o]
                todo.append(o)
            routed[net] = traces
        if len(routed) == len(NETS):
            size = lambda ts: sum(math.dist(p, q) for t in ts for p, q in zip(t, t[1:]))
            before = sum(map(size, routed.values()))
            for net in sorted((n for n in NETS if n not in fixed), key=lambda n: -size(routed[n])):
                rest = {o: t for o, t in routed.items() if o != net}
                new, _ = route_net(net, pads, rest, args.max_points, args.call_ms, stats, fixed)
                if new and size(new) < size(routed[net]):
                    routed[net] = new
            stats["len"] = [round(v * 0.25, 1) for v in (before, sum(map(size, routed.values())))]
            out.put({"seed": seed, "placement_try": tries, "place": place, "routes": routed, "vias": vias,
                     "t_place_s": round(t_place, 3), "t_route_s": round(time.time() - t0, 3),
                     "ripups": n_rip, "length_mm_before_after_cleanup": stats["len"], "sat_calls": stats["calls"]})
            return


COL = ["#c0392b", "#2471a3", "#1e8449", "#b7950b", "#7d3c98", "#ca6f1e", "#148f77",
       "#d4447c", "#5d6d7e", "#6e2c00", "#2e4bd8", "#7cb518"]


def render(res, path):
    s, W, H = 8, *BOARD
    X, Y = (lambda x: round(20 + s * x, 1)), (lambda y: round(76 + s * (H - y), 1))
    col = dict(zip(NETS, COL))
    f1 = lambda v: f"{v:.1f}".replace(".", ",")
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {s * W + 200} {s * H + 96}" font-family="sans-serif">',
         '<rect width="100%" height="100%" fill="#fff"/>',
         f'<text x="20" y="30" font-size="22" font-weight="bold">Audio-Vorverstärker mit Tiefpass: {f1(res["t_total_s"])} s gesamt</text>',
         f'<text x="20" y="56" font-size="15" fill="#444">{len(PARTS)} Bauteile, {len(NETS)} Netze, {"GND-Fläche unten" if res["vias"] else "eine Lage"}, '
         f'{W // 4} x {H // 4} mm. Letzter Versuch: Platzierung {f1(res["t_place_s"])} s, Routing {f1(res["t_route_s"])} s. '
         f'Abstand mind. {res["min_clearance_mm"]:.2f} mm, geprüft.</text>'.replace("0.", "0,"),
         f'<rect x="20" y="76" width="{s * W}" height="{s * H}" fill="#f4f7f4" stroke="#333" stroke-width="2"/>']
    place = res["place"]
    for ref in PARTS:
        x0, y0, x1, y1 = bbox(ref, place[ref])
        o.append(f'<rect x="{X(x0) - 4}" y="{Y(y1) - 4}" width="{s * (x1 - x0) + 8}" height="{s * (y1 - y0) + 8}" '
                 f'fill="#fff" stroke="#999" stroke-width="1.5" rx="3"/>')
    for n, ts in res["routes"].items():
        for t in ts:
            o.append(f'<polyline points="{" ".join(f"{X(x)},{Y(y)}" for x, y in t)}" fill="none" stroke="{col[n]}" '
                     f'stroke-width="{s}" stroke-linejoin="round" stroke-linecap="round"/>')
    for n, x, y, w, h, name in pads_of(place) + res["vias"]:
        o.append(f'<rect x="{X(x - w)}" y="{Y(y + h)}" width="{2 * w * s}" height="{2 * h * s}" fill="{col[n]}" '
                 f'stroke="#222" stroke-width="1"><title>{name} {n}</title></rect>')
        o.append(f'<text x="{X(x)}" y="{Y(y) + 4}" font-size="11" fill="#fff" text-anchor="middle">{name.split(".")[1]}</text>')
    for ref, (_, val, _, _) in PARTS.items():
        x0, y0, x1, y1 = bbox(ref, place[ref])
        o.append(f'<text x="{X((x0 + x1) / 2)}" y="{Y(y1) - 7}" font-size="13" font-weight="bold" text-anchor="middle" '
                 f'stroke="#fff" stroke-width="3" paint-order="stroke">{ref} {val}</text>')
    for k, n in enumerate(NETS):
        o.append(f'<rect x="{s * W + 40}" y="{90 + 26 * k}" width="18" height="14" fill="{col[n]}"/>'
                 f'<text x="{s * W + 66}" y="{102 + 26 * k}" font-size="14">{n}</text>')
    with open(path, "w") as f:
        f.write("\n".join(o + ["</svg>"]) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=55)
    ap.add_argument("--place", choices=["anneal", "anneal0", "sat"], default="anneal",
                    help="anneal0: same objective as sat (no GND length, amplifier swap)")
    ap.add_argument("--place-s", type=float, default=4, help="time budget of one SAT placement")
    ap.add_argument("--no-swap", action="store_true", help="keep the amplifier assignment (anneal0, sat)")
    ap.add_argument("--single-layer", action="store_true")
    ap.add_argument("--max-points", type=int, default=8)
    ap.add_argument("--max-rips", type=int, default=40)
    ap.add_argument("--call-ms", type=int, default=3000)
    ap.add_argument("--out", required=True, help="path without extension (.json/.svg)")
    a = ap.parse_args()
    t0, q = time.perf_counter(), mp.Queue()
    ps = [mp.Process(target=worker, daemon=True, args=(1000 * a.seed + k, a, time.time() + a.timeout, q))
          for k in range(a.jobs)]
    for p in ps:
        p.start()
    hit = None
    while hit is None:
        alive = any(p.is_alive() for p in ps)
        try:
            hit = q.get(timeout=0.1)
        except queue.Empty:
            if not alive or time.perf_counter() - t0 > a.timeout + 2:
                break
    dt = time.perf_counter() - t0
    for p in ps:
        p.kill()
    res = {"board": "opamp_preamp", "single_layer": a.single_layer, "place_mode": a.place, "swap_allowed": a.place != "anneal" and not a.no_swap, "jobs": a.jobs, "seed_arg": a.seed, "result": "unknown", "verify_ok": None,
           "t_total_s": round(dt, 3)}
    if hit:
        bad, clr = verify(hit["place"], hit["routes"], hit["vias"])
        res.update(hit, result="error" if bad else "sat", verify_ok=not bad, problems=bad[:5],
                   min_clearance_mm=round(clr, 3))
    if hit and not bad:
        render(res, a.out + ".svg")
    with open(a.out + ".json", "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k not in ("place", "routes", "vias")}))


if __name__ == "__main__":
    main()
