"""Solve the blinker placement+routing SMT2 with Bitwuzla and verify it."""
import argparse
import json
import os
import sys
import threading
import time

import bitwuzla

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import blinker_model as bm
from run_custom_cnf import _orient, _on_seg, inter, signed


def _seg_rect_collision(p0, p1, rect):
    """Exact closed convex separation (segment vs axis-aligned rectangle)."""
    xmin, xmax, ymin, ymax = rect
    proj = [
        (min(p0[0], p1[0]), max(p0[0], p1[0])),
        (min(p0[1], p1[1]), max(p0[1], p1[1])),
        (min(p0[0] + p0[1], p1[0] + p1[1]),
         max(p0[0] + p0[1], p1[0] + p1[1])),
        (min(p0[0] - p0[1], p1[0] - p1[1]),
         max(p0[0] - p0[1], p1[0] - p1[1])),
    ]
    rp = [
        (xmin, xmax),
        (ymin, ymax),
        (xmin + ymin, xmax + ymax),
        (xmin - ymax, xmax - ymin),
    ]
    for (amin, amax), (bmin, bmax) in zip(proj, rp):
        if amax < bmin or bmax < amin:
            return False  # separated => no collision
    return True


def _rot_pair(dx, dy, rot):
    """Pad offset after `rot` quarter turns CCW: (dx,dy)->(-dy,dx)."""
    return [(dx, dy), (-dy, dx), (-dx, -dy), (dy, -dx)][rot & 3]


def _half_dims(kind, rot):
    hw, hh = bm.FOOTPRINTS[kind]["hw"], bm.FOOTPRINTS[kind]["hh"]
    return (hh, hw) if (rot & 1) else (hw, hh)


