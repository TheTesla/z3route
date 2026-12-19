"""2 nets, 18 AND 24 edges, centre-only pad checks, parallel (one core each).

The 18-edge run was killed twice by session cleanup (exit 143) after ~800 s;
both edge counts now run side by side, results land in /tmp/bus2_np.log.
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


def run(seg):
    lay = pr.bus_layout(2, 8, 40)
    prob = pr.Problem(lay, seg)
    path = "/tmp/bus2_s%d_centre.smt2" % seg
    t0 = time.perf_counter()
    prob.to_smt2(path)
    build = time.perf_counter() - t0
    t0 = time.perf_counter()
    try:
        p = subprocess.run([STP, path], capture_output=True, text=True, timeout=2400)
    except subprocess.TimeoutExpired:
        os.unlink(path)
        return seg, "timeout", 2400.0, build, os.path.getsize(path) >> 20, prob.stats, None
    dt = time.perf_counter() - t0
    out = p.stdout + p.stderr
    first = out.strip().splitlines()[0] if out.strip() else "err"
    extra = None
    if first.startswith("sat"):
        sol = pr.parse_model_text(out, set(prob.varnames()))
        rep = pr.verify(lay, seg, sol, W=prob.W)
        extra = {"verify_ok": rep.ok, "problems": rep.problems[:3],
                 "neck": rep.metrics["net0_neck"], "padcov": rep.metrics["net0_padcov"]}
        if rep.ok:
            json.dump(pr.layout_to_json(lay, seg, name="bus2_s%d_centre" % seg),
                      open("results/bus2_s%d_centre.json" % seg, "w"))
            with open("results/bus2_s%d_centre.model" % seg, "w") as f:
                for k, v in sol.items():
                    w = 3 if k.startswith("d") else prob.W
                    f.write("(define-fun %s () (_ BitVec %d) #b%s)"
                            % (k, w, format(v & ((1 << w) - 1), "0%db" % w)))
    os.unlink(path)
    return seg, first[:6], dt, build, prob.stats["self"] + prob.stats["inter"], prob.stats, extra


if __name__ == "__main__":
    with ProcessPoolExecutor(max_workers=2) as ex:
        for seg, status, dt, build, pairs, stats, extra in ex.map(run, [18, 24]):
            print("seg=%-3d %-8s %8.1fs build %.1fs pairs=%d pad_checks=%d %s"
                  % (seg, status, dt, build, pairs, stats["pad"], extra or ""), flush=True)
    print("done", flush=True)
