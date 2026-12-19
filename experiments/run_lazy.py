"""Lazy collision (CEGAR) experiment for the general Centerline model.

Base CNF/constraints omit all cross-net collision predicates.  Each SAT model
is checked with exact integer geometry; only violated segment pairs get their
exact SA9 constraint added permanently to the incremental solver.  A model is
accepted as SAT only after it passes the exact verifier.

General/exact: no channels, ordering, envelope or other restrictions.
"""
import argparse
import json
import os
import sys
import time

import z3

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import centerline_lib as cl
from run_board import make_board

DIRS = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]


def _orient(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_seg(a, b, p):
    return (min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and
            min(a[1], b[1]) <= p[1] <= max(a[1], b[1]) and
            _orient(a, b, p) == 0)


def seg_intersect(a1, a2, b1, b2):
    o1, o2 = _orient(a1, a2, b1), _orient(a1, a2, b2)
    o3, o4 = _orient(b1, b2, a1), _orient(b1, b2, a2)
    if ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and \
       ((o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0)):
        return True
    return ((o1 == 0 and _on_seg(a1, a2, b1)) or
            (o2 == 0 and _on_seg(a1, a2, b2)) or
            (o3 == 0 and _on_seg(b1, b2, a1)) or
            (o4 == 0 and _on_seg(b1, b2, a2)))


def base_constraints(board):
    names = ["VCC", "SCL", "SDA", "MFP", "GND", "RST", "ENA", "ENB", "ENC",
             "END", "ENE", "ENF", "ENG", "ENH", "ENI", "ENJ", "ENK", "ENL"][:board.T]
    traces = [cl.declare_trace(nm, board.n) for nm in names]
    cons = []
    for tr in traces:
        for i in range(len(tr) - 1):
            cons.append(cl.segment(tr[i][0], tr[i][1], tr[i + 1][0], tr[i + 1][1],
                                   tr[i][2], tr[i][3]))
            cons.append(cl.bend_45(tr[i][3], tr[i][2], tr[i + 1][2]))
    xmin, xmax = board.xlim
    ymin, ymax = board.ylim
    for i, tr in enumerate(traces):
        sx, sy = board.starts[i]
        ex, ey = board.ends[i]
        cons.extend([tr[0][0] == sx, tr[0][1] == sy,
                     tr[-1][0] == ex, tr[-1][1] == ey])
        for pt in tr:
            cons.extend([pt[0] >= xmin, pt[0] <= xmax,
                         pt[1] >= ymin, pt[1] <= ymax])
    return traces, cons


def extract_polylines(model, traces):
    polys, drls = [], []
    for tr in traces:
        pts, drs, ls = [], [], []
        for seg in tr:
            pts.append((cl._signed8(model.eval(seg[0], model_completion=True).as_long()),
                        cl._signed8(model.eval(seg[1], model_completion=True).as_long())))
            drs.append(model.eval(seg[2], model_completion=True).as_long() & 7)
            ls.append(cl._signed8(model.eval(seg[3], model_completion=True).as_long()))
        polys.append(pts)
        drls.append((drs, ls))
    return polys, drls


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="bus")
    ap.add_argument("--T", type=int, default=6)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--solver", default="qf_bv", choices=["qf_bv", "default"])
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--max_iters", type=int, default=100)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    board = make_board(args.family, args.T, args.n)
    t0 = time.perf_counter()
    traces, base = base_constraints(board)
    intervals = [cl._trace_intervals(tr) for tr in traces]
    n_pairs = (board.T * (board.T - 1) // 2) * (board.n - 1) ** 2

    # shared SA9 pair predicate: exact not-collision (4-axis separating test)
    def pair_con(a, b, sa, sb):
        seps = []
        for k in range(4):
            amin, amax = intervals[a][sa][k]
            bmin, bmax = intervals[b][sb][k]
            seps.append(z3.Or(amax < bmin, bmax < amin))
        return z3.Or(seps)

    if args.solver == "qf_bv":
        s = z3.SolverFor("QF_BV")
    else:
        s = z3.Solver()
    s.set("timeout", args.timeout * 1000)
    s.add(*base)
    t_base = time.perf_counter() - t0

    added = set()
    iterations = []
    result = "unknown"
    verify_ok = None
    problems = []
    total_solve = 0.0
    polys = drls = None
    deadline = time.perf_counter() + args.timeout

    for it in range(1, args.max_iters + 1):
        remaining = deadline - time.perf_counter()
        if remaining <= 0.5:
            result = "timeout"
            break
        t1 = time.perf_counter()
        r = s.check()
        dt = time.perf_counter() - t1
        total_solve += dt
        if r == z3.unsat:
            result = "unsat"
            iterations.append({"iter": it, "solve_s": round(dt, 3),
                               "violated": 0, "added_total": len(added)})
            break
        if r == z3.unknown:
            result = "unknown"
            iterations.append({"iter": it, "solve_s": round(dt, 3),
                               "violated": None, "added_total": len(added)})
            break
        m = s.model()
        polys, drls = extract_polylines(m, traces)
        violations = []
        for a in range(board.T):
            for b in range(a + 1, board.T):
                for sa in range(board.n - 1):
                    a1, a2 = polys[a][sa], polys[a][sa + 1]
                    for sb in range(board.n - 1):
                        b1, b2 = polys[b][sb], polys[b][sb + 1]
                        if seg_intersect(a1, a2, b1, b2):
                            violations.append((a, b, sa, sb))
        new = [v for v in violations if v not in added]
        iterations.append({"iter": it, "solve_s": round(dt, 3),
                           "violated": len(violations),
                           "new": len(new), "added_total": len(added) + len(new)})
        print(f"iter {it}: solve={dt:.2f}s violated={len(violations)} "
              f"new={len(new)} added_total={len(added)+len(new)}", flush=True)
        if not violations:
            problems = cl.verify_points(board, polys, drls, check_channels=False)
            verify_ok = (len(problems) == 0)
            result = "sat" if verify_ok else "sat_unverified"
            break
        # CEGAR refinement: add exact SA9 constraints for violated pairs
        for (a, b, sa, sb) in new:
            s.add(pair_con(a, b, sa, sb))
            added.add((a, b, sa, sb))
        if not new:
            # safety: model violates an already-added pair -> inconsistent
            result = "inconsistent"
            break
    if result == "unknown":
        result = "timeout"

    out = {
        "board": board.name, "family": args.family, "T": args.T, "n": args.n,
        "mode": "lazy_sa9_z3", "solver": args.solver,
        "t_base_s": round(t_base, 3), "t_solve_s": round(total_solve, 3),
        "iterations": iterations, "n_added": len(added),
        "n_collision_pairs_total": n_pairs,
        "result": result, "verify_ok": verify_ok,
        "verify_problems": [] if verify_ok else (problems[:5] if verify_ok is False else []),
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(out, f, indent=2)
    print(json.dumps(out), flush=True)


if __name__ == "__main__":
    main()
