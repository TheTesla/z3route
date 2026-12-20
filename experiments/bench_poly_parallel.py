"""Parallel benchmark for polygon-model instances (one STP process per case).

Usage:
    python experiments/bench_poly_parallel.py --workers 3 --timeout 180 \
        --out results/runs/poly_parallel_20261220.json
"""
import argparse
import concurrent.futures
import json
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from polyroute import (Problem, bus_layout, parse_model_text, verify, STP,
                       STP_DEFAULT_ARGS)


def run_case(name, nets, n_seg, pitch, timeout):
    lay = bus_layout(nets, pitch=pitch)
    p = Problem(lay, n_seg)
    fd, path = tempfile.mkstemp(prefix=f"poly_par_{name}_", suffix=".smt2",
                                dir="/tmp")
    os.close(fd)
    try:
        t0 = time.perf_counter()
        p.to_smt2(path)
        t_build = time.perf_counter() - t0
        size = os.path.getsize(path)
        t0 = time.perf_counter()
        try:
            r = subprocess.run([STP, *STP_DEFAULT_ARGS, path], capture_output=True,
                               text=True, timeout=timeout)
            t_solve = time.perf_counter() - t0
            out = r.stdout + r.stderr
            first = out.strip().splitlines()[0].strip() if out.strip() else ""
            if first.startswith("sat"):
                st = "sat"
                sol = parse_model_text(out, set(p.varnames()))
                rep = verify(lay, n_seg, sol)
                ok = rep.ok
                problems = rep.problems[:5]
            elif first.startswith("unsat"):
                st, ok, problems = "unsat", None, []
            else:
                st, ok, problems = "error", None, [first[:200]]
            return {
                "name": name, "nets": nets, "n_seg": n_seg, "pitch": pitch,
                "result": st, "verify_ok": ok, "problems": problems,
                "t_build_s": round(t_build, 3),
                "t_solve_s": round(t_solve, 3),
                "size_mb": round(size / 1e6, 2),
                "smt2": path,
            }
        except subprocess.TimeoutExpired:
            return {
                "name": name, "nets": nets, "n_seg": n_seg, "pitch": pitch,
                "result": "timeout", "verify_ok": None, "problems": [],
                "t_build_s": round(t_build, 3),
                "t_solve_s": round(time.perf_counter() - t0, 3),
                "size_mb": round(size / 1e6, 2),
                "smt2": path,
            }
    finally:
        # caller may inspect only metadata; remove temp SMT2 to bound disk use
        try:
            os.unlink(path)
        except OSError:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--cases", default="bus2_s10:2:10,bus2_s12:2:12,bus3_s10:3:10")
    ap.add_argument("--pitch", type=int, default=8)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    specs = []
    for item in args.cases.split(","):
        name, nets, n_seg = item.split(":")
        specs.append((name, int(nets), int(n_seg)))

    t0 = time.perf_counter()
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(run_case, name, nets, n_seg, args.pitch, args.timeout)
                for name, nets, n_seg in specs]
        for f in concurrent.futures.as_completed(futs):
            res = f.result()
            results.append(res)
            print(f"{res['name']:12s} nets={res['nets']} seg={res['n_seg']} "
                  f"{res['result']:8s} verify={res['verify_ok']} "
                  f"solve={res['t_solve_s']:.2f}s size={res['size_mb']:.2f}MB",
                  flush=True)
    wall = time.perf_counter() - t0
    results.sort(key=lambda r: r["name"])
    payload = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "workers": args.workers, "timeout_s": args.timeout,
        "wall_s": round(wall, 2), "stp_args": list(STP_DEFAULT_ARGS),
        "results": results,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(payload, f, indent=2)
    print(json.dumps({"wall_s": round(wall, 2), "results": results}, indent=2))


if __name__ == "__main__":
    main()
