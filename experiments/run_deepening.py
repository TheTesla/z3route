"""Exact segment-count deepening for the general SA9 centerline model.

Monotonicity: `l == 0` is a legal null segment (direction unchanged).  Any
solution with m points per trace therefore extends to one with n >= m points
by repeating the end point: the last real length fixes the final direction,
all appended segments have l = 0.  A repeated end point is already part of the
last real segment, so no new collision can appear.  Hence

    SAT(m)  =>  SAT(n)   for all m <= n   (same board, same nets)

No channels, ordering or topology assumptions are involved.  Levels
m = 2..n are solved with run_bitwuzla_lazy.py; the first verified model is
padded to n points and verified again against the *n-point* board.  UNSAT of a
level m < n says nothing about n; only UNSAT of level n is UNSAT.

Levels run in ascending order, up to --jobs at a time (first SAT wins).
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from run_custom_cnf import make_board, verify, DIRS


def recover_drl(pts):
    """Directions/lengths of a polyline that obeys the 45-degree bend law.

    Tries all start directions and, per segment, both turn signs.  Null
    segments keep the direction.  Returns (drs, ls) or None.
    """
    def rec(k, dr):
        if k == len(pts) - 1:
            return [dr], [0]
        dx, dy = pts[k + 1][0] - pts[k][0], pts[k + 1][1] - pts[k][1]
        d = max(abs(dx), abs(dy))
        if d == 0:
            options = [(0, dr)]
        elif (DIRS[dr][0] * d, DIRS[dr][1] * d) == (dx, dy):
            options = [(d, (dr + 1) & 7), (-d, (dr - 1) & 7)]
        else:
            return None
        for l, nxt in options:
            tail = rec(k + 1, nxt)
            if tail:
                return [dr] + tail[0], [l] + tail[1]
        return None

    for dr in range(8):
        r = rec(0, dr)
        if r:
            return r
    return None


def pad(pts, n):
    """Extend an m-point trace to n points with null segments at the end."""
    pts = [tuple(p) for p in pts]
    return pts + [pts[-1]] * (n - len(pts))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="stm32")
    ap.add_argument("--T", type=int, default=30)
    ap.add_argument("--n", type=int, default=8, help="points per trace (n-1 segments)")
    ap.add_argument("--start", type=int, default=2, help="first level (points)")
    ap.add_argument("--jobs", type=int, default=1, help="levels solved concurrently")
    ap.add_argument("--timeout", type=float, default=120.0, help="total wall limit")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    t0 = time.perf_counter()
    todo = list(range(args.start, args.n + 1))
    running, levels, win = {}, [], None
    with tempfile.TemporaryDirectory() as tmp:
        while (todo or running) and win is None:
            left = args.timeout - (time.perf_counter() - t0)
            if left <= 0:
                break
            while todo and len(running) < args.jobs:
                m = todo.pop(0)
                out = os.path.join(tmp, f"{m}.json")
                running[m] = (subprocess.Popen(
                    [sys.executable, os.path.join(HERE, "run_bitwuzla_lazy.py"),
                     "--family", args.family, "--T", str(args.T), "--n", str(m),
                     "--timeout", str(left), "--adaptive-batch",
                     "--smt2-dir", tmp, "--out", out],
                    stdout=subprocess.DEVNULL), out)
            for m, (p, out) in sorted(running.items()):
                if p.poll() is None:
                    continue
                del running[m]
                if p.returncode != 0:
                    levels.append({"n": m, "result": "error"})
                    continue
                d = json.load(open(out))
                levels.append({k: d[k] for k in (
                    "n", "result", "verify_ok", "t_total_s", "n_rounds", "n_added")})
                if d["result"] == "sat" and d["verify_ok"]:
                    win = d
                    break
            time.sleep(0.005)
        for p, _ in running.values():
            p.kill()
            p.wait()

    board = make_board(args.family, args.T, args.n)
    result, ok, problems, polys = "unknown", None, [], None
    if win:
        polys = [pad(p, args.n) for p in win["polys"]]
        drls = [recover_drl(p) for p in polys]
        problems = (["no 45-degree direction assignment"] if None in drls
                    else verify(board, polys, drls))
        ok = not problems
        result = "sat" if ok else "error"
    elif any(l["n"] == args.n and l["result"] == "unsat" for l in levels):
        result = "unsat"
    res = {
        "board": board.name, "family": args.family, "T": args.T, "n": args.n,
        "mode": "bitwuzla_sa9_lazy_deepening", "jobs": args.jobs,
        "start": args.start, "timeout_s": args.timeout,
        "result": result, "verify_ok": ok, "verify_problems": problems[:5],
        "n_solved": win["n"] if win else None,
        "t_total_s": round(time.perf_counter() - t0, 3), "levels": levels,
        "polys": polys if ok else None,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != "polys"}))


if __name__ == "__main__":
    main()
