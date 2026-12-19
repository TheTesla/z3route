"""Solve the SA9 SMT2 export with Bitwuzla 0.10.0 via its Python API.

Pipeline: Parser.parse(smt2 file) -> Bitwuzla.check_sat() -> get_value() on
the 8-bit trace variables -> exact geometry verification with centerline_lib.
Times build/export (re-read from meta sidecar), parse, solve and recovery are
measured separately. No z3 solving involved at any point.
"""
import argparse
import json
import os
import sys
import time

import bitwuzla

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import centerline_lib as cl


def signed(v, w):
    v &= (1 << w) - 1
    return v - (1 << w) if v >= (1 << (w - 1)) else v


NAMES = ["VCC", "SCL", "SDA", "MFP", "GND", "RST", "ENA", "ENB", "ENC",
         "END", "ENE", "ENF", "ENG", "ENH", "ENI", "ENJ", "ENK", "ENL"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--smt2", required=True)
    ap.add_argument("--family", default="bus")
    ap.add_argument("--T", type=int, default=6)
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--sat-solver", default="cadical",
                    choices=["kissat", "gimsatul", "cms", "cadical"])
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    board = None
    meta = {}
    meta_path = args.smt2.replace(".smt2", "_meta.json")
    if os.path.exists(meta_path):
        with open(meta_path) as f:
            meta = json.load(f)

    from run_board import make_board
    board = make_board(args.family, args.T, args.n)

    opts = bitwuzla.Options()
    opts.set(bitwuzla.Option.SAT_SOLVER, args.sat_solver)
    opts.set(bitwuzla.Option.PRODUCE_MODELS, True)

    p = bitwuzla.Parser(bitwuzla.TermManager(), opts)
    terminated = {"flag": False}

    def term():
        return terminated["flag"]

    p.configure_terminator(term)

    p.configure_auto_print_model(False)

    t0 = time.perf_counter()
    try:
        p.parse(args.smt2, parse_only=True, parse_file=True)
        parse_exc = None
    except bitwuzla.BitwuzlaException as e:
        parse_exc = str(e)
    t_parse = time.perf_counter() - t0
    if parse_exc is not None:
        res = {"backend": f"bitwuzla-{args.sat_solver}", "smt2": args.smt2,
               "result": "parse_error", "parse_error": parse_exc,
               "t_parse_s": round(t_parse, 3)}
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
        with open(args.out, "w") as f:
            json.dump(res, f, indent=2)
        print(json.dumps(res))
        return

    bw = p.bitwuzla()
    import threading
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
    nvars = n_assert = 0
    try:
        n_assert = len(bw.get_assertions())
    except Exception:
        pass
    if status == "sat":
        t0 = time.perf_counter()
        vals = {}
        for name in NAMES[:board.T]:
            for s in range(board.n):
                for kind in ("x", "y", "dr", "l"):
                    var = f"{kind}_{name}_{s:02}"
                    term = None
                    for df in p.get_declared_funs():
                        sym = df.symbol()
                        if sym == var:
                            term = df
                            break
                    if term is None:
                        # z3's sexpr only declares variables that actually
                        # occur in constraints; unused ones (e.g. dr/l of the
                        # last trace point) are absent -> any value is fine.
                        vals[var] = 0
                        continue
                    v = bw.get_value(term)
                    vals[var] = int(str(v.value()), 2)
        polys, drls = [], []
        for tr_i, name in enumerate(NAMES[:board.T]):
            pts, drs, ls = [], [], []
            for s in range(board.n):
                x = signed(vals[f"x_{name}_{s:02}"], 8)
                y = signed(vals[f"y_{name}_{s:02}"], 8)
                dr = vals[f"dr_{name}_{s:02}"]
                l = signed(vals[f"l_{name}_{s:02}"], 8)
                pts.append((x, y)); drs.append(dr); ls.append(l)
            polys.append(pts); drls.append((drs, ls))
        problems = cl.verify_points(board, polys, drls, check_channels=False)
        verify_ok = (len(problems) == 0)
        t_rec = time.perf_counter() - t0
        import json as _j
        with open(args.out.replace(".json", "_polys.json"), "w") as f:
            _j.dump({"polys": polys, "drls": drls}, f)

    res = {
        "backend": f"bitwuzla-{args.sat_solver}", "board": board.name,
        "collision": meta.get("collision", "sa9"), "smt2": args.smt2,
        "smt2_size_mb": meta.get("size_mb"),
        "t_build_s": meta.get("t_build_s"), "t_export_s": meta.get("t_export_s"),
        "t_parse_s": round(t_parse, 3), "t_solve_s": round(t_solve, 3),
        "t_recover_s": None if t_rec is None else round(t_rec, 3),
        "n_assertions": n_assert, "result": status,
        "verify_ok": verify_ok, "verify_problems": problems[:5],
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res))


if __name__ == "__main__":
    main()
