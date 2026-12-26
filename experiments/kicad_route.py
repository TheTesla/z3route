"""Route a KiCad board with net-wise SAT: tracks on several layers, vias, KiCad rules.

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

Weighted length (--optimize SECONDS, --weights FILE): once complete, nets are
rerouted to lower  sum of weight * (track length + via_mm per via).  A net may
push lighter ones aside if the sum still falls.  FILE (JSON): {"via_mm": 3,
"classes": {"Power": 5}, "nets": {"XTAL*": 10}, "max_mm": {"XTAL1": 8},
"layers": {"In1.Cu": 2}} (price per layer, board_engine.py only); "swap":
{"U1": "Gatter; 10,11,12"} allows exchanges, see kicad_swap.py,
"swap_gain": 10 is the least gain in percent; a net
pattern beats its class, default 1; exceeding max_mm costs 100 per mm.  A
heuristic: the printed lower bound shows how much could be left at most.
"""
import argparse
import fnmatch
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
import numpy as np
import shapely
from shapely import STRtree, set_precision
from shapely.geometry import LineString, MultiPoint, Point, Polygon
from shapely.ops import polygonize, unary_union

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kicad_io as kio
from run_custom_cnf import DIRS

R2 = math.sqrt(2)
EPS = 1e-6
SEP = "|"


