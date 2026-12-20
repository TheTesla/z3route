"""Trace model with branches: star nets sharing a variable junction point.

Each net has fixed pad points and one or more branches; every branch is a
45-degree trace (n_seg segments) from a shared junction variable to one pad.
Branches of the same net may touch (they are the same electrical net); branches
of different nets must be SA9-disjoint on all segment pairs, exactly like the
centerline model.

Pure-Python SMT-LIB2 writer (no z3); solve with run_branch.py.
"""
import os
import time

from smt2_writer import _bv, _ite, _seg_expr

BOARD = {"xlim": (0, 80), "ylim": (0, 80)}
N_SEG = 2
NETS = [
    ("N1", [(10, 20), (10, 60), (40, 40)]),
    ("N2", [(70, 15), (70, 65)]),
]

LARGE_BOARD = {"xlim": (0, 120), "ylim": (0, 100)}
LARGE_NETS = [
    ("N1", [(15, 20), (15, 80), (55, 50)]),
    ("N2", [(105, 15), (105, 85), (75, 50)]),
    ("N3", [(35, 10), (35, 90), (45, 50)]),
]
LAYOUTS = {"demo": (NETS, BOARD), "large": (LARGE_NETS, LARGE_BOARD)}

# same 3-pad star geometry as polygon instance "branch" (instances.py)
BRANCH3_BOARD = {"xlim": (-3, 40), "ylim": (-3, 40)}
BRANCH3_NETS = [("BR", [(6, 6), (30, 6), (18, 28)])]
LAYOUTS["branch3"] = (BRANCH3_NETS, BRANCH3_BOARD)


def branches(nets=None):
    out = []
    for net, pads in (nets or NETS):
        for pi, pad in enumerate(pads):
            out.append({"net": net, "pad_index": pi, "pad": pad})
    return out


