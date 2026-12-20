"""Compare branched-trace and polygon-copper models on the same 3-pad star.

Polygon instance: same pads/board as instances.py "branch" (n_seg=18).
Trace branch: branch_model layout "branch3" (n_seg=2), solved with Bitwuzla.
Both run in parallel on two cores; SAT only counts with verify_ok=True.
"""
import concurrent.futures
import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "experiments"))
from polyroute import (Layout, Net, Problem, STP, STP_DEFAULT_ARGS,
                       parse_model_text, verify)
import branch_model as bm


def run_branch():
    out = os.path.join(ROOT, "results", "runs", "branch_vs_poly_branch.json")
    cmd = [sys.executable, os.path.join(ROOT, "experiments", "run_branch.py"),
           "--layout", "branch3", "--segments", "2", "--timeout", "30",
           "--smt2-dir", "/home/stefan/.hermes/cache/scratch/branch_vs_poly",
           "--out", out]
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=60)
    d = json.load(open(out)) if os.path.exists(out) else {}
    return {
        "model": "branched-trace", "input": "branch3 (3 pads, n_seg=2)",
        "returncode": r.returncode, "result": d.get("result"),
        "verify_ok": d.get("verify_ok"), "t_solve_s": d.get("t_solve_s"),
        "t_total_s": d.get("t_total_s"), "size_mb": d.get("size_mb"),
        "n_constraints": d.get("n_constraints"),
        "n_collision_constraints": d.get("n_collision_constraints"),
        "n_branches": d.get("n_branches"), "n_seg": d.get("n_seg"),
        "json": out,
    }


def run_polygon():
    lay = Layout([Net("BR", [(6, 6, 1), (30, 6, 1), (18, 28, 1)])],
                 xlim=(-3, 40), ylim=(-3, 40))
    n_seg = 18
    p = Problem(lay, n_seg)
    fd, smt = tempfile.mkstemp(prefix="poly_branch_cmp_", suffix=".smt2", dir="/tmp")
    os.close(fd)
    try:
        t0 = time.perf_counter()
        p.to_smt2(smt)
        t_build = time.perf_counter() - t0
        size = os.path.getsize(smt)
        t0 = time.perf_counter()
        try:
            r = subprocess.run([STP, *STP_DEFAULT_ARGS, smt], capture_output=True,
                               text=True, timeout=90)
            dt = time.perf_counter() - t0
            out = r.stdout + r.stderr
            first = out.strip().splitlines()[0].strip() if out.strip() else ""
            if first.startswith("sat"):
                st = "sat"
                sol = parse_model_text(out, set(p.varnames()))
                rep = verify(lay, n_seg, sol)
                ok = rep.ok
            elif first.startswith("unsat"):
                st, ok = "unsat", None
            else:
                st, ok = "error", None
            return {
                "model": "polygon-copper", "input": "instances.py branch (3 pads, n_seg=18)",
                "result": st, "verify_ok": ok, "t_build_s": round(t_build, 3),
                "t_solve_s": round(dt, 3), "size_mb": round(size / 1e6, 2),
                "n_constraints": None, "n_collision_constraints": None,
                "n_branches": None, "n_seg": n_seg, "smt2_deleted": True,
            }
        except subprocess.TimeoutExpired:
            return {
                "model": "polygon-copper", "input": "instances.py branch (3 pads, n_seg=18)",
                "result": "timeout", "verify_ok": None,
                "t_build_s": round(t_build, 3),
                "t_solve_s": round(time.perf_counter() - t0, 3),
                "size_mb": round(size / 1e6, 2), "n_seg": n_seg,
            }
    finally:
        try:
            os.unlink(smt)
        except OSError:
            pass


def main():
    os.makedirs("/home/stefan/.hermes/cache/scratch/branch_vs_poly", exist_ok=True)
    os.makedirs(os.path.join(ROOT, "results", "runs"), exist_ok=True)
    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        fb = ex.submit(run_branch)
        fp = ex.submit(run_polygon)
        rows = [fb.result(), fp.result()]
    wall = time.perf_counter() - t0
    rows.sort(key=lambda x: x["model"])
    payload = {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "wall_s": round(wall, 2), "results": rows}
    out = os.path.join(ROOT, "results", "runs", "branch_vs_polygon_20261220.json")
    with open(out, "w") as f:
        json.dump(payload, f, indent=2)
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
