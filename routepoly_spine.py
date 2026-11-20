# SAT-based PCB routing — polygon model derived from the existing trace spine
#
# Design (per Stefan's instruction): keep the existing trace modeling
# (start point, direction dr in 0..7, length l per segment — same as
# routehvd.ipynb) as the CENTERLINE of each route. The polygon boundary is
# DERIVED constructively: each spine segment becomes a quad (rectangle or
# parallelogram) = segment widened by half-width w on both sides. Because
# directions are restricted to the 8 compass values, the lateral offset vectors
# are constants per dr — no extra free variables, no CCW constraints, no
# self-intersection constraints (consecutive quads share edges by construction).
#
# Constraints:
#   - same spine constraints as the trace model (bend_45, segment equations,
#     endpoints, board limits)
#   - pad containment: pad centers inside the first/last quad (same-side test)
#   - inter-route collisions: edge pairs of quads belonging to different routes
#     must not properly intersect (4 orientation tests in 2W-bit exact arithmetic)
#
# Point-in-polygon reference algorithm: Ray-Casting / even-odd rule (or winding
# number); for convex quads it reduces to the same-side test used here.
#
# Benchmarks: see bottom of file / README block in routepoly_v2.py history.

import time
import z3

# lateral offset vectors per direction dr (unit step of the spine):
# dr: 0=(0,+1) 1=(+1,+1) 2=(+1,0) 3=(+1,-1) 4=(0,-1) 5=(-1,-1) 6=(-1,0) 7=(-1,+1)
# normal (left of direction) is direction rotated +45deg: dr+2
NORM = {0: (1, 0), 1: (0, 1), 2: (-1, 0), 3: (-1, -1),
        4: (-1, 0), 5: (0, -1), 6: (1, 0), 7: (1, 1)}
# NOTE: for diagonal dr (odd), the lateral normal of a 45-deg segment is the
# perpendicular diagonal (dr+2 mod 8); for axial dr, normal is axial. Using
# NORM[dr] as (nx, ny) unit offsets; multiplied by half-width w gives the
# corner offsets.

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


def point_in_convex_quad(px, py, qx, qy, W):
    """same-side test: all four edges have p strictly on the left (CCW quad)"""
    conds = []
    for k in range(4):
        c = cross(qx[k], qy[k], qx[(k + 1) % 4], qy[(k + 1) % 4], px, py, W)
        conds.append(c > 0)
    return z3.And(*conds)


def bend_45(l, dr0, dr1, W):
    return dr1 == z3.If(l >= 0, z3.If(l == 0, dr0, dr0 + 1), dr0 - 1)


