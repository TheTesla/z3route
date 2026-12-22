"""Full SA9 model as CNF: CaDiCaL with and without phase hints.

Hints are values of ALL CNF variables obtained by evaluating the circuit on a
given routing.  They steer decisions only, so the solution set (and UNSAT) is
that of the full model.  Hint sources:
  none      plain CaDiCaL
  relaxed   shortest individual routes, avoiding foreign pads but crossing
            each other (route_one per net, no net-net constraints)
  partial   net-wise solution with one net replaced by its relaxed route
  solution  complete net-wise solution (sanity check, not a fair speedup)
"""
import argparse
import json
import multiprocessing as mp
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cnf_encoder import encode_board
from run_bitwuzla_lazy import seg_intervals
from run_custom_cnf import make_board, signed, value_vec, verify
from run_deepening import pad, recover_drl
from run_netwise import route_one, search


def relaxed(board, i):
    obs = [seg_intervals((p, p)) for j in range(board.T) if j != i
           for p in (board.starts[j], board.ends[j])]
    for m in range(2, board.n + 1):
        pts = route_one(board, i, obs, m)
        if pts:
            return pad(pts, board.n)
    raise SystemExit(f"net {i} cannot reach its pad")


def evaluate(cnf, traces, polys):
    """Values of all variables: inputs from polys, gates in creation order."""
    val = {cnf.T: True}
    for tr, pts in zip(traces, polys):
        drs, ls = recover_drl(pts)
        for (xb, yb, db, lb), (x, y), dr, l in zip(tr, pts, drs, ls):
            for bits, v in ((xb, x), (yb, y), (db, dr), (lb, l)):
                for k, lit in enumerate(bits):
                    if abs(lit) != cnf.T:
                        val[lit] = bool((v >> k) & 1)
    for cl in cnf.clauses:
        free = [x for x in cl if abs(x) not in val]
        if len(free) == 1 and not any(val[abs(x)] == (x > 0) for x in cl if x != free[0]):
            val[abs(free[0])] = free[0] > 0
    return val


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="shuffle")
    ap.add_argument("--T", type=int, default=5)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--hint", choices=["none", "relaxed", "partial", "solution"], default="none")
    ap.add_argument("--config", choices=["default", "plain"], default="default")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=60)
    ap.add_argument("--solver", required=True, help="compiled phase_solve binary")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    board = make_board(a.family, a.T, a.n)
    t0 = time.perf_counter()
    cnf, traces, _ = encode_board(board)
    t_encode = time.perf_counter() - t0
    t0 = time.perf_counter()
    hint = None
    if a.hint in ("partial", "solution"):
        q = mp.Queue()
        search(a.family, a.T, a.n, a.seed, time.time() + 60, q)
        hint = [[tuple(p) for p in t] for t in q.get(timeout=5)["polys"]]
        if a.hint == "partial":
            hint[a.seed % a.T] = relaxed(board, a.seed % a.T)
    elif a.hint == "relaxed":
        hint = [relaxed(board, i) for i in range(a.T)]
    crossings = None
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "f.cnf")
        with open(path, "w") as f:
            f.write(cnf.dimacs())
        cmd = [a.solver, path, str(a.timeout), str(a.seed), a.config]
        if hint:
            pr = verify(board, hint, [recover_drl(p) for p in hint])
            crossings = int(pr[0].split("=")[1]) if pr else 0
            val = evaluate(cnf, traces, hint)
            with open(os.path.join(d, "h"), "w") as f:
                f.write(" ".join(str(v if b else -v) for v, b in val.items()))
            cmd.append(os.path.join(d, "h"))
        t_hint = time.perf_counter() - t0
        out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.split("\n")
    status, t = out[0].split()
    ok = None
    if status == "sat":
        model = {abs(int(x)): int(x) > 0 for x in out[1].split()}
        g = lambda bits, w: signed(value_vec(cnf, model, bits), w)
        polys = [[(g(p[0], 8), g(p[1], 8)) for p in tr] for tr in traces]
        drls = [([value_vec(cnf, model, p[2]) for p in tr], [g(p[3], 8) for p in tr]) for tr in traces]
        ok = not verify(board, polys, drls)
    res = {"board": board.name, "mode": "cnf_cadical_phase", "hint": a.hint, "config": a.config, "seed": a.seed,
           "hint_crossings": crossings, "hint_coverage": round(len(val) / cnf.nvars, 4) if hint else None,
           "result": status, "verify_ok": ok, "t_solve_s": float(t), "t_encode_s": round(t_encode, 3),
           "t_hint_s": round(t_hint, 3), "timeout_s": a.timeout,
           "n_vars": cnf.nvars, "n_clauses": len(cnf.clauses)}
    with open(a.out, "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps(res), flush=True)


if __name__ == "__main__":
    main()
