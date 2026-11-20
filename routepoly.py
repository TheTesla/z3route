# SAT-based PCB routing with polygons instead of traces
#
# Idea: replace 45-degree traces (chain of segments) with polygons.
#   - A route is a polygon (rectilinear or 45-degree shape) with defined, possibly
#     variable width along its course.
#   - Pads/pads must lie provably INSIDE the polygon (point-in-polygon test).
#   - Polygon edges must not intersect other polygons' edges, and not self-intersect.
#   - Hierarchies possible (later): polygons inside a parent polygon; only children
#     of the same parent can collide with each other, parents collide with parents.
#
# Implemented here: flat (no hierarchy), benchmarked against the trace model.
#
# The point-in-polygon algorithm referenced: Ray-Casting (even-odd rule),
# a.k.a. crossing-number algorithm; alternative: Winding Number.

import time
import z3


# ---------------------------------------------------------------------------
# Geometry primitives as BitVec expressions (signed, W bits)
# ---------------------------------------------------------------------------

def sign(v, W):
    """value as signed bitvec of width W"""
    return v


def cross_test(ox, oy, ax, ay, bx, by, W):
    """cross product sign test: (a-o) x (b-o) == (ax-ox)*(by-oy) - (ay-oy)*(bx-ox)

    Returns a boolean term. Products are done in width 2W to avoid overflow,
    then we compare signs only.
    """
    lo = ax - ox
    ro = ay - oy
    lx = bx - ox
    ry = by - oy
    prod1 = lo * ry
    prod2 = ro * lx
    # sign of prod1 - prod2: compare without full subtraction (2W-bit signed sub is fine)
    return prod1 != prod2, prod1, prod2


def segments_intersect(p1x, p1y, p2x, p2y, p3x, p3y, p4x, p4y, W):
    """proper segment intersection test (p1-p2 vs p3-p4) via orientation tests.

    collides = (orient(p1,p2,p3) != orient(p1,p2,p4)) AND (orient(p3,p4,p1) != orient(p3,p4,p2))
    For simplicity we use strict orientation difference (ignoring collinear touch cases,
    which for routing widths are handled by polygon inflation anyway).
    """
    def orient(ox, oy, ax, ay, bx, by):
        # sign of cross product (a-o) x (b-o) in 2W-bit arithmetic
        lo = z3.SignExt(W, ax) - z3.SignExt(W, ox)
        ro = z3.SignExt(W, ay) - z3.SignExt(W, oy)
        lx = z3.SignExt(W, bx) - z3.SignExt(W, ox)
        ry = z3.SignExt(W, by) - z3.SignExt(W, oy)
        cross = lo * ry - ro * lx
        return cross

    c1 = orient(p1x, p1y, p2x, p2y, p3x, p3y)
    c2 = orient(p1x, p1y, p2x, p2y, p4x, p4y)
    c3 = orient(p3x, p3y, p4x, p4y, p1x, p1y)
    c4 = orient(p3x, p3y, p4x, p4y, p2x, p2y)

    def sgn(c):
        return z3.If(c > 0, z3.BitVecVal(1, 2), z3.If(c < 0, z3.BitVecVal(2, 2), z3.BitVecVal(0, 2)))

    return z3.And(sgn(c1) != sgn(c2), sgn(c3) != sgn(c4))


def point_in_polygon(px, py, poly, W):
    """Ray-casting (even-odd) point-in-polygon for a CONVEX polygon with
    vertices in consistent orientation: point is inside iff it is on the same
    side of every edge. This is exact and cheap for convex polys.

    For concave polygons one would use the crossing number over all edges
    (XOR of edge-crossing booleans). We implement the crossing-number version
    to support general polygons, but benchmark convex first.
    """
    # general even-odd: count crossings of ray +y direction with polygon edges
    crossing = z3.BoolVal(False)
    n = len(poly)
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        # edge (a,b) crosses vertical ray from (px,py) upward iff:
        #   ((ay > py) != (by > py))  -- straddles py
        #   and px < intersection_x   -- crossing point right of px
        # intersection_x = ax + (py - ay) * (bx - ax) / (by - ay)
        # To avoid division: rearrange with sign of (by - ay):
        #   px < ax + (py-ay)*(bx-ax)/(by-ay)
        # <=> (by-ay) > 0: (px-ax)*(by-ay) < (py-ay)*(bx-ax)
        #     (by-ay) < 0: (px-ax)*(by-ay) > (py-ay)*(bx-ax)
        # For integer 45-degree geometry (bx-ax, by-ay in {-w..w}) this is exact in 2W bits.
        straddle = (ay > py) != (by > py)
        lo = z3.SignExt(W, px) - z3.SignExt(W, ax)
        ro = z3.SignExt(W, by) - z3.SignExt(W, ay)
        lx = z3.SignExt(W, py) - z3.SignExt(W, ay)
        ry = z3.SignExt(W, bx) - z3.SignExt(W, ax)
        lhs = lo * ro
        rhs = lx * ry
        hit = z3.If(ro >= 0, z3.ULT(z3.BitVecVal(0, 2 * W), rhs - lhs) if False else lhs < rhs,
                    lhs > rhs)
        crossing = z3.Xor(crossing, z3.And(straddle, hit))
    return crossing


