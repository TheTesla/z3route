"""Lazy CEGAR over the general SA9 Centerline model with Bitwuzla.

Start from the base formula (segment/bend/endpoint/board constraints, no
cross-net collision assertions), solve, check exact segment intersections with
the independent integer-geometry predicate, add the exact SA9 collision-free
constraint for every violated (optionally near-overlapping) pair via Bitwuzla's
incremental API, repeat.  Only a model that passes the exact verifier is SAT.

No z3 in the pipeline; exact and the same feasible set as the full SA9 model
(every added constraint is implied by the full model).
"""
import argparse
import json
import os
import re
import sys
import threading
import time

import bitwuzla

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_custom_cnf import make_board, verify, signed, inter
from smt2_writer import write_smt2, NAMES

AXES = [(1, 0), (0, 1), (1, 1), (1, -1)]


def make_base_smt2(board, path, lazy_intervals=False):
    """Write base SMT2 (no collisions) with SA9 interval bounds declared.

    With lazy_intervals, interval equalities are not asserted in the base file;
    a dict {(ti, i): [definition strings]} is returned and the caller asserts
    them on demand when a segment first enters a collision constraint.
    """
    tmp = path + ".full"
    write_smt2(board, tmp)
    lines = open(tmp).read().splitlines()
    # drop collision assertions
    lines = [ln for ln in lines if not ln.startswith("(assert (or ")]
    # materialize SA9 interval define-funs as declared terms + equalities
    pat = re.compile(r"^\(define-fun (s\d+_\d+_\d+(?:lo|hi)) \(\) (\(_ BitVec \d+\)) (.*)\)$")
    decls, eqs, keep = [], [], []
    interval_defs = {}
    for ln in lines:
        m = pat.match(ln)
        if m:
            name, sort, body = m.groups()
            decls.append(f"(declare-fun {name} () {sort})")
            if lazy_intervals:
                sm = re.match(r"s(\d+)_(\d+)_(\d+)(?:lo|hi)$", name)
                key = (int(sm.group(1)), int(sm.group(2)))
                interval_defs.setdefault(key, []).append(f"(= {name} {body})")
            else:
                eqs.append(f"(assert (= {name} {body}))")
        else:
            keep.append(ln)
    out, d_ins, e_ins = [], False, False
    for ln in keep:
        if not d_ins and (ln.startswith("(define-fun ") or ln.startswith("(assert ")):
            out.extend(decls)
            d_ins = True
        if not e_ins and ln.startswith("(assert "):
            out.extend(eqs)
            e_ins = True
        out.append(ln)
    if not d_ins:
        out.extend(decls)
    if not e_ins:
        out.extend(eqs)
    with open(path, "w") as f:
        f.write("\n".join(out) + "\n")
    try:
        os.unlink(tmp)
    except OSError:
        pass
    return interval_defs


def canonical_asserts(board):
    """Symmetry breaking; keeps at least one representative of every routing.

    * Interior null segments can be moved to the end (dr is unchanged by
      l == 0), so l_i == 0 implies l_{i+1} == 0.
    * The turn sign of the last non-null segment is irrelevant: fix it >= 0.
    * l of the final point belongs to no segment: fix it to 0.
    """
    zero = "(_ bv0 8)"
    out = []
    for nm in getattr(board, "names", NAMES[:board.T]):
        l = [f"l_{nm}_{j:02d}" for j in range(board.n)]
        out.append(f"(assert (= {l[-1]} {zero}))")
        for i in range(board.n - 1):
            out.append(f"(assert (=> (= {l[i + 1]} {zero}) (bvsge {l[i]} {zero})))")
            if i < board.n - 2:
                out.append(f"(assert (=> (= {l[i]} {zero}) (= {l[i + 1]} {zero})))")
    return out


def max_grid(board):
    """Largest power of two k such that all pads agree modulo k (per axis)."""
    k = 1
    while k < 64 and all(len({p[a] % (2 * k) for p in board.starts + board.ends}) == 1
                         for a in (0, 1)):
        k *= 2
    return k