def write_smt2(out_path, n_seg=N_SEG, nets=None, board=None, lazy=False,
               same_net_disjoint=False):
    t0 = time.perf_counter()
    nets = nets or NETS
    board = board or BOARD
    n_points = n_seg + 1
    brs = branches(nets)
    lines = ["(set-logic QF_BV)", "(set-option :produce-models true)"]
    n_assert = 0
    n_coll = 0

    def assert_(expr):
        nonlocal n_assert
        lines.append(f"(assert {expr})")
        n_assert += 1

    # trace variables per branch: points j=0..n_seg (n_seg segments)
    for bi in range(len(brs)):
        for j in range(n_points):
            for kind, w in (("x", 8), ("y", 8), ("dr", 3), ("l", 8)):
                lines.append(f"(declare-fun {kind}_b{bi:02d}_{j:02d} () (_ BitVec {w}))")

    zero8 = _bv(0, 8)
    one3 = _bv(1, 3)

    # point projections + segment intervals (SA9, 9-bit signed)
    for bi in range(len(brs)):
        for j in range(n_points):
            x = f"x_b{bi:02d}_{j:02d}"
            y = f"y_b{bi:02d}_{j:02d}"
            x9 = f"px_{bi}_{j}"
            y9 = f"py_{bi}_{j}"
            lines.append(f"(define-fun {x9} () (_ BitVec 9) ((_ sign_extend 1) {x}))")
            lines.append(f"(define-fun {y9} () (_ BitVec 9) ((_ sign_extend 1) {y}))")
            lines.append(f"(define-fun pp_{bi}_{j} () (_ BitVec 9) (bvadd {x9} {y9}))")
            lines.append(f"(define-fun pm_{bi}_{j} () (_ BitVec 9) (bvsub {x9} {y9}))")
        for i in range(n_seg):
            for k, pnm in enumerate(("px", "py", "pp", "pm")):
                a = f"{pnm}_{bi}_{i}"
                b = f"{pnm}_{bi}_{i + 1}"
                lo_name = f"s{bi}_{i}_{k}lo"
                hi_name = f"s{bi}_{i}_{k}hi"
                lo_expr = _ite(f'(bvsle {a} {b})', a, b)
                hi_expr = _ite(f'(bvsle {a} {b})', b, a)
                if lazy:
                    lines.append(f"(declare-fun {lo_name} () (_ BitVec 9))")
                    lines.append(f"(declare-fun {hi_name} () (_ BitVec 9))")
                    assert_(f"(= {lo_name} {lo_expr})")
                    assert_(f"(= {hi_name} {hi_expr})")
                else:
                    lines.append(f"(define-fun {lo_name} () (_ BitVec 9) {lo_expr})")
                    lines.append(f"(define-fun {hi_name} () (_ BitVec 9) {hi_expr})")

    # segment/bend constraints and endpoints
    for bi, br in enumerate(brs):
        for i in range(n_seg):
            x0 = f"x_b{bi:02d}_{i:02d}"
            y0 = f"y_b{bi:02d}_{i:02d}"
            x1 = f"x_b{bi:02d}_{i + 1:02d}"
            y1 = f"y_b{bi:02d}_{i + 1:02d}"
            dr = f"dr_b{bi:02d}_{i:02d}"
            dr1 = f"dr_b{bi:02d}_{i + 1:02d}"
            l = f"l_b{bi:02d}_{i:02d}"
            lab = f"lab_{bi}_{i}"
            xp, xm, yp, ym = (f"xp_{bi}_{i}", f"xm_{bi}_{i}",
                              f"yp_{bi}_{i}", f"ym_{bi}_{i}")
            lines.append(f"(define-fun {lab} () (_ BitVec 8) "
                         f"{_ite(f'(bvslt {l} {zero8})', f'(bvneg {l})', l)})")
            lines.append(f"(define-fun {xp} () (_ BitVec 8) (bvadd {x0} {lab}))")
            lines.append(f"(define-fun {xm} () (_ BitVec 8) (bvsub {x0} {lab}))")
            lines.append(f"(define-fun {yp} () (_ BitVec 8) (bvadd {y0} {lab}))")
            lines.append(f"(define-fun {ym} () (_ BitVec 8) (bvsub {y0} {lab}))")
            assert_(_seg_expr(dr, x0, y0, x1, y1, xp, xm, yp, ym))
            if i < n_seg - 1:
                inner = _ite(f"(= {l} {zero8})", dr, f"(bvadd {dr} {one3})")
                outer = _ite(f"(bvsge {l} {zero8})", inner, f"(bvsub {dr} {one3})")
                assert_(f"(= {dr1} {outer})")
        pad_x, pad_y = br["pad"]
        assert_(f"(= x_b{bi:02d}_{n_seg:02d} {_bv(pad_x, 8)})")
        assert_(f"(= y_b{bi:02d}_{n_seg:02d} {_bv(pad_y, 8)})")

    # shared junction: branch 0's point 0 is the net's junction variable
    for net, pads in nets:
        idxs = [bi for bi, br in enumerate(brs) if br["net"] == net]
        j = idxs[0]
        for b in idxs[1:]:
            for kind in ("x", "y"):
                assert_(f"(= {kind}_b{b:02d}_00 {kind}_b{j:02d}_00)")

    xmin, xmax = board["xlim"]
    ymin, ymax = board["ylim"]
    for bi in range(len(brs)):
        for j in range(n_points):
            x = f"x_b{bi:02d}_{j:02d}"
            y = f"y_b{bi:02d}_{j:02d}"
            assert_(f"(bvsge {x} {_bv(xmin, 8)})")
            assert_(f"(bvsle {x} {_bv(xmax, 8)})")
            assert_(f"(bvsge {y} {_bv(ymin, 8)})")
            assert_(f"(bvsle {y} {_bv(ymax, 8)})")

    # cross-net collisions: every segment pair of branches of different nets
    if not lazy:
        for a in range(len(brs)):
            for b in range(a + 1, len(brs)):
                if brs[a]["net"] == brs[b]["net"]:
                    continue
                for sa in range(n_seg):
                    for sb in range(n_seg):
                        parts = []
                        for k in range(4):
                            amin, amax = f"s{a}_{sa}_{k}lo", f"s{a}_{sa}_{k}hi"
                            bmin, bmax = f"s{b}_{sb}_{k}lo", f"s{b}_{sb}_{k}hi"
                            parts.append(f"(bvslt {amax} {bmin})")
                            parts.append(f"(bvslt {bmax} {amin})")
                        assert_("(or " + " ".join(parts) + ")")
                        n_coll += 1

    # optional strict same-net rule: branches of a net may only meet at the
    # shared junction between their first segments (and must not overlap there)
    n_same = 0
    if same_net_disjoint:
        z8 = "#b00000000"
        for a in range(len(brs)):
            for b in range(a + 1, len(brs)):
                if brs[a]["net"] != brs[b]["net"]:
                    continue
                for sa in range(n_seg):
                    for sb in range(n_seg):
                        if sa == 0 and sb == 0:
                            dra = f"dr_b{a:02d}_00"
                            drb = f"dr_b{b:02d}_00"
                            la = f"lab_{a}_0"
                            lb = f"lab_{b}_0"
                            forbidden = (f"(and (= {dra} {drb}) "
                                         f"(distinct {la} {z8}) "
                                         f"(distinct {lb} {z8}))")
                            assert_(f"(not {forbidden})")
                        else:
                            parts = []
                            for k in range(4):
                                amin, amax = f"s{a}_{sa}_{k}lo", f"s{a}_{sa}_{k}hi"
                                bmin, bmax = f"s{b}_{sb}_{k}lo", f"s{b}_{sb}_{k}hi"
                                parts.append(f"(bvslt {amax} {bmin})")
                                parts.append(f"(bvslt {bmax} {amin})")
                            assert_("(or " + " ".join(parts) + ")")
                        n_same += 1

    t_build = time.perf_counter() - t0
    text = "\n".join(lines) + "\n"
    t0 = time.perf_counter()
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, "w") as f:
        f.write(text)
    t_write = time.perf_counter() - t0
    return {
        "smt2": out_path,
        "size_mb": round(os.path.getsize(out_path) / 1e6, 2),
        "t_build_s": round(t_build, 3), "t_write_s": round(t_write, 3),
        "n_constraints": n_assert, "n_collision_constraints": n_coll,
        "lazy": lazy,
        "same_net_disjoint": same_net_disjoint,
        "n_same_net_constraints": n_same,
        "n_seg": n_seg, "n_points": n_points,
        "n_branches": len(brs), "n_nets": len(nets),
        "board": board, "nets": nets, "branches": brs,
    }
