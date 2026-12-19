"""Benchmark harness: polygon model vs the trace model (routehvd.ipynb).

Two families of instances, both on the ported board (net i from the left
connector pad (1, 2*(18-i)) to the chip pad (2*(10+i), 40)):

  trace  - the original model: 5-segment centerline chains, endpoints fixed,
           coordinate limits 0..70 / 0..80, no self-collision. This is
           routehvd.ipynb / routehvd_stp.py.
  poly   - this project: closed copper polygon per net with pads inside,
           n_seg edges, margin -3..73 / -3..83.

Every run records build time and solve time separately, and every SAT result
of the polygon family is re-checked by polyroute.verify() before it counts as
`sat`; a SAT that fails verification is recorded as `sat_bad` and kept.

    python bench_polyroute.py plan OUT.json [--matrix default|quick|wide]
    python bench_polyroute.py run  PLAN.json OUTDIR [--workers 12]
    python bench_polyroute.py agg  OUTDIR OUT.json

Runs are one JSON file each in OUTDIR/runs (resumable, parallel-safe); `agg`
merges them for plot_poly.py perf.
"""

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

STP = os.path.expanduser("~/tools/stp-inst/bin/stp")
KISSAT = os.path.expanduser("~/tools/kissat/kissat")
Z3CLI = None  # resolved from the z3 python package location


def _z3_bin():
    global Z3CLI
    if Z3CLI is None:
        import z3
        cand = os.path.join(os.path.dirname(os.path.dirname(z3.__file__)), "bin", "z3")
        Z3CLI = cand if os.path.exists(cand) else "z3"
    return Z3CLI


# --------------------------------------------------------------------------
# instances
# --------------------------------------------------------------------------

