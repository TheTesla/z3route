"""Net-wise SAT search for the general SA9 centerline model (SAT side only).

Each step routes ONE net with Bitwuzla against the already placed nets and the
pads of all other nets, using the fewest segments possible.  If a net is
blocked, placed nets are ripped up and queued again.  Workers differ only in
their random seed; the first result that passes verify() on the n-point board
wins.  No channels, order or topology hints are supplied by the user.

A hit is a full solution of the general model (null-segment padding, see
run_deepening.py).  The search is incomplete: no hit means "unknown", never
UNSAT; use run_bitwuzla_lazy.py for UNSAT proofs.
"""
import argparse
import json
import multiprocessing as mp
import os
import queue
import random
import sys
import time

import bitwuzla
from bitwuzla import Kind

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_custom_cnf import make_board, verify, signed, DIRS
from run_bitwuzla_lazy import seg_intervals
from run_deepening import pad, recover_drl


def route_one(board, net, obstacles, m, seed=0):
    """Route `net` with m points around constant segments; points or None."""
    tm = bitwuzla.TermManager()
    opts = bitwuzla.Options()
    opts.set(bitwuzla.Option.PRODUCE_MODELS, True)
    opts.set(bitwuzla.Option.SEED, seed)
    bw = bitwuzla.Bitwuzla(tm, opts)
    s8, s9, s3 = tm.mk_bv_sort(8), tm.mk_bv_sort(9), tm.mk_bv_sort(3)
    T = tm.mk_term
    c8 = lambda v: tm.mk_bv_value(s8, v & 255)
    c9 = lambda v: tm.mk_bv_value(s9, v & 511)
    c3 = lambda v: tm.mk_bv_value(s3, v & 7)
    start, end = board.starts[net], board.ends[net]
    X, Y = [c8(start[0])], [c8(start[1])]
    for j in range(1, m - 1):
        X.append(tm.mk_const(s8, f"x{j}"))
        Y.append(tm.mk_const(s8, f"y{j}"))
        for v, (lo, hi) in ((X[j], board.xlim), (Y[j], board.ylim)):
            bw.assert_formula(T(Kind.BV_SGE, [v, c8(lo)]))
            bw.assert_formula(T(Kind.BV_SLE, [v, c8(hi)]))
    X.append(c8(end[0]))
    Y.append(c8(end[1]))
    size = max(board.xlim[1] - board.xlim[0], board.ylim[1] - board.ylim[0])
    dr = tm.mk_const(s3, "dr0")
    proj = []
    for x, y in zip(X, Y):
        x9, y9 = (T(Kind.BV_SIGN_EXTEND, [v], [1]) for v in (x, y))
        proj.append((x9, y9, T(Kind.BV_ADD, [x9, y9]), T(Kind.BV_SUB, [x9, y9])))
    for j in range(m - 1):
        # fewer segments were tried before, so all lengths are >= 1 here
        ln = tm.mk_const(s8, f"l{j}")
        bw.assert_formula(T(Kind.BV_SGE, [ln, c8(1)]))
        bw.assert_formula(T(Kind.BV_SLE, [ln, c8(size)]))
        xp, xm = T(Kind.BV_ADD, [X[j], ln]), T(Kind.BV_SUB, [X[j], ln])
        yp, ym = T(Kind.BV_ADD, [Y[j], ln]), T(Kind.BV_SUB, [Y[j], ln])
        for k, (dx, dy) in enumerate(DIRS):
            bw.assert_formula(T(Kind.IMPLIES, [T(Kind.EQUAL, [dr, c3(k)]), T(Kind.AND, [
                T(Kind.EQUAL, [X[j + 1], (xm, X[j], xp)[dx + 1]]),
                T(Kind.EQUAL, [Y[j + 1], (ym, Y[j], yp)[dy + 1]])])]))
        for iv in obstacles:
            parts = []
            for k, (lo, hi) in enumerate(iv):
                a, b = proj[j][k], proj[j + 1][k]
                # separated on axis k: both end points on the same side
                parts.append(T(Kind.AND, [T(Kind.BV_SLT, [a, c9(lo)]), T(Kind.BV_SLT, [b, c9(lo)])]))
                parts.append(T(Kind.AND, [T(Kind.BV_SGT, [a, c9(hi)]), T(Kind.BV_SGT, [b, c9(hi)])]))
            bw.assert_formula(T(Kind.OR, parts))
        if j < m - 2:
            left = tm.mk_const(tm.mk_bool_sort(), f"t{j}")
            dr = T(Kind.ITE, [left, T(Kind.BV_ADD, [dr, c3(1)]), T(Kind.BV_SUB, [dr, c3(1)])])
    if bw.check_sat() != bitwuzla.Result.SAT:
        return None
    val = lambda t: signed(int(str(bw.get_value(t).value()), 2), 8)
    return [(val(x), val(y)) for x, y in zip(X, Y)]


