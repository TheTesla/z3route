# Team CNF-PP: Kollisions-bewusster CNF-Präprozessor für die z3-freie Centerline-Pipeline

## Überblick

`preprocess.py` implementiert einen rein Python-basierten CNF-Präprozessor, der auf
der Ausgabe von `experiments/cnf_encoder.encode_board` arbeitet und die Formel
*äquivalent* (same satisfiable set over the protected trace variables) vereinfacht.
- **P1 – Unit-/Konstanten-Propagation:** Endpunkt-Koordinaten (konstante Bits),
  damit verknüpfte Gate-Bits (Adder-/Mux-Zwischenergebnisse) und der
  Tseitin-Wahrheitsliteral werden propagiert; erfüllte Klauseln fallen heraus.
- **P2 – Auflösungsbasierte Variablen-Elimination** (NiVER/Relshare-Stil):
  nicht-geschützte Gate-Variablen werden per Resolution entfernt, wenn die Zahl
  der nicht-tautologischen Resolventen ≤ Zahl der entfernten Klauseln ist
  (Klausellänge ≤ 10, Vorkommen ≤ 6). Vorkommenslisten werden inkrementell
  nachgeführt (inkl. Index-Korrektur für neue Resolventen-Klauseln).
- **P3 – Duplikat-Entfernung + Subsumption:** sortierte Duplikate raus,
  kleine Klauseln (≤ 6 Literale) subsumieren längere über einen
  Vorkommens-Index auf dem seltesten Literal.
- **P4 – Totvariablen-Bilanz und kompakte Renummerierung** (`to_cnf`,
  `write_dimacs`).

**Geschützte Variablen** sind alle Bit-Literale der Trace-Vektoren
(x, y, dir, len pro Punkt) — der Decoder liest sie aus dem SAT-Modell, deshalb
dürfen sie nie eliminiert werden. Alles andere ( interne Tseitin-Gates) ist
eliminierbar; jede Transformation ist SAT-äquivalent, da lediglich
existenziell quantifizierte Zwischenvariablen per Resolution beseitigt werden.

## API / CLI

```python
from preprocess import Preprocessor
pp = Preprocessor(cnf, traces, board=board)
pp.run()                 # -> pp.stats, pp.out_clauses, pp.used_vars
out = pp.to_cnf()        # renumbered CNF object
```

```bash
python run.py --family fanout --T 3 --n 5 --solver kissat \
    --out results/fanout3_n5_kissat_pp.json [--keep-cnf out.cnf]
```

