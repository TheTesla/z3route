"""Sequential 18-net no-channel sweep at 16 bit (v2)."""
import json, os, subprocess, sys, time
sys.path.insert(0, "/home/stefan/testing/z3route")
import polyroute as pr

STP = "/home/stefan/tools/stp-inst/bin/stp"
TIMEOUT = 2400
ORDER = [10, 12, 14, 16, 18, 20, 22, 24]
results = {}
for seg in ORDER:
    lay = pr.bus_layout(18, 8, 40)
    prob = pr.Problem(lay, seg)
    path = "/tmp/sweep18_s%d.smt2" % seg
    if os.path.exists(path):
        os.unlink(path)
    t0 = time.perf_counter()
    prob.to_smt2(path)
    build = time.perf_counter() - t0
    size_mb = os.path.getsize(path) >> 20
    t0 = time.perf_counter()
    try:
        p = subprocess.run([STP, path], capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        print("seg=%-3d timeout  %d.0s  build %5.1fs  %5d MB" % (seg, TIMEOUT, build, size_mb), flush=True)
        results[seg] = {"status": "timeout", "solve_s": TIMEOUT, "build_s": build, "size_mb": size_mb}
        if os.path.exists(path):
            os.unlink(path)
        continue
    dt = time.perf_counter() - t0
    out = p.stdout + p.stderr
    first = out.strip().splitlines()[0] if out.strip() else "err"
    print("seg=%-3d %-8s %8.1fs  build %5.1fs  %5d MB" % (seg, first[:6], dt, build, size_mb), flush=True)
    results[seg] = {"status": first[:6], "solve_s": dt, "build_s": build, "size_mb": size_mb}
    if first.startswith("sat"):
        sol = pr.parse_model_text(out, set(prob.varnames()))
        rep = pr.verify(lay, seg, sol, W=prob.W)
        print("   verify:", rep.ok, rep.problems[:3], flush=True)
        results[seg]["verify_ok"] = rep.ok
        if rep.ok:
            json.dump(pr.layout_to_json(lay, seg, name="bus18_s%d_nochan" % seg),
                      open("results/bus18_s%d_nochan.json" % seg, "w"))
            with open("results/bus18_s%d_nochan.model" % seg, "w") as f:
                for k, v in sol.items():
                    w = 3 if k.startswith("d") else prob.W
                    f.write("(define-fun %s () (_ BitVec %d) #b%s)"
                            % (k, w, format(v & ((1 << w) - 1), "0%db" % w)))
    if os.path.exists(path):
        os.unlink(path)
json.dump(results, open("results/bus18_sweep2.json", "w"), indent=1)
print("rerun complete", flush=True)
