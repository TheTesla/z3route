"""Lazy CEGAR for the polygon-copper model using Bitwuzla (incremental).

Base problem is built with cross-net assertions omitted
(Problem(skip_cross_net=True)); each round solves, decodes contour points,
checks exact cross-net edge pairs (seg_touch) and adds seg_collision_free for
violated pairs via Bitwuzla's incremental assert_formula.  SAT counts only
after polyroute.verify() passes.
"""
import argparse
import json
import os
import sys
import threading
import time

import bitwuzla

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from polyroute import (Problem, bus_layout, seg_collision_free, seg_touch,  # noqa: E402
                       sgn8, verify)


def var_width(p, name):
    if name.startswith("p") or name.startswith("l") or "_" not in name:
        return p.W
    if name.startswith("d"):
        return 3
    return 8


def decode(p, bw, decls):
    sol = {}
    for name in p.varnames():
        df = decls.get(name)
        if df is None:
            continue
        sol[name] = int(str(bw.get_value(df).value()), 2)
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
    ap.add_argument("--max-new", type=int, default=0,
                    help="cap newly asserted segment pairs per round (0 = all)")
    ap.add_argument("--smt2-dir", default="/home/stefan/.hermes/cache/scratch")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    wall0 = time.perf_counter()
    lay = bus_layout(args.nets, pitch=args.pitch)
    p = Problem(lay, args.segments, skip_cross_net=True)
    os.makedirs(args.smt2_dir, exist_ok=True)
    base_path = os.path.join(
        args.smt2_dir, f"poly_lazy_{args.layout}_{args.nets}_{args.segments}_{os.getpid()}.smt2")
    t0 = time.perf_counter()
    p.to_smt2(base_path)
    t_build = time.perf_counter() - t0
    allc = p._allc
    nets = lay.nets
    size_mb = round(os.path.getsize(base_path) / 1e6, 2)

    opts = bitwuzla.Options()
    opts.set(bitwuzla.Option.PRODUCE_MODELS, True)
    parser = bitwuzla.Parser(bitwuzla.TermManager(), opts)
    terminated = {"flag": False}
    parser.configure_terminator(lambda: terminated["flag"])
    parser.configure_auto_print_model(False)
    t0 = time.perf_counter()
    parser.parse(base_path, parse_only=True, parse_file=True)
    t_parse = time.perf_counter() - t0
    bw = parser.bitwuzla()
    decls = {str(df.symbol()): df for df in parser.get_declared_funs()}
    timer = threading.Timer(float(args.timeout),
                            lambda: terminated.__setitem__("flag", True))
    timer.start()

    added = set()
    iters = []
    t_solve_total = 0.0
    status = "unknown"
    verify_ok = None
    problems = []
    deadline = time.perf_counter() + args.timeout
    it = 0
    while True:
        it += 1
        t0 = time.perf_counter()
        r = bw.check_sat()
        solve_s = time.perf_counter() - t0
        t_solve_total += solve_s
        status = {bitwuzla.Result.SAT: "sat", bitwuzla.Result.UNSAT: "unsat",
                  bitwuzla.Result.UNKNOWN: "unknown"}[r]
        if status != "sat":
            iters.append({"iter": it, "solve_s": round(solve_s, 3),
                          "result": status, "added_total": len(added)})
            break
        sol = decode(p, bw, decls)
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
        if args.max_new > 0 and len(new) > args.max_new:
            new = new[:args.max_new]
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
        t0 = time.perf_counter()
        for (i, ci, k, j, cj, l) in new:
            ca, cb = allc[i][ci], allc[j][cj]
            af = seg_collision_free(
                ca["pts"][k][0].b, ca["pts"][k][0], ca["pts"][k][1],
                ca["dr"][k], ca["labs"][k],
                cb["pts"][l][0], cb["pts"][l][1], cb["dr"][l], cb["labs"][l])
            bw.assert_formula(parser.parse_term(af.x))
            added.add((i, ci, k, j, cj, l))
        t_assert = time.perf_counter() - t0
        iters[-1]["assert_s"] = round(t_assert, 3)
    timer.cancel()
    res = {
        "mode": "poly_lazy_bitwuzla", "layout": args.layout,
        "nets": args.nets, "pitch": args.pitch, "n_seg": args.segments,
        "result": status, "verify_ok": verify_ok, "verify_problems": problems,
        "n_constraints_base": None,
        "n_collision_constraints_total": (args.nets * (args.nets - 1) // 2
                                          * args.segments * args.segments),
        "n_added": len(added), "n_rounds": len(iters),
        "max_new": args.max_new,
        "size_mb": size_mb,
        "t_build_s": round(t_build, 3), "t_parse_s": round(t_parse, 3),
        "t_solve_s": round(t_solve_total, 3),
        "t_total_s": round(time.perf_counter() - wall0, 3),
        "iterations": iters,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res), flush=True)


if __name__ == "__main__":
    main()
