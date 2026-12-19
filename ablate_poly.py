"""Ablation: which constraint family costs what on the 2-net bus (12 edges)?

Stefan's point: the polygon model should not be ~900x slower than the trace
model. One suspect family after another gets disabled and the cell is
re-solved (STP, 150 s window). Families:
  pad_ring   - 9 probe points per pad against own copper (even-odd ray cast)
  cross_pad  - pad centres tested against foreign copper
  sym_break  - lexicographic vertex anchoring
  min_l      - minimum segment length (search-space factor)
  l_max      - maximum segment length
Each run is a fresh SMT2 file, deleted after use.
"""
import os
import subprocess
import sys
import time

sys.path.insert(0, "/home/stefan/testing/z3route")
import polyroute as pr

STP = "/home/stefan/tools/stp-inst/bin/stp"


def run(tag, **kw):
    lay = pr.bus_layout(2, 8, 40)
    p = pr.Problem(lay, 12, **kw)
    path = "/tmp/ablate_%s.smt2" % tag
    p.to_smt2(path)
    t0 = time.perf_counter()
    try:
        r = subprocess.run([STP, path], capture_output=True, text=True, timeout=150)
        first = (r.stdout + r.stderr).strip().splitlines()[0]
        print("%-28s %-6s %7.1fs  stats=%s" % (tag, first[:6], time.perf_counter() - t0, p.stats), flush=True)
    except subprocess.TimeoutExpired:
        print("%-28s timeout 150.0s" % tag, flush=True)
    os.unlink(path)


run("full", pad_ring=True, cross_pad=True, sym_break=True)
run("no_pad_ring", pad_ring=False, cross_pad=False, sym_break=True)
run("no_sym_break", pad_ring=True, cross_pad=False, sym_break=False)
run("min_l=8", pad_ring=True, cross_pad=False, sym_break=True, min_l=8)
run("l_max=20", pad_ring=True, cross_pad=False, sym_break=True, l_max=20)
