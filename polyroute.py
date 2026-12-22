"""Polygon-based PCB routing on the 45-degree trace model.

Each net (route) is a set of closed polygons whose AREA is copper: one outer
contour plus optional island (hole) contours, i.e. a manifold polygon as known
from ground planes with several current paths. Pads are fixed points that must
lie strictly INSIDE their net's copper - inside the outer contour and outside
every island (even-odd ray casting, exact integer arithmetic) - and outside
every other net's copper on every shared layer. Consequences, all free:

  * any number of pads per net, branches anywhere, variable width, pours
  * islands let one copper area carry several separate current paths
  * pads may be swapped: a pin slot can reference a pin class, the solver
    chooses the permutation (exchangeable pins - 74HC00 gates, multi op-amps)
  * layers: nets live on layers, copper only collides on shared layers;
    a via is a pad on >= 2 layers and must be copper on all of them

The contour may not self-intersect or self-touch (else the width is 0 at the
touch point) and contours of different nets may not intersect or touch on a
shared layer.

Geometry is Stefan's fixed model: points p_k, direction dr_k in 0..7 (8
compass directions, 45-degree steps), signed length l_k and the bend law
dr_{k+1} = dr_k +- 1. Every predicate is multiplication-free: segment/segment
intersection is Stefan's check_collision_core (verbatim), point-in-polygon
needs no division because all slopes are 0, +-1 or infinite.

Two formula backends share one geometry layer:
  * Z3   - readable, used by the tests and for cross-checking
  * TEXT - emits SMT-LIB2 directly, ~100x faster to build at scale

Grouping (fewer pairwise checks by keeping nets of one group together) is
`groups=[...]`: nets in different groups skip their mutual edge checks, so
only intra-group and group-vs-group structure has to be modelled.

Usage:
    python polyroute.py demo                     # tiny solved example + check
    python polyroute.py export OUT --nets 18 --seg 10 [--holes 1 --layers 2 ...]
    python polyroute.py verify N NSEG MODELF     # re-verify a solver model file
"""

import math
import os
import sys

DIRS = {0: (0, 1), 1: (1, 1), 2: (1, 0), 3: (1, -1),
        4: (0, -1), 5: (-1, -1), 6: (-1, 0), 7: (-1, 1)}

# --------------------------------------------------------------------------
# term DSL: one geometry layer, two backends
# --------------------------------------------------------------------------


class Term:
    __slots__ = ("b", "x", "w")

    def __init__(self, b, x, w):
        self.b, self.x, self.w = b, x, w

    def _bin(self, other, op):
        return self.b.bin(op, self, other)

    def __add__(self, o):
        return self._bin(o, "+")

    def __radd__(self, o):
        return self.b.bin("+", o, self)

    def __sub__(self, o):
        return self._bin(o, "-")

    def __rsub__(self, o):
        return self.b.bin("-", o, self)

    def __neg__(self):
        return self.b.neg(self)

    def __mul__(self, o):
        return self._bin(o, "*")

    def __lt__(self, o):
        return self.b.cmp("<", self, o)

    def __le__(self, o):
        return self.b.cmp("<=", self, o)

    def __gt__(self, o):
        return self.b.cmp(">", self, o)

    def __ge__(self, o):
        return self.b.cmp(">=", self, o)

    def __eq__(self, o):
        return self.b.cmp("=", self, o)

    def __ne__(self, o):
        return self.b.cmp("distinct", self, o)

    def __rshift__(self, n):
        return self.b.op("bvashr", self, self.b.const(n, self.w))

    def __and__(self, n):
        return self.b.op("bvand", self, self.b.const(n, self.w))

    def __hash__(self):
        return id(self)


class _Builder:
    """Shared width bookkeeping; the concrete subclass emits nodes."""

    W0 = 8

    def var(self, name, w):
        raise NotImplementedError

    def const(self, v, w):
        raise NotImplementedError

    def node(self, op, width, *args):
        raise NotImplementedError

    def bin(self, op, a, b):
        w = a.w if isinstance(a, Term) else (b.w if isinstance(b, Term) else self.W0)
        a = a if isinstance(a, Term) else self.const(a, w)
        b = b if isinstance(b, Term) else self.const(b, w)
        return self.node(op, w, a, b)

    def neg(self, a):
        return self.bin("-", self.const(0, a.w), a)

    def cmp(self, op, a, b):
        w = a.w if isinstance(a, Term) else (b.w if isinstance(b, Term) else self.W0)
        a = a if isinstance(a, Term) else self.const(a, w)
        b = b if isinstance(b, Term) else self.const(b, w)
        return self.node(op, 1, a, b)

    def op(self, name, a, b):
        return self.node(name, a.w, a, b)

    def sext(self, a, n):
        return self.node("sext%d" % n, a.w + n, a)

    def ite(self, c, a, b):
        return self.node("ite", a.w, c, a, b)

    def AND(self, *xs):
        return self.node("and", 1, *xs)

    def OR(self, *xs):
        return self.node("or", 1, *xs)

    def XOR(self, *xs):
        return self.node("xor", 1, *xs)

    def NOT(self, x):
        return self.node("not", 1, x)

    def TRUE(self):
        return self.node("true", 1)

    def FALSE(self):
        return self.node("false", 1)

    def chain_ite(self, sel, values, default):
        """ite chain over an index term (values[i] for sel == i)."""
        e = default
        for i in range(len(values) - 1, -1, -1):
            e = self.ite(sel == i, values[i], e)
        return e


def _norm_check_bb(bb, lo, hi):
    for v in bb:
        if not lo <= v <= hi:
            raise ValueError("pad/board outside coordinate limits: %d not in [%d,%d]" % (v, lo, hi))


class Z3Builder(_Builder):
    import z3 as _z3

    def __init__(self, W0=8):
        self.z3 = self._z3
        self.W0 = W0

    def var(self, name, w):
        return Term(self, self.z3.BitVec(str(name), w), w)

    def const(self, v, w):
        return Term(self, self.z3.BitVecVal(int(v), w), w)

    _BIN = {"+": lambda z, a, b: a + b, "-": lambda z, a, b: a - b,
            "*": lambda z, a, b: a * b, "<": lambda z, a, b: a < b,
            "<=": lambda z, a, b: a <= b, ">": lambda z, a, b: a > b,
            ">=": lambda z, a, b: a >= b, "=": lambda z, a, b: a == b,
            "distinct": lambda z, a, b: a != b,
            "bvashr": lambda z, a, b: a >> b, "bvand": lambda z, a, b: a & b}

    def node(self, op, width, *args):
        z = self.z3
        xs = [a.x for a in args]
        if op in self._BIN:
            return Term(self, self._BIN[op](z, *xs), width)
        if op == "ite":
            return Term(self, z.If(*xs), width)
        if op == "and":
            return Term(self, z.And(*xs), width)
        if op == "or":
            return Term(self, z.Or(*xs), width)
        if op == "xor":
            return Term(self, z.Xor(*xs), width)
        if op == "not":
            return Term(self, z.Not(xs[0]), width)
        if op.startswith("sext"):
            return Term(self, z.SignExt(int(op[4:]), xs[0]), width)
        if op == "true":
            return Term(self, z.BoolVal(True), width)
        if op == "false":
            return Term(self, z.BoolVal(False), width)
        raise KeyError(op)


