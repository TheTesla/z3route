"""Two-transistor astable LED blinker with component placement in the SAT model.

Components:
  Q1, Q2 : NPN transistors in SOT-23 (3 pads)
  R1-R4  : resistors 0805 (2 pads)
  C1, C2 : capacitors 0805 (2 pads)
  D1, D2 : LEDs 0805 (2 pads)
Fixed test pads: TP_VCC (4,10), TP_GND (4,70).

Placement constraints in the model:
  - component center variables cx_<comp>, cy_<comp> (8-bit signed),
  - placement region bounds (10..116 x 7..75),
  - pairwise courtyard non-overlap with 1 grid clearance.

Each component has a courtyard footprint and fixed pad offsets; trace endpoints
are equal to placement + pad offset expressions (so placement and routing are
coupled in one SAT/SMT problem).  Nets are modelled as stars of 2-pin branches;
SA9 collision separation is enforced only between branches of different nets.
Optional component-body keepout (`obstacles=True`) forbids traces crossing
non-owner component courtyards; it makes the instance much harder.

Pure-Python SMT2 writer (no z3).
"""
import os
import time

from smt2_writer import _bv, _ite, _seg_expr

FOOTPRINTS = {
    "0805": {"hw": 3, "hh": 2,
             "pins": {"1": (-2, 0), "2": (2, 0)}},
    "SOT23": {"hw": 4, "hh": 3,
              "pins": {"B": (-3, -2), "E": (-3, 2), "C": (3, 0)}},
}

COMPONENTS = [
    ("Q1", "SOT23"), ("Q2", "SOT23"),
    ("R1", "0805"), ("R2", "0805"), ("R3", "0805"), ("R4", "0805"),
    ("C1", "0805"), ("C2", "0805"), ("D1", "0805"), ("D2", "0805"),
]

FIXED_PADS = {"TP_VCC": (4, 10), "TP_GND": (4, 70)}

NETS = [
    ("VCC",   [("TP_VCC", None), ("R1", "1"), ("R2", "1"), ("D1", "1"), ("D2", "1")]),
    ("GND",   [("TP_GND", None), ("Q1", "E"), ("Q2", "E")]),
    ("NB1",   [("Q1", "B"), ("R1", "2"), ("C1", "1")]),
    ("NB2",   [("Q2", "B"), ("R2", "2"), ("C2", "1")]),
    ("NC1",   [("Q1", "C"), ("R3", "2"), ("C2", "2")]),
    ("NC2",   [("Q2", "C"), ("R4", "2"), ("C1", "2")]),
    ("LED1",  [("R3", "1"), ("D1", "2")]),
    ("LED2",  [("R4", "1"), ("D2", "2")]),
]

BOARD = {"xlim": (0, 120), "ylim": (0, 80)}
PLACE_REGION = {"xmin": 10, "xmax": 116, "ymin": 7, "ymax": 75}
GAP = 1


def branches():
    out = []
    for net, pads in NETS:
        hub = pads[0]
        for pad in pads[1:]:
            out.append({"net": net, "start": hub, "end": pad})
    return out


def pad_expr(comp, pin):
    if comp in FIXED_PADS:
        x, y = FIXED_PADS[comp]
        return _bv(x, 8), _bv(y, 8)
    kind = dict(COMPONENTS)[comp]
    dx, dy = FOOTPRINTS[kind]["pins"][pin]
    return (f"(bvadd cx_{comp} {_bv(dx, 8)})",
            f"(bvadd cy_{comp} {_bv(dy, 8)})")


