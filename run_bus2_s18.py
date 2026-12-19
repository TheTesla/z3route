"""2 nets, 18 edges, centre-only pad checks, STP, serial measurement.

Runs while the 18-net sweep occupies one core; that cross-contamination is
accepted per the standing parallel-benchmark caveat (numbers are a lower
bound on speed). Verifies + stores artefacts on SAT.
"""
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, "/home/stefan/testing/z3route")
import polyroute as pr

STP = "/home/stefan/tools/stp-inst/bin/stp"
lay = pr.bus_layout(2, 8, 40)
prob = pr.Problem(lay, 18)
path = "/tmp/bus2_s18_centre.smt2"
t0 = time.perf_counter()
prob.to_smt2(path)
build = time.perf_counter() - t0
print("build %.1fs  %d MB  pad_checks=%d stats=%s"
      % (build, os.path.getsize(path) >> 20, prob.stats["pad"], prob.stats), flush=True)
t0 = time.perf_counter()
try:
    p = subprocess.run([STP, path], capture_output=True, text=True, timeout=1500)
except subprocess.TimeoutExpired:
    print("RESULT: timeout 1500s", flush=True)
    sys.exit(0)
dt = time.perf_counter() - t0
out = p.stdout + p.stderr
print("RESULT: %s %.1fs" % (out.strip().splitlines()[0], dt), flush=True)
if out.strip().startswith("sat"):
    sol = pr.parse_model_text(out, set(prob.varnames()))
    rep = pr.verify(lay, 18, sol, W=prob.W)
    print("verify:", rep.ok, rep.problems[:3], flush=True)
    print("neck=%.1f padcov=%.1f area=%.1f"
          % (rep.metrics["net0_neck"], rep.metrics["net0_padcov"], rep.metrics["net0_area"]), flush=True)
    if rep.ok:
        json.dump(pr.layout_to_json(lay, 18, name="bus2_s18_centre"),
                  open("results/bus2_s18_centre.json", "w"))
        with open("results/bus2_s18_centre.model", "w") as f:
            for k, v in sol.items():
                w = 3 if k.startswith("d") else prob.W
                f.write("(define-fun %s () (_ BitVec %d) #b%s)"
                        % (k, w, format(v & ((1 << w) - 1), "0%db" % w)))
        print("artefacts saved -> results/bus2_s18_centre.*", flush=True)
os.unlink(path)
