# SAT-based PCB routing — trace chain IS the polygon boundary
#
# Design (Stefan): the existing trace model (start, dr, l — same equations as
# routehvd.ipynb) forms the polygon CONTOUR itself, not a centerline.
#
# An open trace chain is not a polygon, so the contour is closed with a return
# path: forward along the spine points p0..pn, then back along offset points
# qn..q0. Each offset point q_k = p_k + off_k * N(dr_k), where N(dr) is the
# unit normal of direction dr and off_k is a FREE VARIABLE — this is exactly
# the "variable width along the course" feature: the width of the polygon at
# point k is off_k (and can differ at every vertex).
#
# Properties:
#   - spine equations, bends, endpoints, board limits: identical to the trace
#     model (reused verbatim)
#   - width: off_k free BitVec per vertex, bounded [min_w, max_w] => variable
#     width is a first-class part of the model
#   - closed contour: p0..pn, qn..q0 — by construction non-self-intersecting
#     as long as offsets stay on the normal side and below segment length
#     (enforced with off_k <= |l_k| bounds)
#   - pads: must lie inside the closed contour. The two pads ARE p0 and pn —
#     i.e. they are ON the boundary. To have them provably INSIDE, we extend
#     the contour: pad points are placed one step OUTSIDE the chain start/end
#     along the first/last direction, so the polygon wraps around the pad.
#     Concretely: spine starts at p_start (before pad A) and ends after pad B;
#     pads = p1 and p_{n-1} interior points of the contour. Then point-in-
#     polygon is a real constraint (not trivially true).
#   - collisions between routes: edge pairs of different contours must not
#     properly intersect (orientation tests, exact in 2W-bit arithmetic)
#
# Point-in-polygon for the (possibly concave) contour: even-odd ray casting
# over all contour edges (crossing-number algorithm). For convex layouts one
# could use the same-side shortcut, but the contour of a routed trace is
# generally concave, so we implement the general crossing test.

import time
import z3

DIRS = {0: (0, 1), 1: (1, 1), 2: (1, 0), 3: (1, -1),
        4: (0, -1), 5: (-1, -1), 6: (-1, 0), 7: (-1, 1)}
# normal: direction rotated +90deg (one of the two sides; the solver picks the
# geometry, we just need consistency between off and contour):
# rotating (dx,dy) by 90 deg CCW: (-dy, dx)
NORM = {d: (-dy, dx) for d, (dx, dy) in DIRS.items()}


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
    """even-odd ray casting: XOR of per-edge crossing booleans over a vertical
    ray going +y from (px,py). Exact in 2W-bit arithmetic for integer vertices.
    cx, cy: lists of contour vertices (closed implicitly by wraparound)."""
    n = len(cx)
    crossing = z3.BoolVal(False)
    for k in range(n):
        ax, ay = cx[k], cy[k]
        bx, by = cx[(k + 1) % n], cy[(k + 1) % n]
        straddle = (ay > py) != (by > py)
        # crossing x > px at y = py:
        #   (px-ax)*(by-ay) < (py-ay)*(bx-ax)   if by>ay
        #   (px-ax)*(by-ay) > (py-ay)*(bx-ax)   if by<ay
        lhs = (z3.SignExt(W, px) - z3.SignExt(W, ax)) * (z3.SignExt(W, by) - z3.SignExt(W, ay))
        rhs = (z3.SignExt(W, py) - z3.SignExt(W, ay)) * (z3.SignExt(W, bx) - z3.SignExt(W, ax))
        hit = z3.If(by > ay, lhs < rhs, lhs > rhs)
        crossing = z3.Xor(crossing, z3.And(straddle, hit))
    return crossing