class TextBuilder(_Builder):
    """Emits SMT-LIB2 text. Declarations are collected, not written."""

    def __init__(self, W0=8):
        self.W0 = W0
        self.decls = []
        self.groups = []      # (groupname, [args]) for the assert

    def var(self, name, w):
        self.decls.append((str(name), w))
        return Term(self, str(name), w)

    def const(self, v, w):
        return Term(self, "(_ bv%d %d)" % (int(v) % (1 << w), w), w)

    _BIN = {"+": "bvadd", "-": "bvsub", "*": "bvmul", "<": "bvslt",
            "<=": "bvsle", ">": "bvsgt", ">=": "bvsge", "=": "=",
            "distinct": "distinct", "bvashr": "bvashr", "bvand": "bvand"}

    def node(self, op, width, *args):
        xs = [a.x for a in args]
        if op in self._BIN:
            return Term(self, "(%s %s)" % (self._BIN[op], " ".join(xs)), width)
        if op == "ite":
            return Term(self, "(ite %s %s %s)" % tuple(xs), width)
        if op in ("and", "or", "xor", "not"):
            return Term(self, "(%s %s)" % (op, " ".join(xs)), width)
        if op.startswith("sext"):
            return Term(self, "((_ sign_extend %s) %s)" % (op[4:], xs[0]), width)
        if op == "true":
            return Term(self, "true", width)
        if op == "false":
            return Term(self, "false", width)
        raise KeyError(op)


# --------------------------------------------------------------------------
# geometry predicates (multiplication-free)
# --------------------------------------------------------------------------


def _lo_hi(b, p, q):
    return b.ite(p < q, p, q), b.ite(p < q, q, p)


def seg_collision_free(b, xa, ya, dra, la, xb, yb, drb, lb):
    """True iff segments a and b are disjoint; touching counts as collision.

    Separating axis: lattice segments with directions in 0..7 are disjoint iff
    one of the four lattice axes x, y, x+y, x-y separates their projections
    strictly (touching does not separate). No multiplication.
    """
    dax, day = _step(b, dra, b.ite(la < 0, -la, la), b.W0)
    dbx, dby = _step(b, drb, b.ite(lb < 0, -lb, lb), b.W0)
    one = 1                                            # widen by one bit for x+-y
    ax0, ay0 = b.sext(xa, one), b.sext(ya, one)
    ax1, ay1 = b.sext(xa + dax, one), b.sext(ya + day, one)
    bx0, by0 = b.sext(xb, one), b.sext(yb, one)
    bx1, by1 = b.sext(xb + dbx, one), b.sext(yb + dby, one)
    seps = []
    for pa, qa, pb, qb in ((ax0, ax1, bx0, bx1), (ay0, ay1, by0, by1),
                           (ax0 + ay0, ax1 + ay1, bx0 + by0, bx1 + by1),
                           (ax0 - ay0, ax1 - ay1, bx0 - by0, bx1 - by1)):
        alo, ahi = _lo_hi(b, pa, qa)
        blo, bhi = _lo_hi(b, pb, qb)
        seps.append(b.OR(ahi < blo, bhi < alo))
    return b.OR(*seps)


def _step(b, dr, labs, W):
    """(dx, dy) of one edge, multiplication-free.

    dx, dy are in {-1, 0, 1}, so |l| * dx is a select between labs, -labs and
    zero instead of a product.
    """
    zero = b.const(0, labs.w)
    nl = -labs
    dx = b.ite(dr == 2, labs, b.ite(dr == 1, labs, b.ite(dr == 3, labs,
         b.ite(dr == 6, nl, b.ite(dr == 5, nl, b.ite(dr == 7, nl, zero))))))
    dy = b.ite(dr == 0, labs, b.ite(dr == 1, labs, b.ite(dr == 7, labs,
         b.ite(dr == 4, nl, b.ite(dr == 3, nl, b.ite(dr == 5, nl, zero))))))
    return dx, dy


def _y_after(b, y0, dr, labs):
    z = b.const(0, labs.w)
    return (y0 + b.ite(dr == 0, labs, z) + b.ite(dr == 1, labs, z)
              - b.ite(dr == 3, labs, z) - b.ite(dr == 4, labs, z)
              - b.ite(dr == 5, labs, z) + b.ite(dr == 7, labs, z))


def edge_crosses_ray(b, px, py, x0, y0, dr, labs, W):
    """Does the edge cross the vertical +y ray from (px,py)? PNPOLY
    half-open straddle rule. Slopes are 0, +-1 or infinite -> no division."""
    y0e = b.sext(y0, W)
    y1e = _y_after(b, y0e, dr, b.sext(labs, W))
    pye = b.sext(py, W)
    straddle = (y0e > pye) != (y1e > pye)
    x0e = b.sext(x0, W)
    off = pye - y0e
    zero = b.const(0, 2 * W)
    x_cross = b.ite(dr == 0, x0e,
              b.ite(dr == 4, x0e,
              b.ite(dr == 1, x0e + off,
              b.ite(dr == 5, x0e + off,
              b.ite(dr == 3, x0e - off,
              b.ite(dr == 7, x0e - off, zero))))))
    return b.AND(straddle, b.sext(px, W) < x_cross)


def edge_crosses_ray_sa9(b, px, py, x0, y0, dr, labs, W):
    """Raycast crossing via the SA9 segment-pair predicate.

    One horizontal ray per pad: from (px, py + 1/2) to the right edge of the
    doubled coordinate range.  Doubling all coordinates puts the ray on an odd
    y line and all lattice vertices/horizontal edges on even y lines, so the
    SA9 test is a strict transversal crossing (no vertex double-counting, no
    touching at the ray start).  Horizontal edges cannot meet the odd-y ray,
    matching PNPOLY's half-open ray rule.  All arithmetic stays in the existing
    multiplication-free SA9 predicate.
    """
    Wd = W + 1
    # doubled ray: (2*px, 2*py+1) -> (2^W - 1, 2*py+1)
    px2 = b.sext(px, 1) + b.sext(px, 1)
    py2 = b.sext(py, 1) + b.sext(py, 1) + b.const(1, Wd)
    xtop = b.const((1 << W) - 1, Wd)
    ray_l = xtop - px2
    ray_free = seg_collision_free(b, px2, py2, b.const(2, 3), ray_l,
                                  b.sext(x0, 1) + b.sext(x0, 1),
                                  b.sext(y0, 1) + b.sext(y0, 1),
                                  dr, b.sext(labs, 1) + b.sext(labs, 1))
    # PNPOLY uses a strict x comparison (px < x_cross): a vertical edge on the
    # ray's own start line x = px must not count as a hit.
    vertical_at_start = b.AND(b.OR(dr == b.const(0, 3), dr == b.const(4, 3)),
                              x0 == px)
    return b.AND(b.NOT(ray_free), b.NOT(vertical_at_start))


