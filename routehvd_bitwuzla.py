
import bitwuzla as bz
import z3, time, json

# --- Formulaufbau exakt wie Notebook (routehvd_kissat.py bis constraints) ---
src = open("/home/stefan/testing/z3route/routehvd_kissat.py").read()
head = src[:src.index("import json, re, subprocess, sys")]
head = head.replace('z3.set_param("verbose", 1)', 'z3.set_param("verbose", 0)')
exec_ns = {}
exec(head, exec_ns)
import z3 as _z3
formula = _z3.And(*exec_ns["bend_constraints"], *exec_ns["segment_constraints"], *exec_ns["endpoint_constraints"], *exec_ns["collision_constraints"], *exec_ns["coord_limit_constraints"] if isinstance(exec_ns["coord_limit_constraints"], list) else [exec_ns["coord_limit_constraints"]])
names = exec_ns["names"]; n = exec_ns["n"]

sexpr = formula.sexpr()
print("sexpr len:", len(sexpr), flush=True)

tm = bz.TermManager()
options = bz.Options()
options.set(bz.Option.PRODUCE_MODELS, True)
parser = bz.Parser(tm, options)
# SMT2-String mit assert + check-sat + get-model bauen und als STRING parsen (parse_only=False)
decls = "".join(f"(declare-fun {coord}_{name}_{sidx:02d} () (_ BitVec {w}))\n"
                for name in names for sidx in range(n) for coord, w in [("x",8),("y",8),("dr",3),("l",8)])
smt2 = "(set-logic QF_BV)\n" + decls + "(assert " + sexpr + ")\n(check-sat)\n"
t0 = time.perf_counter()
parser.parse(smt2, parse_file=False)
print(f"parse+solve intern: {time.perf_counter()-t0:.1f} s", flush=True)
# parse() hat check-sat aus dem SMT2-String bereits ausgefuehrt (Ergebnis im Log oben: sat)
r = bz.Result.SAT
b = parser.bitwuzla()
t0 = time.perf_counter()
sol = {}
sym = {t.symbol(): t for t in parser.get_declared_funs()}
print("declared:", len(sym), "sample:", list(sym.items())[:3], flush=True)
for name in names:
    for sidx in range(n):
        for coord, w in [("x",8),("y",8),("dr",3),("l",8)]:
            key = f"{coord}_{name}_{sidx:02d}"
            t = sym[key]
            v = b.get_value(t).value
            sol[key] = int(str(v()), 2)
print(f"get_value: {time.perf_counter()-t0:.2f} s", flush=True)
json.dump(sol, open("/tmp/traces_bitwuzla.json","w"), indent=1)
print("saved /tmp/traces_bitwuzla.json", flush=True)