def shape(it):
    """True copper shape; kept at the item, as it is needed many times."""
    key = (it.r, *map(tuple, it.pts))
    old = it.__dict__.get("_shape")
    if old is None or old[0] != key:
        h = MultiPoint(it.pts).convex_hull
        old = it.__dict__["_shape"] = key, h.buffer(it.r, 32) if it.r else h
    return old[1]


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
        self.calls, self.deadline, self._iv = 0, math.inf, {}

    def mm(self, p):
        return self.o[0] + self.g * p[0], self.o[1] + self.g * p[1]

    def blocked(self, pts, r, need):
        """Integer intervals (a, b) per axis: free means v <= a or v >= b."""
        out, o = [], (self.o[0], self.o[1], self.o[0] + self.o[1], self.o[0] - self.o[1])
        for k, (lo, hi) in enumerate(iv_points(pts)):
            d = (r + need) * (R2 if k > 1 else 1)
            out.append((math.floor((lo - d - o[k]) / self.g + EPS), math.ceil((hi + d - o[k]) / self.g - EPS)))
        return out

    def blocked_by(self, it, need, hole=False):
        """blocked() of an item (or its drill hole), cached."""
        key = id(it), need, hole
        hit = self._iv.get(key)
        if hit is None:
            iv = self.blocked([it.centre], it.drill / 2, need) if hole else self.blocked(it.pts, it.r, need)
            hit = self._iv[key] = iv, it
        return hit[0]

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

    def connect(self, net, start, goal, others, m, max_len, vias, nulls, seed, pattern=None, pair=None):
        """start/goal: terminals; others: {owner: [Item]} (None = fixed).
        pattern: fixed layer index per segment (vias where it changes).
        Returns ((points, layers per segment, via flags), None) or (None, core)."""
        # one query sees at most two signal layers: `pair` or the outer ones
        L = list(pair) if pair else self.layers if len(self.layers) < 3 else [self.layers[0], self.layers[-1]]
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
        two = len(L) == 2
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
                return true if layer == L[0] else false
            if pattern:
                return true if layer == L[pattern[j]] else false
            return lay[j] if layer == L[1] else NOT(lay[j])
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
                iv = None if same else self.blocked_by(it, w2 + clr)
                if iv and not relevant(iv):
                    iv = None
                vv = []
                if vias:
                    if not same:
                        vv.append(self.blocked_by(it, max(rv + clr, rh + mins["hole"] if it.kind != "keepout" else 0)))
                    elif it.kind == "pad" and it.smd:        # no via in pad
                        vv.append(self.blocked_by(it, rv))
                    if it.drill and it.centre:
                        vv.append(self.blocked_by(it, rh + mins["hole_hole"], True))
                    vv = [v for v in vv if relevant(v)]
                if iv or vv:
                    obs.append((owner, [l for l in L if l in it.layers], iv, vv, id(it)))

        def add_obstacle(o):
            owner, ls, iv, vv, _ = o
            head = [] if owner is None else [NOT(sel[owner])]
            for l in ls if iv else ():
                for j in range(m - 1):
                    if pattern and L[pattern[j]] != l:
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
            ls = [L[1] if two and yes(l) else L[0] for l in lay]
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

    def route_net(self, net, routed, rng, state=None, tight=False):
        """Connect all pieces of a net: (new items, None) or (None, core).

        state (dict) keeps finished connections and UNSAT cores between calls
        that differ only in removed nets, so nothing is solved twice.
        tight: shorten every connection until the solver finds nothing shorter.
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
        two = len(self.layers) >= 2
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
            # stages: (points, length bound, vias, null segments, layer pattern, layer pair)
            if planes:                                       # every piece goes to the plane
                k = next(k for k in range(len(comps)) if k not in on)
                goal = plane_goal + [t for i in on for t in terms[i]]
                plan = [(2, 8, 1, False, None, None), (3, 16, 1, False, None, None), (4, 40, 1, False, None, None), (5, 120, 2, True, None, None)]
            else:
                root = max(range(len(comps)), key=lambda i: len(comps[i]))
                goal = terms[root]
                k = min((i for i in range(len(comps)) if i != root), key=lambda i: dist(i, goal))
                d = dist(k, goal)
                near, far = d + 6 + d // 4, 2 * d + 40
                plan = [(m, near, 0, False, None, None) for m in (2, 3, 4)]
                if two:
                    pats = [(0, 1, 1, 0), (0, 1, 1, 1), (1, 1, 1, 0), (1, 0, 0, 1)]
                    if rng.random() < 0.3:                   # slow to refute; ripping up is often cheaper
                        pats += [(0, 0, 1, 1, 0, 0), (0, 1, 1, 1, 1, 0), (0, 0, 1, 1, 1), (1, 1, 1, 0, 0)]
                    more = [(self.layers[0], x) for x in self.layers[1:]]
                    rng.shuffle(more)
                    has = [{l for q, _ in t for l in q} for t in (terms[k], goal)]
                    plan += [(len(q) + 1, near + 20, 2, True, q, pr) for q in pats for pr in more
                             if pr[q[0]] in has[0] and pr[q[-1]] in has[1]]
                plan += [(5, far, 0, True, None, None)]
                if not two or rng.random() < 0.15:
                    plan += [(self.max_points, 3 * sum(self.n), 2 if two else 0, True, None, None)]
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
                if time.time() > self.deadline:
                    return None, set()
                m, bound, vias, nulls, pattern, pair = stage
                path, core = self.connect(net, terms[k], goal, others, m, bound, vias, nulls, rng.randrange(1 << 30), pattern, pair)
                while path and tight and time.time() < self.deadline:       # same shape of path, but shorter
                    n = sum(max(abs(p[0] - q[0]), abs(p[1] - q[1])) for p, q in zip(path[0], path[0][1:]))
                    less = n > 1 and self.connect(net, terms[k], goal, others, m, n - 1, vias, nulls, rng.randrange(1 << 30), pattern, pair)[0]
                    if not less:
                        break
                    path = less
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


NECK = 0.02                                                  # mm, see fills


def relief(z, i):
    """Is this pad of the zone's own net connected by bridges (True), solid (False) or not at all (None)?"""
    mode = {0: "no", 1: "thermal", 2: "yes", 3: "thru"}.get(i.connect, z.pads)
    return None if mode == "no" else mode == "thermal" or (mode == "thru" and i.drill > 0)


def bridges(z, i, s):
    """The four bridges of a thermal relief: [(end point behind the ring, copper)]."""
    c, box = s.centroid, s.minimum_rotated_rectangle
    round_pad = len(i.pts) == 1
    p, q = box.exterior.coords[:2]
    ang = math.pi / 4 if round_pad else math.atan2(q[1] - p[1], q[0] - p[0])
    ring, out = s.buffer(z.gap).exterior, []
    for k in range(4):
        ux, uy = math.cos(ang + k * math.pi / 2), math.sin(ang + k * math.pi / 2)
        hit = LineString([(c.x, c.y), (c.x + 1e3 * ux, c.y + 1e3 * uy)]).intersection(ring)
        t = Point(c.x, c.y).distance(hit) + z.width / 2 + 0.05
        end = Point(c.x + t * ux, c.y + t * uy)
        out.append((end, LineString([(c.x, c.y), (end.x, end.y)]).buffer(z.bridge / 2, cap_style="flat")))
    return out


