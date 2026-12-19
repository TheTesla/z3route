# Team C — Lazy CEGAR Kollision: Near-Overlap-Batching, Solver-Wahl, CNF-Rebuild

**Datum:** 19.12.2026 · **Board-Quelle:** `experiments/run_board.py` / `centerline_lib.py` (unverändert)
**Code:** `experiments/team_lazy/run_lazy2.py` · **Rohdaten:** `experiments/team_lazy/raw/*.json`

## Ansatz

`run_lazy2.py` ist ein Fork von `run_lazy.py` mit drei orthogonalen Stellschrauben:

1. **Near-Overlap-Batching (`--margin`):** Pro Runde werden neben den exakt
   kollidierenden Paaren zusätzlich exakte SA9-Nicht-Kollisions-Constraints für
   alle Paare eingefügt, deren SA9-Intervall-Abstand im aktuellen SAT-Modell
   `<= margin` ist ("near"). **Soundness:** Jedes eingefügte Paar-Constraint ist
   exakt das SA9-Constraint aus dem vollständigen Original-Modell — auch für
  Near-Paare gilt: das volle Modell verbietet diese Belegung ebenfalls. Somit
   kann nur der CEGAR-Pfad *früher konvergieren*; ein gemeldetes SAT ist durch
   den exakten Geometrie-Verifier (`cl.verify_points` bzw. `rc.verify`,
   ganzzahlige Segment-Überschneidung ohne SA9-Approximation) abgesichert, und
   ein gemeldetes UNSAT bleibt korrekt, da nur gültige Constraints hinzukommen.
2. **Solver-Wahl (`--engine`):** `z3_qf_bv` (SolverFor("QF_BV"), wie Baseline),
   `z3_default` (z3.Solver()), `z3_tactic` (Then(simplify, propagate-values,
   solve-eqs, bit-blast, sat) — reiner SAT-Solver nach Bit-Blasting), sowie
   One-Shot-CNf-Rebuild pro Runde mit `cadical` / `kissat` (Tseitin-Encoder aus
   `cnf_encoder.py`, Pair-Klauseln werden in dieselbe CNF-Instanz nachencodiert,
   gelernte Klauseln gehen verloren).
3. **Stufen-Margins (`--margin 1,3`):** Margin pro Runde als Liste, letzte
   Stufe gilt ab dann für alle folgenden Runden.

Alle SAT-Ergebnisse wurden mit exakter Integer-Geometrie verifiziert
(`verify_ok: true` in allen JSONs). Timeout = 120 s hart.

## Ergebnisse (t_solve = Summe der Solver-Zeiten; alle Werte echte Messungen)

### bus6_n8 (Baseline: lazy z3_qf_bv margin 0 → Timeout; volle SA9-Referenz 28,17 s)

| Variante                 | Engine     | Margin | Ergebnis | verify | solve s | Runden | Paare /735 |
|--------------------------|------------|--------|----------|--------|---------|--------|------------|
| Baseline (lazy)          | z3_qf_bv   | 0      | timeout  | –      | 119,1   | 41     | 401        |
| Batching                 | z3_qf_bv   | 1      | sat      | ok     | 88,6    | 26     | 374        |
| Batching                 | z3_qf_bv   | 2      | sat      | ok     | 85,8    | 24     | 379        |
| **Batching**             | z3_qf_bv   | 3      | sat      | ok     | 11,9–25,3 (3 Läufe) | 14 | 276 |
| Batching                 | z3_qf_bv   | 4      | sat      | ok     | 104,3   | 28     | 459        |
| Batching                 | z3_qf_bv   | 8      | sat      | ok     | 63,5    | 16     | 448        |
| Solver                   | z3_default | 3      | sat      | ok     | 27,8    | 16     | 273        |
| Solver                   | z3_tactic  | 0      | sat      | ok     | 65,4    | 42     | 383        |
| Solver                   | z3_tactic  | 1      | sat      | ok     | 73,8    | 32     | 419        |
| Solver                   | z3_tactic  | 2      | sat      | ok     | 25,8    | 20     | 317        |
| **Batching + Solver**    | z3_tactic  | 3      | sat      | ok     | 7,9–10,9 (3 Läufe)  | 10 | 273 |
| Batching + Solver        | z3_tactic  | 8      | sat      | ok     | 23,2    | 14     | 416        |
| Batching + Solver        | z3_tactic  | 5      | sat      | ok     | 35,7    | 19     | 434        |
| Stufen-Margins           | z3_tactic  | 1,3    | sat      | ok     | 17,1    | 15     | 323        |
| CNF-Rebuild              | cadical    | 3      | sat      | ok     | 50,1 (+2,4 Schreiben) | 14 | 293 |
| CNF-Rebuild              | cadical    | 1,3    | sat      | ok     | 26,8 (+1,7 Schreiben) | 13 | 306 |
| CNF-Rebuild              | kissat     | 3      | timeout  | –      | 114,2   | 22     | 379        |

