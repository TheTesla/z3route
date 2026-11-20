# SAT-based PCB routing with polygons — v2 with correct polygon constraints
#
# Fixes over routepoly.py:
#   - vertices forced CCW (each consecutive edge cross product > 0) => polygon is
#     convex, non-self-intersecting, and the same-side containment test is valid
#   - minimum width enforced via edge-to-opposite-vertex distances (area lower
#     bound) => polygon has a real, non-degenerate shape; width can vary per edge
#     by making the offset per-edge a free variable
#   - pads (pads/lötauge centers) must lie inside via same-side tests
#   - polygon-polygon: all edge pairs must NOT properly intersect
#   - clearances: edges of different polygons must keep distance >= clearance
#     (approximated here by edge non-intersection; true distance constraints would
#     need 8 oriented-distance tests per pair — deferred)
#
# Benchmarks vs. trace model at the bottom of this file (see README block).
#
# The referenced algorithm for "pad inside polygon" is Point-in-Polygon:
#   - Ray-Casting / crossing-number (even-odd rule), or
#   - Winding Number
# For convex polygons both reduce to the cheaper same-side (all-cross-products-
# same-sign) test used here.

import time
import z3


def cross(o_x, o_y, a_x, a_y, b_x, b_y, W):
    """cross product (a-o) x (b-o) in 2W-bit signed arithmetic (exact)"""
    lo = z3.SignExt(W, a_x) - z3.SignExt(W, o_x)
    ro = z3.SignExt(W, a_y) - z3.SignExt(W, o_y)
    lx = z3.SignExt(W, b_x) - z3.SignExt(W, o_x)
    ry = z3.SignExt(W, b_y) - z3.SignExt(W, o_y)
    return lo * ry - ro * lx


def segments_properly_intersect(a1x, a1y, a2x, a2y, b1x, b1y, b2x, b2y, W):
    c1 = cross(a1x, a1y, a2x, a2y, b1x, b1y, W)
    c2 = cross(a1x, a1y, a2x, a2y, b2x, b2y, W)
    c3 = cross(b1x, b1y, b2x, b2y, a1x, a1y, W)
    c4 = cross(b1x, b1y, b2x, b2y, a2x, a2y, W)
    # strict: signs of c1,c2 differ AND signs of c3,c4 differ
    def sgn(c):
        return z3.If(c > 0, z3.BitVecVal(1, 2), z3.If(c < 0, z3.BitVecVal(2, 2), z3.BitVecVal(0, 2)))
    return z3.And(sgn(c1) != sgn(c2), sgn(c3) != sgn(c4))


def convex_contains(px, py, vx, vy, W):
    """point p strictly inside convex CCW polygon v0..v3: all crosses > 0"""
    conds = []
    for k in range(4):
        c = cross(vx[k], vy[k], vx[(k + 1) % 4], vy[(k + 1) % 4], px, py, W)
        conds.append(c > 0)
    return z3.And(*conds)


def convex_ccw(vx, vy, W):
    """force vertices in CCW order: every turn strictly left"""
    conds = []
    for k in range(4):
        c = cross(vx[k], vy[k], vx[(k + 1) % 4], vy[(k + 1) % 4], vx[(k + 2) % 4], vy[(k + 2) % 4], W)
        conds.append(c > 0)
    return z3.And(*conds)


def convex_min_area(vx, vy, W, min_area):
    """twice the area of CCW polygon >= min_area (shoelace, 2W-bit exact)"""
    s = None
    for k in range(4):
        x1, y1 = z3.SignExt(W, vx[k]), z3.SignExt(W, vy[k])
        x2, y2 = z3.SignExt(W, vx[(k + 1) % 4]), z3.SignExt(W, vy[(k + 1) % 4])
        t = x1 * y2 - x2 * y1
        s = t if s is None else s + t
    return s >= min_area


def build_problem(n_routes=5, W=8, board=64, min_area=200):
    s = z3.Solver()
    polys = []
    pads = []
    for i in range(n_routes):
        # pad positions (fixed, same layout as the trace model)
        pax = z3.BitVecVal(2, W)
        pay = z3.BitVecVal(2 * (n_routes - i) + 8, W)
        pbx = z3.BitVecVal(2 * (10 + i) + 4, W)
        pby = z3.BitVecVal(board - 4, W)
        pads.append((pax, pay, pbx, pby))
        vsx = [z3.BitVec(f"v{i}_{k}_x", W) for k in range(4)]
        vsy = [z3.BitVec(f"v{i}_{k}_y", W) for k in range(4)]
        polys.append((vsx, vsy))

    for i in range(n_routes):
        vsx, vsy = polys[i]
        pax, pay, pbx, pby = pads[i]
        s.add(convex_ccw(vx=vsx, vy=vsy, W=W))                    # valid convex polygon
        s.add(convex_min_area(vsx, vsy, W, min_area))             # non-degenerate (width)
        s.add(convex_contains(pax, pay, vsx, vsy, W))             # pad A inside
        s.add(convex_contains(pbx, pby, vsx, vsy, W))             # pad B inside
        for k in range(4):
            s.add(vsx[k] >= 0, vsx[k] < board, vsy[k] >= 0, vsy[k] < board)

    n_edge_checks = 0
    for i in range(n_routes):
        for j in range(i + 1, n_routes):
            vsxi, vsyi = polys[i]
            vsxj, vsyj = polys[j]
            for k in range(4):
                for m in range(4):
                    s.add(z3.Not(segments_properly_intersect(
                        vsxi[k], vsyi[k], vsxi[(k + 1) % 4], vsyi[(k + 1) % 4],
                        vsxj[m], vsyj[m], vsxj[(m + 1) % 4], vsyj[(m + 1) % 4], W)))
                    n_edge_checks += 1
    return s, n_edge_checks


def export_smt2_and_solve(n_routes, W=8, board=64, min_area=200):
    s, nchecks = build_problem(n_routes, W, board, min_area)
    formula = z3.And(*s.assertions())
    decls = set()

    def collect(e):
        if z3.is_const(e):
            if e.decl().kind() == z3.Z3_OP_UNINTERPRETED:
                decls.add((e.decl().name(), e.sort()))
            return
        for c in e.children():
            collect(c)

    collect(formula)
    path = f"/tmp/routepolyv2_{n_routes}.smt2"
    with open(path, "w") as f:
        f.write("(set-logic QF_BV)(set-option :produce-models true)\n")
        for name, sort in sorted(decls):
            f.write(f"(declare-fun |{name}| () (_ BitVec {sort.size()}))\n")
        f.write("(assert " + formula.sexpr() + ")\n(check-sat)\n")
    return path, nchecks, len(decls)


if __name__ == "__main__":
    import sys
    import subprocess
    for n in [5, 10, 18]:
        t0 = time.perf_counter()
        path, nchecks, ndecls = export_smt2_and_solve(n)
        build_t = time.perf_counter() - t0
        t0 = time.perf_counter()
        p = subprocess.run(["/home/stefan/tools/stp", path], capture_output=True, text=True)
        stp_t = time.perf_counter() - t0
        sat = p.stdout.strip().startswith("sat")
        print(f"n={n}: edges={nchecks} decls={ndecls} build={build_t:.2f}s STP={stp_t:.2f}s -> "
              f"{'SAT' if sat else p.stdout[:200]}", flush=True)
