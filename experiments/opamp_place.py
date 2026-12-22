"""SAT placement with exchangeable amplifiers for opamp_board.py.

Objective (length units): half-perimeter wire length of all signal nets plus
4 * distance of C7 to the supply pin.  GND is free: it has a plane.
Constraints: courtyard gap 5 between all pad boxes, parts on the board.

place_sat() starts from any legal placement found by SAT and then improves it:
free a few parts, keep the rest, ask for "cost < current".  An UNSAT answer
proves that this neighbourhood holds nothing better; the overall result is a
local optimum, not a proven global one.

As a script it compares SAT and simulated annealing at the same objective.
"""
import argparse
import json
import multiprocessing as mp
import os
import random
import sys
import time

import bitwuzla
from bitwuzla import Kind

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import opamp_board as ob

GAP, MARGIN, DECAP = 5, 5, 4
FREE = [r for r, p in ob.PARTS.items() if p[3] is None]


def cost(place):
    pts, at = {}, {}
    for net, x, y, _, _, name in ob.pads_of(place):
        at[name] = (x, y)
        if net != "GND":
            pts.setdefault(net, []).append((x, y))
    c = DECAP * max(abs(at["U1.8"][k] - at["C7.1"][k]) for k in (0, 1))
    return c + sum(max(v) - min(v) for ps in pts.values() for v in zip(*ps))


def legal(place):
    bb = [ob.bbox(r, place[r]) for r in place]
    free = [ob.bbox(r, place[r]) for r in FREE]
    return all(min(a[2], b[2]) - max(a[0], b[0]) + GAP <= 0 or min(a[3], b[3]) - max(a[1], b[1]) + GAP <= 0
               for i, a in enumerate(bb) for b in bb[i + 1:]) and \
        all(a[0] >= MARGIN and a[1] >= MARGIN and a[2] <= ob.BOARD[0] - MARGIN and a[3] <= ob.BOARD[1] - MARGIN
            for a in free)


def improve(place, free, bound, limit_ms, seed, swap=True):
    """Placement with cost <= bound (None = any), only `free` parts (and the
    amplifier assignment) may change.  Returns (status, placement)."""
    tm, opts = bitwuzla.TermManager(), bitwuzla.Options()
    opts.set(bitwuzla.Option.PRODUCE_MODELS, True)
    opts.set(bitwuzla.Option.SEED, seed)
    opts.set(bitwuzla.Option.TIME_LIMIT_PER, max(1, int(limit_ms)))
    bw = bitwuzla.Bitwuzla(tm, opts)
    T, add, s9, s13, sb = tm.mk_term, bw.assert_formula, tm.mk_bv_sort(9), tm.mk_bv_sort(13), tm.mk_bool_sort()
    c = lambda v: tm.mk_bv_value(s9, v & 511)
    plus = lambda a, v: T(Kind.BV_ADD, [a, c(v)])
    le = lambda a, b: T(Kind.BV_SLE, [a, b])
    ite = lambda q, a, b: T(Kind.ITE, [q, a, b])
    var, box, pin = {}, {}, {}
    for ref, (fp, *_) in ob.PARTS.items():
        if ref not in free:
            box[ref] = [c(v) for v in ob.bbox(ref, place[ref])]
            continue
        x, y = tm.mk_const(s9, "x" + ref), tm.mk_const(s9, "y" + ref)
        odd, half = tm.mk_const(sb, "o" + ref), tm.mk_const(sb, "h" + ref)     # rotation = 2 * half + odd
        var[ref] = x, y, odd, half
        sel = lambda f: ite(half, ite(odd, f(3), f(2)), ite(odd, f(1), f(0)))
        bb = [ob.bbox(ref, (0, 0, r)) for r in range(4)]
        box[ref] = [sel(lambda r, k=k: plus((x, y)[k % 2], bb[r][k])) for k in range(4)]
        for k in (0, 1):                       # no wrap-around, then the board
            add(le(c(0), (x, y)[k]))
            add(le((x, y)[k], c(ob.BOARD[k])))
            add(le(c(MARGIN), box[ref][k]))
            add(le(box[ref][k + 2], c(ob.BOARD[k] - MARGIN)))
        for p, (dx, dy, *_) in fp.items():
            off = [ob.rot(dx, dy, r) for r in range(4)]
            pin[f"{ref}.{p}"] = [sel(lambda r, k=k: plus((x, y)[k], off[r][k])) for k in (0, 1)]
    refs = list(ob.PARTS)
    for i, a in enumerate(refs):
        for b in refs[i + 1:]:
            if a in free or b in free:
                A, B = box[a], box[b]
                add(T(Kind.OR, [le(plus(A[2], GAP), B[0]), le(plus(B[2], GAP), A[0]),
                                le(plus(A[3], GAP), B[1]), le(plus(B[3], GAP), A[1])]))
    ex = tm.mk_const(sb, "exchange")
    old = place["U1"][2] >= 4 if place else False
    if not swap:
        add(T(Kind.EQUAL, [ex, tm.mk_true() if old else tm.mk_false()]))
    if bound is not None:
        base = {**place, "U1": (*place["U1"][:2], place["U1"][2] % 4)}
        at = {name: (x, y) for _, x, y, _, _, name in ob.pads_of(base)}
        P = lambda name: pin.get(name) or [c(v) for v in at[name]]
        nets = {}
        for ref in refs:
            for p, net in ob.PARTS[ref][2].items():
                if net == "GND":
                    continue
                q = P(f"{ref}.{p}")
                if ref == "U1" and p in ob.UNIT_SWAP:
                    q = [ite(ex, b, a) for a, b in zip(q, P("U1." + ob.UNIT_SWAP[p]))]
                nets.setdefault(net, []).append(q)
        total = tm.mk_bv_value(s13, 0)

        def span(terms, name, weight=1):
            nonlocal total
            lo, hi = tm.mk_const(s9, "lo" + name), tm.mk_const(s9, "hi" + name)
            add(le(c(0), lo))
            add(le(hi, c(max(ob.BOARD))))
            for t in terms:
                add(le(lo, t))
                add(le(t, hi))
            d = T(Kind.BV_ZERO_EXTEND, [T(Kind.BV_SUB, [hi, lo])], [4])
            for _ in range(weight):
                total = T(Kind.BV_ADD, [total, d])
        for net, ps in nets.items():
            for k in (0, 1):
                span([q[k] for q in ps], f"{net}{k}")
        # Chebyshev distance C7.1 - U1.8 as one bounded variable
        d = tm.mk_const(s9, "decap")
        add(le(c(0), d))
        add(le(d, c(max(ob.BOARD))))
        for a, b in zip(P("C7.1"), P("U1.8")):
            add(le(T(Kind.BV_SUB, [a, b]), d))
            add(le(T(Kind.BV_SUB, [b, a]), d))
        for _ in range(DECAP):
            total = T(Kind.BV_ADD, [total, T(Kind.BV_ZERO_EXTEND, [d], [4])])
        add(T(Kind.BV_ULE, [total, tm.mk_bv_value(s13, bound)]))
    r = bw.check_sat()
    if r != bitwuzla.Result.SAT:
        return ("unsat" if r == bitwuzla.Result.UNSAT else "unknown"), None
    num = lambda t: int(str(bw.get_value(t).value()), 2)
    yes = lambda t: str(bw.get_value(t)) == "true"
    new = dict(place)
    for ref, (x, y, odd, half) in var.items():
        new[ref] = (num(x), num(y), 2 * yes(half) + yes(odd))
    if bound is not None:
        u = place["U1"]
        new["U1"] = (*u[:2], u[2] % 4 + 4 * yes(ex))
    return "sat", new


