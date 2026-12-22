"""Feasibility prototype: isolation routing as a dual cell partition.

Idea (Stefan): instead of routing every copper polygon independently (with
redundant pair-clearance constraints), partition the whole board into
connected net regions that abut everywhere; only the separators between
labels are routed/represented.  Every interface edge is shared by exactly
two regions and exists once as a separator cut.

This small prototype is deliberately a 4-neighbour cell grid (not the full
45-degree polygon model): all cells are assigned to a net (no empty gaps),
pads are fixed, each net region is connected to its root pad.  SAT/UNSAT is
checked by z3 (BitVec only) and independently verified in plain Python.

CLI:
  python experiments/isolation_proto.py --case shuffle3 --out results/isolation_shuffle3
"""
import argparse
import json
import os
import sys
from collections import deque

import z3


def make_case(name):
    if name == "two":
        W, H, T = 10, 6, 2
        pads = {0: [(1, 3)], 1: [(8, 3)]}
    elif name == "diag2":
        W, H, T = 10, 6, 2
        pads = {0: [(1, 1)], 1: [(8, 4)]}
    elif name == "shuffle3":
        W, H, T = 12, 8, 3
        # left pads y=2,4,6; right goals permuted: 0->6, 1->2, 2->4
        pads = {0: [(1, 2), (10, 6)], 1: [(1, 4), (10, 2)], 2: [(1, 6), (10, 4)]}
    elif name == "shuffle4":
        W, H, T = 12, 10, 4
        # four nets left->right, permutation (5,7,1,3)
        pads = {0: [(1, 1), (10, 5)], 1: [(1, 3), (10, 7)],
                2: [(1, 5), (10, 1)], 3: [(1, 7), (10, 3)]}
    else:
        raise ValueError(name)
    return W, H, T, pads