def shrink(c, w):
    """The points of an area at least w away from its edge."""
    try:
        return c.buffer(-w)
    except shapely.errors.GEOSException:                     # fails now and then on nearly equal points; the same by another way
        return unary_union([Polygon(g.exterior).buffer(-w).difference(unary_union([Polygon(h).buffer(w) for h in g.interiors]))
                            for g in getattr(c, "geoms", [c]) if g.geom_type == "Polygon"])


def fills(board, items, net):
    """[(layer, polygon)]: copper islands of the zones of a net between the given items.

    Own pads with a thermal relief are cut out and joined again by those of
    their four bridges that reach an island.  KiCad fills with its own rounding.  Necks up to NECK wider than the minimum
    count as open here: better one track too many than a missing connection."""
    out, area = [], max(polygonize(unary_union([LineString(e) for e in board.edges])), key=lambda p: p.area, default=None)
    if area is None:
        return out
    mins, own = board.rules.minimum, board.rules.of(net)["clearance"]
    inside = area.buffer(0)
    for p in polygonize(unary_union([LineString(e) for e in board.edges])):
        if p.area < area.area:
            inside = inside.difference(p)                    # cutouts
    inside = inside.buffer(-mins["edge"])
    shp = [shape(i) for i in items]
    for z in board.zones:
        if z.net != net or len(z.pts) < 3:
            continue
        for l in z.layers:
            cut, whole, far = [], [], []
            for i, s in zip(items, shp):
                if l in i.layers and (i.net != net or not net):
                    c = 0 if i.kind == "keepout" else max(z.clearance, own, i.clr, board.rules.of(i.net)["clearance"] if i.net else 0, mins["hole"] if i.kind == "hole" else 0)
                    whole.append(s)
                    far.append(c)
            wide = shapely.buffer(np.array(whole, object), np.array(far, float), quad_segs=16) if whole else np.array([], object)
            others = STRtree(wide)
            ends = []
            for i, s in zip(items, shp):
                if i.kind == "pad" and i.net == net and net and l in i.layers and relief(z, i) is not False:
                    cut.append(s.buffer(z.clearance if relief(z, i) is None else z.gap))
                    if relief(z, i):
                        ends += [(i, s, e, b) for e, b in bridges(z, i, s)]
            for y in board.zones:                            # zones of other nets with higher priority
                if y.net != net and l in y.layers and y.priority > z.priority and len(y.pts) > 2:
                    cut.append(Polygon(y.pts).buffer(0).buffer(max(z.clearance, y.clearance, own)))
            w = (z.width + NECK) / 2
            c = set_precision(Polygon(z.pts).buffer(0).intersection(inside).difference(unary_union([*wide, *cut])), 1e-5)
            c = set_precision(shrink(c, w), 1e-5).buffer(w)  # too narrow necks are not filled
            isl = [g for g in getattr(c, "geoms", [c]) if g.geom_type == "Polygon" and g.area > 1e-6]
            more, tree = {}, STRtree(isl) if isl else None
            for i, s, end, b in ends:
                for k in tree.query(end, predicate="within").tolist() if tree else ():
                    b = b.difference(unary_union(wide[others.query(b, predicate="intersects")]))     # no bridge through the clearance of others
                    b = b.buffer(-w).buffer(w * 1.01)
                    b = [x for x in getattr(b, "geoms", [b]) if x.intersects(isl[k]) and x.intersects(s)]
                    more.setdefault(k, []).extend(b)
            out += [(l, unary_union([g, *more[k]]) if more.get(k) else g) for k, g in enumerate(isl)]
    return out