def search(family, T, n, seed, deadline, out):
    rng = random.Random(seed)
    board = make_board(family, T, n)
    calls = restarts = 0
    while time.time() < deadline:
        todo = list(range(T))
        rng.shuffle(todo)
        placed = {}
        for _ in range(8 * T):
            if not todo:
                polys = [pad(placed[i], n) for i in range(T)]
                drls = [recover_drl(p) for p in polys]
                if None not in drls and not verify(board, polys, drls):
                    out.put({"polys": polys, "seed": seed, "calls": calls,
                             "restarts": restarts})
                    return
                raise RuntimeError("net-wise result failed verify()")
            net = todo.pop(0)
            fixed = [seg_intervals((p, p)) for j in range(T) if j != net
                     for p in (board.starts[j], board.ends[j])]
            rip, pts = [], None
            while pts is None and time.time() < deadline:
                obs = fixed + [seg_intervals(s) for j, q in placed.items()
                               if j not in rip for s in zip(q, q[1:])]
                for m in range(2, n + 1):
                    calls += 1
                    pts = route_one(board, net, obs, m, rng.randrange(1 << 30))
                    if pts:
                        break
                if pts is None:
                    rest = [j for j in placed if j not in rip]
                    if not rest:
                        break
                    rip.append(rng.choice(rest))
            if pts is None:
                break
            for j in rip:
                del placed[j]
            placed[net] = pts
            todo += rip
        restarts += 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="shuffle")
    ap.add_argument("--T", type=int, default=6)
    ap.add_argument("--n", type=int, default=8, help="points per trace (n-1 segments)")
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    t0 = time.perf_counter()
    q = mp.Queue()
    ps = [mp.Process(target=search, daemon=True,
                     args=(args.family, args.T, args.n, args.seed * 1000 + k,
                           time.time() + args.timeout, q)) for k in range(args.jobs)]
    for p in ps:
        p.start()
    hit = None
    while hit is None and any(p.is_alive() for p in ps):
        try:
            hit = q.get(timeout=0.05)
        except queue.Empty:
            pass
    if hit is None:
        try:
            hit = q.get(timeout=0.2)
        except queue.Empty:
            pass
    for p in ps:
        p.kill()
    board = make_board(args.family, args.T, args.n)
    ok = None
    if hit:
        polys = [[tuple(p) for p in t] for t in hit["polys"]]
        ok = not verify(board, polys, [recover_drl(p) for p in polys])
    res = {"board": board.name, "family": args.family, "T": args.T, "n": args.n,
           "mode": "bitwuzla_sa9_netwise", "jobs": args.jobs, "seed": args.seed,
           "result": "sat" if ok else "unknown", "verify_ok": ok,
           "t_total_s": round(time.perf_counter() - t0, 3), **(hit or {})}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != "polys"}), flush=True)


if __name__ == "__main__":
    main()
