"""Solve the polygon-copper SMT2 model with Bitwuzla and verify exactly."""
import argparse
import json
import os
import sys
import threading
import time

import bitwuzla

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from polyroute import Problem, bus_layout, verify  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--layout", choices=["bus"], default="bus")
    ap.add_argument("--nets", type=int, default=2)
    ap.add_argument("--pitch", type=int, default=8)
    ap.add_argument("--segments", type=int, default=8)
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--smt2-dir", default="/home/stefan/.hermes/cache/scratch")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    lay = bus_layout(args.nets, pitch=args.pitch)
    p = Problem(lay, args.segments)
    os.makedirs(args.smt2_dir, exist_ok=True)
    smt2_path = os.path.join(args.smt2_dir,
                             f"poly_{args.layout}_{args.nets}_{args.segments}_{os.getpid()}.smt2")
    t0 = time.perf_counter()
    p.to_smt2(smt2_path)
    t_build = time.perf_counter() - t0
    size_mb = round(os.path.getsize(smt2_path) / 1e6, 2)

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
              bitwuzla.Result.UNKNOWN: "unknown"}[r]

    verify_ok = None
    problems = []
    metrics = {}
    if status == "sat":
        decls = {str(df.symbol()): df for df in parser.get_declared_funs()}
        sol = {}
        for name in p.varnames():
            df = decls.get(name)
            if df is None:
                continue
            sol[name] = int(str(bw.get_value(df).value()), 2)
        rep = verify(lay, args.segments, sol)
        verify_ok = rep.ok
        problems = rep.problems[:8]
        metrics = rep.metrics

    res = {
        "mode": "poly_bitwuzla", "layout": args.layout,
        "nets": args.nets, "pitch": args.pitch, "n_seg": args.segments,
        "result": status, "verify_ok": verify_ok, "verify_problems": problems,
        "metrics": metrics, "size_mb": size_mb,
        "t_build_s": round(t_build, 3), "t_parse_s": round(t_parse, 3),
        "t_solve_s": round(t_solve, 3),
        "t_total_s": round(t_build + t_parse + t_solve, 3),
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res), flush=True)


if __name__ == "__main__":
    main()
