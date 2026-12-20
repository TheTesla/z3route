"""Run branch-model full and lazy variants in parallel on separate cores."""
import argparse
import concurrent.futures
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES = [
    ("demo_full", "demo", 2, "run_branch.py"),
    ("demo_lazy", "demo", 2, "run_branch_lazy.py"),
    ("large_full", "large", 3, "run_branch.py"),
    ("large_lazy", "large", 3, "run_branch_lazy.py"),
]


def run_case(name, layout, segs, runner, timeout, out_dir):
    out = os.path.join(out_dir, f"branch_par_{name}.json")
    smt2_dir = f"/home/stefan/.hermes/cache/scratch/branch_parallel/{name}"
    os.makedirs(smt2_dir, exist_ok=True)
    cmd = [sys.executable, os.path.join(ROOT, "experiments", runner),
           "--layout", layout, "--segments", str(segs),
           "--timeout", str(timeout), "--smt2-dir", smt2_dir, "--out", out]
    t0 = time.perf_counter()
    r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                       timeout=timeout + 30)
    wall = time.perf_counter() - t0
    d = json.load(open(out)) if os.path.exists(out) else {}
    return {
        "name": name, "layout": layout, "n_seg": segs, "runner": runner,
        "returncode": r.returncode, "wall_s": round(wall, 2),
        "result": d.get("result"), "verify_ok": d.get("verify_ok"),
        "t_solve_s": d.get("t_solve_s"), "t_total_s": d.get("t_total_s"),
        "n_rounds": d.get("n_rounds"), "n_added": d.get("n_added"),
        "n_collision_constraints": d.get("n_collision_constraints"),
        "n_collision_pairs_total": d.get("n_collision_pairs_total"),
        "json": out, "stderr_tail": r.stderr[-300:] if r.returncode else "",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--out", required=True)
    ap.add_argument("--out-dir", default=os.path.join(ROOT, "results", "runs"))
    args = ap.parse_args()
    os.makedirs(args.out_dir, exist_ok=True)
    t0 = time.perf_counter()
    rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(run_case, name, layout, segs, runner, args.timeout,
                          args.out_dir)
                for name, layout, segs, runner in CASES]
        for f in concurrent.futures.as_completed(futs):
            row = f.result()
            rows.append(row)
            print(f"{row['name']:12s} {str(row['result']):6s} verify={row['verify_ok']} "
                  f"solve={row['t_solve_s']}s rounds={row['n_rounds']} "
                  f"added={row['n_added']} wall={row['wall_s']}s", flush=True)
    wall = time.perf_counter() - t0
    rows.sort(key=lambda r: r["name"])
    payload = {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "workers": args.workers, "timeout_s": args.timeout,
               "wall_s": round(wall, 2), "results": rows}
    with open(args.out, "w") as f:
        json.dump(payload, f, indent=2)
    print(json.dumps({"wall_s": round(wall, 2), "results": rows}, indent=2))


if __name__ == "__main__":
    main()
