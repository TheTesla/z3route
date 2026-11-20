"""Solve + verify the showcase feature instances with STP."""
import json
import subprocess
import sys
import time

sys.path.insert(0, "/home/stefan/testing/z3route")
import polyroute as pr

STP = "/home/stefan/tools/stp-inst/bin/stp"
OUT = "/home/stefan/testing/z3route/results"
CASES = sys.argv[2].split(",") if len(sys.argv) > 2 else \
        ["branch", "pour", "pour_island", "pour_cutout", "layers_via", "pin_swap", "cross_1layer"]
TIMEOUT = int(sys.argv[1]) if len(sys.argv) > 1 else 900

for name in CASES:
    f = "/tmp/inst/%s.json" % name
    d = json.load(open(f))
    lay, prob = pr.problem_from_json(d)
    smt = "/tmp/feat_%s.smt2" % name
    t0 = time.perf_counter()
    prob.to_smt2(smt)
    build = time.perf_counter() - t0
    t0 = time.perf_counter()
    try:
        p = subprocess.run([STP, smt], capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        print("%-14s timeout %5.1fs (build %.1fs) stats=%s" % (name, TIMEOUT, build, prob.stats), flush=True)
        continue
    dt = time.perf_counter() - t0
    out = p.stdout + p.stderr
    first = out.strip().splitlines()[0] if out.strip() else ""
    if not first.startswith("sat"):
        print("%-14s %-6s %6.1fs (build %.1fs) stats=%s" % (name, first[:6], dt, build, prob.stats), flush=True)
        continue
    sol = pr.parse_model_text(out, set(prob.varnames()))
    rep = pr.verify(lay, d["seg"], sol, hole_seg=d.get("hole_seg"))
    print("%-14s sat %6.1fs build %.1fs verify=%s %s stats=%s"
          % (name, dt, build, rep.ok, rep.problems[:3], prob.stats), flush=True)
    if rep.ok:
        mf = "%s/%s.model" % (OUT, name)
        with open(mf, "w") as fh:
            for k, v in sol.items():
                w = 3 if k.startswith("d") else (2 if k.startswith("s") else 8)
                fh.write("(define-fun %s () (_ BitVec %d) #b%s)\n" % (k, w, format(v, "0%db" % w)))
        print("   model -> %s" % mf, flush=True)
