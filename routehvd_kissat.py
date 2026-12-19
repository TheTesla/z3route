
import time
import z3
z3.set_param("parallel.enable", False)
z3.set_param("smt.threads", 1)
z3.set_param("sat.threads", 1)
z3.set_param("parallel.threads.max", 1)
z3.set_param("sat.minimize_lemmas", True)
z3.set_param("sat.core.minimize", True)
z3.set_param("sat.restart.fast", True)
z3.set_param("sat.gc.burst", True)
z3.set_param("sat.gc.initial", 500000)
z3.set_param("verbose", 0)

def bend_45(l, dr0, dr1):
    return dr1 == z3.If(l >= 0, z3.If(l == 0, dr0, dr0 + 1), dr0 - 1)

def segment(x0,y0, x1, y1, dr, l):
    labs = z3.If(l < 0, -l, l)
    return z3.If(dr==0, z3.And(x1 == x0, y1 == y0 + labs),
           z3.If(dr==1, z3.And(x1 == x0 + labs, y1 == y0 + labs),
           z3.If(dr==2, z3.And(x1 == x0 + labs, y1 == y0),
           z3.If(dr==3, z3.And(x1 == x0 + labs, y1 == y0 - labs),
           z3.If(dr==4, z3.And(x1 == x0, y1 == y0 - labs),
           z3.If(dr==5, z3.And(x1 == x0 - labs, y1 == y0 - labs),
           z3.If(dr==6, z3.And(x1 == x0 - labs, y1 == y0),
           z3.If(dr==7, z3.And(x1 == x0 - labs, y1 == y0 + labs),
           False))))))))

def check_collision_core(xa, ya, dra, la, xb, yb, drb, lb):
    xd = xb - xa; yd = yb - ya
    drd = (drb - dra)
    xt4 = z3.If((dra >> 2) & 1 == 1, -xd, xd)
    yt4 = z3.If((dra >> 2) & 1 == 1, -yd, yd)
    xt2 = z3.If((dra >> 1) & 1 == 1, -yt4, xt4)
    yt2 = z3.If((dra >> 1) & 1 == 1, xt4, yt4)
    xt = z3.If(dra & 1 == 1, xt2 - yt2, xt2)
    yt = z3.If(dra & 1 == 1, yt2 + xt2, yt2)
    lat = z3.If(dra & 1 == 1, 2 * la, la)
    lbt = z3.If(z3.And(dra & 1 == 1, drb & 1 == 1), 2 * lb, lb)
    collision = z3.If(drd==0, z3.If(xt == 0, z3.If(yt <= 0, lbt >= -yt, yt <= lat), False),
           z3.If(drd==1, z3.If(yt - xt >= 0, z3.If(yt - xt <= lat, z3.If(xt <= 0, lbt >= -xt , False), False), False),
           z3.If(drd==2, z3.If(yt >= 0, z3.If(yt <= lat, z3.If(xt <= 0, lbt >= -xt , False), False), False),
           z3.If(drd==3, z3.If(yt + xt >= 0, z3.If(yt + xt <= lat, z3.If(xt <= 0, lbt >= -xt , False), False), False),
           z3.If(drd==4, z3.If(xt == 0, z3.If(yt <= 0, False, yt <= lat + lbt), False),
           z3.If(drd==5, z3.If(yt - xt >= 0, z3.If(yt - xt <= lat, z3.If(xt >= 0, lbt >= xt , False), False), False),
           z3.If(drd==6, z3.If(yt >= 0, z3.If(yt <= lat, z3.If(xt >= 0, lbt >= xt , False), False), False),
           z3.If(drd==7, z3.If(yt + xt >= 0, z3.If(yt + xt <= lat, z3.If(xt >= 0, lbt >= xt , False), False), False),
           False))))))))
    return z3.Not(collision)

def check_collision(xa, ya, dra, la, xb, yb, drb, lb):
    lacabs = z3.If(la >= 0, la, -la)
    lbcabs = z3.If(lb >= 0, lb, -lb)
    return check_collision_core(xa, ya, dra, lacabs, xb, yb, drb, lbcabs)

def declare_trace(name, nbr_segments):
    return [[z3.BitVec(f"x_{name}_{s:02}",8),
              z3.BitVec(f"y_{name}_{s:02}",8),
              z3.BitVec(f"dr_{name}_{s:02}", 3),
              z3.BitVec(f"l_{name}_{s:02}",8)] for s in range(nbr_segments)]

def constraint_trace_endpoints(trace, start, end):
    return z3.And(trace[0][0] == start[0], trace[0][1] == start[1], trace[-1][0] == end[0], trace[-1][1] == end[1])

def constraint_coord_limit(traces, x_min, y_min, x_max, y_max):
    return z3.And([z3.And(p[d] >= lo, p[d] <= hi) for trace in traces for point in trace for d, lo, hi in ((0,x_min,x_max),(1,y_min,y_max)) for p in [point]])

