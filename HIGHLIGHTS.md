# Highlights — was signifikant Geschwindigkeit brachte

Sammlung der messbaren Durchbrüche in der Optimierung von `routehvd.ipynb`
(Centerline-Modell). Jeder Eintrag nennt Messwerte, Vergleichsbasis und die
Begründung, **warum** es so gut funktioniert hat. Details/Protokoll:
`LABORBUCH.md`; Todo-Liste: `OPTIMIERUNGEN.md`.

---

## H1 — Explizite Bit-Blast-Tactic statt Default-SMT-Solver

**Gewinn:** deutlich; auf 6×5 (Notebook-Parameter) `plain z3.Solver()` 37,70 s
bzw. `SolverFor('QF_BV')` 22,39 s vs. Pipeline **4,23 s**; mit Default-z3-
Parametern 6×5: `plain` 24,13 s vs. Pipeline **6,34 s**; 3×5: `plain` 2,56 s vs.
Pipeline **0,92 s** (ohne `aig` 0,66 s). Faktor ~2,8–9×.

**Warum es so gut klappt:**
* Alle Variablen sind kleine fixed-width `BitVec` (x/y/l 8 Bit, dr 3 Bit) —
  es gibt keine Integer-Arithmetik, die ein SMT-Solver erst mühsam behandeln
  müsste. Die Pipeline `simplify → propagate-values → solve-eqs → bit-blast →
  aig → sat` macht daraus sofort eine reine SAT-Formel.
* `propagate-values` + `solve-eqs` räumen wortweise auf, bevor gebit-blastet
  wird; `bit-blast` erzeugt einen DAG/AIG statt einer inkrementellen
  SMT-Suche mit Model-Based-Quantifier-Instanziierung etc.
* Strukturelles Hashing auf dem AIG teilt identische Teilterme (gleiche
  Koordinaten-/Richtungsausdrücke in vielen Constraints) — der Default-Solver
  verzettelt sich in SMT-Overhead und wiederholter Bit-Blasting-Kontext-
  Erzeugung.
* Kein inkrementelles `add`/`check`: alle Constraints gehen in einem
  `s.add(*...)` in ein Goal, sodass die Tactic die ganze Formel auf einmal
  sieht.

**Status:** in `routehvd.ipynb` umgesetzt (Paradigma P7 in `AGENTS.md`).

---

## H2 — Separating-Axis-Kollision mit geteilten Segment-Intervallen (SA9)

**Gewinn (bestätigt durch Wiederholungsrunde):**
* 6×5: altes Modell **4,23 s** → SA9 **1,59–2,06 s** (aig), Faktor **~2–2,7×**;
  Modell unabhängig verifiziert (0 Cross-Kollisionen, 0 Out-of-Board).
* 6×8 frisch seriell: alt **194,55 / 163,24 s** vs. SA9 **57,93 / 36,78 s**
  → Faktor **~3,4–4,4×**; weitere SA-Läufe 46,80 / 72,92 s, historischer
  alt-Lauf 162,02 s, unter Last 229,08 s. Ausreißer alt 23,45 s nur im
  selben Prozess nach SA-Lauf (AST-Reihenfolge). Verifiziert: 0
  Cross-Kollisionen, 0 Out-of-Board.
* Geometrie exakt: 200.000 Zufallspaare inkl. Nullsegmente/Startpunkt-Pinch
  gegen exakte Ganzzahl-Intersektion → 0 Fehler (altes Prädikat hatte
  ~1,18 % Fehlpaare auf dem Board, v. a. durch `lbt`-Bug und 8-Bit-Überlauf).

**Warum es so gut klappt:**
* **Einmal pro Segment statt pro Paar:** Jedes Segment wird durch 4
  Projektionsintervalle auf den Gitterachsen `x, y, x+y, x−y` beschrieben
  (`min`/`max`, einmal aus den Endpunktvariablen berechnet). Alle Paare, die
  dieses Segment betreffen, teilen diese Intervalle — z3s Bit-Blasting/AIG
  teilt die Tseitin-Variablen (strukturelles Hashing). Vorher wurden in
  `check_collision_core` pro Paar Translation, 45°-Rotation, Längenskalierung
  und 8 Fall-Unterscheidungen neu gebit-blastet (~2.500 Klauseln/Paar).
