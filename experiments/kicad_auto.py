"""Place and route a whole KiCad board in one go, and let KiCad check it.

  python experiments/kicad_auto.py board.kicad_pcb --out result [--minutes 60]

Connectors, mounting holes and locked parts stay; all other parts are placed
from scratch.  Inner layers filled with ground stay free of tracks.  Each round
places eight candidates, routes each for a short time and goes on with the best
three, until everything is connected or the time is over; the best board is kept.  Not a proof of anything: "partial" means not found.
"""
import argparse
import glob
import json
import math
import os
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize, unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kicad_io as kio

# candidates: room around parts with many pads, distance of the parts, price of parts near those with many signals
FIELD = [(1.0, 0.3, 1.0), (1.0, 0.2, 1.5), (1.0, 0.3, 1.5), (1.0, 0.2, 1.0)]
TIGHTER = [(1, 1, 1), (0.5, 0.7, 1), (0, 0.7, 0.5), (0, 0.3, 0.5)]      # factors for boards where this finds no room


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


def choose_grid(board, finest=0.08):
    """Routing grid in mm that wastes the least room: distance of two tracks, and of a track and a via, rounded up to
    the grid; between the balls of a grid array as many tracks as without a grid.  Of equal ones the coarsest."""
    pads, nets = [i for i in board.items if i.kind == "pad"], {}
    for i in pads:
        if i.net:
            nets[i.net] = nets.get(i.net, 0) + 1
    rules = {}
    for n, c in nets.items():
        if c > 1:
            r = board.rules.of(n)
            k = r["width"], r["clearance"], r["via"]
            rules[k] = rules.get(k, 0) + 1
    if not rules:
        return 0.1
    parts, balls = {}, []
    for i in pads:
        parts.setdefault(i.name.rpartition(".")[0], []).append(i)
    for ps in parts.values():
        if len(ps) < 60 or any(i.drill for i in ps):
            continue
        xs, ys = [{round(i.centre[k], 3) for i in ps} for k in (0, 1)]
        if len(xs) * len(ys) > 2.5 * len(ps):                # pads along the sides only
            continue
        pitch = min(math.dist(ps[0].centre, i.centre) for i in ps[1:])
        balls.append((pitch, 2 * statistics.median(i.r for i in ps if len(i.pts) == 1) if any(len(i.pts) == 1 for i in ps) else pitch / 2, len(ps)))
    slim = {}
    for i in pads:                                           # a pad may consist of several pieces
        if i.net:
            slim[i.name] = max(slim.get(i.name, 0), min(max(p[k] for p in i.pts) - min(p[k] for p in i.pts) + 2 * i.r for k in (0, 1)))
    slim = min(slim.values())
    top = max(finest, min(0.25, slim))                       # every pad should have a grid point
    pick = [p / k for p, _, _ in balls for k in range(1, 40)] + [(w + c) / k for w, c, _ in rules for k in range(1, 9)] + [0.1, 0.125, 0.2]
    up = lambda d, g: math.ceil(d / g - 1e-4) * g / d

    def waste(g):
        t = sum(m * (up(w + c, g) + 0.5 * up(w / 2 + c + v / 2, g)) for (w, c, v), m in rules.items()) / (1.5 * sum(rules.values()))
        for p, d, m in balls:
            w, c, _ = max(rules, key=rules.get)
            fit = lambda free: int(free / (w + c) + 1e-4) if free > 0 else 0
            near = math.ceil((d / 2 + c + w / 2) / g - 1e-4) * g      # first and last track of a channel, grid lines through the balls
            on = abs(p / g - round(p / g)) < 1e-3
            have = int((p - 2 * near) / (math.ceil((w + c) / g - 1e-4) * g) + 1e-4) + 1 if on and p - 2 * near > -1e-6 else 0
            t += 0.5 * max(0, fit(p - d - c) - have)
        return t
    return round(min((g for g in set(pick) if finest <= g <= top + 1e-9), key=lambda g: (round(waste(g) * 20) - 6 * g, -g)), 9)


