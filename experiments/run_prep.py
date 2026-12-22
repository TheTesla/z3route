"""Geometric CNF preprocessor (cnf_prep.cpp) + any SAT solver.

  python experiments/run_prep.py shuffle5_n8 dense48 --solver cadical --timeout 60

Times: prep (reduction and writing the file), solve (SAT solver process).
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from exact_boards import board
from run_custom_cnf import DIRS, SOLVERS, verify
from run_deepening import pad, recover_drl
from run_exact import binary


def decode(b, true, states):
    """Polylines from the state variables: walk back from the target pads."""
    out = []
    for i in range(b.T):
        at = {}
        for v, net, k, d, x, y in states:
            if net == i and v in true:
                at[k, d, (x, y)] = 1
        s, p = tuple(b.starts[i]), tuple(b.ends[i])
        pts = [p]
        if s != p:
            k, d = min((k, d) for k, d, q in at if q == p)
            while True:
                q = (p[0] - DIRS[d][0], p[1] - DIRS[d][1])
                if k == 1 and q == s:
                    break
                if (k, d, q) not in at:
                    k, d = next((k - 1, e) for e in ((d + 1) % 8, (d + 7) % 8) if (k - 1, e, q) in at)
                    pts.append(q)
                p = q
            pts.append(s)
        out.append(pts[::-1])
    return out


def run(b, solver="cadical", timeout=60):
    text = f"{b.T} {b.n} {b.xlim[1]} {b.ylim[1]}\n" + "".join("%d %d %d %d\n" % (*s, *e) for s, e in zip(b.starts, b.ends))
    with tempfile.TemporaryDirectory() as t:
        exe = binary("cnf_prep.cpp")
        t0 = time.perf_counter()
        r = json.loads(subprocess.run([exe, t + "/f.cnf", t + "/f.map"], input=text, capture_output=True, text=True, check=True).stdout)
        r["prep_s"] = round(time.perf_counter() - t0, 4)
        limit = {"cadical": ["-t", str(timeout)], "kissat": [f"--time={timeout}"]}.get(solver, [])
        t0 = time.perf_counter()
        o = subprocess.run([SOLVERS[solver], "-q", *limit, t + "/f.cnf"], capture_output=True, text=True)
        r["solve_s"] = round(time.perf_counter() - t0, 4)
        r["result"] = {10: "sat", 20: "unsat"}.get(o.returncode, "unknown")
        r["verify_ok"] = None
        if r["result"] == "sat":
            true = {int(v) for line in o.stdout.splitlines() if line.startswith("v") for v in line.split()[1:] if v[0] != "-"}
            polys = [pad(p, b.n) for p in decode(b, true, [tuple(map(int, line.split())) for line in open(t + "/f.map")])]
            r["verify_ok"] = all(len(p) == b.n for p in polys) and not verify(b, polys, [recover_drl(p) for p in polys])
    return r


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("boards", nargs="+")
    ap.add_argument("--solver", default="cadical", choices=["cadical", "kissat"])
    ap.add_argument("--timeout", type=int, default=60)
    a = ap.parse_args()
    for name in a.boards:
        print(json.dumps({"board": name, "solver": a.solver, **run(board(name), a.solver, a.timeout)}), flush=True)
