"""Solve cross_1layer directly (the par runner crashed on output parsing)."""
import json
import subprocess
import sys
import time

sys.path.insert(0, "/home/stefan/testing/z3route")
import polyroute as pr

STP = "/home/stefan/tools/stp-inst/bin/stp"
name = sys.argv[1] if len(sys.argv) > 1 else "cross_1layer"
d = json.load(open("/tmp/inst/%s.json" % name))
lay, prob = pr.problem_from_json(d)
smt = "/tmp/feat_%s.smt2" % name
prob.to_smt2(smt)
t0 = time.perf_counter()
p = subprocess.run([STP, smt], capture_output=True, text=True, timeout=880)
dt = time.perf_counter() - t0
out = p.stdout + p.stderr
first = out.strip().splitlines()[0] if out.strip() else "err"
print(name, first, "%.1fs" % dt, flush=True)
if first.startswith("sat"):
    sol = pr.parse_model_text(out, set(prob.varnames()))
    rep = pr.verify(lay, d["seg"], sol, hole_seg=d.get("hole_seg"), W=prob.W)
    print("verify:", rep.ok, rep.problems[:3], flush=True)
    if rep.ok:
        with open("results/%s.model" % name, "w") as fh:
            for k, v in sol.items():
                w = 3 if k.startswith("d") else prob.W
                fh.write("(define-fun %s () (_ BitVec %d) #b%s)\n"
                         % (k, w, format(v & ((1 << w) - 1), "0%db" % w)))
        json.dump(pr.layout_to_json(lay, d["seg"], hole_seg=d.get("hole_seg"), name=name),
                  open("results/%s.json" % name, "w"))
        print("saved", flush=True)