def run(script, *args, threads=1):
    t = time.perf_counter()
    r = subprocess.run([sys.executable, os.path.join(HERE, script), *map(str, args)], capture_output=True, text=True, env={**os.environ, "THREADS": str(threads)})
    last = (r.stdout.strip().splitlines() or ["{}"])[-1]
    try:
        res = json.loads(last)
    except ValueError:
        res = {}
    if r.returncode and "message" not in res:
        res["message"] = (r.stderr.strip().splitlines() or ["?"])[-1]
    if not res:
        res = {"result": "error", "message": (r.stderr.strip().splitlines() or ["?"])[-1]}
    res["log"] = r.stderr
    return res, round(time.perf_counter() - t, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pcb")
    ap.add_argument("--out", required=True, help="path without extension")
    ap.add_argument("--layers", help="layers for tracks; default: all but the planes")
    ap.add_argument("--grid", type=float, help="routing grid in mm; default: chosen from tracks, vias and ball grids")
    ap.add_argument("--minutes", type=float, default=60, help="for everything together")
    ap.add_argument("--place", type=float, help="seconds for one placement; default: 1/60 of the time, 10 to 60")
    ap.add_argument("--probe", type=float, help="seconds of routing to compare placements; default: 1/24 of the time, 20 to 150")
    ap.add_argument("--no-drc", action="store_true", help="without the check by KiCad")
    a = ap.parse_args()
    a.place = a.place or min(60, max(10, a.minutes))
    a.probe = a.probe or min(150, max(20, 2.5 * a.minutes))
    t0, best, log = time.perf_counter(), None, []
    left = lambda: 60 * a.minutes - (time.perf_counter() - t0)
    board = kio.load(a.pcb)
    layers, a.grid = a.layers or ",".join(signal_layers(board)), a.grid or choose_grid(board)
    print(f"layers for tracks: {layers}, grid {a.grid} mm", file=sys.stderr)
    cores, tight = os.cpu_count() or 1, [0]

    def candidate(k, tag, limit=None, stop=None, share=4):
        """Place, or with limit: route for so many seconds.  Returns the entry of the log."""
        base = f"{a.out}_{k}"
        if tag == "place":
            total = 0
            for f in TIGHTER[tight[0]:]:
                roomy, gap, quiet = (round(x * y, 3) for x, y in zip(FIELD[k % len(FIELD)], f))
                r, t = run("kicad_place.py", a.pcb, "--fresh", "--seconds", a.place, "--jobs", max(1, cores // 5), "--grid", a.grid, "--roomy", roomy, "--gap", gap, "--quiet", quiet, "--seed", k + 1, "--out", base)
                total += t
                if r.get("result") == "ok" or left() < a.place + 120:
                    tight[0] = max(tight[0], TIGHTER.index(f))
                    break
            return {"k": k, "roomy": roomy, "gap": gap, "quiet": quiet, "placed": r.get("result"), **({"message": r["message"]} if "message" in r else {}), "estimate_mm": r.get("estimate_after"), "place_s": round(total, 1)}
        r, t = run("board_engine.py", base + ".kicad_pcb", "--layers", layers, "--use-planes", "--grid", a.grid, "--jobs", 1, "--timeout", round(limit), "--total", round(limit), "--seed", k + 1, "--out", base + "_" + tag, "--stop", stop, "--verbose", threads=max(1, cores // share))
        if tag == "full" and os.environ.get("Z3ROUTE_LOGS"):
            with open(f"{base}.txt", "w") as f:
                f.write(r["log"])
        ok = r.get("result") in ("sat", "partial")
        return {"k": k, "limit": round(limit), "result": r.get("result"), **({"message": r["message"]} if "message" in r else {}), **({"problems": r["problems"]} if r.get("result") == "error" and r.get("problems") else {}), "open": len(r.get("missing", [])) if ok else None, "vias": r.get("vias"), "track_mm": r.get("track_mm"), "route_s": t}

    def note(e):
        log.append(e)
        print(json.dumps(e), file=sys.stderr, flush=True)
        return e

    def keep(e, tag):
        nonlocal best
        if e["open"] is not None and (best is None or (e["open"], e["track_mm"]) < best[:2]):
            best = e["open"], e["track_mm"], e["k"]
            for ext in (".kicad_pcb", ".kicad_pro", ".svg"):
                if os.path.exists(f"{a.out}_{e['k']}_{tag}{ext}"):
                    os.replace(f"{a.out}_{e['k']}_{tag}{ext}", a.out + ext)

    def until_done(e):
        if e["open"] == 0:
            open(stop, "w").close()
        return e

    def first_look(k):
        if os.path.exists(stop) or left() < a.place + a.probe or note(candidate(k, "place"))["placed"] != "ok" or os.path.exists(stop):
            return None
        return until_done(note(candidate(k, "try", min(a.probe, left() - 60), stop, 4)))

    n, stop = 0, a.out + ".stop"
    while (best is None or best[0]) and left() > 2 * a.place + 3 * a.probe:
        if os.path.exists(stop):
            os.remove(stop)
        with ThreadPoolExecutor(4) as pool:                  # four at a time: place, then route for a short time
            ks = range(n, n + 8)
            n = ks.stop
            looks = [e for e in pool.map(first_look, ks) if e]
        for e in looks:
            keep(e, "try")
        if not looks:
            break
        looks = sorted((e for e in looks if e["open"] is not None), key=lambda e: (e["open"], e["track_mm"]))
        if best and best[0] and left() > 120:                # the three most promising ones at once; the first complete board ends it
            limit = left() - 90 if left() < 3600 else left() / 2
            with ThreadPoolExecutor(3) as pool:
                for e in list(pool.map(lambda e: until_done(note(candidate(e["k"], "full", limit, stop, 3))), looks[:3])):
                    keep(e, "full")
    if os.path.exists(stop):
        os.remove(stop)
    for k in range(n):
        for f in glob.glob(glob.escape(f"{a.out}_{k}") + "[._]*"):
            if not f.endswith(".txt"):
                os.remove(f)
    out = {"result": "error" if best is None else "partial" if best[0] else "sat", "open": best and best[0], "layers": layers, "grid_mm": a.grid, "rounds": log}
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
