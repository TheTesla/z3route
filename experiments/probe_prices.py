"""Price proof (probe_prices.cpp) on the one-layer boards of bench_layers.py."""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_exact
from bench_layers import case
from test_exact_layers import solve


def price(t, size, rounds=800):
    text = f"{len(t)} 6 {size} {size} 1 0\n" + "".join(" ".join(map(str, x)) + "\n" for x in t)
    return json.loads(subprocess.run([run_exact.binary("probe_prices.cpp"), str(rounds), "0.1"], input=text, capture_output=True, text=True, check=True).stdout)


if __name__ == "__main__":
    rows = []
    # control: a row of pads with a gap of one cell, two nets must pass; only counting sees that at once
    gap = [(0, 2, 1, 0, 3, 8, 0), (1, 6, 1, 0, 5, 8, 0)] + [(k + 2, x, 5, 0, x + 1, 5, 0) for k, x in enumerate((0, 2, 5, 7))]
    control = price(gap, 8, 200)
    print("control, two nets through one gap:", solve(gap, 6, 8, 8, 1, 0, 5)["result"], control)
    assert control["proof"] and control["ratio"] > 1
    for size, nets, pins in ((16, 10, 2), (30, 12, 2), (30, 6, 3), (30, 8, 3), (50, 16, 2)):
        for s in range(8):
            t = case(s, nets, pins, size)
            r = solve(t, 6, size, size, 1, 0, 3)["result"]
            p = price(t, size)
            assert not (r == "sat" and p["proof"])
            rows.append({"size": size, "nets": nets, "pins": pins, "seed": s, "result": r, **p})
    openr = sorted(r["ratio"] for r in rows if r["result"] == "unknown" and r["ratio"] is not None)
    print(len(rows), "boards, open", len(openr), "proofs", sum(r["proof"] for r in rows), "ratio of open boards: median", openr[len(openr) // 2], "max", openr[-1], "below 0.6:", sum(x < 0.6 for x in openr))
    with open(sys.argv[1], "w") as f:
        json.dump({"runs": rows}, f, indent=1)