def solve_case(W, H, T, pads, timeout=30.0):
    N = W * H
    def idx(x, y): return y * W + x
    def xy(i): return (i % W, i // W)
    lab_w = max(1, (T - 1).bit_length())
    dist_w = max(1, (N - 1).bit_length())
    lab = [z3.BitVec(f"lab_{i}", lab_w) for i in range(N)]
    dist = [z3.BitVec(f"dist_{i}", dist_w) for i in range(N)]
    s = z3.SolverFor("QF_BV")
    for i in range(N):
        s.add(z3.ULE(lab[i], z3.BitVecVal(T - 1, lab_w)))
    roots = {}
    for t, pts in pads.items():
        for (x, y) in pts:
            i = idx(x, y)
            s.add(lab[i] == z3.BitVecVal(t, lab_w))
        roots[t] = idx(*pts[0])
        s.add(dist[roots[t]] == z3.BitVecVal(0, dist_w))
    # connectivity: every non-root cell of net t has a 4-neighbour of net t
    # with strictly smaller distance; descent must end at the net's root.
    nbrs = []
    for y in range(H):
        for x in range(W):
            ns = []
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                xx, yy = x + dx, y + dy
                if 0 <= xx < W and 0 <= yy < H:
                    ns.append(idx(xx, yy))
            nbrs.append(ns)
    for t in range(T):
        root = roots[t]
        for i in range(N):
            if i == root:
                continue
            conds = []
            for n in nbrs[i]:
                conds.append(z3.And(lab[n] == z3.BitVecVal(t, lab_w),
                                    z3.ULT(dist[n], dist[i])))
            # if cell is t (and not root), one such neighbour must exist
            s.add(z3.Implies(lab[i] == z3.BitVecVal(t, lab_w), z3.Or(conds)))
    t0 = __import__("time").perf_counter()
    r = s.check()
    wall = __import__("time").perf_counter() - t0
    if r != z3.sat:
        return {"result": str(r), "wall_s": round(wall, 3), "W": W, "H": H, "T": T,
                "nvars_cells": N, "n_constraints": len(s.assertions())}
    m = s.model()
    labels = [m.eval(lab[i]).as_long() for i in range(N)]
    return {"result": "sat", "wall_s": round(wall, 3), "W": W, "H": H, "T": T,
            "labels": labels, "n_constraints": len(s.assertions()),
            "pads": {str(k): v for k, v in pads.items()}}


def verify_labels(W, H, T, pads, labels):
    problems = []
    N = W * H
    if len(labels) != N:
        problems.append("label count")
        return problems
    if any(l < 0 or l >= T for l in labels):
        problems.append("label range")
    def idx(x, y): return y * W + x
    for t, pts in pads.items():
        for x, y in pts:
            if labels[idx(x, y)] != t:
                problems.append(f"pad ({x},{y}) net {t} has {labels[idx(x,y)]}")
        # connectivity BFS from first pad
        start = idx(*pts[0])
        seen = {start}
        q = deque([start])
        while q:
            i = q.popleft(); x, y = i % W, i // W
            for dx, dy in ((1,0),(-1,0),(0,1),(0,-1)):
                xx, yy = x + dx, y + dy
                if 0 <= xx < W and 0 <= yy < H:
                    j = idx(xx, yy)
                    if j not in seen and labels[j] == t:
                        seen.add(j); q.append(j)
        others = [i for i, l in enumerate(labels) if l == t]
        if len(seen) != len(others):
            problems.append(f"net {t} disconnected: {len(seen)}/{len(others)}")
    return problems


def render(W, H, T, pads, labels, out_prefix):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection
    cmap = plt.get_cmap("tab10")
    fig, ax = plt.subplots(figsize=(max(4, W / 2), max(3, H / 2)), dpi=160)
    for y in range(H):
        for x in range(W):
            l = labels[y * W + x]
            ax.add_patch(plt.Rectangle((x, y), 1, 1, facecolor=cmap(l % 10),
                                       alpha=0.35, edgecolor="none"))
    # separator cuts between adjacent cells of different nets
    cuts = []
    for y in range(H):
        for x in range(W):
            i = y * W + x
            if x + 1 < W and labels[i] != labels[i + 1]:
                cuts.append([(x + 1, y), (x + 1, y + 1)])
            if y + 1 < H and labels[i] != labels[i + W]:
                cuts.append([(x, y + 1), (x + 1, y + 1)])
    if cuts:
        ax.add_collection(LineCollection(cuts, colors="black", linewidths=2.2))
    for t, pts in pads.items():
        ax.scatter([p[0] + 0.5 for p in pts], [p[1] + 0.5 for p in pts],
                   s=45, c=[cmap(t % 10)], edgecolor="black", zorder=5,
                   label=f"net {t}")
    ax.set_xlim(0, W); ax.set_ylim(0, H); ax.set_aspect("equal")
    ax.invert_yaxis(); ax.set_xticks(range(W + 1)); ax.set_yticks(range(H + 1))
    ax.grid(True, lw=0.2, alpha=0.4)
    ax.set_title(f"isolation partition {W}x{H}, {T} nets, cuts={len(cuts)}")
    ax.legend(loc="upper right", fontsize=8)
    os.makedirs(os.path.dirname(out_prefix), exist_ok=True)
    fig.savefig(out_prefix + ".png", bbox_inches="tight")
    fig.savefig(out_prefix + ".svg", bbox_inches="tight")
    plt.close(fig)
    return len(cuts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="shuffle3", choices=["two", "diag2", "shuffle3", "shuffle4"])
    ap.add_argument("--out", default="results/isolation_shuffle3_demo_20261222")
    ap.add_argument("--timeout", type=float, default=30.0)
    args = ap.parse_args()
    W, H, T, pads = make_case(args.case)
    res = solve_case(W, H, T, pads, timeout=args.timeout)
    if res["result"] == "sat":
        labels = res["labels"]
        probs = verify_labels(W, H, T, pads, labels)
        res["verify_ok"] = not probs
        res["problems"] = probs[:8]
        res["separator_edges"] = render(W, H, T, pads, labels, args.out)
        out_json = args.out + ".json"
        os.makedirs(os.path.dirname(out_json), exist_ok=True)
        meta = {k: v for k, v in res.items() if k != "labels"}
        with open(out_json, "w") as f:
            json.dump(meta, f, indent=2)
    print(json.dumps({k: v for k, v in res.items() if k != "labels"}, indent=2), flush=True)


if __name__ == "__main__":
    main()
