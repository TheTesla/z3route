# Polygon routing on the 45-degree trace model

**Kurzfassung (DE):** Jede Leiterbahn ist ein geschlossenes Polygon, dessen
Fläche Kupfer ist. Pads liegen beweisbar innen (Even-Odd-Raycasting), dürfen
also in beliebiger Zahl an einer Bahn hängen — damit sind Verzweigungen,
variable Breiten und ganze Masseflächen modelliert, ohne zusätzliche Mechanik.
Inseln (Löcher) erlauben Masseflächen mit mehreren Strompfaden, Layer erlauben
Kreuzungen, Vias verbinden Layer, Pin-Klassen erlauben das Vertauschen
gleichartiger Pins. Jedes SAT-Ergebnis wird von einem unabhängigen
Python-Prüfer (`verify`) nachgerechnet; ohne diesen Prüfer zählt ein SAT nicht.

**Summary (EN):** every net is one closed polygon whose area is copper; pads are
points that must be provably inside it, so any number of pads per net, branches
anywhere, variable width and full ground pours come for free. Islands give
manifold pours with several current paths, layers allow crossings, vias join
layers, pin classes allow swapping equal pins. Every SAT result is re-checked by
an independent Python verifier; without that gate a SAT does not count.

---

## 1. Why this model

The earlier models route *centerlines*: a trace is a chain of 45-degree steps
between two endpoints, and two traces collide when their chains collide. The
width is a global constant and a branch is not expressible at all (a chain has
one start and one end).

Making the *polygon* the trace removes all three limits at once, and it removes
the hardest constraint of all: the copper of one net never has to be checked
against itself, only the boundary does. Consequences:

| requirement | how it falls out |
|---|---|
| arbitrary number of pads per net | pads are just points that must test inside |
| branch at an arbitrary place | the contour narrows to a neck and widens again |
| variable width | the local polygon thickness, no variable needed |
| whole ground plane | one large polygon around many pads |
| pour with several current paths | islands cut the plane into paths |
| crossing of two nets | different layers |
| connect layers | a via = pad on >= 2 layers |
| 74HC00 / multi op-amp | pin class, the solver picks the permutation |

The price is formula size (see §7) and a much larger per-net search space, so
the model is only worth it because the *expressible* solution set is what PCB
routing actually needs.

## 2. Geometry

Fixed trace model (unchanged from `routehvd.ipynb`, only reinterpreted):

* contour points `p_0 .. p_{n-1}`, closed (`p_n = p_0` by wraparound)
* per edge a direction `dr_k in 0..7` (up, up-right, right, ... — 45 degree steps)
* per edge a signed length `l_k in [-l_max, -1] u [1, l_max]`; `|l_k|` is the step
* bend law `dr_{k+1} = dr_k + 1` for `l_k > 0`, `dr_k - 1` for `l_k < 0`

Edges are therefore always on the integer lattice and always at 0, 45 or 90
degrees. Closure is a *consequence* of the equations, not a separate constraint.

**Bend balance.** Every left turn is +45 degrees, so a closed contour needs
`P - M = 8` with `P` left and `M` right turns. That gives the hard floors used
by every instance: `n_seg = 8` is convex only, concavity needs `n_seg >= 10`, a
spur costs about 6 extra edges, a pour with islands needs both. `n_seg` is even
and >= 8, enforced by `Problem.__init__`.

## 3. Constraints

One net = one *outer* contour plus `holes` *island* contours (same machinery,
own name tag `i#h`). Copper is the even-odd area of the contours.

1. **step equations** per edge: `p_{k+1} = p_k + |l_k| * dir(dr_k)`
2. **bend law** to the next edge, with wraparound
3. **board limits** on every point
4. **self-intersection**: all non-adjacent edge pairs of a contour are disjoint
   — Stefan's `check_collision_core` used as an exact segment test, touching
   counts as collision, so a pinch (width 0) is rejected
5. **contour pairs of one net** are disjoint (outer vs island, island vs island)
6. **island containment**: island vertex 0 is inside the outer contour (with 5
   no edge crossings, one inside point implies full containment)
7. **other nets**: all edge pairs of nets that share a layer are disjoint
8. **pads strictly inside own copper**: even-odd ray casting for the pad centre
   and 8 ring points at `r+1`, so no boundary edge can run through the pad
9. **pads outside foreign copper** on shared layers (also catches nesting)
10. **vias apart**: two vias of different nets on a shared layer keep a
    Chebyshev distance of `r_a + r_b + 1`
11. **pin classes**: a slot may reference a class; a selection variable picks a
    member and all users of a class must pick different members

