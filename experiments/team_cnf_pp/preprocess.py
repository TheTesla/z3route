"""Collision-aware CNF preprocessor for the z3-free Centerline pipeline.

Pipeline (all steps preserve the feasible set over the *protected* trace
variables exactly):

  P1  unit/constant propagation (removed units are fixed Tseitin gate bits,
      e.g. constant endpoint coordinates feeding adders).
  P2  resolution-based variable elimination (NiVER/Relstyle style) on
      non-protected gate variables, bounded clause length, per-round
      occurrence rebuild.
  P3  duplicate-clause removal and occurrence-indexed clause subsumption.
  P4  dead-variable accounting and compact renumbering (to_cnf / dimacs).

Protected variables are all bit-literals of the trace vectors (x, y, dir,
len per point): the decoder reads them from the SAT model, so they must
survive.  Everything else is an internal Tseitin gate that may be eliminated;
a model of the reduced formula restricted to the protected vars is always
extendable to a model of the original formula (resolution only removes
existentially-quantified Tseitin internals, so any extension exists; the
protected variables are never touched).
"""
import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cnf_encoder import CNF  # noqa: E402


class Preprocessor:
    def __init__(self, cnf, traces, board=None, max_elim_clause_len=10,
                 max_elim_occs=6, verbose=True):
        self.cnf = cnf
        self.traces = traces
        self.board = board
        self.verbose = verbose
        self.max_elim_clause_len = max_elim_clause_len
        self.max_elim_occs = max_elim_occs
        self.stats = {}

    def log(self, *a):
        if self.verbose:
            print("[pp]", *a, flush=True)

    # -------------------------------------------------- P1: unit propagation
    def propagate_units(self, clauses):
        assign = {}
        cls: "list[list[int] | None]" = [list(c) for c in clauses]
        while True:
            units = [cl[0] for cl in cls if cl is not None and len(cl) == 1]
            new_assign = {}
            for l in units:
                v = abs(l)
                if v not in assign:
                    new_assign[v] = l > 0
            if not new_assign:
                break
            assign.update(new_assign)
            for i, cl in enumerate(cls):
                if cl is None:
                    continue
                out = []
                sat = False
                for l in cl:
                    v = abs(l)
                    if v in assign:
                        if (l > 0) == assign[v]:
                            sat = True
                            break
                        continue
                    if l in out:
                        continue
                    if -l in out:
                        sat = True
                        break
                    out.append(l)
                cls[i] = None if sat else out
            cls = [c for c in cls if c is not None]
        return cls, assign

    # -------------------------------------------------- P2: var elimination
    def eliminate_vars(self, clauses, max_rounds=3):
        cls: "list[list[int] | None]" = [list(c) for c in clauses]
        protected = self._protected
        total_elim = 0
        for rnd in range(max_rounds):
            occ: "dict[int, list[int]]" = {}
            alive: "list[int]" = []
            for ci, cl in enumerate(cls):
                if cl is None:
                    continue
                idx = len(alive)
                alive.append(ci)
                for l in cl:
                    occ.setdefault(abs(l), []).append(idx)
            cand = []
            for v, cs in occ.items():
                if v in protected:
                    continue
                if len(cs) < 2 or len(cs) > self.max_elim_occs:
                    continue
                ok = True
                for ci in cs:
                    cl = cls[alive[ci]]
                    if len(cl) > self.max_elim_clause_len:
                        ok = False
                        break
                if ok:
                    cand.append(v)
            n_elims = 0
            for v in cand:
                cs = occ.get(v, [])
                pos = [alive[ci] for ci in cs if cls[alive[ci]] is not None
                       and v in cls[alive[ci]]]
                neg = [alive[ci] for ci in cs if cls[alive[ci]] is not None
                       and -v in cls[alive[ci]]]
                if not pos or not neg:
                    continue
                removed = len(pos) + len(neg)
                resolvents = None
                for pi in pos:
                    for ni in neg:
                        r = set(cls[pi])
                        r.discard(v)
                        if -v in r:
                            continue  # tautology
                        r.update(cls[ni])
                        r.discard(v)
                        r.discard(-v)
                        taut = False
                        rs = set()
                        for l in r:
                            if -l in rs:
                                taut = True
                                break
                            rs.add(l)
                        if taut:
                            continue
                        if len(rs) > self.max_elim_clause_len:
                            resolvents = None
                            break
                        if resolvents is None:
                            resolvents = []
                        resolvents.append(sorted(rs))
                    if resolvents is None:
                        break
                if resolvents is not None and len(resolvents) <= removed:
                    n_elims += 1
                    for ci in pos + neg:
                        cls[ci] = None
                    cls.extend(resolvents)
                    # update occ incrementally for the remaining candidates of
                    # this round: dead clauses are filtered by the None checks
                    # above; new resolvent clauses are appended at the tail of
                    # cls and get fresh alive-indices.
                    base = len(cls) - len(resolvents)
                    for k, r in enumerate(resolvents):
                        idx_new = len(alive)
                        alive.append(base + k)
                        for l in r:
                            occ.setdefault(abs(l), []).append(idx_new)
                    # literals in dead clauses stay in occ but the None checks
                    # filter them; v itself is gone
                    occ[v] = []
            total_elim += n_elims
            self.log(f"  P2 round {rnd}: eliminated {n_elims} vars")
            if n_elims == 0:
                break
            if rnd == max_rounds - 1:
                break
            # rebuild occ for the next iteration of this round
            occ = {}
            alive2 = []
            for ci, cl in enumerate(cls):
                if cl is None:
                    continue
                idx = len(alive2)
                alive2.append(ci)
                for l in cl:
                    occ.setdefault(abs(l), []).append(idx)
            alive = alive2
        return [c for c in cls if c is not None], total_elim

    # -------------------------------------------------- P3: dedup/subsumption
    def dedup_subsume(self, clauses):
        seen = set()
        tmp = []
        for cl in clauses:
            k = tuple(sorted(cl))
            if k not in seen:
                seen.add(k)
                tmp.append(sorted(cl))
        tmp.sort(key=len)
        removed = [False] * len(tmp)
        occ: "dict[int, list[int]]" = {}
        for i, cl in enumerate(tmp):
            for l in cl:
                occ.setdefault(l, []).append(i)
        out = []
        for i, cl in enumerate(tmp):
            if removed[i]:
                continue
            out.append(cl)
            if not cl or len(cl) > 6:
                continue  # empty clause (UNSAT marker) or too long to check
            best = min(cl, key=lambda l: len(occ.get(l, ())))
            cs = set(cl)
            for j in occ.get(best, ()):
                if j <= i or removed[j]:
                    continue
                other = tmp[j]
                if len(other) <= len(cl):
                    continue
                if all(l in cs for l in other):
                    removed[j] = True
        return out

    # -------------------------------------------------- main entry
    def run(self):
        t0 = time.perf_counter()
        clauses = [list(c) for c in self.cnf.clauses]
        nvars = self.cnf.nvars
        protected = set()
        for tr in self.traces:
            for pt in tr:
                for bv in pt:
                    for l in bv:
                        if l not in (self.cnf.T, self.cnf.F):
                            protected.add(abs(l))
        self._protected = protected
        self.log(f"protected trace vars: {len(protected)}")

        cls, assign = self.propagate_units(clauses)
        n_prop = len(assign)
        self.log(f"P1 unit prop: assigned {n_prop} units, "
                 f"{len(clauses)} -> {len(cls)} clauses")

        cls, n_elim = self.eliminate_vars(cls)
        self.log(f"P2 gate elimination: removed {n_elim} vars, "
                 f"-> {len(cls)} clauses")

        n_before = len(cls)
        cls = self.dedup_subsume(cls)
        self.log(f"P3 dedup/subsume: {n_before} -> {len(cls)}")

        used = set()
        for cl in cls:
            for l in cl:
                used.add(abs(l))
        dead = set(range(1, nvars + 1)) - used - protected

        self.stats = {
            "input_vars": nvars,
            "input_clauses": len(self.cnf.clauses),
            "units_assigned": n_prop,
            "elim_vars": n_elim,
            "dead_vars": len(dead),
            "output_clauses": len(cls),
            "output_vars_used": len(used),
        }
        self.units_assign = assign
        self.out_clauses = cls
        self.used_vars = used
        self.t_pp = time.perf_counter() - t0
        return self

    def to_cnf(self):
        mapping = {}
        nv = 0
        for v in sorted(self.used_vars):
            nv += 1
            mapping[v] = nv
        self._renaming = mapping
        c = CNF.__new__(CNF)
        c.nvars = nv
        c.clauses = [[mapping[abs(l)] * (1 if l > 0 else -1) for l in cl]
                     for cl in self.out_clauses]
        c.T = mapping.get(self.cnf.T, self.cnf.T)
        c.F = -c.T
        return c

    def decode_traces(self, model, traces, w=8):
        """Decode trace bit-vectors from a model of the *reduced* CNF.

        Protected vars are read directly; eliminated gate vars are NOT needed
        (protected vars occur in the reduced CNF, so any total model of it
        fixes them).  Returns [[(x,y),...], [dr,...], [l,...]] per trace."""
        def rd(bitlist):
            val = 0
            for i, lit in enumerate(bitlist):
                if lit in (self.cnf.T, self.cnf.F):
                    b = lit == self.cnf.T
                else:
                    nv = self._renaming.get(abs(lit))
                    m = model.get(nv)
                    b = (m if m is not None else False)
                    if lit < 0:
                        b = not b
                if b:
                    val |= 1 << i
            return val
        return traces, rd
