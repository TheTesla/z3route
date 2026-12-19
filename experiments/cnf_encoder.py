"""Pure-Python Tseitin CNF encoder for the Centerline model (no z3).

Bit-vectors are lists of SAT literals (LSB first); True/False are the literal
TRUE / -TRUE.  All operations build only Boolean gates and return literals.
"""
class CNF:
    def __init__(self):
        self.nvars = 0
        self.clauses = []
        self.T = self.new_var()
        self.F = -self.T
        self.clauses.append([self.T])

    def new_var(self):
        self.nvars += 1
        return self.nvars

    def add_clause(self, lits):
        if any(x == self.T for x in lits):
            return
        out = []
        seen = set()
        for x in lits:
            if x == self.F:
                continue
            if -x in seen:
                return  # tautology
            if x not in seen:
                seen.add(x)
                out.append(x)
        if not out:
            out = [self.F]  # force contradiction
        self.clauses.append(out)

    def AND(self, a, b):
        if a == self.F or b == self.F:
            return self.F
        if a == self.T:
            return b
        if b == self.T:
            return a
        if a == b:
            return a
        if a == -b:
            return self.F
        v = self.new_var()
        self.add_clause([-a, -b, v])
        self.add_clause([a, -v])
        self.add_clause([b, -v])
        return v

    def OR(self, a, b):
        if a == self.T or b == self.T:
            return self.T
        if a == self.F:
            return b
        if b == self.F:
            return a
        if a == b:
            return a
        if a == -b:
            return self.T
        v = self.new_var()
        self.add_clause([a, b, -v])
        self.add_clause([-a, v])
        self.add_clause([-b, v])
        return v

    def XOR(self, a, b):
        if a == self.T:
            return -b
        if b == self.T:
            return -a
        if a == self.F:
            return b
        if b == self.F:
            return a
        if a == b:
            return self.F
        if a == -b:
            return self.T
        v = self.new_var()
        self.add_clause([-a, -b, -v])
        self.add_clause([a, b, -v])
        self.add_clause([a, -b, v])
        self.add_clause([-a, b, v])
        return v

    def ITE(self, c, a, b):
        if c == self.T:
            return a
        if c == self.F:
            return b
        if a == b:
            return a
        if a == self.T and b == self.F:
            return c
        if a == self.F and b == self.T:
            return -c
        if a == self.T:
            return self.OR(c, b)
        if b == self.F:
            return self.AND(c, a)
        if a == self.F:
            return self.AND(-c, b)
        if b == self.T:
            return self.OR(-c, a)
        v = self.new_var()
        self.add_clause([-c, -a, v])
        self.add_clause([-c, a, -v])
        self.add_clause([c, -b, v])
        self.add_clause([c, b, -v])
        return v

    def and_many(self, lits):
        res = self.T
        for x in lits:
            res = self.AND(res, x)
        return res

    def or_many(self, lits):
        res = self.F
        for x in lits:
            res = self.OR(res, x)
        return res

    def new_bits(self, w):
        return [self.new_var() for _ in range(w)]

    def const_bits(self, val, w):
        mask = (1 << w) - 1
        v = val & mask
        return [self.T if (v >> i) & 1 else self.F for i in range(w)]

    def eq_bits(self, a, b):
        return self.and_many([-self.XOR(x, y) for x, y in zip(a, b)])

    def eq_const(self, a, val, w):
        cb = self.const_bits(val, w)
        return self.and_many([x if c == self.T else -x for x, c in zip(a, cb)])

    def mux_vec(self, c, a, b):
        return [self.ITE(c, x, y) for x, y in zip(a, b)]

    def add(self, a, b):
        w = len(a)
        carry = self.F
        out = []
        for i in range(w):
            axb = self.XOR(a[i], b[i])
            s = self.XOR(axb, carry)
            carry = self.OR(self.AND(a[i], b[i]), self.AND(carry, axb))
            out.append(s)
        return out

    def neg_vec(self, a):
        w = len(a)
        one = self.const_bits(1, w)
        return self.add([-x for x in a], one)

    def sub(self, a, b):
        return self.add(a, self.neg_vec(b))

    def bvslt(self, a, b):
        """signed less-than for equal-width two's-complement bit-vectors."""
        w = len(a)
        aa = list(a)
        bb = list(b)
        aa[-1] = -aa[-1]
        bb[-1] = -bb[-1]  # flip sign -> unsigned compare
        lt = self.F
        eq = self.T
        for i in range(w - 1, -1, -1):
            diff = self.AND(eq, self.AND(-aa[i], bb[i]))
            lt = self.OR(lt, diff)
            eq = self.AND(eq, -self.XOR(aa[i], bb[i]))
        return lt

    def bvsle(self, a, b):
        return -self.bvslt(b, a)

    def bvsge(self, a, b):
        return -self.bvslt(a, b)

    def bvsgt(self, a, b):
        return self.bvslt(b, a)

    def choose8(self, dr, choices):
        """choices[k] is a bit-vector selected when dr (LSB-first 3 bits)==k."""
        l1 = [self.mux_vec(dr[2], choices[i + 4], choices[i]) for i in range(4)]
        l2 = [self.mux_vec(dr[1], l1[i + 2], l1[i]) for i in range(2)]
        return self.mux_vec(dr[0], l2[1], l2[0])

    def dimacs(self):
        lines = [f"p cnf {self.nvars} {len(self.clauses)}"]
        for cl in self.clauses:
            lines.append(" ".join(str(x) for x in cl) + " 0")
        return "\n".join(lines) + "\n"

    def value(self, model, lit):
        if lit == self.T:
            return True
        if lit == self.F:
            return False
        val = model.get(abs(lit))
        if val is None:
            val = False
        return val if lit > 0 else not val


