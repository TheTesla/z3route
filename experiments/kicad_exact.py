"""Exact answer for a small KiCad board: layout or proof that none exists.

  python experiments/kicad_exact.py board.kicad_pcb --layers B.Cu --grid 0.3175,0.15875 --segments 8 --out out

"unsat" is a proof for this model only: 45-degree tracks on the given grid, at
most --segments and --vias per connection, connections from pin to pin along the
shortest spanning tree of each net (they may share copper), distances rounded up to the grid.  "sat" is checked by the
independent design rule check of kicad_route.py.  Needs a grid point in every pad.
"""
import argparse
import json
import math
import multiprocessing
import os
import queue
import subprocess
import sys
import threading
import time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kicad_io as kio
import kicad_route as kr
from shapely.geometry import Point

EPS = 1e-9


class NotPossible(ValueError):
    """The board does not fit the model (nothing is proved)."""


def shape_of(need, g):
    """Smallest octagon a, b so that tracks whose octagons share no cell keep need = half width + half clearance each.

    Areas that do not touch are at least one step apart along an axis or half a
    diagonal step across; each side gets half of that."""
    a, b = max(0, math.ceil(need / g - 0.5 - EPS)), max(0, math.ceil(need * math.sqrt(2) / g - 0.5 - EPS))
    a = max(a, math.ceil(b / 2))
    return a, max(a, b)


