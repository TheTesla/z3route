"""Route a KiCad board with board_route.cpp (price negotiation, no SAT).

  python experiments/board_engine.py board.kicad_pcb --out routed [--layers ...] [--weights FILE] [--optimize S]

Same rules, options, files and independent check as kicad_route.py.
"""
import math
import os
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kicad_io as kio
import kicad_route as kr


def program():
    """The compiled engine: next to this file (KiCad plugin) or built on demand."""
    near = os.path.join(os.path.dirname(os.path.abspath(__file__)), "board_route")
    if os.path.exists(near):
        return near
    from run_exact import binary
    return binary("board_route.cpp")


def problem(board, a, seed):
    """(input text, router, [net name per engine net])"""
    planes = {l for _, l in board.planes}
    layers = [l for l in a.layers.split(",") if l in board.copper and (a.use_planes or l not in planes)]
    r, cost, rules = kr.Router(board, a.grid, layers, 0, 0), kr.Cost(board, a.cfg), board.rules
    names = sorted({i.net for i in board.items if i.net})
    rule = lambda n: tuple(rules.of(n)[k] for k in ("width", "clearance", "via", "drill"))
    thin = {n: tuple(r[k] for k in ("width", "clearance", "via", "drill")) for n, r in getattr(a, "thin", {}).items()}
    classes = sorted({rule(n) for n in names} | set(thin.values()))
    num, m = {n: k for k, n in enumerate(names)}, rules.minimum
    mask = lambda ls: sum(1 << k for k, l in enumerate(layers) if l in ls)
    out = []

    def item(i, clr, fixed):
        c = i.centre or i.pts[0]
        pts = " ".join(f"{p[0] - r.o[0]:.7f} {p[1] - r.o[1]:.7f}" for p in i.pts)
        out.append(f"{num.get(i.net, -1)} {mask(i.layers)} {int(fixed)} {clr:.6f} {i.r:.7f} {i.drill / 2:.6f} {c[0] - r.o[0]:.7f} {c[1] - r.o[1]:.7f} {int(i.kind == 'pad' and i.smd)} {len(i.pts)} {pts}")
    for i in board.items:
        item(i, 0 if i.kind == "keepout" else max(i.clr, rules.of(i.net)["clearance"] if i.net else 0, m["hole"] if i.kind == "hole" else 0), i.kind == "keepout")
    for p, q in board.edges:
        item(kio.Item("edge", "", frozenset(board.copper), [p, q], 0.0), m["edge"], True)
    index, nets, eng = {id(i): k for k, i in enumerate(board.items)}, [], []
    wanted = lambda n: not a.nets or any(kr.fnmatch.fnmatchcase(n, p) for p in a.nets.split(","))
    for n in names:
        if not wanted(n):
            continue
        mine = [i for i in board.items if i.net == n and i.kind in ("pad", "track", "via")]
        if getattr(a, "repair", None):                       # only join the pieces of this net's cut planes
            if n not in a.repair and n not in board.moving:
                continue
            if n not in a.repair:
                ls, comps = [], kr.components(mine, ())
            else:
                if n not in board.pieces:
                    board.pieces[n] = kr.components(mine, (), kr.fills(board, board.items + sum(board.moving.values(), []), n))
                ls, comps = [], board.pieces[n]
        else:
            ls = [l for x, l in board.planes if x == n and n not in getattr(a, "cut", ())]
            ls = [l for l in ls if l not in layers] or ls    # tracks cut an area on their layer; only one without tracks is sure to stay whole
            comps = kr.components(mine, ls)
        if ls:
            comps = [c for c in comps if not any(kr.on_plane(i, ls) for i in c)]
            groups = [[c] for c in comps]                    # every piece is a job of its own
        else:
            groups = [comps] if len(comps) > 1 else []
        for g in groups:
            eng.append(n + (kr.SEP + next(i.name for i in g[0] if i.kind == "pad") if ls else ""))
            nets.append(f"{num[n]} {classes.index(thin.get(eng[-1], rule(n)))} {cost.weight(n):g} {cost.via:g} {int(bool(ls))} {len(g)} " +
                        " ".join(f"{len(c)} " + " ".join(str(index[id(i)]) for i in c) for c in g))
    head = [f"{a.grid} {r.n[0] + 2} {r.n[1] + 2} {len(layers)} {len(classes)} {m['hole_hole']} {m['hole']} {a.timeout} {a.optimize} {seed}"]
    price = a.cfg.get("layers") or {}                        # price of a mm per layer, e.g. {"In1.Cu": 2} to keep a plane whole
    head += [" ".join(f"{max(1.0, float(price.get(l, 1))):g}" for l in layers)]
    head += [f"{w / 2} {c} {v / 2} {d / 2}" for w, c, v, d in classes]
    start, at = [], lambda p: "%d %d" % tuple(round((p[k] - r.o[k]) / a.grid) for k in (0, 1))
    for k, n in enumerate(eng):                              # routes of an earlier run, free to move
        its = board.moving.get(n) if n not in (getattr(a, "repair", None) or ()) else None
        if its:
            t, v = [i for i in its if i.kind == "track"], [i for i in its if i.kind == "via"]
            start.append(" ".join([f"{k} {len(t)} {len(v)}"] + [f"{layers.index(next(iter(i.layers)))} {at(i.pts[0])} {at(i.pts[1])}" for i in t] + [at(i.centre) for i in v]))
    return "\n".join(head + [str(len(out))] + out + [str(len(nets))] + nets + [str(len(start))] + start) + "\n", r, eng


