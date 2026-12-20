"""Parallel portfolio runner for lazy CEGAR configurations.

Runs several independent lazy Bitwuzla configurations of the general exact
Centerline model as subprocesses (one core each), stops as soon as one
returns a verified sat/unsat answer (or all finish/time out), and records
per-config timings in JSON.  No channels/envelopes/ordering restrictions.
"""
import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LAZY = os.path.join(ROOT, "experiments", "run_bitwuzla_lazy.py")

CONFIGS = [
    ("default", []),
    ("cap32", ["--max-new", "32"]),
    ("cap32_shuffle", ["--max-new", "32", "--order-mode", "shuffle"]),
    ("cap32_lazyiv", ["--max-new", "32", "--lazy-intervals"]),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="stm32")
    ap.add_argument("--T", type=int, default=30)
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--config", action="append", default=None,
                    help="optional explicit config list (repeatable as NAME=args)")
    ap.add_argument("--scratch-root", default="/home/stefan/.hermes/cache/scratch/portfolio")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    configs = CONFIGS
    if args.config:
        configs = []
        for item in args.config:
            name, _, rest = item.partition("=")
            configs.append((name, rest.split() if rest else []))
    configs = configs[:args.workers]
    run_id = f"{os.getpid()}_{int(time.time() * 1000)}"
    wrk = os.path.join(args.scratch_root, run_id)
    os.makedirs(wrk, exist_ok=True)
    wall0 = time.perf_counter()
    active = {}
    for name, extra in configs:
        smt2_dir = os.path.join(wrk, name)
        out_json = os.path.join(wrk, name + ".json")
        cmd = [sys.executable, LAZY, "--family", args.family, "--T", str(args.T),
               "--n", str(args.n), "--timeout", str(args.timeout),
               "--smt2-dir", smt2_dir, "--out", out_json, *extra]
        log = open(os.path.join(wrk, name + ".log"), "w")
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        active[name] = {"proc": proc, "out": out_json, "log": log,
                        "start": time.perf_counter(), "wall": None, "data": {}}

    winner = None
    deadline = wall0 + args.timeout + 5.0
    while active and time.perf_counter() < deadline:
        done = []
        for name, st in active.items():
            rc = st["proc"].poll()
            if rc is not None:
                done.append((name, rc))
        for name, rc in done:
            st = active.pop(name)
            st["wall"] = round(time.perf_counter() - st["start"], 1)
            try:
                st["data"] = json.load(open(st["out"]))
            except Exception:
                st["data"] = {}
            st["returncode"] = rc
            st["log"].close()
            d = st["data"]
            ok = d.get("result") == "unsat" or (d.get("result") == "sat"
                                                and d.get("verify_ok") is True)
            if winner is None and ok:
                winner = name
                # stop the remaining runs; they cannot improve the answer
                for other, ost in active.items():
                    try:
                        ost["proc"].terminate()
                    except Exception:
                        pass
        if winner:
            # give terminated workers a moment to exit and record partial data
            for name in list(active):
                st = active[name]
                try:
                    st["proc"].wait(timeout=1.0)
                except Exception:
                    try:
                        st["proc"].kill()
                    except Exception:
                        pass
                st["wall"] = round(time.perf_counter() - st["start"], 1)
                try:
                    st["data"] = json.load(open(st["out"]))
                except Exception:
                    st["data"] = {}
                st["returncode"] = st["proc"].returncode
                st["log"].close()
                active.pop(name)
            break
        time.sleep(0.05)
    for name, st in list(active.items()):
        try:
            st["proc"].kill()
        except Exception:
            pass
        st["wall"] = round(time.perf_counter() - st["start"], 1)
        st["data"] = {}
        st["returncode"] = st["proc"].returncode
        st["log"].close()
    wall = time.perf_counter() - wall0
    rows = []
    results_by_name = {}
    # reconstruct finished configs from their JSON files on disk
    for name, _ in configs:
        out_json = os.path.join(wrk, name + ".json")
        data = {}
        if os.path.exists(out_json):
            try:
                data = json.load(open(out_json))
            except Exception:
                data = {}
        results_by_name[name] = data
    for name, _ in configs:
        d = results_by_name.get(name, {})
        rows.append({
            "config": name,
            "result": d.get("result", "aborted/timeout"),
            "verify_ok": d.get("verify_ok"),
            "t_solve_s": d.get("t_solve_s"),
            "t_total_s": d.get("t_total_s"),
            "n_rounds": len(d.get("iterations", [])) if d.get("iterations") else None,
            "n_added": d.get("n_added"),
        })
    payload = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "family": args.family, "T": args.T, "n": args.n,
        "timeout_s": args.timeout, "workers": args.workers,
        "winner": winner, "wall_s": round(wall, 2),
        "results": rows,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(payload, f, indent=2)
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
