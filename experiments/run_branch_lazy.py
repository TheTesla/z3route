"""Lazy-CEGAR runner for the branched-trace model (Bitwuzla, no z3).

Base formula has no cross-net collision constraints.  Each round solves the
current formula, checks every cross-net branch segment pair with exact integer
geometry and asserts the SA9 collision-free constraint for every violated pair
through Bitwuzla's incremental API.  Only a model passing the exact verifier is
reported as SAT.
"""
import argparse
import json
import os
import sys
import threading
import time

import bitwuzla

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import branch_model as bm
from run_branch import verify
from run_custom_cnf import inter, signed


def add_collision_constraint(bw, decls, pair):
    i, sa, j, sb = pair
    Kind = bitwuzla.Kind
    tm = bw.term_mgr()
    parts = []
    for k in range(4):
        a_lo = decls[f"s{i}_{sa}_{k}lo"]
        a_hi = decls[f"s{i}_{sa}_{k}hi"]
        b_lo = decls[f"s{j}_{sb}_{k}lo"]
        b_hi = decls[f"s{j}_{sb}_{k}hi"]
        parts.append(tm.mk_term(Kind.BV_SLT, [a_hi, b_lo]))
        parts.append(tm.mk_term(Kind.BV_SLT, [b_hi, a_lo]))
    bw.assert_formula(tm.mk_term(Kind.OR, parts))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--layout", choices=sorted(bm.LAYOUTS), default="demo")
    ap.add_argument("--segments", type=int, default=None)
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--smt2-dir", default="/home/stefan/.hermes/cache/scratch")
    ap.add_argument("--same-net-disjoint", action="store_true")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    wall0 = time.perf_counter()
    nets, board = bm.LAYOUTS[args.layout]
    n_seg = args.segments if args.segments is not None else bm.N_SEG
    smt2_path = os.path.join(args.smt2_dir, f"branch_lazy_{args.layout}_{os.getpid()}.smt2")
    meta = bm.write_smt2(smt2_path, n_seg=n_seg, nets=nets, board=board, lazy=True,
                         same_net_disjoint=args.same_net_disjoint)

    opts = bitwuzla.Options()
    opts.set(bitwuzla.Option.PRODUCE_MODELS, True)
    parser = bitwuzla.Parser(bitwuzla.TermManager(), opts)
    terminated = {"flag": False}
    parser.configure_terminator(lambda: terminated["flag"])
    parser.configure_auto_print_model(False)
    t0 = time.perf_counter()
    parser.parse(smt2_path, parse_only=True, parse_file=True)
    t_parse = time.perf_counter() - t0
    bw = parser.bitwuzla()
    decls = {str(df.symbol()): df for df in parser.get_declared_funs()}

    deadline = time.perf_counter() + args.timeout
    timer = threading.Timer(args.timeout,
                            lambda: terminated.__setitem__("flag", True))
    timer.start()
    t0 = time.perf_counter()
    r = bw.check_sat()
    solve_s = time.perf_counter() - t0
    status = {bitwuzla.Result.SAT: "sat", bitwuzla.Result.UNSAT: "unsat",
              bitwuzla.Result.UNKNOWN: "unknown"}[r]

    added = set()
    iters = []
    t_solve_total = 0.0
    verify_ok = None
    problems = []
    branch_pts = None
    branch_drls = None
    it = 0
    n_seg = meta["n_seg"]
    brs = meta["branches"]
    while status == "sat":
        it += 1
        t_solve_total += solve_s
        t0 = time.perf_counter()
        pts_all, drls_all = [], []
        for bi in range(meta["n_branches"]):
            pts, drs, ls = [], [], []
            for j in range(meta["n_points"]):
                pts.append((signed(int(str(bw.get_value(decls[f"x_b{bi:02d}_{j:02d}"]).value()), 2), 8),
                            signed(int(str(bw.get_value(decls[f"y_b{bi:02d}_{j:02d}"]).value()), 2), 8)))
                drs.append(int(str(bw.get_value(decls[f"dr_b{bi:02d}_{j:02d}"]).value()), 2) & 7)
                ls.append(signed(int(str(bw.get_value(decls[f"l_b{bi:02d}_{j:02d}"]).value()), 2), 8))
            pts_all.append(pts)
            drls_all.append((drs, ls))
        t_decode = time.perf_counter() - t0

        violated = []
        for a in range(len(brs)):
            for b in range(a + 1, len(brs)):
                if brs[a]["net"] == brs[b]["net"]:
                    continue
                A, B = pts_all[a], pts_all[b]
                for sa in range(n_seg):
                    for sb in range(n_seg):
                        if inter(A[sa], A[sa + 1], B[sb], B[sb + 1]):
                            violated.append((a, sa, b, sb))
        new = sorted(set(p for p in violated if p not in added))
        iters.append({"iter": it, "solve_s": round(solve_s, 3),
                      "decode_s": round(t_decode, 3),
                      "violated": len(violated), "added_total": len(added)})
        if not new:
            if violated:
                raise RuntimeError("internal error: violated pair not added")
            problems = verify(meta, pts_all, drls_all)
            verify_ok = (len(problems) == 0)
            branch_pts = [[list(p) for p in pts] for pts in pts_all]
            branch_drls = [[list(drs), list(ls)] for drs, ls in drls_all]
            break
        if time.perf_counter() > deadline:
            status = "timeout/unknown"
            break
        for p in new:
            add_collision_constraint(bw, decls, p)
            added.add(p)
        t0 = time.perf_counter()
        r = bw.check_sat()
        solve_s = time.perf_counter() - t0
        status = {bitwuzla.Result.SAT: "sat", bitwuzla.Result.UNSAT: "unsat",
                  bitwuzla.Result.UNKNOWN: "timeout/unknown"}[r]
        if status == "unsat":
            break
    timer.cancel()
    total_pairs = sum(1 for a in range(len(brs)) for b in range(a + 1, len(brs))
                      if brs[a]["net"] != brs[b]["net"]) * n_seg * n_seg
    res = {
        "mode": "branch_bitwuzla_lazy",
        "result": status, "verify_ok": verify_ok,
        "verify_problems": problems[:8],
        "size_mb": meta["size_mb"],
        "t_build_s": meta["t_build_s"], "t_write_s": meta["t_write_s"],
        "t_parse_s": round(t_parse, 3),
        "t_solve_s": round(t_solve_total, 3),
        "t_total_s": round(time.perf_counter() - wall0, 3),
        "n_constraints": meta["n_constraints"],
        "n_collision_constraints": meta["n_collision_constraints"],
        "same_net_disjoint": meta.get("same_net_disjoint", False),
        "n_same_net_constraints": meta.get("n_same_net_constraints", 0),
        "n_branches": meta["n_branches"], "n_nets": meta["n_nets"],
        "n_seg": n_seg, "n_rounds": len(iters), "n_added": len(added),
        "layout": args.layout,
        "board": meta["board"], "nets": meta["nets"],
        "n_collision_pairs_total": total_pairs,
        "iterations": iters,
        "branches": meta["branches"],
        "branch_pts": branch_pts, "branch_drls": branch_drls,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res), flush=True)


if __name__ == "__main__":
    main()
