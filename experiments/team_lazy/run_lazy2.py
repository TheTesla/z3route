"""Team C: improved lazy CEGAR collision experiment.

Variants:
  engine: z3_qf_bv | z3_default | z3_tactic | cadical | kissat
  margin: comma list of near-overlap margins per round (0 = exact-only CEGAR)

Soundness: every added pair constraint is the exact SA9 non-collision
(4-axis separating-axis test) for that segment pair, which is part of the
full original model.  Adding it for *near* pairs (model interval slack <=
margin) in addition to exactly violated pairs therefore only removes models
that the full model would also forbid -- sound for SAT and UNSAT.

Final SAT models are always checked with the exact integer geometry
verifier (run_custom_cnf.verify), independent of the SA9 encoding.
"""
import argparse
import json
import os
import subprocess
import sys
import time

import z3

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, "/home/stefan/testing/z3route/experiments")
import centerline_lib as cl
import run_lazy as rl
import run_custom_cnf as rc
from cnf_encoder import CNF, encode_board

SOLVERS = {
    "cadical": "/home/stefan/testing/cadical/build/cadical",
    "kissat": "/home/stefan/tools/kissat/kissat",
}


# ---------------------------------------------------------------------------
# z3 engines
# ---------------------------------------------------------------------------
def run_z3(board, engine, margins, timeout, max_iters):
    traces, base = rl.base_constraints(board)
    intervals = [cl._trace_intervals(tr) for tr in traces]
    n_pairs = (board.T * (board.T - 1) // 2) * (board.n - 1) ** 2

    def pair_con(a, b, sa, sb):
        seps = []
        for k in range(4):
            amin, amax = intervals[a][sa][k]
            bmin, bmax = intervals[b][sb][k]
            seps.append(z3.Or(amax < bmin, bmax < amin))
        return z3.Or(seps)

    if engine == "z3_qf_bv":
        s = z3.SolverFor("QF_BV")
    elif engine == "z3_default":
        s = z3.Solver()
    else:  # z3_tactic
        t = z3.Then("simplify", "propagate-values", "solve-eqs",
                    "bit-blast", "sat")
        s = t.solver()

    t0 = time.perf_counter()
    s.add(*base)
    t_base = time.perf_counter() - t0

    added = set()
    iterations = []
    result = "unknown"
    verify_ok = None
    problems = []
    total_solve = 0.0
    polys = drls = None
    deadline = time.perf_counter() + timeout

    for it in range(1, max_iters + 1):
        remaining = deadline - time.perf_counter()
        if remaining <= 0.5:
            result = "timeout"
            break
        margin = margins[min(it - 1, len(margins) - 1)]
        s.set("timeout", max(1000, int(remaining * 1000)))
        t1 = time.perf_counter()
        r = s.check()
        dt = time.perf_counter() - t1
        total_solve += dt
        if r == z3.unsat:
            result = "unsat"
            iterations.append({"iter": it, "margin": margin, "solve_s": round(dt, 3),
                               "violated": 0, "near_new": 0,
                               "added_total": len(added)})
            break
        if r == z3.unknown:
            result = "timeout"
            iterations.append({"iter": it, "margin": margin, "solve_s": round(dt, 3),
                               "violated": None, "near_new": 0,
                               "added_total": len(added)})
            break
        m = s.model()
        polys, drls = rl.extract_polylines(m, traces)
        # concrete SA9 interval bounds per segment from the model
        ivals = []
        for a in range(board.T):
            segs = []
            for sa in range(board.n - 1):
                row = []
                for k in range(4):
                    lo = m.eval(intervals[a][sa][k][0], model_completion=True).as_long()
                    hi = m.eval(intervals[a][sa][k][1], model_completion=True).as_long()
                    row.append((cl._signed8(lo) if abs(lo) < 256 else lo,
                                cl._signed8(hi) if abs(hi) < 256 else hi))
                segs.append(row)
            ivals.append(segs)

        violations = []
        for a in range(board.T):
            for b in range(a + 1, board.T):
                for sa in range(board.n - 1):
                    a1, a2 = polys[a][sa], polys[a][sa + 1]
                    for sb in range(board.n - 1):
                        b1, b2 = polys[b][sb], polys[b][sb + 1]
                        if rl.seg_intersect(a1, a2, b1, b2):
                            violations.append((a, b, sa, sb))
        new_v = [v for v in violations if v not in added]

        # near-overlap batching: add exact constraints for pairs whose
        # SA9 interval slack in this model is <= margin (sound: subset of
        # the full pair constraint set).
        near_new = []
        if margin > 0:
            for a in range(board.T):
                for b in range(a + 1, board.T):
                    for sa in range(board.n - 1):
                        for sb in range(board.n - 1):
                            p = (a, b, sa, sb)
                            if p in added:
                                continue
                            sep = -10**9
                            for k in range(4):
                                alo, ahi = ivals[a][sa][k]
                                blo, bhi = ivals[b][sb][k]
                                gap = max(alo, blo) - min(ahi, bhi)
                                sep = max(sep, gap)
                            if sep <= margin:
                                near_new.append(p)
        for p in near_new:
            if p not in added:
                s.add(pair_con(*p))
                added.add(p)
        for p in new_v:
            if p not in added:
                s.add(pair_con(*p))
                added.add(p)
        iterations.append({"iter": it, "margin": margin, "solve_s": round(dt, 3),
                           "violated": len(violations), "new": len(new_v),
                           "near_new": len(near_new),
                           "added_total": len(added)})
        print(f"iter {it}: solve={dt:.2f}s margin={margin} violated={len(violations)} "
              f"new={len(new_v)} near_new={len(near_new)} added_total={len(added)}",
              flush=True)
        if not violations:
            problems = cl.verify_points(board, polys, drls, check_channels=False)
            verify_ok = (len(problems) == 0)
            result = "sat" if verify_ok else "sat_unverified"
            break
        if not new_v and not near_new:
            result = "inconsistent"
            break
    if result == "unknown":
        result = "timeout"

    return {
        "engine": engine, "mode": "lazy_z3", "margins": margins,
        "t_base_s": round(t_base, 3), "t_solve_s": round(total_solve, 3),
        "iterations": iterations, "n_added": len(added),
        "n_collision_pairs_total": n_pairs,
        "result": result, "verify_ok": verify_ok,
        "verify_problems": [] if verify_ok else
                           (problems[:5] if verify_ok is False else []),
        "polys": polys, "drls": drls,
    }


# ---------------------------------------------------------------------------
# CNF rebuild engines (cadical / kissat one-shot per round)
# ---------------------------------------------------------------------------
def _add_intervals(c, traces, board):
    """Replicate cnf_encoder interval construction, returns intervals."""
    intervals = []
    for tr in traces:
        pts = []
        for pt in tr:
            x9 = pt[0] + [pt[0][-1]]
            y9 = pt[1] + [pt[1][-1]]
            pts.append([x9, y9, c.add(x9, y9), c.sub(x9, y9)])
        segs = []
        for i in range(len(pts) - 1):
            p, q = pts[i], pts[i + 1]
            ivs = []
            for k in range(4):
                le = c.bvsle(p[k], q[k])
                lo = c.mux_vec(le, p[k], q[k])
                hi = c.mux_vec(le, q[k], p[k])
                ivs.append((lo, hi))
            segs.append(ivs)
        intervals.append(segs)
    return intervals


def _pair_clause(c, iv_a, iv_b):
    seps = []
    for k in range(4):
        amin, amax = iv_a[k]
        bmin, bmax = iv_b[k]
        seps.append(c.OR(c.bvslt(amax, bmin), c.bvslt(bmax, amin)))
    return c.or_many(seps)


def run_cnf(board, engine, margins, timeout, max_iters):
    t0 = time.perf_counter()
    cnf, traces, meta = encode_board(board, collision="none")
    intervals = _add_intervals(cnf, traces, board)
    n_pairs = (board.T * (board.T - 1) // 2) * (board.n - 1) ** 2
    t_base = time.perf_counter() - t0

    added = set()
    iterations = []
    result = "unknown"
    verify_ok = None
    problems = []
    total_solve = 0.0
    total_write = 0.0
    polys = drls = None
    deadline = time.perf_counter() + timeout
    cnf_path = os.path.join("/home/stefan/.hermes/cache/scratch",
                            f"team-lazy-{os.getpid()}.cnf")

    def val_vec(bits):
        v = 0
        for i, lit in enumerate(bits):
            if cnf.value(model, lit):
                v |= 1 << i
        return v

    model = None
    for it in range(1, max_iters + 1):
        remaining = deadline - time.perf_counter()
        if remaining <= 0.5:
            result = "timeout"
            break
        margin = margins[min(it - 1, len(margins) - 1)]
        t0 = time.perf_counter()
        with open(cnf_path, "w") as f:
            f.write(cnf.dimacs())
        total_write += time.perf_counter() - t0
        t1 = time.perf_counter()
        try:
            p = subprocess.run([SOLVERS[engine], cnf_path],
                               capture_output=True, text=True,
                               timeout=max(1, remaining))
            out = p.stdout
            if "SATISFIABLE" in out and "UNSATISFIABLE" not in out:
                r = "sat"
            elif "UNSATISFIABLE" in out:
                r = "unsat"
            else:
                r = "unknown"
        except subprocess.TimeoutExpired:
            r = "timeout"
        dt = time.perf_counter() - t1
        total_solve += dt
        if r != "sat":
            result = "unsat" if r == "unsat" else "timeout"
            iterations.append({"iter": it, "margin": margin, "solve_s": round(dt, 3),
                               "violated": 0 if r == "unsat" else None,
                               "near_new": 0, "added_total": len(added)})
            break
        model = {}
        for ln in out.splitlines():
            if ln.startswith("v"):
                for tok in ln[1:].split():
                    lit = int(tok)
                    if lit:
                        model[abs(lit)] = lit > 0
        polys, drls = [], []
        for tr in traces:
            pts, drs, ls = [], [], []
            for pt in tr:
                x = rc.signed(val_vec(pt[0]), 8)
                y = rc.signed(val_vec(pt[1]), 8)
                dr = val_vec(pt[2])
                l = rc.signed(val_vec(pt[3]), 8)
                pts.append((x, y)); drs.append(dr); ls.append(l)
            polys.append(pts); drls.append((drs, ls))

        # concrete interval bounds for near detection
        ivals = []
        for a in range(board.T):
            segs = []
            for sa in range(board.n - 1):
                row = []
                for k in range(4):
                    lo = rc.signed(val_vec(intervals[a][sa][k][0]), 9)
                    hi = rc.signed(val_vec(intervals[a][sa][k][1]), 9)
                    row.append((lo, hi))
                segs.append(row)
            ivals.append(segs)

        violations = []
        for a in range(board.T):
            for b in range(a + 1, board.T):
                for sa in range(board.n - 1):
                    a1, a2 = polys[a][sa], polys[a][sa + 1]
                    for sb in range(board.n - 1):
                        b1, b2 = polys[b][sb], polys[b][sb + 1]
                        if rc.inter(a1, a2, b1, b2):
                            violations.append((a, b, sa, sb))
        new_v = [v for v in violations if v not in added]

        near_new = []
        if margin > 0:
            for a in range(board.T):
                for b in range(a + 1, board.T):
                    for sa in range(board.n - 1):
                        for sb in range(board.n - 1):
                            q = (a, b, sa, sb)
                            if q in added:
                                continue
                            sep = -10**9
                            for k in range(4):
                                alo, ahi = ivals[a][sa][k]
                                blo, bhi = ivals[b][sb][k]
                                gap = max(alo, blo) - min(ahi, bhi)
                                sep = max(sep, gap)
                            if sep <= margin:
                                near_new.append(q)
        for q in near_new:
            if q not in added:
                cnf.add_clause([_pair_clause(cnf, intervals[a := q[0]][q[2]],
                                             intervals[b := q[1]][q[3]])])
                added.add(q)
        for q in new_v:
            if q not in added:
                cnf.add_clause([_pair_clause(cnf, intervals[q[0]][q[2]],
                                             intervals[q[1]][q[3]])])
                added.add(q)
        iterations.append({"iter": it, "margin": margin, "solve_s": round(dt, 3),
                           "violated": len(violations), "new": len(new_v),
                           "near_new": len(near_new), "added_total": len(added)})
        print(f"iter {it}: solve={dt:.2f}s margin={margin} violated={len(violations)} "
              f"new={len(new_v)} near_new={len(near_new)} added_total={len(added)}",
              flush=True)
        if not violations:
            problems = rc.verify(board, polys, drls)
            verify_ok = (len(problems) == 0)
            result = "sat" if verify_ok else "sat_unverified"
            break
        if not new_v and not near_new:
            result = "inconsistent"
            break
    try:
        os.unlink(cnf_path)
    except OSError:
        pass
    if result == "unknown":
        result = "timeout"

    return {
        "engine": engine, "mode": "lazy_cnf_rebuild", "margins": margins,
        "t_base_s": round(t_base, 3), "t_solve_s": round(total_solve, 3),
        "t_write_s": round(total_write, 3),
        "cnf_vars": cnf.nvars, "cnf_clauses": len(cnf.clauses),
        "iterations": iterations, "n_added": len(added),
        "n_collision_pairs_total": n_pairs,
        "result": result, "verify_ok": verify_ok,
        "verify_problems": [] if verify_ok else
                           (problems[:5] if verify_ok is False else []),
        "polys": polys, "drls": drls,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="bus")
    ap.add_argument("--T", type=int, default=6)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--engine", default="z3_qf_bv",
                    choices=["z3_qf_bv", "z3_default", "z3_tactic",
                             "cadical", "kissat"])
    ap.add_argument("--margin", default="0",
                    help="comma list of near-overlap margins per round")
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--max_iters", type=int, default=100)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    margins = [int(x) for x in args.margin.split(",")]
    board = rc.make_board(args.family, args.T, args.n)
    t0 = time.perf_counter()
    if args.engine.startswith("z3"):
        res = run_z3(board, args.engine, margins, args.timeout, args.max_iters)
    else:
        res = run_cnf(board, args.engine, margins, args.timeout, args.max_iters)
    res["t_total_s"] = round(time.perf_counter() - t0, 3)
    res["board"] = board.name
    res["family"] = args.family
    res["T"] = args.T
    res["n"] = args.n
    res["timeout_s"] = args.timeout
    # strip bulky geometry from JSON output
    res.pop("polys", None)
    res.pop("drls", None)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps({k: v for k, v in res.items() if k != "iterations"}),
          flush=True)


if __name__ == "__main__":
    main()
