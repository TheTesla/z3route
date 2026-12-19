"""Export the general SA9 Centerline formula (no channels) as SMT2.

z3 is used ONLY as an AST/serializer (no solving): build_problem() constructs
the constraints, and the assertions are written as SMT-LIB2 via the solver's
sexpr printer. Timing for build and export is measured separately and stored
in a JSON sidecar next to the .smt2 file.
"""
import argparse
import json
import os
import sys
import time

import z3

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import centerline_lib as cl
from run_board import make_board


def export(board, collision, out_path):
    t0 = time.perf_counter()
    traces, cons = cl.build_problem(board, collision_mode=collision,
                                    use_channels=False)
    t_build = time.perf_counter() - t0

    t0 = time.perf_counter()
    s = z3.Solver()
    s.set("model.completion", False)
    for c in cons:
        s.add(c)
    body = s.sexpr()
    text = "(set-logic QF_BV)\n(set-option :produce-models true)\n" + body + "\n(check-sat)\n(get-model)\n(exit)\n"
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w") as f:
        f.write(text)
    t_export = time.perf_counter() - t0
    return t_build, t_export, len(traces), len(cons)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="bus")
    ap.add_argument("--T", type=int, default=6)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--collision", default="sa9", choices=["orig", "sa9"])
    ap.add_argument("--data-dir", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
    args = ap.parse_args()

    board = make_board(args.family, args.T, args.n)
    tag = f"{board.name}_{args.collision}"
    out_path = os.path.join(args.data_dir, tag + ".smt2")
    t_build, t_export, ntr, ncons = export(board, args.collision, out_path)
    size_mb = os.path.getsize(out_path) / 1e6
    meta = {
        "board": board.name, "family": args.family, "T": args.T, "n": args.n,
        "collision": args.collision, "smt2": out_path,
        "size_mb": round(size_mb, 2), "n_traces": ntr, "n_constraints": ncons,
        "t_build_s": round(t_build, 3), "t_export_s": round(t_export, 3),
    }
    sidecar = out_path.replace(".smt2", "_meta.json")
    with open(sidecar, "w") as f:
        json.dump(meta, f, indent=2)
    print(json.dumps(meta))


if __name__ == "__main__":
    main()
