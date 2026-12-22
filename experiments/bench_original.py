"""Reference times: original model and z3 tactic pipeline of routehvd.ipynb.

Collision predicate with the parity fix of AGENTS.md 5.1, otherwise unchanged.
Several boards run side by side (--jobs), each in its own process.
"""
import argparse
import json
import multiprocessing as mp
import os
import time

from exact_boards import RANDOM, STANDARD, board


def run(job):
    name, timeout = job
    import z3
    from centerline_lib import build_problem
    from run_custom_cnf import verify
    b = board(name)
    t0 = time.perf_counter()
    traces, cons = build_problem(b, "orig")
    s = z3.Then("simplify", "propagate-values", "solve-eqs", "bit-blast", "aig", "sat").solver()
    s.set("timeout", 1000 * timeout)
    s.add(*cons)
    r = str(s.check())
    out = {"board": name, "result": r, "t_s": round(time.perf_counter() - t0, 3), "verify_ok": None}
    if r == "sat":
        m = s.model()
        val = lambda v, signed=True: (m.eval(v, model_completion=True).as_signed_long() if signed else m.eval(v, model_completion=True).as_long())
        polys = [[(val(p[0]), val(p[1])) for p in t] for t in traces]
        drls = [([val(p[2], False) for p in t], [val(p[3]) for p in t[:-1]]) for t in traces]
        out["problems"] = [str(p) for p in verify(b, polys, drls)][:3]
        out["verify_ok"] = not out["problems"]
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("boards", nargs="*", default=STANDARD + RANDOM)
    ap.add_argument("--jobs", type=int, default=5)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    res = []
    with mp.get_context("spawn").Pool(a.jobs, maxtasksperchild=1) as pool:
        for r in pool.imap_unordered(run, [(b, a.timeout) for b in a.boards]):
            res.append(r)
            print(json.dumps(r), flush=True)
            with open(a.out, "w") as f:
                json.dump({"jobs": a.jobs, "cpus": os.cpu_count(), "timeout_s": a.timeout, "runs": res}, f, indent=1)
