"""SVG rendering for polyroute: solved layouts and benchmark charts.

    python plot_poly.py layout INSTANCE.json MODEL.txt OUT.svg [--title T]
    python plot_poly.py perf   RESULTS.json  OUT.svg

Layout mode draws the copper of every net as a filled even-odd path (so
islands read as cut-outs), pads as squares, vias as crossed circles and one
panel per layer. Performance mode draws a log-scale bar chart of one
results-JSON (produced by bench_polyroute.py), coloured by outcome.
"""

import json
import math
import sys

SCALE = 9
PAD = 26
GAP = 40
COLORS = ["#c0392b", "#2471a3", "#1e8449", "#7d3c98", "#b9770e", "#117a65",
          "#a93226", "#2874a6", "#229954", "#884ea0", "#d68910", "#148f77"]


def _load_model(path, names):
    from polyroute import parse_model_text
    return parse_model_text(open(path).read(), names)


def model_file_ok(path):
    """A model file must contain one define-fun per line; single-line files
    lose all but the first assignment in the line-based parser."""
    txt = open(path).read()
    return txt.count("define-fun") <= txt.count("\n") + 1


def _contour(sol, tag, n, W=8):
    from polyroute import sgn8
    pts = []
    for k in range(n):
        try:
            pts.append((sgn8(sol["p%s_%d_x" % (tag, k)], W),
                        sgn8(sol["p%s_%d_y" % (tag, k)], W)))
        except KeyError:
            return None
    return pts


def model_width(sol):
    """Coordinate bit width used by the model: patterns >= 2**15 can only be
    unsigned 16-bit lattice coordinates."""
    m = max(sol.values()) if sol else 0
    return 16 if m > 32767 else 8


def plot_layout(inst, sol, out, title=""):
    from polyroute import layout_from_json
    lay, seg, hole_seg, _ = layout_from_json(inst)
    W = model_width(sol)
    layers = sorted({l for n in lay.nets for l in n.layers})
    x0, x1 = lay.xlim
    y0, y1 = lay.ylim
    w = (x1 - x0) * SCALE + 2 * PAD
    h = (y1 - y0) * SCALE + 2 * PAD + 30
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d">'
             % (w * len(layers) + GAP * (len(layers) - 1), h),
             '<defs><style>.t{font:13px sans-serif}.s{font:11px sans-serif;fill:#666}'
             '.b{font:15px sans-serif;font-weight:bold}</style></defs>']
    for li, layer in enumerate(layers):
        ox = li * (w + GAP)
        parts.append('<g transform="translate(%d,0)">' % ox)
        parts.append('<rect width="%d" height="%d" fill="#fbfbf8"/>' % (w, h))
        parts.append('<text class="b" x="%d" y="20">layer %d%s</text>'
                     % (PAD, layer, "  " + title if title else ""))
        # board + 10 unit grid
        bx, by = PAD - x0 * SCALE, PAD - y0 * SCALE
        parts.append('<rect x="%d" y="%d" width="%d" height="%d" fill="#f4f1e8" stroke="#333"/>'
                     % (bx, by, (x1 - x0) * SCALE, (y1 - y0) * SCALE))
        for gx in range(int(math.ceil(x0 / 10.0)) * 10, x1 + 1, 10):
            parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#e6e2d6"/>'
                         % (PAD + (gx - x0) * SCALE, PAD, PAD + (gx - x0) * SCALE, by + (y1 - y0) * SCALE))
        for gy in range(int(math.ceil(y0 / 10.0)) * 10, y1 + 1, 10):
            parts.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#e6e2d6"/>'
                         % (PAD, PAD + (gy - y0) * SCALE, bx + (x1 - x0) * SCALE, PAD + (gy - y0) * SCALE))
        for i, net in enumerate(lay.nets):
            if layer not in net.layers:
                continue
            d = []
            for c in range(1 + net.holes):
                tag = "%dh%d" % (i, c - 1) if c else "%d" % i
                pts = _contour(sol, tag, hole_seg if c else seg, W)
                if not pts:
                    continue
                d.append("M " + " L ".join("%.1f,%.1f" % (PAD + (x - x0) * SCALE,
                                                          PAD + (y - y0) * SCALE) for x, y in pts) + " Z")
            if d:
                parts.append('<path d="%s" fill="%s" fill-rule="evenodd" fill-opacity="0.55" '
                             'stroke="%s" stroke-width="1.2" stroke-linejoin="round"/>'
                             % (" ".join(d), COLORS[i % len(COLORS)], COLORS[i % len(COLORS)]))
        for i, net in enumerate(lay.nets):
            if layer not in net.layers:
                continue
            pads = lay.resolved_pads(i, _sel(sol, net, i))
            for pad in pads:
                x = PAD + (pad.x - x0) * SCALE
                y = PAD + (pad.y - y0) * SCALE
                if pad.r == 0:
                    parts.append('<circle cx="%.1f" cy="%.1f" r="2.4" fill="#111"/>'
                                 % (x, y))
                    parts.append('<path d="M %.1f %.1f L %.1f %.1f M %.1f %.1f L %.1f %.1f" '
                                 'stroke="#111" stroke-width="1"/>'
                                 % (x - 5, y, x + 5, y, x, y - 5, x, y + 5))
                    continue
                s = pad.r * SCALE
                if len(net.layers) > 1:
                    parts.append('<circle cx="%.1f" cy="%.1f" r="%.1f" fill="#fff" stroke="#111"/>'
                                 % (x, y, max(4, s)))
                    parts.append('<path d="M %.1f %.1f L %.1f %.1f M %.1f %.1f L %.1f %.1f" '
                                 'stroke="#111" stroke-width="1.4"/>'
                                 % (x - s, y, x + s, y, x, y - s, x, y + s))
                else:
                    parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" '
                                 'fill="#fff" stroke="#111" stroke-width="1.6"/>'
                                 % (x - s, y - s, 2 * s, 2 * s))
            if pads:
                p0 = pads[0]
                parts.append('<text class="s" x="%.1f" y="%.1f">%s</text>'
                             % (PAD + (p0.x - x0) * SCALE + 6, PAD + (p0.y - y0) * SCALE - 6, net.name))
        parts.append('</g>')
    parts.append('</svg>')
    with open(out, "w") as f:
        f.write("\n".join(parts))
    return out


