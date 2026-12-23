"""Exchange equivalent gates and pins of a KiCad board before routing.

  python experiments/kicad_swap.py board.kicad_pcb --out swapped.kicad_pcb --swap "U1=Gatter; 10,11,12" [--swap ...]

"Gatter" (or "units"): the units of a multi-unit part may trade places (pins
correspond by their order in the footprint's unit list, their types must agree).
"10,11,12": the nets on these pads may be exchanged freely.  Nothing is swapped
unless it is allowed here: whether pins are really equivalent (firmware,
data sheet) is for the designer to say; KiCad does not check it either.

Only the nets of the pads change.  "Update Schematic from PCB" in KiCad 10
recognises such exchanges.  The choice minimises the weighted length of the
spanning trees over the pads, an estimate made before routing; gains below 10 %
of the nets concerned are ignored.
"""
import argparse
import math
import os
import random
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kicad_io as kio

LEAST = 0.1                                                   # smaller estimated gains drown in the routing: no change of the schematic
UNITS = {"gatter", "gates", "units", "einheiten"}


def spans(text):
    """[(start, end, path)] of the lists below the board down to pads and their nets."""
    out, stack = [], []
    for m in kio.TOKEN.finditer(text):
        par = m.group(2)
        if par == "(":
            stack.append(m.start(2))
        elif par == ")":
            if 2 <= len(stack) <= 4:
                out.append((len(stack), stack[-1], m.end(2)))
            stack.pop()
    return out


def pad_nets(text):
    """[(ref, pad number, start and end of its net entry or of an empty place for it, net name)]"""
    sp = spans(text)
    starts = lambda e, *w: re.match(r"\(\s*(%s)[\s()]" % "|".join(w), text[e[1]:e[1] + 40])
    fps = [e for e in sp if e[0] == 2 and starts(e, "footprint", "module")]
    pads = [e for e in sp if e[0] == 3 and starts(e, "pad")]
    nets = {}
    for e in sp:
        if e[0] == 4 and starts(e, "net"):
            nets[e[1]] = e
    order, out = sorted(nets), []
    from bisect import bisect_left
    pads.sort(key=lambda e: e[1])
    at = [p[1] for p in pads]
    for f in fps:
        t = kio.parse(text[f[1]:f[2]])
        ref = next((str(p[2]) for p in kio.kids(t, "property") if p[1] == "Reference"), None) or \
            next((str(p[2]) for p in kio.kids(t, "fp_text") if p[1] == "reference"), "?")
        for p in pads[bisect_left(at, f[1]):bisect_left(at, f[2])]:
            k = bisect_left(order, p[1])
            e = nets[order[k]] if k < len(order) and order[k] < p[2] else None
            number = str(kio.parse(text[p[1]:p[2]])[1])
            out.append((ref, number, *((e[1], e[2]) if e else (p[2] - 1, p[2] - 1))))
    return out


def rewrite(text, new):
    """Board text with the nets of the pads {(ref, number): net} replaced."""
    t = kio.parse(text)
    no = {str(n[2]): str(n[1]) for n in kio.kids(t, "net") if len(n) > 2}
    esc = lambda s: s.replace("\\", "\\\\").replace('"', '\\"')
    out, pos = [], 0
    for ref, number, a, b in sorted(pad_nets(text), key=lambda e: e[2]):
        if (ref, number) in new:
            n = new[ref, number]
            out += [text[pos:a], "" if not n else f'(net {no[n]} "{esc(n)}")' if n in no else f'(net "{esc(n)}")']
            pos = b
    return "".join(out) + text[pos:]


def footprints(text):
    """{ref: (pads {number: (type, function)}, [[pin, ...] per unit])}; None for references used twice"""
    out = {}
    t = kio.parse(text)
    for fp in kio.kids(t, "footprint") + kio.kids(t, "module"):
        ref = next((str(p[2]) for p in kio.kids(fp, "property") if p[1] == "Reference"), None) or \
            next((str(p[2]) for p in kio.kids(fp, "fp_text") if p[1] == "reference"), "?")
        pads = {}
        for p in kio.kids(fp, "pad"):
            pads[str(p[1])] = str((kio.kid(p, "pintype") or ["", ""])[1]).replace("+no_connect", "")
        units = [[str(v) for v in kio.kid(u, "pins", [""])[1:]] for u in kio.kids(kio.kid(fp, "units") or [], "unit")]
        out[ref] = None if ref in out else (pads, units)
    return out


def unit_groups(pads, units):
    """Sets of units that may trade places: [[(pad, ...) per unit]], shared supply pins left out."""
    many = {p for p in pads if sum(p in u for u in units) > 1}
    kinds = {}
    for u in units:
        if u and all(p in pads for p in u):
            # shared pins must stand at the same places, types must agree pin by pin
            key = tuple((p if p in many else None, pads[p]) for p in u)
            kinds.setdefault(key, []).append(tuple(p for p in u if p not in many))
    return [g for g in kinds.values() if len(g) > 1 and g[0]]


