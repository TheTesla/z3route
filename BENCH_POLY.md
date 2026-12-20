# Benchmark: polygon model vs centerline model

**Kurzfassung (DE):** Gemessen wird auf zwei Board-Familien mit denselben Pads
für beide Modelle: dem *Fan-out* aus `routehvd.ipynb` und einem *Bus* aus
parallelen Bändern. Der Fan-out ist ab zwei Netzen für Kupfer-Polygone kaum
lösbar, weil die Pads im Notebook nur 2 Einheiten auseinanderliegen (der Ring um
ein Pad braucht schon 1) — mit Pitch 4 löst er noch, ist aber geometrisch eng.
Der Bus ist das leichteste überhaupt denkbare Problem und zeigt den reinen
Mehrpreis. Ergebnis: der Centerline-Antrag ist auf dem Bus praktisch instantan
(0,0–0,1 s), das Polygon-Modell braucht 4–17 s pro Netz und rund 4 Minuten für
zwei Netze. Es ist derzeit **2–3 Größenordnungen teurer**, dafür kann nur es
Breiten, Pads innen, Verzweigungen und ganze Flächen ausdrücken. Jedes
Polygon-SAT ist python-verifiziert; ohne Verifikation zählt kein Ergebnis.

## 1. What is compared

| family | model | width | pads inside | branches | pours | self-check |
|---|---|---|---|---|---|---|
| `trace` | centerline chain, 5 segments, endpoints fixed (`routehvd_stp.py`) | global constant, not modelled | no (the chain ends *on* the pad) | no | no | none |
| `poly` | closed copper polygon, `n_seg` edges, pads strictly inside | local thickness | yes | yes | yes | all non-adjacent edge pairs |

The centerline model is the project's own baseline, not a strawman: it solves
18 traces in 143 s with STP. It simply cannot express the four right-hand
columns.

## 2. Method

* 8-bit coordinates, identical pad coordinates for both families.
* build (`build_s`, formula to SMT2) and solve (`solve_s`, solver call only) are
  measured separately; build time is never reported as solve time.
* every polygon SAT is re-checked by `polyroute.verify()`; a failing check is
  kept as `sat_bad` and never counted.
* `timeout` / `error` are reported as "no answer", never as slow-but-solved.
* 4–5 workers on 16 threads: **coarse comparison, cross-contaminated timings**.
* solvers: STP 2.4.1, Kissat 4.0.4 (status only, model recovered via STP),
  Bitwuzla 0.10, z3 4.16.

Two layout families:

* **fan-out** (`ported`): net *i* from `(1, 4·(18−i))` to `(4·(10+i), 80)` —
  the notebook's connector-to-chip problem, pitch widened from 2 to 4 because a
  copper ring of 1 around every pad does not fit into a 2-unit pitch.
* **bus**: net *i* from `(1, 8·i)` to `(40, 8·i)`, parallel straight bands.

## 3. Baseline: centerline model (fan-out, pitch 4)

All SAT, no verification needed (endpoints are fixed by construction).

| N | STP | Kissat | Bitwuzla | z3 |
|---|---|---|---|---|
| 5 | **5.5 s** | 36.6 s | 35.1 s | 94.8 s |
| 10 | **63.6 s** | 76.2 s | 171.3 s | 404.2 s |

STP is the best solver by 6–7×.

## 4. Polygon model, fan-out

| N | n_seg | STP | result |
|---|---|---|---|
| 1 | 8 / 10 / 12 / 16 | 1.8 / 1.1 / 4.4 / 21.7 s | SAT, all verified |
| 2 | 8 | 153.9 s | **UNSAT** (pitch 4) |
| 2 | 10 / 12 / 16 | > 600 s | timeout |
| 3 | 18 (pitch 6) | **1.8 s** | **UNSAT, confirmed by z3 (2.3 s) and kissat (9.9 s)** |