def components(items, planes=(), islands=None):
    """Connected pieces by true shapes.  A plane joins everything touching its
    layer; with islands (see fills) only what touches the same island."""
    if islands is not None:
        planes = ()
    shp = [shape(i) for i in items]
    par = list(range(len(items)))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i
    first = None
    for i, a in enumerate(items):
        if on_plane(a, planes):
            if first is None:
                first = i
            par[find(i)] = find(first)
    if items:
        for i, j in STRtree(shp).query(shp, predicate="intersects").T.tolist():
            if j < i and items[i].layers & items[j].layers:
                par[find(i)] = find(j)
    if islands and items:
        tree = STRtree(shp)
        for l, g in islands:
            on = [i for i in tree.query(g, predicate="intersects").tolist() if l in items[i].layers]
            for i in on[1:]:
                par[find(i)] = find(on[0])
    out = {}
    for i, a in enumerate(items):
        out.setdefault(find(i), []).append(a)
    # pieces without a pad (loose tracks) need no connection
    return [c for c in out.values() if any(i.kind == "pad" for i in c)]


def check(board, new, thin=None):
    """Independent DRC: (problems, min copper distance between nets in mm).

    thin: {net or net + SEP + pad: rule} where the router had to use smaller
    tracks and vias than the net class says (never below the board minimum)."""
    slim = {}
    for n, r in (thin or {}).items():
        o = slim.setdefault(n.partition(SEP)[0], dict(r))
        o.update({k: max(mins_k, min(o[k], r[k])) for k, mins_k in board.rules.minimum.items() if k in ("width", "via", "drill")})
    items, mins, bad, best = board.items + new, board.rules.minimum, [], math.inf
    shp = [shape(i) for i in items]
    new_from = len(board.items)
    area = max(polygonize(unary_union([LineString(e) for e in board.edges])), key=lambda p: p.area, default=None)
    if area is None:
        bad.append("board outline is not closed")
    cuts = unary_union([LineString(e) for e in board.edges])
    reach = 0.05 + max([i.clr for i in items] + [board.rules.of(n)["clearance"] for n in {i.net for i in items}] + list(mins.values()))
    near = [[] for _ in items]
    for i, j in STRtree(shp).query(shp, predicate="dwithin", distance=reach).T.tolist():
        if j < i:
            near[i].append(j)
    for i in range(new_from, len(items)):
        a, ra = items[i], board.rules.of(items[i].net)
        ra = {**ra, **{k: v for k, v in slim.get(a.net, {}).items() if k != "clearance"}}
        if 2 * a.r < (ra["width"] if a.kind == "track" else ra["via"]) - EPS or (a.kind == "via" and a.drill < ra["drill"] - EPS):
            bad.append(f"{a.net}: {a.kind} too small")
        if (area is not None and not area.contains(shp[i])) or shp[i].distance(cuts) < mins["edge"] - 1e-4:
            bad.append(f"{a.net}: board edge")
        for j in sorted(near[i]):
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
            for v in (a, b):                                 # other copper keeps off the hole of a via, too
                if v.kind == "via":
                    need = max(need, mins["hole"] - v.r + v.drill / 2)
            if b.kind == "keepout":
                need = 0
            d = shp[i].distance(shp[j])
            if b.kind != "keepout":
                best = min(best, d)
            if d < need - 1e-4 or (need == 0 and shp[i].intersects(shp[j])):
                bad.append(f"{a.net}/{b.net or b.kind}: {d:.3f} < {need} mm")
    for net in {i.net for i in board.items if i.kind == "pad" and i.net}:
        mine = [i for i in items if i.net == net and i.kind in ("pad", "track", "via")]
        n = len(components(mine))
        if n > 1 and any(z.net == net for z in board.zones):
            n = len(components(mine, (), fills(board, items, net)))
        if n > 1:
            bad.append(f"{net}: {n} pieces")
    return bad, best


def spanning(shapes):
    """Length of the shortest tree over the distances of the shapes."""
    sh, tree = np.array(shapes, dtype=object), 0.0
    box = shapely.bounds(sh)
    mid, r = (box[:, :2] + box[:, 2:]) / 2, np.hypot(*(box[:, 2:] - box[:, :2]).T) / 2      # circles around the shapes: cheap lower bound
    near, out, j = np.full(len(sh), math.inf), np.zeros(len(sh), bool), 0
    for _ in range(len(sh) - 1):
        out[j] = True
        k = np.flatnonzero(~out & (np.hypot(*(mid - mid[j]).T) - r - r[j] < near))
        near[k] = np.minimum(near[k], shapely.distance(sh[j], sh[k]))
        j = int(np.argmin(np.where(out, math.inf, near)))
        tree += float(near[j])
    return tree


