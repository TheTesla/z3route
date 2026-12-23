# experiments/ — Centerline-Skalierung & Optimierungen

Reproduzierbare Experimente zur Beschleunigung des Centerline-Modells
(`routehvd.ipynb`). Regeln und Messprotokoll: `../AGENT_RULES.md`,
`../TEAM.md`; Protokoll: `../LABORBUCH.md`; Tracker: `../OPTIMIERUNGEN.md`;
Highlights: `../HIGHLIGHTS.md`.

## Dateien

* `centerline_lib.py` — Modell-Snapshot (segment, bend, Original-Kollision,
  SA9-Intervalle, Kanal-/Sequential-Helfer, Board-Definitionen, unabhängiger
  exakter Verifier).
* `run_board.py` — CLI-Runner; schreibt ein JSON pro Lauf nach
  `../results/runs/`.
* `run_external.py` — z3-Bit-Blast + externer SAT-Solver (Kissat/CaDiCaL)
  mit Modell-Recovery/Verifikation.
* `run_lazy.py` — Lazy-Collision-CEGAR (Basismodell ohne Cross-Kollisionen,
  verletzte Paare per SA9 nachfüttern, exakte Prüfung pro Modell).
* `cnf_encoder.py` + `run_custom_cnf.py` — reiner Python-Tseitin-CNF-Encoder
  (kein z3) + Kissat/CaDiCaL + unabhängiger Verifier.
* `smt2_writer.py` + `run_bitwuzla.py` — z3-freier SMT-LIB2-Writer +
  Bitwuzla-Solve (Parser, Modellwerte, exakte Verifikation), optional
  `--opt KEY=VALUE` für Bitwuzla-Optionen; volle SA9-Formel.
* `run_bitwuzla_lazy.py` — Lazy-CEGAR mit Bitwuzlas inkrementeller API
  (Basisformel ohne Cross-Kollisionen, exakte `inter()`-Prüfung, verletzte
  Paare per SA9 nachladen, Abschluss mit `verify()`); **neuer bester
  allgemeiner exakter Pfad** (z. B. bus6_n8 0,088 s, fanout6_n16 0,184 s,
  stm32 T30 n4 5,1 s; alle SAT-Modelle verifiziert). Optionen:
  `--lazy-intervals` (SA9-Intervallgleichheiten erst beim ersten Gebrauch
  asserten; stm32 T30 n4 ~3,0 s statt ~4,8 s, nicht universell),
  `--batch-mode pair|netpair`, `--order-mode sorted|reverse|shuffle`,
  `--opt KEY=VALUE` für Bitwuzla-Optionen (Diagnose).
* Board-Familien in `run_custom_cnf.make_board`: `bus`, `diagbus`, `fanout`
  (jeweils T bis 30, für T≤8/18 unverändert) und `stm32` (kleine
  30-Netz-STM32F103C8-Platine: 3V3, GND, NRST, VREF, XTAL1/2, TXD/RXD,
  SDA/SCL, SPI, SWD, LED1–4, BTN1–4, A0–A5; Default-Board des O40-Notebooks).
* `blinker_model.py` + `run_blinker.py` — Blinker-Platine mit
  Platzierungs-Constraints im SMT-Modell (SOT-23-Transistoren, 0805-Passive,
  16 Zweige, optionaler Bauteil-Keepout).
* `team_cnf_pp/`, `team_backends/`, `team_lazy/` — Team-Artefakte siehe
  `../TEAM.md` und jeweilige `REPORT.md`.

* `exact_route.cpp`, `run_exact.py` — eigener exakter Löser für das Original-
  modell (SAT und UNSAT), `--hybrid` zusätzlich mit reduzierter CNF
* `region_route.cpp`, `run_regions.py`, `bench_regions.py`, `test_regions.py` — exakter
  Löser für Isolation, auch mehrere Pads je Netz
* `run_wide.py`, `bench_wide.py`, `test_wide.py` — exakter Löser mit Breite und Abstand,
  Kupferkonturen daraus
