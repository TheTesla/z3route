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
| 2 | 8 | 153.9 s | **UNSAT** |
| 2 | 10 / 12 / 16 | > 600 s | timeout |

The 2-net UNSAT is geometric, not a solver failure: neighbouring pads are 4
apart, each net needs a ring of 1 around its pad, so the two copper areas have 2
units to interleave — and both nets converge to the *same* y at the chip side,
so convex octagons must overlap. Concave contours (n_seg ≥ 10) would be needed
and are out of reach at this size.

Note the non-monotonicity at N=1: n_seg 10 beats n_seg 8 (1.1 s vs 1.8 s), n_seg
16 is 20× slower than n_seg 8. More edges buy freedom but grow the formula — the
sweet spot is instance dependent and must be searched.

## 5. Polygon model, bus (the low-water mark)

Centerline on the same bus layout: **0.0–0.1 s for every N from 1 to 5**.

| N | n_seg 8 | 10 | 12 | 16 |
|---|---|---|---|---|
| 1 | 3.7 s ✓ | 6.0 s ✓ | 16.7 s ✓ | 10.0 s ✓ |
| 2 | 232.1 s ✓ | 216.6 s ✓ | 571.7 s ✓ | > 600 s |
| 3 | > 600 s | — | — | — |

Honest statement: on the easiest geometry the polygon model costs ~10 s for one
net and ~4 min for two, against ~0.1 s for the centerline model. Extrapolated
(not measured) the 18-net notebook board is out of reach; measured are the 1-
and 2-net points above.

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

1. **Expressiveness costs 2–3 orders of magnitude on this hardware.** That is
   the measured price of "copper as area". It is not a solver quirk: all four
   solvers behave the same way relative to the centerline model.
2. **The formula, not the search, is the first wall.** 18 nets × 10 edges is a
   769 MB SMT2 file; the build dominates before any solver starts.
3. **Pads need room.** A 2-unit pad pitch is impossible for copper polygons —
   a cheap, early check for any instance (`pitch ≥ 3·ring`).
4. **Grouping works as a size knob** (3 groups on 18 nets drop 10 800 of 15 300
   inter-net edge checks, 769 MB → 296 MB) but does not rescue solvability.
5. Not modelled yet, and visible as slivers in the pictures: minimum width and
   minimum clearance. Measured necks are 1.0–1.4 units, which a real DRC would
   reject.

## 8. Plots

`results/perf.svg` — log-scale solve times, coloured by outcome (green = SAT +
verified, red = UNSAT, hatched = timeout/unknown).

Routing results: `results/polybus1_s8.svg`, `polybus1_s10`, `polybus1_s12`,
`polybus1_s16`, `polybus2_s8`, `polybus2_s10`, `poly1_s8`, `poly1_s10`,
`poly1_s12`, `poly1_s16` (PNG next to each for a quick look).
