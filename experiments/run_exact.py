"""Run the exact C++ solver (exact_route.cpp) on benchmark boards.

  python experiments/run_exact.py shuffle5_n8 rand6 tight0
  python experiments/run_exact.py --compare results/runs/exact1000_reference.json --out ...

Solutions are padded to n points and pass the same verifier as all other
centerline runs.  "unsat" is a proof for the full formula, not a timeout.
"""
import argparse
import json
import math
import os
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from exact_boards import RANDOM, STANDARD, board
from run_custom_cnf import verify
from run_deepening import pad, recover_drl


def binary(name="exact_route.cpp"):
    """Compile when the source is newer than the cached program."""
    src = os.path.join(HERE, name)
    d = os.path.join(os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")), "z3route")
    exe = os.path.join(d, name[:-4])
    if not os.path.exists(exe) or os.path.getmtime(exe) < os.path.getmtime(src):
        os.makedirs(d, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=d) as t:
            subprocess.run(["g++", "-O3", "-march=native", "-std=c++20", "-static", "-pthread", "-o", t + "/x", src], check=True)
            os.replace(t + "/x", exe)
    return exe


def solve(b, limit=60, seed=1):
    text = f"{b.T} {b.n} {b.xlim[1]} {b.ylim[1]}\n" + "".join("%d %d %d %d\n" % (*s, *e) for s, e in zip(b.starts, b.ends))
    if b.xlim[0] or b.ylim[0]:
        raise ValueError("board must start at (0, 0)")
    r = json.loads(subprocess.run([binary(), str(limit), str(seed)], input=text, capture_output=True, text=True, check=True).stdout)
    r["verify_ok"] = None
    if r["result"] == "sat":
        r["polylines"] = [pad(p, b.n) for p in r.pop("paths")]
        ok = all(len(p) == b.n for p in r["polylines"])
        r["verify_ok"] = ok and not verify(b, r["polylines"], [recover_drl(p) for p in r["polylines"]])
    return r


def solve_hybrid(b, limit=60, seed=1, head_start=0.1):
    """Own solver; if undecided after head_start seconds, also the reduced CNF
    (run_prep.py) with CaDiCaL.  The first answer wins."""
    import run_prep
    t0 = time.perf_counter()
    r = solve(b, head_start, seed)
    if r["result"] == "unknown":
        pool = ThreadPoolExecutor(2)
        jobs = {pool.submit(run_prep.run, b, "cadical", math.ceil(limit)): "cnf", pool.submit(solve, b, limit, seed): "own"}
        for f in as_completed(jobs):
            r = {**f.result(), "by": jobs[f]}
            if r["result"] != "unknown":
                break
        pool.shutdown(wait=False)                    # the slower one ends at its own limit
    r["t_s"] = round(time.perf_counter() - t0, 6) if "by" in r else r["t_s"]
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("boards", nargs="*")
    ap.add_argument("--compare", nargs="*", default=[], help="results of bench_original.py; default boards are theirs")
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--timeout", type=float, default=60)
    ap.add_argument("--hybrid", action="store_true", help="also try the reduced CNF when the solver is not done quickly")
    ap.add_argument("--out")
    a = ap.parse_args()
    ref = {r["board"]: r for f in a.compare for r in json.load(open(f))["runs"]}
    rows = []
    for name in a.boards or list(ref) or STANDARD + RANDOM:
        rs = [(solve_hybrid if a.hybrid else solve)(board(name), a.timeout, s) for s in range(1, a.seeds + 1)]
        ts = [1000 * r["t_s"] for r in rs]
        row = {"board": name, "results": sorted({r["result"] for r in rs}), "verify_ok": all(r["verify_ok"] is not False for r in rs),
               "median_ms": round(statistics.median(ts), 3), "max_ms": round(max(ts), 3)}
        if name in ref:
            o = ref[name]
            row.update(original_s=o["t_s"], original_result=o["result"], original_verify_ok=o["verify_ok"],
                       factor_median=round(1000 * o["t_s"] / row["median_ms"]), factor_worst=round(1000 * o["t_s"] / row["max_ms"]))
        rows.append(row)
        print(json.dumps(row), flush=True)
    if a.out:
        with open(a.out, "w") as f:
            json.dump({"seeds": a.seeds, "runs": rows}, f, indent=1)


if __name__ == "__main__":
    main()
