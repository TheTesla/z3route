"""Run the remaining feature cases in parallel (one STP per case, 4 workers)."""
import json
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, "/home/stefan/testing/z3route")
import polyroute as pr

STP = "/home/stefan/tools/stp-inst/bin/stp"
OUT = "/home/stefan/testing/z3route/results"
TIMEOUT = 900


def one(name):
    d = json.load(open("/tmp/inst/%s.json" % name))
    lay, prob = pr.problem_from_json(d)
    smt = "/tmp/feat_%s.smt2" % name
    t0 = time.perf_counter()
    prob.to_smt2(smt)
    build = time.perf_counter() - t0
    t0 = time.perf_counter()
    try:
        p = subprocess.run([STP, smt], capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return name, "timeout", TIMEOUT, build, prob.stats, None
    dt = time.perf_counter() - t0
    out = p.stdout + p.stderr
    first = out.strip().splitlines()[0] if out.strip() else "err"
    if not first.startswith("sat"):
        return name, first[:6], dt, build, prob.stats, None
    sol = pr.parse_model_text(out, set(prob.varnames()))
    rep = pr.verify(lay, d["seg"], sol, hole_seg=d.get("hole_seg"), W=prob.W)
    if not rep.ok:
        return name, "sat_bad", dt, build, prob.stats, rep.problems[:3]
    with open("%s/%s.model" % (OUT, name), "w") as fh:
        for k, v in sol.items():
            w = 3 if k.startswith("d") else prob.W
            fh.write("(define-fun %s () (_ BitVec %d) #b%s)\n"
                     % (k, w, format(v & ((1 << w) - 1), "0%db" % w)))
    json.dump(pr.layout_to_json(lay, d["seg"], hole_seg=d.get("hole_seg"), name=name),
              open("%s/%s.json" % (OUT, name), "w"))
    return name, "sat", dt, build, prob.stats, rep.metrics


if __name__ == "__main__":
    cases = sys.argv[1].split(",") if len(sys.argv) > 1 else \
        ["pour_cutout", "layers_via", "pin_swap", "cross_1layer"]
    with ProcessPoolExecutor(max_workers=len(cases)) as ex:
        for name, status, dt, build, stats, extra in ex.map(one, cases):
            print("%-13s %-8s %7.1fs build %.1fs %s %s"
                  % (name, status, dt, build, stats, extra or ""), flush=True)