`run.py` = encode → preprocess → DIMACS → Kissat/CaDiCaL → Modell-Back-Mapping
(renumbered → original vars, Don't-Cares auf Unit-Propagations-Wert) →
Decode → exakte Geometrie-Verifikation (importiert `run_custom_cnf.verify`
nur lesend). Kein z3, keine anderen Prozesse als der eine SAT-Solver.

## Gemessene Ergebnisse

Baseline (aus `results/runs/custom_bus_T6_n8_cadical.json` bzw. Task-Beschreibung,
Endpoint-Const-Patch bereits enthalten: 24 296 Vars / 78 861 Clauses für fanout):

| Board          | Solver  |           | Vars       | Clauses      | Encode | Preproc | Solve  | Result | verify_ok |
|----------------|---------|-----------|------------|--------------|--------|---------|--------|--------|-----------|
| fanout3_n5     | Kissat  | Original  | 24 296     | 78 861       | 0.07 s | –       | 0.87 s*| sat    | true      |
| fanout3_n5     | Kissat  | **pp**    | **9 803**  | **48 190**   | 0.07 s | 1.23 s  | 0.66 s | sat    | true      |
| fanout3_n5     | CaDiCaL | **pp**    | 9 803      | 48 190       | 0.07 s | 1.22 s  | 0.85 s | sat    | true      |
| bus6_n8        | Kissat  | Original  | 285 646    | 922 459      | –      | –       | 22.1 s*| sat    | true      |
| bus6_n8        | Kissat  | **pp**    | **107 852**| **544 554**  | 1.17 s | 17.0 s  | **9.3 s** | sat | true      |
| bus6_n8        | CaDiCaL | **pp**    | 107 852    | 544 554      | 1.29 s | 17.1 s  | 19.0 s | sat    | true      |

\* Baseline-Zahlen aus der Task-Beschreibung (Vorher-Messung des Leads, Stand
vor dem Endpoint-Const-Patch). Die `orig_vars`/`orig_clauses` in unseren
JSONs sind der Stand des aktuellen Repo-Encoders (mit Endpoint-Const-Patch:
fanout 24 296/78 861, bus 281 574/908 503) — der direkte Vorher/Nachher-Vergleich
des Präprozessors bezieht sich auf diese Werte.

### Reduktions-Details

| Board      | Units (P1) | Elim-Vars (P2) | Vars        | Clauses        |
|------------|-----------:|---------------:|------------:|---------------:|
| fanout3_n5 | 1 504      | 12 965         | −59.6 %     | −38.9 %        |
| bus6_n8    | 12 736     | 160 938        | −62.2 %     | −40.0 %        |

Was wurde eliminiert?
- **P1:** Die konstanten Endpunkt-Koordinaten propagieren durch `eq_const`-
  Klauseln, Adder-Ketten (neg/add/sub der Längen), Mux-/choose8-Bäume und
  bvsle-Vergleiche: ~1.5k (fanout) bzw. ~12.7k (bus) Unit-Zuweisungen, ~8 %
  Klausel-Wegfall.
- **P2:** Der Löwenanteil: alle rein internen Adder-XOR/AND-/Mux-Gates, deren
  Ausgabe nur in ihre Definitionsklauseln und wenige Verbraucherklauseln geht,
  werden weg-resolviert (typischer Tseitin-Substitutionsgewinn).
- **P3:** kaum Gewinn (Duplikate sind im Encoder selten); SUBSUMPTION findet
  fast nichts, weil der Encoder kaum dominierende Klauseln erzeugt.

### Kollisions-Block (SA9)

Die 4-Achsen-Trennungs-Disjunkte (amax<bmin ∨ bmax<amin) sind absichtlich
*geschützt*: ihre Klauseln sind 4–8 Literale lang und teilen Variablen mit
den Intervall-Gates, wodurch eine Variablen-Elimination dort fast immer
mehr Resolventen als Nutzen erzeugt. Die P1-Propagation entscheidet allerdings
schon jetzt Trennungsdisjunkte zwischen *fixen* Segmenten (Start/Ende) über
Konstanten-Faltung indirekt (die Intervall-Gates fixer Segmente werden
unit-propagiert). Eine dedizierte Interval-Constant-Folding-Stufe (P0) ist der
natürliche nächste Schritt.

## Korrektheit

- Zwei Random-Tests (`test_elim_only.py`, 500 Formeln; `test_p2_random.py`,
  300 Formeln) vergleichen SAT/UNSAT der Original- vs. reduzierten Formel per
  Brute-Force: **0 Mismatches**. Ein dritter Ad-hoc-Verifikationslauf
  (200 weitere Zufallsformeln + Full-Pipeline-Checks auf fanout3_n5: Projektion
  des reduzierten Modells auf die geschützten Variablen lässt sich zu einem
  vollen Modell des *Original*-CNF erweitern, 0 von 78 861 Originalklauseln
  verletzt) bestätigt dies ebenfalls. Die Tests deckten während der Entwicklung
  drei echte Bugs auf (stale Vorkommenslisten während einer Runde; falscher
  Index für inkrementell ergänzte Resolventen-Klauseln; Crash in
  `dedup_subsume` bei leerer Klausel), die alle behoben sind.
- Alle 4 Messläufe: `verify_ok: true` (exakte Geometrie-Prüfung incl.
  Segment-, Biege-, Grenz- und Kollisionsbedingungen).
- Decode-Pfad: Modell über Renumbering zurück auf Original-Variablen gemappt;
  Don't-Care-Variablen (im reduzierten CNF nicht vorkommende, z. B. die
  ungenutzte Länge des letzten Punktes) bekommen den P1-Unit-Wert bzw. False —
  identisch zur Semantik von `cnf.value` im Baseline-Pfad.

## Was nicht funktioniert hat / Grenzen

- Die erste P2-Implementierung (O(n²)-Subsumptions-Check pro Kandidat) war
  viel zu langsam (>5 min für fanout) — ersetzt durch Vorkommens-Index.
- Subsumption (P3) bringt praktisch nichts (<0.1 %); der Encoder erzeugt
  keine subsumierten Klauseln. Kann eingespart werden.
- "Gate inlining / structural hashing" über separate Gate-Tabellen war als
  Encoder-Variante geplant, aber der Auflösungs-Ansatz (P2) erledigt das
  implizit und einfacher.
- Reine SA9-Disjunkt-Analyse über feste Intervalle (P0) fehlt noch —
  Potenzial vor allem für bus-Boards mit vielen Start/End-Segment-Paaren.

## Nächste Schritte

1. **P0 Intervall-Konstantenfaltung:** SA9-Intervalle fixer Segmente direkt
   auf Konstanten falten und die Trennungs-Disjunkte statisch auswerten
   (True → Klausel weg, False → nächste Achse, alle False → UNSAT-Report).
2. **Bounded Variable Elimination nach Kissat-Art** (Vorkommensgrenze
   dynamisch, Subsumption-Check `resolvent ⊆existing` statt nur Länge).
3. **Elimination gezielt auf Kollisions-Gates** erweitern: zurzeit sind viele
   bvsle/OR-Gates der Trennungsblöcke durch die Längengrenze (10) ausgeschlossen;
   ein Spezialfall für "OR über 4 unverknüpfte Vergleiche" wäre preiswert.
4. Preprocess-Zeit (17 s bei bus6_n8) ist reines Python — mit Listen-basierten
   Occs undArrayType/NumPy oder in C/Rust ließe sich das auf <2 s drücken;
   lohnt nur, wenn P0/P2-Gewinn die Solver-Zeit dominiert.
