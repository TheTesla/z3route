"""Checks a proof of "unsat" from exact_layers.cpp.

  LAYERS_PROOF=proof.txt exact_layers 60 1 [a b [va vb]] < model.txt
  python experiments/check_proof.py model.txt proof.txt [a b [va vb]]

Reads the model and the steps, shares no code with the solver and needs nothing
but Python.  To be trusted: this file, and that the model describes the board.

A cell (lattice point or centre of a unit square, per layer) has at most one
owner.  A net owns its pads; obstacles are denied to nets.  On top of that
  p  "without one of these cells trace t has no path": all points a trace can
     reach are computed here, with the bends, vias, segments and widths of the model;
  c  a clause that follows from earlier steps: suppose all its literals are
     false, go through the named steps, each must force one more or be violated;
  u  a literal forced for good;  e  the contradiction;
  x  two nets that take turns on the edge of a one-layer board.
Steps that the end does not depend on are skipped.
"""
import argparse
import json
import sys
import time


class Wrong(Exception):
    """The proof does not prove it."""


def need(ok, text):
    if not ok:
        raise Wrong(text)


def octagon(a, b, u, v):
    """Is the point u, v (doubled) in the closed octagon |x|, |y| <= a, |x| + |y| <= b?"""
    return abs(u) <= 2 * a and abs(v) <= 2 * a and abs(u) + abs(v) <= 2 * b


class Model:
    def __init__(self, text, width=()):
        rows = [r.split() for r in text.splitlines() if r.strip()]
        T, n, self.X, self.Y, self.L, vias = map(int, rows[0])
        self.K, self.M = n - 1, vias if self.L > 1 else 0
        self.traces = [tuple(map(int, r)) for r in rows[1:T + 1]]
        need(len(self.traces) == T and all(len(t) == 7 for t in self.traces), "bad model")
        self.N = max(t[0] for t in self.traces) + 1
        a, b, va, vb = (list(width) + list(width) if len(width) == 2 else list(width)) or (0, 0, 0, 0)
        self.width = [(a, b, va, vb)] * T
        self.blocks = []
        for r in rows[T + 1:]:
            q = list(map(int, r[1:]))
            if r[0] == "w":
                self.width[q[0]] = tuple(q[1:])
            else:
                need(r[0] in "odv" and len(q) == 7, "bad model")
                self.blocks.append((r[0], *q))
        self.W, self.H = self.X + 1, self.Y + 1
        self.A = self.W * self.H
        self.C = 2 * self.L * self.A