* **Pro Paar nur noch 8 einfache Vergleiche** auf 9-Bit-signed Intervalle:
  disjunkt, sobald eine der 4 Achsen strikt getrennt ist (Separating Axis
  Theorem; die 4 Achsen sind die Normalen der 4 möglichen Segmentrichtungen
  auf dem 45°-Gitter). Keine Multiplikation, keine Fall-Kaskade, kein
  `dr`-Mux pro Paar.
* **9 Bit signed statt 8 Bit:** `x+y` erreicht 150, `x−y` bis ±80; 9 Bit
  fängt den gesamten Wertebereich der 8-Bit-Eingaben ohne Überlauf ab.
  Dadurch ist das Prädikat exakt überall im Modell (behebt auch die alten
  Overflow-/Pinch-Fehler).
* **Bessere Propagation:** Statt tiefer arithmetischer Schaltungen werden
  Vergleiche auf bereits berechneten Intervall-Variablen ausgeführt; das
  reduziert die Kosten pro Propagation/Konflikt — genau der Flaschenhals aus
  der V1-Statistik (~1,3 ms/Konflikt, 4,7 Mio. Propagations/s).
* **Endpunkte sind schon Variablen:** `segment`-Constraints verbinden
  `trace[i]` und `trace[i+1]`; die Kollision braucht nur die Punktkoordinaten
  und muss Endpunkte nicht aus `dr`/`l` rekonstruieren.

**Status:** Prototyp in scratch (`bench_sa.py`), Verifikation grün;
Einbau in `routehvd.ipynb` steht als O13 aus, sobald V8-Wiederholungen den
Vorteil bestätigen.

---

## H3 — (Korrektheits-Highlight, kein Speedup) `lbt`-Paritätsfix

**Gewinn:** nicht Geschwindigkeit, aber Korrektheit: 20.000 board-legale
Paare: Original 236 Fehlpaare (1,18 %) → korrigiert 11 (nur noch 8-Bit-
Überlauf); mit 10-Bit 2 (Startpunkt-Pinch). Fix in allen 10 Dateien mit
`check_collision_core` eingespielt.

**Warum es klappte:** Die 45°-Scherung verdoppelt die Gitterlänge nur für
Segmente, die im Urbild **diagonal** sind; `lbt` prüfte `dra & 1` statt
`drb & 1` (bzw. `And(dra&1, drb&1)`), weil beim Entfernen des alten
`swap`-Tricks die `lat`-Zeile nach `lbt` kopiert wurde.

---

## Kandidaten für weitere Highlights (noch nicht in dieser Session gemessen)

* **Externer SAT-Solver (STP/Bitwuzla/Kissat)** auf SA9-CNF: frühere Messungen
  auf alter Formel 18×5: STP/Bitwuzla ~143 s, Kissat ~105 s (solve-only)
  gegen z3-Pipeline 328 s → weitere 2–3× möglich. Quellen: `REFERENCES.md`
  (Bitwuzla CAV 2023; CaDiCaL/Kissat SAT Competition 2020).

---

## H4 — Kanal-/Korridor-Dekomposition (disjunkte konvexe Korridore)

**Gewinn:** bus6_n8 220,70 s → **0,278 s (794×)**; diagbus6_n8 30,97 s →
**0,241 s (128×)**; komplexe Boards mit 15 Segmenten/Netz: bus6_n16
≥**997×**, diagbus6_n16 ≥**521×** (Original jeweils Timeout, ~3,3 GB RSS);
bus8_n16 1,03 s (orig Timeout 304,6 s → **≥296×**), diagbus8_n16 1,94 s
(orig Timeout 303,5 s → **≥156×**), n32 1,62/8,11 s. Alle Modelle exakt
verifiziert (`verify_ok: true`).

**Warum es so gut klappt:**
* Die Originalformel prüft alle `C(T,2)·(n−1)²` Segmentpaare zwischen Netzen
  (bus6_n16: 3375, fanout6_n32: 14415) mit je ~2500-Klausel-Prädikat → CNF
  wächst quadratisch mit n und T; das war der Flaschenhals aus V1.
