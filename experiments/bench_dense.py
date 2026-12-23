"""Hard boards (dense<seed>, 5-7 segments): own solver, reduced CNF, both.

  python experiments/bench_dense.py own|cnf|kissat|hybrid FROM TO LIMIT [--jobs N] [--out FILE]
"""
import argparse
import collections
import json
from concurrent.futures import ThreadPoolExecutor

import run_prep
from exact_boards import board
from run_exact import solve, solve_hybrid

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["own", "cnf", "kissat", "hybrid"])
    ap.add_argument("first", type=int)
    ap.add_argument("last", type=int)
    ap.add_argument("limit", type=float)
    ap.add_argument("--family", default="dense")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--out")
    a = ap.parse_args()

    def one(i):
        b = board(f"{a.family}{i}")
        if a.mode in ("cnf", "kissat"):
            r = run_prep.run(b, "cadical" if a.mode == "cnf" else "kissat", max(1, int(a.limit)))
            r["t_s"] = r["prep_s"] + r["solve_s"]
        else:
            r = (solve if a.mode == "own" else solve_hybrid)(b, a.limit)
        return {"board": b.name, "T": b.T, "n": b.n, "result": r["result"], "verify_ok": r["verify_ok"], "t_s": round(r["t_s"], 6)}
    with ThreadPoolExecutor(a.jobs) as ex:
        R = list(ex.map(one, range(a.first, a.last)))
    t = sorted(r["t_s"] for r in R)
    print(a.mode, dict(collections.Counter(r["result"] for r in R)), "wrong", [r["board"] for r in R if r["verify_ok"] is False],
          f"sum {sum(t):.2f} s, median {1000 * t[len(t) // 2]:.2f} ms, p90 {1000 * t[int(.9 * len(t))]:.1f} ms, max {t[-1]:.2f} s")
    if a.out:
        with open(a.out, "w") as f:
            json.dump({"mode": a.mode, "limit_s": a.limit, "jobs": a.jobs, "runs": R}, f, indent=1)
