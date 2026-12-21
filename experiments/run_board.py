"""Run one centerline board/mode and write a raw JSON result.

Usage:
  python experiments/run_board.py --family bus --T 6 --n 16 --mode channel \
      --out results/runs/bus6_n16_channel.json
"""
import argparse
import json
import os
import sys
import time

import z3

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import centerline_lib as cl


def make_board(family, T, n):
    if family == "fanout":
        return cl.board_fanout(f"fanout{T}_n{n}", T=T, n=n)
    if family == "bus":
        return cl.board_bus(f"bus{T}_n{n}", T=T, n=n)
    if family == "diagbus":
        return cl.board_diagbus(f"diagbus{T}_n{n}", T=T, n=n)
    if family == "shuffle":
        from run_custom_cnf import make_board as _mb
        return _mb(family, T, n)
    raise SystemExit("unknown family " + family)


NAMES = ["VCC", "SCL", "SDA", "MFP", "GND", "RST", "ENA", "ENB", "ENC",
         "END", "ENE", "ENF", "ENG", "ENH", "ENI", "ENJ", "ENK", "ENL"]


def run_sequential(board, args):
    """Greedy sequential routing: each trace avoids all previously fixed traces
    via SA9 variable-vs-constant constraints. Heuristic (order-dependent)."""
    order = list(range(board.T))
    if args.order == "outer_to_inner":
        order = list(reversed(order))
    t_start = time.perf_counter()
    fixed_polylines = []
    fixed_drl = []
    polylines_out = [None] * board.T
    drl_out = [None] * board.T
    trace_times = []
    result = "sat"
    for ti in order:
        tr = cl.declare_trace(NAMES[ti], board.n)
        cons = cl.single_trace_base_constraints(board, ti, tr)
        if args.envelope:
            sx, sy = board.starts[ti]
            ex, ey = board.ends[ti]
            xlo, xhi = min(sx, ex), max(sx, ex)
            ylo, yhi = min(sy, ey), max(sy, ey)
            for pt in tr:
                cons.extend([pt[0] >= xlo, pt[0] <= xhi,
                             pt[1] >= ylo, pt[1] <= yhi])
        # collisions against all already-fixed traces (SA9 with constant side)
        for fpl in fixed_polylines:
            for si in range(len(tr) - 1):
                p0 = (tr[si][0], tr[si][1])
                p1 = (tr[si + 1][0], tr[si + 1][1])
                for fj in range(len(fpl) - 1):
                    cons.append(cl.sa9_free_var_vs_fixed(p0, p1, fpl[fj], fpl[fj + 1]))
        if args.noaig:
            t = z3.Then("simplify", "propagate-values", "solve-eqs",
                        "bit-blast", "sat")
        else:
            t = z3.Then("simplify", "propagate-values", "solve-eqs",
                        "bit-blast", "aig", "sat")
        s = t.solver()
        s.set("timeout", args.timeout * 1000)
        s.add(*cons)
        t0 = time.perf_counter()
        res = s.check()
        dt = time.perf_counter() - t0
        trace_times.append(dt)
        if res != z3.sat:
            result = str(res)
            break
        m = s.model()
        pts = []
        drs = []
        ls = []
        for seg in tr:
            pts.append((cl._signed8(m.eval(seg[0], model_completion=True).as_long()),
                        cl._signed8(m.eval(seg[1], model_completion=True).as_long())))
            drs.append(m.eval(seg[2], model_completion=True).as_long() & 7)
            ls.append(cl._signed8(m.eval(seg[3], model_completion=True).as_long()))
        # verify this trace geometry + no collisions with fixed traces
        tmp_board = board
        probs = []
        # check geometry/endpoints/bounds via a temporary single-trace verify
        saved_polys = polylines_out
        polylines_out[ti] = pts
        drl_out[ti] = (drs, ls)
        # obstacle geometry for later traces: compress consecutive duplicates
        # (zero-length segments are redundant as closed-segment obstacles)
        comp = [pts[0]]
        for p in pts[1:]:
            if p != comp[-1]:
                comp.append(p)
        fixed_polylines.append(comp)
        fixed_drl.append((drs, ls))
    t_total = time.perf_counter() - t_start
    out = {
        "board": board.name, "family": args.family, "T": args.T, "n": args.n,
        "mode": "seq", "solver": "z3", "order": args.order,
        "envelope": args.envelope, "noaig": args.noaig,
        "t_build_s": 0.0, "t_add_s": 0.0, "t_solve_s": round(t_total, 3),
        "trace_times_s": [round(x, 3) for x in trace_times],
        "result": result,
        "channels": None,
        "n_collision_pairs": sum(i * (board.n - 1) ** 2 for i in range(board.T)),
    }
    if result == "sat":
        polys = [p for p in polylines_out]
        drls = [d for d in drl_out]
        problems = cl.verify_points(board, polys, drls, check_channels=False)
        out["verify_ok"] = (len(problems) == 0)
        out["verify_problems"] = problems[:5]
    else:
        out["verify_ok"] = None
    out["constraints"] = None
    if os.path.dirname(args.out):
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(out, f, indent=2)
    print(json.dumps(out), flush=True)