def build_spine_poly_problem(n_routes=5, n_seg=5, W=8, board=64, half_w=2):
    """Routes: spine from pad A to pad B like routehvd.ipynb endpoints:
    start [1, 2*(n_routes-i)], end [2*(10+i), 40].
    Each spine segment i (point p_i to p_{i+1}, direction dr_i) widens to a quad
    with corners p_i +/- hw*N(dr_i) and p_{i+1} +/- hw*N(dr_i).

    l is signed (8-bit) as in the trace model; dr is 3-bit.
    Quad corners are EXPRESSIONS (not free vars): (x + hw*nx, y + hw*ny) etc.
    half_w is a fixed constant here (constant-width routes); variable width
    would make hw per-segment free vars (easy extension).
    """
    s = z3.Solver()

    spines = []   # per route: list of point dicts x,y + dr list
    for i in range(n_routes):
        pts = []
        for sidx in range(n_seg):
            pts.append({
                "x": z3.BitVec(f"x_{i}_{sidx:02d}", W),
                "y": z3.BitVec(f"y_{i}_{sidx:02d}", W),
            })
        drs = [z3.BitVec(f"dr_{i}_{sidx:02d}", 3) for sidx in range(n_seg - 1)]
        ls = [z3.BitVec(f"l_{i}_{sidx:02d}", W) for sidx in range(n_seg - 1)]
        spines.append({"pts": pts, "drs": drs, "ls": ls})

    # --- spine constraints (identical to trace model) ---
    for i, sp in enumerate(spines):
        pts, drs, ls = sp["pts"], sp["drs"], sp["ls"]
        # endpoints
        s.add(pts[0]["x"] == 1)
        s.add(pts[0]["y"] == 2 * (n_routes - i))
        s.add(pts[-1]["x"] == 2 * (10 + i))
        s.add(pts[-1]["y"] == 2 * 20)
        # bends + segments
        for k in range(n_seg - 1):
            s.add(bend_45(ls[k], drs[k], drs[k + 1], W) if k < n_seg - 2 else z3.BoolVal(True))
        # segment equations: p_{k+1} = p_k + dir(dr_k)*|l_k|, |l| encoded by dr bend sign...
        # (same as routehvd segment(): direction from dr_k, length |l_k|)
        for k in range(n_seg - 1):
            labs = z3.If(ls[k] < 0, -ls[k], ls[k])
            eqs = []
            for d in range(8):
                dx, dy = DIRS[d]
                ex = pts[k]["x"] + labs * dx
                ey = pts[k]["y"] + labs * dy
                eqs.append(z3.And(drs[k] == d, pts[k + 1]["x"] == ex, pts[k + 1]["y"] == ey))
            s.add(z3.Or(*eqs))
            # bend to next
            if k < n_seg - 2:
                s.add(bend_45(ls[k], drs[k], drs[k + 1], W))
        # board limits
        for p in pts:
            s.add(p["x"] >= 0, p["x"] < board, p["y"] >= 0, p["y"] < board)

    # --- construct quads from spine ---
    def quad_corners(p0x, p0y, p1x, p1y, dr_term, W, hw=half_w):
        # dr_term is a BitVec expression; the normal must be selected per
        # possible value of dr via an If-chain over the 8 directions (constants)
        nx_e = None
        ny_e = None
        for d in range(8):
            nx, ny = NORM[d]
            nxv = z3.BitVecVal(nx & 0xFF, W)   # -1 as 2's complement in W bits
            nyv = z3.BitVecVal(ny & 0xFF, W)
            nx_e = nxv if nx_e is None else z3.If(dr_term == d, nxv, nx_e)
            ny_e = nyv if ny_e is None else z3.If(dr_term == d, nyv, ny_e)
        hwx = z3.BitVecVal(hw, W) if hw >= 0 else None
        # corner offsets: +/- hw*(nx,ny)
        c = []
        for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1)):
            ox = sx * hw * nxv
            oy = sy * hw * nyv
            c.append((p0x + ox, p0y + oy, p1x + ox, p1y + oy))
        # corners in order: p0+n, p1+n, p1-n, p0-n (CCW or CW depending on n sign)
        q = [
            (p0x + hw * nxv, p0y + hw * nyv),
            (p1x + hw * nxv, p1y + hw * nyv),
            (p1x - hw * nxv, p1y - hw * nyv),
            (p0x - hw * nxv, p0y - hw * nyv),
        ]
        return q

    quads = []  # per route: list of quads, each = list of 4 (x,y) term pairs
    for i, sp in enumerate(spines):
        pts, drs = sp["pts"], sp["drs"]
        qs = []
        for k in range(n_seg - 1):
            q = quad_corners(pts[k]["x"], pts[k]["y"], pts[k + 1]["x"], pts[k + 1]["y"], drs[k], W)
            qs.append(q)
        quads.append(qs)

    # --- pad containment: pads are the first/last spine points; require them
    # inside the first/last quad (they are ON the spine, so this holds by
    # construction unless hw==0; assert it anyway for correctness checking) ---
    for i, sp in enumerate(spines):
        pts = sp["pts"]
        q0 = quads[i][0]
        ql = quads[i][-1]
        qx0 = [c[0] for c in q0]; qy0 = [c[1] for c in q0]
        qxl = [c[0] for c in ql]; qyl = [c[1] for c in ql]
        s.add(point_in_convex_quad(pts[0]["x"], pts[0]["y"], qx0, qy0, W))
        s.add(point_in_convex_quad(pts[-1]["x"], pts[-1]["y"], qxl, qyl, W))

    # --- inter-route collision: any edge pair of different routes must not cross ---
    n_checks = 0
    for i in range(n_routes):
        for j in range(i + 1, n_routes):
            for qi in quads[i]:
                for qj in quads[j]:
                    for k in range(4):
                        a1x, a1y = qi[k]
                        a2x, a2y = qi[(k + 1) % 4]
                        for m in range(4):
                            b1x, b1y = qj[m]
                            b2x, b2y = qj[(m + 1) % 4]
                            s.add(z3.Not(seg_intersect(a1x, a1y, a2x, a2y, b1x, b1y, b2x, b2y, W)))
                            n_checks += 1
    return s, n_checks


def export_and_solve(n_routes, n_seg=5, W=8, board=64, half_w=2, solver="stp"):
    s, nchecks = build_spine_poly_problem(n_routes, n_seg, W, board, half_w)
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
    path = f"/tmp/spinepoly_{n_routes}_{solver}.smt2"
    with open(path, "w") as f:
        f.write("(set-logic QF_BV)(set-option :produce-models true)\n")
        for name, sort in sorted(decls):
            f.write(f"(declare-fun |{name}| () (_ BitVec {sort.size()}))\n")
        f.write("(assert " + formula.sexpr() + ")\n(check-sat)\n")
    return path, nchecks, len(decls), formula, s


if __name__ == "__main__":
    import sys
    import subprocess
    for n in [5, 10, 18]:
        t0 = time.perf_counter()
        path, nchecks, ndecls, formula, s = export_and_solve(n)
        build_t = time.perf_counter() - t0
        t0 = time.perf_counter()
        p = subprocess.run(["/home/stefan/tools/stp", path], capture_output=True, text=True)
        stp_t = time.perf_counter() - t0
        sat = p.stdout.strip().startswith("sat")
        print(f"n={n}: edgchecks={nchecks} decls={ndecls} build={build_t:.2f}s STP={stp_t:.2f}s -> "
              f"{'SAT' if sat else p.stdout[:300]}", flush=True)