def block(pts, dist, a, b, g):
    """Octagon in grid steps: a net with octagon a, b that stays off it keeps dist from the hull of pts.  None if nothing to keep."""
    lo = lambda v, s, r, u: math.floor(v / u + s + 1 - r / u + EPS)
    hi = lambda v, s, r, u: math.ceil(v / u - s - 1 + r / u - EPS)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, x1, y0, y1 = lo(min(xs), a, dist, g), hi(max(xs), a, dist, g), lo(min(ys), a, dist, g), hi(max(ys), a, dist, g)
    # x + y and x - y in steps; the distance of two such lines is step / sqrt(2)
    r = dist * math.sqrt(2)
    add, sub = [x + y for x, y in zip(xs, ys)], [x - y for x, y in zip(xs, ys)]
    if x0 > x1 or y0 > y1:                                   # thinner than a step: keep at least the middle
        x0, x1 = min(x0, x1), max(x0, x1)
        y0, y1 = min(y0, y1), max(y0, y1)
    cut = min(lo(min(add), b, r, g) - x0 - y0, x1 + y1 - hi(max(add), b, r, g), lo(min(sub), b, r, g) - x0 + y1, x1 - y0 - hi(max(sub), b, r, g))
    if cut < 0:                                              # the corners themselves are too near: larger rectangle
        k = (1 - cut) // 2
        x0, y0, x1, y1, cut = x0 - k, y0 - k, x1 + k, y1 + k, cut + 2 * k
    return x0, y0, x1, y1, min(cut, (x1 - x0) // 2, (y1 - y0) // 2)


def meets(p, w, o):
    """Does the octagon w = (a, b, ...) around grid point p touch the obstacle (x0, y0, x1, y1, cut)?"""
    (x, y), (a, b), (x0, y0, x1, y1, c) = p, w[:2], o
    return (x0 - a <= x <= x1 + a and y0 - a <= y <= y1 + a and x0 + y0 + c - b <= x + y <= x1 + y1 - c + b and x0 - y1 + c - b <= x - y <= x1 - y0 - c + b)


def common(values, g):
    """Offset of the grid that hits most pad centres."""
    c = Counter(round(v % g, 3) % round(g, 3) for v in values)
    return max(sorted(c), key=c.get)


def model(board, layers, g, segments, vias, use_planes, star=False):
    """Text for exact_layers.cpp and what is needed to translate the answer."""
    pads = {}
    for i in board.items:
        if i.kind == "pad" and i.net:
            pads.setdefault(i.net, []).append(i)
    if any(i.kind in ("track", "via") for i in board.items):
        raise NotPossible("the board already has tracks")
    if use_planes:                                           # nets that their plane connects through drilled pads
        for net, layer in board.planes:
            pads[net] = [i for i in pads.get(net, []) if layer not in i.layers]
            if pads[net]:
                raise NotPossible(f"pads of {net} that its plane does not reach need a via; not modelled")
    pads = {n: v for n, v in pads.items() if len(v) > 1}
    if not pads:
        raise NotPossible("nothing to connect")
    names = sorted(pads)
    rule = {n: board.rules.of(n) for n in names}
    top = max(r["clearance"] for r in rule.values())
    mins = board.rules.minimum
    xs, ys = [p[0] for e in board.edges for p in e], [p[1] for e in board.edges for p in e]
    ox, oy = (math.floor((min(v) - o) / g) * g + o for v, o in ((v, common([i.centre[k] for n in names for i in pads[n]], g)) for k, v in enumerate((xs, ys))))
    W, H = math.ceil((max(xs) - ox) / g), math.ceil((max(ys) - oy) / g)
    turned = W > H                                           # rows of the solver have at most 512 points
    if turned:
        W, H = H, W
    if W > 511:
        raise NotPossible("too many grid points, use a coarser grid")
    put = (lambda p: (p[1] - oy, p[0] - ox)) if turned else (lambda p: (p[0] - ox, p[1] - oy))
    back = (lambda x, y: (ox + y * g, oy + x * g)) if turned else (lambda x, y: (ox + x * g, oy + y * g))
    ring = {n: max(r["via"] / 2, r["drill"] / 2 + mins["hole"] - r["clearance"]) for n, r in rule.items()}      # radius of vias, larger where the distance from the hole counts
    small = {n: (*shape_of((r["width"] + top) / 2, g), *shape_of(ring[n] + top / 2, g)) for n, r in rule.items()}

    walls = []
    for p, q in board.edges:
        m = max(1, math.ceil(math.dist(p, q) / (4 * g))) if p[0] != q[0] and p[1] != q[1] else 1
        walls += [((p[0] + (q[0] - p[0]) * j / m, p[1] + (q[1] - p[1]) * j / m), (p[0] + (q[0] - p[0]) * (j + 1) / m, p[1] + (q[1] - p[1]) * (j + 1) / m)) for j in range(m)]
    shut, more = [[] for _ in names], []                     # what is closed to each net
    for k, n in enumerate(names):
        r, (a, b, va, vb) = rule[n], small[n]
        def closed(kind, layer, pts, track, via):            # both the track and the via must keep off
            both = [block(list(map(put, pts)), track, a, b, g)] + ([block(list(map(put, pts)), via, va, vb, g)] if vias and len(layers) > 1 else [])
            x0, y0, x1, y1 = (f(z) for f, z in zip((min, min, max, max), zip(*(q[:4] for q in both))))
            cut = max(0, min(min(q[0] + q[1] + q[4] - x0 - y0, x1 + y1 - q[2] - q[3] + q[4], q[0] - q[3] + q[4] - x0 + y1, x1 - y0 - q[2] + q[1] + q[4]) for q in both))
            shut[k].append((kind, layer, x0, y0, x1, y1, cut))
        for p, q in walls:
            closed("d", -1, (p, q), mins["edge"] + r["width"] / 2, mins["edge"] + r["via"] / 2)
        for i in board.items:
            if i.net == n:
                if i.kind == "pad" and vias and len(layers) > 1:      # no via in or at the own pads
                    keep = max(i.r + r["via"] / 2 if i.smd else 0, (i.drill + r["drill"]) / 2 + mins["hole_hole"] if i.drill else 0)
                    x0, y0, x1, y1, cut = block(list(map(put, i.pts)), keep, 0, 0, g)
                    more.append(f"v {k} -1 {x0} {y0} {x1} {y1} {cut}")
                continue
            need = 0 if i.kind == "keepout" else max(r["clearance"], i.clr, board.rules.of(i.net)["clearance"] if i.net else 0, mins["hole"] if i.kind == "hole" else 0)
            for l, name in enumerate(layers):
                if name in i.layers:
                    closed("d", l, i.pts, i.r + need + r["width"] / 2 + 1e-6, max(i.r + need + (r["via"] / 2 if i.kind == "keepout" else ring[n]), (i.drill + r["drill"]) / 2 + mins["hole_hole"] if i.drill else 0) + 1e-6)
    lines = []
    for k, n in enumerate(names):
        spots = []
        for i in pads[n]:
            area = kr.shape(i)
            x, y = put(i.centre)
            near = [(u, v) for u in range(math.floor(x / g) - 3, math.ceil(x / g) + 4) for v in range(math.floor(y / g) - 3, math.ceil(y / g) + 4)
                    if 0 <= u <= W and 0 <= v <= H and area.contains(Point(back(u, v)))]
            on = [l for l in layers if l in i.layers]
            if not on:
                raise NotPossible(f"pad {i.name} of {n} is on none of the layers")
            near = [q for q in near if any(not any(o[1] in (-1, layers.index(l)) and meets(q, small[n], o[2:]) for o in shut[k]) for l in on)]
            if not near:
                raise NotPossible(f"no grid point in pad {i.name} of {n} where a track keeps the distances; try another grid")
            u, v = min(near, key=lambda q: math.dist(back(*q), i.centre))
            spots.append((u, v, layers.index(on[0]) if len(on) < len(layers) else -2, area))
        def far(p, q):                                       # length with 45-degree bends; 0 where the pads overlap anyway
            u, v = abs(p[0] - q[0]), abs(p[1] - q[1])
            joined = p[:2] == q[:2] or (q[3].intersects(p[3]) and q[2] == p[2])
            return 0 if joined else max(u, v) + 0.4142 * min(u, v)
        if star:
            root = min(spots, key=lambda s: max(max(abs(s[0] - q[0]), abs(s[1] - q[1])) for q in spots))
            links = [(root, q) for q in spots if q is not root]
        else:                                                # shortest spanning tree over the pins
            inside, outside, links = spots[:1], spots[1:], []
            while outside:
                p, q = min(((p, q) for p in inside for q in outside), key=lambda e: far(*e))
                links.append((p, q))
                inside.append(q)
                outside.remove(q)
        lines += [(k, *p[:3], *q[:3]) for p, q in links if far(p, q)]
    text = [f"{len(lines)} {segments + 1} {W} {H} {len(layers)} {vias}"] + [" ".join(map(str, t)) for t in lines]
    # exact_layers.cpp numbers nets by trace; every net here has a trace unless its pads overlap
    if {t[0] for t in lines} != set(range(len(names))):
        raise NotPossible("a net consists of overlapping pads only")
    text += ["w %d %d %d %d %d" % (k, *small[n]) for k, n in enumerate(names)]
    text += more + ["%s %d %d %d %d %d %d %d" % (o[0], k, *o[1:]) for k, os_ in enumerate(shut) for o in os_]
    return "\n".join(text) + "\n", names, lines, put, back, rule


def items_of(names, lines, paths, back, rule, layers, copper):
    out, seen = [], set()
    for t, p in zip(lines, paths):
        n = names[t[0]]
        for a, b in zip(p, p[1:]):
            key = (n, tuple(a), tuple(b)) if a <= b else (n, tuple(b), tuple(a))
            if a[2] != b[2]:
                key = (n, a[0], a[1])
            if key in seen:
                continue
            seen.add(key)
            u, v = back(*a[:2]), back(*b[:2])
            if a[2] == b[2]:
                out.append(kio.Item("track", n, frozenset([layers[a[2]]]), [u, v], rule[n]["width"] / 2))
            else:
                out.append(kio.Item("via", n, frozenset(copper), [u], rule[n]["via"] / 2, "via", drill=rule[n]["drill"], centre=u))
    return out


def program():
    """The compiled solver: beside this file (plugin) or built on demand (repository)."""
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exact_layers")
    if os.path.exists(here):
        return here
    import run_exact
    return run_exact.binary("exact_layers.cpp")


def solve(path, layers, g, segments, vias=0, use_planes=False, limit=60, seed=1, exe=None, star=False, quick=False, proof=None):
    board = kio.load(path)
    text, names, lines, put, back, rule = model(board, layers, g, segments, vias, use_planes, star)
    t_end, spent = time.perf_counter() + limit, 0.0
    for again in range(20):
        r = json.loads(subprocess.run([exe or program(), str(max(0.1, t_end - time.perf_counter())), str(seed)], input=text, capture_output=True, text=True, check=True,
                                      env={**os.environ, **({"LAYERS_QUICK": "1"} if quick else {}), **({"LAYERS_PROOF": proof + ".proof"} if proof else {})}).stdout)
        spent += r["t_s"]
        near = []
        if r["result"] == "sat":
            new = items_of(names, lines, r.pop("paths"), back, rule, layers, board.copper)
            holes = [i for i in new if i.kind == "via"]      # the solver does not know that holes of one net need a distance, too
            near = [b for k, b in enumerate(holes) for a in holes[:k] if a.net == b.net and math.dist(a.centre, b.centre) < (a.drill + b.drill) / 2 + board.rules.minimum["hole_hole"]]
        if not near:
            break
        for i in near:                                       # not here, please; the areas around it stay allowed
            x, y = put(i.centre)
            text += "v %d -1 %d %d %d %d 0\n" % (names.index(i.net), *[round(x / g), round(y / g)] * 2)
    if near or (again and r["result"] == "unsat"):
        r["result"] = "unknown"                              # after such a ban "unsat" proves nothing
    if proof and r["result"] == "unsat":
        with open(proof + ".model", "w") as f:
            f.write(text)
        r["proof"] = proof + ".proof"
    elif proof and os.path.exists(proof + ".proof"):
        os.remove(proof + ".proof")
    r.update(t_s=round(spent, 3), rounds=again + 1, grid_mm=g, segments=segments, vias_per_connection=vias, layers=layers, nets=len(names), connections=len(lines))
    if r["result"] == "unsat" and not r["conflicts"]:
        r["note"] = "one connection alone, or two neighbouring pads, find no room: too few segments, or rounding on this grid"
    if r["result"] == "sat":
        if not use_planes:
            board.planes = []
        bad, _ = kr.check(board, new)
        r.update(verify_ok=not bad, problems=bad, track_mm=round(sum(math.dist(*i.pts) for i in new if i.kind == "track"), 1), vias=len(holes))
        r["tracks"] = [(i.net, *i.layers, *i.pts, 2 * i.r) for i in new if i.kind == "track"]
        r["via_list"] = [(i.net, i.centre, 2 * i.r, i.drill) for i in new if i.kind == "via"]
        r["text"] = kio.add_routes(board, r["tracks"], r["via_list"])
    return r


def attempt(out, k, g, segments, vias, quick, seed, limit, pcb, layers, use_planes, star, proof):
    threading.Thread(target=lambda: (multiprocessing.parent_process().join(), os._exit(1)), daemon=True).start()       # cancelled with the caller
    try:
        r = solve(pcb, layers, g, segments, vias, use_planes, limit, seed, star=star, quick=quick, proof=f"{proof}_{g:g}" if proof and not quick else None)
        if r["result"] == "sat" and not r["verify_ok"]:
            r["result"] = "unknown"                          # rejected by the design rule check
    except NotPossible as e:
        r = {"result": "not applicable", "message": str(e)}
    except Exception as e:                                   # one grid must not take the others down
        r = {"result": "failed", "message": f"{type(e).__name__}: {e}"}
    out.put((k, {"grid_mm": g, **r}))


SMALL = (7, 2)                                                 # segments and vias that are enough for most connections, and quicker


def race(grids, segments, vias, jobs, timeout, seed, rest):
    """Results in the order of the grids.  Several at once; the first layout stops the others.

    Every grid is first tried with few segments and vias, only until negotiation no longer gets better.
    Such a layout is one for the given limits, too; a proof has to come from the full run.
    Idle places try the grids still open with other seeds, again only until they are stuck."""
    low = (min(SMALL[0], segments), min(SMALL[1], vias))
    tasks = ([(g, *low, True, seed) for g in grids] if low != (segments, vias) else []) + [(g, segments, vias, False, seed) for g in grids]
    whole = range(len(tasks) - len(grids), len(tasks))       # the full runs; they decide what is open
    program()                                                # compiled once, before they all need it
    ctx = multiprocessing.get_context("spawn")
    out, wait, run, done, t_end = ctx.Queue(), list(enumerate(tasks)), {}, {}, time.perf_counter() + timeout
    jobs = max(1, jobs)
    while (wait or run) and not any(r["result"] == "sat" for r in done.values()) and any(k not in done for k in whole):
        live = [k for k in whole if k in run]
        if not wait and live:
            for _ in range(jobs - len(run)):                 # the next seed for the open grid tried least so far
                g = min((tasks[k][0] for k in live), key=lambda g: sum(t[0] == g for t in tasks))
                tasks.append((g, segments, vias, True, seed + sum(t[0] == g for t in tasks)))
                wait.append((len(tasks) - 1, tasks[-1]))
        while wait and len(run) < jobs:
            k, task = wait.pop(0)
            turns = math.ceil((len(wait) + 1) / jobs)            # those still waiting need time, too
            run[k] = ctx.Process(target=attempt, args=(out, k, *task, max(1, (t_end - time.perf_counter()) / turns), *rest), daemon=True)
            run[k].start()
        try:
            k, r = out.get(timeout=1)
        except queue.Empty:
            for k in [k for k, p in run.items() if p.exitcode]:      # killed, for example for want of memory
                done[k] = {"grid_mm": tasks[k][0], "result": "failed", "message": f"exit code {run.pop(k).exitcode}"}
            continue
        done[k] = r
        run.pop(k, None)
        print("grid", r["grid_mm"], "segments", tasks[k][1], "vias", tasks[k][2], "seed", tasks[k][4], r["result"], flush=True)
    for p in run.values():
        p.terminate()                                        # the solver ends with its parent
    full = [done.get(w, {"grid_mm": g, "result": "stopped"}) for w, g in zip(whole, grids)]
    won = {r["grid_mm"]: r for r in done.values() if r["result"] == "sat"}
    return [won.get(r["grid_mm"], r) for r in full]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pcb")
    ap.add_argument("--layers", default="F.Cu,B.Cu")
    ap.add_argument("--grid", default="0.635,0.3175,0.254,0.15875,0.5,0.25", help="one or more, the first layout found wins")
    ap.add_argument("--segments", type=int, default=12, help="at most, per connection")
    ap.add_argument("--vias", type=int, default=4, help="at most, per connection")
    ap.add_argument("--star", action="store_true", help="connect every pin with the first one instead of along the shortest spanning tree")
    ap.add_argument("--use-planes", action="store_true")
    ap.add_argument("--timeout", type=float, default=60)
    ap.add_argument("--jobs", type=int, default=max(1, min(5, (os.cpu_count() or 2) // 2)), help="grids at the same time, up to about 1 GB each")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out")
    ap.add_argument("--proof", action="store_true", help="for every grid that is unsat write OUT_GRID.model and .proof, for check_proof.py")
    a = ap.parse_args()
    if a.proof and not a.out:
        ap.error("--proof needs --out")
    layers = a.layers.split(",")
    grids = [float(g) for g in a.grid.split(",")]
    done = race(grids, a.segments, a.vias if len(layers) > 1 else 0, a.jobs, a.timeout, a.seed, (a.pcb, layers, a.use_planes, a.star, a.out if a.proof else None))
    r = next((x for x in done if x["result"] == "sat"), next((x for x in reversed(done) if x["result"] != "stopped"), done[-1]))
    r["tried"] = [{k: x[k] for k in ("grid_mm", "result", "note", "proof", "message", "t_s", "problems") if x.get(k)} for x in done]
    text = r.pop("text", None)
    if a.out:
        with open(a.out + ".json", "w") as f:
            json.dump(r, f, indent=1)
        if text:
            with open(a.out + ".kicad_pcb", "w", encoding="utf-8") as f:
                f.write(text)
    print(json.dumps({k: v for k, v in r.items() if k not in ("tracks", "via_list")}))


if __name__ == "__main__":
    main()
