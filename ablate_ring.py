"""Ablation 2: centre-only pad test (Stefan's final call).

The default is now pad_ring_mode="centre": ONE point per pad (the centre),
no ring. This run validates the default path and measures the cell.
Expect pad_checks=4 (4 pads, 1 test each) instead of 36 (old 9-point ring).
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
    path = "/tmp/ringmode_%s.smt2" % tag
    p.to_smt2(path)
    t0 = time.perf_counter()
    try:
        r = subprocess.run([STP, path], capture_output=True, text=True, timeout=150)
        first = (r.stdout + r.stderr).strip().splitlines()[0]
        print("%-10s %-6s %7.1fs  pad_checks=%d" % (tag, first[:6], time.perf_counter() - t0, p.stats["pad"]), flush=True)
    except subprocess.TimeoutExpired:
        print("%-10s timeout 150.0s" % tag, flush=True)
    os.unlink(path)


run("centre-default", cross_pad=True)   # pad_ring_mode defaults to "centre"
