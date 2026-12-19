# SAT-based PCB routing — trace backbone + constructively derived polygon
#
# Measured lesson from contour2/contour3 (CONTOUR_FINDINGS.md): free contour
# vertices are a CDCL dead end (closure + rotational symmetry + XOR parity).
# The fix measured here: keep the trace model EXACTLY as backbone (fixed
# endpoints, segment equations, bend_45, Stefan's multiplication-free
# collision core — 143 s for 18 routes) and derive the polygon CONTOUR
# constructively:
#
#   spine:  p0 -> p1 -> ... -> p_{n-1}   (the trace, dr/l as before)
#   contour: forward along the spine, back along offset points
#            q_k = p_k + w_k * N(dr at k)
#   where N(dr) is the unit normal (dr+2 mod 8 direction) and w_k is a FREE
#   VARIABLE per vertex (bounded min_w..max_w) => variable trace width for free.
#
# Pads are p0 and p_{n-1} — they lie ON the spine, hence provably INSIDE the
# closed contour by construction (no even-odd test needed, no XOR chains).
# Collisions: Stefan's core on the spine segments, verbatim.
#
# This file measures whether the constructive contour keeps trace-model
# solve times while adding the polygon layer.

import time
import z3

DIRS = {0: (0, 1), 1: (1, 1), 2: (1, 0), 3: (1, -1),
        4: (0, -1), 5: (-1, -1), 6: (-1, 0), 7: (-1, 1)}


# ---- Stefan's multiplication-free collision core (verbatim) ----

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


def bend_45(l, dr0, dr1):
    return dr1 == z3.If(l >= 0, z3.If(l == 0, dr0, dr0 + 1), dr0 - 1)


def build_problem(n_routes=5, n_seg=5, W=8, board_lo=0, board_hi=80, y_hi=80,
                  min_w=1, max_w=4):
    """Trace backbone identical to routehvd_stp.py + constructive contour with
    free per-vertex width offsets w_k (variable trace width)."""
    s = z3.Solver()
    routes = []
    for i in range(n_routes):
        trace = [[z3.BitVec(f"x_{i}_{k:02d}", W),
                  z3.BitVec(f"y_{i}_{k:02d}", W),
                  z3.BitVec(f"dr_{i}_{k:02d}", 3),
                  z3.BitVec(f"l_{i}_{k:02d}", W)] for k in range(n_seg)]
        widths = [z3.BitVec(f"w_{i}_{k:02d}", W) for k in range(n_seg)]
        routes.append({"trace": trace, "widths": widths})

    for i, r in enumerate(routes):
        tr, ws = r["trace"], r["widths"]
        # endpoints (trace model layout)
        s.add(tr[0][0] == 1, tr[0][1] == 2 * (n_routes - i))
        s.add(tr[-1][0] == 2 * (10 + i), tr[-1][1] == 2 * 20)
        # segment equations
        for k in range(n_seg - 1):
            x0, y0, dr, l = tr[k]
            x1, y1 = tr[k + 1][0], tr[k + 1][1]
            labs = z3.If(l < 0, -l, l)
            eqs = []
            for d in range(8):
                dx, dy = DIRS[d]
                eqs.append(z3.And(dr == d, x1 == x0 + labs * dx, y1 == y0 + labs * dy))
            s.add(z3.Or(*eqs))
            if k < n_seg - 2:
                s.add(bend_45(l, dr, tr[k + 1][2]))
        # coordinate limits
        for p in tr:
            s.add(p[0] >= board_lo, p[0] <= board_hi, p[1] >= board_lo, p[1] <= y_hi)
        # width bounds (free variables => variable width along the course)
        for w in ws:
            s.add(w >= min_w, w <= max_w)

        # construct contour offset points q_k = p_k + w_k * N(dr_at_k)
        # normal = direction rotated +90 deg = DIRS[(dr+2) % 8]; dr at vertex k
        # is the incoming segment direction (dr[k-1] for k>=1, dr[0] for k=0)
        qs = []
        for k in range(n_seg):
            dr_here = tr[max(0, k - 1)][2]
            nx_e = None
            ny_e = None
            for d in range(8):
                dx, dy = DIRS[d]
                ndx, ndy = DIRS[(d + 2) % 8]
                nxv = z3.BitVecVal(ndx, W)
                nyv = z3.BitVecVal(ndy, W)
                nx_e = nxv if nx_e is None else z3.If(dr_here == d, nxv, nx_e)
                ny_e = nyv if ny_e is None else z3.If(dr_here == d, nyv, ny_e)
            qs.append((tr[k][0] + ws[k] * nx_e, tr[k][1] + ws[k] * ny_e))
        r["qs"] = qs
        # contour (closed polygon, CCW on one side): forward spine + backward offsets
        r["cx"] = [p[0] for p in tr] + [q[0] for q in reversed(qs)]
        r["cy"] = [p[1] for p in tr] + [q[1] for q in reversed(qs)]

    # inter-route collisions: Stefan's core on spine segments, verbatim
    n_checks = 0
    for ia in range(n_routes):
        for ib in range(n_routes):
            if ia == ib:
                continue
            A, B = routes[ia]["trace"], routes[ib]["trace"]
            for sa in range(len(A) - 1):
                for sb in range(len(B) - 1):
                    s.add(check_collision(A[sa][0], A[sa][1], A[sa][2], A[sa][3],
                                          B[sb][0], B[sb][1], B[sb][2], B[sb][3]))
                    n_checks += 1
    return s, n_checks, routes


def export_and_solve(n_routes, n_seg=5, W=8):
    s, nchecks, routes = build_problem(n_routes, n_seg, W)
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
    path = f"/tmp/tracepoly_{n_routes}.smt2"
    with open(path, "w") as f:
        f.write("(set-logic QF_BV)(set-option :produce-models true)\n")
        for name, sort in sorted(decls):
            f.write(f"(declare-fun |{name}| () (_ BitVec {sort.size()}))\n")
        f.write("(assert " + formula.sexpr() + ")\n(check-sat)\n(get-model)\n")
    return path, nchecks, len(decls)


if __name__ == "__main__":
    import subprocess
    import sys
    import re
    n_seg = 5
    for n in [5, 10, 18]:
        t0 = time.perf_counter()
        path, nchecks, ndecls = export_and_solve(n, n_seg)
        build_t = time.perf_counter() - t0
        t0 = time.perf_counter()
        try:
            p = subprocess.run(["/home/stefan/tools/stp", path],
                               capture_output=True, text=True, timeout=1800)
            stp_t = time.perf_counter() - t0
            out1 = p.stdout.strip().split("\n")[0]
        except subprocess.TimeoutExpired:
            stp_t = 1800.0
            out1 = "TIMEOUT"
        print(f"n={n}: checks={nchecks} decls={ndecls} build={build_t:.1f}s "
              f"STP={stp_t:.1f}s -> {out1}", flush=True)
        # extract widths of first route if sat
        if out1 == "sat" and n == 5:
            ws = re.findall(r"\(define-fun \|?(w_0_\d+)\|? \(\) \(_ BitVec 8\) (#x[0-9a-f]+)", p.stdout)
            print("  widths route0:", {k: int(v[2:], 16) for k, v in ws}, flush=True)
