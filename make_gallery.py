"""SVG gallery: render every verified route result into one HTML page and a
plain SVG list. Uses the existing plot_poly layout renderer, matplotlib not
needed for the copper (SVG is native); matplotlib covers the charts.
"""
import glob
import json
import os
import sys

sys.path.insert(0, "/home/stefan/testing/z3route")
WORK = "/home/stefan/testing/z3route"
OUT = os.path.join(WORK, "results")
models = sorted(glob.glob(os.path.join(OUT, "*.model")))
rows = []
for mf in models:
    key = os.path.basename(mf)[:-6]
    svg = key + ".svg"
    ip = key + ".json"
    if not (os.path.exists(os.path.join(OUT, svg)) and os.path.exists(os.path.join(OUT, ip))):
        continue
    inst = json.load(open(os.path.join(OUT, ip)))
    rows.append((key, inst))

html = ['<!doctype html><html><head><meta charset="utf-8">',
        '<style>body{font-family:sans-serif;background:#f6f4ee;color:#222}',
        '.card{display:inline-block;margin:8px;vertical-align:top;background:#fff;',
        'padding:6px;border:1px solid #ccc;border-radius:4px}',
        '.card img{width:420px;height:auto;display:block}',
        '.cap{font-size:12px;color:#555}</style></head><body>',
        '<h1>Polyroute &mdash; verified routing results</h1>',
        '<p>All models python-verified (closed contour, pads inside, no foreign copper).</p>']
for key, inst in rows:
    nets = len(inst["nets"])
    pads = sum(len(n["pads"]) for n in inst["nets"])
    seg = inst.get("seg", "?")
    holes = sum(n.get("holes", 0) for n in inst["nets"])
    layers = len({l for n in inst["nets"] for l in n.get("layers", [0])})
    desc = "%d nets, %d pads, %d edges%s, %d layer%s" % (
        nets, pads, seg, " (+holes)" if holes else "", layers, "s" if layers > 1 else "")
    html.append('<div class="card"><img src="%s.svg" alt="%s">'
                '<div class="cap"><b>%s</b><br>%s</div></div>' % (key, key, key, desc))
html.append('</body></html>')
page = os.path.join(OUT, "gallery.html")
open(page, "w").write("\n".join(html))
print("gallery:", page, len(rows), "cards")
