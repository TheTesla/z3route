"""Render a solved general centerline routing/entanglement instance to SVG/PNG."""
import argparse
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "experiments"))
from run_custom_cnf import make_board  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--result", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    d = json.load(open(args.result))
    if d.get("polys") is None:
        raise SystemExit("result has no model polys (not verified sat?)")
    board = make_board(d["family"], d["T"], d["n"])
    names = list(board.names)
    fig, ax = plt.subplots(figsize=(8, 6))
    colors = plt.cm.tab10.colors
    for i, poly in enumerate(d["polys"]):
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        ax.plot(xs, ys, "-o", color=colors[i % len(colors)], lw=2.2, ms=3.5,
                label=f"{names[i]}")
        sx, sy = board.starts[i]
        ex, ey = board.ends[i]
        ax.plot([sx], [sy], "s", color=colors[i % len(colors)], ms=9, mec="black")
        ax.plot([ex], [ey], "D", color=colors[i % len(colors)], ms=8, mec="black")
        ax.annotate(f"{names[i]}.L", (sx, sy), textcoords="offset points",
                    xytext=(-22, 4), fontsize=8)
        ax.annotate(f"{names[i]}.R", (ex, ey), textcoords="offset points",
                    xytext=(6, 4), fontsize=8)
    ax.set_xlim(board.xlim)
    ax.set_ylim(board.ylim)
    ax.set_aspect("equal", adjustable="box")
    ax.grid(True, alpha=0.3)
    ax.set_xlabel("x [grid]")
    ax.set_ylabel("y [grid]")
    ax.set_title(f"{board.name} (cross-ordered entanglement): {d['result']}, "
                 f"verify={d['verify_ok']}, solve {d['t_solve_s']:.2f}s, "
                 f"{d.get('n_rounds')} lazy rounds")
    ax.legend(loc="upper right", fontsize=8, ncol=2)
    fig.tight_layout()
    for ext in ("svg", "png"):
        out = args.out
        if out.lower().endswith((".svg", ".png")):
            out = os.path.splitext(out)[0] + "." + ext
        else:
            out = out + "." + ext
        fig.savefig(out, dpi=150)
        print("saved", out)
    plt.close(fig)


if __name__ == "__main__":
    main()
