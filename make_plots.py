"""Render every verified benchmark model to SVG (and PNG for a quick look)."""
import glob
import json
import os
import subprocess
import sys

sys.path.insert(0, "/home/stefan/testing/z3route")
import polyroute as pr

BENCH = sys.argv[1] if len(sys.argv) > 1 else "/tmp/bench2"
OUT = sys.argv[2] if len(sys.argv) > 2 else "/home/stefan/testing/z3route/results"
os.makedirs(OUT, exist_ok=True)

made = []
for mf in sorted(glob.glob(os.path.join(BENCH, "models", "*.model"))):
    key = os.path.basename(mf)[:-6]
    rf = os.path.join(BENCH, "runs", key + ".json")
    if not os.path.exists(rf):
        continue
    r = json.load(open(rf))
    if r.get("status") != "sat" or not r.get("verified"):
        continue
    if r.get("layout") == "bus":
        lay = pr.bus_layout(r["nets"], int(r.get("pitch", 8)))
    else:
        lay = pr.ported_layout(r["nets"], 0, 0, 1, int(r.get("pitch", 2)))
    inst = pr.layout_to_json(lay, r["n_seg"], name=key)
    ip = os.path.join(OUT, key + ".json")
    json.dump(inst, open(ip, "w"), indent=1)
    svg = os.path.join(OUT, key + ".svg")
    title = "%s, %s, n_seg=%d" % (r["inst"], r["solver"], r["n_seg"])
    rc = subprocess.run([sys.executable, "plot_poly.py", "layout", ip, mf, svg, title],
                        capture_output=True, text=True, cwd="/home/stefan/testing/z3route")
    if rc.returncode:
        print("plot failed", key, rc.stderr[-200:])
        continue
    subprocess.run(["convert", "-density", "100", svg, os.path.join(OUT, key + ".png")],
                   capture_output=True)
    made.append(key)
    print("plotted", key, "area", r["metrics"].get("net0_area"), "neck", r["metrics"].get("net0_neck"))
print("%d plots in %s" % (len(made), OUT))