* Liegt jeder Punkt eines Netzes in einem **konvexen** Korridor und sind die
  Korridore paarweise **disjunkt**, dann liegt jedes Segment im Korridor
  (Konvexität) und verschiedene Netze können sich geometrisch nie berühren.
  Die Cross-Netz-Kollisionschecks sind damit **sound** weglassbar — die
  Formel schrumpft auf lineare Segment-/Knick-/Kanalbedingungen.
* Die Kanäle sind billig zu prüfen (Disjunktheit der Intervalle in Python),
  werden nur als lineare Ungleichungen pro Punkt ergänzt (`y`-Band bzw.
  `x−y`-Band).
* Quellen: hierarchische/escape-routing-Zerlegung (Lin et al. DAC 2021;
  Luo & Wong ASP-DAC 2008) — siehe `REFERENCES.md`.

**Grenze:** Für verschachtelte Fanouts existieren keine disjunkten konvexen
Korridore (H4 anwendbar nur auf bus-/kanalartige Topologien).

---

## H5 — Sequentielles Routing mit SA9-Konstanten + Envelope (Fanout)

**Gewinn:** fanout6_n8 90,03 s → **0,902 s (99,8×)**; fanout6_n16
≥**124×** (Original Timeout bei 300 s); fanout6_n32 9,06 s trotz 14.415
Paaren; fanout8_n16 7,69 s. Alle Modelle exakt verifiziert.

**Warum es so gut klappt:**
* Netz-für-Netz inner→outer: jeder neue Trace wird gegen die bereits
  **fixierten** Polylinien als Konstanten geprüft (SA9 var-vs-const); dadurch
  bleibt jede Teilformel klein (ein Trace mit n Punkten) und enthält keine
  paarweisen Variablenprodukte zwischen Netzen.
* Fixierte Polylinien werden um Nullsegmente dedupliziert (Lösungen nutzen
  wenige Nicht-Null-Segmente); das senkt die Zahl der Konstantenvergleiche
  deutlich (fanout6_n8 1,25→0,90 s; n=16 4,0→2,44 s; n=32 19,9→9,06 s).
* `--envelope` (Bounding-Box der eigenen Endpunkte) verhindert, dass innere
  Traces den äußeren den Weg blockieren; ohne Envelope wurde der Lauf UNSAT.
* SA9 mit 9-Bit-signed bleibt exakt (Berührung = Kollision); jedes Endmodell
  wird mit unabhängiger Ganzzahl-Geometrie verifiziert.
* Heuristik: ordnungs- und envelope-abhängig, nicht vollständig — als solche
  gekennzeichnet; für die Benchmark-Fanouts funktioniert sie reproduzierbar.

---

## H6 — Komplexe Benchmarks + Quellen

* Boards bus/diagbus/fanout, T=6/8, n=8/16/32 unter `experiments/`;
  Rohdaten `results/runs/*.json`; Regressionssuite `test_centerline.py`.
* Quellen für alle Ansätze: `REFERENCES.md` (Ericson 2005; Gottschalk et al.
  1996; Luo & Wong 2008; Nam et al. 2002; Velev & Gao 2008; ICCAD 2016;
  Lin et al. DAC 2021; Bitwuzla CAV 2023; CaDiCaL/Kissat SAT Comp 2020).

---

## H7 — Bitwuzla + CaDiCaL auf der allgemeinen SA9-Formel (allgemein & exakt!)

**Gewinn (ohne Kanäle/Ordnung/Envelope, alle SAT-Modelle exakt verifiziert):**
* bus6_n8: z3-orig 220,70 s → Bitwuzla Solve **0,73 s** (Lead-Repro
  0,59–0,69 s) → **≈302× solve-only**, voller Pfad ~2,5 s ≈ **88×**;
  z3-SA9 28,17 s → **~38×**.
* diagbus6_n8: z3-SA9 11,12 s → **0,92 s** (z3-orig 30,97 s → ~34× solve).
* bus6_n16: z3-SA9/Orig Timeouts (>140 s / >304 s) → **3,46 s Solve**,
  voller Pfad ~10,1 s (Build 0,77 + Export 5,61 + Parse 0,22 + Solve 3,46 +
  Recover 0,03); ≥88× solve-only gegen Timeout-Lower-Bound.
