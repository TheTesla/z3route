"""Benchmark: pad containment as contour-corner-on-pad-centre (Stefan's idea)
vs ray casting at the centre. Same 2-net bus, 12 edges, STP, serial.
"""
import os
import subprocess
import sys
import time

sys.path.insert(0, "/home/stefan/testing/z3route")
import polyroute as pr

STP = "/home/stefan/tools/stp-inst/bin/stp"


def run(tag, mode, seg=12, n=2):
    lay = pr.bus_layout(n, 8, 40)
    prob = pr.Problem(lay, seg, pad_ring_mode=mode)
    path = "/tmp/padmode_%s_s%d.smt2" % (mode, seg)
    prob.to_smt2(path)
    t0 = time.perf_counter()
    try:
        p = subprocess.run([STP, path], capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        os.unlink(path)
        return tag, "timeout", 300.0, prob.stats, None
    dt = time.perf_counter() - t0
    out = p.stdout + p.stderr
    first = out.strip().splitlines()[0] if out.strip() else "err"
    extra = None
    if first.startswith("sat"):
        sol = pr.parse_model_text(out, set(prob.varnames()))
        rep = pr.verify(lay, seg, sol, W=prob.W)
        extra = {"verify_ok": rep.ok, "problems": rep.problems[:3]}
    os.unlink(path)
    return tag, first[:6], dt, prob.stats, extra


if __name__ == "__main__":
    for mode in ("centre", "corner"):
        tag, status, dt, stats, extra = run(mode, mode)
        print("%-8s %-6s %7.1fs pad_checks=%d %s"
              % (tag, status, dt, stats["pad"], extra or ""), flush=True)
