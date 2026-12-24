"""exact_layers.cpp against a complete enumeration written independently, and
against exact_route.cpp on one layer."""
import json
import os
import random
import subprocess
import sys
import unittest

from shapely.geometry import MultiPoint, box
from shapely.ops import unary_union

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_exact

DIR = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]


def solve(traces, n, X, Y, L, M, limit=60, seed=1, width=(), widths=None, blocks=()):
    """traces: (net, sx, sy, sl, ex, ey, el); width: a, b of tracks and a, b of vias;
    widths: {net: the same for one net}; blocks: (net, layer, x0, y0, x1, y1, cut), optionally
    with the kind o, d or v as an eighth value"""
    text = f"{len(traces)} {n} {X} {Y} {L} {M}\n" + "".join(" ".join(map(str, t)) + "\n" for t in traces)
    text += "".join("w %d %d %d %d %d\n" % (i, *w) for i, w in (widths or {}).items()) + "".join("%s %d %d %d %d %d %d %d\n" % (o[7] if len(o) > 7 else "o", *o[:7]) for o in blocks)
    return json.loads(subprocess.run([run_exact.binary("exact_layers.cpp"), str(limit), str(seed), *map(str, width)], input=text, capture_output=True, text=True, check=True).stdout)


def cells_of(p, n, X, Y, L, M):
    """Doubled coordinates (so square centres are integers) of a polyline with layers; raises if it breaks a rule."""
    cells, before, segs, vias = {(2 * p[0][0], 2 * p[0][1], p[0][2])}, None, 0, 0
    for a, b in zip(p, p[1:]):
        if a[2] != b[2]:
            assert a[:2] == b[:2] and before is not None, "via not between two segments"
            cells |= {(2 * a[0], 2 * a[1], l) for l in range(L)}
            before, vias = "via", vias + 1
            continue
        dx, dy = b[0] - a[0], b[1] - a[1]
        k = max(abs(dx), abs(dy))
        assert k and (dx == 0 or dy == 0 or abs(dx) == abs(dy)), "not octilinear"
        d = DIR.index((dx // k, dy // k))
        assert before in (None, "via") or (d - before) % 8 in (1, 7), "bend is not 45 degrees"
        cells |= {(2 * a[0] + s * DIR[d][0], 2 * a[1] + s * DIR[d][1], a[2]) for s in range(2 * k + 1)}
        before, segs = d, segs + 1
    assert before != "via" and segs <= n - 1 and vias <= M, "too long"
    assert all(0 <= x <= 2 * X and 0 <= y <= 2 * Y and 0 <= l < L for x, y, l in cells), "outside"
    return frozenset(cells)


def pads(t, L):
    return {(2 * t[k], 2 * t[k + 1], l) for k in (1, 4) for l in range(L) if t[k + 2] in (-1, l)}                # -2 reserves nothing


def check(traces, paths, n, X, Y, L, M):
    owner = {}
    for t, p in zip(traces, paths):
        assert tuple(p[0][:2]) == t[1:3] and t[3] in (-2, -1, p[0][2]) and tuple(p[-1][:2]) == t[4:6] and t[6] in (-2, -1, p[-1][2]), "wrong ends"
        for c in cells_of([tuple(q) for q in p], n, X, Y, L, M) | pads(t, L):
            assert owner.setdefault(c, t[0]) == t[0], "two nets touch"


def all_paths(t, n, X, Y, L, M):
    """Cell sets of every path of a trace, by plain recursion."""
    out = set()

    def go(x, y, l, turn, segs, vias, cells):
        for d in range(8) if turn is None else ((turn + 1) % 8, (turn - 1) % 8):
            new, px, py = set(cells), x, y
            while True:
                qx, qy = px + DIR[d][0], py + DIR[d][1]
                if not (0 <= qx <= X and 0 <= qy <= Y):
                    break
                new |= {(px + qx, py + qy, l), (2 * qx, 2 * qy, l)}
                px, py = qx, qy
                if (px, py) == t[4:6] and t[6] in (-2, -1, l):
                    out.add(frozenset(new | pads(t, L)))
                if segs + 1 < n - 1:
                    go(px, py, l, d, segs + 1, vias, new)
                    if vias < M:
                        for m in range(L):
                            if m != l:
                                go(px, py, m, None, segs + 1, vias + 1, new | {(2 * px, 2 * py, k) for k in range(L)})
    for l in range(L):
        if t[3] in (-2, -1, l):
            go(t[1], t[2], l, None, 0, 0, {(2 * t[1], 2 * t[2], l)})
    small = []                                               # a superset of another path is never needed
    for c in sorted(out, key=len):
        if not any(s <= c for s in small):
            small.append(c)
    return small


def possible(traces, *board):
    if any(a[0] != b[0] and pads(a, board[3]) & pads(b, board[3]) for a in traces for b in traces):
        return False
    lists = sorted(((t[0], all_paths(t, *board)) for t in traces), key=lambda x: len(x[1]))

    def go(k, used):
        if k == len(lists):
            return True
        net, ps = lists[k]
        foreign = set().union(*(c for i, c in used if i != net)) if used else set()
        return any(not (p & foreign) and go(k + 1, used + [(net, p)]) for p in ps)
    return go(0, [])


def octagon(x, y, a, b):
    return [(x + i * u, y + j * v) for u, v in ((a, b - a), (b - a, a)) for i in (1, -1) for j in (1, -1)]


def areas(p, t, L, width):
    """Covered area per layer, from convex hulls (shapely), pads included."""
    a, b, va, vb = width
    out = [[] for _ in range(L)]
    for u, v in zip(p, p[1:]):
        if u[2] == v[2]:
            out[u[2]].append(MultiPoint(octagon(*u[:2], a, b) + octagon(*v[:2], a, b)).convex_hull)
        else:
            for o in out:
                o.append(MultiPoint(octagon(*u[:2], va, vb)).convex_hull)
    for x, y, l in pads(t, L):
        out[l].append(MultiPoint(octagon(x // 2, y // 2, a, b)).convex_hull)
    return [unary_union(o) for o in out]


def apart(A, B):
    return not any(u.intersects(v) for u, v in zip(A, B))


def lines(t, n, X, Y, L, M, width):
    """Every path of a trace as a polyline whose area stays on the board."""
    a, va, out = width[0], width[2], []

    def go(p, turn, segs, vias):
        for d in range(8) if turn is None else ((turn + 1) % 8, (turn - 1) % 8):
            x, y, l = p[-1]
            while True:
                x, y = x + DIR[d][0], y + DIR[d][1]
                if not (a <= x <= X - a and a <= y <= Y - a):
                    break
                q = p + [(x, y, l)]
                if (x, y) == t[4:6] and t[6] in (-2, -1, l):
                    out.append(q)
                if segs + 1 < n - 1:
                    go(q, d, segs + 1, vias)
                    if vias < M and va <= x <= X - va and va <= y <= Y - va:
                        for m in set(range(L)) - {l}:
                            go(q + [(x, y, m)], None, segs + 1, vias + 1)
    if all(a <= t[k] <= X - a and a <= t[k + 1] <= Y - a for k in (1, 4)):
        for l in range(L):
            if t[3] in (-2, -1, l):
                go([(t[1], t[2], l)], None, 0, 0)
    return out


def block_areas(o, L):
    _, l, x0, y0, x1, y1, c = o[:7]
    c = min(c, (x1 - x0) / 2, (y1 - y0) / 2)                 # the tests only use cuts that leave a full octagon
    g = MultiPoint([(x0 + c, y0), (x1 - c, y0), (x1, y0 + c), (x1, y1 - c), (x1 - c, y1), (x0 + c, y1), (x0, y1 - c), (x0, y0 + c)]).convex_hull
    return [g if l in (-1, k) else box(-9, -9, -8, -8) for k in range(L)]


def stops(o, net):
    return (o[0] == net) == (o[7:] == ("d",)) and o[7:] != ("v",)


def via_banned(p, net, blocks, L):
    from shapely.geometry import Point
    return any(o[7:] == ("v",) and o[0] == net and any(g.intersects(Point(u[:2])) for g in block_areas(o, L)) for o in blocks for u, v in zip(p, p[1:]) if u[2] != v[2])


def possible_wide(traces, n, X, Y, L, M, width, widths=None, blocks=()):
    """Tries all combinations of paths by their areas."""
    lists = []
    default, widths = width, widths or {}
    for t in traces:
        width = widths.get(t[0], default)
        bars = [block_areas(o, L) for o in blocks if stops(o, t[0])] + [[MultiPoint(octagon(x // 2, y // 2, *widths.get(o[0], default)[:2])).convex_hull if l == k else box(-9, -9, -8, -8) for k in range(L)]
                                             for o in traces if o[0] != t[0] for x, y, l in pads(o, L)]
        seen = {}
        for p in lines(t, n, X, Y, L, M, width):
            g = areas(p, t, L, width)
            if via_banned(p, t[0], blocks, L):
                continue
            if all(apart(g, b) for b in bars):
                seen.setdefault(tuple(s.normalize().wkb for s in g), g)
        lists.append((t[0], sorted(seen.values(), key=lambda g: sum(s.area for s in g))))
    lists.sort(key=lambda x: len(x[1]))

    def go(k, used):
        return k == len(lists) or any(all(i == lists[k][0] or apart(g, u) for i, u in used) and go(k + 1, used + [(lists[k][0], g)]) for g in lists[k][1])
    return go(0, [])


def check_wide(traces, paths, n, X, Y, L, M, width, widths=None, blocks=()):
    done, default = [], width
    for t, p in zip(traces, paths):
        width = (widths or {}).get(t[0], default)
        p = [tuple(q) for q in p]
        assert p[0][:2] == t[1:3] and t[3] in (-2, -1, p[0][2]) and p[-1][:2] == t[4:6] and t[6] in (-2, -1, p[-1][2]), "wrong ends"
        cells_of(p, n, X, Y, L, M)                           # bends, vias, number of segments
        g = areas(p, t, L, width)
        assert all(s.is_empty or box(0, 0, X, Y).covers(s) for s in g), "outside"
        assert all(i == t[0] or apart(g, u) for i, u in done), "two nets touch"
        assert all(not stops(o, t[0]) or apart(g, block_areas(o, L)) for o in blocks) and not via_banned(p, t[0], blocks, L), "obstacle touched"
        done.append((t[0], g))


def random_case(rng, L):
    X, Y, n = rng.randint(2, 3), rng.randint(2, 4), rng.randint(3, 4)
    M = rng.randint(0, 1) if L > 1 else 0
    spots = [(x, y) for x in range(X + 1) for y in range(Y + 1)]
    rng.shuffle(spots)
    traces, net = [], 0
    while len(traces) < 5 and len(spots) >= 3:
        root = (*spots.pop(), rng.randint(-1, L - 1))
        for _ in range(rng.choice((1, 1, 2))):
            traces.append((net, *root, *spots.pop(), rng.randint(-1, L - 1)))
        net += 1
        if len(traces) >= 2 and rng.random() < 0.25:
            break
    return traces, n, X, Y, L, M


class Layers(unittest.TestCase):
    def test_against_enumeration(self):
        seen = {}
        for seed in range(int(os.environ.get("CASES", 300))):
            rng = random.Random(seed)
            case = random_case(rng, rng.choice((1, 2, 2, 3)))
            r, want = solve(*case, seed=seed), possible(*case)
            self.assertEqual(r["result"], "sat" if want else "unsat", (seed, case))
            if want:
                check(case[0], r["paths"], *case[1:])
            branch = len({t[0] for t in case[0]}) < len(case[0])
            key = r["result"], "layers" if case[4] > 1 else "one layer", "branches" if branch else "two pins"
            seen[key] = seen.get(key, 0) + 1
        print(seen)
        self.assertEqual(len(seen), 8, seen)                 # every combination occurs

    def test_width_against_enumeration(self):
        seen = {}
        for seed in range(int(os.environ.get("WIDE", 200))):
            rng = random.Random(seed)
            L = rng.choice((1, 2, 2))
            a, b = rng.choice(((1, 1), (1, 2), (2, 3)))
            width = (a, b, *rng.choice(((a, b), (a + 1, a + 1), (a + 1, a + 2))))
            X, Y = rng.randint(6, 8) + a, rng.randint(6, 8) + a
            n, M = (3, 1) if L > 1 else (4, 0)
            traces, taken = [], []
            for net in range(rng.choice((2, 2, 3))):
                p = []
                for _ in range(rng.choice((2, 2, 3))):
                    for _ in range(50):                      # pads of different nets apart, or nearly every case is trivially unsolvable
                        x, y = rng.randint(a, X - a), rng.randint(a, Y - a)
                        if all(max(abs(x - u), abs(y - v)) > (2 * a if m != net else 0) for u, v, m in taken):
                            taken.append((x, y, net))
                            p.append((x, y, rng.randint(-1, L - 1)))
                            break
                number = len({t[0] for t in traces})
                traces += [(number, *p[0], *q) for q in p[1:]]
            if len({t[0] for t in traces}) < 2:
                continue
            r, want = solve(traces, n, X, Y, L, M, seed=seed, width=width), possible_wide(traces, n, X, Y, L, M, width)
            self.assertEqual(r["result"], "sat" if want else "unsat", (seed, traces, n, X, Y, L, M, width))
            if want:
                check_wide(traces, r["paths"], n, X, Y, L, M, width)
            seen[r["result"], L] = seen.get((r["result"], L), 0) + 1
        print("width", seen)
        self.assertEqual(len(seen), 4, seen)

    def test_obstacles_and_widths_per_net(self):
        seen = {}
        for seed in range(int(os.environ.get("BLOCKS", 200))):
            rng = random.Random(seed)
            L = rng.choice((1, 2, 2))
            X, Y = rng.randint(7, 10), rng.randint(7, 10)
            n, M = (3, 1) if L > 1 else (4, 0)
            widths = {}
            for net in range(rng.choice((1, 2, 2, 3))):
                a, b = rng.choice(((0, 0), (1, 1), (1, 2), (2, 3)))
                widths[net] = (a, b, *rng.choice(((a, b), (a + 1, a + 1), (a + 1, a + 2))))
            traces, taken = [], []
            for net, w in widths.items():
                a, p = w[0], []
                while len(p) < 2 or len(p) < 3 and rng.random() < 0.3:
                    x, y = rng.randint(a, X - a), rng.randint(a, Y - a)
                    if rng.random() < 0.05 or all(max(abs(x - u), abs(y - v)) > (a + c if m != net else 0) for u, v, c, m in taken):
                        if (x, y) not in [q[:2] for q in p]:
                            taken.append((x, y, a, net))
                            p.append((x, y, rng.randint(-2, L - 1)))
                traces += [(net, *p[0], *q) for q in p[1:]]
            blocks = []
            for _ in range(rng.randint(1, 4)):
                x, y, w, h = rng.randint(-1, X), rng.randint(-1, Y), rng.randint(0, 5), rng.randint(0, 3)
                kind = rng.choice("odv")
                blocks.append((rng.randint(-1 if kind == "o" else 0, max(widths)), -1 if kind == "v" else rng.randint(-1, L - 1), x, y, x + w, y + h, rng.randint(0, min(w, h) // 2), kind))
            case = traces, n, X, Y, L, M
            r, want = solve(*case, seed=seed, widths=widths, blocks=blocks), possible_wide(*case, None, widths, blocks)
            self.assertEqual(r["result"], "sat" if want else "unsat", (seed, case, widths, blocks))
            if want:
                check_wide(traces, r["paths"], n, X, Y, L, M, None, widths, blocks)
            seen[r["result"], L] = seen.get((r["result"], L), 0) + 1
        print("obstacles", seen)
        self.assertEqual(len(seen), 4, seen)

    def test_width_against_exact_route(self):
        """One layer, larger boards: same answers as the older solver; layouts checked by areas."""
        import run_wide
        count = {}
        for seed in range(int(os.environ.get("BOARDS", 12)) * 2):
            rng = random.Random(seed)
            a, b = rng.choice(((1, 2), (2, 3), (3, 4)))
            X, T = 30, rng.randint(2, 5)
            p = [(rng.randint(a, X - a), rng.randint(a, X - a)) for _ in range(2 * T)]
            if len(set(p)) < 2 * T:
                continue
            old = run_wide.solve(list(zip(p[:T], p[T:])), 5, X, X, a, b, 10, seed)["result"]
            traces = [(i, *p[i], 0, *p[T + i], 0) for i in range(T)]
            new = solve(traces, 5, X, X, 1, 0, 10, seed, (a, b))
            if new["result"] == "sat":
                check_wide(traces, new["paths"], 5, X, X, 1, 0, (a, b, a, b))
            count[old, new["result"]] = count.get((old, new["result"]), 0) + 1
            self.assertNotEqual({old, new["result"]}, {"sat", "unsat"}, seed)
        print("width, exact_route", count)

    def test_against_exact_route(self):
        """One layer, two pins: the same answers as the solver for the original formula."""
        from exact_boards import board
        count = {}
        for name in [f"{k}{s}" for k in ("rand", "tight") for s in range(int(os.environ.get("BOARDS", 12)))]:
            b = board(name)
            old = run_exact.solve(b, 20)
            traces = [(i, *map(int, s), 0, *map(int, e), 0) for i, (s, e) in enumerate(zip(b.starts, b.ends))]
            new = solve(traces, b.n, b.xlim[1], b.ylim[1], 1, 0, 20)
            count[old["result"], new["result"]] = count.get((old["result"], new["result"]), 0) + 1
            if new["result"] == "sat":
                check(traces, new["paths"], b.n, b.xlim[1], b.ylim[1], 1, 0)
            self.assertNotIn({old["result"], new["result"]}, [{"sat", "unsat"}], name)
        print(count)

    def test_interleaved_on_the_edge(self):
        """Nets that take turns on the board edge must cross on one layer; two layers, or a pad off the edge, leave a way."""
        def nets(y):
            return [(0, 0, 10, 0, 20, 10, 0), (1, 10, 0, 0, 10, y, 0)]
        assert solve(nets(20), 25, 20, 20, 1, 0, limit=5)["result"] == "unsat"
        for y, layers in ((18, 1), (20, 2)):
            r = solve(nets(y), 25, 20, 20, layers, 2, limit=5)
            assert r["result"] == "sat", (y, layers, r["result"])
            check(nets(y), r["paths"], 25, 20, 20, layers, 2)
        # the same net in two unconnected pieces, one on each side: no crossing needed
        t = [(0, 0, 10, 0, 10, 0, 0), (0, 20, 10, 0, 10, 20, 0), (1, 0, 20, 0, 20, 0, 0)]
        assert solve(t, 25, 20, 20, 1, 0, limit=5)["result"] == "sat"


if __name__ == "__main__":
    unittest.main()
