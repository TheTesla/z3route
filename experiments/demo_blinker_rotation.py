"""Render a solved blinker placement+routing result (with rotations) as SVG/PNG.

Usage:
    python experiments/demo_blinker_rotation.py \
        --result results/runs/blinker_rotation_20261220.json \
        --out results/blinker_rotation_demo.svg
"""
import argparse
import json
import os
import sys
import tempfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blinker_model as bm
import run_blinker as rb


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--title", default="Blinker placement + routing with 90-degree rotation")
    args = ap.parse_args()

    res = json.load(open(args.result))
    polys_path = args.result.replace(".json", "_polys.json")
    polys_data = json.load(open(polys_path))
    comps = res["components"]
    rots = res.get("rotations", {c: 0 for c, _ in bm.COMPONENTS})

    # meta only for fixed pads/board/branches (no solve)
    fd, tmp = tempfile.mkstemp(suffix=".smt2", dir="/home/stefan/.hermes/cache/scratch")
    os.close(fd)
    try:
        meta = bm.write_smt2(tmp, n_segments=int(res.get("n_segments", 2)),
                             obstacles=bool(res.get("obstacle_constraints", 0)),
                             rotate=bool(res.get("rotate", True)))
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    brs = meta["branches"]
    polys = polys_data["polys"]

    fig, ax = plt.subplots(figsize=(11, 7.5))
    xlim = meta["board"]["xlim"]; ylim = meta["board"]["ylim"]
    ax.add_patch(Rectangle((xlim[0], ylim[0]), xlim[1] - xlim[0], ylim[1] - ylim[0],
                           fill=False, lw=1.5, color="0.3"))
    for name, (x, y) in meta["fixed_pads"].items():
        ax.scatter([x], [y], marker="s", s=70, color="black", zorder=6)
        ax.text(x + 1.5, y, name, fontsize=7, va="center")

    for comp, kind in meta["components"]:
        cx, cy = comps[comp]
        rot = int(rots.get(comp, 0))
        hw, hh = rb._half_dims(kind, rot)
        ax.add_patch(Rectangle((cx - hw, cy - hh), 2 * hw, 2 * hh,
                               facecolor="#eef3fa" if kind == "SOT23" else "#f4f1e8",
                               edgecolor="#355070", lw=1.1, zorder=4))
        ax.text(cx, cy + hh + 1.2, f"{comp} ({kind}, {rot * 90}°)",
                fontsize=6.5, ha="center", va="bottom", zorder=7)
        for pin, (dx, dy) in bm.FOOTPRINTS[kind]["pins"].items():
            dx, dy = rb._rot_pair(dx, dy, rot)
            ax.scatter([cx + dx], [cy + dy], s=18, color="#355070", zorder=6)
            ax.text(cx + dx + 0.7, cy + dy + 0.7, pin, fontsize=5.5,
                    color="#355070", zorder=7)

    nets = [n for n, _ in meta["nets"]]
    cmap = plt.get_cmap("tab10")
    for bi, br in enumerate(brs):
        pts = polys[bi]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        ax.plot(xs, ys, marker="o", markersize=2.3, linewidth=1.6,
                color=cmap(nets.index(br["net"]) % 10), alpha=0.9, zorder=5,
                label=br["net"])
    handles, labels = ax.get_legend_handles_labels()
    seen = {}
    for h, l in zip(handles, labels):
        if l not in seen:
            seen[l] = h
    ax.legend(seen.values(), seen.keys(), loc="upper right", fontsize=7, ncol=2)
    ax.set_xlim(xlim[0] - 2, xlim[1] + 2)
    ax.set_ylim(ylim[0] - 2, ylim[1] + 2)
    ax.set_aspect("equal", adjustable="box")
    ax.grid(True, alpha=0.25)
    ax.set_title(f"{args.title}: {res['result']}, verify={res['verify_ok']}, "
                 f"solve {res['t_solve_s']:.2f}s, total {res['t_total_s']:.2f}s")
    ax.set_xlabel("x [grid]")
    ax.set_ylabel("y [grid]")
    plt.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    fig.savefig(args.out, bbox_inches="tight")
    if args.out.endswith(".svg"):
        fig.savefig(args.out[:-4] + ".png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    print("saved", args.out)


if __name__ == "__main__":
    main()
