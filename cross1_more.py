"""cross1 (row swap) at more edges: 20/24/28, parallel, centre-only.

At 12/16 edges cross1 timed out: the swap forces concave structure in both
nets at pitch 8. More edges buy the freedom to detour - Stefan suggests 28.
"""
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, "/home/stefan/testing/z3route")
import polyroute as pr
from cross_centre import inst_cross1

STP = "/home/stefan/tools/stp-inst/bin/stp"
TIMEOUT = 1200


def run(seg):
    lay = inst_cross1()
    prob = pr.Problem(lay, seg)
    path = "/tmp/cross1_s%d.smt2" % seg
    t0 = time.perf_counter()
    prob.to_smt2(path)
    build = time.perf_counter() - t0
    t0 = time.perf_counter()
    try:
        p = subprocess.run([STP, path], capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        os.unlink(path)
        return seg, "timeout", TIMEOUT, build, None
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
            json.dump(pr.layout_to_json(lay, seg, name="cross1_s%d" % seg),
                      open("results/cross1_s%d.json" % seg, "w"))
            with open("results/cross1_s%d.model" % seg, "w") as f:
                for k, v in sol.items():
                    w = 3 if k.startswith("d") else prob.W
                    f.write("(define-fun %s () (_ BitVec %d) #b%s)\n"
                            % (k, w, format(v & ((1 << w) - 1), "0%db" % w)))
    os.unlink(path)
    return seg, first[:6], dt, build, extra


if __name__ == "__main__":
    with ProcessPoolExecutor(max_workers=3) as ex:
        for seg, status, dt, build, extra in ex.map(run, [20, 24, 28]):
            print("cross1 seg=%-3d %-8s %8.1fs build %.1fs %s"
                  % (seg, status, dt, build, extra or ""), flush=True)
    print("cross1 sweep done", flush=True)