* diagbus6_n16: **3,58 s** (Orig-Timeout >242 s → ≥68× solve-only).
* bus8_n16: **6,53 s** (Orig-Timeout >304 s → ≥47× solve-only);
  fanout6_n8: 24,97 s (Orig 90,03 s → ~3,6×);
  fanout6_n16: Timeout 60 s (hart).
* STP 2.4.1: 37,9–74,5 s (kein Ersatz). Gimsatul t=4 auf Custom-CNF:
  11,6–12,6 s. Custom-CNF Kissat/CaDiCaL: 14,6–22,1 s.

**Warum es so gut klappt:**
* Bitwuzla arbeitet **word-level** (Bitvektoren 8/9 Bit, `bvslt`, `bvadd`,
  `ite`) und macht sein eigenes Preprocessing/Bit-Blasting vor CaDiCaL; z3
  wurde nur als AST-zu-SMT2-Serialisierer benutzt (kein z3-Solve, kein
  z3-Bit-Blast). Die SMT2-Datei enthält exakt dieselbe Constraint-Menge wie
  die z3-SA9-Referenz (1.035 Constraints bei n8, 3.963 bei n16).
* SA9 ist dafür ideal: 9-Bit-Vergleiche und geteilte Segmentintervalle werden
  von Bitwuzlas Word-Level-Simplifier stark verdichtet; der frühere z3-
  Bit-Blast-Export (26 s) + Recovery (31 s) entfällt komplett.
* Modell-Recovery direkt auf den Original-Bitvec-Variablen (keine
  k⋆-Bool-Rekonstruktion) → 0,01–0,03 s.

**Grenzen:** SMT2-Export via z3 `sexpr` kostet 1,5 s (n8) bis 10,9 s (T=8/n16)
und ist der nächste Overhead-Kandidat (eigener SMT2-Writer); fanout6_n16
bleibt mit 60 s Timeout ungelöst; Bitwuzla-Python nur mit CaDiCaL-Backend
kompiliert; Team-B-Report/Parser-Details in `experiments/team_backends/`.

---

## H8 — Eigener z3-freier SMT2-Writer + Bitwuzla (End-to-End)

**Gewinn (z3 komplett aus dem Pfad: weder Solve noch Export; alle SAT-Modelle
exakt verifiziert):**
* bus6_n8: 0,26 MB SMT2, Build+Write 0,010 s, Parse 0,019 s, Solve 1,01–1,40 s,
  Total **1,03–1,44 s** vs. Original 220,70 s → **≈154–215× End-to-End**;
  gegenüber Team-B-z3-SMT2-Pfad (2,57 s) noch ~2× schneller.
* bus6_n16: Total **3,57 s** (SMT2 0,98 MB, Export 0,015 s) → ≥85× gegen
  Original-Timeout 304 s; diagbus6_n16 4,36 s (≥56×); bus8_n16 7,41 s (≥41×);
  bus6_n32 18,17 s / diagbus6_n32 22,42 s (14.415 Paare, verifiziert).
* **Reale 30-Netz-Platine (`stm32`-Familie, 120×100, STM32F103C8-Breakout):
  30 Netze/2 Segmente total 2,66–3,03 s, verifiziert (SMT2 0,57 MB);
  3 Segmente 46,45 s; 4/7 Segmente Timeout 60 s.** Interaktives Notebook
  `routehvd_o40_demo.ipynb`: Netze 1–30, Segmente 1–20, Familien inkl.
  `stm32` (Default 30/2).
* **Blinker mit Platzierungs-Constraints** (`blinker_placement_demo.ipynb`,
  Q1/Q2 SOT-23, 8 passives/LEDs 0805, 8 Netze/16 Zweige): gemeinsame
  QF_BV-Formel für Bauteilplatzierung + Routing; Default 2 Segmente/Zweig:
  **12,2 s**, `sat`, `verify_ok=True` (841 Assertions, 436 Kollisionen);
  optionaler Körper-Keepout Timeout >60 s.
* fanout6_n8 28,19 s (≈3,2× vs. 90,03 s); fanout6_n16 Timeout 60 s und
  300 s (300,1 s, unknown) — harter offener Fall.

