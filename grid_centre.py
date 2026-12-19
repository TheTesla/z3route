"""Parallel grid: polygon routing, centre-only pad checks, several nets x edges.

Stefan: use the free cores; centre-only pad encoding is now the default.
Grid: 2/3/5 nets x 12/18/24/28 edges on the bus layout, one STP per cell,
15 min window each. SAT cells verify + store artefacts. Results append to
results/grid_centre.json.
"""
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, "/home/stefan/testing/z3route")
import polyroute as pr

STP = "/home/stefan/tools/stp-inst/bin/stp"
TIMEOUT = 900
GRID = [(n, seg) for n in (2, 3, 5) for seg in (12, 18, 24, 28)]


def run(cell):
    n, seg = cell
    lay = pr.bus_layout(n, 8, 40)
    prob = pr.Problem(lay, seg)          # pad_ring_mode defaults to "centre"
    path = "/tmp/grid_n%d_s%d.smt2" % (n, seg)
    t0 = time.perf_counter()
    prob.to_smt2(path)
    build = time.perf_counter() - t0
    size_mb = os.path.getsize(path) >> 20
    t0 = time.perf_counter()
    try:
        p = subprocess.run([STP, path], capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        os.unlink(path)
        return n, seg, "timeout", TIMEOUT, build, size_mb, prob.stats, None
    dt = time.perf_counter() - t0
    out = p.stdout + p.stderr
    first = out.strip().splitlines()[0] if out.strip() else "err"
    extra = None
    if first.startswith("sat"):
        sol = pr.parse_model_text(out, set(prob.varnames()))
        rep = pr.verify(lay, seg, sol, W=prob.W)
        extra = {"verify_ok": rep.ok, "problems": rep.problems[:3],
                 "padcov": min(v for k, v in rep.metrics.items() if k.endswith("padcov"))}
        if rep.ok:
            json.dump(pr.layout_to_json(lay, seg, name="bus%d_s%d_centre" % (n, seg)),
                      open("results/bus%d_s%d_centre.json" % (n, seg), "w"))
            with open("results/bus%d_s%d_centre.model" % (n, seg), "w") as f:
                for k, v in sol.items():
                    w = 3 if k.startswith("d") else prob.W
                    f.write("(define-fun %s () (_ BitVec %d) #b%s)\n"
                            % (k, w, format(v & ((1 << w) - 1), "0%db" % w)))
    os.unlink(path)
    return n, seg, first[:6], dt, build, size_mb, prob.stats, extra


if __name__ == "__main__":
    results = {}
    with ProcessPoolExecutor(max_workers=8) as ex:
        for n, seg, status, dt, build, size_mb, stats, extra in ex.map(run, GRID):
            results["n%d_s%d" % (n, seg)] = {"status": status, "solve_s": dt,
                                             "build_s": build, "size_mb": size_mb,
                                             "pairs": stats["self"] + stats["inter"],
                                             "pad_checks": stats["pad"], "extra": extra}
            print("n=%-2d seg=%-3d %-8s %8.1fs build %5.1fs %4d MB pairs=%-6d pads=%d %s"
                  % (n, seg, status, dt, build, size_mb,
                     stats["self"] + stats["inter"], stats["pad"], extra or ""), flush=True)
    json.dump(results, open("results/grid_centre.json", "w"), indent=1)
    print("grid complete -> results/grid_centre.json", flush=True)