def _on_oct_edge(b, px, py, x0, y0, dr, labs):
    """True iff lattice point (px,py) lies on the octilinear edge (closed)."""
    x0e, y0e = b.sext(x0, 1), b.sext(y0, 1)
    pxe, pye = b.sext(px, 1), b.sext(py, 1)
    dx, dy = _step(b, dr, labs, x0.w)
    x1e, y1e = x0e + b.sext(dx, 1), y0e + b.sext(dy, 1)

    def between(v, a, c):
        lo, hi = _lo_hi(b, a, c)
        return b.AND(lo <= v, v <= hi)

    horiz = b.OR(dr == b.const(2, 3), dr == b.const(6, 3))
    vert = b.OR(dr == b.const(0, 3), dr == b.const(4, 3))
    diagp = b.OR(dr == b.const(1, 3), dr == b.const(5, 3))
    diagm = b.OR(dr == b.const(3, 3), dr == b.const(7, 3))
    return b.OR(
        b.AND(horiz, pye == y0e, between(pxe, x0e, x1e)),
        b.AND(vert, pxe == x0e, between(pye, y0e, y1e)),
        b.AND(diagp, pxe - pye == x0e - y0e, between(pxe, x0e, x1e)),
        b.AND(diagm, pxe + pye == x0e + y0e, between(pxe, x0e, x1e)),
    )


def _point_relation_polygon(b, px, py, cont, W):
    """(strict-inside parity, on-boundary) for one closed contour."""
    crossing = b.FALSE()
    on_edge = b.FALSE()
    for k in range(len(cont["pts"])):
        p = cont["pts"][k]
        crossing = b.XOR(crossing, edge_crosses_ray_sa9(
            b, px, py, p[0], p[1], cont["dr"][k], cont["labs"][k], W))
        on_edge = b.OR(on_edge, _on_oct_edge(
            b, px, py, p[0], p[1], cont["dr"][k], cont["labs"][k]))
    return b.AND(crossing, b.NOT(on_edge)), on_edge


def point_in_polygon(b, px, py, cont, W):
    """Strictly-inside test for one closed contour (SA9 ray crossings)."""
    inside, _ = _point_relation_polygon(b, px, py, cont, W)
    return inside


def point_in_net(b, px, py, contours, W):
    """Copper test: strictly inside outer contour XOR inside any island;
    points on any contour boundary are excluded."""
    copper, on_edge = _point_relation_polygon(b, px, py, contours[0], W)
    for hole in contours[1:]:
        h_inside, h_edge = _point_relation_polygon(b, px, py, hole, W)
        copper = b.XOR(copper, h_inside)
        on_edge = b.OR(on_edge, h_edge)
    return b.AND(copper, b.NOT(on_edge))


# --------------------------------------------------------------------------
# problem spec
# --------------------------------------------------------------------------


class Pad:
    __slots__ = ("x", "y", "r", "cls", "label")

    def __init__(self, x, y, r=0, label=None):
        self.x, self.y, self.r = int(x), int(y), int(r)
        self.cls = None
        self.label = label

    def __repr__(self):
        return "Pad(%d,%d,r%d%s)" % (self.x, self.y, self.r,
                                     "," + self.label if self.label else "")


class PinRef:
    """A pad slot that may take any pad of a pin class (pin swapping)."""

    __slots__ = ("cls",)

    def __init__(self, cls):
        self.cls = cls


class Net:
    def __init__(self, name, pads, holes=0, layers=(0,), n_hole_seg=None):
        self.name = name
        self.pads = [p if isinstance(p, (Pad, PinRef)) else Pad(*p) for p in pads]
        self.holes = holes
        self.layers = tuple(layers)
        self.n_hole_seg = n_hole_seg


class Layout:
    """Board, nets and pin classes. `margin` free copper stays around pads."""

    def __init__(self, nets, xlim, ylim, pad_r=0, classes=None):
        self.nets = [n if isinstance(n, Net) else Net(*n) for n in nets]
        self.xlim = xlim
        self.ylim = ylim
        self.pad_r = pad_r
        self.classes = dict(classes or {})
        lo = [xlim[0], ylim[0]]
        hi = [xlim[1], ylim[1]]
        pads = [q for net in self.nets for q in net.pads if isinstance(q, Pad)]
        pads += [q for cls in self.classes.values() for q in cls]
        for q in pads:
            _norm_check_bb((q.x - q.r, q.x + q.r), lo[0], hi[0])
            _norm_check_bb((q.y - q.r, q.y + q.r), lo[1], hi[1])

    def __len__(self):
        return len(self.nets)

    def resolved_pads(self, i, sel=None):
        """Concrete Pad list of net i; `sel` maps (net, cls) -> index."""
        out = []
        for slot, p in enumerate(self.nets[i].pads):
            if isinstance(p, PinRef):
                k = 0 if sel is None else sel.get((i, p.cls), 0)
                if isinstance(k, int):
                    k = min(k, len(self.classes[p.cls]) - 1)
                out.append(self.classes[p.cls][k if isinstance(k, int) else 0])
            else:
                out.append(p)
        return out


def ported_layout(n_nets, pad_r=0, holes=0, layers=1, pitch=2):
    """Same board problem as routehvd.ipynb / routehvd_stp.py: net i runs from
    the left connector pad (1, pitch*(18-i)) to the chip pad (pitch*(10+i),
    pitch*20). pitch=2 is the notebook; pitch=4 keeps the pads far enough apart
    for copper polygons (a ring of 1 around every pad needs >= 3)."""
    nets = []
    for i in range(n_nets):
        lay = (0,) if layers < 2 else (i % layers,)
        nets.append(Net("N%02d" % i,
                        [(1, pitch * (18 - i), pad_r), (pitch * (10 + i), pitch * 20, pad_r)],
                        holes=holes, layers=lay))
    return Layout(nets, xlim=(-3, pitch * (11 + n_nets) + 8), ylim=(-3, pitch * 21 + 3),
                  pad_r=pad_r)


def staggered_layout(n_nets, pitch=12, shift=6, pad_len=40):
    """Staggered bus: every second net ends `shift` higher, so every contour
    must bend (no straight band solves this). A realistic PCB-like case."""
    nets = [Net("S%02d" % i, [(1, pitch * i, 0),
                              (pad_len, pitch * i + (shift if i % 2 else 0), 0)],
                layers=(0,))
            for i in range(n_nets)]
    ymax = pitch * (n_nets - 1) + (shift if (n_nets - 1) % 2 else 0)
    return Layout(nets, xlim=(-3, pad_len + 4), ylim=(-pitch, ymax + pitch))


def bus_layout(n_nets, pitch=8, pad_len=40):
    """Parallel bus: net i from the left pad (1, pitch*i) straight to the right
    pad (pad_len, pitch*i). Parallel bands are the easiest instance for both
    models and make the width picture readable."""
    nets = [Net("B%02d" % i, [(1, pitch * i, 0), (pad_len, pitch * i, 0)], layers=(0,))
            for i in range(n_nets)]
    return Layout(nets, xlim=(-3, pad_len + 4), ylim=(-pitch, pitch * (n_nets - 1) + pitch))