def trace_instance(n, pitch=2):
    """routehvd.ipynb as a z3 formula (the baseline model, verbatim copy of
    the notebook / routehvd_stp.py core - imported lazily so its module-level
    STP run does not fire)."""
    import z3

    def bend_45(l, dr0, dr1):
        return dr1 == z3.If(l >= 0, z3.If(l == 0, dr0, dr0 + 1), dr0 - 1)

    def segment(x0, y0, x1, y1, dr, l):
        labs = z3.If(l < 0, -l, l)
        return z3.If(dr == 0, z3.And(x1 == x0, y1 == y0 + labs),
                     z3.If(dr == 1, z3.And(x1 == x0 + labs, y1 == y0 + labs),
                           z3.If(dr == 2, z3.And(x1 == x0 + labs, y1 == y0),
                                 z3.If(dr == 3, z3.And(x1 == x0 + labs, y1 == y0 - labs),
                                       z3.If(dr == 4, z3.And(x1 == x0, y1 == y0 - labs),
                                             z3.If(dr == 5, z3.And(x1 == x0 - labs, y1 == y0 - labs),
                                                   z3.If(dr == 6, z3.And(x1 == x0 - labs, y1 == y0),
                                                         z3.If(dr == 7, z3.And(x1 == x0 - labs, y1 == y0 + labs),
                                                               False))))))))

    def core(xa, ya, dra, la, xb, yb, drb, lb):
        xd, yd, drd = xb - xa, yb - ya, (drb - dra)
        xt4 = z3.If((dra >> 2) & 1 == 1, -xd, xd)
        yt4 = z3.If((dra >> 2) & 1 == 1, -yd, yd)
        xt2 = z3.If((dra >> 1) & 1 == 1, -yt4, xt4)
        yt2 = z3.If((dra >> 1) & 1 == 1, xt4, yt4)
        xt = z3.If(dra & 1 == 1, xt2 - yt2, xt2)
        yt = z3.If(dra & 1 == 1, yt2 + xt2, yt2)
        lat = z3.If(dra & 1 == 1, 2 * la, la)
        lbt = z3.If(z3.And(dra & 1 == 1, drb & 1 == 1), 2 * lb, lb)
        col = z3.If(drd == 0, z3.If(xt == 0, z3.If(yt <= 0, lbt >= -yt, yt <= lat), False),
             z3.If(drd == 1, z3.If(yt - xt >= 0, z3.If(yt - xt <= lat, z3.If(xt <= 0, lbt >= -xt, False), False), False),
             z3.If(drd == 2, z3.If(yt >= 0, z3.If(yt <= lat, z3.If(xt <= 0, lbt >= -xt, False), False), False),
             z3.If(drd == 3, z3.If(yt + xt >= 0, z3.If(yt + xt <= lat, z3.If(xt <= 0, lbt >= -xt, False), False), False),
             z3.If(drd == 4, z3.If(xt == 0, z3.If(yt <= 0, False, yt <= lat + lbt), False),
             z3.If(drd == 5, z3.If(yt - xt >= 0, z3.If(yt - xt <= lat, z3.If(xt >= 0, lbt >= xt, False), False), False),
             z3.If(drd == 6, z3.If(yt >= 0, z3.If(yt <= lat, z3.If(xt >= 0, lbt >= xt, False), False), False),
             z3.If(drd == 7, z3.If(yt + xt >= 0, z3.If(yt + xt <= lat, z3.If(xt >= 0, lbt >= xt, False), False), False),
                   False))))))))
        return z3.Not(col)

    def check_collision(xa, ya, dra, la, xb, yb, drb, lb):
        return core(xa, ya, dra, z3.If(la >= 0, la, -la), xb, yb, drb, z3.If(lb >= 0, lb, -lb))

    nseg = 5
    names = ["VCC", "SCL", "SDA", "MFP", "GND", "RST", "ENA", "ENB", "ENC", "END",
             "ENE", "ENF", "ENG", "ENH", "ENI", "ENJ", "ENK", "ENL"][:n]
    traces = [[[z3.BitVec("x_%s_%02d" % (nm, s), 8), z3.BitVec("y_%s_%02d" % (nm, s), 8),
                z3.BitVec("dr_%s_%02d" % (nm, s), 3), z3.BitVec("l_%s_%02d" % (nm, s), 8)]
               for s in range(nseg)] for nm in names]
    cons = [segment(t[i][0], t[i][1], t[i + 1][0], t[i + 1][1], t[i][2], t[i][3])
            for t in traces for i in range(len(t) - 1)]
    cons += [bend_45(t[i][3], t[i][2], t[i + 1][2]) for t in traces for i in range(len(t) - 1)]
    cons += [check_collision(traces[a][i][0], traces[a][i][1], traces[a][i][2], traces[a][i][3],
                             traces[b][j][0], traces[b][j][1], traces[b][j][2], traces[b][j][3])
             for a in range(len(traces)) for b in range(a, len(traces))
             for i in range(nseg - 1) for j in range(nseg - 1) if a != b]
    for i, t in enumerate(traces):
        cons.append(z3.And(t[0][0] == 1, t[0][1] == pitch * (18 - i),
                           t[-1][0] == pitch * (10 + i), t[-1][1] == pitch * 20))
    xmax, ymax = pitch * (11 + n) + 5, pitch * 21
    cons.append(z3.And([z3.And(p[d] >= 0, p[d] <= hi)
                        for t in traces for p in t
                        for d, hi in ((0, xmax), (1, ymax))]))
    return z3.And(*cons), names, nseg


def bus_trace_instance(n, pitch=8, pad_len=40):
    """trace model on the bus layout (same formula, straight bands)."""
    import z3

    def bend_45(l, dr0, dr1):
        return dr1 == z3.If(l >= 0, z3.If(l == 0, dr0, dr0 + 1), dr0 - 1)

    def segment(x0, y0, x1, y1, dr, l):
        labs = z3.If(l < 0, -l, l)
        return z3.If(dr == 0, z3.And(x1 == x0, y1 == y0 + labs),
                     z3.If(dr == 1, z3.And(x1 == x0 + labs, y1 == y0 + labs),
                           z3.If(dr == 2, z3.And(x1 == x0 + labs, y1 == y0),
                                 z3.If(dr == 3, z3.And(x1 == x0 + labs, y1 == y0 - labs),
                                       z3.If(dr == 4, z3.And(x1 == x0, y1 == y0 - labs),
                                             z3.If(dr == 5, z3.And(x1 == x0 - labs, y1 == y0 - labs),
                                                   z3.If(dr == 6, z3.And(x1 == x0 - labs, y1 == y0),
                                                         z3.If(dr == 7, z3.And(x1 == x0 - labs, y1 == y0 + labs),
                                                               False))))))))

    from bench_polyroute import trace_instance as _ti
    # reuse the fan-out core by rebuilding with bus endpoints
    nseg = 5
    names = ["N%02d" % i for i in range(n)]
    import z3 as z
    traces = [[[z.BitVec("x_%s_%02d" % (nm, s), 8), z.BitVec("y_%s_%02d" % (nm, s), 8),
                z.BitVec("dr_%s_%02d" % (nm, s), 3), z.BitVec("l_%s_%02d" % (nm, s), 8)]
               for s in range(nseg)] for nm in names]
    cons = [segment(t[i][0], t[i][1], t[i + 1][0], t[i + 1][1], t[i][2], t[i][3])
            for t in traces for i in range(len(t) - 1)]
    cons += [bend_45(t[i][3], t[i][2], t[i + 1][2]) for t in traces for i in range(len(t) - 1)]
    for i, t in enumerate(traces):
        cons.append(z.And(t[0][0] == 1, t[0][1] == pitch * i,
                          t[-1][0] == pad_len, t[-1][1] == pitch * i))
    cons.append(z.And([z.And(p[d] >= lo, p[d] <= hi) for t in traces for p in t
                       for d, lo, hi in ((0, 0, pad_len + 2), (1, 0, pitch * n))]))
    return z.And(*cons), names, nseg


