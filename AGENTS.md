# AGENTS.md — z3route

Projektkontext für KI-gestützte Entwicklung. Kurzüberblick: SAT-basiertes
PCB-Routing auf einem 45°-Gitter. Zwei Modellfamilien:

* **Centerline-Referenz** — `routehvd.ipynb` (diese Datei erklärt, warum sie
  schnell ist) und der Export `routehvd_stp.py`.
* **Polygon-/Kupfer-Modell** — `polyroute.py` (Architektur: `DESIGN.md`,
  Spezifikation: `SPEC.md`, Messwerte: `BENCH_POLY.md`/`RESULTS.md`).

Diese Datei ist die Kurzreferenz für Design-Paradigmen, harte Regeln und
bekannte Fehlerquellen der Referenzimplementierung. Sie ersetzt nicht
`DESIGN.md`/`SPEC.md`, sondern hält fest, was man beim Ändern oder Neuaufsetzen
des Centerline-Modells (und seiner Nachfolger) nicht wieder kaputt machen darf.

---

## 1. Was die Referenz implementiert

Ein Trace ist ein Zug von `n` Zuständen (Punkten), also **`n-1` Segmenten**:

| Variable | Typ | Bedeutung |
|---|---|---|
| `x`, `y` | `BitVec(8)` signed | Punktkoordinate (Board hier `0..70 × 0..80`) |
| `dr` | `BitVec(3)` | Richtung `0..7`: 0=N, 1=NO, 2=O, 3=SO, 4=S, 5=SW, 6=W, 7=NW |
| `l` | `BitVec(8)` signed | `|l|` = Länge des Segments; **Vorzeichen von `l` kodiert den Knick** |

Constraints:

* **Schrittgleichung** `segment(p_i, p_{i+1}, dr_i, l_i)`: 8-fache
  `If`-Kaskade über `dr`, die `p_{i+1} = p_i + |l_i| * dir(dr_i)` als lineare
  Gleichungen ausdrückt (keine Multiplikation; Diagonale zählt in Gitter-
  Schritten `(±1, ±1)`, nicht in euklidischer Länge).
* **Knickgesetz** `bend_45(l_i, dr_i, dr_{i+1})`:
  `dr_{i+1} = If(l_i >= 0, If(l_i == 0, dr_i, dr_i + 1), dr_i - 1)`.
  Damit enthält jedes Segment genau eine 45°-Wende; `l_i > 0` links,
  `l_i < 0` rechts, `l_i == 0` geradeaus (Nullsegment).
* **Kollision** `check_collision(seg_a, seg_b)`: Rückgabe `True` = disjunkt.
  Das Ergebnis ist `Not(collision)`.
* **Endpunkte** fest verdrahtet, **Boardgrenzen** als Box auf allen Punkten.
* **Netzpaare** nur zwischen *verschiedenen* Traces, ungeordnet
  (`ita < itb`, `if ita != itb`); keine Selbstkollision innerhalb eines Traces.

---

## 2. Die Design-Paradigmen (warum es schnell ist)

### P1 — Alles ist fixed-width `BitVec`, nichts ist `Int`

