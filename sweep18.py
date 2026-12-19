"""18 nets, NO channels, edge sweep 10/14/16/18/20/22/24 in parallel.

Each edge count gets its own process; STP runs single-threaded so all cores
are used. SAT -> verify + artefacts; every result (sat/unsat/timeout) is
recorded to results/bus18_sweep.json.
"""
import json
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, "/home/stefan/testing/z3route")
import polyroute as pr

STP = "/home/stefan/tools/stp-inst/bin/stp"
TIMEOUT = 2400
SEGS = [10, 14, 16, 18, 20, 22, 24]


def run(seg):
    lay = pr.bus_layout(18, 8, 40)
    prob = pr.Problem(lay, seg)  # no channels
    path = "/tmp/sweep18_s%d.smt2" % seg
    t0 = time.perf_counter()
    prob.to_smt2(path)
    build = time.perf_counter() - t0
    import os
    size_mb = os.path.getsize(path) >> 20
    t0 = time.perf_counter()
    try:
        p = subprocess.run([STP, path], capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return seg, "timeout", TIMEOUT, build, size_mb, prob.stats, None
    dt = time.perf_counter() - t0
    out = p.stdout + p.stderr
    first = out.strip().splitlines()[0] if out.strip() else "err"
    if not first.startswith("sat"):
        return seg, first[:6], dt, build, size_mb, prob.stats, None
    sol = pr.parse_model_text(out, set(prob.varnames()))
    rep = pr.verify(lay, seg, sol, W=prob.W)
    if not rep.ok:
        return seg, "sat_bad", dt, build, size_mb, prob.stats, rep.problems[:3]
    with open("results/bus18_s%d_nochan.model" % seg, "w") as f:
        for k, v in sol.items():
            w = 3 if k.startswith("d") else prob.W
            f.write("(define-fun %s () (_ BitVec %d) #b%s)\n"
                    % (k, w, format(v & ((1 << w) - 1), "0%db" % w)))
    json.dump(pr.layout_to_json(lay, seg, name="bus18_s%d_nochan" % seg),
              open("results/bus18_s%d_nochan.json" % seg, "w"))
    return seg, "sat", dt, build, size_mb, prob.stats, rep.metrics


if __name__ == "__main__":
    results = {}
    with ProcessPoolExecutor(max_workers=len(SEGS)) as ex:
        for seg, status, dt, build, size_mb, stats, extra in ex.map(run, SEGS):
            results[seg] = {"status": status, "solve_s": dt, "build_s": build,
                            "size_mb": size_mb, "stats": stats, "extra": extra}
            print("seg=%-3d %-8s %8.1fs  build %5.1fs  %5d MB  %s %s"
                  % (seg, status, dt, build, size_mb, stats, extra or ""), flush=True)
    json.dump(results, open("results/bus18_sweep.json", "w"), indent=1)
    print("sweep complete -> results/bus18_sweep.json", flush=True)