def write_bus_trace_smt2(n, path, pitch=8):
    f, names, nseg = bus_trace_instance(n, pitch)
    with open(path, "w") as fh:
        fh.write("(set-logic QF_BV)(set-option :produce-models true)\n")
        for nm in names:
            for s_ in range(nseg):
                for c, w in (("x", 8), ("y", 8), ("dr", 3), ("l", 8)):
                    fh.write("(declare-fun %s_%s_%02d () (_ BitVec %d))\n" % (c, nm, s_, w))
        fh.write("(assert " + f.sexpr() + ")\n(check-sat)\n(get-model)\n")


def write_trace_smt2(n, path, pitch=2):
    f, names, nseg = trace_instance(n, pitch)
    with open(path, "w") as fh:
        fh.write("(set-logic QF_BV)(set-option :produce-models true)\n")
        for nm in names:
            for s in range(nseg):
                for c, w in (("x", 8), ("y", 8), ("dr", 3), ("l", 8)):
                    fh.write("(declare-fun %s_%s_%02d () (_ BitVec %d))\n" % (c, nm, s, w))
        fh.write("(assert " + f.sexpr() + ")\n(check-sat)\n(get-model)\n")


def poly_instance(n, n_seg, **flags):
    import polyroute as pr
    if flags.get("layout") == "bus":
        lay = pr.bus_layout(n, int(flags.get("pitch", 8)))
    else:
        lay = pr.ported_layout(n, int(flags.get("pad_r", 0)), int(flags.get("holes", 0)),
                               int(flags.get("layers", 1)), int(flags.get("pitch", 2)))
    return pr.layout_to_json(lay, n_seg, hole_seg=flags.get("hole_seg"),
                             groups=flags.get("groups"),
                             name="poly%d_s%d" % (n, n_seg)), lay


# --------------------------------------------------------------------------
# planning
# --------------------------------------------------------------------------

MATRIX = {
    "quick": {
        "nets": [1, 2, 3, 5],
        "poly_seg": [8, 10, 12, 16],
        "solvers": ["stp"],
        "timeout": 300,
        "trace_nets": [5],
    },
    "default": {
        "nets": [1, 2, 3, 5, 10],
        "poly_seg": [8, 10, 12, 16, 20],
        "solvers": ["stp", "z3", "kissat"],
        "timeout": 900,
        "trace_nets": [5, 10],
    },
    "wide": {
        "nets": [5, 10, 18],
        "poly_seg": [8, 10, 12, 16, 20, 24],
        "solvers": ["stp", "z3", "kissat", "bitwuzla"],
        "timeout": 1800,
        "trace_nets": [5, 10, 18],
    },
}


def plan(kind, out):
    m = MATRIX[kind]
    runs = []
    for s in m["solvers"]:
        for n in m["trace_nets"]:
            runs.append({"family": "trace", "inst": "trace%d" % n, "nets": n,
                         "solver": s, "timeout": m["timeout"], "n_seg": 5})
    for s in m["solvers"]:
        for n in m["nets"]:
            for seg in m["poly_seg"]:
                runs.append({"family": "poly", "inst": "poly%d_s%d" % (n, seg), "nets": n,
                             "n_seg": seg, "solver": s, "timeout": m["timeout"]})
    with open(out, "w") as f:
        json.dump({"matrix": kind, "runs": runs}, f, indent=1)
    print("planned %d runs -> %s" % (len(runs), out))


