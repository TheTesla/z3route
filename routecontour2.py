# SAT-based PCB routing — closed trace contour as polygon boundary (v2)
#
# Model (Stefan's design): the existing trace modeling (points p0..pn, dr, l,
# 45-deg bends — same equations as routehvd.ipynb) defines the POLYGON CONTOUR.
# The contour is CLOSED (pn == p0), so the trace chain encloses an area.
# Pads are fixed points that must lie provably INSIDE the enclosed area
# (even-odd ray casting). Multiple pads per polygon without prescribing an
# order — the contour just has to wind around all of them.
#
# Constraints:
#   - closed loop: segment equations p_{k+1} = p_k + dir(dr_k)*|l_k| with
#     wraparound (last segment returns to p0), bend_45 with wraparound
#   - board limits for every contour point
#   - self-intersection forbidden: non-adjacent contour edges must not cross
#   - pads strictly inside: even-odd ray casting (vertical ray, exact in 2W-bit)
#   - inter-route: all contour edge pairs of different routes must not cross
#
# Why v1 failed: pads were placed ON the contour (degenerate even-odd test)
# and one contour point was forced outside the board (x = -1). v2 fixes both:
# pads are independent fixed points, contour is free + closed.

import time
import z3

DIRS = {0: (0, 1), 1: (1, 1), 2: (1, 0), 3: (1, -1),
        4: (0, -1), 5: (-1, -1), 6: (-1, 0), 7: (-1, 1)}


def cross(o_x, o_y, a_x, a_y, b_x, b_y, W):
    lo = z3.SignExt(W, a_x) - z3.SignExt(W, o_x)
    ro = z3.SignExt(W, a_y) - z3.SignExt(W, o_y)
    lx = z3.SignExt(W, b_x) - z3.SignExt(W, o_x)
    ry = z3.SignExt(W, b_y) - z3.SignExt(W, o_y)
    return lo * ry - ro * lx


def seg_intersect(a1x, a1y, a2x, a2y, b1x, b1y, b2x, b2y, W):
    c1 = cross(a1x, a1y, a2x, a2y, b1x, b1y, W)
    c2 = cross(a1x, a1y, a2x, a2y, b2x, b2y, W)
    c3 = cross(b1x, b1y, b2x, b2y, a1x, a1y, W)
    c4 = cross(b1x, b1y, b2x, b2y, a2x, a2y, W)

    def sgn(c):
        return z3.If(c > 0, z3.BitVecVal(1, 2), z3.If(c < 0, z3.BitVecVal(2, 2), z3.BitVecVal(0, 2)))

    return z3.And(sgn(c1) != sgn(c2), sgn(c3) != sgn(c4))


def point_in_polygon_evenodd(px, py, cx, cy, W):
    """even-odd ray casting: vertical ray +y from (px,py); XOR of per-edge
    crossing tests. Exact integer arithmetic in 2W bits."""
    n = len(cx)
    crossing = z3.BoolVal(False)
    for k in range(n):
        ax, ay = cx[k], cy[k]
        bx, by = cx[(k + 1) % n], cy[(k + 1) % n]
        straddle = (ay > py) != (by > py)
        lhs = (z3.SignExt(W, px) - z3.SignExt(W, ax)) * (z3.SignExt(W, by) - z3.SignExt(W, ay))
        rhs = (z3.SignExt(W, py) - z3.SignExt(W, ay)) * (z3.SignExt(W, bx) - z3.SignExt(W, ax))
        hit = z3.If(by > ay, lhs < rhs, lhs > rhs)
        crossing = z3.Xor(crossing, z3.And(straddle, hit))
    return crossing


