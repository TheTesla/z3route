"""exact_layers.cpp on random boards: 1 or 2 layers, two-pin nets or branching nets.

  python experiments/bench_layers.py --out results/runs/exact_layers.json
"""
import argparse
import json
import os
import random
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_exact_layers import check, check_wide, solve


def case(seed, nets, pins, size, step=2, edge=0):
    """Nets with `pins` pins; surface pads on layer 0, every fourth pin through all layers."""
    rng = random.Random(seed)
    spots = [(x, y) for x in range(edge, size + 1 - edge, step) for y in range(edge, size + 1 - edge, step)]
    rng.shuffle(spots)
    out = []
    for i in range(nets):
        p = [(*spots.pop(), -1 if rng.random() < 0.25 else 0) for _ in range(pins)]
        out += [(i, *p[0], *q) for q in p[1:]]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--boards", type=int, default=8)
    ap.add_argument("--timeout", type=float, default=10)
    ap.add_argument("--width", action="store_true", help="tracks 4 wide (a, b = 2, 3), vias 6 wide (3, 4)")
    ap.add_argument("--out")
    a = ap.parse_args()
    rows = []
    width = (2, 3, 3, 4) if a.width else ()
    for size, nets, pins in ((60, 6, 2), (60, 10, 2), (60, 14, 2), (60, 6, 3), (60, 8, 3)) if a.width else ((30, 8, 2), (30, 12, 2), (30, 6, 3), (30, 8, 3), (50, 16, 2), (50, 12, 3)):
        for L, M in ((1, 0), (2, 2)):
            rs = []
            for s in range(a.boards):
                t = case(s, nets, pins, size, *((6, 3) if width else ()))
                r = solve(t, 6, size, size, L, M, a.timeout, width=width)
                if r["result"] == "sat":
                    (check_wide if width else check)(t, r["paths"], 6, size, size, L, M, *([width] if width else []))
                rs.append(r)
            n = {k: sum(r["result"] == k for r in rs) for k in ("sat", "unsat", "unknown")}
            rows.append({"size": size, "nets": nets, "pins": pins, "layers": L, "vias_per_trace": M, **n, "median_s": round(statistics.median(r["t_s"] for r in rs), 3),
                         "max_s": round(max(r["t_s"] for r in rs), 3), "conflicts": sum(r["conflicts"] for r in rs)})
            print(json.dumps(rows[-1]), flush=True)
    if a.out:
        with open(a.out, "w") as f:
            json.dump({"n": 6, "width": width, "timeout_s": a.timeout, "load": os.getloadavg(), "runs": rows}, f, indent=1)


if __name__ == "__main__":
    main()
