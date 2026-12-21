"""Solve a polygon-routing bus instance with STP and render a demo PNG/SVG.

Usage:
  python experiments/demo_poly_instance.py --nets 2 --n-seg 24 --out results/poly_bus2_s24_demo.svg
"""
import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import polyroute as pr


def render(lay, sol, n_seg, prob, title, out_svg):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon as MplPoly

    fig, ax = plt.subplots(figsize=(10, 6))
    ax.set_facecolor("#fbfbfb")
    colors = ["#1f77b4", "#ff7f0e", "#2ca02c", "#d62728", "#9467bd",
              "#8c564b", "#e377c2", "#7f7f7f", "#bcbd22", "#17becf",
              "#393b79", "#637939"]
    W = prob.W
    for i, net in enumerate(lay.nets):
        c = colors[i % len(colors)]
        pts = [(pr.sgn8(sol[f"p{i}_{k}_x"], W), pr.sgn8(sol[f"p{i}_{k}_y"], W))
               for k in range(n_seg)]
        ax.add_patch(MplPoly(pts, closed=True, facecolor=c, edgecolor=c,
                             alpha=0.38, linewidth=1.3, label=f"{net.name} ({i})"))
        for p in net.pads:
            ax.add_patch(plt.Circle((p.x, p.y), max(1.0, p.r + 1.0),
                                    facecolor="white", edgecolor=c, zorder=5))
            ax.text(p.x, p.y, f"{net.name}", ha="center", va="center", fontsize=6,
                    color="black", zorder=6)
    ax.set_xlim(lay.xlim[0] - 2, lay.xlim[1] + 2)
    ax.set_ylim(lay.ylim[0] - 2, lay.ylim[1] + 2)
    ax.set_aspect("equal")
    ax.set_title(title, fontsize=10)
    ax.set_xlabel("x [grid]")
    ax.set_ylabel("y [grid]")
    ax.grid(True, color="#dddddd", linewidth=0.5)
    ax.legend(loc="upper right", fontsize=7, ncol=2)
    fig.savefig(out_svg, format="svg", bbox_inches="tight", facecolor="white")
    fig.savefig(out_svg[:-4] + ".png", dpi=130, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nets", type=int, default=2)
    ap.add_argument("--n-seg", type=int, default=24)
    ap.add_argument("--pitch", type=int, default=8)
    ap.add_argument("--timeout", type=float, default=600.0)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    lay = pr.bus_layout(args.nets, pitch=args.pitch)
    prob = pr.Problem(lay, args.n_seg)
    smt = "/home/stefan/.hermes/cache/scratch/demo_poly_%d_%d.smt2" % (args.nets, args.n_seg)
    t0 = time.perf_counter()
    prob.to_smt2(smt)
    t_build = time.perf_counter() - t0
    size = os.path.getsize(smt)
    t0 = time.perf_counter()
    try:
        r = subprocess.run([pr.STP, *pr.STP_DEFAULT_ARGS, smt], capture_output=True,
                           text=True, timeout=args.timeout)
    except subprocess.TimeoutExpired:
        print(json.dumps({"result": "timeout", "t_build_s": round(t_build, 3),
                          "size_mb": round(size / 1e6, 2)}), flush=True)
        raise SystemExit(2)
    t_solve = time.perf_counter() - t0
    out = r.stdout + r.stderr
    first = out.strip().splitlines()[0].strip() if out.strip() else ""
    if not first.startswith("sat"):
        print(json.dumps({"result": first, "t_build_s": round(t_build, 3),
                          "t_solve_s": round(t_solve, 3),
                          "size_mb": round(size / 1e6, 2)}), flush=True)
        raise SystemExit(2)
    sol = pr.parse_model_text(out, set(prob.varnames()))
    rep = pr.verify(lay, args.n_seg, sol, W=prob.W)
    meta = {"result": "sat", "verify_ok": rep.ok,
            "problems": rep.problems[:5], "nets": args.nets,
            "n_seg": args.n_seg, "t_build_s": round(t_build, 3),
            "t_solve_s": round(t_solve, 3), "size_mb": round(size / 1e6, 2),
            "metrics": rep.metrics}
    print(json.dumps(meta), flush=True)
    if rep.ok:
        os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
        title = f"polygon bus{args.nets}_s{args.n_seg}: sat, verify=True, solve {t_solve:.2f}s, {size/1e6:.1f} MB"
        render(lay, sol, args.n_seg, prob, title, args.out)
        meta["out"] = args.out
        with open(args.out[:-4] + ".json", "w") as f:
            json.dump(meta, f, indent=2)
        print("saved", args.out, flush=True)


if __name__ == "__main__":
    main()
