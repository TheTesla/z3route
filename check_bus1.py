"""Independent re-check of a one-net model - no polyroute.verify().

    python check_bus1.py [n_seg]      # default 8, artefacts results/bus1_s<seg>.*

Rebuilds the contour from the model file and checks closure, the step/bend law,
non-adjacent edge pairs and every pad with exact Fractions.
"""
import itertools
import json
import sys
from fractions import Fraction

sys.path.insert(0, "/home/stefan/testing/z3route")
from polyroute import DIRS, parse_model_text, sgn8

N = int(sys.argv[1]) if len(sys.argv) > 1 else 8
inst = json.load(open("results/bus1_s%d.json" % N))
sol = parse_model_text(open("results/bus1_s%d.model" % N).read(),
                       [n % (k, c) for k in range(N) for n, c in (("p0_%d_%s", "x"), ("p0_%d_%s", "y"))]
                       + ["d0_%d" % k for k in range(N)] + ["l0_%d" % k for k in range(N)])
pts = [(sgn8(sol["p0_%d_x" % k]), sgn8(sol["p0_%d_y" % k])) for k in range(N)]
dr = [sol["d0_%d" % k] & 7 for k in range(N)]
lv = [sgn8(sol["l0_%d" % k]) for k in range(N)]


def pnpoly(px, py, poly):
    inside = False
    for i in range(len(poly)):
        (xi, yi), (xj, yj) = poly[i], poly[(i + 1) % len(poly)]
        if (yi > py) != (yj > py) and px < Fraction((xj - xi) * (py - yi), (yj - yi)) + xi:
            inside = not inside
    return inside


def orient(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def on_seg(a, b, p):
    return (min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
            and min(a[1], b[1]) <= p[1] <= max(a[1], b[1]))


bad = []
steps = [(abs(lv[k]) * DIRS[dr[k]][0], abs(lv[k]) * DIRS[dr[k]][1]) for k in range(N)]
sx, sy = sum(s[0] for s in steps), sum(s[1] for s in steps)
for k in range(N):
    nxt = pts[(k + 1) % N]
    if (nxt[0] - pts[k][0], nxt[1] - pts[k][1]) != steps[k]:
        bad.append("edge %d breaks the step law" % k)
    if dr[(k + 1) % N] != (dr[k] + (1 if lv[k] > 0 else -1)) % 8:   # directions live mod 8
        bad.append("edge %d breaks the bend law" % k)
if (sx, sy) != (0, 0):
    bad.append("not closed: %s" % ((sx, sy),))
for k, m in itertools.combinations(range(N), 2):
    if (m + 1) % N == k or (k + 1) % N == m:
        continue
    a0, a1, p = pts[k], pts[(k + 1) % N], pts[m]
    if orient(a0, a1, p) == 0 and on_seg(a0, a1, p):
        bad.append("edges %d/%d touch" % (k, m))
for net in inst["nets"]:
    for pad in net["pads"]:
        if not pnpoly(pad["x"], pad["y"], pts):
            bad.append("pad (%d,%d) outside" % (pad["x"], pad["y"]))

area = abs(sum(pts[k][0] * pts[(k + 1) % N][1] - pts[(k + 1) % N][0] * pts[k][1]
               for k in range(N))) / 2.0
print("area %.1f  pads %d" % (area, sum(len(n["pads"]) for n in inst["nets"])))
print("RESULT:", "PROBLEM: " + "; ".join(bad) if bad else "OK")
sys.exit(1 if bad else 0)
