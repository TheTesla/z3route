"""Direct P2 soundness test on a tiny random formula vs brute force."""
import sys, os, itertools, random
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from preprocess import Preprocessor


def lit_val(lit, m):
    v = m.get(abs(lit), False)
    return v if lit > 0 else not v


def sat_by_brute(clauses, nvars):
    models = []
    for bits in itertools.product([False, True], repeat=nvars):
        m = {i + 1: bits[i] for i in range(nvars)}
        if all(any(lit_val(l, m) for l in cl) for cl in clauses):
            models.append(m)
    return models


class FakeCNF:
    T = 1
    F = -1
    nvars = 0
    clauses = []


random.seed(42)
bad = 0
for trial in range(300):
    nvars = random.randint(4, 7)
    ncl = random.randint(6, 14)
    clauses = []
    for _ in range(ncl):
        w = random.randint(1, 3)
        vs = random.sample(range(1, nvars + 1), min(w, nvars))
        clauses.append([v if random.random() < 0.5 else -v for v in vs])
    cnf = FakeCNF()
    cnf.clauses = clauses
    cnf.nvars = nvars
    pp = Preprocessor(cnf, [], verbose=False)
    pp._protected = set()
    cls, assign = pp.propagate_units([list(c) for c in clauses])
    if not cls:  # empty clause -> UNSAT
        cls_final, _ = pp.eliminate_vars(cls)
        continue
    cls2, nelim = pp.eliminate_vars(cls)
    # empty clause in cls2 (or in cls) means UNSAT
    has_empty = any(len(c) == 0 for c in cls2)
    if has_empty:
        print("trial", trial, "P1/P2 derived empty clause -> UNSAT (correct)" )
        continue
    # compare SAT/UNSAT by brute force on both
    m1 = sat_by_brute(clauses, nvars)
    m2 = sat_by_brute([c for c in cls2 if c], nvars)
    ok = (len(m1) == 0) == (len(m2) == 0)
    if len(m2) > 0 and len(m1) == 0:
        ok = False
    if not ok:
        bad += 1
        print("MISMATCH trial", trial)
        print(" orig:", clauses, "sat:", len(m1) > 0)
        print(" pp  :", cls2, "sat:", len(m2) > 0)
        if bad > 3:
            break
print("mismatches:", bad, "/300")
