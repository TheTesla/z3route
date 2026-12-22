"""Route a KiCad board with net-wise SAT: tracks on two layers, vias, KiCad rules.

  python experiments/kicad_route.py board.kicad_pcb --out routed   (.kicad_pcb/.json/.svg)

Each query joins one unconnected piece of a net to any copper of that net.  A
path has 45-degree tracks and may change layer with a through via.  Width,
clearance and via size come from the net classes.  Obstacles are enlarged by
half width + clearance and rounded AWAY from the free space, so the grid never
violates a rule.  Blocked nets rip up nets named by the UNSAT core.
Existing tracks and vias are kept.  A zone covering > 80 % of the board is a
plane: its pads get a via, and other nets use that layer only with --use-planes.
check() repeats connectivity and clearances with shapely on true shapes.  It is
not a replacement for KiCad's own DRC.  Zone fills are left to KiCad (key B).
Incomplete search: "unknown" is not UNSAT.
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
from itertools import combinations

import bitwuzla
from bitwuzla import Kind
from shapely.geometry import LineString, MultiPoint, Point
from shapely.ops import polygonize, unary_union

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kicad_io as kio
from run_custom_cnf import DIRS

R2 = math.sqrt(2)
EPS = 1e-6
SEP = "|"


def shape(it):
    h = MultiPoint(it.pts).convex_hull
    return h.buffer(it.r, 32) if it.r else h


def iv_points(ps):
    f = [[p[0] for p in ps], [p[1] for p in ps], [p[0] + p[1] for p in ps], [p[0] - p[1] for p in ps]]
    return [(min(v), max(v)) for v in f]


class Router:
    def __init__(self, board, grid, layers, call_ms, max_points, eager=False):
        self.eager, self.hot = eager, set()
        self.b, self.g, self.layers, self.call_ms, self.max_points = board, grid, layers, call_ms, max_points
        mode = lambda vs: max(set(vs), key=vs.count)
        pads = [i for i in board.items if i.kind == "pad"]
        xs, ys = [p[0] for e in board.edges for p in e], [p[1] for e in board.edges for p in e]
        self.box = min(xs), min(ys), max(xs), max(ys)
        # origin: most pad centres on the grid
        self.o = [self.box[k] + (mode([round((p.centre[k] - self.box[k]) % grid, 4) % grid for p in pads]) if pads else 0)
                  - grid for k in (0, 1)]
        self.n = [math.ceil((self.box[k + 2] - self.o[k]) / grid) for k in (0, 1)]
        self.bits = max(9, (2 * sum(self.n)).bit_length() + 1)
        self.fixed = board.items
        self.calls = 0

    def mm(self, p):
        return self.o[0] + self.g * p[0], self.o[1] + self.g * p[1]

    def blocked(self, pts, r, need):
        """Integer intervals (a, b) per axis: free means v <= a or v >= b."""
        out, o = [], (self.o[0], self.o[1], self.o[0] + self.o[1], self.o[0] - self.o[1])
        for k, (lo, hi) in enumerate(iv_points(pts)):
            d = (r + need) * (R2 if k > 1 else 1)
            out.append((math.floor((lo - d - o[k]) / self.g + EPS), math.ceil((hi + d - o[k]) / self.g - EPS)))
        return out

    def access(self, it, w):
        """Grid box inside a pad (x0, x1, y0, y1) or None."""
        s = shape(it)
        for shrink in (w / 2, w / 4, 0):
            core = s.buffer(-shrink) if shrink else s
            c = [(it.centre[k] - self.o[k]) / self.g for k in (0, 1)]
            near = sorted(((x, y) for x in range(math.floor(c[0]) - 1, math.ceil(c[0]) + 2)
                           for y in range(math.floor(c[1]) - 1, math.ceil(c[1]) + 2)), key=lambda p: math.dist(p, c))
            p = next((p for p in near if core.covers(Point(self.mm(p)))), None)
            if p is None:
                continue
            b = [p[0], p[0], p[1], p[1]]
            grown = True
            while grown:
                grown = False
                for k, d in ((0, -1), (1, 1), (2, -1), (3, 1)):
                    n = list(b)
                    n[k] += d
                    if all(core.covers(Point(self.mm((x, y)))) for x in n[:2] for y in n[2:]):
                        b, grown = n, True
            return tuple(b)
        return None

    def terminals(self, comp, w):
        """[(layers, 4 integer intervals)]: centre-line points touching copper."""
        out = []
        for it in comp:
            ls = [l for l in self.layers if l in it.layers]
            if it.kind == "pad":
                a = self.access(it, w)
                if a:
                    out.append((ls, [a[:2], a[2:], (-10 ** 6, 10 ** 6), (-10 ** 6, 10 ** 6)]))
            else:                                   # tracks and vias on the grid only
                ps = [tuple((p[k] - self.o[k]) / self.g for k in (0, 1)) for p in it.pts]
                r = [tuple(round(v) for v in p) for p in ps]
                if all(math.dist(a, b) < 1e-3 for a, b in zip(ps, r)):
                    d = (r[-1][0] - r[0][0], r[-1][1] - r[0][1])
                    for q in ([r] if 0 in d or abs(d[0]) == abs(d[1]) else [[r[0]], [r[-1]]]):
                        out.append((ls, iv_points(q)))
        return out

    def connect(self, net, start, goal, others, m, max_len, vias, nulls, seed, pattern=None):
        """start/goal: terminals; others: {owner: [Item]} (None = fixed).
        pattern: fixed layer index per segment (vias where it changes).
        Returns ((points, layers per segment, via flags), None) or (None, core)."""
        self.calls += 1
        self.proved = False
        rule, mins = self.b.rules.of(net), self.b.rules.minimum
        tm, opts = bitwuzla.TermManager(), bitwuzla.Options()
        opts.set(bitwuzla.Option.PRODUCE_MODELS, True)
        opts.set(bitwuzla.Option.PRODUCE_UNSAT_ASSUMPTIONS, True)
        opts.set(bitwuzla.Option.SEED, seed)
        opts.set(bitwuzla.Option.TIME_LIMIT_PER, self.call_ms)
        bw = bitwuzla.Bitwuzla(tm, opts)
        T, add, N = tm.mk_term, bw.assert_formula, self.bits
        sn, s3, sb = tm.mk_bv_sort(N), tm.mk_bv_sort(3), tm.mk_bool_sort()
        lim = (1 << (N - 1)) - 1
        c = lambda v: tm.mk_bv_value(sn, max(-lim, min(lim, v)) & ((1 << N) - 1))
        c3 = lambda v: tm.mk_bv_value(s3, v & 7)
        true, false = tm.mk_true(), tm.mk_false()
        AND = lambda xs: xs[0] if len(xs) == 1 else T(Kind.AND, xs) if xs else true
        OR = lambda xs: xs[0] if len(xs) == 1 else T(Kind.OR, xs) if xs else false
        NOT, eq = (lambda a: T(Kind.NOT, [a])), (lambda a, b: T(Kind.EQUAL, [a, b]))
        le, ge = (lambda a, v: T(Kind.BV_SLE, [a, c(v)])), (lambda a, v: T(Kind.BV_SGE, [a, c(v)]))
        two = len(self.layers) == 2
        w2, e = rule["width"] / 2, mins["edge"]
        lo = [math.ceil((self.box[k] + w2 + e - self.o[k]) / self.g - EPS) for k in (0, 1)]
        hi = [math.floor((self.box[k + 2] - w2 - e - self.o[k]) / self.g + EPS) for k in (0, 1)]
        # Reach: every point lies on a path of length <= max_len between the
        # terminals, so obstacles with a longer detour cannot matter.
        def span_dist(iv, terms):
            return min(max(0, *(max(a - q, p - b) for (a, b), (p, q) in zip(iv[:2], t[:2]))) for _, t in terms)
        def relevant(iv):
            return span_dist(iv, start) + span_dist(iv, goal) <= max_len
        for k in (0, 1):
            for terms in (start, goal):
                lo[k] = max(lo[k], min(t[k][0] for _, t in terms) - max_len)
                hi[k] = min(hi[k], max(t[k][1] for _, t in terms) + max_len)
        P, proj = [], []
        for j in range(m):
            p = [tm.mk_const(sn, f"{a}{j}") for a in "xy"]
            for k in (0, 1):
                add(ge(p[k], lo[k]))
                add(le(p[k], hi[k]))
            P.append(p)
            proj.append((*p, T(Kind.BV_ADD, p), T(Kind.BV_SUB, p)))
        lay = [tm.mk_const(sb, f"b{j}") if two and vias else None for j in range(m - 1)]     # true = layers[1]
        only = None
        if two and not vias:                                 # whole path on one layer
            only = tm.mk_const(sb, "b")
            lay = [only] * (m - 1)

        if pattern:
            lay = [true if k else false for k in pattern]

        def on(j, layer):
            """segment j runs on `layer`"""
            if not two:
                return true if layer == self.layers[0] else false
            if pattern:
                return true if layer == self.layers[pattern[j]] else false
            return lay[j] if layer == self.layers[1] else NOT(lay[j])
        # via[j]: through via at point j; end vias connect to copper on the other layer
        via = [tm.mk_const(sb, f"v{j}") if vias else false for j in range(m)]
        if pattern:
            via = [true if 0 < j < m - 1 and pattern[j - 1] != pattern[j] else false for j in range(m)]
        elif vias:
            for j in range(1, m - 1):
                add(eq(via[j], T(Kind.XOR, [lay[j - 1], lay[j]]) if two else false))
            for sub in combinations(via, vias + 1):
                add(OR([NOT(v) for v in sub]))

        def at(j, seg, terms):
            alt = []
            for ls, iv in terms:
                lcond = OR([via[j]] + [on(seg, l) for l in ls]) if ls and ls[0] is not None else via[j]
                alt.append(AND([lcond] + [t for v, (a, b) in zip(proj[j], iv) if b - a < 10 ** 6
                                          for t in (ge(v, a), le(v, b))]))
            return OR(alt)
        add(at(0, 0, start))
        add(at(m - 1, m - 2, goal))
        sel = {o: tm.mk_const(sb, f"o{k}") for k, o in enumerate(o for o in others if o is not None)}
        dr, total = tm.mk_const(s3, "d0"), c(0)
        lens = []
        for j in range(m - 1):
            ln = tm.mk_const(sn, f"l{j}")
            add(ge(ln, 0 if nulls and j else 1))
            add(le(ln, max(self.n)))
            if nulls and j > 1 and not pattern:
                add(T(Kind.IMPLIES, [eq(lens[-1], c(0)), eq(ln, c(0))]))
            lens.append(ln)
            total = T(Kind.BV_ADD, [total, ln])
            step = [(T(Kind.BV_SUB, [v, ln]), v, T(Kind.BV_ADD, [v, ln])) for v in P[j]]
            for k, d in enumerate(DIRS):
                add(T(Kind.IMPLIES, [eq(dr, c3(k)), AND([eq(P[j + 1][a], step[a][d[a] + 1]) for a in (0, 1)])]))
            if j < m - 2:
                nd = tm.mk_const(s3, f"d{j + 1}")
                add(OR([via[j + 1], eq(nd, T(Kind.BV_ADD, [dr, c3(1)])), eq(nd, T(Kind.BV_SUB, [dr, c3(1)]))]
                       if vias else [eq(nd, T(Kind.BV_ADD, [dr, c3(1)])), eq(nd, T(Kind.BV_SUB, [dr, c3(1)]))]))
                dr = nd
        add(le(total, max_len))
        rv, rh = rule["via"] / 2, rule["drill"] / 2
        # obstacles: (owner, layers for tracks, track intervals or None, [via intervals])
        obs = []
        for owner, its in others.items():
            for it in its:
                same = it.net == net
                clr = max(rule["clearance"], it.clr, self.b.rules.of(it.net)["clearance"] if it.net else 0)
                if it.kind == "hole":
                    clr = max(clr, mins["hole"])
                if it.kind == "keepout":
                    clr = 0
                if it.kind == "edge":
                    clr = e
                iv = None if same else self.blocked(it.pts, it.r, w2 + clr)
                if iv and not relevant(iv):
                    iv = None
                vv = []
                if vias:
                    if not same:
                        vv.append(self.blocked(it.pts, it.r, rv + clr))
                    elif it.kind == "pad" and it.smd:        # no via in pad
                        vv.append(self.blocked(it.pts, it.r, rv))
                    if it.drill and it.centre:
                        vv.append(self.blocked([it.centre], it.drill / 2, rh + mins["hole_hole"]))
                    vv = [v for v in vv if relevant(v)]
                if iv or vv:
                    obs.append((owner, [l for l in self.layers if l in it.layers], iv, vv, id(it)))

        def add_obstacle(o):
            owner, ls, iv, vv, _ = o
            head = [] if owner is None else [NOT(sel[owner])]
            for l in ls if iv else ():
                for j in range(m - 1):
                    if pattern and self.layers[pattern[j]] != l:
                        continue
                    add(OR(head + ([NOT(on(j, l))] if two and not pattern else []) + [t for k, (a, b) in enumerate(iv) for t in (
                        AND([le(proj[j][k], a), le(proj[j + 1][k], a)]), AND([ge(proj[j][k], b), ge(proj[j + 1][k], b)]))]))
            for v in vv:
                for j in range(m):
                    if pattern and not (0 < j < m - 1 and pattern[j - 1] != pattern[j]):
                        continue
                    add(OR(head + [NOT(via[j])] + [t for k, (a, b) in enumerate(v)
                                                   for t in (le(proj[j][k], a), ge(proj[j][k], b))]))

        def violated(o, path):
            _, ls, iv, vv, _ = o
            pts, lays, vs = path
            pr = [(x, y, x + y, x - y) for x, y in pts]
            free = lambda ps, iv: any(all(p[k] <= a for p in ps) or all(p[k] >= b for p in ps) for k, (a, b) in enumerate(iv))
            return bool(iv and any(l in ls and not free(pr[j:j + 2], iv) for j, l in enumerate(lays))) or \
                any(hit and not free([pr[j]], v) for v in vv for j, hit in enumerate(vs))
        if vias:
            for j in range(m):
                for k in (0, 1):                             # via ring to the board edge
                    add(OR([NOT(via[j]), AND([ge(P[j][k], math.ceil((self.box[k] + rv + e - self.o[k]) / self.g - EPS)),
                                              le(P[j][k], math.floor((self.box[k + 2] - rv - e - self.o[k]) / self.g + EPS))])]))
                for i in range(j):                           # two own vias: hole distance
                    d = math.ceil((2 * rh + mins["hole_hole"]) / self.g)
                    add(OR([NOT(via[i]), NOT(via[j])] + [t for k in (0, 1) for t in (
                        T(Kind.BV_SGE, [T(Kind.BV_SUB, [P[i][k], P[j][k]]), c(d)]),
                        T(Kind.BV_SGE, [T(Kind.BV_SUB, [P[j][k], P[i][k]]), c(d)]))]))
        half = 1 << (N - 1)
        num = lambda t: (int(str(bw.get_value(t).value()), 2) ^ half) - half
        yes = lambda t: str(bw.get_value(t)) == "true"
        used = set()
        first = [o for o in obs if self.eager or o[4] in self.hot]     # hit in earlier stages
        for o in first:
            add_obstacle(o)
            used.add(o[0])
        obs = [o for o in obs if not (self.eager or o[4] in self.hot)]
        # Obstacles are added when a path hits them.  UNSAT with a subset is
        # UNSAT with all, and a returned path violates none.
        end = time.perf_counter() + self.call_ms / 1000
        while time.perf_counter() < end:
            r = bw.check_sat(*sel.values())
            if r == bitwuzla.Result.UNSAT:
                core = {str(t) for t in bw.get_unsat_assumptions()}
                self.proved = True
                return None, {o for o, t in sel.items() if str(t) in core}
            if r != bitwuzla.Result.SAT:
                break
            pts = [tuple(num(v) for v in p) for p in P]
            ls = [self.layers[1] if two and yes(l) else self.layers[0] for l in lay]
            path = pts, ls, [bool(vias) and yes(v) for v in via]
            hits = [o for o in obs if violated(o, path)]
            if not hits:
                return path, None
            obs = [o for o in obs if o not in hits]
            for o in hits:
                add_obstacle(o)
                self.hot.add(o[4])
                used.add(o[0])
        return None, used - {None}                           # timeout: nets met so far

    def items_of(self, net, path):
        pts, ls, vs = path
        rule, L = self.b.rules.of(net), frozenset(self.b.copper)
        out = [kio.Item("track", net, frozenset([l]), [self.mm(p), self.mm(q)], rule["width"] / 2)
               for p, q, l in zip(pts, pts[1:], ls) if p != q]
        done = set()
        for p, v in zip(pts, vs):
            if v and p not in done:
                done.add(p)
                out.append(kio.Item("via", net, L, [self.mm(p)], rule["via"] / 2, "via", drill=rule["drill"],
                                    centre=self.mm(p)))
        return out

    def route_net(self, net, routed, rng, state=None):
        """Connect all pieces of a net: (new items, None) or (None, core).

        state (dict) keeps finished connections and UNSAT cores between calls
        that differ only in removed nets, so nothing is solved twice.
        """
        state = {} if state is None else state
        net, _, piece = net.partition(SEP)                   # "GND|U1.5": only this pad to the plane
        own = [i for i in self.fixed if i.net == net and i.kind in ("pad", "track", "via")]
        planes = [l for n, l in self.b.planes if n == net]
        new = state.setdefault("new", [])
        comps = components(own + new, planes)
        if piece:
            comps = [c for c in comps if any(i.name == piece for i in c)]
        w = self.b.rules.of(net)["width"]
        for c in comps:
            if not self.terminals(c, w):
                raise ValueError(f"{net}: {c[0].name} has no grid point inside; use a finer --grid")
        two = len(self.layers) == 2
        while len(comps) > 1 or (planes and not any(on_plane(i, planes) for c in comps for i in c)):
            comps.sort(key=lambda c: min(i.name for i in c if i.kind == "pad"))
            terms = [self.terminals(c, w) for c in comps]
            on = [k for k, c in enumerate(comps) if any(on_plane(i, planes) for i in c)]
            plane_goal = [([l for l in self.layers if l in planes] or [None], [(-10 ** 6, 10 ** 6)] * 4)] if planes else []

            def dist(k, others):
                bx = lambda iv: (iv[0][0], iv[0][1], iv[1][0], iv[1][1])
                best = 10 ** 6
                for _, a in terms[k]:
                    for _, b in others:
                        a_, b_ = bx(a), bx(b)
                        best = min(best, max(0, a_[0] - b_[1], b_[0] - a_[1], a_[2] - b_[3], b_[2] - a_[3]))
                return best
            # stages: (points, length bound, vias, null segments, layer pattern)
            if planes:                                       # every piece goes to the plane
                k = next(k for k in range(len(comps)) if k not in on)
                goal = plane_goal + [t for i in on for t in terms[i]]
                plan = [(2, 8, 1, False, None), (3, 16, 1, False, None), (4, 40, 1, False, None), (5, 120, 2, True, None)]
            else:
                root = max(range(len(comps)), key=lambda i: len(comps[i]))
                goal = terms[root]
                k = min((i for i in range(len(comps)) if i != root), key=lambda i: dist(i, goal))
                d = dist(k, goal)
                near, far = d + 6 + d // 4, 2 * d + 40
                plan = [(m, near, 0, False, None) for m in (2, 3, 4)]
                if two:
                    ls = [{self.layers.index(l) for q, _ in t for l in q if l in self.layers} for t in (terms[k], goal)]
                    pats = [(0, 1, 1, 0), (0, 1, 1, 1), (1, 1, 1, 0), (1, 0, 0, 1)]
                    if rng.random() < 0.3:                   # slow to refute; ripping up is often cheaper
                        pats += [(0, 0, 1, 1, 0, 0), (0, 1, 1, 1, 1, 0), (0, 0, 1, 1, 1), (1, 1, 1, 0, 0)]
                    plan += [(len(q) + 1, near + 20, 2, True, q) for q in pats if q[0] in ls[0] and q[-1] in ls[1]]
                plan += [(5, far, 0, True, None)]
                if not two or rng.random() < 0.15:
                    plan += [(self.max_points, 3 * sum(self.n), 2 if two else 0, True, None)]
            path = None
            others = {**routed, None: self.fixed + new}
            self.hot = state.setdefault("hot", set())
            here = state.setdefault(("cores", len(new)), {})
            found = []
            for stage in plan:
                old = here.get(stage)
                if old is not None and old <= set(routed):   # these nets still block this stage
                    found.append(old)
                    continue
                m, bound, vias, nulls, pattern = stage
                path, core = self.connect(net, terms[k], goal, others, m, bound, vias, nulls, rng.randrange(1 << 30), pattern)
                if path:
                    break
                if self.proved:
                    here[stage] = core
                found.append(core)
            if not path:
                found = [c for c in found if c]
                if not found:
                    return None, set()
                if not two:                                  # small cores make two nets evict each other
                    return None, rng.choice(found)
                small = min(map(len, found))
                return None, rng.choice([c for c in found if len(c) <= small + 1])
            new += self.items_of(net, path)
            comps = components(own + new, planes)
            if piece:
                comps = [c for c in comps if any(i.name == piece for i in c)]
        return new, None


def on_plane(it, planes):
    return any(l in it.layers for l in planes)


def components(items, planes=()):
    """Connected pieces by true shapes; a plane joins everything touching its layer."""
    shp = [shape(i) for i in items]
    par = list(range(len(items)))

    def find(i):
        while par[i] != i:
            i = par[i]
        return i
    first = None
    for i, a in enumerate(items):
        if on_plane(a, planes):
            if first is None:
                first = i
            par[find(i)] = find(first)
        for j in range(i):
            if a.layers & items[j].layers and shp[i].intersects(shp[j]):
                par[find(i)] = find(j)
    out = {}
    for i, a in enumerate(items):
        out.setdefault(find(i), []).append(a)
    # pieces without a pad (loose tracks) need no connection
    return [c for c in out.values() if any(i.kind == "pad" for i in c)]


def check(board, new):
    """Independent DRC: (problems, min copper distance between nets in mm)."""
    items, mins, bad, best = board.items + new, board.rules.minimum, [], math.inf
    shp = [shape(i) for i in items]
    new_from = len(board.items)
    area = max(polygonize(unary_union([LineString(e) for e in board.edges])), key=lambda p: p.area, default=None)
    if area is None:
        bad.append("board outline is not closed")
    cuts = unary_union([LineString(e) for e in board.edges])
    for i in range(new_from, len(items)):
        a, ra = items[i], board.rules.of(items[i].net)
        if 2 * a.r < (ra["width"] if a.kind == "track" else ra["via"]) - EPS or (a.kind == "via" and a.drill < ra["drill"] - EPS):
            bad.append(f"{a.net}: {a.kind} too small")
        if (area is not None and not area.contains(shp[i])) or shp[i].distance(cuts) < mins["edge"] - 1e-4:
            bad.append(f"{a.net}: board edge")
        for j in range(i):
            b = items[j]
            if a.drill and b.drill and Point(a.centre).distance(Point(b.centre)) - (a.drill + b.drill) / 2 < mins["hole_hole"] - 1e-4:
                bad.append(f"{a.net}/{b.net}: hole to hole")
            if a.net == b.net and a.net:
                if a.kind == "via" and b.kind == "pad" and b.smd and shp[i].distance(shp[j]) < 1e-9 and shp[i].intersection(shp[j]).area > 1e-4:
                    bad.append(f"{a.net}: via in pad {b.name}")
                continue
            if not a.layers & b.layers:
                continue
            need = max(ra["clearance"], b.clr, board.rules.of(b.net)["clearance"] if b.net else 0,
                       mins["hole"] if b.kind == "hole" else 0)
            if b.kind == "keepout":
                need = 0
            d = shp[i].distance(shp[j])
            if b.kind != "keepout":
                best = min(best, d)
            if d < need - 1e-4 or (need == 0 and shp[i].intersects(shp[j])):
                bad.append(f"{a.net}/{b.net or b.kind}: {d:.3f} < {need} mm")
    for net in {i.net for i in board.items if i.kind == "pad" and i.net}:
        n = len(components([i for i in items if i.net == net and i.kind in ("pad", "track", "via")],
                           [l for x, l in board.planes if x == net]))
        if n > 1:
            bad.append(f"{net}: {n} pieces")
    return bad, best


def worker(path, a, seed, deadline, out):
    rng = random.Random(seed)
    board = kio.load(path)
    planes = {l for _, l in board.planes}
    layers = [l for l in a.layers.split(",") if l in board.copper and (a.use_planes or l not in planes)]
    r = Router(board, a.grid, layers, a.call_ms, a.max_points, a.eager)
    xs = (r.box[0], r.box[2])
    ys = (r.box[1], r.box[3])
    for p, q in board.edges:                                 # inner or slanted edges are obstacles
        if not ((p[0] == q[0] and p[0] in xs) or (p[1] == q[1] and p[1] in ys)):
            r.fixed = r.fixed + [kio.Item("edge", "", frozenset(board.copper), [p, q], 0.0)]
    count = {}
    for i in board.items:
        if i.kind == "pad" and i.net:
            count[i.net] = count.get(i.net, 0) + 1
    nets = [n for n in count if count[n] > 1]
    extent = {}
    for n in nets:
        b = iv_points([i.centre for i in board.items if i.kind == "pad" and i.net == n])
        extent[n] = sum(hi - lo for lo, hi in b[:2])
    for n in {p for p, _ in board.planes} & set(nets):       # one small job per pad of a plane net
        ls = [l for p, l in board.planes if p == n]
        nets.remove(n)
        for c in components([i for i in board.items if i.net == n and i.kind in ("pad", "track", "via")], ls):
            if not any(on_plane(i, ls) for i in c):
                nets.append(n + SEP + next(i.name for i in c if i.kind == "pad"))
                extent[nets[-1]] = 0
    best = {}

    def message(routed, n_rip):
        return {"seed": seed, "ripups": n_rip, "sat_calls": r.calls, "missing": sorted(set(nets) - set(routed)),
                "items": [i for t in routed.values() for i in t]}
    while time.time() < deadline:
        routed, rips, n_rip = {}, dict.fromkeys(nets, 0), 0
        # planes first, then short nets before long ones (with some noise)
        todo = sorted(nets, key=lambda n: (SEP not in n, extent[n] * rng.uniform(0.7, 1.4)))
        fails = dict.fromkeys(nets, 0)
        while todo and time.time() < deadline and n_rip < 20 * len(nets):
            net, drop, state = todo.pop(0), set(), {}
            while True:
                got, core = r.route_net(net, {o: t for o, t in routed.items() if o not in drop}, rng, state)
                if got is not None or not core or time.time() > deadline:
                    break
                v = min(core, key=lambda o: (rips[o], rng.random()))
                rips[v] += 1
                n_rip += 1
                drop.add(v)
            if got is None:                                  # keep the others, try again later
                fails[net] += 1
                if fails[net] > 8:
                    break
                todo.append(net)
                continue
            for o in drop:
                del routed[o]
                todo.append(o)
            routed[net] = got
            if not best or len(best["missing"]) > len(nets) - len(routed):
                best = message(routed, n_rip)
        if len(routed) == len(nets):
            out.put(message(routed, n_rip))
            return
    if best:
        out.put(best)


def route(path, a):
    t0, q = time.perf_counter(), mp.Queue()
    ps = [mp.Process(target=worker, daemon=True, args=(path, a, 1000 * a.seed + k, time.time() + a.timeout, q))
          for k in range(a.jobs)]
    for p in ps:
        p.start()
    hit = None                                               # first complete or best partial result
    while hit is None or hit["missing"]:
        alive = any(p.is_alive() for p in ps)
        try:
            new = q.get(timeout=0.05)
            if hit is None or len(new["missing"]) < len(hit["missing"]):
                hit = new
        except queue.Empty:
            if not alive or time.perf_counter() - t0 > a.timeout + a.call_ms / 1000 + 2:
                break
    for p in ps:
        p.kill()
    return hit, time.perf_counter() - t0


def merge(items):
    """Join collinear touching tracks only for output statistics."""
    return sum(math.dist(*i.pts) for i in items if i.kind == "track")


COL = {"F.Cu": "#c0392b", "B.Cu": "#2e6fb7"}


def render(board, new, path, title, sub):
    xs, ys = [p[0] for e in board.edges for p in e], [p[1] for e in board.edges for p in e]
    x0, y0, w, h = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
    s = min(960 / w, 720 / h)
    X, Y = (lambda x: f"{20 + s * (x - x0):.1f}"), (lambda y: f"{70 + s * (y - y0):.1f}")
    esc = lambda t: t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {max(s * w + 40, 820):.0f} {s * h + 90:.0f}" font-family="sans-serif">',
         '<rect width="100%" height="100%" fill="#fff"/>',
         f'<text x="20" y="28" font-size="20" font-weight="bold">{esc(title)}</text>',
         f'<text x="20" y="52" font-size="15" fill="#444">{esc(sub)}</text>']
    for p, q in board.edges:
        o.append(f'<line x1="{X(p[0])}" y1="{Y(p[1])}" x2="{X(q[0])}" y2="{Y(q[1])}" stroke="#333" stroke-width="2"/>')
    order = {"B.Cu": 0, "F.Cu": 1}
    its = [i for i in board.items + new if i.kind != "keepout"]
    for i in sorted(its, key=lambda i: (i.kind == "via", 2 if len(i.layers) > 1 else order.get(next(iter(i.layers)), 0))):
        col = "#7a7a7a" if len(i.layers) > 1 else COL.get(next(iter(i.layers)), "#3a3")
        if i.kind == "track":
            (a, b), (c, d) = i.pts
            o.append(f'<line x1="{X(a)}" y1="{Y(b)}" x2="{X(c)}" y2="{Y(d)}" stroke="{col}" stroke-opacity="0.75" '
                     f'stroke-width="{2 * i.r * s:.1f}" stroke-linecap="round"><title>{esc(i.net)}</title></line>')
            continue
        pts = " ".join(f"{X(x)},{Y(y)}" for x, y in shape(i).exterior.coords)
        o.append(f'<polygon points="{pts}" fill="{col}" stroke="#222" stroke-width="0.7"><title>{esc(i.name + " " + i.net)}</title></polygon>')
        if i.drill:
            o.append(f'<circle cx="{X(i.centre[0])}" cy="{Y(i.centre[1])}" r="{i.drill / 2 * s:.1f}" fill="#fff"/>')
        elif i.kind == "pad":
            o.append(f'<text x="{X(i.centre[0])}" y="{float(Y(i.centre[1])) + 3:.1f}" font-size="8" fill="#fff" text-anchor="middle">{esc(i.name)}</text>')
    with open(path, "w") as f:
        f.write("\n".join(o + ["</svg>"]) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pcb")
    ap.add_argument("--out", required=True, help="path without extension")
    ap.add_argument("--grid", type=float, default=0.25, help="routing grid in mm")
    ap.add_argument("--layers", default="F.Cu,B.Cu")
    ap.add_argument("--use-planes", action="store_true", help="allow tracks of other nets on plane layers")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=55)
    ap.add_argument("--eager", action="store_true", help="all obstacles in every query (slower, for comparison)")
    ap.add_argument("--call-ms", type=int, default=3000)
    ap.add_argument("--max-points", type=int, default=8)
    a = ap.parse_args()
    if os.path.abspath(a.out + ".kicad_pcb") == os.path.abspath(a.pcb):
        ap.error("--out would overwrite the input board")
    board = kio.load(a.pcb)
    for w in sorted(set(board.warnings)):
        print("warning:", w, file=sys.stderr)
    hit, dt = route(a.pcb, a)
    res = {"board": os.path.basename(a.pcb), "mode": "kicad_route", "jobs": a.jobs, "seed_arg": a.seed, "grid_mm": a.grid,
           "result": "unknown", "verify_ok": None, "t_total_s": round(dt, 3), "warnings": sorted(set(board.warnings))}
    if hit:
        new = hit.pop("items")
        bad, best = check(board, new)
        nv = sum(i.kind == "via" for i in new)
        open_nets = [b for b in bad if b.endswith(" pieces")]
        partial = bool(hit["missing"]) and len(bad) == len(open_nets)
        res.update(hit, result="partial" if partial else "error" if bad else "sat", verify_ok=not bad, problems=bad[:8], vias=nv,
                   track_mm=round(merge(new), 1), min_distance_mm=round(best, 3),
                   tracks=[[i.net, next(iter(i.layers)), *i.pts, 2 * i.r] for i in new if i.kind == "track"],
                   via_list=[[i.net, i.centre, 2 * i.r, i.drill] for i in new if i.kind == "via"])
        if not bad or partial:
            with open(a.out + ".kicad_pcb", "w", encoding="utf-8") as f:
                f.write(kio.add_routes(board, res["tracks"], res["via_list"]))
            src = os.path.splitext(a.pcb)[0] + ".kicad_pro"
            if os.path.exists(src):
                with open(src) as f, open(a.out + ".kicad_pro", "w") as g:
                    g.write(f.read())
            de = lambda v: f"{v:.1f}".replace(".", ",")
            render(board, new, a.out + ".svg", f"{os.path.basename(a.out)}: {de(dt)} s" + (f" (unvollständig, {len(open_nets)} Netze offen)" if partial else ""),
                   f"{len({i.net for i in new})} Netze, {nv} Vias, {de(res['track_mm'])} mm Leiterbahn, Regeln aus KiCad, geprüft. "
                   "Rot = oben, blau = unten")
    with open(a.out + ".json", "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k not in ("tracks", "via_list")}))


if __name__ == "__main__":
    main()
