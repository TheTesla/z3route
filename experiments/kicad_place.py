"""Place the parts of a KiCad board: short nets, no overlapping courtyards.

  python experiments/kicad_place.py board.kicad_pcb --out placed [--parts "R*,C*"] [--fresh] [--seconds 10]

Moves the parts named by --parts (default: all) in quarter turns on their side of
the board.  Locked parts, parts across the outline and, without --connectors,
connectors and mounting holes stay.  Without --fresh the present placement is
improved, with it the start is random.  Tracks of nets at moved parts are
removed.  Weights: same file as kicad_route.py; nets with a plane cost nothing.

Supply nets (planes, areas, 20 pads or more) pull with a tenth of their weight.
Parts whose nets are all supplies (decoupling capacitors) are tied to a supply pin
of a larger part: the nearest one, with --fresh evenly spread over the pins.

Result: placed.kicad_pcb and placed.json.  The estimate is the weighted length
of the spanning trees; signal integrity, heat and assembly are not considered.
"""
import argparse
import collections
import fnmatch
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kicad_io as kio

# chosen for the case, the cable or the hand: by footprint name, or by the usual reference
STAY = re.compile(r"conn(ector)?([_:-]|\d|$)|mounting|_hole|pin_?header|pin_?socket|fiducial|terminal_?block|altech|phoenix|wago|molex|jst|d-?sub|jack|usb|rj-?\d\d|ffc|fpc|hdr|idc|"
                  r"receptacle|tag-connect|barrel|sma_|bnc|button|switch|sw[_-]|key[_-]|potentiometer|led_panel", re.I)
STAY_REF = re.compile(r"(J|P|CN|CON|CONN|H|MH|SW|BTN)\d+", re.I)
FAINT = 0.1                                                  # weight of supply nets
TIE = 2.0                                                    # weight of a decoupling capacitor's tie to its pin


def stays(p):
    """Connectors, switches, mounting holes.  A single pad without a hole is a test point, whatever its reference."""
    return bool(STAY.search(p["kind"]) or (STAY_REF.fullmatch(p["ref"]) and not (p["holes"] == 1 and not p["drilled"])))


def program():
    near = os.path.join(os.path.dirname(os.path.abspath(__file__)), "board_place")
    if os.path.exists(near):
        return near
    from run_exact import binary
    return binary("board_place.cpp")


def box(ps):
    return (min(p[0] for p in ps), min(p[1] for p in ps), max(p[0] for p in ps), max(p[1] for p in ps)) if ps else None