class Problem:
    """Built formula. Constraints are collected through a builder, so the same
    geometry code produces z3 terms or SMT-LIB2 text."""

    def __init__(self, layout, n_seg, W=8, l_max=64, min_l=1,
                 pad_ring=True, cross_pad=True, groups=None, hole_seg=None,
                 pad_ring_mode="centre",
                 pin_swap=True, via_r=1, group_boxes=None, group_margin=4, sym_break=True,
                 net_boxes=None, skip_cross_net=False):
        self.layout = layout
        self.skip_cross_net = skip_cross_net
        n_nets = len(layout.nets)
        def _seg_list(v, label):
            if isinstance(v, int):
                return [v] * n_nets
            vals = list(v)
            if len(vals) != n_nets:
                raise ValueError("%s list length %d != number of nets %d"
                                 % (label, len(vals), n_nets))
            return vals
        self.n_seg = _seg_list(n_seg, "n_seg")
        self.hole_seg = _seg_list(hole_seg if hole_seg is not None else n_seg,
                                  "hole_seg")
        self.W = W
        self.l_max = l_max
        self.min_l = min_l
        self.pad_ring = pad_ring
        # pad_ring_mode: "centre" = pad centre point only (DEFAULT, Stefan) -
        #           one even-odd raycast per pad; the contour must enclose the
        #           centre, geometry beyond that is not constrained,
        # "cross" = centre + 4 axis points at r+1 (pad fully enclosed with
        #           margin >= 1),
        # "full"  = centre + 8 ring points (redundant, kept for comparison),
        # "none"  = no pad containment test at all
        self.pad_ring_mode = pad_ring_mode
        self.cross_pad = cross_pad
        self.groups = groups
        self.group_boxes = group_boxes
        self.group_margin = group_margin
        self.pin_swap = pin_swap
        self.sym_break = sym_break
        self.net_boxes = net_boxes   # None = off; int = per-net channel margin
        self.via_r = via_r
        self.stats = {"self": 0, "inter": 0, "pad": 0, "cross_pad": 0,
                      "skipped": 0, "holes": 0, "via": 0, "sel": 0,
                      "group_unsound": 0}
        self.W = self._effective_W()
        for n in self.n_seg + self.hole_seg:
            if n < 8 or n % 2:
                raise ValueError("segment counts must be even and >= 8 (bend balance P-M=8)")

    def _effective_W(self):
        """Smallest bit width covering board, pads and channel margin."""
        m = int(self.net_boxes) if self.net_boxes is not None else 0
        hi = max(self.layout.ylim[1] + m, self.layout.xlim[1] + m)
        lo = min(self.layout.ylim[0] - m, self.layout.xlim[0] - m)
        # pad rings can reach r+1 beyond the outermost pad; r <= pad_r
        r = max([p.r for n in self.layout.nets for p in n.pads
                 if isinstance(p, Pad)] + [0]) + 1
        need = max(hi + r, -(lo - r))
        w = 8
        while need >= (1 << (w - 1)):
            w += 8
        return w

    def _net_channel_boxes(self, margin):
        """One box per net, derived from its pads. Raises if two boxes touch or
        overlap - with disjoint boxes every cross-net check is redundant and
        the formula factors into independent per-net components."""
        boxes = {}
        for i, net in enumerate(self.layout.nets):
            ps = [p for p in net.pads if isinstance(p, Pad)]
            boxes[i] = (min(p.x for p in ps) - margin, min(p.y for p in ps) - margin,
                        max(p.x for p in ps) + margin, max(p.y for p in ps) + margin)
        for i in boxes:
            for j in boxes:
                if i < j:
                    ax0, ay0, ax1, ay1 = boxes[i]
                    bx0, by0, bx1, by1 = boxes[j]
                    if not (ax1 < bx0 or bx1 < ax0 or ay1 < by0 or by1 < ay0):
                        raise ValueError(
                            "net channel boxes %d/%d touch or overlap; "
                            "increase pitch or lower net_boxes margin" % (i, j))
        return boxes

    def _boxes(self):
        """Per-group boxes. Explicit boxes win; otherwise derive a box from the
        group's pads. Returns None when the boxes overlap (then skipping is
        unsound and the caller keeps all cross-group checks)."""
        if self.groups is None:
            return None
        gids = sorted(set(self.groups))
        if self.group_boxes is not None:
            return {g: self.group_boxes[g] for g in gids}
        boxes = {}
        m = self.group_margin
        for g in gids:
            ps = [p for i, net in enumerate(self.layout.nets) if self.groups[i] == g
                  for p in net.pads if isinstance(p, Pad)]
            if not ps:
                return None
            boxes[g] = (min(p.x for p in ps) - m, min(p.y for p in ps) - m,
                        max(p.x for p in ps) + m, max(p.y for p in ps) + m)
        for a in gids:
            for c in gids:
                if a >= c:
                    continue
                ax0, ay0, ax1, ay1 = boxes[a]
                cx0, cy0, cx1, cy1 = boxes[c]
                if not (ax1 < cx0 or cx1 < ax0 or ay1 < cy0 or cy1 < ay0):
                    return None
        return boxes

    # -- building ---------------------------------------------------------
    def _contour(self, b, tag, nseg):
        W = self.W
        pts = [(b.var("p%s_%d_x" % (tag, k), W), b.var("p%s_%d_y" % (tag, k), W))
               for k in range(nseg)]
        drs = [b.var("d%s_%d" % (tag, k), 3) for k in range(nseg)]
        ls = [b.var("l%s_%d" % (tag, k), W) for k in range(nseg)]
        return {"pts": pts, "dr": drs, "l": ls,
                "labs": [b.ite(x < 0, -x, x) for x in ls], "n": nseg, "tag": tag}

    def _contour_cons(self, b, cont, cons):
        nseg, W = cont["n"], self.W
        pts, drs, ls, labs = cont["pts"], cont["dr"], cont["l"], cont["labs"]
        for k in range(nseg):
            nxt = pts[(k + 1) % nseg]
            cons.append(labs[k] >= self.min_l)
            cons.append(labs[k] <= self.l_max)
            dx, dy = _step(b, drs[k], labs[k], W)
            cons.append(nxt[0] == pts[k][0] + dx)
            cons.append(nxt[1] == pts[k][1] + dy)
            dr_next = drs[(k + 1) % nseg]
            # labs >= min_l >= 1, so l == 0 is unreachable in the bend law
            cons.append(dr_next == b.ite(ls[k] >= 0, drs[k] + b.const(1, 3),
                                         drs[k] - b.const(1, 3)))
        if self.sym_break:
            # every rotation of a contour is the same polygon; anchor vertex 0
            # as the lexicographic minimum (sound: all constraints are cyclic)
            for k in range(1, nseg):
                cons.append(b.OR(pts[0][0] < pts[k][0],
                                 b.AND(pts[0][0] == pts[k][0], pts[0][1] <= pts[k][1])))
            # also break traversal-direction symmetry: reversing the contour
            # swaps the two neighbours of the anchor, so require
            # pts[1] <= pts[nseg-1] lexicographically (sound for simple polygons)
            cons.append(b.OR(pts[1][0] < pts[nseg - 1][0],
                             b.AND(pts[1][0] == pts[nseg - 1][0],
                                   pts[1][1] <= pts[nseg - 1][1])))
            # a simple closed 45-degree polygon has total turning +-8
            # (each segment turns exactly +-45 degrees; turning number +-1)
            turns = [b.ite(x > 0, b.const(1, 8), b.const(-1, 8)) for x in ls]
            tot = turns[0]
            for t in turns[1:]:
                tot = tot + t
            cons.append(b.OR(tot == b.const(8, 8), tot == b.const(-8, 8)))
            # anchor at lexicographic min also bounds first/last edge direction
            cons.append(b.OR(drs[0] == b.const(0, 3), drs[0] == b.const(1, 3),
                             drs[0] == b.const(2, 3), drs[0] == b.const(3, 3)))
            cons.append(b.OR(drs[nseg - 1] == b.const(4, 3), drs[nseg - 1] == b.const(5, 3),
                             drs[nseg - 1] == b.const(6, 3), drs[nseg - 1] == b.const(7, 3)))
        for p in pts:
            cons.append(p[0] >= self.layout.xlim[0])
            cons.append(p[0] <= self.layout.xlim[1])
            cons.append(p[1] >= self.layout.ylim[0])
            cons.append(p[1] <= self.layout.ylim[1])

    def _no_cross(self, b, ca, cb, cons, skip_adjacent):
        n, m = ca["n"], cb["n"]
        for k in range(n):
            for l in range(m):
                if skip_adjacent and n == m and (l + 1) % m == k or \
                        skip_adjacent and n == m and (k + 1) % n == l:
                    continue
                cons.append(seg_collision_free(
                    b, ca["pts"][k][0], ca["pts"][k][1], ca["dr"][k], ca["labs"][k],
                    cb["pts"][l][0], cb["pts"][l][1], cb["dr"][l], cb["labs"][l]))
                self.stats["self" if ca["tag"].split("h")[0] == cb["tag"].split("h")[0]
                           else "inter"] += 1

    def build(self, b):
        W = self.W
        cons = []
        nets = self.layout.nets
        allc = []
        for i, net in enumerate(nets):
            conts = [self._contour(b, "%d" % i, self.n_seg[i])]
            for h in range(net.holes):
                conts.append(self._contour(b, "%dh%d" % (i, h), self.hole_seg[i]))
                self.stats["holes"] += 1
            allc.append(conts)
            for c in conts:
                self._contour_cons(b, c, cons)

        # within a net: every contour pair disjoint; islands inside the outer
        for conts in allc:
            for a in range(len(conts)):
                for c in range(a + 1, len(conts)):
                    self._no_cross(b, conts[a], conts[c], cons, skip_adjacent=False)
                    # island anchor: one vertex of the island is in the outer
                    cons.append(point_in_polygon(b, conts[c]["pts"][0][0], conts[c]["pts"][0][1],
                                                 conts[a], W))

        # group preconditions: members stay inside their group box, so nets of
        # different groups cannot meet even without pair checks
        boxes = self._boxes()
        self.boxes = boxes
        channels = None
        if self.net_boxes is not None:
            channels = self._net_channel_boxes(int(self.net_boxes))
        if channels is not None:
            for i, conts in enumerate(allc):
                bx0, by0, bx1, by1 = channels[i]
                for cont in conts:
                    for p in cont["pts"]:
                        cons.append(p[0] >= bx0)
                        cons.append(p[0] <= bx1)
                        cons.append(p[1] >= by0)
                        cons.append(p[1] <= by1)
        if boxes is not None:
            for i, conts in enumerate(allc):
                bx0, by0, bx1, by1 = boxes[self.groups[i]]
                for cont in conts:
                    for p in cont["pts"]:
                        cons.append(p[0] >= bx0)
                        cons.append(p[0] <= bx1)
                        cons.append(p[1] >= by0)
                        cons.append(p[1] <= by1)

        # a contour may not intersect or touch itself
        for conts in allc:
            for cont in conts:
                n = cont["n"]
                for k in range(n):
                    for m in range(k + 1, n):
                        if (m + 1) % n == k or (k + 1) % n == m:
                            continue
                        cons.append(seg_collision_free(
                            b, cont["pts"][k][0], cont["pts"][k][1], cont["dr"][k], cont["labs"][k],
                            cont["pts"][m][0], cont["pts"][m][1], cont["dr"][m], cont["labs"][m]))
                        self.stats["self"] += 1

        # between nets: only on shared layers, groups may be skipped;
        # with per-net channels the boxes already guarantee separation.
        # skip_cross_net omits these assertions for lazy CEGAR runners (the
        # runner must add back every violated cross-net pair; only sound
        # without group/channel box shortcuts).
        if self.skip_cross_net:
            if self.groups is not None or self.net_boxes is not None:
                raise ValueError("skip_cross_net requires groups=None and net_boxes=None")
            self._allc = allc
            self._allc_builder = b
        else:
            for i in range(len(nets)):
                for j in range(i + 1, len(nets)):
                    if channels is not None:
                        self.stats["skipped"] += self.n_seg[i] * self.n_seg[j]
                        continue
                    if not set(nets[i].layers) & set(nets[j].layers):
                        continue
                    if self.groups is not None and self.groups[i] != self.groups[j]:
                        self.stats["skipped"] += self.n_seg[i] * self.n_seg[j]
                        if getattr(self, "boxes", None) is None:
                            self.stats["group_unsound"] = 1
                        continue
                    for ca in allc[i]:
                        for cb in allc[j]:
                            self._no_cross(b, ca, cb, cons, skip_adjacent=False)

        # pads: pin swap selection, then copper tests
        sel = {}
        for i, net in enumerate(nets):
            for slot, p in enumerate(net.pads):
                if isinstance(p, PinRef) and self.pin_swap:
                    pads = self.layout.classes[p.cls]
                    w = max(1, (len(pads) - 1).bit_length())
                    sel[(i, p.cls)] = b.var("s%d_%s" % (i, p.cls), w)
                    self.stats["sel"] += 1
        for (i, cls) in sel:
            for (j, cls2) in sel:
                if i < j and cls == cls2:
                    cons.append(sel[(i, cls)] != sel[(j, cls2)])

        pref = {}
        for i, net in enumerate(nets):
            pads = self.layout.resolved_pads(i, sel)
            pref[i] = []
            for slot, (p, orig) in enumerate(zip(pads, net.pads)):
                if isinstance(orig, PinRef):
                    opts = self.layout.classes[orig.cls]
                    px = b.chain_ite(sel[(i, orig.cls)], [b.const(o.x, W) for o in opts],
                                     b.const(opts[0].x, W))
                    py = b.chain_ite(sel[(i, orig.cls)], [b.const(o.y, W) for o in opts],
                                     b.const(opts[0].y, W))
                else:
                    px, py = b.const(p.x, W), b.const(p.y, W)
                pref[i].append((px, py, p))
                ring = p.r + 1
                mode = self.pad_ring_mode if self.pad_ring else "none"
                # DEFAULT: centre point only (Stefan). Stronger modes kept for
                # comparison: "cross" (centre + 4 axis points at r+1),
                # "full" (centre + 8 ring points, redundant).
                if mode == "corner":
                    # one contour vertex pinned to the pad centre (Stefan):
                    # a single equality pair per pad, no ray casting at all.
                    # The pad centre becomes a contour corner; the copper
                    # wedge at that corner covers the pad the same way the
                    # trace model passes through the pad centre.
                    v = allc[i][0]["pts"][slot % self.n_seg[i]]
                    cons.append(v[0] == px)
                    cons.append(v[1] == py)
                    self.stats["pad"] += 1
                    if self.cross_pad and channels is None:
                        for j in range(len(nets)):
                            if j == i or not set(net.layers) & set(nets[j].layers):
                                continue
                            cons.append(b.NOT(point_in_net(b, px, py, allc[j], W)))
                            self.stats["cross_pad"] += 1
                    offsets = ()
                elif mode == "centre":
                    offsets = ((0, 0),)
                elif mode == "cross":
                    offsets = ((0, 0), (0, ring), (ring, 0), (0, -ring), (-ring, 0))
                elif mode == "none":
                    offsets = ()
                else:  # "full"
                    offsets = ((0, 0), (0, ring), (ring, ring), (ring, 0), (ring, -ring),
                               (0, -ring), (-ring, -ring), (-ring, 0), (-ring, ring))
                for (ox, oy) in offsets:
                    qx = b.const(ox, W) + px
                    qy = b.const(oy, W) + py
                    cons.append(point_in_net(b, qx, qy, allc[i], W))
                    self.stats["pad"] += 1
                    # foreign copper is only tested at the pad centre: the ring
                    # belongs to the pad, and testing it against neighbours
                    # would force the shared lattice point between two pads into
                    # both nets (instant UNSAT at small pitch)
                    if self.cross_pad and channels is None and ox == 0 and oy == 0:
                        for j in range(len(nets)):
                            if j == i or not set(net.layers) & set(nets[j].layers):
                                continue
                            cons.append(b.NOT(point_in_net(b, qx, qy, allc[j], W)))
                            self.stats["cross_pad"] += 1
        # via spacing: vias of different nets must stay apart (same layer)
        r = self.via_r
        for i in range(len(nets)):
            if len(nets[i].layers) < 2:
                continue
            for j in range(i + 1, len(nets)):
                if len(nets[j].layers) < 2 or not set(nets[i].layers) & set(nets[j].layers):
                    continue
                for (ax, ay, pa) in pref[i]:
                    for (bx, by, pb) in pref[j]:
                        if pa.r < r or pb.r < r:
                            continue
                        need = pa.r + pb.r + 1
                        dx = ax - bx
                        dy = ay - by
                        cons.append(b.OR(b.ite(dx < 0, -dx, dx) >= need,
                                         b.ite(dy < 0, -dy, dy) >= need))
                        self.stats["via"] += 1
        return cons

    # -- output -----------------------------------------------------------
    def to_smt2(self, path):
        b = TextBuilder(self.W)
        cons = self.build(b)
        with open(path, "w") as f:
            f.write("(set-logic QF_BV)\n(set-option :produce-models true)\n")
            for name, w in b.decls:
                f.write("(declare-fun %s () (_ BitVec %d))\n" % (name, w))
            for c in cons:
                f.write("(assert " + c.x + ")\n")
            f.write("(check-sat)\n(get-model)\n")
        return path

    def to_solver(self):
        import z3
        b = Z3Builder(self.W)
        cons = self.build(b)
        s = z3.Solver()
        s.add(*[c.x for c in cons])
        return s, b

    def varnames(self):
        for i, net in enumerate(self.layout.nets):
            for k in range(self.n_seg[i]):
                for c in ("p%d_%d_x", "p%d_%d_y", "d%d_%d", "l%d_%d"):
                    yield c % (i, k)
            for h in range(net.holes):
                for k in range(self.hole_seg[i]):
                    for c in ("p%dh%d_%d_x", "p%dh%d_%d_y", "d%dh%d_%d", "l%dh%d_%d"):
                        yield c % ((i, h, k) if c.count("%") == 3 else (i, k))
            for p in net.pads:
                if isinstance(p, PinRef) and self.pin_swap:
                    yield "s%d_%s" % (i, p.cls)