class Cost:
    """Weighted length in mm; see the module text for the file format."""

    def __init__(self, board, cfg):
        self.b, self.cfg, self.via = board, cfg, float(cfg.get("via_mm", 3))

    def of(self, table, net, default):
        t = self.cfg.get(table) or {}
        return float(t[net] if net in t else next((v for k, v in t.items() if fnmatch.fnmatchcase(net, k)), default))

    def weight(self, net):
        net = net.partition(SEP)[0]
        return self.of("nets", net, (self.cfg.get("classes") or {}).get(self.b.rules.of(net)["class"], 1))

    def length(self, items):
        return sum(math.dist(*i.pts) for i in items if i.kind == "track")

    def net(self, net, items):
        n = self.length(items)
        limit = self.of("max_mm", net.partition(SEP)[0], math.inf)
        return self.weight(net) * (n + self.via * sum(i.kind == "via" for i in items)) + 100 * max(0, n - limit)

    def total(self, routed):
        return sum(self.net(n, t) for n, t in routed.items())

    def bound(self, nets):
        """No routing can be cheaper: half of the tree over the octilinear pad
        distances (a branching net is at least half as long as that tree)."""
        out = 0
        for n in nets:
            if SEP in n:
                continue
            ps = [i for i in self.b.items if i.net == n and i.kind == "pad"]
            pre = any(i.net == n and i.kind in ("track", "via") for i in self.b.items)
            if pre or len(ps) < 2:
                continue
            out += self.weight(n) * spanning([shape(i) for i in ps]) / (1 if len(ps) == 2 else 2)
        return out


def conflict(board, a, b):
    """Do the new items a and b of two nets violate a clearance?"""
    sa, sb = [shape(i) for i in a], [shape(i) for i in b]
    for i, x in zip(a, sa):
        for j, y in zip(b, sb):
            if i.layers & j.layers and x.distance(y) < max(board.rules.of(i.net)["clearance"], board.rules.of(j.net)["clearance"]) - 1e-4 and i.net != j.net:
                return True
            if i.drill and j.drill and math.dist(i.centre, j.centre) - (i.drill + j.drill) / 2 < board.rules.minimum["hole_hole"] - 1e-4:
                return True
    return False


def improve(r, routed, cost, rng, send):
    """Reroute single nets, pushing others aside, while the weighted sum falls."""
    now, call = cost.total(routed), r.call_ms
    r.call_ms = min(call, 1000)
    score = {n: 1.0 for n in routed}                         # nets that just got better or had to move are tried again sooner
    while time.time() < r.deadline:
        net = rng.choices(list(routed), [score[n] * cost.net(n, routed[n]) + 1e-6 for n in routed])[0]
        w, free = cost.weight(net), rng.random() < 0.6
        keep = {o: t for o, t in routed.items() if o != net and (not free or cost.weight(o) > w or rng.random() < 0.5)}
        got, _ = r.route_net(net, keep, rng, tight=True)
        score[net] *= 0.6
        if got is None or cost.net(net, got) >= cost.net(net, routed[net]) - 1e-6:
            continue
        new = {**keep, net: got}
        moved = [o for o in routed if o not in new]
        for o in list(moved):                                # most of the others can stay
            if not any(conflict(r.b, routed[o], new[k]) for k in [net]):
                new[o] = routed[o]
                moved.remove(o)
        limit = now - sum(cost.net(o, t) for o, t in new.items())
        for o in sorted(moved, key=lambda o: -cost.weight(o)):
            alt, _ = r.route_net(o, new, rng, tight=True)
            limit -= cost.net(o, alt) if alt is not None else math.inf
            if limit <= 1e-6:
                break
            new[o] = alt
        if len(new) == len(routed) and cost.total(new) < now - 1e-6:
            routed, now = new, cost.total(new)
            for o in [net, *moved]:
                score[o] = 1.0
            send(routed)
    r.call_ms = call