# ---------------------------------------------------------------------------
# Model: each route = convex polygon (quad or pentagon) with fixed vertices
# We parameterize the polygon by a spine (like the old traces) plus a width w:
# polygon = Minkowski sum of spine with a disc of radius w (approximated by the
# 45-degree "stadium" = union of quads). To keep it SAT-friendly we model each
# route as a CHAIN of quads (one quad per spine segment), sharing edges, forming
# an orthogonal/45-degree polygon. Self-intersection is prevented structurally
# by construction (chain layout), so only inter-route collisions need checks.
#
# Simplest correct first version: each route is ONE convex quad (a fat line
# from pad A to pad B with width w). This captures "connection with defined
# width", benchmarks cleanly, and can be extended to chains later.
# ---------------------------------------------------------------------------

def build_quad_route_problem(n_routes=5, W=8, width=2, board=64):
    """n_routes convex quads, each connecting pad i (left edge) to pad i' (right edge).
    Polygon vertices are free within board bounds. Constraints:
      - pads inside their polygon (point-in-polygon, convex = same-side tests)
      - polygon-polygon edge non-intersection for all pairs
      - vertices within board
    """
    s = z3.Solver()
    polys = []
    pads = []
    for i in range(n_routes):
        # pad positions (fixed constants like the trace model: x=1, y=2*(18-i) -> scaled to board)
        pax = z3.BitVecVal(2, W)
        pay = z3.BitVecVal(2 * (n_routes - i) + 8, W)
        pbx = z3.BitVecVal(2 * (10 + i) + 4, W)
        pby = z3.BitVecVal(board - 4, W)
        pads.append((pax, pay, pbx, pby))
        # polygon = quad: pad A region circle approximated by 4 offset points around each pad
        # vertices v0..v3 free
        vs = [z3.BitVec(f"v{i}_{k}_x", W) for k in range(4)], [z3.BitVec(f"v{i}_{k}_y", W) for k in range(4)]
        polys.append(vs)

    def convex_and_contains(px, py, vsx, vsy, W):
        """convex polygon (v0..v3 CCW) contains point p: all cross products >= 0"""
        inside = None
        for k in range(4):
            ax, ay = vsx[k], vsy[k]
            bx, by = vsx[(k + 1) % 4], vsy[(k + 1) % 4]
            lo = z3.SignExt(W, bx) - z3.SignExt(W, ax)
            ro = z3.SignExt(W, by) - z3.SignExt(W, ay)
            lx = z3.SignExt(W, px) - z3.SignExt(W, ax)
            ry = z3.SignExt(W, py) - z3.SignExt(W, ay)
            cross = lo * ry - ro * lx
            cond = cross >= 0
            inside = cond if inside is None else z3.And(inside, cond)
        return inside

    # pad containment (both pads inside)
    for i in range(n_routes):
        vsx, vsy = polys[i]
        pax, pay, pbx, pby = pads[i]
        s.add(convex_and_contains(pax, pay, vsx, vsy, W))
        s.add(convex_and_contains(pbx, pby, vsx, vsy, W))

    # board bounds
    for i in range(n_routes):
        vsx, vsy = polys[i]
        for k in range(4):
            s.add(vsx[k] >= 0, vsx[k] < board)
            s.add(vsy[k] >= 0, vsy[k] < board)

    # polygon-polygon non-intersection: any edge pair must not properly intersect
    n_edge_checks = 0
    for i in range(n_routes):
        for j in range(i + 1, n_routes):
            vsxi, vsyi = polys[i]
            vsxj, vsyj = polys[j]
            for k in range(4):
                a1x, a1y = vsxi[k], vsyi[k]
                a2x, a2y = vsxi[(k + 1) % 4], vsyi[(k + 1) % 4]
                for m in range(4):
                    b1x, b1y = vsxj[m], vsyj[m]
                    b2x, b2y = vsxj[(m + 1) % 4], vsyj[(m + 1) % 4]
                    s.add(z3.Not(segments_intersect(a1x, a1y, a2x, a2y, b1x, b1y, b2x, b2y, W)))
                    n_edge_checks += 1
    return s, n_edge_checks


if __name__ == "__main__":
    import sys
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    t0 = time.perf_counter()
    s, nchecks = build_quad_route_problem(n_routes=n)
    build_t = time.perf_counter() - t0
    print(f"n_routes={n}: build {build_t:.2f} s, edge-intersection checks: {nchecks}", flush=True)
    t0 = time.perf_counter()
    r = s.check()
    print(f"z3 check: {r} in {time.perf_counter()-t0:.1f} s", flush=True)
    if r == z3.sat:
        print("model found (polygon routing works)", flush=True)