class Checker:
    """Bit sets of points or squares of a layer are integers: bit (y + m) * S + x + m, with empty margins so that shifts cannot wrap."""

    def __init__(self, model):
        self.m = m = model
        self.margin = max(max(w) for w in m.width) + 2
        self.S = m.W + 2 * self.margin
        self.owner = {}                                      # cells with a known owner
        self.denied = [bytearray(m.C) for _ in range(m.N)]
        zero = lambda: [[0, 0] for _ in range(m.L)]
        self.fresh = [zero() for _ in range(m.N)]            # denied for good, per net, layer and kind; not yet in shut
        self.shut = [{"line": zero(), "drill": zero()} for _ in range(m.N)]       # where the middle of a track or via cannot be
        self.offsets = {}
        self.over = False                                    # contradiction reached
        self.novia = [0] * m.N

    def bit(self, x, y):
        return 1 << (y + self.margin) * self.S + x + self.margin

    def box(self, a):
        """Middles whose octagon stays on the board."""
        m = self.m
        if 2 * a > min(m.X, m.Y):
            return 0
        row = ((1 << m.W - 2 * a) - 1) << a + self.margin
        return sum(row << (y + self.margin) * self.S for y in range(a, m.H - a))

    # --- facts for good ---
    def start(self):
        m = self.m
        marks = {}                                           # obstacles first as bytes per row: much faster than bit by bit
        for kind, net, layer, x0, y0, x1, y1, cut in m.blocks:
            for l in range(m.L) if layer < 0 else (layer,):
                for f in (0, 1):
                    for y in range(max(0, y0), min(m.Y, y1) + 1):
                        v = 2 * y + f
                        up = min(v - 2 * y0, 2 * y1 - v)
                        if up < 0:
                            continue
                        side = max(0, 2 * cut - up)          # distance from left and right that the cut corners need
                        lo, hi = max(0, -(-(2 * x0 + side - f) // 2)), min(m.X, (2 * x1 - side - f) // 2)
                        if lo > hi:
                            continue
                        if kind == "v":
                            if not f:
                                self.novia[net] |= ((1 << hi - lo + 1) - 1) << (y + self.margin) * self.S + lo + self.margin
                            continue
                        for i in range(m.N):
                            if (i != net) == (kind == "o"):
                                c = (2 * l + f) * m.A + y * m.W + lo
                                self.denied[i][c:c + hi - lo + 1] = b"\1" * (hi - lo + 1)
                                marks.setdefault((i, l, f, y), []).append((lo, hi))
        for (i, l, f, y), runs in marks.items():
            row = 0
            for lo, hi in runs:
                row |= ((1 << hi - lo + 1) - 1) << lo
            self.fresh[i][l][f] |= row << (y + self.margin) * self.S + self.margin
        for net, *ends in m.traces:
            a, b = m.width[net][:2]
            for x, y, layer in (ends[:3], ends[3:]):
                if min(x, y, m.X - x, m.Y - y) < a:
                    self.over = True                         # the pad does not fit on the board
                    return
                for l in range(m.L) if layer == -1 else () if layer == -2 else (layer,):
                    for f in (0, 1):
                        for u in range(x - a - 1, x + a + 1):
                            for v in range(y - a - 1, y + a + 1):
                                if octagon(a, b, 2 * (u - x) + f, 2 * (v - y) + f):
                                    self.fix(2 * (((2 * l + f) * m.A + v * m.W + u) * m.N + net))

    def fix(self, lit):
        """The literal holds for good."""
        m = self.m
        c, i = divmod(lit >> 1, m.N)
        need(0 <= c < m.C, "no such cell")
        if lit & 1:
            self.over |= self.owner.get(c) == i
            self.deny(i, c)
        else:
            self.over |= self.owner.get(c, i) != i or self.denied[i][c] != 0
            self.owner[c] = i
            for j in range(m.N):
                if j != i:
                    self.deny(j, c)

    def deny(self, i, c):
        if not self.denied[i][c]:
            self.denied[i][c] = 1
            k, p = divmod(c, self.m.A)
            self.fresh[i][k // 2][k % 2] |= self.bit(p % self.m.W, p // self.m.W)

    # --- geometry ---
    def spread(self, cells, a, b, f):
        """Middles (points for f = 0, squares for f = 1) whose octagon meets one of the cells = [points, squares]."""
        out = 0
        for g in (0, 1):
            if not cells[g]:
                continue
            if (a, b, f, g) not in self.offsets:
                self.offsets[a, b, f, g] = [dy * self.S + dx for dx in range(-a - 1, a + 2) for dy in range(-a - 1, a + 2) if octagon(a, b, 2 * dx + g - f, 2 * dy + g - f)]
            for o in self.offsets[a, b, f, g]:
                out |= cells[g] >> o if o >= 0 else cells[g] << -o
        return out

    def blocked(self, net, cells, shape, f, l):
        a, b = self.m.width[net][:2] if shape == "line" else self.m.width[net][2:]
        return self.spread(cells[l], a, b, f)

    def path(self, t, extra):
        """Can trace t reach its end when its net is denied everything it is denied for good, and the cells extra?"""
        m = self.m
        net, sx, sy, sl, ex, ey, el = m.traces[t]
        shut = self.shut[net]
        kinds = [("line", 0), ("line", 1)] + [("drill", 0)] * (m.M > 0)
        if any(any(q) for q in self.fresh[net]):
            for shape, f in kinds:
                for l in range(m.L):
                    shut[shape][l][f] |= self.blocked(net, self.fresh[net], shape, f, l)
            self.fresh[net] = [[0, 0] for _ in range(m.L)]
        more = [[0, 0] for _ in range(m.L)]
        for c in extra:
            k, p = divmod(c, m.A)
            more[k // 2][k % 2] |= self.bit(p % m.W, p // m.W)
        a, va = m.width[net][0], m.width[net][2]
        if ("box", a) not in self.offsets:
            self.offsets["box", a] = self.box(a)
        if ("box", va) not in self.offsets:
            self.offsets["box", va] = self.box(va)
        S = self.S
        point = [self.offsets["box", a] & ~(shut["line"][l][0] | self.blocked(net, more, "line", 0, l)) for l in range(m.L)]
        square = [shut["line"][l][1] | self.blocked(net, more, "line", 1, l) for l in range(m.L)]
        via = self.offsets["box", va] & ~self.novia[net] if m.M else 0
        if via:
            for l in range(m.L):
                via &= ~(shut["drill"][l][0] | self.blocked(net, more, "drill", 0, l))
        shift = lambda s, o: s << o if o >= 0 else s >> -o
        steps = ((0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1))
        enter = []                                           # per layer and direction: points that a step in this direction may arrive at
        for l in range(m.L):
            row = []
            for dx, dy in steps:
                e = point[l]
                if dx and dy:                                # the square passed lies, named by its lower left corner, at the lesser x and y
                    e &= ~shift(square[l], S * (dy > 0) + (dx > 0))
                row.append(e)
            enter.append(row)
        target = self.bit(ex, ey)
        s = self.bit(sx, sy)
        # begin[v, l, d]: points from which a segment in direction d may start, not used with fewer segments before
        begin = {(0, l, d): s & point[l] for l in range(m.L) if sl < 0 or sl == l for d in range(8)}
        done = {}
        for _ in range(m.K):
            arrive = {}
            for (v, l, d), g in begin.items():
                g &= ~done.get((v, l, d), 0)
                if not g:
                    continue
                done[v, l, d] = done.get((v, l, d), 0) | g
                o, free = steps[d][1] * S + steps[d][0], enter[l][d]
                f, k = shift(g, o) & free, 1
                while True:                                  # all lengths; free: the last k steps before a point are free
                    q = f | shift(f, k * o) & free
                    if q == f and k > 1:
                        break
                    free &= shift(free, k * o)
                    f, k = q, 2 * k
                    if not free:
                        break
                if f:
                    arrive[v, l, d] = f
            begin = {}
            for (v, l, d), f in arrive.items():
                if f & target and (el < 0 or el == l):
                    return True
                for e in ((d + 1) % 8, (d + 7) % 8):
                    begin[v, l, e] = begin.get((v, l, e), 0) | f
                if v < m.M and f & via:
                    for q in range(m.L):
                        if q != l:
                            for e in range(8):
                                begin[v + 1, q, e] = begin.get((v + 1, q, e), 0) | f & via
        return False

    # --- clauses ---
    def follows(self, clause, reasons):
        """Suppose every literal is false; do the reasons, in this order, end in a contradiction?"""
        N, own, no = self.m.N, {}, set()

        def suppose(lit):                                    # True: contradiction
            c, i = divmod(lit >> 1, N)
            if lit & 1:
                no.add(lit >> 1)
                return own.get(c, self.owner.get(c)) == i
            bad = own.get(c, self.owner.get(c, i)) != i or self.denied[i][c] or lit >> 1 in no
            own[c] = i
            return bad

        def value(lit):                                      # True, False or None
            c, i = divmod(lit >> 1, N)
            o = own.get(c, self.owner.get(c))
            holds = o == i if o is not None else False if self.denied[i][c] or lit >> 1 in no else None
            return holds if holds is None or not lit & 1 else not holds

        for lit in clause:
            if suppose(lit ^ 1):
                return True
        for r in reasons:
            left = []
            for lit in r:
                q = value(lit)
                if q:
                    break
                if q is None:
                    left.append(lit)
            else:
                if not left:
                    return True
                if len(left) > 1 or suppose(left[0]):
                    return len(left) == 1
        return False

    def turns(self, t, u):
        """Do the connected pieces of traces t and u take turns on the edge of the board?"""
        m = self.m
        need(m.L == 1, "more than one layer")

        def places(t):
            net, group = m.traces[t][0], {m.traces[t][1:3]}
            while True:
                more = {p for q in m.traces if q[0] == net and {q[1:3], q[4:6]} & group for p in (q[1:3], q[4:6])}
                if more <= group:
                    break
                group |= more
            a = m.width[net][0]
            out = []
            for x, y in group:                               # anticlockwise from the lower left corner
                x0, y0 = x == a, y == a
                x1, y1 = x == m.X - a, y == m.Y - a
                if y0 or x1 or y1 or x0:
                    out.append((0, x) if y0 else (1, y) if x1 else (2, -x) if y1 else (3, -y))
            return net, out
        (n, p), (o, q) = places(t), places(u)
        need(n != o, "the same net")
        order = "".join(s for _, s in sorted([(z, "a") for z in p] + [(z, "b") for z in q]))
        need(len(set(p) & set(q)) == 0, "two pads at one place")
        return sum(x != y for x, y in zip(order, order[1:] + order[:1])) >= 4


def check(model, proof, width=()):
    """Raises Wrong unless the proof holds.  Returns numbers of steps."""
    m = Model(model, width)
    k = Checker(m)
    k.start()
    lines = [r.split() for r in proof.splitlines()]
    count = {"steps": 0, "no_path": 0, "clauses": 0, "forced": 0}
    if k.over:
        return count                                         # pads and obstacles alone contradict each other
    steps = [None]                                           # (literals, ids)
    for r in lines:
        if r[0] == "p":
            steps.append((list(map(int, r[2:])), []))
        elif r[0] == "c":
            q = r.index(":")
            steps.append((list(map(int, r[1:q])), list(map(int, r[q + 1:]))))
            need(all(0 < i < len(steps) - 1 for i in steps[-1][1]), "a step rests on a later one")
    used = [False] * len(steps)
    for r in lines:                                          # facts for good count as used: every "p" builds on them
        if r[0] in "ue":
            i = int(r[-1])
            need(0 <= i < len(steps), "no such step")
            used[i] = True
    for i in range(len(steps) - 1, 0, -1):
        lits, why = steps[i]
        if len(lits) == 1:
            used[i] = True
        if used[i]:
            for j in why:
                used[j] = True
    n = 0
    for r in lines:
        if r[0] in "pc":
            n += 1
            lits, why = steps[n]
            if not used[n]:
                continue
            need(all(0 <= q < 2 * m.C * m.N for q in lits), f"step {n}: no such cell")
            if r[0] == "p":
                t = int(r[1])
                need(0 <= t < len(m.traces), f"step {n}: no such trace")
                need(all(not q & 1 and (q >> 1) % m.N == m.traces[t][0] for q in lits), f"step {n}: cells of another net")
                need(not k.path(t, [(q >> 1) // m.N for q in lits]), f"step {n}: trace {t} has a path")
                count["no_path"] += 1
            else:
                need(k.follows(lits, [steps[i][0] for i in why]), f"step {n} does not follow")
                count["clauses"] += 1
            if not lits:
                k.over = True
            if len(lits) == 1:
                k.fix(lits[0])
        elif r[0] == "u":
            lit, i = int(r[1]), int(r[2])
            need(0 < i <= n, "forced by a later step")
            need(lit in steps[i][0] and k.follows([lit], [steps[i][0]]), f"literal {lit} is not forced by step {i}")
            k.fix(lit)
            count["forced"] += 1
        elif r[0] == "e":
            i = int(r[1])
            need(i <= n, "ends with a later step")
            k.over |= i > 0 and k.follows([], [steps[i][0]])
        elif r[0] == "x":
            t, u = int(r[1]), int(r[2])
            need(0 <= min(t, u) and max(t, u) < len(m.traces) and k.turns(t, u), "the nets do not take turns")
            k.over = True
        else:
            raise Wrong("unknown step")
        if k.over:
            count["steps"] = len(steps) - 1
            return count
    raise Wrong("no contradiction at the end")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model")
    ap.add_argument("proof")
    ap.add_argument("width", nargs="*", type=int, help="as given to the solver")
    a = ap.parse_args()
    t0 = time.perf_counter()
    try:
        with open(a.model) as f, open(a.proof) as g:
            r = {"proved": True, **check(f.read(), g.read(), a.width)}
    except (Wrong, ValueError, IndexError) as e:
        r = {"proved": False, "message": str(e)}
    r["t_s"] = round(time.perf_counter() - t0, 3)
    print(json.dumps(r))
    sys.exit(not r["proved"])


if __name__ == "__main__":
    main()