def write_smt2(out_path, n_segments=2, obstacles=False):
    t0 = time.perf_counter()
    n_points = n_segments + 1
    brs = branches()
    lines = ["(set-logic QF_BV)", "(set-option :produce-models true)"]
    n_assert = 0

    def assert_(expr):
        nonlocal n_assert
        lines.append(f"(assert {expr})")
        n_assert += 1

    # component placement variables + region bounds
    for comp, kind in COMPONENTS:
        lines.append(f"(declare-fun cx_{comp} () (_ BitVec 8))")
        lines.append(f"(declare-fun cy_{comp} () (_ BitVec 8))")
    reg = PLACE_REGION
    for comp, kind in COMPONENTS:
        assert_(f"(bvsge cx_{comp} {_bv(reg['xmin'], 8)})")
        assert_(f"(bvsle cx_{comp} {_bv(reg['xmax'], 8)})")
        assert_(f"(bvsge cy_{comp} {_bv(reg['ymin'], 8)})")
        assert_(f"(bvsle cy_{comp} {_bv(reg['ymax'], 8)})")

    # pairwise courtyard non-overlap with clearance GAP
    for ai in range(len(COMPONENTS)):
        ni, ki = COMPONENTS[ai]
        hwi, hhi = FOOTPRINTS[ki]["hw"], FOOTPRINTS[ki]["hh"]
        for bi in range(ai + 1, len(COMPONENTS)):
            nj, kj = COMPONENTS[bi]
            hwj, hhj = FOOTPRINTS[kj]["hw"], FOOTPRINTS[kj]["hh"]
            disj = [
                f"(bvsle (bvadd cx_{ni} {_bv(hwi + GAP, 8)}) (bvsub cx_{nj} {_bv(hwj, 8)}))",
                f"(bvsle (bvadd cx_{nj} {_bv(hwj + GAP, 8)}) (bvsub cx_{ni} {_bv(hwi, 8)}))",
                f"(bvsle (bvadd cy_{ni} {_bv(hhi + GAP, 8)}) (bvsub cy_{nj} {_bv(hhj, 8)}))",
                f"(bvsle (bvadd cy_{nj} {_bv(hhj + GAP, 8)}) (bvsub cy_{ni} {_bv(hhi, 8)}))",
            ]
            assert_("(or " + " ".join(disj) + ")")

    # component obstacle projection intervals (9-bit signed)
    for comp, kind in COMPONENTS:
        hw, hh = FOOTPRINTS[kind]["hw"], FOOTPRINTS[kind]["hh"]
        lines.append(f"(define-fun x9_{comp} () (_ BitVec 9) ((_ sign_extend 1) cx_{comp}))")
        lines.append(f"(define-fun y9_{comp} () (_ BitVec 9) ((_ sign_extend 1) cy_{comp}))")
        lines.append(f"(define-fun osum_{comp} () (_ BitVec 9) (bvadd x9_{comp} y9_{comp}))")
        lines.append(f"(define-fun odiff_{comp} () (_ BitVec 9) (bvsub x9_{comp} y9_{comp}))")
        vals = [
            (f"(bvsub x9_{comp} {_bv(hw, 9)})", f"(bvadd x9_{comp} {_bv(hw, 9)})"),
            (f"(bvsub y9_{comp} {_bv(hh, 9)})", f"(bvadd y9_{comp} {_bv(hh, 9)})"),
            (f"(bvsub osum_{comp} {_bv(hw + hh, 9)})", f"(bvadd osum_{comp} {_bv(hw + hh, 9)})"),
            (f"(bvsub odiff_{comp} {_bv(hw + hh, 9)})", f"(bvadd odiff_{comp} {_bv(hw + hh, 9)})"),
        ]
        for k, (lo, hi) in enumerate(vals):
            lines.append(f"(define-fun o{comp}_{k}lo () (_ BitVec 9) {lo})")
            lines.append(f"(define-fun o{comp}_{k}hi () (_ BitVec 9) {hi})")

    # trace variables
    for bi in range(len(brs)):
        for j in range(n_points):
            for kind, w in (("x", 8), ("y", 8), ("dr", 3), ("l", 8)):
                lines.append(f"(declare-fun {kind}_t{bi:02d}_{j:02d} () (_ BitVec {w}))")

    zero8 = _bv(0, 8)
    one3 = _bv(1, 3)
    xmin, xmax = BOARD["xlim"]
    ymin, ymax = BOARD["ylim"]

    # point projections + segment intervals
    for bi in range(len(brs)):
        for j in range(n_points):
            x = f"x_t{bi:02d}_{j:02d}"
            y = f"y_t{bi:02d}_{j:02d}"
            x9 = f"px_{bi}_{j}"
            y9 = f"py_{bi}_{j}"
            lines.append(f"(define-fun {x9} () (_ BitVec 9) ((_ sign_extend 1) {x}))")
            lines.append(f"(define-fun {y9} () (_ BitVec 9) ((_ sign_extend 1) {y}))")
            lines.append(f"(define-fun pp_{bi}_{j} () (_ BitVec 9) (bvadd {x9} {y9}))")
            lines.append(f"(define-fun pm_{bi}_{j} () (_ BitVec 9) (bvsub {x9} {y9}))")
        for i in range(n_segments):
            for k, pnm in enumerate(("px", "py", "pp", "pm")):
                a = f"{pnm}_{bi}_{i}"
                b = f"{pnm}_{bi}_{i + 1}"
                lines.append(f"(define-fun s{bi}_{i}_{k}lo () (_ BitVec 9) {_ite(f'(bvsle {a} {b})', a, b)})")
                lines.append(f"(define-fun s{bi}_{i}_{k}hi () (_ BitVec 9) {_ite(f'(bvsle {a} {b})', b, a)})")

    # base trace constraints + endpoints tied to placement + board bounds
    for bi, br in enumerate(brs):
        for i in range(n_segments):
            x0 = f"x_t{bi:02d}_{i:02d}"
            y0 = f"y_t{bi:02d}_{i:02d}"
            x1 = f"x_t{bi:02d}_{i+1:02d}"
            y1 = f"y_t{bi:02d}_{i+1:02d}"
            dr = f"dr_t{bi:02d}_{i:02d}"
            dr1 = f"dr_t{bi:02d}_{i+1:02d}"
            l = f"l_t{bi:02d}_{i:02d}"
            lab = f"lab_{bi}_{i}"
            xp, xm, yp, ym = (f"xp_{bi}_{i}", f"xm_{bi}_{i}",
                              f"yp_{bi}_{i}", f"ym_{bi}_{i}")
            lines.append(f"(define-fun {lab} () (_ BitVec 8) {_ite(f'(bvslt {l} {zero8})', f'(bvneg {l})', l)})")
            lines.append(f"(define-fun {xp} () (_ BitVec 8) (bvadd {x0} {lab}))")
            lines.append(f"(define-fun {xm} () (_ BitVec 8) (bvsub {x0} {lab}))")
            lines.append(f"(define-fun {yp} () (_ BitVec 8) (bvadd {y0} {lab}))")
            lines.append(f"(define-fun {ym} () (_ BitVec 8) (bvsub {y0} {lab}))")
            assert_(_seg_expr(dr, x0, y0, x1, y1, xp, xm, yp, ym))
            inner = _ite(f"(= {l} {zero8})", dr, f"(bvadd {dr} {one3})")
            outer = _ite(f"(bvsge {l} {zero8})", inner, f"(bvsub {dr} {one3})")
            assert_(f"(= {dr1} {outer})")
        sx, sy = pad_expr(*br["start"])
        ex, ey = pad_expr(*br["end"])
        assert_(f"(= x_t{bi:02d}_00 {sx})")
        assert_(f"(= y_t{bi:02d}_00 {sy})")
        last = n_points - 1
        assert_(f"(= x_t{bi:02d}_{last:02d} {ex})")
        assert_(f"(= y_t{bi:02d}_{last:02d} {ey})")
        for j in range(n_points):
            x = f"x_t{bi:02d}_{j:02d}"
            y = f"y_t{bi:02d}_{j:02d}"
            assert_(f"(bvsge {x} {_bv(xmin, 8)})")
            assert_(f"(bvsle {x} {_bv(xmax, 8)})")
            assert_(f"(bvsge {y} {_bv(ymin, 8)})")
            assert_(f"(bvsle {y} {_bv(ymax, 8)})")

    # cross-net branch collisions (SA9)
    n_coll = 0
    for a in range(len(brs)):
        for b in range(a + 1, len(brs)):
            if brs[a]["net"] == brs[b]["net"]:
                continue
            for sa in range(n_segments):
                for sb in range(n_segments):
                    parts = []
                    for k in range(4):
                        amin, amax = f"s{a}_{sa}_{k}lo", f"s{a}_{sa}_{k}hi"
                        bmin, bmax = f"s{b}_{sb}_{k}lo", f"s{b}_{sb}_{k}hi"
                        parts.append(f"(bvslt {amax} {bmin})")
                        parts.append(f"(bvslt {bmax} {amin})")
                    assert_("(or " + " ".join(parts) + ")")
                    n_coll += 1

    # optional component courtyard obstacles
    n_obst = 0
    if obstacles:
        for bi, br in enumerate(brs):
            owners = {p[0] for p in (br["start"], br["end"])
                      if p[0] in dict(COMPONENTS)}
            for comp, kind in COMPONENTS:
                if comp in owners:
                    continue
                for i in range(n_segments):
                    parts = []
                    for k in range(4):
                        ans = f"s{bi}_{i}_{k}lo"
                        ane = f"s{bi}_{i}_{k}hi"
                        on = f"o{comp}_{k}lo"
                        ox = f"o{comp}_{k}hi"
                        parts.append(f"(bvslt {ane} {on})")
                        parts.append(f"(bvslt {ox} {ans})")
                    assert_("(or " + " ".join(parts) + ")")
                    n_obst += 1

    t_build = time.perf_counter() - t0
    text = "\n".join(lines) + "\n"
    t0 = time.perf_counter()
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as f:
        f.write(text)
    t_write = time.perf_counter() - t0

    return {
        "smt2": out_path,
        "size_mb": round(os.path.getsize(out_path) / 1e6, 2),
        "t_build_s": round(t_build, 3), "t_write_s": round(t_write, 3),
        "n_constraints": n_assert,
        "n_branches": len(brs), "n_segments": n_segments,
        "n_points": n_points,
        "n_collision_constraints": n_coll,
        "n_obstacle_constraints": n_obst,
        "obstacles": obstacles,
        "components": COMPONENTS, "nets": NETS,
        "branches": brs, "board": BOARD, "place_region": PLACE_REGION,
        "footprints": FOOTPRINTS, "fixed_pads": FIXED_PADS,
    }
