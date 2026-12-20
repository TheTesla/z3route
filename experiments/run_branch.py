"""Solve and verify the branched-trace SMT2 model with Bitwuzla."""
import argparse
import json
import os
import sys
import threading
import time

import bitwuzla

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import branch_model as bm
from run_custom_cnf import inter, signed

DIRS = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]


def verify(meta, branch_pts, branch_drls):
    """Exact geometric verifier for branched traces.

    Same-net touching is allowed by default; with meta["same_net_disjoint"]
    branches of one net may only meet at the shared junction, and their
    first segments must not overlap in the same direction.
    """
    problems = []
    brs = meta["branches"]
    n_seg = meta["n_seg"]
    n_points = meta["n_points"]
    xmin, xmax = meta["board"]["xlim"]
    ymin, ymax = meta["board"]["ylim"]

    # junction equality per net (all branch starts equal)
    for net, _ in meta["nets"]:
        idxs = [bi for bi, br in enumerate(brs) if br["net"] == net]
        if not idxs:
            continue
        j0 = branch_pts[idxs[0]][0]
        for b in idxs[1:]:
            if branch_pts[b][0] != j0:
                problems.append(f"net {net}: branch{b} junction {branch_pts[b][0]} != {j0}")

    # endpoints, board, segment geometry, bend law
    for bi, br in enumerate(brs):
        pts = branch_pts[bi]
        drs, ls = branch_drls[bi]
        if len(pts) != n_points:
            problems.append(f"branch{bi}: {len(pts)} points != {n_points}")
            continue
        if pts[-1] != tuple(br["pad"]):
            problems.append(f"branch{bi}: end {pts[-1]} != pad {br['pad']}")
        for p in pts:
            if not (xmin <= p[0] <= xmax and ymin <= p[1] <= ymax):
                problems.append(f"branch{bi}: point {p} out of board")
        for k in range(n_seg):
            labs = abs(ls[k])
            dx, dy = DIRS[drs[k] & 7]
            exp = (pts[k][0] + dx * labs, pts[k][1] + dy * labs)
            if exp != pts[k + 1]:
                problems.append(f"branch{bi} seg{k} geometry {exp} != {pts[k+1]}")
        for k in range(n_seg - 1):
            l = ls[k]
            exp_dr = (drs[k] + (1 if l > 0 else (-1 if l < 0 else 0))) & 7
            if drs[k + 1] != exp_dr:
                problems.append(f"branch{bi} bend{k}: dr{drs[k+1]} != {exp_dr}")

    # cross-net collisions only; same-net branches may touch
    cross = 0
    for a in range(len(brs)):
        for b in range(a + 1, len(brs)):
            if brs[a]["net"] == brs[b]["net"]:
                continue
            A, B = branch_pts[a], branch_pts[b]
            for sa in range(n_seg):
                for sb in range(n_seg):
                    if inter(A[sa], A[sa + 1], B[sb], B[sb + 1]):
                        cross += 1
    if meta.get("same_net_disjoint"):
        same = 0
        for a in range(len(brs)):
            for b in range(a + 1, len(brs)):
                if brs[a]["net"] != brs[b]["net"]:
                    continue
                A, B = branch_pts[a], branch_pts[b]
                for sa in range(n_seg):
                    for sb in range(n_seg):
                        if not inter(A[sa], A[sa + 1], B[sb], B[sb + 1]):
                            continue
                        allowed = False
                        if sa == 0 and sb == 0 and A[0] == B[0]:
                            v1 = (A[1][0] - A[0][0], A[1][1] - A[0][1])
                            v2 = (B[1][0] - B[0][0], B[1][1] - B[0][1])
                            cross_v = v1[0] * v2[1] - v1[1] * v2[0]
                            dot = v1[0] * v2[0] + v1[1] * v2[1]
                            if cross_v != 0 or dot <= 0:
                                allowed = True
                        if not allowed:
                            same += 1
        if same:
            problems.append(f"same_net_collisions={same}")
    if cross:
        problems.append(f"cross_net_collisions={cross}")
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--layout", choices=sorted(bm.LAYOUTS), default="demo")
    ap.add_argument("--segments", type=int, default=None)
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--smt2-dir", default="/home/stefan/.hermes/cache/scratch")
    ap.add_argument("--same-net-disjoint", action="store_true")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    nets, board = bm.LAYOUTS[args.layout]
    n_seg = args.segments if args.segments is not None else bm.N_SEG
    smt2_path = os.path.join(args.smt2_dir, f"branch_{args.layout}_{os.getpid()}.smt2")
    meta = bm.write_smt2(smt2_path, n_seg=n_seg, nets=nets, board=board,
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
    timer = threading.Timer(float(args.timeout),
                            lambda: terminated.__setitem__("flag", True))
    timer.start()
    t0 = time.perf_counter()
    r = bw.check_sat()
    t_solve = time.perf_counter() - t0
    timer.cancel()
    status = {bitwuzla.Result.SAT: "sat", bitwuzla.Result.UNSAT: "unsat",
              bitwuzla.Result.UNKNOWN: "timeout/unknown"}[r]

    verify_ok = None
    problems = []
    branch_pts_out = None
    branch_drls_out = None
    t_rec = None
    if status == "sat":
        t0 = time.perf_counter()
        decls = {str(df.symbol()): df for df in parser.get_declared_funs()}

        def value(name):
            return int(str(bw.get_value(decls[name]).value()), 2)

        branch_pts, branch_drls = [], []
        for bi in range(meta["n_branches"]):
            pts, drs, ls = [], [], []
            for j in range(meta["n_points"]):
                pts.append((signed(value(f"x_b{bi:02d}_{j:02d}"), 8),
                            signed(value(f"y_b{bi:02d}_{j:02d}"), 8)))
                drs.append(value(f"dr_b{bi:02d}_{j:02d}") & 7)
                ls.append(signed(value(f"l_b{bi:02d}_{j:02d}"), 8))
            branch_pts.append(pts)
            branch_drls.append((drs, ls))
        problems = verify(meta, branch_pts, branch_drls)
        verify_ok = not problems
        branch_pts_out = [[list(p) for p in pts] for pts in branch_pts]
        branch_drls_out = [[list(drs), list(ls)] for drs, ls in branch_drls]
        t_rec = time.perf_counter() - t0

    res = {
        "mode": "branch_bitwuzla",
        "result": status, "verify_ok": verify_ok,
        "verify_problems": problems[:8],
        "size_mb": meta["size_mb"],
        "t_build_s": meta["t_build_s"], "t_write_s": meta["t_write_s"],
        "t_parse_s": round(t_parse, 3), "t_solve_s": round(t_solve, 3),
        "t_recover_s": None if t_rec is None else round(t_rec, 3),
        "t_total_s": round(meta["t_build_s"] + meta["t_write_s"] + t_parse +
                           t_solve + (t_rec or 0.0), 3),
        "n_constraints": meta["n_constraints"],
        "n_collision_constraints": meta["n_collision_constraints"],
        "same_net_disjoint": meta.get("same_net_disjoint", False),
        "n_same_net_constraints": meta.get("n_same_net_constraints", 0),
        "n_branches": meta["n_branches"], "n_nets": meta["n_nets"],
        "n_seg": meta["n_seg"],
        "layout": args.layout,
        "board": meta["board"], "nets": meta["nets"],
        "branches": meta["branches"],
        "branch_pts": branch_pts_out,
        "branch_drls": branch_drls_out,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res), flush=True)


if __name__ == "__main__":
    main()