The 2-net UNSAT is geometric, not a solver failure: neighbouring pads are 4
apart, each net needs a ring of 1 around its pad, so the two copper areas have 2
units to interleave — and both nets converge to the *same* y at the chip side,
so convex octagons must overlap. The 3-net case at pitch 6 shows the same
mechanism with more room but the same convergence: an 18-segment contour per net
does not help, because the conflict is at the chip edge, not in the freedom of
the contour.

Note the non-monotonicity at N=1: n_seg 10 beats n_seg 8 (1.1 s vs 1.8 s), n_seg
16 is 20× slower than n_seg 8. More edges buy freedom but grow the formula — the
sweet spot is instance dependent and must be searched.

## 5. Polygon model, bus (the low-water mark)

Centerline on the same bus layout: **0.0–0.1 s for every N from 1 to 5**.

| N | n_seg 8 | 10 | 12 | 16 | 18 | 28 |
|---|---|---|---|---|---|---|
| 1 | **0.3 s ✓** | 6.0 s ✓ | 16.7 s ✓ | 10.0 s ✓ | 5.7 s ✓ | 6.3 s ✓ |
| 2 | **5.4 s ✓** | 20.5 s ✓ | 55.1 s ✓ | 130.6 s ✓ | — | — |
| 3 | **49.5 s ✓** | 78.6 s ✓ | > 420 s | > 420 s | > 900 s | — |
| 5 | **105.0 s ✓** | > 600 s | — | — | — | — |
| 18 | **1434.7 s ✓** | UNSAT | UNSAT | UNSAT | UNSAT | UNSAT |

**The 18-net no-channel sweep — INVALIDATED.** The first sweep (10–24 edges,
all "UNSAT" in 104–399 s, formulas 1.2–7.0 GB) ran on 8-bit coordinates while
the board reaches y=144: overflow, not geometry. z3 confirmed unsat on the same
broken file (57 s), which only proves both solvers agree on a broken formula.
The sweep was re-run at 16 bit but aborted by the OOM killer (7 parallel STP
processes at 1.2–7 GB each exceed 38 GB); it is being re-run sequentially.

**Why the raycast is expensive (micro-benchmarked):** one
`edge_crosses_ray` bit-blasts to **3693 clauses** — per pad and per contour
edge. The corner equality pair is **16 clauses**. A single pad containment
test over 12 edges is ~45k clauses; a corner pin is 16. The cost is not the
XOR chain but the *arithmetic inside every edge test*: each ray cast computes
the crossing x (`pye - y0e` offset + two conditional adders over 2W bits) and
a signed comparison per edge, plus sign extensions to 2W for all operands.
`seg_collision_free` shares this structure (that is why inter-net checks
dominate at 18 nets), but the pad tests hit the *search* directly: every
CDCL decision on contour vertices re-derives the crossing arithmetic. The
corner pin removes the arithmetic from the pad constraint entirely — the
remaining cost lives only in the bend/collision core.

**Korrektur zum Raycast (Stefan, 2026-12-20):** Das Raycast-Konzept ist
trivial — **ein Strahlsegment pro Pad** (vom Pad nach außen) und der
Schnitt mit jeder Konturkante ist ein Segment/Segment-Test. Die teure
`signed x_cross`-Arithmetik oben ist nur unsere bisherige Formulierung von
`edge_crosses_ray`, nicht die Idee. Mit einem konstanten Strahl (halbzahlige
x-Linie `2·px+1` in verdoppelten Koordinaten gegen ganzzahlige Konturkanten)
lässt sich der Schnitt direkt über den SA9-Paar-Test (`seg_collision_free`,
negiert) formulieren; die Parität bleibt XOR über die Kanten. Mikrobench:
eine Pad-Kante braucht mit dem bisherigen `edge_crosses_ray` 573 Variablen /
2.819 CNF-Klauseln, mit SA9-Konstantstrahl 366 Variablen / 1.903 Klauseln
(je `simplify → bit-blast → tseitin-cnf`, W=8, ein Kantenpaar). Der
Halbzahlig-Versatz vermeidet die Doppelzählung an Ecken/kollinearen Kanten,
die SA9 als „berührt = Kollision" sonst liefert. Die alten 3693-Klauseln
sind also ein Implementierungs-, kein Raycast-Problem.