def build_problem(n_routes=5, n_seg=8, W=8, board=64, l_max=40):
    """Closed contour per route: points p0..p_{n_seg-1}, segments k=0..n_seg-1
    with p_{(k+1)%n_seg}. Pads: A=[1, 2*(n_routes-i)], B=[2*(10+i), 2*20]
    (same layout as the trace model) must be inside the contour."""
    s = z3.Solver()
    routes = []
    for i in range(n_routes):
        pts = [{"x": z3.BitVec(f"p{i}_{k}_x", W), "y": z3.BitVec(f"p{i}_{k}_y", W)}
               for k in range(n_seg)]
        drs = [z3.BitVec(f"d{i}_{k}", 3) for k in range(n_seg)]
        ls = [z3.BitVec(f"l{i}_{k}", W) for k in range(n_seg)]
        routes.append({"pts": pts, "drs": drs, "ls": ls})

    for i, r in enumerate(routes):
        pts, drs, ls = r["pts"], r["drs"], r["ls"]

        # closed loop: segment equations with wraparound
        for k in range(n_seg):
            nxt = pts[(k + 1) % n_seg]
            labs = z3.If(ls[k] < 0, -ls[k], ls[k])
            s.add(labs >= 1, labs <= l_max)
            eqs = []
            for d in range(8):
                dx, dy = DIRS[d]
                eqs.append(z3.And(drs[k] == d,
                                  nxt["x"] == pts[k]["x"] + labs * dx,
                                  nxt["y"] == pts[k]["y"] + labs * dy))
            s.add(z3.Or(*eqs))
            # 45-deg bend to next segment (wraparound: last bends to first)
            dr_next = drs[(k + 1) % n_seg]
            s.add(dr_next == z3.If(ls[k] >= 0,
                                   z3.If(ls[k] == 0, drs[k], drs[k] + 1),
                                   drs[k] - 1))
        # board limits
        for p in pts:
            s.add(p["x"] >= 0, p["x"] < board, p["y"] >= 0, p["y"] < board)

        # contour vertex lists (closed implicitly by wraparound)
        r["cx"] = [p["x"] for p in pts]
        r["cy"] = [p["y"] for p in pts]

    # pads inside own contour (even-odd). Two pads per route, same layout as
    # the trace model.
    for i, r in enumerate(routes):
        padA = (z3.BitVecVal(1, W), z3.BitVecVal(2 * (n_routes - i), W))
        padB = (z3.BitVecVal(2 * (10 + i), W), z3.BitVecVal(2 * 20, W))
        for px, py in (padA, padB):
            s.add(point_in_polygon_evenodd(px, py, r["cx"], r["cy"], W))

    # self-intersection: non-adjacent edges of the SAME contour must not cross
    # (adjacent edges share a vertex -> excluded)
    self_checks = 0
    for r in routes:
        n = n_seg
        for k in range(n):
            for m in range(k + 1, n):
                if m == k or (m + 1) % n == k or (k + 1) % n == m:
                    continue  # adjacent
                s.add(z3.Not(seg_intersect(r["cx"][k], r["cy"][k],
                                           r["cx"][(k + 1) % n], r["cy"][(k + 1) % n],
                                           r["cx"][m], r["cy"][m],
                                           r["cx"][(m + 1) % n], r["cy"][(m + 1) % n], W)))
                self_checks += 1

    # inter-route collisions: all edge pairs of different contours must not cross
    n_checks = 0
    for i in range(n_routes):
        for j in range(i + 1, n_routes):
            ri, rj = routes[i], routes[j]
            for k in range(n_seg):
                for m in range(n_seg):
                    s.add(z3.Not(seg_intersect(ri["cx"][k], ri["cy"][k],
                                               ri["cx"][(k + 1) % n_seg], ri["cy"][(k + 1) % n_seg],
                                               rj["cx"][m], rj["cy"][m],
                                               rj["cx"][(m + 1) % n_seg], rj["cy"][(m + 1) % n_seg], W)))
                    n_checks += 1
    return s, self_checks, n_checks, routes


def export_and_solve(n_routes, n_seg=10, W=8, board=64, l_max=40):
    s, self_checks, nchecks, routes = build_problem(n_routes, n_seg, W, board, l_max)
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
    path = f"/tmp/contour2_{n_routes}.smt2"
    with open(path, "w") as f:
        f.write("(set-logic QF_BV)(set-option :produce-models true)\n")
        for name, sort in sorted(decls):
            f.write(f"(declare-fun |{name}| () (_ BitVec {sort.size()}))\n")
        f.write("(assert " + formula.sexpr() + ")\n(check-sat)\n")
    return path, self_checks, nchecks, len(decls)


if __name__ == "__main__":
    import subprocess
    import sys
    n_seg = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    print(f"n_seg={n_seg}: (n_seg+8)/2 = {(n_seg+8)/2:.0f} left-bends, "
          f"{(n_seg-8)/2:.0f} right-bends -> concave possible: {n_seg >= 10}", flush=True)
    for n in [5, 10, 18]:
        t0 = time.perf_counter()
        path, self_checks, nchecks, ndecls = export_and_solve(n)
        build_t = time.perf_counter() - t0
        t0 = time.perf_counter()
        p = subprocess.run(["/home/stefan/tools/stp", path], capture_output=True, text=True)
        stp_t = time.perf_counter() - t0
        out1 = p.stdout.strip().split("\n")[0]
        print(f"n={n}: selfchk={self_checks} crosschk={nchecks} decls={ndecls} "
              f"build={build_t:.1f}s STP={stp_t:.2f}s -> {out1}", flush=True)