Koordinaten, Längen und Richtungen sind kleine Bitvektoren fester Breite
(`8/8/8/3` Bit pro Segment). Das macht aus dem QF_BV-Problem sofort ein
reines SAT-Problem: kein Integer-Theory-Solver, kein nichtlineares Rechnen,
sondern direktes Bit-Blasting. Die kleinen Breiten sind gewollt — jedes Bit
kostet CNF. Frühere Versionen mit `Int`-Koordinaten waren deutlich langsamer;
die Commit-Reihe `5030c7d` („BitVec for direction") → `f5ff632` („pure
BitVec: fast SAT only") ist genau dieser Übergang.

**Regel für Agenten:** keine `Int`-Variablen einführen, keine Division/
Multiplikation in Constraints. Breiten bewusst klein halten, aber Überläufe
prüfen (siehe §5).

### P2 — Das Vorzeichen von `l` kodiert die Wende mit

Es gibt keine separate Turn-Variable und keine Fallunterscheidung für „links /
rechts / geradeaus": Das Vorzeichen von `l` liefert die Wende, der Betrag die
Länge. Der Knick ist dadurch **eine einzige Gleichung**. `dr` als 3-Bit-BitVec
wrappt `7 + 1 -> 0` und `0 - 1 -> 7` automatisch; deshalb braucht `bend_45`
weder `mod 8` noch `And(dr >= 0, dr < 8)`.

**Regel:** `dr` im 3-Bit-Format belassen (Wrap-around gratis); `l` signed
lassen. `l == 0` ist das legale Nullsegment (Richtung bleibt).

### P3 — Einheitliches Zustands-Schema statt variabler Länge

Jeder Punkt hat exakt dieselben vier Felder. Alle Constraints werden per
Listen-Comprehension über dieselbe Schablone erzeugt. Das bedeutet:

* strukturell identische Ausdrücke für alle Netze/Segmente,
* maximale Wiederverwendung derselben Variablen zwischen Schritt-, Knick- und
  Kollisions-Constraints (Common Subexpressions),
* keine variablen Listen oder datenabhängigen Kontrollflüsse im Solver.

Die Referenz nutzt außerdem kurze, feste Segmentzahlen und feste Endpunkte —
die Instanz bleibt klein und propagierbar. (`declare_trace(name, n)` legt `n`
Punkte an; es gibt `n-1` Segmente.)

### P4 — Relativrahmen-Kollision: 64 Fälle → 8 Fälle

Der Kern von `check_collision_core`:

1. Translation: `xd = xb - xa`, `yd = yb - ya` — absolute Positionen kürzen
   sich raus.
2. Rotation des zweiten Segments in den Rahmen des ersten über die **Bits von
   `dra`**:
   * Bit 2: 180° (`-xd`, `-yd`),
   * Bit 1: 90° (Achsen tauschen/vorzeichen),
   * Bit 0: 45°-Scherung `xt = xt2 - yt2`, `yt = yt2 + xt2` (Rotation um 45°
     skaliert mit √2; deshalb wird `lat`/`lbt` für diagonale Segmente
     verdoppelt).
   Alles bedingte Negation/Addition — keine Multiplikation, keine Division.
3. Relative Richtung `drd = drb - dra` (3-Bit-Arithmetik, wrappt mod 8).
   Damit bleiben nur **8 relative Fälle** statt 8×8 = 64 Richtungskombinationen.
   Jeder Fall ist eine kurze Kaskade aus Intervallvergleichen auf `xt`, `yt`,
   `lat`, `lbt`.

Die Kollisionsmatrix ist der dominante CNF-Anteil (frühere Messung: 98,8 % der
5,01 Mio. Klauseln des 18-Netz-Boards stammen aus 2448 Segmentpaaren, ca. 2020
Klauseln pro Paar; die Basis-Constraints sind nur ca. 60 k Klauseln und lösen
in 0,4 s). Jede Klausel, die man hier spart, zählt also.

**Wichtig:** Die Verdopplung `2 * lb` gilt nur, wenn **beide** Segmente im
Urbild diagonal sind (`dra` ungerade **und** `drb` ungerade) — siehe §5, dort
ist ein Bug in der Referenz.

### P5 — Paar-Reduktion und Verzicht auf unnötige Checks

* Nur ungeordnete Netzpairs (`for itb in range(ita, ...)` plus `if ita != itb`)
  → halb so viele Kollisions-Constraints wie `ita != itb` über alle Paare.
* Keine Kollisionen zwischen Segmenten desselben Traces (Selbstkollision ist
  nicht modelliert) — dokumentieren, nicht vergessen.
* Endpunkte und Boardbox schneiden den Suchraum stark zu, ohne zusätzliche
  Prädikate.

### P6 — Alles in einen Goal-Aufruf, keine inkrementelle Schleife

Constraints werden in Python-Listen gebaut und gesammelt in
`s.add(*bend, *segment, *endpoint, *collision, coord_limit)` übergeben.
Dadurch sieht die Tactic-Pipeline die gesamte Formel auf einmal; z3s
Bit-Blasting + AIG-Stufe kann gemeinsame Teilterme (Structural Hashing)
zusammenziehen. Keine Python-Schleife über `s.check()` mit schrittweisem
`add()` (lazy collision iteration oszilliert in diesem Projekt nachweislich).

### P7 — Explizite Tactic-Pipeline statt Default-SMT-Solver

```python
t = z3.Then('simplify', 'propagate-values', 'solve-eqs',
            'bit-blast', 'aig', 'sat')
s = t.solver()
```

Statt des inkrementellen QF_BV-Solvers wird die Formel erst wortweise
vereinfacht, dann eager gebit-blastet, über eine AIG geschickt und direkt an
den z3-SAT-Solver übergeben. Der Commit `d260ff1` („Tactic Pipeline - very
fast") ist genau dieser Schritt. Je nach Instanzgröße kann `aig` wegfallen
(`... 'bit-blast', 'sat'`); auf kleinen Instanzen war die Variante ohne `aig`
schneller, im großen Notebook ist `aig` drin — messen, nicht raten.

Messung (diese Maschine, 2026-12-19, seriell, ein Lauf pro Variante):

| Instanz | `z3.Solver()` | `SolverFor('QF_BV')` | `Then(...bit-blast, aig, sat)` |
|---|---|---|---|
| 3 Traces × 5 Punkte (4 Seg.) | 2,56 s | 4,18 s | 0,92 s (ohne `aig`: 0,66 s) |
| 6 Traces × 5 Punkte (4 Seg.) | 24,15 s | 6,98 s | 6,34 s |

### P8 — SAT-Parameter: single-threaded, aggressive Konfliktbehandlung

Die Notebook-Spitze setzt:

* `parallel.enable = False`, `smt.threads = sat.threads = parallel.threads.max = 1`
  — bei dieser Instanzgröße bringt Parallelität nur Overhead; der Commit
  `d092660` nennt 18 Traces bei `n=5` (5 Punkte, 4 Segmente) in 330 s mit
  diesen Einstellungen.
* `sat.minimize_lemmas`, `sat.core.minimize` (gelernte Klauseln kürzen),
* `sat.restart.fast` (schnelle Restarts),
* `sat.gc.burst`, `sat.gc.initial = 500000` (GC-Verhalten).

Das sind empirisch gewählte Parameter („maybe optimal" im Commit), keine
Garantie. Für neue Instanzen: Pipeline-Varianten und Parameter A/B messen.

### P9 — Kleine, prüfbare Schritte im Modellierungsprozess

Die Git-Historie zeigt den Weg: 45°-Grundmodell → BitVec für `dr` → „pure
BitVec: fast SAT only" → Tactic-Pipeline → Single-Thread-Feintuning →
mehr Segmente/Netze. Zwischen den Schritten wurden Prädikate (Zelle 4:
`check_collision` mit konkreten Werten) und kleine Instanzen getestet, bevor
auf 18 Netze skaliert wurde. Diese Disziplin ist Teil der Effizienz: man
findet Bitbreiten-/Kodierungsfehler bevor man lange Solverläufe verbrennt.

---

## 3. Datenfluss / Aufbau des Notebooks

* Zelle 0: Parameter + alle Funktionen + Instanz + Pipeline + Solve + Plot.
* `z3extract(m, vars)` holt `as_long()`-Modelle (signed Interpretation).
* `traces` = Liste von Traces; jeder Trace = Liste von `[x, y, dr, l]`.
* `endpoint_constraints`: `trace[0] == start`, `trace[-1] == end`.
* `coord_limit_constraints`: Box auf **allen** Punkten (inkl. `trace[-1]`).
* Plot: `[z3extract(m, [segment[d] ...]) for ... for d in [0,1]]` zeichnet
  x/y je Trace.

Wichtig: `n` ist die Anzahl der **Punkte**, nicht der Segmente. Die
Segment- und Knick-Constrraints laufen über `range(len(trace)-1)`, also
`n-1` Segmente; `trace[-1]` ist der Endpunkt.

---

## 4. Prüfstand-Ergebnis: Was die Implementierung leistet

* Notebook-Output (6 Traces, `n=8`): ~1,48 Mio. SAT-Variablen, CNF-Aufbau
  ~6,5 s, Gesamtlauf ~162 s (Save-Output; Maschinenlast beachten).
* Commit `d092660`: 18 Traces × 5 Punkte, Single-Thread: 330 s.
* Frühere Messung (Centerline-Baseline, STP): 18 Traces × 5 Punkte in 143 s;
  der Großteil der Klauseln kommt aus der Kollisionsmatrix.

Die Effizienz ist also **nicht** durch Parallelität, sondern durch
Bit-Vektorkodierung + Relativrahmen-Prädikat + Tactic-Pipeline + kleine
Uniformität entstanden.

---

## 5. Review-Befunde: Fehler und Grenzen der Referenz (gemessen)

### 5.1 Behobener Bug: `lbt`-Verdopplung prüfte die falsche Parität

**Status 2026-12-19: behoben** in `routehvd.ipynb`, `routehvd_stp.py`,
`export_smt2.py`, `routehvd_kissat.py`, `exp_iter.py`, `exp_nocoll.py`,
`verify_noaig_m2.py`, `routecontour3.py`, `routetracepoly.py` und
`bench_polyroute.py` (alle Kopien von `check_collision_core`). Nachkontrolle:
das Gegenbeispiel liefert jetzt `True`; 5.000 board-legale Zufallspaare gegen
exakte Ganzzahl-Geometrie: 4 Fehlpaare, alle 8-Bit-Überlauf (§5.2), keine
Paritäts-Fehltreffer mehr.

In `check_collision_core` stand ursprünglich:

```python
lat = z3.If(dra & 1 == 1, 2 * la, la)
lbt = z3.If(dra & 1 == 1, 2 * lb, lb)          # BUG
```

Die 45°-Scherung verdoppelt die Gitterlänge eines Segments nur dann, wenn
**dieses** Segment diagonal war. Für `a` ist das `dra & 1`, für `b` aber
`drb & 1` (äquivalent: `(dra & 1) == 1 and (drb & 1) == 1`). Korrekt:

```python
lbt = z3.If(z3.And(dra & 1 == 1, drb & 1 == 1), 2 * lb, lb)
```

Wirkung des Bugs (gemessen an 20.000 zufälligen, board-legalen Segmentpaaren
auf `0..70 × 0..80`, Endpunkte im Board, exakte Ganzzahl-Geometrie als
Referenz):

* Original: **236 / 20.000** Fehlpaare (1,18 %), fast alle `dra` ungerade,
  `drb` gerade — `b` wird künstlich verdoppelt (spurious collisions, im
  Extremfall bei `2*|l| ≥ 128` 8-Bit-Überlauf → auch verpasste Kollisionen).
* Mit obiger Ein-Zeilen-Korrektur: **11 / 20.000** Fehlpaare — die
  verbliebenen sind 8-Bit-Überläufe aus dem Folgenden.

Der Bug macht die Formel überwiegend restriktiver (kann SAT-Lösungen
verbieten), ist aber wegen des Überlaufs nicht in jedem Fall konservativ.

### 5.2 8-Bit-Überlauf im Rotationsrahmen und bei `2*l`

`x, y, l` sind signed 8 Bit (`-128..127`). Innerhalb der Boardbox gilt aber:

* `xd = xb - xa` ∈ `[-70, 70]`, `yd` ∈ `[-80, 80]`,
* nach der 45°-Scherung `xt = xd - yd` bis `±150` → **überläuft 8 Bit**,
* `2 * la` / `2 * lb` bis `254` → überläuft für Längen `≥ 64`.

Mit der `lbt`-Korrektur und **10-Bit**-Zwischenrechnung bleiben von 20.000
Paaren nur noch 2 Fehlpaare, beide der Randfall aus 5.3. Konsequenz: Für
größere Boards oder längere Segmente Breite erhöhen (z. B. 10 Bit) oder
Reichweite garantieren und mit Brute-Force testen. `_effective_W` in
`polyroute.py` macht das systematisch; das Notebook nicht.

### 5.3 Startpunkt-Pinch / Nullsegmente

Zwei Segmente, die am **selben Punkt** starten und in entgegengesetzte
Richtung auseinanderlaufen, gelten im Prädikat als kollisionsfrei (Fall
`drd==4`: `yt <= 0 -> False`), obwohl sie sich berühren. Das ist die bekannte
Inexaktheit von `check_collision_core` für nulldicke/degenerierte Segmente.
Für das Polygon-Modell wurde dafür bewusst `seg_collision_free` per
Separating-Axis (exakt, `polyroute.py`) eingeführt — `check_collision_core`
**nicht** als Segmenttest wiederverwenden.

### 5.4 Weitere bewusste Modellgrenzen

* Nur Centerline, keine Breite/Clearance; keine Selbstkollision innerhalb
  eines Traces; eine Lage; `l = -128` ist wegen `-l` nicht darstellbar
  (abs-Überlauf; praktisch vermeiden).
* `check_collision_core` erwartet nichtnegative Längen; der Wrapper
  `check_collision` bildet vorher `If(l >= 0, l, -l)`.
* Kein unabhängiger Verifier im Notebook: ein SAT-Modell wird nicht
  geometrisch nachgeprüft. Für ernsthafte Ergebnisse (Polygon-Modell) gilt:
  SAT zählt nur mit grünem `verify()`.

---

## 6. Regeln für KI-Agenten in diesem Repo

1. **BitVec statt Int**, keine Multiplikation/Division in Constraints;
   Richtungen 3 Bit, `l` signed lassen.
2. **Geometrie-Änderungen immer gegen exakte Ganzzahl-Geometrie randomisieren**
   (mind. 10.000–20.000 Paare, inkl. Nullsegmente, gleiche Startpunkte,
   Randwerte). Brute-Force-Fehler sind das Frühwarnsystem; Solver-SAT/UNSAT
   ist kein Korrektheitsbeweis.
3. **Bitbreiten prüfen, bevor man UNSAT/unknown interpretiert.** 8 Bit signed
   reicht nur bis 127 und nicht für `xt = xd - yd` oder `2*|l|` auf dem
   gesamten Board. Bei Breitenänderung alle Konsumenten (Model/Verifier/Plot)
   mitziehen.
4. **Parität im Rotationsrahmen beachten:** `lat` ← `dra` diagonal, `lbt` ←
   `drb` diagonal. Der Bugfix aus §5.1 ist in allen vorhandenen Kopien von
   `check_collision_core` angewendet; bei neuen Kopien sofort mitziehen.
5. **Pipeline messen:** `Then('simplify','propagate-values','solve-eqs',
   'bit-blast','aig','sat')` vs. ohne `aig` vs. `SolverFor('QF_BV')`; auf
   kleinen Instanzen kann `aig` schaden. Parameter single-threaded lassen;
   Parallelität hilft hier nicht.
6. **Constraints als Listen bauen und in einem `add(*...)` übergeben** —
   gemeinsame Teilterme teilen lassen, keine unnötigen Hilfsvariablen.
7. **Paare reduzieren:** ungeordnete Netzpairs, keine Selbstkollision, nur
   nötige Constraints; Endpunkte/Boardbox als billige Domänenpruning nutzen.
8. **`n` = Punkte, `n-1` = Segmente.** Beim Lesen von Commits/Notizen
   („5 segments") diese Zählung im Kopf behalten.
9. **Nichts behaupten, was nicht gemessen wurde.** Messwerte mit
   Maschinenlast-Hinweis (seriell vs. parallel) notieren; Notebook-/Commit-
   Zahlen als historisch kennzeichnen.

---

## 7. Ausführen

```bash
source ~/.venv-default/bin/activate    # z3 4.16, matplotlib, numpy
jupyter lab routehvd.ipynb             # oder Zelle 0 als Skript
```

Odyssee der Modellfamilie:

* `routehvd.ipynb` — Referenz-Centerline-Modell (diese Datei)
* `routehvd_stp.py` — gleiches Modell, SMT2-Export für STP (schnellster
  Subprozess-Workflow; `check_collision_core`-Paritätsfix vom 2026-12-19
  eingespielt)
* `polyroute.py` — Polygon-/Kupfer-Modell mit exaktem Separating-Axis-Test,
  `verify()`-Pflicht; Details in `DESIGN.md`, `SPEC.md`, `BENCH_POLY.md`

---

## 8. Arbeitsweise & Selbst-Review — Quelle: `AGENT_RULES.md`

**Pflicht vor Arbeitsbeginn:** `AGENT_RULES.md` lesen und befolgen. Dort
stehen die verbindlichen Regeln zu Messhygiene, Reproduzierbarkeit,
Selbst-Review-Rhythmus und die Änderungshistorie der Arbeitsmethode.
Änderungen an der Arbeitsweise werden **dort** eingetragen; `AGENTS.md` bleibt
den stabilen Paradigmen/Regeln der Referenz vorbehalten (und unter dem
20.000-Zeichen-Limit von Hermes).
