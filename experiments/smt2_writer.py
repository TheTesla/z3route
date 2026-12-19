"""Pure-Python SMT-LIB2 writer for the general SA9 Centerline model (no z3).

Produces the exact same constraint set as centerline_lib.build_problem(...,
collision_mode='sa9', use_channels=False), with explicit define-fun sharing
for point projections and per-segment SA9 intervals.
"""
import os
import time

NAMES = ["VCC", "SCL", "SDA", "MFP", "GND", "RST", "ENA", "ENB", "ENC",
         "END", "ENE", "ENF", "ENG", "ENH", "ENI", "ENJ", "ENK", "ENL"]


def _bv(val, w):
    return f"(_ bv{val & ((1 << w) - 1)} {w})"


def _ite(c, a, b):
    return f"(ite {c} {a} {b})"


def _sel8(dr, vals):
    bit = lambda k: f"((_ extract {k} {k}) {dr})"
    l1 = [_ite(f"(= {bit(2)} #b1)", vals[i + 4], vals[i]) for i in range(4)]
    l2 = [_ite(f"(= {bit(1)} #b1)", l1[i + 2], l1[i]) for i in range(2)]
    return _ite(f"(= {bit(0)} #b1)", l2[1], l2[0])


def _seg_expr(dr, x0, y0, x1, y1, xp, xm, yp, ym):
    # same 8-way If-cascade as the reference model (better for Bitwuzla than
    # a bit-extract mux tree)
    cases = [
        (x0, yp), (xp, yp), (xp, y0), (xp, ym),
        (x0, ym), (xm, ym), (xm, y0), (xm, yp),
    ]
    res = "false"
    for k in range(7, -1, -1):
        cx, cy = cases[k]
        res = _ite(f"(= {dr} #b{k:03b})",
                   f"(and (= {x1} {cx}) (= {y1} {cy}))", res)
    return res


