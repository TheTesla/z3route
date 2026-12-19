"""General exact centerline solve via z3 bit-blast + external SAT solver.

No channels, no sequential heuristic: same feasible set as the original
(all cross-net SA9/orig collision constraints kept).
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

import z3

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import centerline_lib as cl
from run_board import make_board


SOLVERS = {
    "kissat": "/home/stefan/tools/kissat/kissat",
    "cadical": "/home/stefan/testing/cadical/build/cadical",
    "gimsatul": "/home/stefan/tools/gimsatul/gimsatul",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="bus")
    ap.add_argument("--T", type=int, default=6)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--collision", default="sa9", choices=["orig", "sa9"])
    ap.add_argument("--solver", default="kissat", choices=sorted(SOLVERS))
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    board = make_board(args.family, args.T, args.n)
    t_build = time.perf_counter()
    traces, cons = cl.build_problem(board, collision_mode=args.collision,
                                    use_channels=False)
    formula = z3.And(*cons)
    t_build = time.perf_counter() - t_build

    t_exp = time.perf_counter()
    chain = ["simplify", "propagate-values", "solve-eqs", "bit-blast",
             "tseitin-cnf"]
    t2 = z3.Then(*chain)
    g = t2(formula)[0]
    s = z3.Solver()
    for c in g:
        s.add(c)
    dimacs = s.dimacs()
    cnf_path = os.path.join("/home/stefan/.hermes/cache/scratch",
                            f"hermes-cnf-{os.getpid()}.cnf")
    with open(cnf_path, "w") as f:
        f.write(dimacs)
    t_exp = time.perf_counter() - t_exp

    nvars = nclauses = 0
    for line in dimacs.splitlines():
        if line.startswith("p cnf"):
            parts = line.split()
            nvars, nclauses = int(parts[2]), int(parts[3])
            break

    t0 = time.perf_counter()
    status = "unknown"
    out = ""
    try:
        p = subprocess.run([SOLVERS[args.solver], cnf_path], capture_output=True,
                           text=True, timeout=args.timeout)
        out = p.stdout
        if "SATISFIABLE" in out and "UNSATISFIABLE" not in out:
            status = "sat"
        elif "UNSATISFIABLE" in out:
            status = "unsat"
        else:
            status = "unknown"
    except subprocess.TimeoutExpired:
        status = "unknown"
    t_solve = time.perf_counter() - t0

    t_rec = None
    verify_ok = None
    problems = []
    if status == "sat":
        t_rec0 = time.perf_counter()
        vals = {}
        for ln in out.splitlines():
            if ln.startswith("v"):
                for tok in ln[1:].split():
                    lit = int(tok)
                    if lit:
                        vals[abs(lit)] = lit > 0
        mapping = {}
        for m2 in re.finditer(r"^c (\d+) (\S+)$", dimacs, re.M):
            mapping[int(m2.group(1))] = m2.group(2)
        s2 = z3.Solver()
        s2.add(*cons)
        for idx, name in mapping.items():
            s2.add(z3.Bool(name) == vals.get(idx, False))
        r = s2.check()
        if r != z3.sat:
            status = f"recovery_{r}"
        else:
            m = s2.model()
            polys, drls = [], []
            for tr in traces:
                pts, drs, ls = [], [], []
                for seg in tr:
                    pts.append((cl._signed8(m.eval(seg[0], model_completion=True).as_long()),
                                cl._signed8(m.eval(seg[1], model_completion=True).as_long())))
                    drs.append(m.eval(seg[2], model_completion=True).as_long() & 7)
                    ls.append(cl._signed8(m.eval(seg[3], model_completion=True).as_long()))
                polys.append(pts)
                drls.append((drs, ls))
            problems = cl.verify_points(board, polys, drls, check_channels=False)
            verify_ok = (len(problems) == 0)
        t_rec = time.perf_counter() - t_rec0

    try:
        os.unlink(cnf_path)
    except OSError:
        pass

    res = {
        "board": board.name, "family": args.family, "T": args.T, "n": args.n,
        "mode": f"external_{args.solver}_{args.collision}",
        "t_build_s": round(t_build, 3), "t_export_s": round(t_exp, 3),
        "t_solve_s": round(t_solve, 3),
        "t_recover_s": None if t_rec is None else round(t_rec, 3),
        "cnf_vars": nvars, "cnf_clauses": nclauses,
        "result": status, "verify_ok": verify_ok,
        "verify_problems": problems[:5],
        "n_collision_pairs": (board.T * (board.T - 1) // 2) * (board.n - 1) ** 2,
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res), flush=True)


if __name__ == "__main__":
    main()
