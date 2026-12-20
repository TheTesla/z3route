"""Lazy CEGAR for the polygon-copper model using z3 (incremental).

Base problem is built with cross-net segment assertions omitted
(Problem(skip_cross_net=True)).  Each round solves, decodes the contours,
checks every cross-net contour edge pair with exact integer geometry
(seg_touch) and adds seg_collision_free for violated pairs via z3's
incremental solver.  Only a model passing polyroute.verify() is reported sat.
"""
import argparse
import json
import os
import sys
import time

import z3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from polyroute import (Problem, Z3Builder, bus_layout, seg_collision_free,  # noqa: E402
                       seg_touch, sgn8, verify)


def var_width(p, name):
    if name.startswith("p") or name.startswith("l") or "_" not in name:
        return p.W
    if "h" in name and name.startswith("p"):
        return p.W
    if name.startswith("d"):
        return 3
    return 8


def decode(p, model):
    sol = {}
    for name in p.varnames():
        val = model.eval(z3.BitVec(name, var_width(p, name)), model_completion=True)
        sol[name] = val.as_long()
    return sol


def contour_points(p, sol, cont):
    tag = cont["tag"]
    return [(sgn8(sol[f"p{tag}_{k}_x"], p.W), sgn8(sol[f"p{tag}_{k}_y"], p.W))
            for k in range(cont["n"])]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--layout", choices=["bus"], default="bus")
    ap.add_argument("--nets", type=int, default=2)
    ap.add_argument("--pitch", type=int, default=8)
    ap.add_argument("--segments", type=int, default=8)
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    wall0 = time.perf_counter()
    lay = bus_layout(args.nets, pitch=args.pitch)
    p = Problem(lay, args.segments, skip_cross_net=True)
    t0 = time.perf_counter()
    b = Z3Builder(p.W)
    cons = p.build(b)
    t_build = time.perf_counter() - t0
    allc = p._allc
    nets = lay.nets
    s = z3.Solver()
    s.set("timeout", int(max(1.0, args.timeout) * 1000))
    s.add(*[c.x for c in cons])

    added = set()
    iters = []
    t_solve_total = 0.0
    added_constraints = 0
    status = "unknown"
    verify_ok = None
    problems = []
    deadline = time.perf_counter() + args.timeout
    it = 0
    while True:
        it += 1
        t0 = time.perf_counter()
        r = s.check()
        solve_s = time.perf_counter() - t0
        t_solve_total += solve_s
        if r == z3.sat:
            status = "sat"
        elif r == z3.unsat:
            status = "unsat"
        else:
            status = "unknown"
            iters.append({"iter": it, "solve_s": round(solve_s, 3),
                          "result": status, "added_total": len(added)})
            break
        if status != "sat":
            iters.append({"iter": it, "solve_s": round(solve_s, 3),
                          "result": status, "added_total": len(added)})
            break
        model = s.model()
        sol = decode(p, model)
        # exact cross-net violations
        violated = set()
        for i in range(len(nets)):
            for j in range(i + 1, len(nets)):
                if not set(nets[i].layers) & set(nets[j].layers):
                    continue
                for ci, ca in enumerate(allc[i]):
                    pa = contour_points(p, sol, ca)
                    na = ca["n"]
                    for cj, cb in enumerate(allc[j]):
                        pb = contour_points(p, sol, cb)
                        nb = cb["n"]
                        for k in range(na):
                            a0, a1 = pa[k], pa[(k + 1) % na]
                            for l in range(nb):
                                b0, b1 = pb[l], pb[(l + 1) % nb]
                                if seg_touch(a0, a1, b0, b1):
                                    violated.add((i, ci, k, j, cj, l))
        new = sorted(violated - added)
        iters.append({"iter": it, "solve_s": round(solve_s, 3),
                      "violated": len(violated),
                      "added_total": len(added)})
        if not new:
            if violated:
                raise RuntimeError("internal error: violated pair not added")
            rep = verify(lay, args.segments, sol)
            verify_ok = rep.ok
            problems = rep.problems[:8]
            break
        if time.perf_counter() > deadline:
            status = "unknown"
            break
        for (i, ci, k, j, cj, l) in new:
            ca, cb = allc[i][ci], allc[j][cj]
            af = seg_collision_free(
                b, ca["pts"][k][0], ca["pts"][k][1], ca["dr"][k], ca["labs"][k],
                cb["pts"][l][0], cb["pts"][l][1], cb["dr"][l], cb["labs"][l])
            s.add(af.x)
            added.add((i, ci, k, j, cj, l))
            added_constraints += 1
    res = {
        "mode": "poly_lazy_z3", "layout": args.layout,
        "nets": args.nets, "pitch": args.pitch, "n_seg": args.segments,
        "result": status, "verify_ok": verify_ok, "verify_problems": problems,
        "n_constraints_base": len(cons),
        "n_collision_constraints_total": (args.nets * (args.nets - 1) // 2
                                          * args.segments * args.segments),
        "n_added": added_constraints, "n_rounds": len(iters),
        "t_build_s": round(t_build, 3), "t_solve_s": round(t_solve_total, 3),
        "t_total_s": round(time.perf_counter() - wall0, 3),
        "iterations": iters,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res), flush=True)


if __name__ == "__main__":
    main()
