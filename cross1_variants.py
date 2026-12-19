"""cross1 row-swap: channel decomposition instead of brute force.

20/24/28 edges all timed out (1200 s each). The swap needs BOTH nets to detour
through the same middle region - a genuine contention, not just search depth.
Stefan's hierarchy idea taken to the layout: give each net a channel box
(net_boxes=3) can't work here because the boxes overlap in the middle (the
builder raises). So instead: relax the pitch - swap over a taller board
(ylim 24 instead of 16) gives the detour room, and try pitch-8 swap with the
two nets staggered (start/end swapped but vertically separated ranges).
Also test a 2-layer variant where the swap happens on different layers.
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
TIMEOUT = 900


def run(tag, lay, seg):
    try:
        prob = pr.Problem(lay, seg)
    except ValueError as e:
        return tag, seg, "invalid: %s" % e, 0.0, None
    path = "/tmp/x1v_%s_s%d.smt2" % (tag, seg)
    t0 = time.perf_counter()
    prob.to_smt2(path)
    build = time.perf_counter() - t0
    t0 = time.perf_counter()
    try:
        p = subprocess.run([STP, path], capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        os.unlink(path)
        return tag, seg, "timeout", TIMEOUT, None
    dt = time.perf_counter() - t0
    out = p.stdout + p.stderr
    first = out.strip().splitlines()[0] if out.strip() else "err"
    extra = None
    if first.startswith("sat"):
        sol = pr.parse_model_text(out, set(prob.varnames()))
        rep = pr.verify(lay, seg, sol, W=prob.W)
        extra = {"verify_ok": rep.ok, "problems": rep.problems[:3]}
        if rep.ok:
            json.dump(pr.layout_to_json(lay, seg, name="x1v_%s_s%d" % (tag, seg)),
                      open("results/x1v_%s_s%d.json" % (tag, seg), "w"))
            with open("results/x1v_%s_s%d.model" % (tag, seg), "w") as f:
                for k, v in sol.items():
                    w = 3 if k.startswith("d") else prob.W
                    f.write("(define-fun %s () (_ BitVec %d) #b%s)\n"
                            % (k, w, format(v & ((1 << w) - 1), "0%db" % w)))
    os.unlink(path)
    return tag, seg, first[:6], dt, extra


def job(args):
    tag, seg = args
    if tag == "tall":
        # same swap, but the board is taller: room above/below to bow
        lay = pr.Layout([pr.Net("A", [(1, 0, 1), (40, 8, 1)], layers=(0,)),
                         pr.Net("B", [(1, 8, 1), (40, 0, 1)], layers=(0,))],
                        xlim=(-3, 44), ylim=(-10, 20))
    elif tag == "split":
        # staggered swap: A ends at row 1 (not 0), B ends at row 0 but the
        # pads are horizontally offset so the crossing region is small
        lay = pr.Layout([pr.Net("A", [(1, 0, 1), (40, 10, 1)], layers=(0,)),
                         pr.Net("B", [(1, 8, 1), (40, 2, 1)], layers=(0,))],
                        xlim=(-3, 44), ylim=(-6, 18))
    else:  # "2layer"
        lay = pr.Layout([pr.Net("A", [(1, 0, 1), (40, 8, 1)], layers=(0,)),
                         pr.Net("B", [(1, 8, 1), (40, 0, 1)], layers=(1,))],
                        xlim=(-3, 44), ylim=(-6, 16))
    return run(tag, lay, seg)


if __name__ == "__main__":
    cells = [(t, s) for t in ("tall", "split", "2layer") for s in (12, 16)]
    with ProcessPoolExecutor(max_workers=6) as ex:
        for tag, seg, status, dt, extra in ex.map(job, cells):
            print("%-7s seg=%-3d %-10s %8.1fs %s" % (tag, seg, status, dt, extra or ""), flush=True)
    print("cross1 variants done", flush=True)