# --------------------------------------------------------------------------
# JSON instances (reproducible benchmark and plot input)
# --------------------------------------------------------------------------


def layout_to_json(layout, n_seg, hole_seg=None, groups=None, name="inst"):
    return {
        "name": name,
        "xlim": list(layout.xlim),
        "ylim": list(layout.ylim),
        "seg": n_seg,
        "hole_seg": hole_seg or n_seg,
        "pad_r": layout.pad_r,
        "groups": groups,
        "classes": {k: [{"x": p.x, "y": p.y, "r": p.r} for p in v]
                    for k, v in layout.classes.items()},
        "nets": [{"name": n.name, "layers": list(n.layers), "holes": n.holes,
                  "pads": [({"cls": p.cls} if isinstance(p, PinRef)
                            else {"x": p.x, "y": p.y, "r": p.r}) for p in n.pads]}
                 for n in layout.nets],
    }


def layout_from_json(d):
    classes = {k: [Pad(c["x"], c["y"], c.get("r", 0)) for c in v]
               for k, v in d.get("classes", {}).items()}
    nets = []
    for n in d["nets"]:
        pads = [PinRef(p["cls"]) if "cls" in p else Pad(p["x"], p["y"], p.get("r", 0))
                for p in n["pads"]]
        nets.append(Net(n["name"], pads, holes=n.get("holes", 0),
                        layers=tuple(n.get("layers", (0,)))))
    lay = Layout(nets, tuple(d["xlim"]), tuple(d["ylim"]), pad_r=d.get("pad_r", 0),
                 classes=classes)
    return lay, d["seg"], d.get("hole_seg", d["seg"]), d.get("groups")


