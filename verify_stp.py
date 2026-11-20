
import re, json, z3, time
# parse define-fun lines
model = {}
pat = re.compile(r'\(define-fun \|?(\w+)\|? \(\) \(_ BitVec (\d+)\) (#b[01]+|#x[0-9a-fA-F]+)')
for ln in open('/tmp/stp_run2.log'):
    m = pat.search(ln)
    if m:
        name, w, lit = m.group(1), int(m.group(2)), m.group(3)
        val = int(lit[2:], 2) if lit.startswith('#b') else int(lit[2:], 16)
        model[name] = (val, w)
print("parsed vars:", len(model))
# rebuild z3 problem (same as notebook)
exec(open('/home/stefan/testing/z3route/routehvd_kissat.py').read().split("import json, re, subprocess, sys")[0].replace('z3.set_param("verbose", 1)','z3.set_param("verbose", 0)'))
s = z3.Solver()
s.add(*bend_constraints,*segment_constraints,*endpoint_constraints, *collision_constraints, coord_limit_constraints)
# fix all trace vars from STP model
for name in names:
    for sidx in range(n):
        for coord, w in [("x",8),("y",8),("dr",3),("l",8)]:
            key = f"{coord}_{name}_{sidx:02d}"
            val, w2 = model[key]
            v = z3.BitVec(key, w2)
            s.add(v == val)
t0 = time.perf_counter()
r = s.check()
print("z3 verification:", r, f"({time.perf_counter()-t0:.1f} s)")
