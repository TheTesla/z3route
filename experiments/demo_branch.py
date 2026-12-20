"""Render a solved branched-trace result as SVG/PNG."""
import argparse
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import branch_model as bm


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    res = json.load(open(args.result))
    meta = {"board": res.get("board", bm.BOARD),
            "branches": res["branches"],
            "nets": res.get("nets", bm.NETS)}
    pts_all = res["branch_pts"]
    xmin, xmax = meta["board"]["xlim"]
    ymin, ymax = meta["board"]["ylim"]

    fig, ax = plt.subplots(figsize=(8.5, 8.0))
    ax.add_patch(Rectangle((xmin, ymin), xmax - xmin, ymax - ymin,
                           fill=False, lw=1.5, color="0.3"))
    nets = [n for n, _ in meta["nets"]]
    cmap = plt.get_cmap("tab10")
    for bi, br in enumerate(meta["branches"]):
        pts = pts_all[bi]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        ax.plot(xs, ys, marker="o", markersize=4, linewidth=2.0,
                color=cmap(nets.index(br["net"]) % 10), label=f"{br['net']} b{bi}",
                zorder=5)
        ax.scatter([pts[0][0]], [pts[0][1]], marker="*", s=110,
                   color=cmap(nets.index(br["net"]) % 10), zorder=7)
    # pads
    for bi, br in enumerate(meta["branches"]):
        p = pts_all[bi][-1]
        ax.scatter([p[0]], [p[1]], marker="s", s=80, color="black", zorder=8)
        ax.text(p[0] + 1.0, p[1] + 1.0, f"{br['net']}.{br['pad_index']}",
                fontsize=7, zorder=9)
    ax.set_xlim(xmin - 2, xmax + 2)
    ax.set_ylim(ymin - 2, ymax + 2)
    ax.set_aspect("equal", adjustable="box")
    ax.grid(True, alpha=0.25)
    ax.set_xlabel("x [grid]")
    ax.set_ylabel("y [grid]")
    ax.set_title(f"Branched trace star nets: {res['result']}, verify={res['verify_ok']}, "
                 f"solve {res['t_solve_s']:.2f}s")
    ax.legend(fontsize=7, loc="upper right", ncol=2)
    plt.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    fig.savefig(args.out, bbox_inches="tight")
    if args.out.endswith(".svg"):
        fig.savefig(args.out[:-4] + ".png", dpi=110, bbox_inches="tight")
    plt.close(fig)
    print("saved", args.out)


if __name__ == "__main__":
    main()