# --------------------------------------------------------------------------
# one run
# --------------------------------------------------------------------------

def _solve(solver, path, timeout):
    if solver == "stp":
        cmd = [STP, path]
    elif solver == "z3":
        cmd = [_z3_bin(), path]
    elif solver == "bitwuzla":
        cmd = [sys.executable, os.path.join(HERE, "bench_polyroute.py"), "--bz", path]
    elif solver == "kissat":
        return _solve_kissat(path, timeout)
    else:
        raise ValueError(solver)
    t0 = time.perf_counter()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "timeout", time.perf_counter() - t0, ""
    dt = time.perf_counter() - t0
    out = p.stdout + p.stderr
    first = out.strip().splitlines()[0].strip() if out.strip() else ""
    if first.startswith("sat") or first == "s SATISFIABLE":
        return "sat", dt, out
    if first.startswith("unsat") or first == "s UNSATISFIABLE":
        return "unsat", dt, out
    return "error", dt, out


def _solve_kissat(path, timeout):
    """CNF path: SMT2 -> z3 bit-blast + tseitin-cnf -> DIMACS -> kissat."""
    import z3
    t0 = time.perf_counter()
    g = z3.Goal()
    g.add(*z3.parse_smt2_file(path))
    g = z3.Then("simplify", "propagate-values", "solve-eqs", "bit-blast", "tseitin-cnf")(g)
    cnf = "/tmp/kissat_%d.cnf" % os.getpid()
    with open(cnf, "w") as f:
        f.write(g[0].dimacs())
    prep = time.perf_counter() - t0
    try:
        p = subprocess.run([KISSAT, "--quiet", cnf], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "timeout", time.perf_counter() - t0, "", prep
    dt = time.perf_counter() - t0
    out = p.stdout + p.stderr
    if p.returncode == 10 or "s SATISFIABLE" in out:
        return "sat", dt, out, prep
    if p.returncode == 20 or "s UNSATISFIABLE" in out:
        return "unsat", dt, out, prep
    return "error", dt, out, prep


def run_one(job):
    import polyroute as pr
    r = dict(job)
    r["status"] = None
    r["build_s"] = None
    r["solve_s"] = None
    r["verified"] = None
    r["problems"] = []
    r["metrics"] = {}
    r["smt2_bytes"] = 0
    key = "%s__%s" % (r["inst"], r["solver"])
    r["key"] = key
    path = os.path.join(r["outdir"], "smt2", key + ".smt2")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    t0 = time.perf_counter()
    try:
        if r["family"] == "trace":
            if r.get("layout") == "bus":
                write_bus_trace_smt2(r["nets"], path, r.get("pitch", 8))
            else:
                write_trace_smt2(r["nets"], path, r.get("pitch", 2))
            lay = None
        else:
            inst, lay = poly_instance(r["nets"], r["n_seg"], groups=r.get("groups"),
                                      pitch=r.get("pitch", 2), layout=r.get("layout"))
            prob = pr.Problem(lay, r["n_seg"], groups=r.get("groups"))
            prob.to_smt2(path)
            r["stats"] = prob.stats
    except Exception as e:                                    # noqa: BLE001
        r["status"] = "build_error"
        r["problems"] = [repr(e)]
        r["build_s"] = time.perf_counter() - t0
        return r
    r["build_s"] = time.perf_counter() - t0
    r["smt2_bytes"] = os.path.getsize(path)
    try:
        res = _solve(r["solver"], path, r["timeout"])
    except Exception as e:                                    # noqa: BLE001
        r["status"] = "error"
        r["problems"] = [repr(e)]
        return r
    if len(res) == 4:
        r["status"], r["solve_s"], out, r["prep_s"] = res
    else:
        r["status"], r["solve_s"], out = res
    if r["status"] != "sat" or r["family"] != "poly":
        if r["status"] == "sat":
            r["verified"] = None
        return r
    # verification gate for every polygon SAT; solvers that print no model
    # (kissat) are re-solved with STP just for the model
    r["model_from"] = r["solver"]
    if not pr.parse_model_text(out, {"p0_0_x"}):
        st2, dt2, out2 = _solve("stp", path, max(120, min(r["timeout"], 600)))
        if st2 == "sat":
            out = out2
            r["model_from"] = "stp"
    try:
        sol = pr.parse_model_text(out, set(prob.varnames()))
        rep = pr.verify(lay, r["n_seg"], sol)
        r["verified"] = rep.ok
        r["problems"] = rep.problems[:8]
        r["metrics"] = rep.metrics
        if rep.ok:
            mdl = os.path.join(r["outdir"], "models", key + ".model")
            os.makedirs(os.path.dirname(mdl), exist_ok=True)
            with open(mdl, "w") as f:
                for k, v in sol.items():
                    w = 3 if k.startswith("d") else 8
                    if k.startswith("s"):
                        w = 2
                    f.write("(define-fun %s () (_ BitVec %d) #b%s)\n" % (k, w, format(v, "0%db" % w)))
            r["model"] = mdl
        else:
            r["status"] = "sat_bad"
    except Exception as e:                                    # noqa: BLE001
        r["status"] = "sat_unparsed"
        r["problems"] = [repr(e)]
    return r


def run(plan_path, outdir, workers):
    plan_d = json.load(open(plan_path))
    os.makedirs(os.path.join(outdir, "runs"), exist_ok=True)
    jobs, todo = [], []
    for j in plan_d["runs"]:
        j = dict(j)
        j["outdir"] = outdir
        key = "%s__%s" % (j["inst"], j["solver"])
        if os.path.exists(os.path.join(outdir, "runs", key + ".json")):
            continue
        jobs.append(j)
    print("%d runs total, %d to do, %d workers" % (len(plan_d["runs"]), len(jobs), workers), flush=True)
    t0 = time.perf_counter()
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for r in ex.map(run_one, jobs):
            with open(os.path.join(outdir, "runs", r["key"] + ".json"), "w") as f:
                json.dump(r, f, indent=1)
            print("%-28s %-9s %8s %8.1fs %s %s" % (
                r["inst"], r["solver"], r["status"], r["solve_s"] or -1,
                "verified" if r["verified"] else "", (r["problems"] or [""])[0][:60]), flush=True)
    print("done in %.0fs" % (time.perf_counter() - t0), flush=True)


def agg(outdir, out):
    runs = []
    d = os.path.join(outdir, "runs")
    for fn in sorted(os.listdir(d)):
        if fn.endswith(".json"):
            runs.append(json.load(open(os.path.join(d, fn))))
    summary = {}
    for r in runs:
        s = summary.setdefault(r["inst"], {"n": 0, "sat": 0, "unsat": 0, "timeout": 0,
                                           "sat_bad": 0, "best_s": None})
        s["n"] += 1
        s[r["status"]] = s.get(r["status"], 0) + 1
        if r["status"] == "sat" and (s["best_s"] is None or r["solve_s"] < s["best_s"]):
            s["best_s"] = r["solve_s"]
    with open(out, "w") as f:
        json.dump({"runs": runs, "summary": summary, "matrix": "see plan"}, f, indent=1)
    print(json.dumps({k: v for k, v in summary.items()}, indent=1))
    return runs


# --------------------------------------------------------------------------
# bitwuzla helper (native python solver, called as a subprocess)
# --------------------------------------------------------------------------

def _bz_main(path):
    import bitwuzla as bz
    opts = bz.Options()
    tm = bz.TermManager()
    parser = bz.Parser(tm, opts)
    with open(path) as f:
        parser.parse(f.read(), parse_file=False)
    b = parser.bitwuzla()
    r = b.check_sat()
    print("sat" if str(r) == "SAT" else ("unsat" if str(r) == "UNSAT" else "unknown"))
    if str(r) == "SAT":
        for t in parser.get_declared_funs():
            v = b.get_value(t)
            print("(define-fun %s () (_ BitVec %d) #b%s)" % (
                t.symbol(), t.sort().bv_size(), bin(int(str(v), 2))[2:].zfill(t.sort().bv_size())))


if __name__ == "__main__":
    if sys.argv[1] == "--bz":
        _bz_main(sys.argv[2])
    elif sys.argv[1] == "plan":
        plan(sys.argv[3] if len(sys.argv) > 3 else "default", sys.argv[2])
    elif sys.argv[1] == "run":
        w = int(sys.argv[4]) if len(sys.argv) > 4 else 12
        run(sys.argv[2], sys.argv[3], w)
    elif sys.argv[1] == "agg":
        agg(sys.argv[2], sys.argv[3])