**Warum:** `smt2_writer.py` baut die exakt gleiche Constraint-Menge (1.035 /
3.963 / 7.084 Assertions) rein in Python mit `define-fun`-Projektionen und
SA9-Intervallen; der z3-`sexpr`-Export (1,5–10,9 s) entfällt (jetzt 0,005 s).
Wichtig: Bitwuzlas Preprocessing ist empfindlich gegenüber der Termstruktur —
ein Bit-Extract-Mux-Baum für die Segmentgleichung kostete 6,8 s, die
8-Wege-`ite`-Kaskade des Referenzmodells nur 1,0 s bei identischer Semantik.
Eigener Writer + Bitwuzla ist damit der neue beste allgemeine exakte Pfad;
Grenze bleibt fanout6_n16 (Timeout), dort längere Timeouts/Portfolio nötig.

---

## H9 — Lazy CEGAR mit Bitwuzla (allgemein & exakt, neuer bester Pfad)

**Gewinn (keine Kanäle/Ordnung/Envelope, kein z3; alle SAT-Modelle exakt
verifiziert, `verify_ok=True`):**

| Board | voll SA9+Bitwuzla | Lazy+Bitwuzla | Faktor total |
|---|---:|---:|---:|
| bus6_n8 | 1,028 s | **0,088 s** | 11,7× |
| diagbus6_n8 | 1,753 s | **0,095 s** | 18,5× |
| bus6_n16 | 3,572 s | **0,225 s** | 15,9× |
| diagbus6_n16 | 4,355 s | **0,214 s** | 20,4× |
| bus8_n16 | 7,408 s | **0,309 s** | 24,0× |
| bus6_n32 | 18,167 s | **0,581 s** | 31,3× |
| diagbus6_n32 | 22,421 s | **0,547 s** | 41,0× |
| fanout6_n8 | 28,192 s | **0,081 s** | 348× |
| fanout6_n16 | Timeout 300,1 s | **0,184 s** | ≥1631× |
| stm32 T30 n3 | 2,659 s | **0,146 s** | 18,2× |
| stm32 T30 n4 | 46,454 s | **5,126 s** | 9,1× (13 Runden, 289/3915 Paare) |
| stm32 T30 n5 | Timeout 60,5 s | **18,631 s** | ≥3,2× (16 Runden, 644/6960 Paare) |

**Warum es so gut klappt:**
* Die Kollisionsmatrix ist der Flaschenhals der vollen Formel; der
  Basis-Solver (nur Segment-/Knick-/Endpunkt-/Board-Constraints) findet auf
  bus/diagbus/fanout oft sofort ein kollisionsfreies Routing (1 Runde, 0 Paare).
* Auf der gedrängten 30-Netz-Platine werden nur die wirklich verletzten Paare
  nachgeladen; Bitwuzlas inkrementelle API behält gelernte Klauseln über die
  Runden. Jede nachgeladene SA9-Constraint ist vom vollen Modell impliziert
  (gleiche Lösungsmenge); Abschluss nur mit grünem `verify()`.
* Implementierung: `experiments/run_bitwuzla_lazy.py`; Intervalle werden als
  `declare-fun` + Gleichheiten materialisiert, damit `get_declared_funs()` sie
  als Terme für `assert_formula` liefert.

**Grenzen:** fanout6_n32 (Timeout 30 s, 7 Runden/1089 Paare) und stm32 T30 n8
(Timeout 60 s, 11 Runden/2689 Paare) bleiben offen; Near-Overlap-Batching
(`--near-margin`) und Bitwuzla-Options-Tuning (u. a. `BV_SOLVER=prop`) wurden
negativ gemessen (O43). Nächste Kandidaten: selektives Net-Pair-Batching,
Basismodell-Reihenfolge/Seeds, Portfolio oder längere Zeitfenster.
Rohdaten `results/runs/bitwuzla_lazy_*.json`; Protokoll `LABORBUCH.md` V18.


## H10 — Eigener exakter Löser und geometrischer Präprozessor

Statt Koordinatenbits sind „Zelle gehört Netz i" die SAT-Variablen, und ob ein Netz
noch einen Weg hat, wird direkt ausgerechnet. 90 Boards: Median Faktor 3383
gegenüber dem Original, mindestens 1082 auf allen 44 Boards, für die es 3 s oder
länger braucht (V182). Für enge, unlösbare Boards reduziert `cnf_prep.cpp` die CNF
vorab; dense48 mit CaDiCaL 14,6 s -> 0,03 s (V183).