def place_sat(rng, budget, swap=True, k=4, call_ms=400, trace=None):
    """Legal placement by SAT, then exact improvement of small neighbourhoods."""
    t0 = time.perf_counter()
    base = {r: (*p[3], 0) for r, p in ob.PARTS.items() if p[3]}
    st, cur = improve(base, FREE, None, 20000, rng.randrange(1 << 30), swap)
    if st != "sat":
        return None
    best = cost(cur)
    links = {r: {q for q in FREE if q != r and {n for n in ob.PARTS[r][2].values() if n != "GND"}
                 & set(ob.PARTS[q][2].values())} for r in FREE}
    # neighbourhoods proven optimal; valid only until the placement changes
    done = set()
    while time.perf_counter() - t0 < budget:
        group = {rng.choice(FREE)}
        while len(group) < k:
            near = set().union(*(links[r] for r in group)) - group
            group.add(rng.choice(sorted(near)) if near and rng.random() < 0.8 else rng.choice(FREE))
        key = frozenset(group)
        if key in done:
            continue
        # ask for a big step first, then for any improvement
        for bound in (best - max(1, best // 12), best - 1):
            left = budget - (time.perf_counter() - t0)
            if left <= 0:
                break
            st, new = improve(cur, group, bound, min(call_ms, left * 1000), rng.randrange(1 << 30), swap)
            if new:
                cur, best, done = new, cost(new), set()
                if trace is not None:
                    trace.append((round(time.perf_counter() - t0, 2), best))
                break
            if st == "unsat" and bound == best - 1:
                done.add(key)
    return cur


def _job(a):
    mode, seed, budget = a
    rng, t0 = random.Random(seed), time.perf_counter()
    if mode.startswith("sat"):
        place = place_sat(rng, budget, swap="noswap" not in mode)
    else:
        place, runs = None, 0
        while time.perf_counter() - t0 < budget:        # best of restarts in the same time
            p = ob.anneal(rng, gnd=0, swap="noswap" not in mode)
            runs += 1
            if p and (place is None or cost(p) < cost(place)):
                place = p
    return {"mode": mode, "seed": seed, "budget_s": budget, "t_s": round(time.perf_counter() - t0, 2),
            "cost": cost(place) if place else None, "legal": bool(place) and legal(place),
            "exchanged": bool(place) and place["U1"][2] >= 4}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--budgets", type=float, nargs="+", default=[4, 12])
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--jobs", type=int, default=10)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    jobs = [(m, s, b) for b in a.budgets for s in range(a.seeds)
            for m in ("sat", "sat-noswap", "anneal", "anneal-noswap")]
    with mp.Pool(a.jobs) as pool:
        res = pool.map(_job, jobs, chunksize=1)
    with open(a.out, "w") as f:
        json.dump(res, f, indent=1)
    for b in a.budgets:
        for m in ("sat", "sat-noswap", "anneal", "anneal-noswap"):
            rs = [r for r in res if r["mode"] == m and r["budget_s"] == b]
            print(b, m, "cost", sorted(r["cost"] or 9999 for r in rs), "t", max(r["t_s"] for r in rs),
                  "legal", sum(r["legal"] for r in rs), "exchanged", sum(r["exchanged"] for r in rs))


if __name__ == "__main__":
    main()
