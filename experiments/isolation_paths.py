"""Isolation routing reduced to disjoint paths (exact, two-pad nets).

A full partition of the board into connected net regions exists iff the pad
pairs can be joined by disjoint paths of faces: every region contains such a
path, and conversely all remaining faces can be handed to a neighbouring
region without disconnecting anything.  So SAT only needs one Boolean per
(net, face) and degree constraints; labels and root distances disappear.

Induced path: a used face has exactly two used neighbours (pad squares count
as one node with exactly one).  Closed loops away from the pads are possible in
a model and simply dropped.

--clearance keeps the paths apart instead of filling the board: no two nets
share an edge OR a vertex (isolation_45_proto.py only forbids shared edges).
"""
import argparse
import json
import os
import random
import sys
import time

import bitwuzla
from bitwuzla import Kind

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolation_45_proto as iso


def make_case(name):
    """Cases of isolation_45_proto plus revN: N nets in reversed order.

    wideN: like revN with pitch 3 and enough margin for --clearance.
    """
    if name.startswith("wide"):
        T = int(name[4:])
        W, H, m = 4 * T + 6, 5 * T + 2, 2 * T - 1
        return W, H, T, {t: [(m, m + 1 + 3 * t - T // 2), (W - 1 - m, m + 1 + 3 * (T - 1 - t) - T // 2)]
                         for t in range(T)}
    if name.startswith("rev"):
        T = int(name[3:])
        W, H = 2 * T + 4, 2 * T + 3
        return W, H, T, {t: [(T, 2 * t + 2), (T + 3, 2 * (T - 1 - t) + 2)] for t in range(T)}
    return iso.make_case(name)


def solve(W, H, T, pads, clearance=False, timeout=60.0):
    """Returns (status, labels or None, solve seconds, number of assertions)."""
    faces, fsq, _, _, nbrs = iso.build_faces(W, H)
    if any(len(p) != 2 for p in pads.values()):
        raise ValueError("two pads per net required")
    sq = {q: [i for i, s in enumerate(fsq) if s == q] for ps in pads.values() for q in map(tuple, ps)}
    pad_of = {i: (t, k) for t, ps in pads.items() for k, q in enumerate(ps) for i in sq[tuple(q)]}
    tm, opts = bitwuzla.TermManager(), bitwuzla.Options()
    opts.set(bitwuzla.Option.PRODUCE_MODELS, True)
    opts.set(bitwuzla.Option.TIME_LIMIT_PER, int(timeout * 1000))
    bw = bitwuzla.Bitwuzla(tm, opts)
    B, n_assert = tm.mk_bool_sort(), 0

    def clause(lits):
        nonlocal n_assert
        n_assert += 1
        if not lits:                    # e.g. a pad walled in by foreign pads
            lits = [tm.mk_false()]
        bw.assert_formula(lits[0] if len(lits) == 1 else tm.mk_term(Kind.OR, lits))
    neg = lambda t: tm.mk_term(Kind.NOT, [t])
    true = tm.mk_true()
    u = [[true if pad_of.get(f, (None,))[0] == t else None if f in pad_of
          else tm.mk_const(B, f"u{t}_{f}") for f in range(len(faces))] for t in range(T)]

    def at_most(lits, k):
        # small neighbourhoods: forbid every (k+1)-subset
        from itertools import combinations
        for c in combinations(lits, k + 1):
            clause([neg(x) for x in c])
    for f in range(len(faces)):
        if f in pad_of:
            continue
        at_most([u[t][f] for t in range(T)], 1)
        for t in range(T):
            nb = [u[t][g] for g in nbrs[f] if u[t][g] is not None]
            not_f = neg(u[t][f])
            # exactly two used neighbours (at most 3 exist)
            if len(nb) < 2:
                clause([not_f])
                continue
            for skip in range(len(nb)):         # any len-1 of them contain one more
                clause([not_f] + [x for i, x in enumerate(nb) if i != skip])
            if len(nb) == 3:
                clause([not_f] + [neg(x) for x in nb])
    for t, ps in pads.items():
        for q in ps:
            own = set(sq[tuple(q)])
            out = sorted({g for f in own for g in nbrs[f]} - own)
            lits = [u[t][g] for g in out if u[t][g] is not None]
            clause(lits)
            if true not in lits:
                at_most(lits, 1)
    if clearance:
        around = {}
        for f, tri in enumerate(faces):
            for v in tri:
                around.setdefault(v, []).append(f)
        for fs in around.values():
            # one indicator per net and vertex: vertex touched by net t
            touch = []
            for t in range(T):
                lits = [u[t][f] for f in fs if u[t][f] is not None]
                if lits:
                    v = tm.mk_const(B)
                    for x in lits:
                        clause([neg(x), v])
                    touch.append(v)
            at_most(touch, 1)
    t0 = time.perf_counter()
    r = bw.check_sat()
    dt = time.perf_counter() - t0
    if r != bitwuzla.Result.SAT:
        return ("unsat" if r == bitwuzla.Result.UNSAT else "unknown"), None, dt, n_assert
    labels = [None] * len(faces)
    for t, ps in pads.items():
        stack = list(sq[tuple(ps[0])])
        for f in stack:
            labels[f] = t
        while stack:                              # component of the first pad
            f = stack.pop()
            for g in nbrs[f]:
                if labels[g] is None and u[t][g] is not None and (
                        g in pad_of or str(bw.get_value(u[t][g])) == "true"):
                    labels[g] = t
                    stack.append(g)
    if clearance:
        labels = [T if x is None else x for x in labels]
    else:
        rng, front = random.Random(0), [f for f, x in enumerate(labels) if x is not None]
        while front:                              # fill: grow regions at random
            f = front.pop(rng.randrange(len(front)))
            for g in nbrs[f]:
                if labels[g] is None:
                    labels[g] = labels[f]
                    front.append(g)
    return "sat", labels, dt, n_assert


def verify(W, H, T, pads, labels, clearance):
    """isolation_45_proto verifier plus vertex contacts for --clearance."""
    faces, fsq, _, edges, nbrs = iso.build_faces(W, H)
    bad = iso.verify_labels(W, H, T, pads, faces, fsq, edges, nbrs, labels, clearance)
    if clearance:
        at = {}
        for tri, lab in zip(faces, labels):
            for v in tri:
                if lab != T:
                    at.setdefault(v, set()).add(lab)
        bad += [f"vertex contact at {v}" for v, s in at.items() if len(s) > 1]
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="shuffle4_45")
    ap.add_argument("--clearance", action="store_true")
    ap.add_argument("--timeout", type=float, default=60)
    ap.add_argument("--out", required=True, help="path without extension")
    a = ap.parse_args()
    t0 = time.perf_counter()
    W, H, T, pads = make_case(a.case)
    st, labels, dt, n = solve(W, H, T, pads, a.clearance, a.timeout)
    bad = verify(W, H, T, pads, labels, a.clearance) if labels else []
    meta = {"case": a.case, "mode": "isolation_paths", "clearance": a.clearance, "W": W, "H": H, "T": T,
            "result": st if not bad else "error", "verify_ok": (not bad) if labels else None,
            "problems": bad[:5], "wall_s": round(dt, 3), "t_total_s": round(time.perf_counter() - t0, 3),
            "n_faces": 4 * W * H, "n_constraints": n, "pads": pads}
    if labels:
        faces, _, _, edges, _ = iso.build_faces(W, H)
        meta["region_boundaries"] = iso.extract_region_boundaries(faces, edges, labels, T)
    with open(a.out + ".json", "w") as f:
        json.dump(meta, f, indent=1)
    print(json.dumps({k: v for k, v in meta.items() if k not in ("region_boundaries", "pads")}), flush=True)


if __name__ == "__main__":
    main()
