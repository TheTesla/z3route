# SAT-based PCB routing — closed trace contour as polygon boundary (v3)
#
# Same model as v2 (Stefan's design: trace chain = polygon contour, closed,
# pads inside via even-odd ray casting), but ALL geometric predicates now use
# Stefan's multiplication-free technique from routehvd_stp.py:
#
#  1. Edge-pair collision (inter-route AND self-intersection): the contour
#     edges ARE trace segments (start point, dr in 0..7, length labs), so
#     check_collision_core applies verbatim — rotate b into a's frame via
#     dra bit tricks, then a 64-case matrix of additions/comparisons only.
#     Zero multiplications (v2 used 4 cross products = 16x16->32 mults per
#     edge pair; 22032 pairs at n=18 dominated the bit-blasted CNF size).
#
#  2. Pad-in-polygon (even-odd ray casting): the PNPOLY division
#     (x_j-x_i)*(py-y_i)/(y_j-y_i) becomes multiplication-free because every
#     contour edge direction is one of the 8 compass values:
#       - horizontal edges never straddle the vertical ray
#       - vertical edges (dr 0/4): crossing x = x0, test px < x0
#       - diagonal edges (dr 1/3/5/7): slope is +-1, so
#         x_cross = x0 +- (py - y0), test px < x_cross
#     All additions/comparisons in 2W-bit exact arithmetic.
#
# Bend/segment equations, board limits, closure: unchanged from v2.

import time
import z3

DIRS = {0: (0, 1), 1: (1, 1), 2: (1, 0), 3: (1, -1),
        4: (0, -1), 5: (-1, -1), 6: (-1, 0), 7: (-1, 1)}


# ---- Stefan's multiplication-free collision core (verbatim from routehvd_stp.py) ----

def check_collision_core(xa, ya, dra, la, xb, yb, drb, lb):
    xd = xb - xa; yd = yb - ya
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


def check_collision(xa, ya, dra, la, xb, yb, drb, lb):
    lacabs = z3.If(la >= 0, la, -la)
    lbcabs = z3.If(lb >= 0, lb, -lb)
    return check_collision_core(xa, ya, dra, lacabs, xb, yb, drb, lbcabs)


# ---- multiplication-free even-odd crossing for 8-direction edges ----

def edge_crosses_ray(px, py, x0, y0, dr, labs, W):
    """Does the edge from (x0,y0) in direction dr with step-length labs cross
    the vertical ray going up from (px,py)? PNPOLY semantics with half-open
    straddle rule: count if (y0 > py) != (y1 > py) and px < x_at_y_py.
    Multiplication-free: slope is 0, vertical, or +-1."""
    dx, dy = DIRS[dr]
    x1 = x0 + labs * dx
    y1 = y0 + labs * dy
    straddle = (y0 > py) != (y1 > py)
    spx = z3.SignExt(W, px)
    sp0 = z3.SignExt(W, py) - z3.SignExt(W, y0)   # py - y0 in 2W-bit signed
    if dx == 0:
        # vertical edge: crossing x = x0
        x_cross = z3.SignExt(W, x0)
    elif dy == 0:
        # horizontal edge can never straddle; return constant false
        return z3.BoolVal(False)
    elif dr in (1, 5):
        # slope +1: x_cross = x0 + (py - y0)
        x_cross = z3.SignExt(W, x0) + sp0
    else:  # dr in (3, 7): slope -1
        x_cross = z3.SignExt(W, x0) - sp0
    return z3.And(straddle, spx < x_cross)


