"""Retry: 2 nets, 24 edges, centre-only (seg 18 already solved: SAT 449.8s).

The previous run died with the harness still alive after seg 18 finished;
seg 24 gets a solo run this time.
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, "/home/stefan/testing/z3route")
import polyroute as pr

STP = "/home/stefan/tools/stp-inst/bin/stp"
seg = 24
lay = pr.bus_layout(2, 8, 40)
prob = pr.Problem(lay, seg)
path = "/tmp/bus2_s24_centre.smt2"
t0 = time.perf_counter()
prob.to_smt2(path)
build = time.perf_counter() - t0
print("build %.1fs pairs=%d pad_checks=%d" % (build, prob.stats["self"] + prob.stats["inter"], prob.stats["pad"]), flush=True)
t0 = time.perf_counter()
try:
    p = subprocess.run([STP, path], capture_output=True, text=True, timeout=2400)
except subprocess.TimeoutExpired:
    print("RESULT: timeout 2400s", flush=True)
    sys.exit(0)
dt = time.perf_counter() - t0
out = p.stdout + p.stderr
first = out.strip().splitlines()[0] if out.strip() else "err"
print("RESULT: %s %.1fs" % (first, dt), flush=True)
if first.startswith("sat"):
    sol = pr.parse_model_text(out, set(prob.varnames()))
    rep = pr.verify(lay, seg, sol, W=prob.W)
    print("verify:", rep.ok, rep.problems[:3], flush=True)
    print("neck=%.1f padcov=%.1f" % (rep.metrics["net0_neck"], rep.metrics["net0_padcov"]), flush=True)
    if rep.ok:
        json.dump(pr.layout_to_json(lay, seg, name="bus2_s24_centre"),
                  open("results/bus2_s24_centre.json", "w"))
        with open("results/bus2_s24_centre.model", "w") as f:
            for k, v in sol.items():
                w = 3 if k.startswith("d") else prob.W
                f.write("(define-fun %s () (_ BitVec %d) #b%s)"
                        % (k, w, format(v & ((1 << w) - 1), "0%db" % w)))
        print("artefacts saved", flush=True)
os.unlink(path)
