
import bitwuzla as bz
import time, json, sys

T_START = time.perf_counter()
sat_solver = sys.argv[1] if len(sys.argv) > 1 else None
rw_level = sys.argv[2] if len(sys.argv) > 2 else None

# z3-Formel aufbauen
src = open("/home/stefan/testing/z3route/routehvd_kissat.py").read()
head = src[:src.index("import json, re, subprocess, sys")]
head = head.replace('z3.set_param("verbose", 1)', 'z3.set_param("verbose", 0)')
ns = {}
exec(head, ns)
z3 = ns["z3"]
formula = z3.And(*ns["bend_constraints"], *ns["segment_constraints"], *ns["endpoint_constraints"],
                 *ns["collision_constraints"], ns["coord_limit_constraints"])
names = ns["names"]; n = ns["n"]

tm = bz.TermManager()
options = bz.Options()
options.set(bz.Option.PRODUCE_MODELS, True)
if sat_solver:
    options.set(bz.Option.SAT_SOLVER, sat_solver)
if rw_level:
    options.set(bz.Option.REWRITE_LEVEL, int(rw_level))

parser = bz.Parser(tm, options)
T_GLOBAL = time.perf_counter()
t0 = time.perf_counter()
decls = "".join(f"(declare-fun {coord}_{name}_{sidx:02d} () (_ BitVec {w}))\n"
                for name in names for sidx in range(n) for coord, w in [("x",8),("y",8),("dr",3),("l",8)])
smt2 = "(set-logic QF_BV)\n" + decls + "(assert " + formula.sexpr() + ")\n(check-sat)\n"
print(f"sexpr: {time.perf_counter()-t0:.1f} s", flush=True)
parser.parse(smt2, parse_file=False)
b = parser.bitwuzla()
# check_sat liefert bereits gecachtes Ergebnis (parse hat es ausgefuehrt)
t0 = time.perf_counter()
r = b.check_sat()
print(f"RESULT sat_solver={sat_solver} rw={rw_level}: {r}; check={time.perf_counter()-t0:.1f}s total={time.perf_counter()-T_START:.1f}s", flush=True)
if r == bz.Result.SAT:
    sym = {t.symbol(): t for t in parser.get_declared_funs()}
    sol = {f"{coord}_{name}_{sidx:02d}": int(b.get_value(sym[f"{coord}_{name}_{sidx:02d}"]).value(), 2)
           for name in names for sidx in range(n) for coord, w in [("x",8),("y",8),("dr",3),("l",8)]}
    json.dump(sol, open(f"/tmp/traces_bz_{sat_solver or 'default'}_{rw_level or 'd'}.json","w"), indent=1)
    print("saved", flush=True)
