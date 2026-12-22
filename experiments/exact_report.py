"""Speedup table from a result of run_exact.py --compare."""
import json
import statistics as st
import sys

R = json.load(open(sys.argv[1]))["runs"]
bad = [r["board"] for r in R if r["verify_ok"] is False or len(r["results"]) > 1 or r["results"] == ["unknown"]
       or r["original_result"] not in ("unknown", r["results"][0])]
print(len(R), "boards, wrong or open:", bad)
V = [r for r in R if r["original_result"] != "unknown"]
for lo, hi in ((0, 1), (1, 3), (3, 10), (10, 1e9), (0, 1e9)):
    g = [r for r in V if lo <= r["original_s"] < hi]
    f = [r["factor_median"] for r in g]
    print(f"original {lo}-{hi:g} s: {len(g)} boards, median {st.median(f):.0f}, min {min(f):.0f}, min of slowest seeds "
          f"{min(r['factor_worst'] for r in g):.0f}, >= 1000: {sum(x >= 1000 for x in f)}")
print("sum", round(sum(r["original_s"] for r in V), 1), "s ->", round(sum(r["median_ms"] for r in V), 1), "ms")
for r in sorted(V, key=lambda r: r["factor_median"])[:8]:
    print(r["board"], r["results"], r["original_s"], "s ->", r["median_ms"], "ms, max", r["max_ms"], "factor", r["factor_median"], r["factor_worst"])
