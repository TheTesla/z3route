"""Solve the general exact SA9 Centerline SMT2 model with STP and verify."""
import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "experiments"))
from run_custom_cnf import make_board, verify, signed  # noqa: E402
from smt2_writer import write_smt2, NAMES  # noqa: E402
from polyroute import parse_model_text, sgn8  # noqa: E402

STP = "/home/stefan/tools/stp-inst/bin/stp"
STP_ARGS = ("--merge-same", "1")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="stm32")
    ap.add_argument("--T", type=int, default=30)
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--stp-bin", default=STP)
    ap.add_argument("--stp-arg", action="append", default=[])
    ap.add_argument("--smt2-dir", default="/home/stefan/.hermes/cache/scratch/stp_full")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    board = make_board(args.family, args.T, args.n)
    os.makedirs(args.smt2_dir, exist_ok=True)
    path = os.path.join(args.smt2_dir, f"{board.name}_{os.getpid()}.smt2")
    t0 = time.perf_counter()
    write_smt2(board, path, collision="sa9")
    with open(path, "a") as f:
        f.write("(check-sat)\n(get-model)\n")
    t_build = time.perf_counter() - t0
    size_mb = round(os.path.getsize(path) / 1e6, 2)
    t0 = time.perf_counter()
    try:
        p = subprocess.run([args.stp_bin, *STP_ARGS, *args.stp_arg, path],
                           capture_output=True, text=True, timeout=args.timeout)
        out = p.stdout + p.stderr
        dt = time.perf_counter() - t0
        first = out.strip().splitlines()[0].strip() if out.strip() else ""
        if first.startswith("sat"):
            status = "sat"
        elif first.startswith("unsat"):
            status = "unsat"
        else:
            status = "unknown"
    except subprocess.TimeoutExpired:
        status = "timeout/unknown"
        dt = time.perf_counter() - t0
        out = ""

    verify_ok = None
    problems = []
    if status == "sat":
        names = list(getattr(board, "names", NAMES[:board.T]))
        wanted = set()
        for nm in names:
            for j in range(board.n):
                for kind in ("x", "y", "dr", "l"):
                    wanted.add(f"{kind}_{nm}_{j:02d}")
        sol = parse_model_text(out, wanted)
        polys, drls = [], []
        for nm in names:
            pts, drs, ls = [], [], []
            for j in range(board.n):
                pts.append((sgn8(sol[f"x_{nm}_{j:02d}"], 8),
                            sgn8(sol[f"y_{nm}_{j:02d}"], 8)))
                drs.append(sol[f"dr_{nm}_{j:02d}"] & 7)
                ls.append(sgn8(sol[f"l_{nm}_{j:02d}"], 8))
            polys.append(pts)
            drls.append((drs, ls))
        probs = verify(board, polys, drls)
        verify_ok = len(probs) == 0
        problems = list(probs)[:8]
    res = {
        "mode": "stp_full_sa9", "board": board.name, "family": board.family,
        "T": board.T, "n": board.n, "result": status, "verify_ok": verify_ok,
        "verify_problems": problems, "size_mb": size_mb,
        "t_build_s": round(t_build, 3), "t_solve_s": round(dt, 3),
        "t_total_s": round(t_build + dt, 3),
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res), flush=True)


if __name__ == "__main__":
    main()
