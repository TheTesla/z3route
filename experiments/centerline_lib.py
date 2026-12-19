"""Centerline SAT routing benchmark library (experiments/).

Self-contained snapshot of the routehvd model with:
  - original collision predicate (fixed lbt parity bug) for the baseline,
  - SA9 shared-interval separating-axis collision predicate,
  - channel/corridor decomposition (sound when per-net convex corridors are
    pairwise disjoint; all cross-net collision constraints are then omitted),
  - independent exact-geometry verifier.

Model semantics are identical to routehvd.ipynb: a trace has n points and n-1
segments; segment i goes from point i to point i+1 with direction dr_i and
length |l_i|; sign(l_i) is the 45-degree turn to dr_{i+1}.
"""
import z3

z3.set_param("verbose", 0)
z3.set_param("parallel.enable", False)
z3.set_param("smt.threads", 1)
z3.set_param("sat.threads", 1)
z3.set_param("parallel.threads.max", 1)
z3.set_param("sat.minimize_lemmas", True)
z3.set_param("sat.core.minimize", True)
z3.set_param("sat.restart.fast", True)
z3.set_param("sat.gc.burst", True)
z3.set_param("sat.gc.initial", 500000)

DIRS = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]


# ----------------------------------------------------------------------------
# Original model functions (same as routehvd.ipynb, lbt fixed)
# ----------------------------------------------------------------------------
def bend_45(l, dr0, dr1):
    return dr1 == z3.If(l >= 0, z3.If(l == 0, dr0, dr0 + 1), dr0 - 1)


def segment(x0, y0, x1, y1, dr, l):
    labs = z3.If(l < 0, -l, l)
    return z3.If(dr == 0, z3.And(x1 == x0, y1 == y0 + labs),
           z3.If(dr == 1, z3.And(x1 == x0 + labs, y1 == y0 + labs),
           z3.If(dr == 2, z3.And(x1 == x0 + labs, y1 == y0),
           z3.If(dr == 3, z3.And(x1 == x0 + labs, y1 == y0 - labs),
           z3.If(dr == 4, z3.And(x1 == x0, y1 == y0 - labs),
           z3.If(dr == 5, z3.And(x1 == x0 - labs, y1 == y0 - labs),
           z3.If(dr == 6, z3.And(x1 == x0 - labs, y1 == y0),
           z3.If(dr == 7, z3.And(x1 == x0 - labs, y1 == y0 + labs),
           False))))))))


def _core(xa, ya, dra, la, xb, yb, drb, lb):
    xd = xb - xa
    yd = yb - ya
    drd = (drb - dra)
    xt4 = z3.If((dra >> 2) & 1 == 1, -xd, xd)
    yt4 = z3.If((dra >> 2) & 1 == 1, -yd, yd)
    xt2 = z3.If((dra >> 1) & 1 == 1, -yt4, xt4)
    yt2 = z3.If((dra >> 1) & 1 == 1, xt4, yt4)
    xt = z3.If(dra & 1 == 1, xt2 - yt2, xt2)
    yt = z3.If(dra & 1 == 1, yt2 + xt2, yt2)
    lat = z3.If(dra & 1 == 1, 2 * la, la)
    lbt = z3.If(z3.And(dra & 1 == 1, drb & 1 == 1), 2 * lb, lb)
    collision = z3.If(drd == 0, z3.If(xt == 0, z3.If(yt <= 0, lbt >= -yt, yt <= lat), False),
           z3.If(drd == 1, z3.If(yt - xt >= 0, z3.If(yt - xt <= lat, z3.If(xt <= 0, lbt >= -xt, False), False), False),
           z3.If(drd == 2, z3.If(yt >= 0, z3.If(yt <= lat, z3.If(xt <= 0, lbt >= -xt, False), False), False),
           z3.If(drd == 3, z3.If(yt + xt >= 0, z3.If(yt + xt <= lat, z3.If(xt <= 0, lbt >= -xt, False), False), False),
           z3.If(drd == 4, z3.If(xt == 0, z3.If(yt <= 0, False, yt <= lat + lbt), False),
           z3.If(drd == 5, z3.If(yt - xt >= 0, z3.If(yt - xt <= lat, z3.If(xt >= 0, lbt >= xt, False), False), False),
           z3.If(drd == 6, z3.If(yt >= 0, z3.If(yt <= lat, z3.If(xt >= 0, lbt >= xt, False), False), False),
           z3.If(drd == 7, z3.If(yt + xt >= 0, z3.If(yt + xt <= lat, z3.If(xt >= 0, lbt >= xt, False), False), False),
           False))))))))
    return z3.Not(collision)