**Monotonicity (Stefan):** more edges must reach at least what fewer edges
reach. The formal construction is subtle — a "bulge" that adds 2 edges while
preserving the bend law and closure does not exist locally on a straight run
(a (l−1, dr), (1, dr+1), (1, dr) splice displaces the rest of the contour and
needs a compensating turn later) — but empirically the 2-net bus at seg 12 is
SAT (349 s) where seg 10 was SAT too, and no SAT-at-n/UNSAT-at-n+2 pair has
ever been observed on *verified* runs. All UNSAT claims in this file should be
read with the overflow caveat until re-measured at the correct width.

Pair probes (2 nets, no channels, pitch p): p=8 seg 10 SAT 87 s, seg 12/16
unknown at 240 s; p=12 seg 12 SAT 50 s; p=16 seg 12 SAT 137.5 s. The 2-net
board tops out at y≈16, so these were never overflow-affected.

**Search-instability is real and must not be read as geometry.** The same
2-net instance (horizontal pads, pitch 6, seg 10) ran 47.5 s SAT once and
`unknown` with three different seeds on another day; pitch 8 stalls where
pitch 6 and 10 solve; the via constraint itself is exonerated (2 via nets with
the constraint: SAT in 30 s; two single-layer nets without any via clause:
unknown). Consequence: no claim of "UNSAT" from a single `unknown`, and the
deterministic via-spacing test uses channels (1.2 s class) while the free-form
variant is only smoke-checked (sat or unknown, never unsat).

At 5 nets the same inversion appears as at 3: 8 edges solve in 105 s, 10 edges do
not fit the window. Every listed SAT is python-verified; every net reports pad
coverage 1.0.

**Single net: 18 and 28 edges are fine** (5.7 s and 6.3 s, both verified; copper
area 554 and 634 against 784 at 8 edges — more edges hug the pads tighter
instead of bulging out). The dead zone only starts at two or more nets, where the
inter-net matrix adds `C(N,2)*n_seg^2` terms. Note the 1-net row is not
monotone: 12 edges (16.7 s) is the local worst case, 28 edges is faster again.

**18 nets, 8 edges: SAT in 1434.7 s (24 min), 752 MB formula, build 4.0 s,
verified with pad coverage 1.0 on all 18 nets.** That is the notebook's own
18-net board, routed as copper polygons with the pads inside — the instance the
centerline baseline solves in 143 s. The polygon model therefore costs a factor
of ~10 on this board, not the two to three orders of magnitude that the earlier
encoding suggested.

With per-net channels (see below), the same board drops to 42.3 s at 8 edges and
**~21 s at 12 edges** (verified, artefacts `results/bus18_s12.*`).

**Caveat on the channel numbers, per Stefan's correction:** with 8 edges inside
a channel the solver effectively draws a rectangle with clipped corners — the
channel dictates the shape and the 45-degree freedom, the whole point of the
model, is gone. Channels are a *benchmark bound* (how fast the model gets when
the topology is already decided), not a routing result. The un-channelled runs
above are the honest ones; the 12-edge channel run is the first where the solver
still has to find a concave shape, and even there the freedom is severely
limited. The right use of channels is hierarchical: as an *outer* decomposition
after an un-channelled route has decided where each net goes, not as the routing
itself.

Segment axis for 3 nets, measured out to 28 edges: 8 → 49.5 s ✓, 10 → 78.6 s ✓,
12 / 14 / 16 / 20 / 24 / 28 → all beyond 420 s, 18 → beyond 900 s, and for 18 the
same formula also beats Kissat (CNF preparation 8.1 s, then beyond 900 s), so the
dead zone is not an STP artefact. The break sits between 10 and 12 edges and does
not recover; with 43–85 MB of formula built in about 1 s it is the search space,
not the build.