def grid_asserts(board, k):
    """Restrict all points to the pad-aligned sub-grid of pitch k (power of 2).

    SAT stays exact; UNSAT only refers to the sub-grid.
    """
    b = k.bit_length() - 1
    if b == 0:
        return []
    out = []
    for nm in getattr(board, "names", NAMES[:board.T]):
        for j in range(board.n):
            for kind, off in (("x", board.starts[0][0] % k),
                              ("y", board.starts[0][1] % k), ("l", 0)):
                out.append(f"(assert (= ((_ extract {b - 1} 0) {kind}_{nm}_{j:02d}) (_ bv{off} {b})))")
    return out


def pad_asserts(board):
    """Keep every segment off the pads of all other nets (constant obstacles).

    Implied by the full model: a pad is an end point of its own net's first or
    last segment, so touching it is a cross-net collision.
    """
    bv = lambda v: f"(_ bv{v & 511} 9)"
    out = []
    for i in range(board.T):
        for j in range(board.T):
            if i == j:
                continue
            for x, y in (board.starts[j], board.ends[j]):
                for s in range(board.n - 1):
                    parts = [f"(bvslt s{i}_{s}_{k}hi {bv(v)}) (bvslt {bv(v)} s{i}_{s}_{k}lo)"
                             for k, v in enumerate((x, y, x + y, x - y))]
                    out.append(f"(assert (or {' '.join(parts)}))")
    return out


def decode_model(bw, decls, board):
    names = list(getattr(board, "names", NAMES[:board.T]))
    vals = {}
    for name in names:
        for s in range(board.n):
            for kind in ("x", "y", "dr", "l"):
                var = f"{kind}_{name}_{s:02d}"
                vals[var] = int(str(bw.get_value(decls[var]).value()), 2)
    polys, drls = [], []
    for name in names:
        pts, drs, ls = [], [], []
        for s in range(board.n):
            pts.append((signed(vals[f"x_{name}_{s:02d}"], 8),
                        signed(vals[f"y_{name}_{s:02d}"], 8)))
            drs.append(vals[f"dr_{name}_{s:02d}"])
            ls.append(signed(vals[f"l_{name}_{s:02d}"], 8))
        polys.append(pts)
        drls.append((drs, ls))
    return polys, drls


def seg_intervals(seg):
    (x0, y0), (x1, y1) = seg
    out = []
    for ax, ay in AXES:
        v0 = x0 * ax + y0 * ay
        v1 = x1 * ax + y1 * ay
        out.append((min(v0, v1), max(v0, v1)))
    return out


def pair_axis_gap(A, B):
    """Minimum separation gap over the four SA9 axes; 0 means overlapping."""
    ia, ib = seg_intervals(A), seg_intervals(B)
    gaps = []
    for (a0, a1), (b0, b1) in zip(ia, ib):
        if a1 < b0:
            gaps.append(b0 - a1)
        elif b1 < a0:
            gaps.append(a0 - b1)
        else:
            gaps.append(0)
    return min(gaps)