def check_collision_original(xa, ya, dra, la, xb, yb, drb, lb):
    return _core(xa, ya, dra, z3.If(la >= 0, la, -la),
                 xb, yb, drb, z3.If(lb >= 0, lb, -lb))


# ----------------------------------------------------------------------------
# SA9 shared-interval separating-axis collision
# ----------------------------------------------------------------------------
def _mm(a, b):
    c = a <= b
    return z3.If(c, a, b), z3.If(c, b, a)


def _trace_intervals(trace):
    """Return per-segment 4 (min,max) 9-bit signed projection intervals."""
    pts = []
    for pt in trace:
        X = z3.SignExt(1, pt[0])
        Y = z3.SignExt(1, pt[1])
        pts.append((X, Y, X + Y, X - Y))
    segs = []
    for i in range(len(pts) - 1):
        p, q = pts[i], pts[i + 1]
        segs.append([_mm(p[k], q[k]) for k in range(4)])
    return segs


def sa9_collision_constraints(traces):
    intervals = [_trace_intervals(tr) for tr in traces]
    cons = []
    for a in range(len(traces)):
        for b in range(a + 1, len(traces)):
            for sa in range(len(intervals[a])):
                for sb in range(len(intervals[b])):
                    seps = []
                    for k in range(4):
                        amin, amax = intervals[a][sa][k]
                        bmin, bmax = intervals[b][sb][k]
                        seps.append(z3.Or(amax < bmin, bmax < amin))
                    cons.append(z3.Or(seps))
    return cons


def original_collision_constraints(traces):
    cons = []
    for a in range(len(traces)):
        for b in range(a + 1, len(traces)):
            ta, tb = traces[a], traces[b]
            for ia in range(len(ta) - 1):
                for ib in range(len(tb) - 1):
                    cons.append(check_collision_original(
                        ta[ia][0], ta[ia][1], ta[ia][2], ta[ia][3],
                        tb[ib][0], tb[ib][1], tb[ib][2], tb[ib][3]))
    return cons


# ----------------------------------------------------------------------------
# Board instances
# ----------------------------------------------------------------------------
class Board:
    def __init__(self, name, T, n, starts, ends, xlim, ylim, channels=None,
                 channel_kind=None, channel_bounds=None):
        self.name = name
        self.T = T
        self.n = n
        self.starts = starts
        self.ends = ends
        self.xlim = xlim
        self.ylim = ylim
        # channels: list of (lo,hi) per trace for chosen kind
        # kind 'y': lo <= y <= hi ; kind 'diag': lo <= x-y <= hi
        self.channel_kind = channel_kind
        self.channel_bounds = channel_bounds


def board_fanout(name, T=6, n=8, xlim=(0, 70), ylim=(0, 80)):
    names = ["VCC", "SCL", "SDA", "MFP", "GND", "RST", "ENA", "ENB", "ENC",
             "END", "ENE", "ENF", "ENG", "ENH", "ENI", "ENJ", "ENK", "ENL"]
    starts = [(1, 2 * (18 - i)) for i in range(T)]
    ends = [(2 * (10 + i), 2 * 20) for i in range(T)]
    return Board(name, T, n, starts, ends, xlim, ylim)


def board_bus(name, T=6, n=16, x_start=1, x_end=58, y0=None, pitch=None,
              deltas=None, band_half=None):
    if T <= 6:
        y0 = 8 if y0 is None else y0
        pitch = 9 if pitch is None else pitch
        deltas = (3, -3, 2, -2, 1, -1) if deltas is None else deltas
        band_half = 4 if band_half is None else band_half
    else:
        y0 = 5 if y0 is None else y0
        pitch = 7 if pitch is None else pitch
        deltas = (2, -2, 1, -1, 2, -2, 1, -1) if deltas is None else deltas
        band_half = 3 if band_half is None else band_half
    starts = [(x_start, y0 + pitch * i) for i in range(T)]
    ends = [(x_end, y0 + pitch * i + deltas[i % len(deltas)]) for i in range(T)]
    bounds = [(y0 + pitch * i - band_half, y0 + pitch * i + band_half)
              for i in range(T)]
    # disjointness check: lo_i > hi_{i-1}
    for i in range(1, T):
        assert bounds[i][0] > bounds[i - 1][1], bounds
    return Board(name, T, n, starts, ends, (0, 60), (0, 60),
                 channel_kind="y", channel_bounds=bounds)