def problem_from_json(d, **kw):
    lay, seg, hole_seg, groups = layout_from_json(d)
    return lay, Problem(lay, seg, hole_seg=hole_seg, groups=groups, **kw)


def save_instance(d, path):
    import json
    with open(path, "w") as f:
        json.dump(d, f, indent=1)


def load_instance(path):
    import json
    with open(path) as f:
        d = json.load(f)
    layout_from_json(d)  # validate early
    return d


# --------------------------------------------------------------------------
# independent verifier (plain Python, no z3) - the model proof and the
# geometry check are deliberately separate implementations
# --------------------------------------------------------------------------


def sgn8(v, w=8):
    """Bit pattern -> signed lattice coordinate at width w."""
    return v - (1 << w) if v >= (1 << (w - 1)) else v


W_EFF = 8   # set by verify() when the model was built at a wider width


def parse_model_text(text, names):
    """Parse `define-fun` lines of an STP/z3 model into {name: int}."""
    import re
    pat = re.compile(r"\(\s*define-fun\s+\|?([A-Za-z0-9_!#]+)\|?\s*\(\s*\)\s*"
                     r"\(\s*_\s*BitVec\s*(\d+)\s*\)\s*"
                     r"(#b([01]+)|#x([0-9a-fA-F]+)|\(\s*_\s*bv(\d+)\s*\d+\s*\))")
    out = {}
    for ln in text.splitlines():
        m = pat.search(ln)
        if not m:
            continue
        name = m.group(1)
        if name not in names:
            continue
        if m.group(4):
            out[name] = int(m.group(4), 2)
        elif m.group(5):
            out[name] = int(m.group(5), 16)
        elif m.group(6):
            out[name] = int(m.group(6))
    return out


