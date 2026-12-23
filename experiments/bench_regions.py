"""Isolation: old SAT model (isolation_paths.py, Bitwuzla) against region_route.cpp.

Random boards by number: size 6x5 to 12x11, 3-6 nets, pads not touching.
Every answer is verified or compared; contradictions stop the run.
"""
import argparse
import json
import multiprocessing as mp
import os
import random
import statistics as st

import isolation_paths as ip
import run_regions as rr


def case(k):
    rng = random.Random(k * 7919 + 5)
    W, H, T = rng.randint(6, 12), rng.randint(5, 11), rng.randint(3, 6)
    while True:
        c = rng.sample([(x, y) for x in range(W) for y in range(H)], 2 * T)
        if all(max(abs(a[0] - b[0]), abs(a[1] - b[1])) > 1 for i, a in enumerate(c) for b in c[:i]):
            return W, H, T, {t: c[2 * t:2 * t + 2] for t in range(T)}
        if rng.random() < .02:
            W, H = W + 1, H + 1


def run(job):
    k, clearance, timeout, old = job
    W, H, T, pads = case(k)
    d, lab = rr.solve(W, H, T, pads, clearance, timeout)
    out = {"board": k, "W": W, "H": H, "T": T, "clearance": clearance, "new": d["result"], "new_ms": d["t_ms"], "method": d["method"],
           "verify_ok": not ip.verify(W, H, T, pads, lab, clearance) if lab else None}
    if old:
        r, lab, dt, _ = ip.solve(W, H, T, pads, clearance, timeout)
        out.update(old=r, old_ms=round(1000 * dt, 3), old_verify_ok=not ip.verify(W, H, T, pads, lab, clearance) if lab else None)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("first", type=int)
    ap.add_argument("last", type=int)
    ap.add_argument("--timeout", type=float, default=20)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--no-old", action="store_true")
    ap.add_argument("--out")
    a = ap.parse_args()
    rr.binary()
    with mp.Pool(a.jobs, maxtasksperchild=20) as pool:
        res = list(pool.imap_unordered(run, [(k, c, a.timeout, not a.no_old) for k in range(a.first, a.last) for c in (False, True)]))
    if a.out:
        with open(a.out, "w") as f:
            json.dump({"jobs": a.jobs, "cpus": os.cpu_count(), "timeout_s": a.timeout, "runs": sorted(res, key=lambda r: (r["board"], r["clearance"]))}, f, indent=1)
    for c in (False, True):
        R = [r for r in res if r["clearance"] == c]
        assert all(r["verify_ok"] is not False for r in R)
        print("clearance" if c else "partition", {x: sum(r["new"] == x for r in R) for x in ("sat", "unsat", "unknown")}, f"new sum {sum(r['new_ms'] for r in R) / 1000:.2f} s, median {st.median(r['new_ms'] for r in R):.3f} ms, max {max(r['new_ms'] for r in R):.0f} ms")
        if not a.no_old:
            wrong = [r["board"] for r in R if "unknown" not in (r["old"], r["new"]) and r["old"] != r["new"]]
            f = sorted(r["old_ms"] / r["new_ms"] for r in R)
            print("  old", {x: sum(r["old"] == x for r in R) for x in ("sat", "unsat", "unknown")}, f"sum {sum(r['old_ms'] for r in R) / 1000:.1f} s; contradictions {wrong}; factor median {st.median(f):.0f}, 10 % {f[len(f) // 10]:.0f}, min {f[0]:.2f}; sum {sum(r['old_ms'] for r in R) / sum(r['new_ms'] for r in R):.0f}")
        for r in sorted(R, key=lambda r: -r["new_ms"])[:4]:
            print("  ", r)