def route(path, a):
    """Same result as kicad_route.route: ({items, missing, cost, ...}, seconds).

    Nets that are out of reach even with all others out of the way are first
    tried with the narrower tracks and vias of the default class, then with the
    least the board allows (wide tracks do not fit between fine pads; a.thin), then on a half as wide grid
    (twice at most, as long as it helps); a.grid holds the one used."""
    spent, start, before, halved = 0.0, a.grid, None, 0
    a.thin = getattr(a, "thin", {})
    while True:
        hit, dt, far = attempt(path, a, halved < 2)
        spent += dt
        if not far:
            break
        rules = kio.load(path).rules
        slim = {**rules.classes["Default"]}
        slim = {k: max(slim[k], rules.minimum[k]) for k in ("width", "clearance", "via", "drill")}
        least = {k: rules.minimum[k] or slim[k] for k in slim}
        new = {}
        for n in far:                                        # first as the default class, then the least the board allows
            r = a.thin.get(n) or rules.of(n.partition(kr.SEP)[0])
            to = next((s for s in (slim, least) if s["width"] < r["width"] - 1e-9), None)
            if to:
                new[n] = {"width": to["width"], "clearance": r["clearance"], "via": min(r["via"], to["via"]), "drill": min(r["drill"], to["drill"])}
        if new:
            a.thin.update(new)
            continue
        if before is not None and len(far) >= before:        # no better: really enclosed, the grid is not the reason
            a.grid = start
            hit, dt, _ = attempt(path, a, False)
            spent += dt
            break
        before, halved = len(far), halved + 1
        a.grid /= 2
    if hit and "t_first_s" in hit:
        hit["t_first_s"] = round(hit["t_first_s"] + spent - dt, 3)
    return hit, spent


def board_of(path, a):
    board = kio.load(path)
    planes, board.pieces, board.moving = {n for n, _ in board.planes}, {}, {}
    for i in getattr(a, "extra", []):                        # an earlier run: vias to planes stay, other nets may move
        if i.net in planes:
            board.items.append(i)
        else:
            board.moving.setdefault(i.net, []).append(i)
    return board


def attempt(path, a, finer):
    """One grid: (result, seconds, [nets out of reach] if given up for this reason)."""
    exe = program()                                          # may compile first
    board, t0, lock, state = board_of(path, a), time.perf_counter(), threading.Lock(), {}
    copper = frozenset(board.copper)
    procs, rule_of = [], lambda n: a.thin.get(n) or board.rules.of(n.partition(kr.SEP)[0])

    def read(k, p, r, eng):
        cur, open_ = [], []
        for line in p.stdout:
            if not line.endswith("\n"):                      # stopped in the middle of a message
                break
            w = line.split()
            if w[0] == "T":
                n, l, x0, y0, x1, y1 = map(int, w[1:])
                net = eng[n].partition(kr.SEP)[0]
                cur.append((eng[n], kio.Item("track", net, frozenset([r.layers[l]]), [r.mm((x0, y0)), r.mm((x1, y1))], rule_of(eng[n])["width"] / 2)))
            elif w[0] == "V":
                n, x, y = map(int, w[1:])
                net = eng[n].partition(kr.SEP)[0]
                rule, c = rule_of(eng[n]), r.mm((x, y))
                cur.append((eng[n], kio.Item("via", net, copper, [c], rule["via"] / 2, "via", drill=rule["drill"], centre=c)))
            elif w[0] == "U":
                state["far"] = [eng[int(n)] for n in w[1:]]
            elif w[0] == "O":
                open_.append(eng[int(w[1])])
            elif w[0] == "P":
                new = {"seed": k, "missing": sorted(open_), "cost": float(w[2]), "items": [i for _, i in cur]}
                with lock:
                    old, t = state.get("hit"), time.perf_counter() - t0
                    if not open_ and "first" not in state:
                        state["first"] = new["cost"], t
                    if old is None or (len(new["missing"]), new["cost"]) < (len(old["missing"]), old["cost"]):
                        state["hit"] = new
                        if a.progress:
                            print(f"open {t:.1f} {len(open_)}" if open_ else f"progress {t:.1f} {new['cost']:.2f} {state['first'][0]:.2f}", flush=True)
                cur, open_ = [], []
    ts = []
    for k in range(a.jobs):
        text, r, eng = problem(board, a, 1000 * a.seed + k)
        p = subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=None if a.verbose and not k else subprocess.DEVNULL, text=True,
                             env={**os.environ, "THREADS": os.environ.get("THREADS") or str(max(1, min(6, (os.cpu_count() or 1) // a.jobs)))})
        p.stdin.write(text)
        p.stdin.close()
        procs.append(p)
        ts.append(threading.Thread(target=read, args=(k, p, r, eng), daemon=True))
        ts[-1].start()
    while any(t.is_alive() for t in ts):
        time.sleep(0.01)
        if finer and state.get("far"):
            break
        done = state.get("hit") and not state["hit"]["missing"]
        if (done and not a.optimize) or (a.stop and os.path.exists(a.stop)) or time.perf_counter() - t0 > a.timeout + a.optimize + 40 or \
                (done and time.perf_counter() - t0 > state["first"][1] + a.optimize):
            break
    for p in procs:
        p.kill()
    hit = state.get("hit")
    if hit and "first" in state and a.optimize:
        hit = dict(hit, cost_first=round(state["first"][0], 2), t_first_s=round(state["first"][1], 3))
    return hit, time.perf_counter() - t0, state.get("far") if finer else None


if __name__ == "__main__":
    kr.main("negotiate")