def edge_crosses_ray_dir(px, py, x0, y0, dr_term, labs, W):
    """z3-expression version: direction is a BitVec term, so the crossing
    predicate is an If-chain over the 8 compass directions (multiplication-
    free branch per direction)."""
    spx = z3.SignExt(W, px)
    sp0 = z3.SignExt(W, py) - z3.SignExt(W, y0)
    y0e = z3.SignExt(W, y0)
    y1e = y0e + z3.SignExt(W, z3.If(dr_term == 0, labs, 0)) \
              + z3.SignExt(W, z3.If(dr_term == 1, labs, 0)) \
              - z3.SignExt(W, z3.If(dr_term == 3, labs, 0)) \
              - z3.SignExt(W, z3.If(dr_term == 4, labs, 0)) \
              - z3.SignExt(W, z3.If(dr_term == 5, labs, 0)) \
              + z3.SignExt(W, z3.If(dr_term == 7, labs, 0))
    straddle = (y0e > z3.SignExt(W, py)) != (y1e > z3.SignExt(W, py))
    x_cross = z3.If(dr_term == 0, z3.SignExt(W, x0),
             z3.If(dr_term == 4, z3.SignExt(W, x0),
             z3.If(dr_term == 1, z3.SignExt(W, x0) + sp0,
             z3.If(dr_term == 3, z3.SignExt(W, x0) - sp0,
             z3.If(dr_term == 5, z3.SignExt(W, x0) + sp0,
             z3.If(dr_term == 7, z3.SignExt(W, x0) - sp0,
                   z3.BitVecVal(0, 2 * W)))))))
    return z3.And(straddle, spx < x_cross)


def point_in_polygon_evenodd(px, py, route, n_seg, W):
    """even-odd over the closed contour using directional crossing tests."""
    crossing = z3.BoolVal(False)
    for k in range(n_seg):
        p = route["pts"][k]
        hit = edge_crosses_ray_dir(px, py, p["x"], p["y"],
                                   route["drs"][k], route["labs"][k], W)
        crossing = z3.Xor(crossing, hit)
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

        # labs[k] = |l_k| as an expression, precomputed for edge predicates
        r["labs"] = [z3.If(ls[k] < 0, -ls[k], ls[k]) for k in range(n_seg)]
        labs = r["labs"]

        # closed loop: segment equations with wraparound
        for k in range(n_seg):
            nxt = pts[(k + 1) % n_seg]
            s.add(labs[k] >= 1, labs[k] <= l_max)
            eqs = []
            for d in range(8):
                dx, dy = DIRS[d]
                eqs.append(z3.And(drs[k] == d,
                                  nxt["x"] == pts[k]["x"] + labs[k] * dx,
                                  nxt["y"] == pts[k]["y"] + labs[k] * dy))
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

    # pads inside own contour (even-odd, multiplication-free)
    for i, r in enumerate(routes):
        padA = (z3.BitVecVal(1, W), z3.BitVecVal(2 * (n_routes - i), W))
        padB = (z3.BitVecVal(2 * (10 + i), W), z3.BitVecVal(2 * 20, W))
        for px, py in (padA, padB):
            s.add(point_in_polygon_evenodd(px, py, r, n_seg, W))

    # self-intersection: non-adjacent edges of the SAME contour must not
    # collide (Stefan's core, edges as trace segments)
    self_checks = 0
    for r in routes:
        n = n_seg
        for k in range(n):
            for m in range(k + 1, n):
                if (m + 1) % n == k or (k + 1) % n == m:
                    continue  # adjacent share a vertex
                s.add(check_collision(r["pts"][k]["x"], r["pts"][k]["y"],
                                      r["drs"][k], r["labs"][k],
                                      r["pts"][m]["x"], r["pts"][m]["y"],
                                      r["drs"][m], r["labs"][m]))
                self_checks += 1

    # inter-route collisions: edge pairs of different contours (Stefan's core)
    n_checks = 0
    for i in range(n_routes):
        for j in range(i + 1, n_routes):
            ri, rj = routes[i], routes[j]
            for k in range(n_seg):
                for m in range(n_seg):
                    s.add(check_collision(ri["pts"][k]["x"], ri["pts"][k]["y"],
                                          ri["drs"][k], ri["labs"][k],
                                          rj["pts"][m]["x"], rj["pts"][m]["y"],
                                          rj["drs"][m], rj["labs"][m]))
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
    path = f"/tmp/contour3_{n_routes}.smt2"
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
        path, self_checks, nchecks, ndecls = export_and_solve(n, n_seg=n_seg)
        build_t = time.perf_counter() - t0
        t0 = time.perf_counter()
        p = subprocess.run(["/home/stefan/tools/stp", path], capture_output=True, text=True)
        stp_t = time.perf_counter() - t0
        out1 = p.stdout.strip().split("\n")[0]
        print(f"n={n}: selfchk={self_checks} crosschk={nchecks} decls={ndecls} "
              f"build={build_t:.1f}s STP={stp_t:.2f}s -> {out1}", flush=True)
