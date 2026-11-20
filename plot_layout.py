# Plot a solved routing layout (trace model or contour model) to SVG/PNG.
#
# Usage:
#   python plot_layout.py traces  /tmp/traces_stp.json            [out.svg]
#   python plot_layout.py contour <n_routes> <n_seg> <model.txt>  [out.svg]
#
# For the contour model the model.txt contains "key=value" lines produced by
# extract_contour_model.py; if no model file is given, a demo layout from the
# last verified STP model is drawn.
#
# SVG is written manually (no matplotlib dependency required); if matplotlib is
# available a PNG is rendered as well.

import sys
import json

BOARD_W, BOARD_H = 80, 64   # matches coord limit of the trace model


def plot_traces(traces, out_svg):
    colors = ["#e41a1c", "#377eb8", "#4daf4a", "#984ea3", "#ff7f00",
              "#a65628", "#f781bf", "#999999", "#66c2a5", "#fc8d62",
              "#8da0cb", "#e78ac3", "#a6d854", "#ffd92f", "#e5c494", "#b3b3b3",
              "#1b9e77", "#d95f02"]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{BOARD_W*10+40}" height="{BOARD_H*10+40}" '
             f'viewBox="0 0 {BOARD_W*10+40} {BOARD_H*10+40}">']
    parts.append(f'<rect x="0" y="0" width="{BOARD_W*10+40}" height="{BOARD_H*10+40}" fill="white"/>')
    parts.append(f'<rect x="20" y="20" width="{BOARD_W*10}" height="{BOARD_H*10}" fill="none" stroke="black"/>')
    # grid
    for gx in range(0, BOARD_W + 1, 10):
        parts.append(f'<line x1="{20+gx*10}" y1="20" x2="{20+gx*10}" y2="{20+BOARD_H*10}" stroke="#eee"/>')
    for gy in range(0, BOARD_H + 1, 10):
        parts.append(f'<line x1="20" y1="{20+gy*10}" x2="{20+BOARD_W*10}" y2="{20+gy*10}" stroke="#eee"/>')
    names = list(traces.keys())
    for idx, name in enumerate(sorted(names)):
        pts = traces[name]
        c = colors[idx % len(colors)]
        poly = " ".join(f"{20+int(round(x))*10},{20+int(round(y))*10}" for x, y in pts)
        parts.append(f'<polyline points="{poly}" fill="none" stroke="{c}" stroke-width="4" '
                     f'stroke-linejoin="round"/>')
        for x, y in pts:
            parts.append(f'<circle cx="{20+int(round(x))*10}" cy="{20+int(round(y))*10}" r="5" fill="{c}"/>')
        lx, ly = pts[0]
        parts.append(f'<text x="{20+int(round(lx))*10+8}" y="{20+int(round(ly))*10-8}" '
                     f'font-size="12" font-family="sans-serif" fill="{c}">{name}</text>')
    parts.append("</svg>")
    with open(out_svg, "w") as f:
        f.write("\n".join(parts))
    print(f"wrote {out_svg}")


def plot_contour_model(model, n_routes, n_seg, out_svg):
    colors = ["#e41a1c", "#377eb8", "#4daf4a", "#984ea3", "#ff7f00",
              "#a65628", "#f781bf", "#999999"]
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{BOARD_W*10+40}" height="{BOARD_H*10+40}" '
             f'viewBox="0 0 {BOARD_W*10+40} {BOARD_H*10+40}">']
    parts.append(f'<rect x="0" y="0" width="{BOARD_W*10+40}" height="{BOARD_H*10+40}" fill="white"/>')
    parts.append(f'<rect x="20" y="20" width="{BOARD_W*10}" height="{BOARD_H*10}" fill="none" stroke="black"/>')
    for gx in range(0, BOARD_W + 1, 10):
        parts.append(f'<line x1="{20+gx*10}" y1="20" x2="{20+gx*10}" y2="{20+BOARD_H*10}" stroke="#eee"/>')
    for gy in range(0, BOARD_H + 1, 10):
        parts.append(f'<line x1="20" y1="{20+gy*10}" x2="{20+BOARD_W*10}" y2="{20+gy*10}" stroke="#eee"/>')
    for i in range(n_routes):
        pts = [(int(model[f"p{i}_{k}_x"]), int(model[f"p{i}_{k}_y"])) for k in range(n_seg)]
        c = colors[i % len(colors)]
        poly = " ".join(f"{20+x*10},{20+y*10}" for x, y in pts)
        parts.append(f'<polygon points="{poly}" fill="{c}22" stroke="{c}" stroke-width="3" '
                     f'stroke-linejoin="round"/>')
        for x, y in pts:
            parts.append(f'<circle cx="{20+x*10}" cy="{20+y*10}" r="4" fill="{c}"/>')
        # pads
        if i == 0:
            pass
        padA = (1, 2 * (n_routes - i))
        padB = (2 * (10 + i), 2 * 20)
        for px, py in (padA, padB):
            parts.append(f'<rect x="{20+px*10-6}" y="{20+py*10-6}" width="12" height="12" '
                         f'fill="{c}" stroke="black" stroke-width="1"/>')
            parts.append(f'<text x="{20+px*10+8}" y="{20+py*10+4}" font-size="11" '
                         f'font-family="sans-serif" fill="{c}">R{i}-pad</text>')
    parts.append("</svg>")
    with open(out_svg, "w") as f:
        f.write("\n".join(parts))
    print(f"wrote {out_svg}")


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "traces":
        with open(sys.argv[2]) as f:
            sol = json.load(f)
        # regroup: keys are x_VCC_00 etc.
        names = sorted({k.split("_")[1] for k in sol})
        n = max(int(k.split("_")[2]) for k in sol) + 1
        traces = {}
        for name in names:
            traces[name] = [(sol[f"x_{name}_{i:02d}"], sol[f"y_{name}_{i:02d}"]) for i in range(n)]
        out = sys.argv[3] if len(sys.argv) > 3 else "/tmp/layout_traces.svg"
        plot_traces(traces, out)
    elif mode == "contour":
        # demo model from the verified 1-route run + optional real model file
        n_routes = int(sys.argv[2])
        n_seg = int(sys.argv[3])
        if len(sys.argv) > 4 and sys.argv[4] != "demo":
            model = {}
            with open(sys.argv[4]) as f:
                for line in f:
                    if "=" in line:
                        k, v = line.split("=", 1)
                        model[k.strip()] = int(v.strip())
        else:
            # demo: verified 1-route n_seg=10 contour
            model = {}
            demo = [(20, 0), (49, 29), (49, 46), (40, 55), (31, 55),
                    (20, 44), (20, 22), (0, 2), (0, 1), (1, 0)]
            for k, (x, y) in enumerate(demo):
                model[f"p0_{k}_x"] = x
                model[f"p0_{k}_y"] = y
        out = sys.argv[5] if len(sys.argv) > 5 else "/tmp/layout_contour.svg"
        plot_contour_model(model, n_routes, n_seg, out)