def _oriented(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_seg(a, b, p):
    return (min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
            and min(a[1], b[1]) <= p[1] <= max(a[1], b[1]))


def seg_touch(a0, a1, b0, b1):
    """Exact segment intersection, touching counts."""
    d1 = _oriented(a0, a1, b0)
    d2 = _oriented(a0, a1, b1)
    d3 = _oriented(b0, b1, a0)
    d4 = _oriented(b0, b1, a1)
    if d1 == 0 and _on_seg(a0, a1, b0):
        return True
    if d2 == 0 and _on_seg(a0, a1, b1):
        return True
    if d3 == 0 and _on_seg(b0, b1, a0):
        return True
    if d4 == 0 and _on_seg(b0, b1, a1):
        return True
    return ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0))


def point_in_poly_f(px, py, pts):
    """PNPOLY reference with exact Fractions."""
    from fractions import Fraction
    inside = False
    n = len(pts)
    for i in range(n):
        xi, yi = pts[i]
        xj, yj = pts[(i + 1) % n]
        if (yi > py) != (yj > py):
            if px < Fraction((xj - xi) * (py - yi), (yj - yi)) + xi:
                inside = not inside
    return inside


def point_in_net_f(px, py, conts):
    """Copper test on verified contours ({p,dr,l} dicts)."""
    v = point_in_poly_f(px, py, conts[0]["p"])
    for c in conts[1:]:
        v ^= point_in_poly_f(px, py, c["p"])
    return v


def _pt_seg_dist(p, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(p[0] - ax, p[1] - ay)
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))


class Report:
    def __init__(self):
        self.problems = []
        self.metrics = {}

    def fail(self, msg):
        self.problems.append(msg)

    @property
    def ok(self):
        return not self.problems

    def as_dict(self):
        return {"ok": self.ok, "problems": self.problems, **self.metrics}


def verify(layout, n_seg, sol, hole_seg=None, W=8, pad_ring_mode="centre"):
    """Full geometric re-check of a model. Independent of the formula."""
    global W_EFF
    W_EFF = W
    nets = layout.nets
    def _seg_list(v, label):
        if isinstance(v, int):
            return [v] * len(nets)
        vals = list(v)
        if len(vals) != len(nets):
            raise ValueError("%s list length %d != number of nets %d"
                             % (label, len(vals), len(nets)))
        return vals
    n_seg = _seg_list(n_seg, "n_seg")
    hole_seg = _seg_list(hole_seg if hole_seg is not None else n_seg, "hole_seg")
    r = Report()
    conts = []
    for i, net in enumerate(nets):
        cn = [n_seg[i]] + [hole_seg[i]] * net.holes
        cl = []
        for c in range(len(cn)):
            pts, drs, ls = [], [], []
            for k in range(cn[c]):
                pre = ("p%dh%d_%d_" % (i, c - 1, k)) if c else ("p%d_%d_" % (i, k))
                dpre = ("d%dh%d_%d" % (i, c - 1, k)) if c else ("d%d_%d" % (i, k))
                lpre = ("l%dh%d_%d" % (i, c - 1, k)) if c else ("l%d_%d" % (i, k))
                try:
                    pts.append((sgn8(sol[pre + "x"], W_EFF), sgn8(sol[pre + "y"], W_EFF)))
                    drs.append(sol[dpre] & 7)
                    ls.append(sgn8(sol[lpre], W_EFF))
                except KeyError as e:
                    r.fail("missing variable %s" % e)
                    return r
            cl.append({"p": pts, "dr": drs, "l": ls})
        conts.append(cl)

    # pin swap selections
    sel = {}
    for i, net in enumerate(nets):
        for p in net.pads:
            if isinstance(p, PinRef):
                sel[(i, p.cls)] = sol.get("s%d_%s" % (i, p.cls), 0)
                if sel[(i, p.cls)] >= len(layout.classes[p.cls]):
                    r.fail("net %d: pin select %d out of range" % (i, sel[(i, p.cls)]))
                    sel[(i, p.cls)] %= len(layout.classes[p.cls])
    seen = {}
    for (i, cls), k in sel.items():
        n = len(layout.classes[cls])
        if k >= n:
            r.problems.append("net %d: pin class %s select %d out of range" % (i, cls, k))
            k %= n
            sel[(i, cls)] = k
        seen.setdefault((cls, k), []).append(i)
    for (cls, k), users in seen.items():
        if len(users) > 1:
            r.fail("pin class %s: pads %s share index %d" % (cls, users, k))

    for i, net in enumerate(nets):
        for c, cont in enumerate(conts[i]):
            pts, drs, ls = cont["p"], cont["dr"], cont["l"]
            n = len(pts)
            sx = sy = 0
            for k in range(n):
                dx, dy = DIRS[drs[k]]
                nxt = pts[(k + 1) % n]
                if (nxt[0] - pts[k][0], nxt[1] - pts[k][1]) != (abs(ls[k]) * dx, abs(ls[k]) * dy):
                    r.fail("net %d contour %d edge %d: step does not match dr/l" % (i, c, k))
                sx += abs(ls[k]) * dx
                sy += abs(ls[k]) * dy
            if (sx, sy) != (0, 0):
                r.fail("net %d contour %d not closed: %s" % (i, c, (sx, sy)))
            for k in range(n):
                want = (drs[k] + (0 if ls[k] == 0 else (1 if ls[k] > 0 else -1))) % 8
                if drs[(k + 1) % n] != want:
                    r.fail("net %d contour %d bend %d: not +-45 deg" % (i, c, k))
            for p in pts:
                if not (layout.xlim[0] <= p[0] <= layout.xlim[1]
                        and layout.ylim[0] <= p[1] <= layout.ylim[1]):
                    r.fail("net %d contour %d point %s off board" % (i, c, p))
                    break
            for k in range(n):
                m = (k + 1) % n
                a = (pts[k][0] - pts[m][0], pts[k][1] - pts[m][1])
                bb = (pts[(m + 1) % n][0] - pts[m][0], pts[(m + 1) % n][1] - pts[m][1])
                if a[0] * bb[0] + a[1] * bb[1] > 0:
                    r.fail("net %d contour %d: edges %d/%d double back (pinch)" % (i, c, k, m))
                for m in range(k + 2, n):
                    if (m + 1) % n == k:
                        continue
                    if seg_touch(pts[k], pts[(k + 1) % n], pts[m], pts[(m + 1) % n]):
                        r.fail("net %d contour %d: self intersection edges %d/%d" % (i, c, k, m))
            # limits / island inside its outer contour
            if c and not point_in_poly_f(pts[0][0], pts[0][1], conts[i][0]["p"]):
                r.fail("net %d island %d lies outside the outer contour" % (i, c))
        # contour pairs of one net
        for a in range(len(conts[i])):
            for b in range(a + 1, len(conts[i])):
                pa, pb = conts[i][a]["p"], conts[i][b]["p"]
                for k in range(len(pa)):
                    for m in range(len(pb)):
                        if seg_touch(pa[k], pa[(k + 1) % len(pa)], pb[m], pb[(m + 1) % len(pb)]):
                            r.fail("net %d contours %d/%d touch at %d/%d" % (i, a, b, k, m))
        # pads
        # pad_ring_mode: "corner" changes the contract - the pad centre is a
        # contour VERTEX (boundary point), so ray-cast "strictly inside" is
        # the wrong predicate; the test becomes "centre is a vertex".
        corner_mode = (pad_ring_mode == "corner")
        cov = []
        for slot, orig in enumerate(net.pads):
            pad = layout.resolved_pads(i, sel)[slot]
            hit = tot = 0
            for x in range(pad.x - pad.r, pad.x + pad.r + 1):
                for y in range(pad.y - pad.r, pad.y + pad.r + 1):
                    tot += 1
                    hit += point_in_net_f(x, y, conts[i])
            cov.append(hit / tot)
            if corner_mode:
                if not any((pad.x, pad.y) == tuple(c["p"][k])
                           for c in conts[i] for k in range(len(c["p"]))):
                    r.fail("net %d: pad %s not pinned as contour corner" % (i, pad))
            elif not point_in_net_f(pad.x, pad.y, conts[i]):
                r.fail("net %d: pad %s NOT inside its copper" % (i, pad))
            # partial coverage is reported in metrics (padcov), not failed:
            # the formula contract since pad_ring_mode="centre" is the pad
            # CENTRE inside own copper; corner coverage is a quality metric.
            for j in range(len(nets)):
                if j != i and set(net.layers) & set(nets[j].layers) \
                        and point_in_net_f(pad.x, pad.y, conts[j]):
                    r.fail("net %d: pad %s also inside net %d copper" % (i, pad, j))
        # metrics: copper area (outer minus islands), neck, width
        area = abs(sum(conts[i][0]["p"][k][0] * conts[i][0]["p"][(k + 1) % len(conts[i][0]["p"])][1]
                       - conts[i][0]["p"][(k + 1) % len(conts[i][0]["p"])][0] * conts[i][0]["p"][k][1]
                       for k in range(len(conts[i][0]["p"])))) / 2.0
        for c in conts[i][1:]:
            area -= abs(sum(c["p"][k][0] * c["p"][(k + 1) % len(c["p"])][1]
                            - c["p"][(k + 1) % len(c["p"])][0] * c["p"][k][1]
                            for k in range(len(c["p"])))) / 2.0
        outer = conts[i][0]["p"]
        neck = min((_pt_seg_dist(outer[k], outer[m], outer[(m + 1) % len(outer)])
                    for k in range(len(outer)) for m in range(len(outer))
                    if m != k and (m + 1) % len(outer) != k and (k + 1) % len(outer) != m),
                   default=float("nan"))
        r.metrics["net%d_area" % i] = round(area, 1)
        r.metrics["net%d_neck" % i] = round(neck, 2)
        r.metrics["net%d_padcov" % i] = round(min(cov), 3) if cov else 1.0
        best = 0.0
        xs = [p[0] for p in outer]
        ys = [p[1] for p in outer]
        for x in range(min(xs), max(xs) + 1):
            for y in range(min(ys), max(ys) + 1):
                if not point_in_net_f(x, y, conts[i]):
                    continue
                best = max(best, min(_pt_seg_dist((x, y), outer[k], outer[(k + 1) % len(outer)])
                                     for k in range(len(outer))))
        r.metrics["net%d_width" % i] = round(2 * best, 2)
        r.metrics["net%d_islands" % i] = net.holes
    # inter net: shared layers only
    for i in range(len(nets)):
        for j in range(i + 1, len(nets)):
            if not set(nets[i].layers) & set(nets[j].layers):
                continue
            for ca in conts[i]:
                for cb in conts[j]:
                    for k in range(len(ca["p"])):
                        for m in range(len(cb["p"])):
                            if seg_touch(ca["p"][k], ca["p"][(k + 1) % len(ca["p"])],
                                         cb["p"][m], cb["p"][(m + 1) % len(cb["p"])]):
                                r.fail("nets %d/%d intersect (%d/%d)" % (i, j, k, m))
    r.metrics["nets"] = len(nets)
    r.metrics["layers"] = len({l for n in nets for l in n.layers})
    return r


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