def groups_of(text, spec, warn=None):
    """{ref: "Gatter; 1,2"} -> [[slot, ...]], a slot being a tuple of (ref, pad)."""
    warn, fps, out = [] if warn is None else warn, footprints(text), []
    for ref, how in spec.items():
        if not fps.get(ref):
            warn.append(f"swap: part {ref} not found or not unique")
            continue
        pads, units = fps[ref]
        for part in filter(None, (s.strip() for s in str(how).split(";"))):
            if part.lower() in UNITS:
                g = [[tuple((ref, p) for p in u) for u in g] for g in unit_groups(pads, units)]
                if not g:
                    warn.append(f"swap: {ref} has no exchangeable units (unit data comes from the schematic, KiCad 10)")
                out += g
                continue
            pins = list(dict.fromkeys(p.strip() for p in part.split(",") if p.strip()))
            if len(pins) < 2 or any(p not in pads for p in pins):
                warn.append(f"swap: {ref}: '{part}' names no two pads of this part")
                continue
            out.append([((ref, p),) for p in pins])
    return out


def tree(ps):
    """Length of the spanning tree with octilinear distances."""
    if len(ps) < 2:
        return 0.0
    d = lambda a, b: max(abs(a[0] - b[0]), abs(a[1] - b[1])) + (math.sqrt(2) - 1) * min(abs(a[0] - b[0]), abs(a[1] - b[1]))
    near, total = [d(ps[0], p) for p in ps[1:]], 0.0
    rest = list(ps[1:])
    while rest:
        k = min(range(len(rest)), key=near.__getitem__)
        total += near.pop(k)
        q = rest.pop(k)
        near = [min(n, d(q, p)) for n, p in zip(near, rest)]
    return total


def choose(board, groups, weight, seed=1, rounds=30, keep_nets=(), least=0.0):
    """({(ref, pad): net} of changed pads, estimate before, estimate after)

    Slots with tracks on their nets, or with one of keep_nets, stay as they are.  Descent over exchanges
    of two slots, restarted from random arrangements.  Nothing changes unless
    the nets concerned get shorter by more than the share `least`."""
    fixed = {i.net for i in board.items if i.kind in ("track", "via") and i.net} | set(keep_nets)
    planes = {n for n, _ in board.planes}
    net, where = {}, {}
    for i in board.items:
        if i.kind == "pad" and i.net is not None:
            ref, _, num = i.name.rpartition(".")
            where.setdefault((ref, num), []).append(i.centre)
            net[ref, num] = i.net
    known = lambda slot: all(p in net and net[p] not in fixed for p in slot)
    groups = [g for g in ([s for s in g if known(s)] for g in groups) if len(g) > 1]
    first = dict(net)
    members = {}
    for p, n in net.items():
        if n and n not in planes:
            members.setdefault(n, set()).add(p)
    length = lambda n: weight(n) * tree([c for p in sorted(members[n]) for c in where[p]]) if members.get(n) else 0.0
    price = {n: length(n) for n in members}

    def exchange(s, t):
        """Trade the nets of two slots; returns the change of the estimate."""
        hit = {net[p] for p in s + t if net[p] in members}
        for p, q in zip(s, t):
            for x, n in ((p, net[p]), (q, net[q])):
                if n in members:
                    members[n].discard(x)
        for p, q in zip(s, t):
            net[p], net[q] = net[q], net[p]
        for x in s + t:
            if net[x] in members:
                members[net[x]].add(x)
        old = sum(price[n] for n in hit)
        for n in hit:
            price[n] = length(n)
        return sum(price[n] for n in hit) - old

    start = dict(price)
    before = cost = sum(price.values())
    best, keep = cost, dict(net)
    pairs, rng = [(s, t) for g in groups for i, s in enumerate(g) for t in g[:i]], random.Random(seed)
    for r in range(rounds if pairs else 0):
        if r:
            for _ in range(max(2, len(pairs) // 2 if r % 2 else 3)):
                cost += exchange(*rng.choice(pairs))
        moved = True
        while moved:
            moved = False
            rng.shuffle(pairs)
            for s, t in pairs:
                d = exchange(s, t)
                if d < -1e-9:
                    cost, moved = cost + d, True
                else:
                    exchange(s, t)
        if cost < best - 1e-6:
            best, keep = cost, dict(net)
    new = {p: n for p, n in keep.items() if n != first[p]}
    if before - best <= least * sum(start.get(n, 0) for n in set(new.values())):
        return {}, before, before
    return new, before, best


def swap_file(path, out, spec, weight=None, warn=None, seed=1, keep_nets=(), least=LEAST):
    """Write the board with exchanged nets (and its project file); returns a summary."""
    board = kio.load(path)
    if weight is None:
        weight = lambda n: 1.0
    new, before, after = choose(board, groups_of(board.text, spec, warn), weight, seed, keep_nets=keep_nets, least=least)
    with open(out, "w", encoding="utf-8") as f:
        f.write(rewrite(board.text, new))
    pro = os.path.splitext(path)[0] + ".kicad_pro"
    if os.path.exists(pro):
        shutil.copy(pro, os.path.splitext(out)[0] + ".kicad_pro")
    return {"pads": [[r, p, n] for (r, p), n in sorted(new.items())], "estimate_before": round(before, 2), "estimate_after": round(after, 2)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pcb")
    ap.add_argument("--out", required=True)
    ap.add_argument("--swap", action="append", default=[], metavar="REF=HOW")
    a = ap.parse_args()
    notes = []
    print(swap_file(a.pcb, a.out, dict(s.split("=", 1) for s in a.swap), warn=notes))
    for n in notes:
        print("warning:", n, file=sys.stderr)
