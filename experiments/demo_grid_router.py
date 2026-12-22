"""Render a verifiable grid-router demo (random multi-layer board)."""
import argparse
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection
import grid_router as gr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="random", choices=["crossing", "bus", "random"])
    ap.add_argument("--nets", type=int, default=50)
    ap.add_argument("--layers", type=int, default=4)
    ap.add_argument("--width", type=int, default=120)
    ap.add_argument("--height", type=int, default=120)
    ap.add_argument("--weight", type=float, default=1.0)
    ap.add_argument("--via-cost", type=float, default=40)
    ap.add_argument("--conflict-penalty", type=float, default=200)
    ap.add_argument("--max-passes", type=int, default=5)
    ap.add_argument("--out-prefix", default="results/grid_random50_l4_demo_20261222")
    args = ap.parse_args()
    res = gr.run(args.mode, args.nets, args.layers, args.width, args.height,
                 weight=args.weight, via_cost=args.via_cost,
                 conflict_penalty=args.conflict_penalty,
                 max_passes=args.max_passes)
    assert res["verify_ok"], res["problems"]
    paths = res["paths"]
    colors = plt.get_cmap("tab10")
    fig, ax = plt.subplots(figsize=(8, 8), dpi=140)
    segs_by_layer = [[] for _ in range(args.layers)]
    vias, pads = [], []
    for nid, path in paths.items():
        pads.append((path[0][1], path[0][2]))
        pads.append((path[-1][1], path[-1][2]))
        for p, q in zip(path, path[1:]):
            if p[0] == q[0]:
                segs_by_layer[p[0]].append([(p[1], p[2]), (q[1], q[2])])
            else:
                vias.append((p[1], p[2]))
    for l, segs in enumerate(segs_by_layer):
        if segs:
            ax.add_collection(LineCollection(
                segs, colors=[colors(l % 10)], linewidths=1.0, alpha=0.85))
    if vias:
        ax.scatter([v[0] for v in vias], [v[1] for v in vias],
                   marker="o", s=4, facecolor="none", edgecolor="black",
                   linewidths=0.3, zorder=4)
    if pads:
        ax.scatter([p[0] for p in pads], [p[1] for p in pads],
                   s=5, color="black", zorder=5)
    ax.set_xlim(0, args.width)
    ax.set_ylim(0, args.height)
    ax.set_aspect("equal")
    ax.invert_yaxis()
    ax.set_title(f"grid router: {res['mode']} {res['routed']}/{res['nets']} nets, "
                 f"{res['layers']} layers, {res['width']}x{res['height']}, "
                 f"len={res['total_length']}, vias={res['vias']}, "
                 f"time={res['wall_s']} s")
    handles = [plt.Line2D([0], [0], color=colors(l % 10), lw=2,
                          label=f"layer {l}") for l in range(args.layers)]
    ax.legend(handles=handles, loc="upper right", fontsize=7)
    ax.grid(True, lw=0.2, alpha=0.3)
    os.makedirs(os.path.dirname(args.out_prefix), exist_ok=True)
    fig.savefig(args.out_prefix + ".svg", bbox_inches="tight")
    fig.savefig(args.out_prefix + ".png", bbox_inches="tight")
    plt.close(fig)
    meta = {k: v for k, v in res.items() if k != "paths"}
    with open(args.out_prefix + ".json", "w") as f:
        json.dump(meta, f, indent=1)
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