def board_diagbus(name, T=6, n=16, cs=None, band_half=None):
    if cs is None:
        if T <= 6:
            cs = tuple(4 + 8 * i for i in range(T))
            default_half = 3
        else:
            cs = tuple(4 + 6 * i for i in range(T))
            default_half = 2
        if band_half is None:
            band_half = default_half
    elif band_half is None:
        band_half = 3
    starts = [(4 + c, 4) for c in cs]
    ends = [(56, 56 - c) for c in cs]
    bounds = [(c - band_half, c + band_half) for c in cs]
    for i in range(1, T):
        assert bounds[i][0] > bounds[i - 1][1], bounds
    return Board(name, T, n, starts, ends, (0, 60), (0, 60),
                 channel_kind="diag", channel_bounds=bounds)


# ----------------------------------------------------------------------------
# Constraint construction
# ----------------------------------------------------------------------------
def declare_trace(name, n):
    return [[z3.BitVec(f"x_{name}_{s:02}", 8),
             z3.BitVec(f"y_{name}_{s:02}", 8),
             z3.BitVec(f"dr_{name}_{s:02}", 3),
             z3.BitVec(f"l_{name}_{s:02}", 8)] for s in range(n)]


def build_problem(board, collision_mode="orig", use_channels=False,
                  channel_kind=None):
    names = ["VCC", "SCL", "SDA", "MFP", "GND", "RST", "ENA", "ENB", "ENC",
             "END", "ENE", "ENF", "ENG", "ENH", "ENI", "ENJ", "ENK", "ENL"][:board.T]
    traces = [declare_trace(nm, board.n) for nm in names]
    cons = []
    # segment + bend constraints
    for tr in traces:
        for i in range(len(tr) - 1):
            cons.append(segment(tr[i][0], tr[i][1], tr[i + 1][0], tr[i + 1][1],
                                tr[i][2], tr[i][3]))
            cons.append(bend_45(tr[i][3], tr[i][2], tr[i + 1][2]))
    # endpoints + board limits
    xmin, xmax = board.xlim
    ymin, ymax = board.ylim
    for i, tr in enumerate(traces):
        sx, sy = board.starts[i]
        ex, ey = board.ends[i]
        cons.extend([tr[0][0] == sx, tr[0][1] == sy,
                     tr[-1][0] == ex, tr[-1][1] == ey])
        for pt in tr:
            cons.extend([pt[0] >= xmin, pt[0] <= xmax,
                         pt[1] >= ymin, pt[1] <= ymax])
    # channels
    if use_channels:
        assert board.channel_bounds is not None
        kind = channel_kind or board.channel_kind
        for ti, tr in enumerate(traces):
            lo, hi = board.channel_bounds[ti]
            for pt in tr:
                if kind == "y":
                    cons.extend([pt[1] >= lo, pt[1] <= hi])
                elif kind == "diag":
                    # x - y in [lo,hi]; board 0..60 -> signed 8-bit safe
                    d = pt[0] - pt[1]
                    cons.extend([d >= lo, d <= hi])
                else:
                    raise ValueError(kind)
    # collisions
    if not use_channels:
        if collision_mode == "orig":
            cons.extend(original_collision_constraints(traces))
        elif collision_mode == "sa9":
            cons.extend(sa9_collision_constraints(traces))
        else:
            raise ValueError(collision_mode)
    return traces, cons