def create_all_segment_constraints(traces):
     return [segment(trace[i][0], trace[i][1], trace[i+1][0], trace[i+1][1], trace[i][2], trace[i][3]) for trace in traces for i in range(len(trace)-1)]

def create_all_bend_constraints(traces):
    return [bend_45(trace[i][3], trace[i][2], trace[i+1][2]) for trace in traces for i in range(len(trace)-1)]

def create_all_collision_constraints(traces):
    return [check_collision(traces[ita][isa][0],traces[ita][isa][1],traces[ita][isa][2],traces[ita][isa][3],
                            traces[itb][isb][0],traces[itb][isb][1],traces[itb][isb][2],traces[itb][isb][3])
        for ita in range(len(traces)) for itb in range(ita,len(traces)) for isa in range(len(traces[ita])-1) for isb in range(len(traces[itb])-1) if ita != itb]

n = 5
names = ["VCC","SCL","SDA","MFP","GND","RST","ENA","ENB","ENC","END","ENE","ENF","ENG","ENH","ENI","ENJ","ENK","ENL"]
traces = [declare_trace(name, n) for name in names]
segment_constraints = create_all_segment_constraints(traces)
bend_constraints = create_all_bend_constraints(traces)
collision_constraints = create_all_collision_constraints(traces)
endpoint_constraints = [constraint_trace_endpoints(trace, [1, 2*(18-i)], [2*(10+i), 2*20]) for i, trace in enumerate(traces)]
coord_limit_constraints = constraint_coord_limit(traces, 0, 0, 70, 80)


import json, re, subprocess, sys

KISSAT = "/home/stefan/tools/kissat/kissat"  # v4.0.4, source: https://github.com/arminbiere/kissat
USE_AIG = False                            # no-aig CNF solved faster (1:45 vs 4:08)

chain = ['simplify', 'propagate-values', 'solve-eqs', 'bit-blast'] + (['aig'] if USE_AIG else []) + ['tseitin-cnf']
t2 = z3.Then(*chain)
print("pipeline:", " -> ".join(chain), flush=True)
t0 = time.perf_counter()
res = t2(z3.And(*bend_constraints, *segment_constraints, *endpoint_constraints,
                *collision_constraints, coord_limit_constraints))
g = res[0]
print(f"preprocessing: {time.perf_counter()-t0:6.1f} s, clauses: {len(g)}", flush=True)

# CNF export with var-name mapping (dimacs 'c' comments)
t0 = time.perf_counter()
s = z3.Solver()
for c in g:
    s.add(c)
d = s.dimacs()
with open('/tmp/problem_export.cnf', 'w') as f:
    f.write(d)
print(f"cnf export:    {time.perf_counter()-t0:6.1f} s", flush=True)

# external SAT solve
t0 = time.perf_counter()
p = subprocess.run([KISSAT, '/tmp/problem_export.cnf'], capture_output=True, text=True)
solve_t = time.perf_counter() - t0
out = p.stdout
status = "SATISFIABLE" if "SATISFIABLE" in out and "UNSATISFIABLE" not in out else "UNSATISFIABLE"
print(f"kissat solve:  {solve_t:6.1f} s  ->  {status}", flush=True)
if status == "UNSATISFIABLE":
    sys.exit(0)

# model recovery: constrain k! bools in a fresh z3 solver over the ORIGINAL constraints
vals = {}
for ln in out.split("\n"):
    if ln.startswith("v"):
        for tok in ln[1:].split():
            lit = int(tok)
            if lit:
                vals[abs(lit)] = lit > 0
mapping = {}
for m2 in re.finditer(r'^c (\d+) (\S+)$', d, re.M):
    mapping[int(m2.group(1))] = m2.group(2)
s2 = z3.Solver()
s2.add(*bend_constraints, *segment_constraints, *endpoint_constraints,
       *collision_constraints, coord_limit_constraints)
for idx, name in mapping.items():
    s2.add(z3.Bool(name) == vals.get(idx, False))
t0 = time.perf_counter()
r = s2.check()
print(f"z3 recovery:   {time.perf_counter()-t0:6.1f} s  ->  {r}", flush=True)
assert r == z3.sat
m = s2.model()
sol = {}
for name in names:
    for sidx in range(n):
        for coord, w in [("x", 8), ("y", 8), ("dr", 3), ("l", 8)]:
            v = z3.BitVec(f"{coord}_{name}_{sidx:02d}", w)
            sol[f"{coord}_{name}_{sidx:02d}"] = m.eval(v, model_completion=True).as_long()
with open('/tmp/traces_final.json', 'w') as f:
    json.dump(sol, f, indent=1)
print("traces written to /tmp/traces_final.json", flush=True)
for name in names:
    pts = [(sol[f"x_{name}_{i:02d}"], sol[f"y_{name}_{i:02d}"]) for i in range(n)]
    print(f"  {name}: {pts}", flush=True)