def worker(path, a, seed, deadline, out):
    rng = random.Random(seed)
    board = kio.load(path)
    planes = {l for _, l in board.planes}
    layers = [l for l in a.layers.split(",") if l in board.copper and (a.use_planes or l not in planes)]
    r = Router(board, a.grid, layers, a.call_ms, a.max_points, a.eager)
    r.deadline = deadline
    xs = (r.box[0], r.box[2])
    ys = (r.box[1], r.box[3])
    for p, q in board.edges:                                 # inner or slanted edges are obstacles
        if not ((p[0] == q[0] and p[0] in xs) or (p[1] == q[1] and p[1] in ys)):
            r.fixed = r.fixed + [kio.Item("edge", "", frozenset(board.copper), [p, q], 0.0)]
    count = {}
    for i in board.items:
        if i.kind == "pad" and i.net:
            count[i.net] = count.get(i.net, 0) + 1
    nets = [n for n in count if count[n] > 1 and (not a.nets or any(fnmatch.fnmatchcase(n, p) for p in a.nets.split(",")))]
    cost = Cost(board, a.cfg)
    extent = {}
    for n in nets:
        b = iv_points([i.centre for i in board.items if i.kind == "pad" and i.net == n])
        extent[n] = sum(hi - lo for lo, hi in b[:2])
    done = {n for n in nets if len(components([i for i in board.items if i.net == n and i.kind in ("pad", "track", "via")], [l for p, l in board.planes if p == n])) < 2}
    nets = [n for n in nets if n not in done]
    for n in {p for p, _ in board.planes} & set(nets):       # one small job per pad of a plane net
        ls = [l for p, l in board.planes if p == n]
        nets.remove(n)
        for c in components([i for i in board.items if i.net == n and i.kind in ("pad", "track", "via")], ls):
            if not any(on_plane(i, ls) for i in c):
                nets.append(n + SEP + next(i.name for i in c if i.kind == "pad"))
                extent[nets[-1]] = 0
    best = {}

    def message(routed, n_rip):
        return {"seed": seed, "ripups": n_rip, "sat_calls": r.calls, "cost": cost.total(routed), "missing": sorted(set(nets) - set(routed)),
                "items": [i for t in routed.values() for i in t]}
    while time.time() < deadline:
        routed, rips, n_rip = {}, dict.fromkeys(nets, 0), 0
        # planes first, then short nets before long ones (with some noise)
        todo = sorted(nets, key=lambda n: (SEP not in n, extent[n] / cost.weight(n) * rng.uniform(0.7, 1.4)))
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
            if a.optimize > 0:
                r.deadline = min(time.time() + a.optimize, deadline + a.optimize)
                improve(r, routed, cost, rng, lambda t: out.put(message(t, n_rip)))
            return
    if best:
        out.put(best)


def route(path, a):
    t0, q = time.perf_counter(), mp.Queue()
    ps = [mp.Process(target=worker, daemon=True, args=(path, a, 1000 * a.seed + k, time.time() + a.timeout, q))
          for k in range(a.jobs)]
    for p in ps:
        p.start()
    hit, first, t_first, end = None, None, 0, math.inf       # best result; without --optimize the first complete one
    rank = lambda h: (len(h["missing"]), h["cost"])
    while hit is None or hit["missing"] or (a.optimize > 0 and time.perf_counter() < end):
        alive = any(p.is_alive() for p in ps)
        if a.stop and os.path.exists(a.stop):
            break
        try:
            new = q.get(timeout=0.05)
            if hit is None or rank(new) < rank(hit):
                hit = new
                if a.progress and hit["missing"]:
                    print(f"open {time.perf_counter() - t0:.1f} {len(hit['missing'])}", flush=True)
                if not hit["missing"]:
                    if first is None:
                        first, t_first = hit["cost"], time.perf_counter() - t0
                        end = time.perf_counter() + a.optimize
                        if a.progress:
                            print(f"progress {t_first:.1f} {first:.2f} {first:.2f}", flush=True)
                    elif a.progress:
                        print(f"progress {time.perf_counter() - t0:.1f} {hit['cost']:.2f} {first:.2f}", flush=True)
        except queue.Empty:
            if not alive or time.perf_counter() - t0 > a.timeout + a.optimize + a.call_ms / 1000 + 2:
                break
    for p in ps:
        p.kill()
    if first is not None and a.optimize > 0:                  # t_first_s: first complete routing
        hit.update(cost_first=round(first, 2), t_first_s=round(t_first, 3))
    return hit, time.perf_counter() - t0


def merge(items):
    """Join collinear touching tracks only for output statistics."""
    return sum(math.dist(*i.pts) for i in items if i.kind == "track")


