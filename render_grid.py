"""Render results/grid_centre.json into results/grid_centre.html (bars, log scale)."""
import json
import sys

data = json.load(open("/home/stefan/testing/z3route/results/grid_centre.json"))
TIMEOUT = 900
nets = [2, 3, 5]
segs = [12, 18, 24, 28]

maxT = max(max(d["solve_s"] for d in data.values()), 10)
LOGMAX = __import__("math").log10(maxT)


def fmt(t):
    if t >= TIMEOUT:
        return "timeout"
    return "%.0fs" % t if t < 100 else "%.1fmin" % (t / 60)


charts = []
oy = 0
for n in nets:
    g = ['<g transform="translate(0,%d)">' % oy,
         '<text x="8" y="16" font-size="12" font-weight="bold">%d Netze</text>' % n]
    for i, seg in enumerate(segs):
        d = data.get("n%d_s%d" % (n, seg))
        if not d:
            continue
        ok = d["status"] == "sat" and d.get("extra", {}) and d["extra"].get("verify_ok")
        color = "#4caf50" if ok else ("#e53935" if d["status"] == "timeout" else "#ffb300")
        h = 20 + 180 * (__import__("math").log10(max(d["solve_s"], 1)) / LOGMAX)
        x = 60 + i * 110
        y = 230 - h
        g.append('<rect x="%d" y="%d" width="70" height="%.0f" fill="%s" rx="3" opacity="0.85"/>' % (x, y, h, color))
        g.append('<text x="%d" y="%d" text-anchor="middle" font-size="11">%s</text>' % (x + 35, y - 5, fmt(d["solve_s"])))
        g.append('<text x="%d" y="244" text-anchor="middle" font-size="10" opacity="0.7">%d Kanten</text>' % (x + 35, seg))
        g.append('<text x="%d" y="%d" text-anchor="middle" font-size="10" fill="#fff" opacity="0.9">%s</text>'
                 % (x + 35, y + 13, "SAT✓" if ok else d["status"]))
    g.append('<line x1="50" y1="230" x2="500" y2="230" stroke="#555"/>')
    g.append('</g>')
    charts.append("".join(g))
    oy += 260

svg = ('<svg width="520" height="%d" xmlns="http://www.w3.org/2000/svg" '
       'font-family="sans-serif" fill="currentColor">%s</svg>' % (oy, "".join(charts)))
open("/home/stefan/testing/z3route/results/grid_centre.html", "w").write(
    "<!doctype html><meta charset='utf-8'><body style='margin:0'>" + svg + "</body>")
print("rendered", oy, "px tall")
