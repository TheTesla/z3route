"""Matplotlib charts for the polyroute benchmarks.

    python plot_bench.py [OUTDIR]     # default results/charts

Reads the measured numbers from BENCH_DATA below (the same values that
BENCH_POLY.md reports) and writes four charts plus one overview figure:

  scaling_nets.png    solve time vs net count, bus layout, 8 edges, log scale
  scaling_seg.png     solve time vs edge count, 1 and 2 nets, log scale
  channels.png        with vs without per-net channels, before/after encoding
  features.png        the showcase instances (branch, pour, cross, ...)

Every bar is annotated; timeouts show as hatched bars at the timeout height.
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "results", "charts")
os.makedirs(OUT, exist_ok=True)

# ---- measured data (BENCH_POLY.md) -----------------------------------------
# solve seconds; None = timeout at the stated window
BUS8 = {1: 0.3, 2: 5.4, 3: 49.5, 5: 105.0, 18: 1434.7}
BUS10 = {1: 6.0, 2: 20.5, 3: 78.6, 5: None}
BUS18 = {1: 5.7, 2: None}
BUS28 = {1: 6.3, 2: None}
SEG2 = {8: 5.4, 10: 20.5, 12: 55.1, 16: 130.6}
SEG1 = {8: 0.3, 10: 6.0, 12: 16.7, 16: 10.0, 18: 5.7, 28: 6.3}
SEG3 = {8: 49.5, 10: 78.6, 12: None, 18: None, 28: None}
CHANNELS = {  # net_boxes=3, final encoding
    "5 nets, seg 8": (105.0, 1.2),
    "5 nets, seg 10": (None, 2.0),
    "18 nets, seg 8": (1434.7, 42.3),
    "18 nets, seg 10": (None, None),
}
ENCODE = {  # 2 nets, seg 8: the three encoding generations
    "core + ring bug": 232.1,
    "axis predicate": 34.7,
    "symmetry + mul-free": 5.4,
}
FEATURES = {
    "branch\n1 net, 3 pads, 18": 45.1,
    "pour\n1 net, 5 pads, 20": 106.4,
    "cross 2 layers\n2 nets, 14": 23.4,
    "bus 5 nets\n8, channels": 1.2,
    "bus 18 nets\n8, channels": 42.3,
    "staggered 2\n18, channels": 3.4,
}
TIMEOUT_540 = 540.0

GREEN, RED, GREY, BLUE = "#1e8449", "#c0392b", "#95a5a6", "#2471a3"


def bars(ax, labels, values, timeout=None, unit="s"):
    xs = np.arange(len(labels))
    ys, colors, hatch = [], [], []
    for v in values:
        if v is None:
            ys.append(timeout or TIMEOUT_540)
            colors.append(GREY)
            hatch.append("///")
        else:
            ys.append(max(v, 0.02))
            colors.append(GREEN)
            hatch.append("")
    b = ax.bar(xs, ys, color=colors, edgecolor="#333", linewidth=0.8)
    for rect, h in zip(b, hatch):
        rect.set_hatch(h)
    ax.set_yscale("log")
    ax.set_ylabel("solve time (s, log)" if unit == "s" else unit)
    ax.set_xticks(xs)
    ax.set_xticklabels(labels)
    for x, v in zip(xs, values):
        txt = "> %ds" % int(timeout or TIMEOUT_540) if v is None else (
            "%.1f s" % v if v < 100 else "%.0f s" % v)
        ax.annotate(txt, (x, ys[list(xs).index(x)]), ha="center", va="bottom",
                    fontsize=8, rotation=0)
    ax.set_ylim(top=(timeout or TIMEOUT_540) * 2.5 if any(v is None for v in values)
                else max(values) * 8)


def save(fig, name):
    p = os.path.join(OUT, name)
    fig.tight_layout()
    fig.savefig(p, dpi=110)
    plt.close(fig)
    print("wrote", p)


# 1. scaling with net count ---------------------------------------------------
fig, ax = plt.subplots(figsize=(7.5, 4.2))
for data, label, color in ((BUS8, "8 edges", GREEN), (BUS10, "10 edges", BLUE),
                           (BUS18, "18 edges", "#b9770e")):
    ns = sorted(data)
    xs = [n for n in ns if data[n] is not None]
    ys = [data[n] for n in xs]
    ax.plot(xs, ys, "o-", label=label, color=color)
    for x, y in zip(xs, ys):
        ax.annotate("%.1f" % y if y < 100 else "%.0f" % y, (x, y),
                    textcoords="offset points", xytext=(4, 4), fontsize=7)
    for n in ns:
        if data[n] is None and n not in xs:
            ax.annotate("timeout", (n, 1500), fontsize=7, color=GREY,
                        ha="center", rotation=90)
ax.set_xscale("log")
ax.set_yscale("log")
ax.set_xticks(ns := sorted(BUS8))
ax.set_xticklabels([str(n) for n in ns])
ax.set_xlabel("nets")
ax.set_ylabel("solve time (s, log)")
ax.set_title("bus layout, STP: scaling with net count")
ax.grid(True, which="both", alpha=0.3)
ax.legend()
save(fig, "scaling_nets.png")

# 2. scaling with edge count --------------------------------------------------
fig, axes = plt.subplots(1, 3, figsize=(11, 3.8), sharey=True)
for ax, data, title in ((axes[0], SEG1, "1 net"), (axes[1], SEG2, "2 nets"),
                        (axes[2], SEG3, "3 nets")):
    bars(ax, [str(k) for k in data], list(data.values()), timeout=900)
    ax.set_title(title)
    ax.set_xlabel("edges per contour")
axes[0].set_ylabel("solve time (s, log)")
fig.suptitle("bus layout, STP: scaling with edge count (hatched = timeout)")
save(fig, "scaling_seg.png")

# 3. channels -----------------------------------------------------------------
fig, ax = plt.subplots(figsize=(7.5, 4.2))
labels = list(CHANNELS)
without = [CHANNELS[k][0] for k in labels]
with_ = [CHANNELS[k][1] for k in labels]
xs = np.arange(len(labels))
w = 0.38
bars(ax, labels, without, timeout=600)
b2 = ax.bar(xs + w, [v if v else 600 for v in with_], width=w, color=BLUE,
            edgecolor="#333", linewidth=0.8)
for rect, v in zip(b2, with_):
    if v:
        rect.set_hatch("")
        ax.annotate("%.1f s" % v, (rect.get_x() + rect.get_width() / 2, v),
                    ha="center", va="bottom", fontsize=8)
    else:
        rect.set_hatch("xx")
        rect.set_color("#e74c3c")
        ax.annotate("UNSAT", (rect.get_x() + rect.get_width() / 2, 600),
                    ha="center", va="bottom", fontsize=8, color=RED)
ax.set_yscale("log")
ax.set_ylabel("solve time (s, log)")
ax.set_title("per-net channels (net_boxes=3): before vs after")
ax.set_ylim(top=2500)
save(fig, "channels.png")

# 4. encoding history ---------------------------------------------------------
fig, ax = plt.subplots(figsize=(6.5, 3.8))
bars(ax, list(ENCODE), list(ENCODE.values()), timeout=None)
ax.set_title("2 nets, 8 edges: encoding history (232 s -> 5.4 s, 43x)")
save(fig, "encoding.png")

# 5. features -----------------------------------------------------------------
fig, ax = plt.subplots(figsize=(9.5, 4.6))
bars(ax, list(FEATURES), list(FEATURES.values()))
ax.set_title("showcase instances, verified (STP)")
ax.tick_params(axis="x", labelsize=8, rotation=12)
save(fig, "features.png")

# overview --------------------------------------------------------------------
fig, axes = plt.subplots(2, 2, figsize=(12, 8))
bars(axes[0][0], [str(k) for k in SEG1], list(SEG1.values()), timeout=900)
axes[0][0].set_title("1 net vs edges")
axes[0][0].set_xlabel("edges")
bars(axes[0][1], ["%d nets" % k for k in BUS8], list(BUS8.values()))
axes[0][1].set_title("8 edges vs nets")
bars(axes[1][0], [l.replace("\n", " ") for l in ENCODE], list(ENCODE.values()))
axes[1][0].set_title("encoding history, 2 nets")
bars(axes[1][1], [l.split("\n")[0] for l in FEATURES], list(FEATURES.values()))
axes[1][1].set_title("showcases")
axes[1][1].tick_params(axis="x", labelsize=7, rotation=12)
fig.suptitle("polyroute benchmarks (STP, verified SATs only)")
save(fig, "overview.png")

print("charts in %s" % OUT)
