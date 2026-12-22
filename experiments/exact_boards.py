"""Benchmark set for the exact 45-degree centerline model.

Names: <family><T>_n<n> as in run_custom_cnf.make_board, or rand<seed> / tight<seed> / dense<seed>: pads,
board size, net count and n drawn at random, not filtered for solvability.
"""
import os
import random
import re
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_custom_cnf import make_board

STANDARD = ["fanout6_n8", "fanout18_n5", "bus6_n8", "shuffle3_n8", "shuffle3_n12", "shuffle4_n8", "shuffle5_n8", "shuffle6_n8",
            "shuffle7_n8", "tangle3_n8", "tangle4_n8", "crossing2_n8", "crossing4_n8"]
RANDOM = [f"rand{s}" for s in range(24)]


def board(name):
    if name.startswith("dense"):                     # 5-7 segments on small, crowded boards
        rng = random.Random(name)
        T, n, w, h = rng.randint(4, 8), rng.randint(6, 8), rng.randint(8, 20), rng.randint(8, 20)
        pads = rng.sample([(x, y) for x in range(w + 1) for y in range(h + 1)], 2 * T)
        return SimpleNamespace(name=name, T=T, n=n, starts=pads[:T], ends=pads[T:], xlim=(0, w), ylim=(0, h), names=[f"N{i}" for i in range(T)])
    if name.startswith(("rand", "tight")):           # tight: at most 2-4 segments, often unsolvable
        rng = random.Random(name if name.startswith("tight") else int(name[4:]))
        T, n = (rng.randint(3, 7), rng.randint(5, 8)) if name.startswith("rand") else (rng.randint(3, 8), rng.randint(3, 5))
        w, h = rng.randint(30, 70), rng.randint(30, 70)
        pads = rng.sample([(x, y) for x in range(2, w - 1) for y in range(2, h - 1)], 2 * T)
        return SimpleNamespace(name=name, T=T, n=n, starts=pads[:T], ends=pads[T:], xlim=(0, w), ylim=(0, h), names=[f"N{i}" for i in range(T)])
    family, T, n = re.fullmatch(r"([a-z]+)(\d+)_n(\d+)", name).groups()
    b = make_board(family, int(T), int(n))
    b.name = name
    return b
