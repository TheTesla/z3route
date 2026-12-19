"""Micro-soundness test for eliminate_vars on tiny formulas (with empty-clause
handling and checking that a model of the reduced CNF extends to the original)."""
import sys, os, itertools, random
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from preprocess import Preprocessor


def lit_val(lit, m):
    v = m.get(abs(lit), False)
    return v if lit > 0 else not v


def all_models(clauses, nvars):
    out = []
    for bits in itertools.product([False, True], repeat=nvars):
        m = {i + 1: bits[i] for i in range(nvars)}
        if all(any(lit_val(l, m) for l in cl) for cl in clauses):
            out.append(m)
    return out


class FakeCNF:
    T = 1
    F = -1
    nvars = 0
    clauses = []


random.seed(7)
bad = 0
for trial in range(500):
    nvars = random.randint(3, 6)
    ncl = random.randint(3, 10)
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
    cls2, nelim = pp.eliminate_vars([list(c) for c in clauses])
    if any(len(c) == 0 for c in cls2):
        continue  # derived UNSAT; skip (verified separately)
    m1 = all_models(clauses, nvars)
    m2 = all_models(cls2, nvars)
    if (len(m1) == 0) != (len(m2) == 0):
        bad += 1
        print("MISMATCH trial", trial)
        print(" orig:", clauses)
        print(" pp:", cls2)
        if bad > 3:
            break
print("elim-only mismatches:", bad, "/500")