def add_collision_constraint(bw, decls, pair):
    """Assert the exact SA9 collision-free condition for one segment pair."""
    i, sa, j, sb = pair
    Kind = bitwuzla.Kind
    tm = bw.term_mgr()
    parts = []
    for k in range(4):
        a_lo = decls[f"s{i}_{sa}_{k}lo"]
        a_hi = decls[f"s{i}_{sa}_{k}hi"]
        b_lo = decls[f"s{j}_{sb}_{k}lo"]
        b_hi = decls[f"s{j}_{sb}_{k}hi"]
        parts.append(tm.mk_term(Kind.BV_SLT, [a_hi, b_lo]))
        parts.append(tm.mk_term(Kind.BV_SLT, [b_hi, a_lo]))
    bw.assert_formula(tm.mk_term(Kind.OR, parts))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="bus")
    ap.add_argument("--T", type=int, default=6)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--near-margin", type=int, default=0,
                    help="optionally add non-colliding pairs with min axis gap <= margin")
    ap.add_argument("--batch-mode", choices=["pair", "netpair"], default="pair",
                    help="add violated segment pairs or all segment pairs of violated net pairs")
    ap.add_argument("--order-mode", choices=["sorted", "reverse", "shuffle"], default="sorted",
                    help="ordering of newly asserted constraints (changes solver trajectory only)")
    ap.add_argument("--max-new", type=int, default=0,
                    help="cap newly asserted pairs per round (0 = all)")
    ap.add_argument("--adaptive-batch", action="store_true",
                    help="T<=5 netpair batching; T>=4 near-margin 1; T=6 cap 192; T>=7 cap 128; tangle order shuffle")
    ap.add_argument("--lazy-intervals", action="store_true",
                    help="assert SA9 interval definitions only when a segment is first used")
    ap.add_argument("--pad-constraints", action="store_true",
                    help="assert foreign pads as fixed obstacles up front (implied)")
    ap.add_argument("--canonical", action="store_true",
                    help="symmetry breaking for null segments (equisatisfiable)")
    ap.add_argument("--grid", type=int, default=1,
                    help="restrict to pad-aligned sub-grid of pitch 2^k; 0 = coarsest; "
                         "sound for SAT only, UNSAT is reported as grid_unsat")
    ap.add_argument("--opt", action="append", default=[], metavar="KEY=VALUE",
                    help="Bitwuzla option override, repeatable")
    ap.add_argument("--smt2-dir", default="/home/stefan/.hermes/cache/scratch/bw_lazy")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    wall0 = time.perf_counter()
    board = make_board(args.family, args.T, args.n)
    if args.adaptive_batch and board.family in ("shuffle", "tangle", "crossing"):
        if board.T <= 6:
            args.batch_mode = "netpair"
        if board.T >= 4:
            if args.near_margin == 0 and args.max_new == 0:
                args.near_margin = 1
            if board.T >= 6 and args.near_margin == 1 and args.max_new == 0:
                args.max_new = 192 if board.T == 6 else 128
        if board.family == "tangle" and board.T >= 4:
            args.order_mode = "shuffle"
    os.makedirs(args.smt2_dir, exist_ok=True)
    smt2_path = os.path.join(args.smt2_dir, f"{board.name}_lazy_{os.getpid()}.smt2")
    t0 = time.perf_counter()
    interval_defs = make_base_smt2(board, smt2_path, lazy_intervals=args.lazy_intervals)
    if args.pad_constraints and args.lazy_intervals:
        raise SystemExit("--pad-constraints needs eager intervals")
    grid = args.grid or max_grid(board)
    if grid < 1 or grid & (grid - 1) or grid > max_grid(board):
        raise SystemExit(f"--grid {grid} invalid; coarsest pad grid is {max_grid(board)}")
    with open(smt2_path, "a") as f:
        for ln in (canonical_asserts(board) if args.canonical else []) + grid_asserts(board, grid) + (
                pad_asserts(board) if args.pad_constraints else []):
            f.write(ln + "\n")
    t_build = time.perf_counter() - t0

    opts = bitwuzla.Options()
    opts.set(bitwuzla.Option.PRODUCE_MODELS, True)
    applied_opts = {}
    for item in args.opt:
        key, sep, raw = item.partition("=")
        if not sep:
            raise ValueError(f"expected KEY=VALUE for --opt, got {item!r}")
        oname = key.strip().upper()
        if not hasattr(bitwuzla.Option, oname):
            raise ValueError(f"unknown Bitwuzla option: {oname}")
        low = raw.strip().lower()
        if low in ("true", "false"):
            val = low == "true"
        else:
            try:
                val = int(raw)
            except ValueError:
                val = raw
        opts.set(getattr(bitwuzla.Option, oname), val)
        applied_opts[oname] = val
    parser = bitwuzla.Parser(bitwuzla.TermManager(), opts)
    terminated = {"flag": False}
    parser.configure_terminator(lambda: terminated["flag"])
    parser.configure_auto_print_model(False)
    t0 = time.perf_counter()
    parser.parse(smt2_path, parse_only=True, parse_file=True)
    t_parse = time.perf_counter() - t0
    bw = parser.bitwuzla()
    decls = {str(df.symbol()): df for df in parser.get_declared_funs()}

    deadline = time.perf_counter() + args.timeout
    timer = threading.Timer(args.timeout, lambda: terminated.__setitem__("flag", True))
    timer.start()
    t0 = time.perf_counter()
    r = bw.check_sat()
    solve_s = time.perf_counter() - t0
    status = {bitwuzla.Result.SAT: "sat", bitwuzla.Result.UNSAT: "unsat",
              bitwuzla.Result.UNKNOWN: "unknown"}[r]

    iters = []
    added = set()
    polys, drls = None, None
    activated_intervals = set()
    verify_ok = None
    problems = []
    t_solve_total = 0.0
    it = 0
    names = list(getattr(board, "names", NAMES[:board.T]))
    while status == "sat":
        it += 1
        t_solve_total += solve_s
        t0 = time.perf_counter()
        polys, drls = decode_model(bw, decls, board)
        t_decode = time.perf_counter() - t0
        violated = []
        near = []
        for i in range(board.T):
            A = polys[i]
            for j in range(i + 1, board.T):
                B = polys[j]
                for sa in range(board.n - 1):
                    a_seg = (A[sa], A[sa + 1])
                    for sb in range(board.n - 1):
                        b_seg = (B[sb], B[sb + 1])
                        if inter(a_seg[0], a_seg[1], b_seg[0], b_seg[1]):
                            violated.append((i, sa, j, sb))
                        elif args.near_margin > 0 and pair_axis_gap(a_seg, b_seg) <= args.near_margin:
                            near.append((i, sa, j, sb))
        cand = violated + near
        if args.batch_mode == "netpair" and violated:
            net_pairs = sorted({(i, j) for (i, sa, j, sb) in violated})
            for (i, j) in net_pairs:
                for sa in range(board.n - 1):
                    for sb in range(board.n - 1):
                        p = (i, sa, j, sb)
                        if p not in added:
                            cand.append(p)
        new_set = set(p for p in cand if p not in added)
        if args.order_mode == "sorted":
            new = sorted(new_set)
        elif args.order_mode == "reverse":
            new = sorted(new_set, reverse=True)
        else:
            import hashlib
            def _key(p):
                return hashlib.sha256(repr(p).encode()).hexdigest()
            new = sorted(new_set, key=_key)
        if args.max_new > 0 and len(new) > args.max_new:
            new = new[:args.max_new]
        iters.append({
            "iter": it,
            "solve_s": round(solve_s, 3),
            "decode_s": round(t_decode, 3),
            "violated": len(violated),
            "added_total": len(added),
        })
        if not new:
            if violated:
                raise RuntimeError("internal error: violated pair not added")
            problems = verify(board, polys, drls)
            verify_ok = (len(problems) == 0)
            break
        if time.perf_counter() > deadline:
            status = "timeout"
            break
        t0 = time.perf_counter()
        for p in new:
            if args.lazy_intervals:
                for segkey in ((p[0], p[1]), (p[2], p[3])):
                    if segkey not in activated_intervals:
                        for eq in interval_defs.get(segkey, []):
                            bw.assert_formula(parser.parse_term(eq))
                        activated_intervals.add(segkey)
            add_collision_constraint(bw, decls, p)
            added.add(p)
        t_assert = time.perf_counter() - t0
        t0 = time.perf_counter()
        r = bw.check_sat()
        solve_s = time.perf_counter() - t0
        status = {bitwuzla.Result.SAT: "sat", bitwuzla.Result.UNSAT: "unsat",
                  bitwuzla.Result.UNKNOWN: "unknown"}[r]
    timer.cancel()
    if status == "unsat" and grid > 1:
        status = "grid_unsat"   # says nothing about the full grid
    total_pairs = board.T * (board.T - 1) // 2 * (board.n - 1) ** 2
    res = {
        "board": board.name, "family": board.family, "T": board.T, "n": board.n,
        "mode": "bitwuzla_sa9_lazy_bw",
        "smt2_size_mb": round(os.path.getsize(smt2_path) / 1e6, 2),
        "t_build_s": round(t_build, 3), "t_parse_s": round(t_parse, 3),
        "t_solve_s": round(t_solve_total, 3),
        "t_total_s": round(time.perf_counter() - wall0, 3),
        "near_margin": args.near_margin,
        "adaptive_batch": args.adaptive_batch,
        "batch_mode": args.batch_mode,
        "order_mode": args.order_mode,
        "max_new": args.max_new,
        "lazy_intervals": args.lazy_intervals,
        "pad_constraints": args.pad_constraints,
        "canonical": args.canonical, "grid": grid,
        "options": applied_opts,
        "iterations": iters,
        "n_rounds": len(iters),
        "n_added": len(added),
        "n_collision_pairs_total": total_pairs,
        "result": status, "verify_ok": verify_ok,
        "verify_problems": problems[:5],
        "polys": ([[list(p) for p in poly] for poly in polys]
                  if status == "sat" and verify_ok else None),
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res), flush=True)


if __name__ == "__main__":
    main()