The 2-net row is the encoding's history in one line: 232 s at seg 8 with the
first cross-product predicate and the over-constrained ring, 5.4 s after the
separating-axis predicate, symmetry breaking, ring correction and removal of the
last multiplication — **43×**, and seg 16 (previously a timeout) now solves in
131 s. The 3-net numbers use the same final encoding.

The segment trend is monotone against "more edges is better": 5.4 / 20.5 / 55.1 /
131 s at 2 nets for 8 / 10 / 12 / 16 edges. The inter-net matrix grows with
`n_seg²`, and freedom only pays when the geometry is tight (the 1-net row is
non-monotone because there the freedom helps).

Honest statement: on the easiest geometry the polygon model costs ~5 s for two
nets at 8 edges, ~2 min at 16 edges, against ~0.1 s for the centerline model.

## 6. Verified showcase results

Every picture is a Python-verified model (`verify()` green: closed, simple, pads
inside, no foreign copper contaminated).

| case | nets | pads | n_seg | what it shows | time |
|---|---|---|---|---|---|
| `pour` | 1 | 5 | 20 | one copper area carrying five pads, variable width | 4.9 s |
| `pour_island` | 2 | 5+2 | 20 (holes 12) | island keeps the signal pad copper-free, signal lives inside the island | see `run_features` log |
| `cross_2layer` | 2 | 2+2 | 14 | two nets crossing on separate layers | 23.4 s (STP) |
| `branch` | 1 | 3 | 18 | T-branch: narrow neck out to a third pad | see `run_features` log |
| `layers_via` | 3 | – | 16 | ground plane under a signal, vias on both layers | see `run_features` log |
| `pin_swap` | 2 | 2+2 | 14 | solver picks the permutation from a pin class | see `run_features` log |

## 7. Interpretation

1. **The board the project was built on is solved with copper polygons.**
   18 nets in 24 min, verified, where the centerline baseline needs 143 s — a
   factor of ~10, not the two to three orders of magnitude the first encoding
   suggested. Three encoding fixes (exact separating-axis predicate instead of
   the inexact core, ring tested only against own copper, no multiplication,
   rotation symmetry broken) account for a factor of ~43 on the 2-net cell.
2. **Fewer edges win**, monotonically from 2 nets upward: 5.4 / 20.5 / 55.1 /
   131 s at 8 / 10 / 12 / 16 edges. The inter-net matrix grows with `n_seg²`;
   freedom only pays where the geometry is tight (single net), never at scale.
3. **The formula is no longer the wall.** 18 nets x 8 edges builds in 4 s
   (752 MB); at 24 edges it is still ~1 s. The remaining cost is search.
4. **Pads need room.** A 2-unit pad pitch is impossible for copper (the probe
   ring already needs 1); the fan-out converging on one chip edge is UNSAT at
   3 nets and confirmed by three solvers in seconds.
5. Not modelled yet, and visible as slivers: minimum width and minimum
   clearance. The measured necks are exactly 1.0 or 1.41 (= √2) across all
   instances — the 45-degree lattice's axis distance and its diagonal distance,
   not a coincidence of a particular model. As long as width is only measured,
   the solver picks the lattice minimum; making it a constraint is the next
   step.

## 8. Plots

`results/perf.svg` — log-scale solve times, coloured by outcome (green = SAT +
verified, red = UNSAT, hatched = timeout/unknown).

Routing results: `results/polybus1_s8.svg`, `polybus1_s10`, `polybus1_s12`,
`polybus1_s16`, `polybus2_s8`, `polybus2_s10`, `poly1_s8`, `poly1_s10`,
`poly1_s12`, `poly1_s16` (PNG next to each for a quick look).