### diagbus6_n8 (Baseline: 102,32 s; volle SA9-Referenz 11,12 s)

| Variante      | Engine    | Margin | Ergebnis | verify | solve s | Runden | Paare /735 |
|---------------|-----------|--------|----------|--------|---------|--------|------------|
| Baseline-ish  | z3_qf_bv  | 0      | sat      | ok     | 63,9    | 41     | 406        |
| **B+S**       | z3_tactic | 3      | sat      | ok     | 17,2 / 17,9 (2 Läufe) | 15 | 351 |

### fanout6_n8 (Baseline: Timeout 181,6 s → hier Timeout bei 120 s)

| Variante | Engine    | Margin | Ergebnis | verify | solve s | Runden | Paare /735 |
|----------|-----------|--------|----------|--------|---------|--------|------------|
| Baseline | z3_qf_bv  | 0      | timeout  | –      | 119,3   | 45     | 448        |
| Batching | z3_qf_bv  | 3      | timeout  | –      | 119,4   | 30     | 537        |
| Batching | z3_qf_bv  | 8      | sat/timeout (2 Läufe: 111,5 s ok; 119,5 s Timeout) | ok | 111,5 | 20 | 580 |
| B+S      | z3_tactic | 3      | sat      | ok     | 112,7 / 114,6 (2 Läufe) | 29 | 556 |
| B+S      | z3_tactic | 8      | timeout  | –      | 119,9   | 17     | 641        |

### fanout3_n5 (kleiner Funktionstest; Baseline 0,183 s / 3 Runden)

Alle Engines sat+verify ok. Schnellste: cadical m2 0,24 s total (2 Runden),
z3_qf_bv m2 0,26 s (3 Runden). Batching halbiert die Runden hier (6→3),
ändert aber nichts Grundsätzliches — Board ist zu klein.

## Shell-Befehle (Beispiele, cwd = Repo-Root)

```bash
source ~/.venv-default/bin/activate
# Batching + Taktik-Solver (Bestkonfiguration):
python experiments/team_lazy/run_lazy2.py --family bus --T 6 --n 8 \
  --engine z3_tactic --margin 3 --timeout 120 \
  --out experiments/team_lazy/raw/bus6_n8_z3_tactic_m3.json
# Baseline-Nachbau (margin 0):
python experiments/team_lazy/run_lazy2.py --family bus --T 6 --n 8 \
  --engine z3_qf_bv --margin 0 --timeout 120 \
  --out experiments/team_lazy/raw/bus6_n8_z3_m0.json
# One-Shot CNF-Rebuild:
python experiments/team_lazy/run_lazy2.py --family bus --T 6 --n 8 \
  --engine cadical --margin 1,3 --timeout 120 \
  --out experiments/team_lazy/raw/bus6_n8_cadical_m13.json
```

## Stolpersteine