def build_problem(n_routes=5, n_seg=6, W=8, board=64, min_w=1, max_w=4):
    """Contour: spine p0..pn-1 (n_seg points), pads are spine points 1 and
    n_seg-2 (strictly inside the contour). Return path q_{n-1}..q_0 with free
    offsets off_k (variable width)."""
    s = z3.Solver()
    routes = []
    for i in range(n_routes):
        pts = [{"x": z3.BitVec(f"p{i}_{k}_x", W), "y": z3.BitVec(f"p{i}_{k}_y", W)}
               for k in range(n_seg)]
        drs = [z3.BitVec(f"d{i}_{k}", 3) for k in range(n_seg - 1)]
        ls = [z3.BitVec(f"l{i}_{k}", W) for k in range(n_seg - 1)]
        offs = [z3.BitVec(f"o{i}_{k}", W) for k in range(n_seg)]
        routes.append({"pts": pts, "drs": drs, "ls": ls, "offs": offs})

    for i, r in enumerate(routes):
        pts, drs, ls, offs = r["pts"], r["drs"], r["ls"], r["offs"]

        # endpoints: pad A (point 1) and pad B (point n_seg-2) fixed like trace model
        s.add(pts[0]["x"] == 1 - 2)   # one spine step before pad A (pad A at x=1)
        s.add(pts[0]["y"] == 2 * (n_routes - i))
        s.add(pts[1]["x"] == 1)                      # pad A
        s.add(pts[1]["y"] == 2 * (n_routes - i))
        s.add(pts[-1]["x"] == 2 * (10 + i) + 2)      # one step after pad B
        s.add(pts[-1]["y"] == 2 * 20)
        s.add(pts[-2]["x"] == 2 * (10 + i))          # pad B
        s.add(pts[-2]["y"] == 2 * 20)

        # bend + segment equations (trace model semantics, adapted: segment from
        # p_k to p_{k+1} with direction dr_k and length |l_k|):
        for k in range(n_seg - 1):
            labs = z3.If(ls[k] < 0, -ls[k], ls[k])
            eqs = []
            for d in range(8):
                dx, dy = DIRS[d]
                eqs.append(z3.And(drs[k] == d,
                                  pts[k + 1]["x"] == pts[k]["x"] + labs * dx,
                                  pts[k + 1]["y"] == pts[k]["y"] + labs * dy))
            s.add(z3.Or(*eqs))
            if k < n_seg - 2:
                # bend: dr_{k+1} = dr_k + sign(l_k)  (45-degree bends)
                s.add(drs[k + 1] == z3.If(ls[k] >= 0,
                                          z3.If(ls[k] == 0, drs[k], drs[k] + 1),
                                          drs[k] - 1))
        # board limits
        for p in pts:
            s.add(p["x"] >= 0, p["x"] < board, p["y"] >= 0, p["y"] < board)

        # offsets: variable width, bounded; also off must be <= segment length
        # to avoid contour self-crossing at the vertex (conservative bound)
        for k in range(n_seg):
            s.add(offs[k] >= min_w, offs[k] <= max_w)
            if 0 < k < n_seg - 1:
                s.add(offs[k] <= z3.If(ls[k - 1] < 0, -ls[k - 1], ls[k - 1]))
                s.add(offs[k] <= z3.If(ls[k] < 0, -ls[k], ls[k]))

        # offset points q_k = p_k + off_k * N(dr_k)
        qs = []
        for k in range(n_seg):
            # direction of normal depends on dr at the vertex: use dr_{k-1} for
            # k>=1 (direction of incoming segment), dr_0 for k=0
            dr_here = drs[max(0, k - 1)]
            nx_e = None
            ny_e = None
            for d in range(8):
                nx, ny = NORM[d]
                nxv = z3.BitVecVal(nx & 0xFF, W)
                nyv = z3.BitVecVal(ny & 0xFF, W)
                nx_e = nxv if nx_e is None else z3.If(dr_here == d, nxv, nx_e)
                ny_e = nyv if ny_e is None else z3.If(dr_here == d, nyv, ny_e)
            qs.append((pts[k]["x"] + offs[k] * nx_e, pts[k]["y"] + offs[k] * ny_e))
        r["qs"] = qs

    # contour vertices: p0..pn-1 then q_{n-1}..q_0 (closed)
    for r in routes:
        r["cx"] = [p["x"] for p in r["pts"]] + [q[0] for q in r["qs"]]
        r["cy"] = [p["y"] for p in r["pts"]] + [q[1] for q in r["qs"]]

    # pads inside own contour (real point-in-polygon test, pads are interior points)
    for i, r in enumerate(routes):
        for pad_idx in (1, n_seg - 2):
            s.add(point_in_polygon_evenodd(r["pts"][pad_idx]["x"], r["pts"][pad_idx]["y"],
                                           r["cx"], r["cy"], W))

    # inter-route collisions: all edge pairs of different contours must not cross
    n_checks = 0
    for i in range(n_routes):
        for j in range(i + 1, n_routes):
            ci, cj = routes[i], routes[j]
            ni, nj = len(ci["cx"]), len(cj["cx"])
            for k in range(ni):
                a1x, a1y = ci["cx"][k], ci["cy"][k]
                a2x, a2y = ci["cx"][(k + 1) % ni], ci["cy"][(k + 1) % ni]
                for m in range(nj):
                    b1x, b1y = cj["cx"][m], cj["cy"][m]
                    b2x, b2y = cj["cx"][(m + 1) % nj], cj["cy"][(m + 1) % nj]
                    s.add(z3.Not(seg_intersect(a1x, a1y, a2x, a2y, b1x, b1y, b2x, b2y, W)))
                    n_checks += 1
    return s, n_checks, routes


def export_and_solve(n_routes, n_seg=6, W=8, board=64, min_w=1, max_w=4):
    s, nchecks, routes = build_problem(n_routes, n_seg, W, board, min_w, max_w)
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
    path = f"/tmp/contour_{n_routes}.smt2"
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
        path, nchecks, ndecls = export_and_solve(n)
        build_t = time.perf_counter() - t0
        t0 = time.perf_counter()
        p = subprocess.run(["/home/stefan/tools/stp", path], capture_output=True, text=True)
        stp_t = time.perf_counter() - t0
        sat = p.stdout.strip().startswith("sat")
        print(f"n={n}: edgchecks={nchecks} decls={ndecls} build={build_t:.2f}s STP={stp_t:.2f}s -> "
              f"{'SAT' if sat else p.stdout[:300]}", flush=True)
