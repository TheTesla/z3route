"""Place and route a whole KiCad board in one go, and let KiCad check it.

  python experiments/kicad_auto.py board.kicad_pcb --out result [--minutes 60]

Connectors, mounting holes and locked parts stay; all other parts are placed
from scratch.  Layers filled by the area of one net stay free of tracks (planes)
if there are at least two other layers.  Rounds of placement and routing
with growing distances until everything is connected or the time is over; the
best board is kept.  Not a proof of anything: "partial" means not found.
"""
import argparse
import json
import os
import subprocess
import sys
import time

from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize, unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kicad_io as kio

SPACING = [(1.0, 0.2), (0.5, 0.2), (1.0, 0.5), (0.0, 0.25), (0.0, 0.1)]      # room around parts with many pads, distance of the parts


def signal_layers(board):
    """Copper layers for tracks: an inner layer mostly filled with ground (the area net with the most pads) is a plane.
    Layers for supplies stay open for tracks; their nets are then routed, too."""
    area = max((p.area for p in polygonize(unary_union([LineString(e) for e in board.edges]))), default=0)
    pads = {}
    for i in board.items:
        if i.kind == "pad" and any(z.net == i.net for z in board.zones):
            pads[i.net] = pads.get(i.net, 0) + 1
    ground = max(pads, key=pads.get, default=None)
    plane = {l for l in board.copper[1:-1] if sum(Polygon(z.pts).area for z in board.zones if l in z.layers and z.net == ground) > 0.6 * area}
    return [l for l in board.copper if l not in plane]


def run(script, *args):
    t = time.perf_counter()
    r = subprocess.run([sys.executable, os.path.join(HERE, script), *map(str, args)], capture_output=True, text=True)
    last = (r.stdout.strip().splitlines() or ["{}"])[-1]
    try:
        res = json.loads(last)
    except ValueError:
        res = {}
    if not res:
        res = {"result": "error", "message": (r.stderr.strip().splitlines() or ["?"])[-1]}
    return res, round(time.perf_counter() - t, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pcb")
    ap.add_argument("--out", required=True, help="path without extension")
    ap.add_argument("--layers", help="layers for tracks; default: all but the planes")
    ap.add_argument("--grid", type=float, default=0.1)
    ap.add_argument("--minutes", type=float, default=60, help="for everything together")
    ap.add_argument("--place", type=float, default=60, help="seconds for one placement")
    ap.add_argument("--route", type=float, default=500, help="seconds for one routing")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 1) // 4))
    ap.add_argument("--no-drc", action="store_true", help="without the check by KiCad")
    a = ap.parse_args()
    t0, best, log = time.perf_counter(), None, []
    left = lambda: 60 * a.minutes - (time.perf_counter() - t0)
    layers = a.layers or ",".join(signal_layers(kio.load(a.pcb)))
    print("layers for tracks:", layers, file=sys.stderr)
    for k in range(100):
        if k and left() < a.place + 120:
            break
        roomy, gap = SPACING[k % len(SPACING)]
        put, t = run("kicad_place.py", a.pcb, "--fresh", "--seconds", a.place, "--jobs", a.jobs, "--grid", a.grid, "--roomy", roomy, "--gap", gap, "--seed", k + 1, "--out", a.out + "_placed")
        log.append({"roomy": roomy, "gap": gap, "place_s": t, "placed": put.get("result"), "estimate_mm": put.get("estimate_after")})
        if put.get("result") == "ok":
            tmp = a.out + "_try"
            res, t = run("board_engine.py", a.out + "_placed.kicad_pcb", "--layers", layers, "--use-planes", "--grid", a.grid, "--jobs", 1, "--timeout", max(60, min(a.route, left() - 60)), "--seed", k + 1, "--out", tmp)
            missing = len(res.get("missing", [])) if res.get("result") in ("sat", "partial") else None
            log[-1].update(route_s=t, result=res.get("result"), open=missing, vias=res.get("vias"), track_mm=res.get("track_mm"))
            if missing is not None and (best is None or (missing, res["track_mm"]) < best[:2]):
                best = missing, res["track_mm"]
                for ext in (".kicad_pcb", ".kicad_pro", ".svg"):
                    if os.path.exists(tmp + ext):
                        os.replace(tmp + ext, a.out + ext)
        print(json.dumps(log[-1]), file=sys.stderr, flush=True)
        if best and not best[0]:
            break
    out = {"result": "error" if best is None else "partial" if best[0] else "sat", "open": best and best[0], "layers": layers, "rounds": log}
    if best and not a.no_drc:
        import kicad_drc
        d = kicad_drc.drc(a.out + ".kicad_pcb")
        out["kicad"] = {"unconnected": d["unconnected"], "errors": dict(d["errors"])}
    out["minutes"] = round((time.perf_counter() - t0) / 60, 1)
    with open(a.out + ".json", "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out))


if __name__ == "__main__":
    main()