def write_smt2(board, out_path, collision="sa9"):
    if collision != "sa9":
        raise ValueError("this writer supports SA9 only")
    t0 = time.perf_counter()
    names = list(getattr(board, "names", NAMES[:board.T]))
    lines = [
        "(set-logic QF_BV)",
        "(set-option :produce-models true)",
    ]
    # declarations (all trace variables; unused ones are harmless)
    for nm in names:
        for j in range(board.n):
            for kind, w in (("x", 8), ("y", 8), ("dr", 3), ("l", 8)):
                lines.append(f"(declare-fun {kind}_{nm}_{j:02d} () (_ BitVec {w}))")

    zero8 = _bv(0, 8)
    one3 = _bv(1, 3)

    # point projections for SA9 (x, y, x+y, x-y in signed 9-bit)
    if collision == "sa9":
        for ti, nm in enumerate(names):
            for j in range(board.n):
                x = f"x_{nm}_{j:02d}"
                y = f"y_{nm}_{j:02d}"
                x9 = f"px_{ti}_{j}"
                y9 = f"py_{ti}_{j}"
                lines.append(f"(define-fun {x9} () (_ BitVec 9) ((_ sign_extend 1) {x}))")
                lines.append(f"(define-fun {y9} () (_ BitVec 9) ((_ sign_extend 1) {y}))")
                lines.append(f"(define-fun pp_{ti}_{j} () (_ BitVec 9) (bvadd {x9} {y9}))")
                lines.append(f"(define-fun pm_{ti}_{j} () (_ BitVec 9) (bvsub {x9} {y9}))")
        # segment interval bounds per axis
        for ti in range(board.T):
            for i in range(board.n - 1):
                for k, pnm in enumerate(("px", "py", "pp", "pm")):
                    a = f"{pnm}_{ti}_{i}"
                    b = f"{pnm}_{ti}_{i + 1}"
                    lo = f"s{ti}_{i}_{k}lo"
                    hi = f"s{ti}_{i}_{k}hi"
                    lines.append(f"(define-fun {lo} () (_ BitVec 9) {_ite(f'(bvsle {a} {b})', a, b)})")
                    lines.append(f"(define-fun {hi} () (_ BitVec 9) {_ite(f'(bvsle {a} {b})', b, a)})")

    n_assert = 0

    def assert_(expr):
        nonlocal n_assert
        lines.append(f"(assert {expr})")
        n_assert += 1

    # segment + bend constraints with shared helper definitions
    for ti, nm in enumerate(names):
        for i in range(board.n - 1):
            x0 = f"x_{nm}_{i:02d}"
            y0 = f"y_{nm}_{i:02d}"
            x1 = f"x_{nm}_{i + 1:02d}"
            y1 = f"y_{nm}_{i + 1:02d}"
            dr = f"dr_{nm}_{i:02d}"
            dr1 = f"dr_{nm}_{i + 1:02d}"
            l = f"l_{nm}_{i:02d}"
            lab = f"lab_{ti}_{i}"
            xp = f"xp_{ti}_{i}"
            xm = f"xm_{ti}_{i}"
            yp = f"yp_{ti}_{i}"
            ym = f"ym_{ti}_{i}"
            lines.append(f"(define-fun {lab} () (_ BitVec 8) {_ite(f'(bvslt {l} {zero8})', f'(bvneg {l})', l)})")
            lines.append(f"(define-fun {xp} () (_ BitVec 8) (bvadd {x0} {lab}))")
            lines.append(f"(define-fun {xm} () (_ BitVec 8) (bvsub {x0} {lab}))")
            lines.append(f"(define-fun {yp} () (_ BitVec 8) (bvadd {y0} {lab}))")
            lines.append(f"(define-fun {ym} () (_ BitVec 8) (bvsub {y0} {lab}))")
            xs = [x0, xp, xp, xp, x0, xm, xm, xm]
            ys = [yp, yp, y0, ym, ym, ym, y0, yp]
            assert_(_seg_expr(dr, x0, y0, x1, y1, xp, xm, yp, ym))
            inner = _ite(f"(= {l} {zero8})", dr, f"(bvadd {dr} {one3})")
            outer = _ite(f"(bvsge {l} {zero8})", inner, f"(bvsub {dr} {one3})")
            assert_(f"(= {dr1} {outer})")

    xmin, xmax = board.xlim
    ymin, ymax = board.ylim
    for ti, nm in enumerate(names):
        sx, sy = board.starts[ti]
        ex, ey = board.ends[ti]
        assert_(f"(= x_{nm}_00 {_bv(sx, 8)})")
        assert_(f"(= y_{nm}_00 {_bv(sy, 8)})")
        last = board.n - 1
        assert_(f"(= x_{nm}_{last:02d} {_bv(ex, 8)})")
        assert_(f"(= y_{nm}_{last:02d} {_bv(ey, 8)})")
        for j in range(board.n):
            assert_(f"(bvsge x_{nm}_{j:02d} {_bv(xmin, 8)})")
            assert_(f"(bvsle x_{nm}_{j:02d} {_bv(xmax, 8)})")
            assert_(f"(bvsge y_{nm}_{j:02d} {_bv(ymin, 8)})")
            assert_(f"(bvsle y_{nm}_{j:02d} {_bv(ymax, 8)})")

    n_pairs = 0
    if collision == "sa9":
        for a in range(board.T):
            for b in range(a + 1, board.T):
                for sa in range(board.n - 1):
                    for sb in range(board.n - 1):
                        parts = []
                        for k in range(4):
                            amin = f"s{a}_{sa}_{k}lo"
                            amax = f"s{a}_{sa}_{k}hi"
                            bmin = f"s{b}_{sb}_{k}lo"
                            bmax = f"s{b}_{sb}_{k}hi"
                            parts.append(f"(bvslt {amax} {bmin})")
                            parts.append(f"(bvslt {bmax} {amin})")
                        assert_("(or " + " ".join(parts) + ")")
                        n_pairs += 1
    t_build = time.perf_counter() - t0
    text = "\n".join(lines) + "\n"

    t0 = time.perf_counter()
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as f:
        f.write(text)
    t_write = time.perf_counter() - t0
    return {
        "board": board.name, "family": board.family, "T": board.T,
        "n": board.n, "collision": collision,
        "smt2": out_path, "size_mb": round(os.path.getsize(out_path) / 1e6, 2),
        "t_build_s": round(t_build, 3), "t_write_s": round(t_write, 3),
        "n_constraints": n_assert, "n_collision_pairs": n_pairs,
    }