# ----------------------------------------------------------------------------
# Independent exact-geometry verifier
# ----------------------------------------------------------------------------
def verify_points(board, polylines, models_drl=None, check_channels=False):
    """Exact integer verifier for cross-trace intersection, endpoints, bounds,
    and (if dr/l given) segment/bend semantics."""
    problems = []
    for i, pts in enumerate(polylines):
        sx, sy = board.starts[i]
        ex, ey = board.ends[i]
        if pts[0] != (sx, sy):
            problems.append(f"trace{i} start {pts[0]} != {(sx, sy)}")
        if pts[-1] != (ex, ey):
            problems.append(f"trace{i} end {pts[-1]} != {(ex, ey)}")
        for p in pts:
            if not (board.xlim[0] <= p[0] <= board.xlim[1] and
                    board.ylim[0] <= p[1] <= board.ylim[1]):
                problems.append(f"trace{i} point {p} out of board")
        if check_channels and board.channel_bounds is not None:
            lo, hi = board.channel_bounds[i]
            for p in pts:
                val = p[1] if board.channel_kind == "y" else (p[0] - p[1])
                if not (lo <= val <= hi):
                    problems.append(f"trace{i} point {p} outside channel [{lo},{hi}]")
        if models_drl is not None:
            drs, ls = models_drl[i]
            for k in range(len(pts) - 1):
                labs = abs(ls[k])
                dx, dy = DIRS[drs[k] & 7]
                exp = (pts[k][0] + dx * labs, pts[k][1] + dy * labs)
                if exp != pts[k + 1]:
                    problems.append(f"trace{i} seg{k} geometry {exp} != {pts[k+1]}")
            for k in range(len(drs) - 1):
                l = ls[k]
                exp = (drs[k] + (1 if l > 0 else (-1 if l < 0 else 0))) & 7
                if drs[k + 1] != exp:
                    problems.append(f"trace{i} bend{k} dr{drs[k+1]} != {exp}")

    def orient(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def on_seg(a, b, p):
        return (min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and
                min(a[1], b[1]) <= p[1] <= max(a[1], b[1]) and
                orient(a, b, p) == 0)

    def inter(a1, a2, b1, b2):
        o1, o2 = orient(a1, a2, b1), orient(a1, a2, b2)
        o3, o4 = orient(b1, b2, a1), orient(b1, b2, a2)
        if ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and \
           ((o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0)):
            return True
        if o1 == 0 and on_seg(a1, a2, b1):
            return True
        if o2 == 0 and on_seg(a1, a2, b2):
            return True
        if o3 == 0 and on_seg(b1, b2, a1):
            return True
        if o4 == 0 and on_seg(b1, b2, a2):
            return True
        return False

    cross = 0
    for i in range(len(polylines)):
        for j in range(i + 1, len(polylines)):
            A, B = polylines[i], polylines[j]
            for sa in range(len(A) - 1):
                for sb in range(len(B) - 1):
                    if inter(A[sa], A[sa + 1], B[sb], B[sb + 1]):
                        cross += 1
    if cross:
        problems.append(f"cross_trace_collisions={cross}")
    return problems


def _signed8(v):
    v &= 0xFF
    return v - 256 if v >= 128 else v


def _proj9_var(pt):
    """9-bit signed projections of a variable point (x,y)."""
    X = z3.SignExt(1, pt[0])
    Y = z3.SignExt(1, pt[1])
    return [X, Y, X + Y, X - Y]


def _proj9_const(pt):
    x, y = int(pt[0]), int(pt[1])
    return [z3.BitVecVal(x, 9), z3.BitVecVal(y, 9),
            z3.BitVecVal(x + y, 9), z3.BitVecVal(x - y, 9)]


def sa9_free_var_vs_fixed(p0, p1, f0, f1):
    """SA9 collision-free constraint for a variable segment (p0,p1) against a
    fixed constant segment (f0,f1). Both endpoints are 8-bit signed vars/ints;
    projections in 9-bit signed. Touching = collision."""
    A0, A1 = _proj9_var(p0), _proj9_var(p1)
    B0, B1 = _proj9_const(f0), _proj9_const(f1)
    seps = []
    for k in range(4):
        amin, amax = _mm(A0[k], A1[k])
        bmin, bmax = _mm(B0[k], B1[k])
        seps.append(z3.Or(amax < bmin, bmax < amin))
    return z3.Or(seps)


def single_trace_base_constraints(board, ti, tr):
    """Segments, bends, endpoints, board bounds and optional channel for one trace."""
    cons = []
    for i in range(len(tr) - 1):
        cons.append(segment(tr[i][0], tr[i][1], tr[i + 1][0], tr[i + 1][1],
                            tr[i][2], tr[i][3]))
        cons.append(bend_45(tr[i][3], tr[i][2], tr[i + 1][2]))
    sx, sy = board.starts[ti]
    ex, ey = board.ends[ti]
    cons.extend([tr[0][0] == sx, tr[0][1] == sy,
                 tr[-1][0] == ex, tr[-1][1] == ey])
    xmin, xmax = board.xlim
    ymin, ymax = board.ylim
    for pt in tr:
        cons.extend([pt[0] >= xmin, pt[0] <= xmax,
                     pt[1] >= ymin, pt[1] <= ymax])
    if board.channel_bounds is not None:
        lo, hi = board.channel_bounds[ti]
        for pt in tr:
            if board.channel_kind == "y":
                cons.extend([pt[1] >= lo, pt[1] <= hi])
            else:
                d = pt[0] - pt[1]
                cons.extend([d >= lo, d <= hi])
    return cons


def extract_model(m, board, traces):
    polylines = []
    drl = []
    for tr in traces:
        pts = []
        drs = []
        ls = []
        for seg in tr:
            x = _signed8(m.eval(seg[0], model_completion=True).as_long())
            y = _signed8(m.eval(seg[1], model_completion=True).as_long())
            dr = m.eval(seg[2], model_completion=True).as_long() & 7
            l = _signed8(m.eval(seg[3], model_completion=True).as_long())
            pts.append((x, y))
            drs.append(dr)
            ls.append(l)
        polylines.append(pts)
        drl.append((drs, ls))
    return polylines, drl
