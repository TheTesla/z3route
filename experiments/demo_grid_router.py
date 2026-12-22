"""Render a verifiable grid-router demo (random multi-layer board)."""
import argparse
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import grid_router as gr


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="random", choices=["crossing", "bus", "random"])
    ap.add_argument("--nets", type=int, default=50)
    ap.add_argument("--layers", type=int, default=4)
    ap.add_argument("--width", type=int, default=120)
    ap.add_argument("--height", type=int, default=120)
    ap.add_argument("--weight", type=float, default=1.0)
    ap.add_argument("--out-prefix", default="results/grid_random50_l4_demo_20261222")
    args = ap.parse_args()
    res = gr.run(args.mode, args.nets, args.layers, args.width, args.height,
                 weight=args.weight)
    assert res["verify_ok"], res["problems"]
    paths = res["paths"]
    colors = plt.get_cmap("tab10")
    fig, ax = plt.subplots(figsize=(8, 8), dpi=140)
    for nid, path in paths.items():
        for p, q in zip(path, path[1:]):
            if p[0] == q[0]:
                ax.plot([p[1], q[1]], [p[2], q[2]],
                        color=colors(p[0] % 10), lw=1.4, alpha=0.9)
            else:
                # via at this coordinate
                ax.scatter([p[1]], [p[2]], marker="o", s=6,
                           facecolor="none", edgecolor="black", lw=0.4, zorder=4)
    for nid, path in paths.items():
        ax.scatter([path[0][1], path[-1][1]], [path[0][2], path[-1][2]],
                   s=10, color="black", zorder=5)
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
