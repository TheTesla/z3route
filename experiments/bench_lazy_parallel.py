"""Run lazy-Bitwuzla hard cases in parallel on separate cores.

Each case is a separate process with its own SMT2 directory and JSON output;
the script aggregates result status, rounds, added pairs and timings.
"""
import argparse
import concurrent.futures
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CASES_TIMEOUT = [
    ("fanout_n32_def",       "fanout", 6, 32, []),
    ("fanout_n32_lazyint",   "fanout", 6, 32, ["--lazy-intervals"]),
    ("stm32_n8_def",         "stm32", 30,  8, []),
    ("stm32_n8_lazyint",     "stm32", 30,  8, ["--lazy-intervals"]),
]

CASES_STRATEGIES = [
    ("fanout_n32_shuffle", "fanout", 6, 32, ["--order-mode", "shuffle"]),
    ("fanout_n32_reverse", "fanout", 6, 32, ["--order-mode", "reverse"]),
    ("fanout_n32_netpair", "fanout", 6, 32, ["--batch-mode", "netpair"]),
    ("stm32_n8_shuffle",   "stm32", 30,  8, ["--order-mode", "shuffle"]),
    ("stm32_n8_reverse",   "stm32", 30,  8, ["--order-mode", "reverse"]),
    ("stm32_n8_netpair",   "stm32", 30,  8, ["--batch-mode", "netpair"]),
]

SUITES = {"timeout": CASES_TIMEOUT, "strategies": CASES_STRATEGIES}


def run_case(name, family, T, n, extra, timeout, out_dir, smt2_root):
    out = os.path.join(out_dir, f"bitwuzla_lazy_par_{name}.json")
    smt2_dir = os.path.join(smt2_root, name)
    os.makedirs(smt2_dir, exist_ok=True)
    cmd = [sys.executable, os.path.join(ROOT, "experiments", "run_bitwuzla_lazy.py"),
           "--family", family, "--T", str(T), "--n", str(n),
           "--timeout", str(timeout), "--smt2-dir", smt2_dir, "--out", out] + extra
    t0 = time.perf_counter()
    try:
        p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                           timeout=timeout + 30)
        rc = p.returncode
        err = p.stderr[-500:]
    except subprocess.TimeoutExpired:
        rc, err = -9, "outer timeout"
    wall = time.perf_counter() - t0
    data = {}
    if os.path.exists(out):
        with open(out) as f:
            data = json.load(f)
    return {
        "name": name, "family": family, "T": T, "n": n,
        "extra": extra, "returncode": rc, "outer_wall_s": round(wall, 2),
        "result": data.get("result"), "verify_ok": data.get("verify_ok"),
        "t_total_s": data.get("t_total_s"), "t_solve_s": data.get("t_solve_s"),
        "n_rounds": data.get("n_rounds"), "n_added": data.get("n_added"),
        "n_collision_pairs_total": data.get("n_collision_pairs_total"),
        "json": out, "stderr_tail": err if rc not in (0, 1) else "",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--suite", choices=sorted(SUITES), default="timeout")
    ap.add_argument("--timeout", type=float, default=150.0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--out-dir", default=os.path.join(ROOT, "results", "runs"))
    ap.add_argument("--smt2-root", default="/home/stefan/.hermes/cache/scratch/bw_parallel")
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    os.makedirs(args.smt2_root, exist_ok=True)
    t0 = time.perf_counter()
    rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(run_case, name, fam, T, n, extra, args.timeout,
                          args.out_dir, args.smt2_root)
                for name, fam, T, n, extra in SUITES[args.suite]]
        for f in concurrent.futures.as_completed(futs):
            row = f.result()
            rows.append(row)
            print(f"{row['name']:20s} {str(row['result']):8s} verify={row['verify_ok']} "
                  f"rounds={row['n_rounds']} added={row['n_added']} "
                  f"total={row['t_total_s']}s wall={row['outer_wall_s']}s", flush=True)
    wall = time.perf_counter() - t0
    rows.sort(key=lambda r: r["name"])
    payload = {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "suite": args.suite, "workers": args.workers,
               "timeout_s": args.timeout, "wall_s": round(wall, 2),
               "results": rows}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(payload, f, indent=2)
    print(json.dumps({"wall_s": round(wall, 2), "results": rows}, indent=2))


if __name__ == "__main__":
    main()