def run_channel_split(board, args):
    """Channel mode solved per trace (independent subproblems)."""
    t_start = time.perf_counter()
    polylines_out = [None] * board.T
    drl_out = [None] * board.T
    trace_times = []
    result = "sat"
    for ti in range(board.T):
        tr = cl.declare_trace(NAMES[ti], board.n)
        cons = cl.single_trace_base_constraints(board, ti, tr)
        t = z3.Then("simplify", "propagate-values", "solve-eqs",
                    "bit-blast", "aig", "sat")
        s = t.solver()
        s.set("timeout", args.timeout * 1000)
        s.add(*cons)
        t0 = time.perf_counter()
        res = s.check()
        dt = time.perf_counter() - t0
        trace_times.append(dt)
        if res != z3.sat:
            result = str(res)
            break
        m = s.model()
        pts = []
        drs = []
        ls = []
        for seg in tr:
            pts.append((cl._signed8(m.eval(seg[0], model_completion=True).as_long()),
                        cl._signed8(m.eval(seg[1], model_completion=True).as_long())))
            drs.append(m.eval(seg[2], model_completion=True).as_long() & 7)
            ls.append(cl._signed8(m.eval(seg[3], model_completion=True).as_long()))
        polylines_out[ti] = pts
        drl_out[ti] = (drs, ls)
    t_total = time.perf_counter() - t_start
    out = {
        "board": board.name, "family": args.family, "T": args.T, "n": args.n,
        "mode": "channel_split", "solver": "z3",
        "t_build_s": 0.0, "t_add_s": 0.0, "t_solve_s": round(t_total, 3),
        "trace_times_s": [round(x, 3) for x in trace_times],
        "result": result, "channels": board.channel_bounds,
        "n_collision_pairs": 0,
    }
    if result == "sat":
        problems = cl.verify_points(board, polylines_out, drl_out,
                                    check_channels=True)
        out["verify_ok"] = (len(problems) == 0)
        out["verify_problems"] = problems[:5]
    else:
        out["verify_ok"] = None
    if os.path.dirname(args.out):
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(out, f, indent=2)
    print(json.dumps(out), flush=True)


def run(args):
    board = make_board(args.family, args.T, args.n)
    if args.mode == "seq":
        return run_sequential(board, args)
    if args.mode == "channel_split":
        return run_channel_split(board, args)
    use_channels = args.mode == "channel"
    collision_mode = "sa9" if args.mode == "sa9" else "orig"
    t0 = time.perf_counter()
    traces, cons = cl.build_problem(board, collision_mode=collision_mode,
                                    use_channels=use_channels)
    t_build = time.perf_counter() - t0

    z3.set_param("verbose", 0)
    t0 = time.perf_counter()
    if args.mode == "channel_perseg":
        pass
    if args.solver == "z3":
        t = z3.Then("simplify", "propagate-values", "solve-eqs",
                    "bit-blast", "aig", "sat")
        s = t.solver()
        s.set("timeout", args.timeout * 1000)
        s.add(*cons)
        t_add = time.perf_counter() - t0
        t0 = time.perf_counter()
        res = s.check()
        t_solve = time.perf_counter() - t0
    else:
        raise SystemExit("unknown solver " + args.solver)

    out = {
        "board": board.name, "family": args.family, "T": args.T, "n": args.n,
        "mode": args.mode, "solver": args.solver,
        "t_build_s": round(t_build, 3), "t_add_s": round(t_add, 3),
        "t_solve_s": round(t_solve, 3),
        "result": str(res),
        "channels": board.channel_bounds if use_channels else None,
    }
    if res == z3.sat:
        m = s.model()
        polylines, drl = cl.extract_model(m, board, traces)
        problems = cl.verify_points(board, polylines, drl,
                                    check_channels=use_channels)
        out["verify_ok"] = (len(problems) == 0)
        out["verify_problems"] = problems[:5]
        out["n_collision_cons"] = 0 if use_channels else (
            sum(1 for x in []))  # placeholder; recomputed below
    else:
        out["verify_ok"] = None
    # constraint counts (rough)
    out["constraints"] = len(cons)
    out["n_collision_pairs"] = 0 if use_channels else (
        board.T * (board.T - 1) // 2 * (board.n - 1) ** 2)
    if os.path.dirname(args.out):
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(out, f, indent=2)
    print(json.dumps(out), flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="bus")
    ap.add_argument("--T", type=int, default=6)
    ap.add_argument("--n", type=int, default=16)
    ap.add_argument("--mode", default="sa9",
                    choices=["orig", "sa9", "channel", "channel_split", "seq"])
    ap.add_argument("--order", default="inner_to_outer",
                    choices=["inner_to_outer", "outer_to_inner"])
    ap.add_argument("--envelope", action="store_true")
    ap.add_argument("--noaig", action="store_true")
    ap.add_argument("--solver", default="z3")
    ap.add_argument("--timeout", type=int, default=1200)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    run(args)