def join(a, b):
    return b if a is None else a if b is None else (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def parts_of(tree, board):
    """[{ref, uuid, at, locked, kind, side: [front, back rectangle], pads: [(number, centre, net)]}] in board coordinates"""
    out, by_no = [], {str(n[1]): str(n[2]) for n in kio.kids(tree, "net") if len(n) > 2}

    def net_of(p):
        n = kio.kid(p, "net")
        return "" if not n else str(n[2]) if len(n) > 2 else str(n[1]) if isinstance(n[1], kio.Q) else by_no.get(str(n[1]), "")
    for fp in [e for e in tree if isinstance(e, list) and e and e[0] in ("footprint", "module")]:      # in file order, as in spans()
        at = (kio.nums(fp, "at") + [0])[:3]
        ref = next((str(p[2]) for p in kio.kids(fp, "property") if p[1] == "Reference"), None) or \
            next((str(p[2]) for p in kio.kids(fp, "fp_text") if p[1] == "reference"), "?")
        back = str(kio.kid(fp, "layer")[1]).startswith("B.")
        yard, solid, pads = [[], []], [[], []], []
        for e in fp:
            if isinstance(e, list) and e and e[0].startswith("fp_") and e[0].split("_")[1] in ("line", "rect", "arc", "circle", "poly"):
                layer = str((kio.kid(e, "layer") or ["", ""])[1])
                for s, l in enumerate(("F.CrtYd", "B.CrtYd")):
                    if layer == l:
                        yard[s] += kio.outline(e, at)
        for p in kio.kids(fp, "pad"):
            i = kio.pad_item(p, at, ref, board.copper, net_of(p))
            if not i.layers:
                continue
            x0, y0, x1, y1 = box(i.pts)
            for s, l in enumerate(("F.Cu", "B.Cu")):
                if l in i.layers or (i.drill and str(p[2]) != "np_thru_hole"):          # plated: KiCad keeps its shape free on all layers
                    solid[s] += [(x0 - i.r, y0 - i.r), (x1 + i.r, y1 + i.r)]
            if i.kind == "pad":
                pads.append((str(p[1]), i.centre, i.net))
        side = []
        for s in (0, 1):
            pad = box(solid[s])
            if pad and not yard[s] and s == int(back):       # no courtyard: usual margin around the pads
                pad = (pad[0] - 0.25, pad[1] - 0.25, pad[2] + 0.25, pad[3] + 0.25)
            side.append(join(box(yard[s]), pad))
        lock = kio.kid(fp, "locked")
        uid = kio.kid(fp, "uuid") or kio.kid(fp, "tstamp")
        out.append({"ref": ref, "uuid": str(uid[1]) if uid else "", "at": at, "locked": bool(lock and str(lock[1]) != "no") or "locked" in fp[1:4] or bool(kio.kids(fp, "zone")),
                    "kind": f"{fp[1]} {back} {at[2] % 360:g}", "side": side, "pads": pads,
                    "holes": len(kio.kids(fp, "pad")), "drilled": any(kio.kid(q, "drill") for q in kio.kids(fp, "pad")), "copper": solid})             # all pads of the file, screw holes included
    return out


def supplies(board, planes):
    """Nets that spread over the board as areas or thick tracks: they pull only weakly, and capacitors belong to their pins."""
    count = {}
    for i in board.items:
        if i.kind == "pad" and i.net:
            count[i.net] = count.get(i.net, 0) + 1
    zone = {z.net for z in board.zones}
    return planes | {n for n, c in count.items() if c >= 20 or (n in zone and c >= 8)}


def ties(parts, movable, planes, fresh, rng):
    """[(part, pad, part, pad)] holding parts that only have plane nets at a supply pin"""
    out, load = [], {}
    pins = [(k, j, n, c) for k, p in enumerate(parts) if len(p["pads"]) > 2 for j, (_, c, n) in enumerate(p["pads"]) if n in planes]
    size = {}
    for _, _, n, _ in pins:
        size[n] = size.get(n, 0) + 1
    order = [k for k in movable if len(parts[k]["pads"]) == 2 and all(n in planes for _, _, n in parts[k]["pads"]) and len({n for _, _, n in parts[k]["pads"]}) == 2]
    for k in order:
        j = min((0, 1), key=lambda j: size.get(parts[k]["pads"][j][2], 1 << 30))           # the rarer net is the supply, not ground
        _, c, net = parts[k]["pads"][j]
        near = [q for q in pins if q[2] == net]
        if near:
            q = min(near, key=lambda q: (load.get(q[:2], 0) if fresh else 0, math.dist(c, q[3])))
            load[q[:2]] = load.get(q[:2], 0) + 1
            out.append((k, j, q[0], q[1]))
    return out


def room(p, scale):
    """Extra distance around parts with many pads, for the tracks that leave them (mm)."""
    n = p["holes"]
    return scale * min(1.0, 0.06 * math.sqrt(n)) if n > 4 else 0.0


def grid_array(p, s):
    """Are most pads of this part inside, not along the sides (ball grid)?"""
    c = [q for _, q, _ in p["pads"]]
    if len(c) < 60 or p["drilled"]:
        return False
    x0, y0, x1, y1 = box(c)
    m = 0.18 * min(x1 - x0, y1 - y0)
    return sum(x0 + m < x < x1 - m and y0 + m < y < y1 - m for x, y in c) > 0.25 * len(c)


def solve(path, patterns=("*",), seconds=10.0, gap=0.25, grid=0.25, turns=True, fresh=False, seed=1, jobs=4, weight=None, uuids=None, connectors=False, most_pads=None, roomy=0.0, grow=None, warm=False, quiet=0.0):
    """({part index: (x, y, quarter turns)}, parts, summary) or raises ValueError

    quiet: price in mm for each mm2 of other parts near a part with many signals;
    roomy: scale of the extra distance around parts with many pads; grow: {reference: more of it in mm};
    warm: from the present places, but every overlap must go."""
    board = kio.load(path)
    tree = kio.parse(board.text)
    parts, planes = parts_of(tree, board), {n for n, _ in board.planes}
    chosen = [k for k, p in enumerate(parts) if not p["locked"] and (p["uuid"] in uuids if uuids is not None else any(fnmatch.fnmatchcase(p["ref"], q) for q in patterns))]
    e = box([p for s in board.edges for p in s])
    over = lambda p: any(r and (r[0] < e[0] < r[2] or r[1] < e[1] < r[3] or r[0] < e[2] < r[2] or r[1] < e[3] < r[3]) for r in p["side"])
    users = collections.defaultdict(set)
    for k, p in enumerate(parts):
        for q in p["pads"]:
            users[q[2]].add(k)
    joined = lambda k: any(q[2] and len(users[q[2]]) > 1 for q in parts[k]["pads"])      # not so: spacer or other hole of the housing
    chosen = [k for k in chosen if not over(parts[k]) and (connectors or not (stays(parts[k]) or (parts[k]["drilled"] and not joined(k))))]      # across the outline: meant to be there
    if most_pads:                                            # only small parts
        chosen = [k for k in chosen if parts[k]["holes"] <= most_pads]
    if not chosen:
        raise ValueError("no part to place (locked, connector, across the outline or none selected)")
    askew = {k: (parts[k]["at"][2] % 90) / 90 for k in chosen if fresh and min(parts[k]["at"][2] % 90, -parts[k]["at"][2] % 90) > 0.01}
    if askew:                                                # their boxes would waste room: square to the board first
        with tempfile.TemporaryDirectory() as d:
            with open(d + "/b.kicad_pcb", "w", encoding="utf-8") as f:
                f.write(rewrite(board.text, {k: (*parts[k]["at"][:2], -v) for k, v in askew.items()}))
            pro = os.path.splitext(path)[0] + ".kicad_pro"
            if os.path.exists(pro):
                shutil.copy(pro, d + "/b.kicad_pro")
            board = kio.load(d + "/b.kicad_pcb")
        parts = parts_of(kio.parse(board.text), board)
    weight = weight or (lambda n: 1.0)
    names = sorted({n for p in parts for _, _, n in p["pads"] if n and n not in planes})
    power = supplies(board, planes)
    num, kinds = {n: k for k, n in enumerate(names)}, {}
    gone = {n for k in chosen for _, _, n in parts[k]["pads"] if n}
    lines, movable = [], set(chosen)
    empty = (1.0, 1.0, -1.0, -1.0)
    middle = [[((r[0] + r[2]) / 2, (r[1] + r[3]) / 2) if r else None for r in p["side"]] for p in parts]
    hollow, frames = set(), []                               # fixed parts with others inside their box (shield frames, sockets): only their pads count
    for k, p in enumerate(parts):
        if k not in movable:
            for s, r in enumerate(p["side"]):
                filled = sum((b[0] - a[0]) * (b[1] - a[1]) for a, b in zip(p["copper"][s][::2], p["copper"][s][1::2]))
                if r and filled < 0.5 * (r[2] - r[0]) * (r[3] - r[1]) and sum(bool(m[s]) and j != k and r[0] < m[s][0] < r[2] and r[1] < m[s][1] < r[3] for j, m in enumerate(middle)) >= 3:
                    hollow.add((k, s))
                    frames += [(s, (a[0] - 0.15, a[1] - 0.15, b[0] + 0.15, b[1] + 0.15)) for a, b in zip(p["copper"][s][::2], p["copper"][s][1::2])]
    tied = ties(parts, chosen, power, fresh, random.Random(seed))
    signals = lambda p: sum(n not in power and len(users[n]) > 1 for _, _, n in p["pads"])
    around = lambda p: 0.25 * math.sqrt(signals(p)) if quiet and signals(p) >= 40 else 0.0      # mm the tracks need to spread
    caps = {t[0] for t in tied}
    for k, p in enumerate(parts):
        x, y = p["at"][:2]
        e = room(p, roomy) + (grow or {}).get(p["ref"], 0)
        rects = [(r[0] - x - e, r[1] - y - e, r[2] - x + e, r[3] - y + e) if r and (k, s) not in hollow else empty for s, r in enumerate(p["side"])]
        balls = 0
        for s, r in enumerate(p["side"]):                    # through vias of a ball grid come out opposite to it
            if roomy and r and not p["side"][1 - s] and grid_array(p, s):
                rects[1 - s], balls = (r[0] - x, r[1] - y, r[2] - x, r[3] - y), 4 << (1 - s)
        lines.append(f"{int(k in movable) + 2 * (k in caps) + balls} {kinds.setdefault(p['kind'], len(kinds))} {x:.6f} {y:.6f} {around(p):.3f} " + " ".join(f"{v:.6f}" for r in rects for v in r) +
                     f" {len(p['pads'])} " + " ".join(f"{c[0] - x:.6f} {c[1] - y:.6f} {num.get(n, -1)}" for _, c, n in p["pads"]))
    for i in board.items:                                    # rule areas, copper graphics, tracks that stay
        if i.kind in ("pad", "hole") or (i.kind in ("track", "via") and i.net in gone):
            continue
        b = box(i.pts)
        b = (b[0] - i.r, b[1] - i.r, b[2] + i.r, b[3] + i.r)
        lines.append("0 -1 0 0 0 " + " ".join(f"{v:.6f}" for l in ("F.Cu", "B.Cu") for v in (b if l in i.layers else empty)) + " 0 ")
    for s, b in frames:
        lines.append("0 -1 0 0 0 " + " ".join(f"{v:.6f}" for t in (0, 1) for v in (b if s == t else empty)) + " 0 ")
    text = f"{len(board.edges)}\n" + "".join(f"{p[0]:.6f} {p[1]:.6f} {q[0]:.6f} {q[1]:.6f}\n" for p, q in board.edges)
    text += f"{len(lines)} {len(names)}\n" + " ".join(f"{weight(n) * (FAINT if n in power else 1):g}" for n in names) + "\n" + "\n".join(lines) + f"\n{len(tied)}\n" + "".join(f"{a} {b} {c} {d} {TIE}\n" for a, b, c, d in tied)
    exe, results = program(), []

    def one(k):
        r = subprocess.run([exe], input=f"{gap} {grid} {seconds} {int(turns)} {2 if warm else int(fresh)} {seed * 1000 + k} {quiet}\n" + text, capture_output=True, text=True, check=True).stdout.splitlines()
        results.append((r[0].split(), [tuple(map(float, l.split())) for l in r[1:]]))
    ts = [threading.Thread(target=one, args=(k,)) for k in range(jobs)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    good = [r for r in results if r[0][0] == "1"]
    if not good:
        print("overlap left:", *(x[0][2] for x in results), file=sys.stderr)
        raise ValueError("no placement without overlap found (more time, a smaller gap or fewer parts?)")
    head, pos = min(good, key=lambda r: float(r[0][3]))
    new = {k: (pos[k][0], pos[k][1], int(pos[k][2]) - askew.get(k, 0)) for k in chosen}
    for k, v in askew.items():
        parts[k]["at"][2] += 90 * v                          # as in the given file
    new = {k: v for k, v in new.items() if v[2] or math.dist(v[:2], parts[k]["at"][:2]) > 1e-5}
    return new, parts, {"estimate_before": round(float(head[1]), 2), "estimate_after": round(float(head[3]), 2), "clash_before": round(float(head[2]), 2),
                        "movable": len(chosen), "moved": len(new), "tied": len(tied), "steps": sum(int(r[0][4]) for r in results), "nets": sorted(gone)}


def spans(text, depth):
    """[(depth, start, end)] of the lists down to this depth"""
    out, stack = [], []
    for m in kio.TOKEN.finditer(text):
        if m.group(2) == "(":
            stack.append(m.start(2))
        elif m.group(2) == ")":
            if 2 <= len(stack) <= depth:
                out.append((len(stack), stack[-1], m.end(2)))
            stack.pop()
    return sorted(out, key=lambda e: e[1])


def rewrite(text, new, gone=()):
    """Board text with parts {index: (x, y, turns)} moved and the tracks and vias of the nets `gone` removed."""
    sp, cuts, k = spans(text, 4), [], -1
    word = lambda e: re.match(r"\(\s*([^\s()\"]+)", text[e[1]:e[1] + 60]).group(1) if re.match(r"\(\s*([^\s()\"]+)", text[e[1]:e[1] + 60]) else ""
    names = {str(n[1]): str(n[2]) for n in kio.kids(kio.parse(text), "net") if len(n) > 2}
    state = parent = None
    for e in sp:
        w = word(e)
        if e[0] == 2:
            state = None
            if w in ("footprint", "module"):
                k += 1
                state = new.get(k)
            elif w in ("segment", "arc", "via") and gone:
                n = kio.kid(kio.parse(text[e[1]:e[2]]), "net")
                name = "" if not n else str(n[2]) if len(n) > 2 else str(n[1]) if isinstance(n[1], kio.Q) else names.get(str(n[1]), "")
                if name in gone:
                    cuts.append((e[1], e[2], ""))
        elif state and w == "at" and (e[0] == 3 or parent in ("pad", "property", "fp_text")):
            v = text[e[1]:e[2]].strip("()").split()[1:]
            flags = [x for x in v if not re.fullmatch(r"-?[\d.]+", x)]
            v = [float(x) for x in v if x not in flags]
            ang = ((v[2] if len(v) > 2 else 0) + 90 * state[2]) % 360
            x, y = state[:2] if e[0] == 3 else v[:2]
            cuts.append((e[1], e[2], f"(at {kio.fmt(x)} {kio.fmt(y)}" + (f" {kio.fmt(ang)}" if ang else "") + "".join(" " + x for x in flags) + ")"))
        if e[0] == 3:
            parent = w
    out, pos = [], 0
    for a, b, s in sorted(cuts):
        out += [text[pos:a], s]
        pos = b
    return "".join(out) + text[pos:]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pcb")
    ap.add_argument("--out", required=True, help="path without extension")
    ap.add_argument("--parts", default="*", help="references, comma separated, wildcards allowed")
    ap.add_argument("--uuids", help="file with the ids of the parts to move (used by the plugin)")
    ap.add_argument("--connectors", action="store_true", help="move connectors and mounting holes, too")
    ap.add_argument("--small", type=int, metavar="N", help="move only parts with at most N pads; the others keep the layout's structure")
    ap.add_argument("--fresh", action="store_true", help="forget the present placement of these parts")
    ap.add_argument("--seconds", type=float, default=10)
    ap.add_argument("--gap", type=float, default=0.25, help="extra distance between courtyards in mm, room for tracks")
    ap.add_argument("--roomy", type=float, default=0, help="scale of the extra distance around parts with many pads (1: up to 1 mm); also keeps other parts off the back of ball grids")
    ap.add_argument("--quiet", type=float, default=0, help="price in mm of tracks for each mm2 of other parts near a part with many signals (2 is a good start)")
    ap.add_argument("--grid", type=float, default=0.25)
    ap.add_argument("--no-turn", action="store_true")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--weights")
    a = ap.parse_args()
    if os.path.abspath(a.out + ".kicad_pcb") == os.path.abspath(a.pcb):
        ap.error("--out would overwrite the input board")
    src = a.weights or os.path.splitext(a.pcb)[0] + ".z3route.json"
    cfg = {}
    if a.weights or os.path.exists(src):
        with open(src, encoding="utf-8") as f:
            cfg = json.load(f)
    import kicad_route as kr
    uuids = None
    if a.uuids:
        with open(a.uuids, encoding="utf-8") as f:
            uuids = set(f.read().split())
    try:
        new, parts, res = solve(a.pcb, a.parts.split(","), a.seconds, a.gap, a.grid, not a.no_turn, a.fresh, a.seed, a.jobs, kr.Cost(kio.load(a.pcb), cfg).weight, uuids, a.connectors, a.small, a.roomy, quiet=a.quiet)
    except ValueError as e:
        res = {"result": "error", "message": str(e)}
    else:
        res = {"result": "ok", **res, "parts": [[parts[k]["uuid"], parts[k]["ref"], x, y, (parts[k]["at"][2] + 90 * r) % 360] for k, (x, y, r) in sorted(new.items())]}
        with open(a.pcb, encoding="utf-8") as f:
            text = f.read()
        with open(a.out + ".kicad_pcb", "w", encoding="utf-8") as f:
            f.write(rewrite(text, new, set(res["nets"]) if new else ()))
        pro = os.path.splitext(a.pcb)[0] + ".kicad_pro"
        if os.path.exists(pro):
            shutil.copy(pro, a.out + ".kicad_pro")
    with open(a.out + ".json", "w", encoding="utf-8") as f:
        json.dump(res, f, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k not in ("parts", "nets")}))
    sys.exit(res["result"] != "ok")


if __name__ == "__main__":
    main()