COL = {"F.Cu": "#c0392b", "B.Cu": "#2e6fb7", "In2.Cu": "#2f9e44", "In3.Cu": "#d08700"}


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


def main(engine="sat"):
    ap = argparse.ArgumentParser()
    ap.add_argument("pcb")
    ap.add_argument("--out", required=True, help="path without extension")
    ap.add_argument("--grid", type=float, default=0.25, help="routing grid in mm")
    ap.add_argument("--layers", default="F.Cu,B.Cu", help="signal layers, component side first")
    ap.add_argument("--use-planes", action="store_true", help="allow tracks of other nets on plane layers")
    ap.add_argument("--track-planes", action="store_true", help="connect plane nets by tracks, too, and do not rely on the areas (engine negotiate)")
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=55)
    ap.add_argument("--total", type=float, help="seconds for everything together with the repair of planes (default: 4 times --timeout)")
    ap.add_argument("--nets", help="only these nets (comma separated, wildcards allowed)")
    ap.add_argument("--weights", help="JSON file, see above; default: <board>.z3route.json if present")
    ap.add_argument("--no-swap", action="store_true", help="ignore the exchanges allowed in the weights file")
    ap.add_argument("--optimize", type=float, default=0, help="seconds to shorten the weighted length after the first complete routing")
    ap.add_argument("--engine", choices=["sat", "negotiate"], default=engine, help="negotiate: board_route.cpp, much faster, no proofs")
    ap.add_argument("--verbose", action="store_true", help="messages of the negotiating engine")
    ap.add_argument("--stop", help="finish with the best result as soon as this file exists")
    ap.add_argument("--progress", action="store_true", help="print every improvement")
    ap.add_argument("--eager", action="store_true", help="all obstacles in every query (slower, for comparison)")
    ap.add_argument("--call-ms", type=int, default=3000)
    ap.add_argument("--max-points", type=int, default=8)
    a = ap.parse_args()
    if os.path.abspath(a.out + ".kicad_pcb") == os.path.abspath(a.pcb):
        ap.error("--out would overwrite the input board")
    src = a.weights or os.path.splitext(a.pcb)[0] + ".z3route.json"
    a.cfg = json.load(open(src, encoding="utf-8")) if a.weights or os.path.exists(src) else {}
    board, asked, swapped = kio.load(a.pcb), a.pcb, None
    if a.cfg.get("swap") and not a.no_swap:                  # exchange equivalent gates and pins first, then route that board
        import tempfile
        import kicad_swap
        notes, tmp = [], tempfile.TemporaryDirectory()       # removed at exit
        a.pcb = os.path.join(tmp.name, os.path.basename(asked))
        swapped = kicad_swap.swap_file(asked, a.pcb, a.cfg["swap"], Cost(board, a.cfg).weight, notes, a.seed,
                                       {i.net for i in board.items if a.nets and not any(fnmatch.fnmatchcase(i.net, p) for p in a.nets.split(","))},
                                       float(a.cfg.get("swap_gain", 100 * kicad_swap.LEAST)) / 100)
        board = kio.load(a.pcb)
        board.warnings += notes
        print(f"swap {len(swapped['pads'])} {swapped['estimate_before']} {swapped['estimate_after']}", flush=True)
    for w in sorted(set(board.warnings)):
        print("warning:", w, file=sys.stderr)
    if a.engine == "negotiate":
        import board_engine
        a.cut = {n for n, _ in board.planes} if a.track_planes else set()
        t_end = time.perf_counter() + (a.total or 4 * a.timeout + a.optimize)      # for everything together, however often planes are repaired
        late = lambda: time.perf_counter() > t_end or (a.stop and os.path.exists(a.stop))
        hit, dt = board_engine.route(a.pcb, a)
        while hit and not hit["missing"]:                    # planes cut into pieces by the tracks: connect these nets by tracks
            left = {b.partition(":")[0] for b in check(board, hit["items"], a.thin)[0] if b.endswith(" pieces")} & {n for n, _ in board.planes} - a.cut
            if not left:
                break
            whole = hit
            for _ in range(6):                               # join the islands by a few tracks; signals may move for this
                if late():
                    break
                if a.verbose:
                    print(f"{time.strftime("%X")} islands: {[b for b in check(board, hit["items"], a.thin)[0]][:6]}", file=sys.stderr)
                a.repair, a.extra = left, hit["items"]
                more, t = board_engine.route(a.pcb, a)
                dt += t
                if not more or more["missing"]:
                    a.seed += 100                            # another order of the nets
                    continue
                of_plane = {n for n, _ in board.planes}
                hit = {**hit, "items": [i for i in hit["items"] if i.net in of_plane] + more["items"]}
                hit["cost"] = sum(Cost(board, a.cfg).net(n, [i for i in hit["items"] if i.net == n]) for n in {i.net for i in hit["items"]})
                print("plane islands joined:", *sorted(left), file=sys.stderr)
                left = {b.partition(":")[0] for b in check(board, hit["items"], a.thin)[0] if b.endswith(" pieces")}
                if not left:
                    break
            a.repair, a.extra = None, []
            if not left:
                break
            hit = whole
            if late():                                       # honest: the check below reports the pieces as open
                break
            left = {b.partition(":")[0] for b in check(board, hit["items"], a.thin)[0] if b.endswith(" pieces")} & {n for n, _ in board.planes}
            a.cut |= left
            print("plane cut, routed with tracks:", *sorted(left), file=sys.stderr)
            hit, t = board_engine.route(a.pcb, a)
            dt += t
    else:
        hit, dt = route(a.pcb, a)
    res = {"board": os.path.basename(a.pcb), "mode": "kicad_route", "engine": a.engine, "jobs": a.jobs, "seed_arg": a.seed, "grid_mm": a.grid,
           "result": "unknown", "verify_ok": None, "t_total_s": round(dt, 3), "warnings": sorted(set(board.warnings))}
    if swapped:
        res["swap"] = swapped
    if getattr(a, "cut", None):
        res["planes_cut"] = sorted(a.cut)
    if getattr(a, "thin", None):
        res["narrow"] = {n: r["width"] for n, r in sorted(a.thin.items())}
    if hit:
        new = hit.pop("items")
        bad, best = check(board, new, getattr(a, "thin", None))
        nv = sum(i.kind == "via" for i in new)
        open_nets = [b for b in bad if b.endswith(" pieces")]
        pieces = {b.partition(":")[0] for b in open_nets} & {n for n, _ in board.planes}
        hit["missing"] = sorted({*hit["missing"], *pieces})  # planes that could not be joined in time
        partial = bool(hit["missing"]) and len(bad) == len(open_nets)
        cost = Cost(board, a.cfg)
        hit.update(cost=round(hit["cost"], 2), cost_bound=round(cost.bound({i.net for i in new}), 2))
        per = {n: [i for i in new if i.net == n] for n in {i.net for i in new}}
        res["net_mm"] = {n: round(cost.length(t), 2) for n, t in sorted(per.items())}
        res.update(hit, result="partial" if partial else "error" if bad else "sat", verify_ok=not bad, problems=bad[:8], vias=nv,
                   track_mm=round(merge(new), 1), min_distance_mm=round(best, 3),
                   tracks=[[i.net, next(iter(i.layers)), *i.pts, 2 * i.r] for i in new if i.kind == "track"],
                   via_list=[[i.net, i.centre, 2 * i.r, i.drill] for i in new if i.kind == "via"])
        if not bad or partial:
            with open(a.out + ".kicad_pcb", "w", encoding="utf-8") as f:
                f.write(kio.add_routes(board, res["tracks"], res["via_list"]))
            src = os.path.splitext(asked)[0] + ".kicad_pro"
            if os.path.exists(src):
                with open(src) as f, open(a.out + ".kicad_pro", "w") as g:
                    g.write(f.read())
            de = lambda v: f"{v:.1f}".replace(".", ",")
            render(board, new, a.out + ".svg", f"{os.path.basename(a.out)}: {de(dt)} s" + (f" (unvollständig, {len(open_nets)} Netze offen)" if partial else ""),
                   f"{len({i.net for i in new})} Netze, {nv} Vias, {de(res['track_mm'])} mm Leiterbahn, Regeln aus KiCad, geprüft. "
                   "Rot = oben, blau = unten" + (", grün/gelb = innen" if any(l.startswith("In") for l in a.layers.split(",")) else ""))
    with open(a.out + ".json", "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k not in ("tracks", "via_list", "net_mm")}))


if __name__ == "__main__":
    main()
