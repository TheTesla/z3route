"""run.py - CLI: encode board -> preprocess -> solve -> decode -> verify."""
import argparse, json, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from cnf_encoder import encode_board          # noqa: E402
from run_custom_cnf import make_board, value_vec, signed, verify  # noqa: E402
from preprocess import Preprocessor           # noqa: E402

SOLVERS = {
    "kissat": "/home/stefan/tools/kissat/kissat",
    "cadical": "/home/stefan/testing/cadical/build/cadical",
}


def solve(path, timeout):
    t0 = time.perf_counter()
    try:
        p = subprocess.run(["/home/stefan/tools/kissat/kissat" if False else SOLVERS[current_solver], path],
                           capture_output=True, text=True, timeout=timeout)
        out = p.stdout
        if "SATISFIABLE" in out and "UNSATISFIABLE" not in out:
            status = "sat"
        elif "UNSATISFIABLE" in out:
            status = "unsat"
        else:
            status = "unknown"
    except subprocess.TimeoutExpired:
        status = "timeout"
        out = ""
    return status, out, time.perf_counter() - t0


current_solver = "kissat"


def main():
    global current_solver
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="fanout")
    ap.add_argument("--T", type=int, default=3)
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--collision", default="sa9", choices=["sa9", "none"])
    ap.add_argument("--solver", default="kissat", choices=sorted(SOLVERS))
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--max-elim-clause-len", type=int, default=10)
    ap.add_argument("--max-elim-occs", type=int, default=6)
    ap.add_argument("--out", required=True)
    ap.add_argument("--keep-cnf", default=None,
                    help="optional path to dump the preprocessed DIMACS")
    args = ap.parse_args()
    current_solver = args.solver

    board = make_board(args.family, args.T, args.n)
    t0 = time.perf_counter()
    cnf, traces, meta = encode_board(board, collision=args.collision)
    t_encode = time.perf_counter() - t0

    pp = Preprocessor(cnf, traces, board=board,
                      max_elim_clause_len=args.max_elim_clause_len,
                      max_elim_occs=args.max_elim_occs, verbose=False)
    t0 = time.perf_counter()
    pp.run()
    t_pp = time.perf_counter() - t0
    out_cnf = pp.to_cnf()

    cnf_path = args.keep_cnf or os.path.join(
        "/home/stefan/.hermes/cache/scratch",
        f"teamcnfpp-{os.getpid()}.cnf")
    t0 = time.perf_counter()
    with open(cnf_path, "w") as f:
        f.write(out_cnf.dimacs())
    t_write = time.perf_counter() - t0

    status, out_text, t_solve = solve(cnf_path, args.timeout)

    verify_ok = None
    problems = []
    if status == "sat":
        # model over renumbered vars -> translate back to original vars;
        # unset (don't-care) vars default to False (matches cnf.value)
        inv = {new: old for old, new in pp._renaming.items()}
        omodel = {}
        for ln in out_text.splitlines():
            if ln.startswith("v"):
                for tok in ln[1:].split():
                    lit = int(tok)
                    if lit and abs(lit) in inv:
                        omodel[inv[abs(lit)]] = lit > 0
        for v in range(1, cnf.nvars + 1):
            if v in pp._renaming:
                continue  # present in reduced CNF, value comes from the model
            # var is a don't-care in the reduced CNF; use the unit-propagation
            # value if it was fixed there, else False
            omodel[v] = pp.units_assign.get(v, False)
        model = omodel
        polys, drls = [], []
        for tr in traces:
            pts, drs, ls = [], [], []
            for pt in tr:
                x = signed(value_vec(cnf, model, pt[0]), 8)
                y = signed(value_vec(cnf, model, pt[1]), 8)
                dr = value_vec(cnf, model, pt[2])
                l = signed(value_vec(cnf, model, pt[3]), 8)
                pts.append((x, y)); drs.append(dr); ls.append(l)
            polys.append(pts); drls.append((drs, ls))
        problems = verify(board, polys, drls)
        verify_ok = (len(problems) == 0)
        geom = polys
    else:
        geom = None

    if not args.keep_cnf:
        try:
            os.unlink(cnf_path)
        except OSError:
            pass

    res = {
        "board": board.name, "family": args.family, "T": args.T, "n": args.n,
        "mode": f"teamcnfpp_{args.solver}_{args.collision}",
        "t_encode_s": round(t_encode, 3), "t_preprocess_s": round(t_pp, 3),
        "t_write_s": round(t_write, 3), "t_solve_s": round(t_solve, 3),
        "orig_vars": cnf.nvars, "orig_clauses": len(cnf.clauses),
        "cnf_vars": out_cnf.nvars, "cnf_clauses": len(out_cnf.clauses),
        "pp_stats": pp.stats,
        "result": status, "verify_ok": verify_ok,
        "verify_problems": problems[:5],
        "n_collision_pairs": meta.get("n_collision_pairs", 0),
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res), flush=True)
    if geom:
        print("geometry:", geom, file=sys.stderr)


if __name__ == "__main__":
    main()