All arithmetic is integer BitVec. Nothing is multiplied except `|l_k| * dir`
(a multiplication by 0, 1 or -1). Point-in-polygon needs no division because
every slope is 0, +-1 or infinite, so the classic PNPOLY
`(xj-xi)*(py-yi)/(yj-yi)` collapses to an addition.

## 4. Why a SAT answer is trustworthy

`verify()` re-implements every property in plain Python, without z3:

* closure (step sum = 0), step/direction consistency, +-45 bends
* board limits, adjacent doubling back, self intersection **and** self touch
  (exact integer orientation tests, touching counts)
* island containment, island/outer crossing, cross-net crossing on shared layers
* pads: full rasterisation of the pad square against the even-odd copper test,
  coverage percent per pad, no pad in foreign copper, via distance
* metrics: copper area (outer minus islands), narrowest neck, widest spot,
  pad coverage

The formula and the check share no code, so a bug has to appear twice. Any SAT
without a green `verify` is not reported as a solution.

## 5. Use

```
python polyroute.py demo                       # smallest legal contour, solved + verified
python polyroute.py export /tmp/x.smt2 --nets 5 --seg 10 [--holes 1 --layers 2 --groups 0,0,1]
python polyroute.py verify 5 10 /tmp/model.txt

python instances.py /tmp/inst                  # all demo instances as JSON
python bench_polyroute.py plan /tmp/plan.json default
python bench_polyroute.py run  /tmp/plan.json /tmp/bench --workers 12
python plot_poly.py layout /tmp/inst/branch.json /tmp/model.txt /tmp/branch.svg
python plot_poly.py perf   /tmp/bench/results.json /tmp/perf.svg
```

Two formula backends share one geometry layer: `Z3Builder` (readable, used by
the tests and for cross-checking) and `TextBuilder` (direct SMT-LIB2 text).
The text backend builds 18 nets x 10 edges in ~11 s; the z3-sexpr route needed
~17 min for a comparable instance in an earlier variant.

## 6. Tests

`python -m unittest -v test_polyroute.py`

* both predicates against brute force (segment intersection over 5000 random
  lattice pairs, ray casting over an 11x11 grid against exact `Fraction` PNPOLY)
* the two backends must agree on satisfiability; declared variables must match
  the builder; illegal `n_seg` and pads off the board must raise
* solved instances: single net, two nets, branch (3 pads), pour (5 pads),
  island, pad radius, layers, via spacing, pin swap, grouping — each solved
  **and** verified
* the verifier must reject outside pads, open contours, wrong bends, cross-net
  touch, islands outside the outer contour and pads inside an island

The segment predicate was also checked by integer simulation over the full
small case space (1 537 600 cases, 0 mismatches, `%80%`/.hermes scratch
`core_int_semantics.py`). It replaced Stefan's `check_collision_core`, which is
inexact for zero-width segments (21 % mismatch, and it misses the touch when two
segments start at the same point in opposite directions) — for the centerline
model that was harmless, for the contour it is not.

## 7. Cost and limits

Measured (see `BENCH_POLY.md`): on the easiest geometry a net costs ~4–17 s and
two nets ~4 min with STP; the centerline model needs 0.0–0.1 s for the same
board. The collision matrix dominates — `N * C(n_seg,2)` inside nets plus
`C(N,2) * n_seg^2` between them, against `C(N,2) * 25` for the 5-segment
centerline model — and at 18 nets x 10 edges the SMT2 text alone is 769 MB.
Grouping removes the cross-group square term (3 groups: 15 300 → 4 500 inter
checks, 769 MB → 296 MB) but does not make the instance solvable.

Hard floors that bite earlier than any solver: `n_seg >= 10` for anything
concave, and a pad pitch of at least 3 units (pad radius + 1 probe ring on each
side), otherwise instances are UNSAT for pure geometry reasons.

Not modelled yet, in rough order of practical importance: minimum width and
minimum clearance as *constraints* (currently only measured), pad shapes other
than squares with a radius, thermal relief, solder mask, drill/via rules,
impedance, and net ordering. `n_seg` per net is global today; per-net segment
counts are the obvious next step, then the grouping hierarchy the user asked
for — nets in one super-polygon are only checked inside the group and between
groups.

## 8. File map

| file | purpose |
|---|---|
| `polyroute.py` | model, verifier, JSON instances, CLI |
| `test_polyroute.py` | test suite |
| `bench_polyroute.py` | parallel benchmark harness (trace vs polygon, STP/z3/kissat/bitwuzla) |
| `instances.py` | reproducible demo instances |
| `plot_poly.py` | SVG rendering of layouts and performance charts |
| `BENCH_POLY.md` | measured results |
| `routehvd.ipynb`, `routehvd_stp.py` | the original centerline model (baseline) |
| `routecontour2.py`, `routecontour3.py` | earlier contour variants (v3 = multiplication-free core) |
