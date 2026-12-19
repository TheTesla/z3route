"""Gimsatul (parallel/SIMD SAT solver) on the custom pure-Python CNF.

Reuses cnf_encoder.encode_board (no z3 at all): encode -> write DIMACS ->
/home/stefan/tools/gimsatul (note: file, not directory) -> parse model ->
verify exact geometry. Threads configurable; default 1 for comparability.
"""
import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from cnf_encoder import encode_board
import run_custom_cnf as rcc

GIMSATUL = "/home/stefan/tools/gimsatul"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="bus")
    ap.add_argument("--T", type=int, default=6)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--collision", default="sa9", choices=["sa9", "none"])
    ap.add_argument("--threads", type=int, default=1)
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    from run_custom_cnf import make_board
    board = make_board(args.family, args.T, args.n)

    t0 = time.perf_counter()
    cnf, traces, meta = encode_board(board, collision=args.collision)
    t_encode = time.perf_counter() - t0

    cnf_path = os.path.join(os.path.dirname(os.path.abspath(args.out)),
                            os.path.basename(args.out).replace(".json", ".cnf"))
    t0 = time.perf_counter()
    with open(cnf_path, "w") as f:
        f.write(cnf.dimacs())
    t_write = time.perf_counter() - t0

    cmd = [GIMSATUL, f"--threads={args.threads}", cnf_path]
    t0 = time.perf_counter()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=args.timeout)
        out = p.stdout
        rc = p.returncode
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        rc = "timeout"
    t_solve = time.perf_counter() - t0

    if rc == "timeout":
        status = "timeout"
    elif "s SATISFIABLE" in out:
        status = "sat"
    elif "s UNSATISFIABLE" in out:
        status = "unsat"
    else:
        status = f"error(rc={rc})"

    verify_ok = None
    problems = []
    t_rec = None
    if status == "sat":
        t0 = time.perf_counter()
        model = {}
        for ln in out.splitlines():
            if ln.startswith("v"):
                for tok in ln[1:].split():
                    lit = int(tok)
                    if lit:
                        model[abs(lit)] = lit > 0
        polys, drls = [], []
        for tr in traces:
            pts, drs, ls = [], [], []
            for pt in tr:
                x = rcc.signed(rcc.value_vec(cnf, model, pt[0]), 8)
                y = rcc.signed(rcc.value_vec(cnf, model, pt[1]), 8)
                dr = rcc.value_vec(cnf, model, pt[2])
                l = rcc.signed(rcc.value_vec(cnf, model, pt[3]), 8)
                pts.append((x, y)); drs.append(dr); ls.append(l)
            polys.append(pts); drls.append((drs, ls))
        problems = rcc.verify(board, polys, drls)
        verify_ok = (len(problems) == 0)
        t_rec = time.perf_counter() - t0
        with open(args.out.replace(".json", "_polys.json"), "w") as f:
            json.dump({"polys": polys, "drls": drls}, f)

    res = {
        "backend": f"gimsatul-threads{args.threads}", "board": board.name,
        "family": args.family, "T": args.T, "n": args.n,
        "collision": args.collision,
        "t_encode_s": round(t_encode, 3), "t_write_s": round(t_write, 3),
        "t_solve_s": round(t_solve, 3),
        "t_recover_s": None if t_rec is None else round(t_rec, 3),
        "cnf_vars": cnf.nvars, "cnf_clauses": len(cnf.clauses),
        "result": status, "verify_ok": verify_ok,
        "verify_problems": problems[:5],
        "cnf_file": cnf_path,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res))


if __name__ == "__main__":
    main()
