"""Copper polygons: net-wise STP search (run_poly_netwise.py) against wide tracks.

Random layouts by number: 2-5 nets with two pads each on a 30-50 wide board.
The old search looks for contours of any shape with exactly 12 edges, the new
one for contours of constant width with at most 12 edges (complete for these).
"""
import argparse
import json
import multiprocessing as mp
import os
import queue
import random
import statistics as st
import subprocess
import time

import run_poly_netwise as old
import run_wide as rw
from run_wide import pr

EDGES = 12


def layout(k):
    rng = random.Random(k * 104729 + 3)
    T, w, h = rng.randint(2, 5), rng.randint(30, 50), rng.randint(30, 50)
    while True:
        p = [(rng.randint(3, w - 3), rng.randint(3, h - 3)) for _ in range(2 * T)]
        if all(max(abs(a[0] - b[0]), abs(a[1] - b[1])) > 6 for i, a in enumerate(p) for b in p[:i]):
            return pr.Layout([pr.Net(f"N{i}", [(*p[2 * i], 0), (*p[2 * i + 1], 0)], layers=(0,)) for i in range(T)], xlim=(0, w), ylim=(0, h))


def run(job):
    k, timeout = job
    lay = layout(k)
    r = rw.polygons(lay, EDGES, timeout=timeout)
    out = {"layout": k, "nets": len(lay.nets), "new": r["result"], "new_ms": 1000 * r["t_s"], "verify_ok": r.get("verify_ok")}
    q, t0 = mp.Queue(), time.perf_counter()
    p = mp.Process(target=old.search, args=(lay, EDGES, 3, 15.0, k, time.time() + timeout, q))
    p.start()
    hit = None
    while p.is_alive() or not q.empty():
        try:
            hit = q.get(timeout=0.02)
            break
        except queue.Empty:
            pass
    out["old_ms"] = 1000 * (time.perf_counter() - t0)
    if p.is_alive():
        subprocess.run(["pkill", "-P", str(p.pid)])
        p.terminate()
    out["old"] = "sat" if hit else "unknown"
    out["old_verify_ok"] = pr.verify(lay, EDGES, hit["sol"], W=pr.Problem(lay, EDGES).W).ok if hit else None
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("first", type=int)
    ap.add_argument("last", type=int)
    ap.add_argument("--timeout", type=float, default=30)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--out")
    a = ap.parse_args()
    rw.binary()
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(a.jobs) as pool:
        R = list(pool.map(run, [(k, a.timeout) for k in range(a.first, a.last)]))
    if a.out:
        with open(a.out, "w") as f:
            json.dump({"jobs": a.jobs, "cpus": os.cpu_count(), "timeout_s": a.timeout, "edges": EDGES, "runs": R}, f, indent=1)
    print({(x, y): sum(r["old"] == x and r["new"] == y for r in R) for x in ("sat", "unknown") for y in ("sat", "unsat", "unknown")}, "= (old, new)")
    print("verified", all(r["verify_ok"] is not False and r["old_verify_ok"] is not False for r in R))
    B = [r for r in R if r["old"] == r["new"] == "sat"]
    print(f"both solved: {len(B)}, median old {st.median(r['old_ms'] for r in B):.0f} ms, new {st.median(r['new_ms'] for r in B):.3f} ms, median factor {st.median(r['old_ms'] / r['new_ms'] for r in B):.0f}, min {min(r['old_ms'] / r['new_ms'] for r in B):.0f}")
    print("new: sum %.3f s, max %.1f ms" % (sum(r["new_ms"] for r in R) / 1000, max(r["new_ms"] for r in R)))