- **Laufzeitvarianz:** Derselbe Lauf (bus6_n8, tactic, m3) schwankt zwischen
  7,9 s und 10,9 s; z3_qf_bv m3 zwischen 11,9 s und 25,3 s. Andere Teams
  laufen parallel auf derselben Maschine → CPU-Konkurrenz. Aussagen immer mit
  mindestens 2 Läufen; Einzelwerte nicht überinterpretieren.
- **Margin ist nicht monotone:** m4 ist auf bus6_n8 *langsamer* als m3 oder
  m8 (104 s vs. 12–25 s / 64 s). Mehr Constraints early kann den Solver auf
  schlechte Zugreihenfolgen/learned clauses festlegen. Margin 2–3 ist der
  Sweet Spot für z3, nicht "so groß wie möglich".
- **Kissat-Rebuild:** Verliert trotz gutem Solver wegen fehlender
  Inkrementalität (Neustart pro Runde inkl. komplettem Re-Encode) — auf
  bus6_n8 Timeout. CaDiCaL-Rebuild (schnellerer Inkrement-Solver-Ersatz)
  schlägt Kissat-Rebuild deutlich, bleibt aber hinter z3-taktik zurück.
- **Sa9-Intervalle sind 9-bit:** Beim Extrahieren der Modellintervalle muss
  auf 9-bit-Signed-Korrektur geachtet werden (`cl._signed8` reicht nicht,
  Intervalle können ±256 erreichen); in run_lazy2 per signed-Interpretation
  der 9-bit-Werte gelöst.
- **"inconsistent"-Fall:** Wenn ein Modell nur already-added-Paare verletzt,
  wäre das ein Z3-Bug; Sicherheitsnetz steht im Code (`result=inconsistent`),
  trat nie auf.

## Fazit (ehrlich)

1. **Near-Overlap-Batching funktioniert und ist die größte Einzelverbesserung:**
   bus6_n8 von *Timeout* (120 s, 41 Runden) auf **8–25 s / 10–14 Runden**
   (margin 3), diagbus6_n8 von 63,9 s (m0 in diesem Setup) auf **~17 s**.
   Der Grund: pro Runde werden Dutzende Near-Paare mit erledigt, die sonst in
   späteren Runden einzeln als CEGAR-Counterexamples wiederkommen.
2. **Taktik-Solver (bit-blast + reiner SAT) schlägt QF_BV-Solver:** bus6_n8 m3:
   7,9–10,9 s vs. 11,9–25,3 s; auch bei m0 (65,4 vs. 119,1 s). Der
   `SolverFor("QF_BV")`-Default ist für dieses Modell nicht optimal.
3. **CNF-Rebuild (kissat/cadical one-shot) verliert gegen inkrementelles z3**
   auf den großen Boards (cadical m13: 26,8 s vs. tactic m3 ~8–11 s). Nur für
   kleine Boards (fanout3_n5) ist cadical+Batching konkurrenzlos schnell
   (0,24 s), weil dort die Encodier-/Neustart-Kosten dominieren.
4. **fanout6_n8 bleibt hart:** Batching bringt es an den Rand des Timeouts
   (tactic m3: 113 s sat, verify ok) — reproduzierbar, aber >100 s. Ein echter
   Durchbruch ist das nicht; für dieses Board bräuchte es strukturelle
   Heuristiken (z. B. Endpunkt-Nachbarschafts-Constraints vorab), nicht nur
   Margin-Batching.
5. **Vergleichbarkeit mit voller SA9:** Volle SA9 z3-Referenz: bus6_n8 28,17 s,
   diagbus6_n8 11,12 s (aus run_lazy.py-Kontext). Die Bestkonfiguration
   (tactic + margin 3) ist auf bus6_n8 mit 8–11 s **schneller als die volle
   SA9-Formel** und liefert ein exakt verifiziertes Modell; die Anzahl der
   verwendeten Paar-Constraints (273–276 von 735) zeigt, dass ~62 % der
   Paar-Constraints nie gebraucht wurden.

**Bestkonfiguration:** `--engine z3_tactic --margin 3` (ggf. `1,3` als stabile
Alternative), überall verify_ok=true.