def encode_board(board, collision="sa9"):
    """Encode a Board (experiments.centerline_lib.Board) with SA9 or no collisions.

    Returns (cnf, traces, meta).  traces are the variable bit-lists per point:
    [[x8, y8, dr3, l8], ...] per trace.
    """
    c = CNF()
    names = list(getattr(board, "names", ["VCC", "SCL", "SDA", "MFP", "GND",
                 "RST", "ENA", "ENB", "ENC", "END", "ENE", "ENF", "ENG",
                 "ENH", "ENI", "ENJ", "ENK", "ENL"][:board.T]))
    traces = []
    for ti, nm in enumerate(names):
        tr = []
        sx, sy = board.starts[ti]
        ex, ey = board.ends[ti]
        for j in range(board.n):
            if j == 0:
                xb, yb = c.const_bits(sx, 8), c.const_bits(sy, 8)
            elif j == board.n - 1:
                xb, yb = c.const_bits(ex, 8), c.const_bits(ey, 8)
            else:
                xb, yb = c.new_bits(8), c.new_bits(8)
            tr.append([xb, yb, c.new_bits(3), c.new_bits(8)])
        traces.append(tr)

    zero8 = c.const_bits(0, 8)
    one3 = c.const_bits(1, 3)
    zero3 = c.const_bits(0, 3)

    def segment_con(p0, p1, dr, l):
        x0, y0 = p0[0], p0[1]
        x1, y1 = p1[0], p1[1]
        lneg = c.bvslt(l, zero8)
        neg_l = c.neg_vec(l)
        labs = c.mux_vec(lneg, neg_l, l)
        xplus = c.add(x0, labs)
        xminus = c.sub(x0, labs)
        yplus = c.add(y0, labs)
        yminus = c.sub(y0, labs)
        xs = [x0, xplus, xplus, xplus, x0, xminus, xminus, xminus]
        ys = [yplus, yplus, y0, yminus, yminus, yminus, y0, yplus]
        mx = c.choose8(dr, xs)
        my = c.choose8(dr, ys)
        return c.AND(c.eq_bits(x1, mx), c.eq_bits(y1, my))

    def bend_con(l, dr0, dr1):
        nonneg = -c.bvslt(l, zero8)
        iszero = c.eq_const(l, 0, 8)
        plus = c.add(dr0, one3)
        minus = c.sub(dr0, one3)
        inner = c.mux_vec(iszero, dr0, plus)
        outer = c.mux_vec(nonneg, inner, minus)
        return c.eq_bits(dr1, outer)

    # base constraints
    for tr in traces:
        for i in range(len(tr) - 1):
            c.add_clause([segment_con(tr[i], tr[i + 1], tr[i][2], tr[i][3])])
            c.add_clause([bend_con(tr[i][3], tr[i][2], tr[i + 1][2])])
    xmin, xmax = board.xlim
    ymin, ymax = board.ylim
    for ti, tr in enumerate(traces):
        sx, sy = board.starts[ti]
        ex, ey = board.ends[ti]
        c.add_clause([c.eq_const(tr[0][0], sx, 8)])
        c.add_clause([c.eq_const(tr[0][1], sy, 8)])
        c.add_clause([c.eq_const(tr[-1][0], ex, 8)])
        c.add_clause([c.eq_const(tr[-1][1], ey, 8)])
        for pt in tr:
            c.add_clause([c.bvsge(pt[0], c.const_bits(xmin, 8))])
            c.add_clause([c.bvsle(pt[0], c.const_bits(xmax, 8))])
            c.add_clause([c.bvsge(pt[1], c.const_bits(ymin, 8))])
            c.add_clause([c.bvsle(pt[1], c.const_bits(ymax, 8))])

    if collision == "none":
        return c, traces, {"n_collision_pairs": 0}

    # SA9 shared projection intervals per segment
    intervals = []
    for tr in traces:
        pts = []
        for pt in tr:
            x9 = pt[0] + [pt[0][-1]]
            y9 = pt[1] + [pt[1][-1]]
            pts.append([x9, y9, c.add(x9, y9), c.sub(x9, y9)])
        segs = []
        for i in range(len(pts) - 1):
            p, q = pts[i], pts[i + 1]
            ivs = []
            for k in range(4):
                le = c.bvsle(p[k], q[k])
                lo = c.mux_vec(le, p[k], q[k])
                hi = c.mux_vec(le, q[k], p[k])
                ivs.append((lo, hi))
            segs.append(ivs)
        intervals.append(segs)

    n_pairs = 0
    for a in range(board.T):
        for b in range(a + 1, board.T):
            for sa in range(board.n - 1):
                for sb in range(board.n - 1):
                    seps = []
                    for k in range(4):
                        amin, amax = intervals[a][sa][k]
                        bmin, bmax = intervals[b][sb][k]
                        seps.append(c.OR(c.bvslt(amax, bmin),
                                         c.bvslt(bmax, amin)))
                    c.add_clause([c.or_many(seps)])
                    n_pairs += 1
    return c, traces, {"n_collision_pairs": n_pairs, "intervals": intervals}