* `cnf_prep.cpp`, `run_prep.py`, `bench_prep.py` — geometrischer CNF-Präprozessor
* `exact_boards.py`, `bench_original.py` — Testboards und Referenzzeiten des Originals
* `test_exact_route.py` — Tests, auch gegen z3
* `kicad_variants.py` — Bögen, Isolation, Polygone aus einem gerouteten KiCad-Board
* `kicad_route.py --optimize S --weights DATEI` — gewichtete Länge verkürzen; das
  Plugin dazu liegt in [`../kicad_plugin/`](../kicad_plugin/README.md)
* `board_engine.py`, `board_route.cpp` — schneller Router für KiCad-Boards ohne SAT
* `srs_board.py`, `kicad_lib_project.py` — SRS-Demo aus KiCad-Bibliotheksteilen
* `kicad_project.py` — erzeugt Platine und Schaltplan aus einer Bauteiltabelle

## Board-Familien

Alle Boards liegen in `0..60 × 0..60` (8-Bit-signed-sicher für das
Originalmodell). `n` = Anzahl Punkte, also `n-1` Segmente pro Trace.

| Familie | Idee | Kanäle |
|---|---|---|
| `bus` | parallele Bänder, gestaffelte Endpunkte (Biegungen nötig) | `y`-Bänder, disjunkt |
| `diagbus` | diagonale Bänder (`x-y ∈ [lo,hi]`), 45°-Leitungen | `x-y`-Bänder, disjunkt |
| `fanout` | verschachtelter Fanout wie im Notebook (linke Kante → obere Kante) | keine (nicht konvex trennbar) |

`T=6`/`T=8`, `n=8/16/32` werden unterstützt (T=8 nutzt engere Bänder).

## Modi

* `orig` — Original-Kollisionsprädikat (`check_collision_original`) in
  z3-Pipeline. **Baseline.**
* `sa9` — SA9 shared-interval separating axis (9-Bit signed, 4 Achsen).
* `channel` — Kanalbeschränkungen pro Punkt + **keine** Cross-Netz-Kollisionen
  (sound, weil die konvexen Kanäle paarweise disjunkt sind).
* `seq` — sequentielles Routing (inner→outer), jeder neue Trace gegen die
  bereits fixierten Polylinien via SA9 var-vs-const; `--envelope` beschränkt
  Punkte auf die Bounding-Box der eigenen Endpunkte (Heuristik, unvollständig,
  aber im Benchmark verifiziert); feste Polylinien werden um
  Nullsegmente dedupliziert.

## Beispiele

```bash
source ~/.venv-default/bin/activate
cd ~/testing/z3route
python experiments/run_board.py --family bus --T 6 --n 16 --mode channel \
    --out results/runs/bus_T6_n16_channel.json
python experiments/run_board.py --family fanout --T 6 --n 32 --mode seq \
    --envelope --timeout 100 --out results/runs/fanout_T6_n32_seq_env.json
python experiments/run_bitwuzla_lazy.py --family fanout --T 6 --n 16 \
    --timeout 30 --out results/runs/bitwuzla_lazy_fanout_T6_n16.json
python -m unittest test_centerline.py -v
```

Jeder SAT-Lauf wird mit `verify_points()` (exakte Ganzzahl-Geometrie:
Endpunkte, Board, Kanäle, Segment-/Knickgesetz, Cross-Trace-Schnitt) geprüft;
nur `verify_ok: true` zählt.

## RAM-Budget und Parallelität

Host hier: 16 Threads, 39,8 GB sichtbar, **Budget 32 GB** (Vorgabe). Schwere
z3-Läufe sind single-threaded; **mehrere dürfen parallel laufen** (16 Threads
verfügbar, Richtwert 4–6 Prozesse). Vor dem Start die Summe der RSS abschätzen
und unter 32 GB bleiben: Original-Baselines mit `n=16` brauchen je ~3,3 GB RSS
(T=8 mit 6.300 Paaren eher ~6 GB). Für exakte Vergleichsmessungen frische
serielle Prozesse/Repeats oder die Parallel-Last im Ergebnis dokumentieren;
Parallelität primär für Triage/Breite nutzen. OOM-Regeln: Skill
`oom-memory-guard`.
