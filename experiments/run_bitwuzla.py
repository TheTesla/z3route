"""General exact Centerline solve with pure-Python SMT2 writer + Bitwuzla.

No z3 in the pipeline: boards and exact verifier are pure Python
(run_custom_cnf), SMT2 is emitted by smt2_writer, Bitwuzla parses/solves.
"""
import argparse
import json
import os
import sys
import threading
import time

import bitwuzla

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_custom_cnf import make_board, verify, signed
from smt2_writer import write_smt2, NAMES


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="bus")
    ap.add_argument("--T", type=int, default=6)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--collision", default="sa9", choices=["sa9"])
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--opt", action="append", default=[], metavar="KEY=VALUE",
                    help="Bitwuzla option override, repeatable (e.g. --opt BV_SOLVER=prop)")
    ap.add_argument("--smt2-dir", default=None)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    board = make_board(args.family, args.T, args.n)
    smt2_dir = args.smt2_dir or "/home/stefan/.hermes/cache/scratch/bw_smt2"
    smt2_path = os.path.join(smt2_dir, f"{board.name}_{args.collision}.smt2")
    meta = write_smt2(board, smt2_path, collision=args.collision)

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

    def term():
        return terminated["flag"]

    parser.configure_terminator(term)
    parser.configure_auto_print_model(False)
    t0 = time.perf_counter()
    parser.parse(smt2_path, parse_only=True, parse_file=True)
    t_parse = time.perf_counter() - t0

    bw = parser.bitwuzla()
    timer = threading.Timer(args.timeout, lambda: terminated.__setitem__("flag", True))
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
    if status == "sat":
        t0 = time.perf_counter()
        decls = {}
        for df in parser.get_declared_funs():
            decls[str(df.symbol())] = df
        vals = {}
        names = list(getattr(board, "names", NAMES[:board.T]))
        for name in names:
            for s in range(board.n):
                for kind in ("x", "y", "dr", "l"):
                    var = f"{kind}_{name}_{s:02d}"
                    if var not in decls:
                        vals[var] = 0
                        continue
                    v = bw.get_value(decls[var])
                    vals[var] = int(str(v.value()), 2)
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
        problems = verify(board, polys, drls)
        verify_ok = (len(problems) == 0)
        t_rec = time.perf_counter() - t0

    res = {
        "board": board.name, "family": board.family, "T": board.T, "n": board.n,
        "mode": "bitwuzla_sa9_pure_smt2",
        "smt2_size_mb": meta["size_mb"],
        "t_build_s": meta["t_build_s"], "t_write_s": meta["t_write_s"],
        "t_parse_s": round(t_parse, 3), "t_solve_s": round(t_solve, 3),
        "t_recover_s": None if t_rec is None else round(t_rec, 3),
        "t_total_s": round(meta["t_build_s"] + meta["t_write_s"] + t_parse +
                           t_solve + (t_rec or 0.0), 3),
        "n_constraints": meta["n_constraints"],
        "n_collision_pairs": meta["n_collision_pairs"],
        "options": applied_opts,
        "result": status, "verify_ok": verify_ok,
        "verify_problems": problems[:5],
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res), flush=True)


if __name__ == "__main__":
    main()
