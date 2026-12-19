"""Crossing-detour instances: centre-only pad encoding, parallel.

Two showcase layouts where paths MUST detour around each other (SAT is only
interesting if the detour appears in the copper):
  cross_1  - nets A/B swap rows on the right side: A starts at row 0 ends at
             row 1, B starts at row 1 ends at row 0. On one layer this forces
             a jog around the other net's copper.
  cross_2  - A ends beyond B (overtake): both run left->right, A must rise
             over B's band and come back down.
Each instance at 12/16 edges, centre-only (default), verified + artefacts.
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
TIMEOUT = 900


def inst_cross1():
    """Row swap: A (0 -> 1), B (1 -> 0), staggered by 4 units vertically."""
    nets = [pr.Net("A", [(1, 0, 1), (40, 8, 1)], layers=(0,)),
            pr.Net("B", [(1, 8, 1), (40, 0, 1)], layers=(0,))]
    return pr.Layout(nets, xlim=(-3, 44), ylim=(-6, 16))


def inst_cross2():
    """Overtake: A must pass over B and come back."""
    nets = [pr.Net("A", [(1, 0, 1), (40, 0, 1)], layers=(0,)),
            pr.Net("B", [(6, 6, 1), (35, 6, 1)], layers=(0,))]
    return pr.Layout(nets, xlim=(-3, 44), ylim=(-6, 14))


def inst_blocked():
    """B sits right across A's straight path: A must bow around B's pad."""
    nets = [pr.Net("A", [(1, 0, 1), (40, 0, 1)], layers=(0,)),
            pr.Net("B", [(20, 4, 1), (24, 4, 1)], layers=(0,))]
    return pr.Layout(nets, xlim=(-3, 44), ylim=(-6, 12))


INSTS = {"cross1": inst_cross1, "cross2": inst_cross2, "blocked": inst_blocked}
SEGS = [12, 16]


def run(cell):
    name, seg = cell
    lay = INSTS[name]()
    prob = pr.Problem(lay, seg)
    path = "/tmp/cross_%s_s%d.smt2" % (name, seg)
    t0 = time.perf_counter()
    prob.to_smt2(path)
    build = time.perf_counter() - t0
    t0 = time.perf_counter()
    try:
        p = subprocess.run([STP, path], capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        os.unlink(path)
        return name, seg, "timeout", TIMEOUT, prob.stats, None
    dt = time.perf_counter() - t0
    out = p.stdout + p.stderr
    first = out.strip().splitlines()[0] if out.strip() else "err"
    extra = None
    if first.startswith("sat"):
        sol = pr.parse_model_text(out, set(prob.varnames()))
        rep = pr.verify(lay, seg, sol, W=prob.W)
        extra = {"verify_ok": rep.ok, "problems": rep.problems[:3]}
        if rep.ok:
            json.dump(pr.layout_to_json(lay, seg, name="%s_s%d" % (name, seg)),
                      open("results/%s_s%d.json" % (name, seg), "w"))
            with open("results/%s_s%d.model" % (name, seg), "w") as f:
                for k, v in sol.items():
                    w = 3 if k.startswith("d") else prob.W
                    f.write("(define-fun %s () (_ BitVec %d) #b%s)\n"
                            % (k, w, format(v & ((1 << w) - 1), "0%db" % w)))
    os.unlink(path)
    return name, seg, first[:6], dt, prob.stats, extra


if __name__ == "__main__":
    cells = [(nm, s) for nm in INSTS for s in SEGS]
    with ProcessPoolExecutor(max_workers=6) as ex:
        for name, seg, status, dt, stats, extra in ex.map(run, cells):
            print("%-8s seg=%-3d %-8s %8.1fs pads=%d %s"
                  % (name, seg, status, dt, stats["pad"], extra or ""), flush=True)
    print("cross instances done", flush=True)