def verify(board_meta, comps, polys, drls, rots=None):
    problems = []
    comp_kind = dict(bm.COMPONENTS)
    if rots is None:
        rots = {comp: 0 for comp, _ in bm.COMPONENTS}
    for comp, _ in bm.COMPONENTS:
        if rots.get(comp, 0) not in (0, 1, 2, 3):
            problems.append(f"invalid rotation {comp}: {rots.get(comp)}")
    # placement checks: region, board, pairwise non-overlap
    for ai in range(len(bm.COMPONENTS)):
        ni, ki = bm.COMPONENTS[ai]
        xi, yi = comps[ni]
        hwi, hhi = _half_dims(ki, rots.get(ni, 0))
        reg = bm.PLACE_REGION
        if not (reg["xmin"] <= xi <= reg["xmax"] and reg["ymin"] <= yi <= reg["ymax"]):
            problems.append(f"placement {ni} outside region: {(xi, yi)}")
        xmin, xmax = bm.BOARD["xlim"]
        ymin, ymax = bm.BOARD["ylim"]
        if not (xmin <= xi - hwi and xi + hwi <= xmax and
                ymin <= yi - hhi and yi + hhi <= ymax):
            problems.append(f"courtyard {ni} outside board")
        for bi in range(ai + 1, len(bm.COMPONENTS)):
            nj, kj = bm.COMPONENTS[bi]
            xj, yj = comps[nj]
            hwj, hhj = _half_dims(kj, rots.get(nj, 0))
            sep = (xi + hwi + bm.GAP <= xj - hwj or
                   xj + hwj + bm.GAP <= xi - hwi or
                   yi + hhi + bm.GAP <= yj - hhj or
                   yj + hhj + bm.GAP <= yi - hhi)
            if not sep:
                problems.append(f"courtyard overlap {ni}-{nj}")

    brs = board_meta["branches"]
    # branch endpoint geometry + segment/bend checks
    for bi, br in enumerate(brs):
        pts = polys[bi]
        # expected pad coords from placement + rotation
        def pad_xy(pad):
            comp, pin = pad
            if comp in bm.FIXED_PADS:
                return bm.FIXED_PADS[comp]
            dx, dy = bm.FOOTPRINTS[comp_kind[comp]]["pins"][pin]
            dx, dy = _rot_pair(dx, dy, rots.get(comp, 0))
            cx, cy = comps[comp]
            return cx + dx, cy + dy
        if pts[0] != pad_xy(br["start"]):
            problems.append(f"branch{bi} start {pts[0]} != {pad_xy(br['start'])}")
        if pts[-1] != pad_xy(br["end"]):
            problems.append(f"branch{bi} end {pts[-1]} != {pad_xy(br['end'])}")
        xmin, xmax = bm.BOARD["xlim"]
        ymin, ymax = bm.BOARD["ylim"]
        for p in pts:
            if not (xmin <= p[0] <= xmax and ymin <= p[1] <= ymax):
                problems.append(f"branch{bi} point out of board {p}")
        drs, ls = drls[bi]
        for k in range(len(pts) - 1):
            labs = abs(ls[k])
            dx, dy = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1),
                      (-1, -1), (-1, 0), (-1, 1)][drs[k] & 7]
            if (pts[k][0] + dx * labs, pts[k][1] + dy * labs) != pts[k + 1]:
                problems.append(f"branch{bi} seg{k} geometry")
        for k in range(len(drs) - 1):
            l = ls[k]
            exp = (drs[k] + (1 if l > 0 else (-1 if l < 0 else 0))) & 7
            if drs[k + 1] != exp:
                problems.append(f"branch{bi} bend{k}")

    # cross-net collisions
    cross = 0
    for a in range(len(brs)):
        for b in range(a + 1, len(brs)):
            if brs[a]["net"] == brs[b]["net"]:
                continue
            A, B = polys[a], polys[b]
            for sa in range(len(A) - 1):
                for sb in range(len(B) - 1):
                    if inter(A[sa], A[sa + 1], B[sb], B[sb + 1]):
                        cross += 1
    if cross:
        problems.append(f"cross_net_collisions={cross}")

    # trace vs non-owner component courtyards (only if enabled in the model)
    obs = 0
    if board_meta.get("obstacles", True):
        for bi, br in enumerate(brs):
            owners = {p[0] for p in (br["start"], br["end"])
                      if p[0] in comp_kind}
            for comp, kind in bm.COMPONENTS:
                if comp in owners:
                    continue
                cx, cy = comps[comp]
                hw, hh = _half_dims(kind, rots.get(comp, 0))
                rect = (cx - hw, cx + hw, cy - hh, cy + hh)
                pts = polys[bi]
                for i in range(len(pts) - 1):
                    if _seg_rect_collision(pts[i], pts[i + 1], rect):
                        obs += 1
        if obs:
            problems.append(f"trace_component_obstacle_collisions={obs}")
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--segments", type=int, default=2)
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--obstacles", action="store_true")
    ap.add_argument("--no-rotation", action="store_true")
    ap.add_argument("--smt2-dir", default="/home/stefan/.hermes/cache/scratch")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    smt2_path = os.path.join(args.smt2_dir, "blinker_placement.smt2")
    rotate = not args.no_rotation
    meta = bm.write_smt2(smt2_path, n_segments=args.segments,
                         obstacles=args.obstacles, rotate=rotate)

    opts = bitwuzla.Options()
    opts.set(bitwuzla.Option.PRODUCE_MODELS, True)
    parser = bitwuzla.Parser(bitwuzla.TermManager(), opts)
    terminated = {"flag": False}
    parser.configure_terminator(lambda: terminated["flag"])
    parser.configure_auto_print_model(False)
    t0 = time.perf_counter()
    parser.parse(smt2_path, parse_only=True, parse_file=True)
    t_parse = time.perf_counter() - t0
    bw = parser.bitwuzla()
    timer = threading.Timer(float(args.timeout),
                            lambda: terminated.__setitem__("flag", True))
    timer.start()
    t0 = time.perf_counter()
    r = bw.check_sat()
    t_solve = time.perf_counter() - t0
    timer.cancel()
    status = {bitwuzla.Result.SAT: "sat", bitwuzla.Result.UNSAT: "unsat",
              bitwuzla.Result.UNKNOWN: "timeout/unknown"}[r]

    t_rec = None
    verify_ok = None
    problems = []
    comps = {}
    rots = {}
    polys_out = None
    if status == "sat":
        t0 = time.perf_counter()
        decls = {str(df.symbol()): df for df in parser.get_declared_funs()}
        vals = {}

        def value(name, w=8):
            if name not in decls:
                return 0
            return int(str(bw.get_value(decls[name]).value()), 2)

        for comp, kind in bm.COMPONENTS:
            comps[comp] = (signed(value(f"cx_{comp}"), 8),
                           signed(value(f"cy_{comp}"), 8))
            rots[comp] = value(f"rot_{comp}", 2) if rotate else 0
        brs = meta["branches"]
        polys, drls = [], []
        for bi in range(meta["n_branches"]):
            pts, drs, ls = [], [], []
            for j in range(meta["n_points"]):
                pts.append((signed(value(f"x_t{bi:02d}_{j:02d}"), 8),
                            signed(value(f"y_t{bi:02d}_{j:02d}"), 8)))
                drs.append(value(f"dr_t{bi:02d}_{j:02d}", 3))
                ls.append(signed(value(f"l_t{bi:02d}_{j:02d}"), 8))
            polys.append(pts)
            drls.append((drs, ls))
        problems = verify(meta, comps, polys, drls, rots)
        verify_ok = (len(problems) == 0)
        polys_out = {"components": comps, "rotations": rots,
                     "polys": polys, "drls": drls}
        t_rec = time.perf_counter() - t0

    res = {
        "mode": "blinker_bitwuzla",
        "result": status, "verify_ok": verify_ok, "verify_problems": problems[:8],
        "size_mb": meta["size_mb"], "t_build_s": meta["t_build_s"],
        "t_write_s": meta["t_write_s"], "t_parse_s": round(t_parse, 3),
        "t_solve_s": round(t_solve, 3),
        "t_recover_s": None if t_rec is None else round(t_rec, 3),
        "t_total_s": round(meta["t_build_s"] + meta["t_write_s"] + t_parse +
                           t_solve + (t_rec or 0.0), 3),
        "n_constraints": meta["n_constraints"],
        "n_collision_constraints": meta["n_collision_constraints"],
        "n_obstacle_constraints": meta["n_obstacle_constraints"],
        "n_branches": meta["n_branches"],
        "n_segments": meta["n_segments"],
        "rotate": meta.get("rotate", True),
        "rotations": rots,
        "components": comps,
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=2)
    if polys_out is not None:
        with open(args.out.replace(".json", "_polys.json"), "w") as f:
            json.dump(polys_out, f, indent=1)
    print(json.dumps(res), flush=True)


if __name__ == "__main__":
    main()
