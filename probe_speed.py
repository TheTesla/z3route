"""Timing probe for the polygon model.

    python probe_speed.py [--layout bus|ported] [--nets 3] [--seg 8,10] [--solvers stp,kissat]

Builds each instance once, runs the requested solvers, re-verifies every SAT
and stores model + instance JSON for the verified ones under results/.
Nothing runs on import.
"""
import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import polyroute as pr

STP = os.path.expanduser("~/tools/stp-inst/bin/stp")
KISSAT = os.path.expanduser("~/tools/kissat/kissat")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")


def build(layout, nets, seg, pitch, net_boxes=0):
    if layout == "bus":
        lay = pr.bus_layout(nets, pitch)
    elif layout == "staggered":
        lay = pr.staggered_layout(nets, pitch)
    else:
        lay = pr.ported_layout(nets, pitch=pitch)
    prob = pr.Problem(lay, seg, net_boxes=net_boxes or None)
    path = "/tmp/probe_%s%d_s%d.smt2" % (layout, nets, seg)
    t0 = time.perf_counter()
    prob.to_smt2(path)
    return lay, prob, path, time.perf_counter() - t0


def run(solver, path, timeout):
    if solver == "kissat":
        subprocess.run([sys.executable, "-c",
                        "import sys,z3;g=z3.Goal();g.add(*z3.parse_smt2_file(sys.argv[1]));"
                        "g=z3.Then('simplify','propagate-values','solve-eqs','bit-blast',"
                        "'tseitin-cnf')(g);open(sys.argv[2],'w').write(g[0].dimacs())",
                        path, path + ".cnf"], check=True, timeout=timeout)
        cmd = [KISSAT, "--quiet", path + ".cnf"]
    else:
        cmd = [STP, path]
    t0 = time.perf_counter()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "timeout", time.perf_counter() - t0, ""
    head = p.stdout.strip().splitlines()[:1]
    status = "sat" if head and head[0].startswith("sat") else (
        "unsat" if head and head[0].startswith("unsat") else "error")
    return status, time.perf_counter() - t0, p.stdout + p.stderr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--layout", default="bus", choices=("bus", "ported", "staggered"))
    ap.add_argument("--nets", default="3")
    ap.add_argument("--seg", default="8")
    ap.add_argument("--pitch", type=int, default=0, help="0 = layout default")
    ap.add_argument("--solvers", default="stp")
    ap.add_argument("--net_boxes", type=int, default=0, help="per-net channel margin")
    ap.add_argument("--timeout", type=int, default=420)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    pitch = a.pitch or (10 if a.layout == "bus" else (12 if a.layout == "staggered" else 6))

    for nets in (int(x) for x in a.nets.split(",")):
        for seg in (int(x) for x in a.seg.split(",")):
            label = "%s%d_s%d" % (a.layout, nets, seg)
            t_build = time.perf_counter()
            nb = (pitch // 2 - 1) if a.net_boxes < 0 else a.net_boxes
            lay, prob, path, build_s = build(a.layout, nets, seg, pitch, nb)
            del t_build
            for solver in a.solvers.split(","):
                status, dt, out = run(solver, path, a.timeout)
                line = "%-14s %-7s %-8s %6.1fs  build %.1fs  %3d MB" % (
                    label, solver, status, dt, build_s, os.path.getsize(path) >> 20)
                if status == "sat":
                    if solver == "kissat":
                        line += "  (no model)"
                    else:
                        sol = pr.parse_model_text(out, set(prob.varnames()))
                        rep = pr.verify(lay, seg, sol)
                        line += "  verify=%s %s %s" % (
                            rep.ok, rep.problems[:2],
                            {k: v for k, v in rep.metrics.items() if k.endswith(("neck", "padcov"))})
                        if rep.ok:
                            with open("%s/%s.model" % (OUT, label), "w") as f:
                                for k, v in sol.items():
                                    w = 3 if k.startswith("d") else 8
                                    f.write("(define-fun %s () (_ BitVec %d) #b%s)\n"
                                            % (k, w, format(v, "0%db" % w)))
                            json.dump(pr.layout_to_json(lay, seg, name=label),
                                      open("%s/%s.json" % (OUT, label), "w"))
                print(line, flush=True)


if __name__ == "__main__":
    main()