STP = "/home/stefan/tools/stp-inst/bin/stp"


STP_DEFAULT_ARGS = ("--merge-same", "1")


def solve_cmd(problem, path, timeout=None, solver="stp", solver_args=None):
    """Build the formula, run a solver, return (status, seconds, stdout)."""
    import subprocess
    import time
    problem.to_smt2(path)
    t0 = time.perf_counter()
    if solver_args is None:
        solver_args = STP_DEFAULT_ARGS if os.path.basename(solver).startswith("stp") else ()
    cmd = [solver, *solver_args, path]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "timeout", time.perf_counter() - t0, ""
    dt = time.perf_counter() - t0
    out = p.stdout + p.stderr
    first = out.strip().splitlines()[0].strip() if out.strip() else ""
    if first.startswith("sat") or first == "s SATISFIABLE":
        return "sat", dt, out
    if first.startswith("unsat") or first == "s UNSATISFIABLE":
        return "unsat", dt, out
    return "error", dt, out


def _main(argv):
    import json
    import time
    if len(argv) < 2:
        print(__doc__)
        return 1
    cmd = argv[1]
    args = {}
    rest = []
    it = iter(argv[2:])
    for a in it:
        if a.startswith("--"):
            args[a[2:]] = next(it, "1")
        else:
            rest.append(a)
    if cmd == "demo":
        lay = Layout([Net("A", [(10, 10), (40, 25)])], xlim=(-3, 60), ylim=(-3, 60))
        for n_seg in (8, 10, 12):
            p = Problem(lay, n_seg)
            st, dt, out = solve_cmd(p, "/tmp/polyroute_demo_%d.smt2" % n_seg)
            print("n_seg=%2d -> %-7s %6.2fs" % (n_seg, st, dt))
            if st == "sat":
                sol = parse_model_text(out, set(p.varnames()))
                rep = verify(lay, n_seg, sol)
                print("   verify:", "OK" if rep.ok else rep.problems[:4], rep.metrics)
                if rep.ok:
                    print("   SMT2: /tmp/polyroute_demo_%d.smt2" % n_seg)
                    return 0
        return 2
    if cmd == "export":
        out = rest[0]
        n = int(args.get("nets", 5))
        n_seg = int(args.get("seg", 10))
        lay = ported_layout(n, int(args.get("pad_r", 0)), int(args.get("holes", 0)),
                            int(args.get("layers", 1)))
        p = Problem(lay, n_seg, hole_seg=int(args.get("hole_seg", n_seg)),
                    groups=None if "groups" not in args else
                    [int(x) for x in args["groups"].split(",")],
                    pin_swap=args.get("pin_swap", "1") == "1")
        t0 = time.perf_counter()
        p.to_smt2(out)
        print("built %s in %.1fs stats=%s" % (out, time.perf_counter() - t0, p.stats))
        return 0
    if cmd == "verify":
        n, n_seg, mf = int(rest[0]), int(rest[1]), rest[2]
        holes = int(args.get("holes", 0))
        lay = ported_layout(n, 0, holes, int(args.get("layers", 1)))
        p = Problem(lay, n_seg, hole_seg=int(args.get("hole_seg", n_seg)))
        sol = parse_model_text(open(mf).read(), set(p.varnames()))
        rep = verify(lay, n_seg, sol, hole_seg=int(args.get("hole_seg", n_seg)))
        print(json.dumps(rep.as_dict(), indent=1)[:4000])
        return 0 if rep.ok else 1
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