def _sel(sol, net, idx=0):
    from polyroute import PinRef
    return {(idx, p.cls): sol.get("s%d_%s" % (idx, p.cls), 0)
            for p in net.pads if isinstance(p, PinRef)}


def plot_perf(results, out, title="solve time"):
    """Log-scale bar chart; one bar per run, grouped by instance."""
    runs = [r for r in results["runs"]]
    runs.sort(key=lambda r: (r["inst"], r["solver"], r["n_seg"]))
    if not runs:
        return None
    W, H = 1000, 460
    left, bottom, top = 130, 110, 40
    times = [max(r.get("solve_s") or 0.05, 0.05) for r in runs]
    lo, hi = 0.05, max(300.0, max(times))
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d">' % (W, H),
             '<defs><style>.t{font:12px sans-serif}.h{font:14px sans-serif;font-weight:bold}'
             '.ax{stroke:#333;stroke-width:1}</style></defs>',
             '<rect width="%d" height="%d" fill="#fbfbf8"/>' % (W, H),
             '<text class="h" x="%d" y="24">%s (log scale, seconds, timeout = hatched)</text>'
             % (left, title)]
    bw = (W - left - 40) / max(1, len(runs))
    for dec in (0.1, 1, 10, 100, 300):
        if not (lo <= dec <= hi):
            continue
        y = H - bottom - (math.log10(dec) - math.log10(lo)) / (math.log10(hi) - math.log10(lo)) * (H - bottom - top)
        parts.append('<line class="ax" x1="%d" y1="%.1f" x2="%d" y2="%.1f" stroke="#ddd"/>' % (left, y, W - 40, y))
        parts.append('<text class="t" x="%d" y="%.1f" text-anchor="end">%gs</text>' % (left - 6, y + 4, dec))
    for i, r in enumerate(runs):
        t = max(r.get("solve_s") or 0.05, 0.05)
        y = H - bottom - (math.log10(t) - math.log10(lo)) / (math.log10(hi) - math.log10(lo)) * (H - bottom - top)
        x = left + i * bw + 2
        st = r.get("status")
        fill = {"sat": "#1e8449", "sat_unverified": "#b9770e", "unsat": "#c0392b"}.get(st, "#95a5a6")
        parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" stroke="#333" '
                     'stroke-width="0.8"%s/>'
                     % (x, y, bw - 5, H - bottom - y, fill,
                        ' fill-opacity="0.35" stroke-dasharray="3,2"' if st not in ("sat", "unsat") else ""))
        parts.append('<text class="t" x="%.1f" y="%.1f" transform="rotate(-90 %.1f %.1f)" '
                     'text-anchor="end">%s</text>'
                     % (x + 4, H - bottom + 8, x + 4, H - bottom + 8,
                        "%s %s n%d/%d" % (r["inst"], r["solver"], r.get("n_nets", 0), r.get("n_seg", 0))))
        if t < 300:
            parts.append('<text class="t" x="%.1f" y="%.1f" text-anchor="middle">%s</text>'
                         % (x + bw / 2 - 2, y - 4, ("%.2f" % t) if t < 10 else "%.0f" % t))
    parts.append('<line class="ax" x1="%d" y1="%d" x2="%d" y2="%d"/>' % (left, H - bottom, W - 40, H - bottom))
    parts.append('<text class="t" x="%d" y="%d">green = SAT + python-verified, red = UNSAT, '
                 'grey hatch = timeout/unknown</text>' % (left, H - 12))
    parts.append('</svg>')
    with open(out, "w") as f:
        f.write("\n".join(parts))
    return out


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "layout":
        inst = json.load(open(sys.argv[2]))
        from polyroute import layout_from_json, Problem
        lay, seg, hole_seg, _ = layout_from_json(inst)
        names = set(Problem(lay, seg, hole_seg=hole_seg).varnames())
        sol = _load_model(sys.argv[3], names)
        print(plot_layout(inst, sol, sys.argv[4], sys.argv[5] if len(sys.argv) > 5 else ""))
    elif mode == "perf":
        results = json.load(open(sys.argv[2]))
        print(plot_perf(results, sys.argv[3]))
