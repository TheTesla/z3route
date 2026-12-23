"""How fast can one call for an easy board be at all?

  python experiments/bench_floor.py --out results/runs/floor.json

Wall time of a whole call (best of 15) on the boards of exact_ab_known.json that
took less than 1 ms, against a program that reads the same input and solves nothing."""
import argparse
import json
import os
import statistics as st
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from exact_boards import board
from run_exact import binary

NULL = '#include <cstdio>\nint main() { int a, b, c, d, s = 0; while (scanf("%d %d %d %d", &a, &b, &c, &d) == 4) s += a; printf("%d\\n", s); }\n'
ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--out", required=True)
a = ap.parse_args()
with open(os.path.join(HERE, "../results/runs/exact_ab_known.json")) as f:
    names = [r["board"] for r in json.load(f)["runs"] if r["old"]["t_s"] < 0.001]
with tempfile.TemporaryDirectory() as t:
    with open(t + "/null.cpp", "w") as f:
        f.write(NULL)
    subprocess.run(["g++", "-O3", "-static", "-w", "-o", t + "/null", t + "/null.cpp"], check=True)
    rows = []
    for n in names:
        b = board(n)
        text = f"{b.T} {b.n} {b.xlim[1]} {b.ylim[1]}\n" + "".join("%d %d %d %d\n" % (*s, *e) for s, e in zip(b.starts, b.ends))
        best, inner = {}, 9
        for v, cmd in (("solver", [binary(), "60", "1"]), ("reads_only", [t + "/null"])):
            for _ in range(15):
                t0 = time.perf_counter()
                o = subprocess.run(cmd, input=text, capture_output=True, text=True).stdout
                best[v] = min(best.get(v, 9), time.perf_counter() - t0)
                if v == "solver":
                    inner = min(inner, json.loads(o)["t_s"])
        rows.append({"board": n, "compute_s": inner, **{k + "_call_s": round(x, 6) for k, x in best.items()}})
med = {k: round(1e6 * st.median(r[k] for r in rows)) for k in ("compute_s", "solver_call_s", "reads_only_call_s")}
with open(a.out, "w") as f:
    json.dump({"median_us": med, "load": os.getloadavg(), "runs": rows}, f, indent=0)
print(len(rows), "boards, medians in us:", med)
