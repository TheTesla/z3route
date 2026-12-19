"""Solve the SA9 SMT2 export with the STP binary (SMT-LIB2 input).

STP is run as an external process on the same .smt2 file Bitwuzla parses.
Model recovery: STP's getModel output is parsed (define-fun entries) and the
8-bit trace variables are extracted; verification with centerline_lib.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import centerline_lib as cl

STP = "/home/stefan/tools/stp-inst/bin/stp"


def parse_stp_model(text):
    """Parse STP's getModel output: ( define-fun |name| () (_ BitVec w) #b...|#x...)."""
    vals = {}
    for m in re.finditer(r"define-fun\s+\|?([^\s|]+)\|?\s+\(\)\s+\(_ BitVec (\d+)\)\s+(#[bxBUxX][0-9a-fA-FbxBUxzX_.]*)", text):
        name, width, tok = m.group(1), int(m.group(2)), m.group(3)
        body = tok[1:]
        if tok[1] in ("x", "X"):
            vals[name] = int(body[1:], 16)
        else:  # #b...
            vals[name] = int(body[1:], 2)
    return vals


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--smt2", required=True)
    ap.add_argument("--family", default="bus")
    ap.add_argument("--T", type=int, default=6)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    meta = {}
    meta_path = args.smt2.replace(".smt2", "_meta.json")
    if os.path.exists(meta_path):
        with open(meta_path) as f:
            meta = json.load(f)
    from run_board import make_board
    board = make_board(args.family, args.T, args.n)

    cmd = [STP, "--SMTLIB2", "-p", args.smt2]
    t0 = time.perf_counter()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=args.timeout)
        out, rc = p.stdout, p.returncode
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        rc = "timeout"
    t_solve = time.perf_counter() - t0

    if rc == "timeout":
        status = "timeout"
    elif re.search(r"\bunsat\b", out):
        status = "unsat"
    elif re.search(r"\bsat\b", out):
        status = "sat"
    else:
        status = f"error(rc={rc})"

    t_rec = None
    verify_ok = None
    problems = []
    if status == "sat":
        t0 = time.perf_counter()
        vals = parse_stp_model(out)
        NAMES = ["VCC", "SCL", "SDA", "MFP", "GND", "RST", "ENA", "ENB", "ENC"]
        polys, drls = [], []
        missing = 0
        for name in NAMES[:board.T]:
            pts, drs, ls = [], [], []
            for s in range(board.n):
                for kind, w in (("x", 8), ("y", 8), ("dr", 3), ("l", 8)):
                    if f"{kind}_{name}_{s:02}" not in vals:
                        vals[f"{kind}_{name}_{s:02}"] = 0
                        missing += 1
            for s in range(board.n):
                x = vals[f"x_{name}_{s:02}"]; x = x - 256 if x >= 128 else x
                y = vals[f"y_{name}_{s:02}"]; y = y - 256 if y >= 128 else y
                dr = vals[f"dr_{name}_{s:02}"] & 7
                l = vals[f"l_{name}_{s:02}"]; l = l - 256 if l >= 128 else l
                pts.append((x, y)); drs.append(dr); ls.append(l)
            polys.append(pts); drls.append((drs, ls))
        problems = cl.verify_points(board, polys, drls, check_channels=False)
        verify_ok = (len(problems) == 0)
        t_rec = time.perf_counter() - t0
        with open(args.out.replace(".json", "_polys.json"), "w") as f:
            json.dump({"polys": polys, "drls": drls, "missing_vars_defaulted": missing}, f)

    res = {
        "backend": "stp", "board": board.name,
        "collision": meta.get("collision", "sa9"), "smt2": args.smt2,
        "smt2_size_mb": meta.get("size_mb"),
        "t_build_s": meta.get("t_build_s"), "t_export_s": meta.get("t_export_s"),
        "t_solve_s": round(t_solve, 3),
        "t_recover_s": None if t_rec is None else round(t_rec, 3),
        "result": status, "verify_ok": verify_ok,
        "verify_problems": problems[:5],
        "stdout_head": out[:400] if status.startswith("error") else None,
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res))


if __name__ == "__main__":
    main()
