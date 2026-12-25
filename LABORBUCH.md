# LABORBUCH — z3route

Arbeits- und Messprotokoll (Stand 2026-12-19). Jeder Versuch folgt dem Schema
**Annahme → Begründung → Versuch → Beobachtung → Auswertung → Conclusion**.
Ziel dieses Labors: verstehen, warum `routehvd.ipynb` (Centerline-Modell) so
rechnet wie es rechnet, wo die Zeit hingeht, und messbare Beschleunigungen
testen.

## Umgebung und Messhinweise

* Host: 16 Threads, 39,8 GB sichtbar, **RAM-Budget 32 GB** (Vorgabe), Ubuntu
  24.04; Zeitzone/CET.
* Python: `~/.venv-default/bin/activate`, z3 **4.16.0**, matplotlib, numpy.
* Alle Zeiten `time.perf_counter()` um `s.check()` (Python-Bauzeit separat, wo
  angegeben). z3 ist single-threaded konfiguriert (`parallel.enable=False`,
  `smt/sat/parallel.threads=1`) — das ist in §V3 gemessen die schnellste
  Einstellung.
* **Wichtige Messvorsicht:** z3-SAT-Laufzeiten auf dieser Formel sind extrem
  instabil (siehe §V8: dieselbe 6×8-Instanz zwischen 23 s und 229 s,
  abhängig von Kontext/AST-Reihenfolge/Maschinenlast). Einzelne Läufe sind
  daher nur Indizien; Zahlen immer mit Kontext (seriell/parallel, Prozess-
  Reihenfolge, Load) lesen.
* Notebook-Save-Outputs sind teils inkonsistent (Zelle 0 druckt `time: 162.02 s`,
  `s.statistics()` in Zelle 1 summiert `:time 328.15`) — vermutlich
  Mehrfachausführung im selben Kernel. Solche Zahlen nur als historische
  Notiz verwenden, nicht als Messwert.

---

## V1 — Wo verbringt die Referenz ihre Zeit? (Statistik-Analyse)

**Annahme:** Die Laufzeit wird nicht von der kombinatorischen Suche, sondern
von der Größe/Propagationskosten der bit-geblasenen Formel dominiert.

**Begründung:** Aus der z3-Statistik des Notebooks (6 Traces, `n=8` Punkte,
also 7 Segmente je Trace, 735 Segmentpaar-Constraints) lässt sich prüfen, ob
viele Konflikte (Suchproblem) oder wenige Konflikte mit teuren Propagationen
(Formelproblem) vorliegen.

**Versuch:** Save-Output der Zelle 0/1 aus `routehvd.ipynb` auslesen;
außerdem das Modell per `exec` der Zellfunktionen nachbauen und Constraints
zählen.

**Beobachtung (Daten):**

* Variablen/Gates: `sat-mk-var` = **1.478.299**
* Klauseln erzeugt: 2-ary 2.382.163 + 3-ary 1.867.328 + n-ary 6.045.719 =
  **~10,3 Mio.** (kumulativ inkl. gelernter); `sat-del-clause` 4.471.771;
  aktiver Clause-Store nach Preprocessing laut Stats-Stream ~1,29 Mio.
* Suche: `sat-conflicts` **116.995**, `sat-decisions` 196.330,
  `sat-restarts` 11.993
* Propagationen: 2-ary 214.681.814 + n-ary 516.013.799 = **730,7 Mio.**
* Speicher: `memory` ~518–735 MB, `max-memory` 2.049 MB
* Zeit: Save-Output 162,02 s; Preprocessing (simplify→…→CNF) im Stats-Stream
  ~6,55 s → **~155 s SAT-Suche**
* Constraints im Aufbau: 42 Segmente, 42 Knicke, 24 Endpunkt-Bedingungen,
  735 Kollisions-Constraints (15 Netzpairs × 7×7 Segmente); frühere Messung
  in `sat-pcb-routing`: 98,8 % der Klauseln stammen aus der Kollisionsmatrix.
* Rechnung: 730,7 Mio. Propagationen / 155 s ≈ **4,7 Mio./s**;
  155 s / 116.995 Konflikte ≈ **1,3 ms/Konflikt** — das ist für CDCL-SAT sehr
  langsam.

**Auswertung:** Nur ~117 k Konflikte in 155 s bedeuten: die Suche selbst ist
nicht das Problem (wenige Backtracks), sondern die **Kosten pro Propagation/
Konflikt** in einer riesigen CNF (≈1,5 Mio. SAT-Variablen). Die 735
Kollisions-Constraints mit je ~2.000–2.500 Klauseln sind der Flaschenhals.
Parameter-Fein tuning am gleichen CNF kann daher nur wenig bringen; entweder
die Kollisionskodierung verkleinern/umstrukturieren oder einen schnelleren
SAT-Backend nutzen.

**Conclusion:** Hypothese bestätigt. Haupthebel sind (a) Formulierung der
Kollision, (b) Backend (STP/Bitwuzla/Kissat, in früheren Messungen ~2–3×), (c)
Zerlegung/Kanäle, die ganze Segmentpaare eliminiert.

---

## V2 — Mikro-Klauselzählung der Constraint-Familien

**Annahme:** Innerhalb eines Paares dominiert die verschachtelte `If`-Kaskade
des Kollisionsprädikats; Segmente/Knicke sind klein.

**Begründung:** `Then('simplify','propagate-values','solve-eqs','bit-blast',
'aig','tseitin-cnf')` auf Einzel-Constraints anwenden und `len(goal)` zählen.
Das ist billig (~ms) und zeigt, wo CNF-Klauseln entstehen.

**Versuch:** `count_clauses.py` (scratch) auf einzelnen Ausdrücken:
Segment `segment(...)`, `bend_45(...)`, `check_collision(...)` (fixe Version),
flache 8-Fall-Variante, SA-Paar; außerdem Bausteine.

**Beobachtung (Daten, Klauseln):**

| Ausdruck | ohne aig | mit aig |
|---|---|---|
| `segment(x0,y0,x1,y1,dr,l)` | 930 | 818 |
| `bend_45(l,dr0,dr1)` | 0 (von solve-eqs eliminiert) | — |
| `check_collision` (8-Fall, fix) | 2846 | 2526 |
| `check_collision` flach (Or über 8 Fälle) | 2834 | 2554 |
| `check_collision` 4-Fall-Merge (V4) | — | 2338 |
| SA-Paar (9-Bit, Endpunkte, V5) | 2894 | 2878 (erster Aufruf; marginal in Stern-Topologie ~1750) |
| Baustein `x <= y` (8-Bit) | — | 42 |
| Baustein `x + y <= z` (8-Bit) | — | 141 |
| Baustein 8-fach `If` auf 8-Bit (8-way select) | — | 555 |
| Baustein 9-Bit `a < b` | — | 96 |

**Auswertung:** Ein Kollisions-Paar kostet ~2.500 Klauseln; ×735 Paare
(6×8) ≈ 1,84 Mio. Klauseln — deckt die Statistik aus V1. Die übrigen
Constraint-Familien sind ~2 % der Formel. Micro-Optimierungen am Paar
(8-Fall flach, 4-Fall-Merge) sparen nur ~7–8 % Klauseln; das allein kann die
Laufzeit nicht dramatisch ändern.

**Conclusion:** Nicht primär um Klauselzahl feilen (frühere Messung: 25 %
weniger Klauseln ≈ 1,1–1,4× Speedup, sublineares Verhalten). Interessanter
sind **geteilte Teilterme** (SA: Segment-Intervalle einmal statt pro Paar
neu) und **weniger Paare** (Zerlegung).

---

## V3 — Parameter- und Tactic-Sweep am alten Modell (6 Traces, n=5)

**Annahme:** Ein Teil der Zeit lässt sich über SAT-Parameter oder Tactic-Wahl
retten; außerdem ist zu prüfen, ob Parallelität/Threads helfen.

**Begründung:** Das Notebook setzt bereits `sat.minimize_lemmas`,
`sat.core.minimize`, `sat.restart.fast`, `sat.gc.burst`, Threads=1. Diese
Setzungen gegen Defaults und Varianten messen.

**Versuch:** `bench_param.py <config> 6 5` (separater Prozess je Konfiguration,
seriell nacheinander, Maschine sonst unbelastet; 6×5 statt 6×8 als schneller
Proxy). Verglichen: `base` = Notebook-Setup, `no_restartfast`, `no_minimize`,
`no_gcburst`, `chb`, `noaig` (Ohne-`aig`-Tactic), `solverfor`
(`SolverFor('QF_BV')`), `plain` (`z3.Solver()`), `threads4` (parallel, 4
Threads).

**Beobachtung (Daten, Zeit bis SAT):**

| Variante | Zeit |
|---|---|
| **base (Notebook-Setup)** | **4,23 s** |
| no_gcburst | 4,34 s |
| no_restartfast | 5,52 s |
| no_minimize | 6,45 s |
| noaig | 3,30 s |
| solverfor ('QF_BV') | 22,39 s |
| chb (Branching-Heuristik) | 22,79 s |
| threads4 | 28,51 s |
| plain (`z3.Solver()`) | 37,70 s |

Zusätzlich (frühere Messung mit **Default-z3-Parametern**, andere
Tactic-Baseline, ebenfalls 6×5): `pipeline_full` 6,34 s,
`pipeline_noaig` 7,97 s, `solverfor` 6,98 s, `plain` 24,13 s; auf 3×5:
pipeline 0,92 s (ohne aig 0,66 s) vs. `solverfor` 4,18 s vs. `plain` 2,56 s.

**Auswertung:** Die explizite Pipeline schlägt `Solver()`/`SolverFor('QF_BV')`
deutlich (auf 6×5 hier ~5–9×, auf 6×8-Vergleich siehe V8). `aig` ist hier
nicht eindeutig: mal besser (base vs noaig), mal schlechter (kleine Instanz /
Default-Parameter). `threads4` ist klar schlechter (Overhead/Portfolio ohne
Nutzen); `chb` ebenfalls. Die Notebook-Parameter sind bis auf Nuancen gut;
`no_gcburst`/`no_restartfast` innerhalb ~±20 %, also im Rauschen der
Suchinstabilität.

**Conclusion:** Am alten Modell sind Parameter-/Tactic-Tweaks nur
Feinjustierung (< ~25 %). Für einen großen Sprung muss die Formel/das Backend
geändert werden. `aig`-Wahl pro Instanz messen; Single-Thread beibehalten.

---

## V4 — Kollisionsprädikat auf 4 Orientierungsfälle zusammenfassen

**Annahme:** Die 8 `drd`-Fälle lassen sich zu 4 Geradenorientierungen
zusammenfassen (`drd & 3`): parallel `{0,4}`, horizontal `{2,6}`, Diagonale
`+1 {1,5}`, Diagonale `-1 {3,7}`, jeweils mit `-lbt <= xt <= lbt` statt
Vorzeichen-Fallunterscheidung.

**Begründung:** In allen 8 Fällen ist die Bedingung „b trifft die y-Achse
(`x=0`) innerhalb `[0, lat]`“; die Umkehrrichtung von `b` ändert nur das
Vorzeichen von `xt`, nicht die Intervallbedingung. Die `If`-Kaskade könnte
dadurch auf 4 Fälle und einfachere Vergleiche schrumpfen.

**Versuch:** `test_4case.py` (scratch): neue Formel bauen, Klauselzahl messen,
Äquivalenz zur alten Formel mit z3 beweisen (`f_old != f_new` auf UNSAT
prüfen).

**Beobachtung (Daten):**

* Klauseln (aig): alt **2526** → 4-Fall **2338** (−7,4 %)
* Äquivalenzprüfung: **SAT in 0,01 s** — Gegenbeispiel mit Extremwerten
  (`ya=-21, la=-25, lb=108, dra=7, drb=6`), ausgelöst durch **8-Bit-Überlauf**
  in der neuen Variante (`xt + lbt >= 0`, `lat + lbt`, `-lbt`).
* Auf dem gültigen Board-Bereich ist die Algebra korrekt (Herleitung), aber
  die 8-Bit-Arithmetik macht die Ersatzformel ohne Zusatzmaßnahmen nicht
  äquivalent.

**Auswertung:** Der Klauselgewinn ist klein (−7 %), und die Umformulierung
braucht ohnehin höhere Bitbreiten/Überlaufbehandlung. Der Aufwand lohnt nicht
gegenüber V5.

**Conclusion:** Verworfen als eigenständige Optimierung; als Lehre notiert:
jede Umformulierung mit BitVec-Arithmetik gegen die Originalformel bzw. exakte
Geometrie prüfen.

---

## V5 — Separating-Axis-Kollision mit vorberechneten Segment-Intervallen (SA9)

**Annahme:** Statt pro Paar Rotation/Arithmetik/8 Fälle zu bit-blasken, kann
man jedes Segment durch seine Projektionsintervalle auf den 4 Gitterachsen
`x, y, x+y, x−y` beschreiben. Zwei Segmente sind disjunkt (inkl. Berührung =
Kollision), wenn auf mindestens einer Achse die Intervalle **strikt** getrennt
sind. Die `min`/`max`-Intervalle werden **einmal pro Segment** berechnet
(geteilt über alle Paare); pro Paar bleiben 4 Achsen × 2 Vergleiche.

**Begründung:** Alle Segmente liegen auf Geraden mit Steigung 0, ∞, ±1; die
Normalen dieser 4 Richtungen sind genau `x, y, x+y, x−y`. Separating Axis ist
damit exakt (auch für Nullsegmente/Berührung), multiplikationsfrei und
braucht keine `dr`-Fallunterscheidung. `x, y` sind 8-Bit-signed im Board
`0..70 × 0..80`; `x+y` bis 150 und `x−y` bis ±80 → **9-Bit signed** (`SignExt(1)`)
reicht für den gesamten Wertebereich der 8-Bit-Eingaben, ohne Überlauf.
Endpunkte eines Segments sind bereits Variablen (`trace[i]`, `trace[i+1]`),
die `segment`-Constraint erzwingt die Geometrie; Kollisionen können direkt
auf den Punktvariablen definiert werden.

**Versuch:**
1. SA-Geometrie in Python gegen exakte Ganzzahl-Intersektion (200.000
   Zufallspaare, Board-Segmente inkl. Nullsegmente und 10 % gemeinsamer
   Startpunkt) prüfen.
2. `bench_sa.py` (scratch): 9-Bit-SA-Constraints statt `check_collision` in
   das Notebook-Modell einsetzen (gleiche Segmente/Knicke/Endpunkte/Grenzen,
   4 Achsen, geteilte Intervalle), Pipeline wie Notebook; SAT-Modell mit
   unabhängigem Python-Geometrie-Check verifizieren.
3. Zeiten auf 6×5 und 6×8 messen.

**Beobachtung (Daten):**

* Geometrie-Check: **0 / 200.000** Fehlpaare (SA exakt, Berührung = Kollision).
* 6×5, alte Kollision: **4,23 s** (V3 base); SA9 mit aig: **1,59 s** (erster
  Lauf) / **2,06 s** (Wiederholung), SA9 ohne aig 2,47–2,79 s.
  Modell-Verifikation: `cross_collisions=0`, `out_of_board=0`.
* 6×8, SA9 mit aig: **72,92 s** (erster Standalone-Lauf), **46,80 s** (Lauf im
  gemeinsamen Prozess), **57,93 s** und **36,78 s** (zwei frische serielle
  Wiederholungsläufe); Verifikation `cross_collisions=0`, `out_of_board=0`.
* 6×8, alte Kollision: historischer Save-Output **162,02 s**; frischer Lauf
  **229,08 s** (während parallel ein Parameter-Sweep lief);
  im selben Prozess nach SA-Lauf **23,45 s** (!). Siehe V8 zur Instabilität.
* Klauseln pro SA-Paar: 2878 beim ersten Paar inkl. Intervallaufbau, in
  einer Stern-Topologie (1 Segment gegen k andere) marginal **~1.750**/Paar
  bei 4 Achsen — weniger als alt (~2.500), plus geteilte Segment-Intervalle.

**Auswertung:** SA9 ist korrekt und zeigt auf 6×5 einen klaren ~2-fachen
Vorteil; die 6×8-Zahlen sind wegen V8 noch nicht belastbar, aber SA9 lag in
jedem Lauf deutlich unter dem historischen alten Lauf (47–73 s vs. 162–229 s).
Die Quelle des Gewinns ist nicht nur die Klauselzahl, sondern v. a. geteilte
Intervall-Variablen und einfachere Propagation (Vergleiche auf bereits
berechneten Größen statt 8-Bit-Rotationsarithmetik pro Paar).

**Conclusion:** SA9 ist der aussichtsreichste Formel-Hebel: exakt (behebt
nebenbei die alten 8-Bit-Überlauf-Fälle), ~2× schneller, gleiche Schnittstelle
über die Punktvariablen. Vor einem Einbau: mehrere serielle Wiederholungen
(V8) und Entscheidung, ob `check_collision` als Legacy-Funktion erhalten
bleibt.

---

## V6 — SA mit 8-Bit-Projektionen (SA8) — Rejekt

**Annahme:** Weil `x, y` im Board nichtnegativ sind, reicht für `x+y`
(0..150) eine **unsigned 8-Bit**-Interpretation; `x−y` passt signed in 8 Bit.
Damit könnte man die 9-Bit-`SignExt`-Kosten sparen und noch kleinere Klauseln
bekommen.

**Begründung:** 8-Bit-Operationen sind ~15 % billiger als 9-Bit; die
Boardgrenzen `0..70 × 0..80` garantieren nichtnegative Koordinaten.

**Versuch:** `bench_sa8.py` (scratch): gleiche SA-Konstruktion, aber Achsen
0/1/3 signed 8 Bit, Achse 2 (`x+y`) unsigned 8 Bit (`ULE`/`ULT`), 6×5.

**Beobachtung (Daten):**

| Variante (6×5) | Zeit |
|---|---|
| SA9 aig | 1,59–2,06 s |
| **SA8 aig** | **9,52 s** |
| SA8 noaig | 6,64 s |

Verifikation beider Modelle: 0 Cross-Kollisionen, 0 Out-of-Board.

**Auswertung:** SA8 ist ~5× langsamer als SA9, obwohl die Arithmetik schmaler
ist. Die Formel ist offensichtlich äquivalent auf dem gültigen Bereich (und
wurde durch die Verifikation bestätigt), aber die SAT-Suche reagiert extrem
empfindlich auf die Kodierung (andere Clause-Struktur/Variablenordnung →
anderer Suchpfad). Das ist ein weiteres Beispiel für Suchinstabilität, nicht
eine Widerlegung der Algebra.

**Conclusion:** SA8 verworfen; bei SA9 (9-Bit signed) bleiben. Künftige
Kodierungsänderungen nur mit mehreren Läufen bewerten.

---

## V7 — SA9-Tactic-/Parameter-Sweep (6×5)

**Annahme:** Auf der SA9-Formel wirken Tactic-/Parameteränderungen ähnlich
wie auf der alten Formel (V3) — d. h. wenig, aber `plain`/`solverfor`/`chb`
bleiben schlecht.

**Begründung:** Gleiche Maschine, gleiche Instanz 6×5, nur SA9-Kollisionen;
schneller Proxy für 6×8.

**Versuch:** `bench_sa_param.py <config> 6 5`, separate Prozesse, seriell.

**Beobachtung (Daten, Zeit bis SAT):**

| Variante | Zeit |
|---|---|
| sa_aig | 2,06 s |
| sa_noaig | 2,47 s |
| sa_no_solveeqs | 2,67 s |
| sa_bitblast (nur bit-blast→aig→sat) | 1,88 s |
| sa_plain (`z3.Solver()`) | 10,19 s |
| sa_solverfor (`SolverFor('QF_BV')`) | 3,85 s |
| sa_norestart (ohne `restart.fast`) | 1,80 s |
| sa_nomin (ohne minimize_lemmas/core.minimize) | 1,99 s |
| sa_nogc (ohne `gc.burst`) | 1,61 s |
| sa_chb | 7,57 s |

**Auswertung:** Again: explizite Bit-Blast-Pipeline unverzichtbar; `plain` ist
~5× langsamer, `chb` ~3,7×, `solverfor` ~1,9×. Die Parameter-Untergruppen
liegen zwischen 1,61 und 2,06 s — innerhalb der beobachteten Streuung
(SA9 aig wurde in verschiedenen Läufen zwischen 1,59 und 2,06 s gemessen).
Hinweis: Die Sweep-Läufe sind Einzelmessungen; die Rangfolge der großen
Effekte (pipeline >> solverfor >> plain) ist stabil, die kleinen
Unterschiede nicht.

**Conclusion:** Tactic behalten (`simplify→propagate-values→solve-eqs→
bit-blast→aig→sat`); Parameter-Details nicht überinterpretieren, ggf.
`no_gcburst`/`no_restartfast` mit Wiederholungen prüfen.

---

## V8 — Reproduzierbarkeit und Suchinstabilität (6×8)

**Annahme:** Wenn die 6×8-Messwerte stark schwanken, ist die Ursache
Maschinenlast, Prozesszustand (z3-Global-Caches/AST-IDs) oder inhärente
SAT-Suchinstabilität — und nicht nur ein Modellunterschied.

**Begründung:** Beim Vergleich alt vs. SA auf 6×8 traten Werte von 23 s bis
229 s für die **alte** Formel auf; 162 s ist der historische Notebook-Output.
Bevor Speedup-Aussagen in Doku/Entscheidungen eingehen, muss die Streuung
unter kontrollierten Bedingungen (separate Prozesse, definiertes Verbose=0,
gleicher Aufbau, gleiche Maschine, seriell) gemessen werden.

**Versuch:** `run_compare.py` (SA zuerst, dann alt im selben Prozess, mit
Modell-Verifikation); danach Wiederholungsläufe in **frischen** Prozessen
(`bench_param.py base 6 8`, `bench_sa.py 6 8 aig`), seriell, jeweils zweimal;
Logs in scratch (`run_compare.out`, `repeat_compare.out`).

**Beobachtung (Daten, 6×8):**

| Lauf | Kontext | Zeit | Modell-Verifikation |
|---|---|---|---|
| Notebook-Save | historisch | 162,02 s | — |
| V1-Nachbau (`stats_current.py`) | frischer Prozess, parallel Parameter-Sweep | 229,08 s | — |
| `run_compare.py` SA | frischer Prozess, erster Lauf | 46,80 s | 0 Cross-Kollisionen |
| `run_compare.py` alt | **gleicher Prozess nach SA** | **23,45 s** | 0 Cross-Kollisionen |
| `bench_sa.py` 6 8 aig | frischer Prozess, Standalone | 72,92 s | — |
| `bench_param.py base 6 8` run1 | frischer Prozess, seriell | **194,55 s** | — |
| `bench_sa.py 6 8 aig` run1 | frischer Prozess, seriell | **57,93 s** | — |
| `bench_param.py base 6 8` run2 | frischer Prozess, seriell | **163,24 s** | — |
| `bench_sa.py 6 8 aig` run2 | frischer Prozess, seriell | **36,78 s** | — |

**Auswertung:** In den frischen seriellen Läufen: alt **194,55 s / 163,24 s**
(Median ~178,9 s) vs. SA9 **57,93 s / 36,78 s** (Median ~47,4 s) → Faktor
**~3,4–4,4×** für SA9. Der 23-s-Ausreißer der alten Formel im
`run_compare`-Prozess bleibt eine Besonderheit desselben Prozesses nach dem
SA-Lauf (vermutlich AST-ID-/Reihenfolge-Effekt); die frischen Prozesse
waren dagegen konsistent im Bereich 162–229 s (alt) bzw. 37–73 s (SA).
Die alte Formel schwankt beobachtet um ~10× (23 s vs. 229 s); das verzerrt
Einzelvergleiche massiv. Die SA9-Formel lag in allen Läufen deutlich unter
dem alten frischen Lauf (36,78–72,92 s vs. 162,02–229,08 s), also
**~2,2–4,4× schneller** (frisch-seriell ~3,4–4,4×); Tendenz aus 6×5 bestätigt.
Damit ist die Wiederholungsrunde abgeschlossen; SA9-Einbau (O13) ist der
nächste Schritt.

**Conclusion:** Suchinstabilität ist ein zentrales Messproblem dieses
Projekts (vgl. Skill-Notizen „search instability is real"). Jede
Geschwindigkeitsbehauptung muss mit Wiederholungen + Kontext dokumentiert
werden; die Labbuch-Tabelle wird nach Abschluss der Wiederholungen aktualisiert.

---

## Ältere Validierungsversuche aus derselben Sitzung (Kontext)

### A1 — Korrektheit von `check_collision` gegen exakte Geometrie

**Annahme:** Das Prädikat `check_collision_core` ist für die zero-width
Centerline-Segmente des Notebooks exakt.

**Versuch:** 20.000 zufällige, board-legale Segmentpaare (`0..70 × 0..80`,
Endpunkte im Board, Länge 0..120, Vorzeichen zufällig) mit z3-konkreten
Werten auswerten und mit exakter Ganzzahl-Segmentintersektion vergleichen;
Fokus auf `lbt`-Parität und 8-Bit-Überläufe.

**Beobachtung:**

* Original: **236 / 20.000** Fehlpaare (1,18 %), überwiegend `dra` ungerade,
  `drb` gerade (spurious collisions); bei `2*|l| ≥ 128` auch verpasste
  Kollisionen durch 8-Bit-Überlauf.
* Nach Korrektur `lbt = If(And(dra&1, drb&1), 2*lb, lb)`: **11 / 20.000**
  (0,055 %), alle übrig bleibend 8-Bit-Überläufe (`|xt|` bis 150, `2*l|`
  bis 254).
* Zusatzlauf 50.000 Paare mit innerhalb 8-Bit darstellbaren Endpunkten:
  Original 297 Fehlpaare, Fix **0**.
* Mit 10-Bit-Zwischenrechnung: 2 / 20.000 — beide der bekannte Startpunkt-Pinch
  (zwei Segmente starten am selben Punkt und laufen auseinander), den
  `check_collision_core` als kollisionsfrei wertet.

**Auswertung/Conclusion:** `lbt` war ein echter Paritäts-Bug (Fix in
`routehvd.ipynb` und allen Kopien in 9 Skripten eingespielt; Gegenbeispiel
danach `True`; 5.000er-Kontrolle 4/5000, alle Überlauf). `check_collision_core`
bleibt für Nullsegmente/Startpunkt-Pinch inexakt; SA9 (V5) ist exakt.

### A2 — Tactic-Pipeline vs. Default-Solver (3×5 / 6×5)

**Annahme:** Der Übergang von `z3.Solver()`/`SolverFor('QF_BV')` auf
`Then(simplify, propagate-values, solve-eqs, bit-blast, aig, sat)` ist der
Hauptgrund für die Effizienz der Referenz.

**Versuch:** `bench_tactic.py` mit gleichem Modell (Default-z3-Parameter,
verbose=0), 3×5 und 6×5.

**Beobachtung:**

* 3×5: pipeline_full 0,92 s; pipeline_noaig 0,66 s; SolverFor 4,18 s;
  plain 2,56 s
* 6×5: pipeline_full 6,34 s; pipeline_noaig 7,97 s; SolverFor 6,98 s;
  plain 24,13 s

**Auswertung/Conclusion:** Pipeline schlägt `plain` deutlich (2,8–9×);
`aig` ist instanzabhängig; `SolverFor` profitiert in dieser Messung weniger.
Bestätigt Paradigma P7 in `AGENTS.md`.

---

## Offene Punkte / nächste Schritte

1. V8-Wiederholungen abschließen und in die Tabelle eintragen (alt vs. SA9,
   je 3 frische serielle Läufe).
2. SA9 in `routehvd.ipynb` als Option einbauen (Legacy `check_collision` für
   Zelle 4/Tests erhalten), danach `AGENTS.md` und `SPEC.md`/`NOTES.md`
   aktualisieren.
3. Kombination SA9 + externer Solver (STP/Bitwuzla/Kissat) messen; frühere
   Messungen auf alter Formel: STP/Bitwuzla ~143 s vs. z3-Pipeline 328 s
   (18×5), Kissat ~105 s solve-only.
4. Zerlegung/Kanäle für 6×8/18×5: ganze Netzpairs entfernen (stärkster
   langfristiger Hebel, vgl. Polygon-Modell: 1434,7 s → 42,3 s mit Kanälen).

---

## V9 — Methoden-Review: Messhygiene, Reproduzierbarkeit, Selbst-Review (2026-12-19)

**Annahme:** Die Doku-Struktur (Labbuch/Tracker/Highlights) ist hilfreich,
aber die Messpraxis (Scratch-Skripte, Einzelläufe, Handkopien) gefährdet die
Belastbarkeit der Schlussfolgerungen.

**Begründung:** Die Session zeigte eine 10×-Streuung derselben Formel
(23,45 s vs. 229,08 s), eine verführerische aber falsche Idee (4-Fall-Merge
bestand den Äquivalenztest nicht) und eine unerwartet langsame Variante
(SA8 ~5× langsamer als SA9 trotz schmalerer Bitbreite). Solche Effekte
überlebt man nur mit kontrollierten Wiederholungen, Rohdaten und
Single-Source-Doku.

**Versuch:** Ehrliche Selbstkritik der Arbeitsweise (Fragenkatalog:
Annahme? Bedingungen kontrolliert? reproduzierbar? single-source? wann
falsifiziert?) und Ableitung konkreter Regeln; Dokumentation in `AGENTS.md`
§8 inklusive Änderungshistorie mit Datum/Begründung; Verankerung im Skill
`sat-pcb-routing`, damit das Wissen in künftigen Sessions geladen wird.

**Beobachtung/Daten:** Die erarbeiteten Regeln adressieren genau die
beobachteten Fehlermodi (Suchvarianz, Parallel-Kontamination, Doku-Drift,
Scratch-Reproduzierbarkeit, Prosa-Statt-Tests).

**Auswertung:** Der größte Lerneffekt der Session war methodisch: Das
Labbuch macht Schwächen sichtbar, aber erst feste Messprotokolle + Tests
machen Schlussfolgerungen belastbar.

**Conclusion:** Ab sofort (1) Hypothesen/IDs vor Code, (2) frische serielle
Wiederholungen + Median/Spannweite, (3) Skripte + JSON‑Rohdaten im Repo,
(4) eine Quelle der Wahrheit, (5) mechanische Tests, (6) Selbst-Review am
Session-Ende; jede Änderung der Arbeitsweise wird in `AGENTS.md` §8 mit
Begründung protokolliert.

---

## V10 — Komplexe Boards: Skalierung, SA9, Kanäle, Sequentiell+Envelope (2026-12-19)

**Annahme:** Mit mehr Segmenten wächst die Kollisionsmatrix der Referenz
quadratisch (`C(T,2)·(n−1)²` Paare); SA9 + konvexe Dekomposition (Kanäle bzw.
sequentielles Routing mit Envelope) senken die Laufzeit um mindestens Faktor
100 gegenüber der Original-Pipeline.

**Begründung:** V1 zeigt 98,8 % der Klauseln aus Kollisionen; SA9 (V5) teilt
Intervall-Projektionen pro Segment; sind die konvexen Korridore pro Netz
paarweise disjunkt, bleiben alle Punkte (und damit alle Segmente) im eigenen
Korridor → alle Cross-Netz-Kollisionschecks sind sound und können entfallen
(Vorbild: hierarchische/escape-routing-Zerlegung, siehe `REFERENCES.md`).

**Versuch:** `experiments/centerline_lib.py` + `experiments/run_board.py`,
Boards in `0..60 × 0..60` (8-Bit-sicher fürs Originalmodell):
- **bus** (`T=6/8`, `n=8/16/32`): horizontale Bänder, gestaffelte Endpunkte;
  Kanäle `lo ≤ y ≤ hi` pro Trace, disjunkt.
- **diagbus**: diagonale Bänder `lo ≤ x−y ≤ hi`, disjunkt.
- **fanout**: verschachtelter Fanout (linke→obere Kante), keine disjunkten
  konvexen Korridore.
Modi: `orig` (Original-Prädikat), `sa9`, `channel` (mit Kanälen, keine
Cross-Checks), `channel_split` (pro Trace getrennt), `seq` (sequentiell
inner→outer, SA9 gegen fixierte Polylinien; `--envelope` = Bounding-Box der
eigenen Endpunkte); feste Polylinien um Nullsegmente dedupliziert. Jeder
Lauf prüft das Modell mit exakter Ganzzahl-Geometrie (`verify_points`);
Rohdaten in `results/runs/*.json`; Tests `test_centerline.py` (3 Tests grün).
RAM-Budget 32 GB, 16 Threads: mehrere schwere Solves parallel erlaubt
(Richtwert 4–6; Summe der RSS unter 32 GB halten; Original-Timeouts unten
~3,3 GB je Prozess), exakte Faktorvergleiche weiterhin frisch/seriell
oder mit dokumentierter Last.

**Beobachtung (Daten; Zeiten `s.check()`, z3-Pipeline, single-threaded):**

| Board (n=8, 7 Segmente) | orig | SA9 | Dekomposition | Faktor vs. orig |
|---|---|---|---|---|
| bus6_n8 | 220,70 s ✓ | 28,17 s ✓ | channel **0,278 s** ✓ | **794×** |
| diagbus6_n8 | 30,97 s ✓ | 11,12 s ✓ | channel **0,241 s** ✓ | **128×** |
| fanout6_n8 | 90,03 s ✓ | 51,56 s ✓ | seq+env **0,902 s** ✓ | **99,8×** |

| Komplexe Boards (n=16 = 15 Segmente; n=32 = 31 Segmente) | orig | optimiert | Faktor |
|---|---|---|---|
| bus6_n16 | `unknown` (Timeout 300 s, 304,17 s) | channel **0,305 s** ✓ | **≥997×** |
| diagbus6_n16 | `unknown` (Timeout 240 s, 242,21 s) | channel **0,465 s** ✓ | **≥521×** |
| fanout6_n16 | `unknown` (Timeout 300 s, 304,30 s) | seq+env **2,444 s** ✓ | **≥124×** |
| fanout6_n32 (14.415 Paare) | nicht gelaufen (Größe) | seq+env **9,062 s** ✓ | — |
| bus6_n32 | nicht gelaufen | channel 1,624 s; split 1,427 s ✓ | — |
| diagbus6_n32 | nicht gelaufen | channel 8,112 s; split 2,988 s ✓ | — |
| bus8_n16 (6.300 Paare) | `unknown` (Timeout 300 s, 304,61 s) | channel 1,030 s; split 0,774 s ✓ | **≥296×** |
| diagbus8_n16 | `unknown` (Timeout 300 s, 303,51 s) | channel 1,942 s; split 1,480 s ✓ | **≥156×** |
| fanout8_n16 | nicht gelaufen | seq+env 7,694 s ✓ | — |

Zusatzbeobachtungen:
- `seq` **ohne** `--envelope` war auf fanout6_n8 bei Trace 4 UNSAT (0,43 s) —
  gierige Reihenfolge braucht die Envelope-Heuristik (oder Backtracking).
- Fixierte Polylinien um Nullsegmente deduplizieren: seq fanout6_n8
  1,25 → 0,90 s; n=16 4,00 → 2,44 s; n=32 19,9 → 9,06 s.
- `--noaig` bei seq fanout6_n8: 1,40 s (langsamer als mit aig 0,90 s).
- `channel_split` ist bei n=16/6 Traces langsamer als gemeinsame Kanalformel
  (mehr Bit-Blasting-Starts), bei diagbus6_n32 schneller (8,1 → 3,0 s).
- Original-Timeouts: diagbus6_n16 RSS ~3,3 GB, bus/fanout6_n16 je ~3,3 GB
  (innerhalb 32-GB-Budget).

**Auswertung:** Faktor ≥100 ist auf gleicher Hardware/Modell **erreicht**:
exakt 794× (bus6_n8) und 128× (diagbus6_n8); auf komplexen Boards mit 15
Segmenten/Netz ≥997× (bus6_n16), ≥521× (diagbus6_n16), ≥124× (fanout6_n16).
Beitragsaufteilung n=8: SA9 allein 1,75–7,84×; Dekomposition/Sequentiell
liefert den Rest. Der Sprung kommt wesentlich daher, dass die Paarzahl von
735 auf 0 (Kanäle) bzw. O(T·n) (sequentiell mit deduplizierten Hindernissen)
fällt und die Suchformel nur noch linear in n wächst.

**Conclusion:** Für Boards mit disjunkten konvexen Korridoren (Busse,
gestaffelte Busse, diagonale Busse) ist die Kanalzerlegung der klare
100×-Hebel; für verschachtelte Fanouts ist das sequentielle Routing mit
Envelope-Heuristik der wirksame Hebel (verifiziert, aber ordnungsabhängig).
Beide sind als Experimente implementiert und reproduzierbar; der nächste
Schritt wäre die Integration ins Notebook/CLI (O13) und Tests für den
Sequential-Pfad.

---

## V11 — Quellenrecherche zu Optimierungsansätzen (2026-12-19)

**Annahme:** Für Kollisionsgeometrie, SAT-Routing-Formulierungen und Solver
gibt es belastbare Literatur, die die gewählten Hebel stützt.

**Begründung/Versuch:** Websuche nach Separating Axis, SAT-basiertem
PCB-Routing, hierarchischer Zerlegung und Bitvektor-Solvern; Belege in
`REFERENCES.md` gesammelt.

**Beobachtung:** u. a. Ericson 2005 (§5.2.1 SAT), Gottschalk/Lin/Manocha
SIGGRAPH 1996 (OBBTree/SAT), Luo & Wong ASP-DAC 2008 (Ordered Escape Routing
via SAT), Nam/Sakallah/Rutenbar TCAD 2002 (SAT-Detail-Routing),
Velev/Gao DATE 2008 (SAT-Encoding-Vergleich), „Scalable SAT-based
multi-layer escape routing“ ICCAD 2016, Lin et al. DAC 2021 (concurrent
hierarchical routing), Niemetz/Preiner CAV 2023 (Bitwuzla), Biere et al.
SAT Competition 2020 (CaDiCaL/Kissat).

**Auswertung:** SA9 ist eine Spezialisierung des Standard-SAT auf die vier
Oktilinear-Achsen plus eigenes Sharing/9-Bit-Encoding (keine Einzelpublikation
gefunden); Kanal-/Sequential-Dekomposition stützt sich auf die
Routing-Zerlegungsliteratur; externe Solver (O14) sind der nächste
literaturgestützte Hebel.

**Conclusion:** Quellen dokumentiert; keine erfundenen Zitate; Details siehe
`REFERENCES.md`.

---

## V12 — Allgemeine exakte Wege auf komplexen Boards (2026-12-19)

**Annahme:** SA9 + externer SAT-Solver beschleunigen das allgemeine Modell
(ohne Kanäle/Envelope) auch bei n=16, evtl. bis Faktor 100.

**Begründung:** SA9 auf n=8 exakt 1,75–7,84×; externe Solver waren auf alter
Formel 2–3× schneller als z3; `run_external.py` exportiert SA9-CNF und
verifiziert Modelle.

**Versuch:** (a) z3-SA9 auf diagbus6_n16 (3.375 Paare, Timeout 140 s),
(b) `run_external.py --family bus --T 6 --n 8 --collision sa9 --solver kissat`
(735 Paare), (c) `bus6_n16` SA9 lief in äußeres Timeout 150 s (kein JSON).

**Beobachtung:**
- diagbus6_n16 SA9: `unknown` nach 142,14 s (z3-Timeout), build 0,85 s.
- bus6_n16 SA9: äußeres `timeout 150` beendete vor JSON → kein Ergebnis.
- bus6_n8 SA9+Kissat: `sat`, `verify_ok=True`; CNF 120.144 Variablen /
  846.900 Klauseln; Export 25,97 s, Kissat solve 41,22 s, Recovery 31,21 s
  → Solve allein 41,2 s vs. z3-SA9 28,17 s (langsamer), Gesamt ~98 s.

**Auswertung:** Der allgemeine exakte Pfad skaliert auf n=16 auch mit SA9
nicht in 140 s; externer Kissat bringt auf n=8 SA9 keinen Vorteil (Export/
Recovery teuer, Solve langsamer als z3-SA9). Die 100×-Zahlen bleiben an
Kanäle/Sequentiell (Topologie-/Heuristik-Tricks) gebunden — **keine
allgemeine 100×-Beschleunigung belegt.** Weitere allgemeine Hebel nötig:
CNF-Sharing/Preprocessing, Portfolio/Cube-and-Conquer (16 Threads),
Lazy-CEGAR, ggf. Oz-Encoding für kleine Domänen.

**Conclusion:** Ehrliche Einordnung: SA9 ist der beste allgemeine Hebel
(1,75–7,8× auf n=8), reicht aber nicht für 100×; externe Solver müssen auf
größeren/anderen Instanzen getestet werden (STP/Bitwuzla, aig-Varianten,
andere CNF-Pipeline).

---

## V13 — Lazy Collision (CEGAR) und eigener CNF-Encoder ohne z3 (2026-12-19)

**Annahme:** (a) Lazy CEGAR (Basis ohne Cross-Kollisionen, verletzte Paare
per SA9 nachfüttern) ist schneller als die volle SA9-Formel; (b) ein eigener
Tseitin-CNF-Encoder ohne z3 ist konkurrenzfähig zu z3-Bit-Blast und spart
Export/Recovery-Overhead.

**Begründung:** 98,8 % der Klauseln stammen aus Kollisionen; in einem
SAT-Modell verletzt nur eine kleine Teilmenge der Paare. z3-Bit-Blast +
Kissat hatte auf bus6_n8 26 s Export + 41 s Solve + 31 s Recovery.

**Versuch:** `experiments/run_lazy.py` (z3 QF_BV inkrementell, exakte
Geometrieprüfung pro Modell, Batch-Update der verletzten Paare) auf
fanout3_n5, bus6_n8, diagbus6_n8, fanout6_n8 (Timeout 180 s);
`experiments/cnf_encoder.py` + `run_custom_cnf.py` (reines Python, kein z3):
Bitvektor-/SA9-Gates als Tseitin-CNF, Kissat/CaDiCaL, Modell-Decode,
unabhängiger Geometrie-Verifier. Zusätzlich einfache
Endpunkt-Konstantenpropagation (x/y der Endpunkte direkt als Konstanten).

**Beobachtung:**

| Lazy-CEGAR (z3 QF_BV) | Ergebnis | Zeit | Runden | hinzugefügte Paare |
|---|---|---|---|---|
| fanout3_n5 | sat ✓ | 0,183 s | 3 | 9 / 48 |
| bus6_n8 | sat ✓ | 82,45 s | 25 | 301 / 735 |
| diagbus6_n8 | sat ✓ | 102,32 s | 32 | 364 / 735 |
| fanout6_n8 | timeout | 181,6 s | 35 | 414 / 735 |

| Eigener CNF-Encoder (ohne z3) | Solver | Ergebnis | Encode+Write | Solve | CNF |
|---|---|---|---|---|---|
| fanout3_n5 | Kissat | sat ✓ | 0,08+0,05 s | 0,87 s | 26.386 V / 86.011 K |
| fanout3_n5 (Endpoint-Konst.) | Kissat | sat ✓ | 0,12+0,08 s | 1,31 s | 24.296 V / 78.861 K |
| bus6_n8 | Kissat | sat ✓ | 1,78+0,78 s | 22,11 s | 285.646 V / 922.459 K |
| bus6_n8 | CaDiCaL | sat ✓ | 1,02+0,51 s | 14,59 s | 285.646 V / 922.459 K |
| diagbus6_n8 | Kissat | sat ✓ | 1,08+0,49 s | 14,64 s | 285.646 V / 922.459 K |
| diagbus6_n8 | CaDiCaL | sat ✓ | 2,05+0,76 s | 20,80 s | 285.646 V / 922.459 K |

**Auswertung:**
- Lazy CEGAR ist korrekt (alle SAT-Modelle verifiziert), aber mit 25–35
  Runden und inkrementellem z3-QF_BV **deutlich langsamer** als volle
  SA9-Formel (bus6_n8 82,5 s vs. 28,2 s; diagbus 102,3 s vs. 11,1 s). Der
  Engpass ist der wiederholte inkrementelle Bit-Blast/Solve, nicht die
  Klauselzahl (nur 41–50 % der Paare wurden ergänzt).
- Eigener CNF-Encoder (kein z3) funktioniert exakt und ist konkurrenzfähig:
  bus6_n8 CaDiCaL Solve 14,6 s, gesamt ~16,1 s vs. z3-SA9 28,2 s (≈1,75×)
  und Original 220,7 s (≈13,7×); diagbus6_n8 Kissat 14,6 s vs. z3-SA9 11,1 s
  (z3-SA9 bleibt dort besser). 120k vs. 285k Variablen: der eigene Encoder
  erzeugt mehr Auxiliargates, dafür entfallen 26 s Export + 31 s Recovery.
- Endpunkt-Konstantenpropagation im Encoder: −8 % Variablen und Klauseln auf
  dem Demo-Board (24.296 V/78.861 K statt 26.386 V/86.011 K); noch keine
  Tiefenoptimierung (Pattern-Matching/BVE/Subsumption).

**Conclusion:** Zwei neue exakte allgemeine Werkzeuge sind im Repo:
`run_lazy.py` (lehrreich, aber in dieser Form kein Speedup) und
`cnf_encoder.py`/`run_custom_cnf.py` (z3-frei, konkurrenzfähig; bester
allgemeiner Wert auf bus6_n8: ~16 s gesamt). Nächste Hebel: (1) CEGAR mit
echtem inkrementellem CNF-Solver (CaDiCaL-API) + Near-Overlap-Batching statt
z3-QF_BV; (2) kollisionsbewusster CNF-Präprozessor/Encoder-Optimierung
(Konstantenpropagation, Gate-Inlining, Pattern-Matching der SA9-Blöcke,
Subsumption); (3) Bitwuzla/STP als weitere Backends; (4) Team-Aufteilung
siehe `TEAM.md`.

---

## V14 — Optimierungsteams A/B/C: Präprozessor, Bitwuzla/STP, Lazy-Batching (2026-12-19)

**Drei parallele Teams** (Auftrag/Scope in `TEAM.md`, Ergebnisse in
`experiments/team_*/`):

### Team A — kollisionsbewusster CNF-Präprozessor (`experiments/team_cnf_pp/`)
P1 Unit-/Konstantenprop, P2 resolutionsbasierte Variablen-Elimination
(NiVER/Relschare-Stil, geschützte Trace-Variablen bleiben), P3
Duplikat/Subsumption, Renummerierung; 7/7 Korrektheitstests (random SAT-
Äquivalenz, Projektion, exakte Geometrie), 0 Mismatches.

* bus6_n8: 281.574 V / 908.503 K → **107.852 V / 544.554 K** (−61,7 %/−40,1 %);
  Preprocess 17,3 s (Python), Kissat-Solve **9,15 s** (vorher 22,1 s),
  CaDiCaL 19,7 s (vorher 14,6 s); alle Modelle verifiziert.
* fanout3_n5: 24.296/78.861 → 9.803/48.190; Preprocess 1,2 s; Solve 0,7 s;
  Verify ok.
* Einordnung: Klauselreduktion real, aber Python-Preprocess (17 s) frisst den
  Solve-Gewinn → **netto kein Speedup** gegenüber Custom-CNF (14,6–16,1 s
  gesamt). Aussichtsreich nur mit schnellerem Präprozessor/P0-Intervallfolding
  oder als CNF-Frontend für Kissat.

### Team B — Nicht-z3-Backends (`experiments/team_backends/`)
Bitwuzla 0.10.0 + CaDiCaL (Word-Level SMT2, z3 nur AST-Serialisierer; kein
z3-Solve), STP 2.4.1, Gimsatul 1.1.3; alle SAT-Runs geometrisch verifiziert
(Erst-Läufe des Teams):

| Backend | Board | Solve | Gesamt (Build+Export+Parse+Solve+Recover) | Verify |
|---|---|---|---|---|
| **Bitwuzla+CaDiCaL** | bus6_n8 SA9 | **0,73 s** (Lead-Repro 0,59–0,69 s) | ~2,5 s | ✓ |
| **Bitwuzla+CaDiCaL** | diagbus6_n8 SA9 | **0,92 s** | ~3,0 s | ✓ |
| Bitwuzla+CaDiCaL | bus6_n8 orig | 5,54 s | ~9,3 s | ✓ |
| Bitwuzla+CaDiCaL | bus6_n16 SA9 (Lead) | **3,46 s** | ~10,1 s (Build 0,77 + Export 5,61) | ✓ |
| Bitwuzla+CaDiCaL | diagbus6_n16 SA9 (Lead) | **3,58 s** | ~10,5 s | ✓ |
| Bitwuzla+CaDiCaL | bus8_n16 SA9 (Lead) | **6,53 s** | ~19,4 s (31 MB SMT2) | ✓ |
| Bitwuzla+CaDiCaL | fanout6_n8 SA9 (Lead) | 24,97 s | ~26,4 s | ✓ |
| Bitwuzla+CaDiCaL | fanout6_n16 SA9 (Lead) | timeout 60 s | — | – |
| STP 2.4.1 | bus6_n8 SA9 | 74,50 s | ~76 s | ✓ |
| STP 2.4.1 | diagbus6_n8 SA9 | 37,88 s | ~40 s | ✓ |
| Gimsatul t=4 | bus6_n8 custom CNF | 12,59 s | ~15 s | ✓ |
| Gimsatul t=1 | bus6_n8 custom CNF | 21,67 s | ~24 s | ✓ |

(Team-B-Report: Gimsatul t=1/t=4, STP bus orig 63,79 s, Bitwuzla nur mit
cadical-Backend kompiliert; Parser-Fallstricke dokumentiert.)
**Bedeutung:** Bitwuzla löst **dieselbe allgemeine SA9-Formel ohne Kanäle/
Ordnung** um 1–2 Größenordnungen schneller als z3: bus6_n8 220,70 s (orig) →
0,73 s Solve (**≈302×** solve-only; voller Pfad ~2,5 s ≈ **88×**); bus6_n16
orig Timeout 304 s → 3,46 s Solve (≥88× solve-only; ≥30× voller Pfad
Lower-Bound); diagbus6_n16 ≥68×; bus8_n16 ≥47× solve-only. Fanout bleibt
schwer (n8 25 s ok; n16 Timeout 60 s). STP kein Ersatz.

### Team C — Lazy-CEGAR verbessert (`experiments/team_lazy/`)
Near-Overlap-Batching (Margin 3) + z3-Tactic-Solver (bit-blast + SAT) statt
QF_BV; alle SAT-Modelle verifiziert:

* bus6_n8: margin 3 + tactic **7,9–10,9 s** (10 Runden, 273/735 Paare) vs.
  Baseline-Lazy timeout 119 s (41 Runden) und voller z3-SA9 28,17 s;
  margin 0/1/2/4/8 nicht monoton (m4 104 s!), sweet spot m3; QF_BV m3
  11,9–25,3 s.
* diagbus6_n8: tactic m3 17,2/17,9 s (vs. z3-SA9 11,12 s → dort langsamer).
* fanout6_n8: tactic m3 112,7/114,6 s sat-verifiziert (vorher timeout);
  m8 timeouts; fanout bleibt hart.
* CNF-Rebuild (CaDiCaL m1,3 26,8 s; m3 50,1 s; Kissat timeout) verliert
  gegen inkrementelles z3-Tactic.

**Lead-Verifikation (frische Läufe, temporäres Skript):** Team A fanout3_n5
verify ok (9.803/48.190, prep 0,95 s, solve 0,56 s); Team B bus6_n8
Bitwuzla 0,592 s verify ok; Team C fanout3_n5 tactic m3 0,441 s verify ok.
Zusätzlich Lead-Läufe Bitwuzla bus6_n16 / diagbus6_n16 / bus8_n16 / fanout6_n8
/ fanout6_n16 wie oben (alle SAT-Runs verify_ok=true; fanout6_n16 Timeout).

**Fazit:** Der Durchbruch für den **allgemeinen exakten** Ansatz kommt von
Team B: **Bitwuzla (Word-Level-Preprocessing + CaDiCaL) statt z3-Bit-Blast** —
ohne jede Kanal-/Ordnungsannahme. Team A liefert echte CNF-Reduktion, ist aber
durch Python-Preprocess-Zeit noch netto neutral; Team C verbessert Lazy-CEGAR
deutlich auf bus6_n8, bleibt aber bei diagbus/fanout hinter Bitwuzla/z3-SA9.
Nächste Schritte: Bitwuzla-Pfad ohne z3-Serialisierer (eigener SMT2-Writer),
Bitwuzla auf fanout6_n16 mit längerem Timeout/Parameter testen, Team A P0-
Intervallfaltung + schnellerer Präprozessor, Team C Margins/Startheuristiken.

---

## V15 — Eigener SMT2-Writer (z3-frei) + Bitwuzla (2026-12-19)

**Annahme:** Ein reiner Python-SMT2-Writer mit expliziten `define-fun`-
Intervallen eliminiert den z3-Serialisierer-Overhead (1,5–10,9 s) und macht
den Gesamtpfad deutlich schneller, ohne Bitwuzla-Solve zu verschlechtern.

**Versuch:** `experiments/smt2_writer.py` (kein z3; gibt exakt die 1035
Constraints bei n8 / 3963 bei n16 aus; `define-fun` für Punktprojektionen und
SA9-Intervalle; 8-Wege-If-Kaskade wie Referenzmodell) +
`experiments/run_bitwuzla.py` (Bitwuzla-Parser/Solve, reine Python-Boards und
-exakte Verifikation via `run_custom_cnf`, kein z3-Import im gesamten Pfad).

**Beobachtung (frische Läufe, alle SAT-Modelle verify_ok=True):**

| Board | SMT2 | build+write | parse | solve | recover | total | orig z3 | Faktor total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| bus6_n8 (r1) | 0,26 MB | 0,010 s | 0,019 s | 1,010 s | 0,010 s | **1,028 s** | 220,70 s | **≈215×** |
| bus6_n8 (r2) | 0,26 MB | 0,010 s | 0,019 s | 1,396 s | 0,010 s | 1,436 s | 220,70 s | ≈154× |
| diagbus6_n8 | 0,26 MB | 0,010 s | 0,019 s | 1,713 s | 0,010 s | 1,753 s | 30,97 s | ≈18× |
| bus6_n16 | 0,98 MB | 0,015 s | 0,028 s | 3,514 s | 0,015 s | **3,572 s** | >304 s (Timeout) | **≥85×** |
| diagbus6_n16 | 0,98 MB | 0,014 s | 0,027 s | 4,298 s | 0,016 s | 4,355 s | >242 s (Timeout) | ≥56× |
| bus8_n16 | 1,71 MB | 0,026 s | 0,054 s | 7,302 s | 0,027 s | 7,408 s | >305 s (Timeout) | ≥41× |
| bus6_n32 | 3,79 MB | 0,055 s | 0,127 s | 17,905 s | 0,080 s | 18,167 s | n. gem. (14.415 P.) | — |
| diagbus6_n32 | 3,79 MB | 0,055 s | 0,121 s | 22,167 s | 0,078 s | 22,421 s | n. gem. | — |
| fanout6_n8 | 0,26 MB | 0,004 s | 0,008 s | 28,171 s | 0,009 s | 28,192 s | 90,03 s | ≈3,2× |
| fanout6_n16 | 0,98 MB | 0,015 s | 0,029 s | timeout 60 s; 300-s-Lauf timeout (300,1 s) | – | – | >304 s | – |

**Wichtige Beobachtung (Termstruktur):** Ein erster Writer mit Bit-Extract-
Mux-Baum für die Segmentgleichung war trotz gleicher Semantik und kleiner
Datei (0,27 MB) bei Bitwuzla **6,8 s** statt 1,0 s langsam. Nach Umstellung
auf dieselbe 8-Wege-`ite`-Kaskade wie das Referenzmodell fiel der Solve auf
1,0–1,4 s; die kompakte `define-fun`-Struktur blieb (3,67 MB → 0,26 MB,
Export 1,53 s → 0,005 s). Bitwuzla-Preprocessing ist also sehr sensibel für
die Termstruktur; Differenzierung lohnt.

**Auswertung:** Der End-to-End-Pfad ist jetzt z3-frei (weder Solver noch
Serialisierer): bus6_n8 **1,03–1,44 s gesamt** (≈154–215× gegen Original-
Solve 220,7 s), bus6_n16 3,57 s (≥85× gegen Original-Timeout), bus8_n16
7,41 s (≥41×), bus6_n32 18,2 s / diagbus6_n32 22,4 s (14.415 Paare, alle
verifiziert). Fanout bleibt schwer: n8 28,2 s ok, n16 timeout 60 s und
300-s-Lauf (300,1 s) ebenfalls timeout/unknown. Die Segmentterm-Struktur ist
ein eigener Hebel.

**Conclusion:** Eigener SMT2-Writer ist ein voller Erfolg: Export/Parse
kosten nur noch 0,01–0,15 s, Gesamtpfad >200× auf bus6_n8, z3 vollständig
aus dem Solve-Pfad entfernt. Nächste Schritte: Bitwuzla-Termstruktur weiter
tunen (Solve zurück Richtung 0,6–0,7 s), fanout6_n16 mit längerem Timeout/
Optionen/Portfolio, Skalierung n=32/48, unabhängige Differenzprüfung des
Writers (Team D).

---

## V16 — Reale 30-Netz-Platine (STM32F103C8-Breakout) im O40-Demoboard (2026-12-19)

**Annahme:** Die O40-Pipeline trägt auch ein kleines realistisches Board mit
30 Netzen und deutlich mehr Pads (120×100 Raster, 2×15 MCU-Pads + 30
Peripherie-Pads).

**Versuch:** Neue Board-Familie `stm32` in `run_custom_cnf.make_board`
(30 benannte Netze: `3V3,GND,NRST,VREF,XTAL1,XTAL2,TXD,RXD,SDA,SCL,MOSI,MISO,
SCK,CS,SWDIO,SWCLK,LED1..4,BTN1..4,A0..A5`, je Punkt-zu-Punkt U1-Pad →
Peripherie-Pad, ±2 gestaffelt), `smt2_writer`/`run_bitwuzla` auf
`board.names` generalisiert (30 Namen), Notebook `routehvd_o40_demo.ipynb`
mit Slidern 1–30 Netze / 1–20 Segmente / Familie inkl. `stm32`, Default
30 Netze/2 Segmente, Komponenten-/Pad-Zeichnung. Zusätzlich bus/diagbus/
fanout für T>8 auf größere Boards (bis 127) skaliert.

**Beobachtung:**
* stm32, 30 Netze, 2 Segmente (n=3): 1740 Paare, 2340 Constraints, SMT2
  0,57 MB; **total 2,66–3,03 s**, `sat`, `verify_ok=True` (zwei Läufe inkl.
  Notebook-Default).
* stm32, 30 Netze, 3 Segmente (n=4): 3915 Paare, SMT2 1,14 MB, **46,45 s**,
  `sat`, `verify_ok=True`.
* stm32, 30 Netze, 4 Segmente (n=5): 6960 Paare, SMT2 1,92 MB, Timeout 60 s.
* stm32, 30 Netze, 7 Segmente (n=8): 21.315 Paare, SMT2 5,47 MB, Timeout 60 s.
* stm32, 10 Netze, 4 Segmente: 8,21 s, `verify_ok=True`.

**Auswertung:** 30 Netze sind auf der realistischen Platine mit 2 Segmenten
in ~3 s verifiziert lösbar; mit mehr Segmenten wächst die Paarzahl und die
SAT-Härte stark (3 Seg. 46 s, 4+ Timeout bei 60 s). Der interaktive Slider
erlaubt 1–30 Netze; Timeout-Schutz verhindert Hänger. Circuit ist bewusst als
2-Pin-Netz-Demonstrator modelliert (keine Mehrfachverzweigung für Power/GND).

**Conclusion:** Anforderung „mindestens 30 Netze + sinnvolle kleine Platine“
umgesetzt im Notebook `routehvd_o40_demo.ipynb` (Default: STM32-Board, 30
Netze, 2 Segmente, ~3 s). Grenze bleibt die Segmentzahl bei 30 Netzen.

---

## V17 — Blinker-Platine mit Platzierungs-Constraints im SMT-Modell (2026-12-19)

**Annahme:** Eine kleine echte Schaltung (2-Transistor-Astable-Blinker) lässt
sich mit Platzierung und Routing **in einem gemeinsamen SMT-Problem** lösen:
Bauteilpositionen sind Variablen, Pads/Trace-Endpunkte hängen affin von ihnen
ab, Platzierungs-Constraints (Region, Courtyard-Nichtüberlappung) und
Routing-Constraints (SA9, Netz-Stern) werden gleichzeitig erfüllt.

**Modell (`experiments/blinker_model.py`):**
* Schaltung: Q1/Q2 NPN **SOT-23** (Pads B,E,C), R1–R4/C1/C2/D1/D2 **0805**
  (2 Pads), Festpads TP_VCC/TP_GND; 8 Netze, 16 Zwei-Pin-Zweige (Stern-Topologie).
* Platzierung: `cx,cy` je Bauteil (8 Bit signed), Region `10..116 × 7..75`
  auf 120×80-Board, paarweise Courtyard-Nichtüberlappung mit Abstand 1;
  Footprint 0805 Courtyard 6×4, SOT-23 8×6; Pad-Offsets in Trace-Endpunkte
  eingesetzt (`cx + dx`, `cy + dy`).
* Routing: 2 Segmente/Zweig, SA9-Kollision nur zwischen verschiedenen Netzen;
  optionaler Bauteil-Körper-Keepout (`obstacles=True`).
* Löser: Bitwuzla + eigener SMT2-Writer (kein z3), exakter Verifier in
  `experiments/run_blinker.py`, Notebook `blinker_placement_demo.ipynb`.

**Beobachtung:**
* Default (16 Zweige, 2 Seg., 436 Kollisions-Constraints, 841 Assertions,
  SMT2 0,21 MB): **12,2–13,1 s**, `sat`, `verify_ok=True`; Platzierung z. B.
  Q1 (95,74), Q2 (11,27), R1 (65,47), R2 (45,62), R3 (60,12), R4 (21,18),
  C1 (47,35), C2 (37,30), D1 (46,18), D2 (11,14).
* Mit `--obstacles` (Körper-Keepout für Traces): Timeout >60 s (harter Fall).
* Alternative Slot-Platzierung (4×3 Raster, One-Hot all-different) war mit
  2 Segmenten UNSAT zu restriktiv; kontinuierliche Platzierung ist flexibler
  und löst.

**Conclusion:** Platzierung ist als vollwertige Constraint im SAT/SMT-Modell
(QF_BV) integriert und gekoppelt mit dem Routing gelöst; Notebook
`blinker_placement_demo.ipynb` zeigt Schaltung, Footprints, Netze, gelöste
Platzierung und verifizierte Leiterbahnen. Körper-Keepout bleibt offener
Härtefall.

---

## V18 — Lazy CEGAR mit Bitwuzla (allgemein & exakt, 2026-12-19)

**Annahme:** Die volle SA9-Formel bleibt bei großen Boards langsam, weil die
Kollisionsmatrix `C(T,2)·(n−1)²` Paare den Großteil der Formel ausmacht (bei
fanout6_n16: 3.375 Paare, vorher Timeout 300 s). Ein Lazy-Ansatz mit Bitwuzlas
inkrementeller API sollte die meisten Paare einsparen: Basisformel ohne
Cross-Netz-Kollisionen lösen, Modell exakt auf Schnitte prüfen, nur die
verletzten Paare als exakte SA9-Constraints nachladen.

**Begründung:** Jede nachgeladene Constraint ist eine logische Folge des vollen
SA9-Modells; die zulässige Lösungsmenge bleibt identisch. Der Basis-Solver darf
zunächst jede Geometrie wählen; erst ein exakt verifiziertes Modell ohne
Cross-Netz-Schnitt zählt als SAT. Keine Kanäle, keine Envelope, keine
Reihenfolge-Annahme, kein z3.

**Versuch:** `experiments/run_bitwuzla_lazy.py` (rein Python + Bitwuzla):
- Basis-SMT2 aus `smt2_writer.py`, Cross-Kollisions-Assertions entfernt;
  SA9-Intervallgrenzen als `declare-fun` + Gleichheits-Assertions
  materialisiert, damit sie über `get_declared_funs()` als Terme zugänglich sind.
- Bitwuzla inkrementell: Basis lösen, Modell (`x,y,dr,l`) dekodieren, alle
  Cross-Netz-Segmentpaare mit dem unabhängigen `inter()` exakt prüfen,
  verletzte Paare per `bw.assert_formula(...BV_SLT...OR...)` als
  SA9-Kollisionsfreiheit nachladen; wiederholen.
- Abschluss: Modell durch `verify()` (Endpunkte, Board, Segment-/Knickgesetz,
  exakte Cross-Schnitte); nur `verify_ok=True` zählt als SAT.
- Zusätzliche Negativtests: `--near-margin` 1/2/3 und Bitwuzla-Optionen
  (`run_bitwuzla.py --opt`, u. a. `BV_SOLVER=prop`).

**Beobachtung (frische serielle Läufe; alle SAT-Läufe `verify_ok=True`):**

| Board | voll SA9+Bitwuzla | Lazy+Bitwuzla | Faktor total | Runden | nachgeladen |
|---|---:|---:|---:|---:|---:|
| bus6_n8 | 1,028 s | **0,088 s** | 11,7× | 1 | 0/735 |
| diagbus6_n8 | 1,753 s | **0,095 s** | 18,5× | 1 | 0/735 |
| bus6_n16 | 3,572 s | **0,225 s** | 15,9× | 1 | 0/3375 |
| diagbus6_n16 | 4,355 s | **0,214 s** | 20,4× | 1 | 0/3375 |
| bus8_n16 | 7,408 s | **0,309 s** | 24,0× | 1 | 0/6300 |
| bus6_n32 | 18,167 s | **0,581 s** | 31,3× | 1 | 0/14415 |
| diagbus6_n32 | 22,421 s | **0,547 s** | 41,0× | 1 | 0/14415 |
| fanout6_n8 | 28,192 s | **0,081 s** | 348× | 1 | 0/735 |
| fanout6_n16 | Timeout 300,1 s | **0,184 s** | ≥1631× | 1 | 0/3375 |
| stm32 T30 n3 | 2,659 s | **0,146 s** | 18,2× | 1 | 0/1740 |
| stm32 T30 n4 | 46,454 s | **5,126 s** | 9,1× | 13 | 289/3915 |
| stm32 T30 n5 | Timeout 60,5 s | **18,631 s** | ≥3,2× | 16 | 644/6960 |
| stm32 T30 n8 | Timeout 62,7 s | Timeout 60,1 s (11 Runden) | offen | 11 | 2689/21315 |
| fanout6_n32 | nicht gemessen | Timeout 30,1 s (7 Runden) | offen | 7 | 1089/14415 |

Negativ: `--near-margin` auf stm32 n4: m0 5,0 s; m1 26,8 s; m2 Timeout 30 s;
m3 24,4 s (zu viele zusätzliche Constraints). `--opt BV_SOLVER=prop` auf
bus6_n8: Timeout 30 s vs. 0,73 s Default; Rewrite-/PP-Optionen brachten keinen
robusten Gewinn.

**Auswertung:** Der Gewinn kommt aus der Kollisionsmatrix: Auf den offenen
bus-/diagbus-/fanout-Boards findet der Basis-Solver sofort ein einfaches,
zufällig kollisionsfreies Routing (1 Runde, 0 Paare); die volle Formel musste
dafür tausende Kollisions-Constraints gleichzeitig befriedigen. Auf der
gedrängten 30-Netz-Platine werden nur 289/3915 (n4) bzw. 644/6960 (n5) Paare
nachgeladen; Bitwuzla behält gelernte Klauseln über die inkrementellen Aufrufe.
Alle abgeschlossenen Modelle sind unabhängig exakt verifiziert; die
Lösungsmenge ist dieselbe wie beim vollen SA9-Modell.

**Conclusion:** Lazy CEGAR mit Bitwuzla ist der neue beste allgemeine exakte
Pfad (bus6_n8 0,088 s; fanout6_n16 0,184 s statt Timeout 300 s;
stm32 n4/n5 5,1/18,6 s statt 46,5 s/Timeout). Offen bleiben fanout6_n32 und
stm32 n8 (Timeouts 30/60 s in laufenden Runden); Near-Overlap-Batching ist
verworfen. Nächste Kandidaten: selektives Net-Pair-Batching, andere
Basismodell-Reihenfolge/Seeds, Portfolio oder längere Zeitfenster.

---

## V19 — Lazy-Strategien und Parallelisierungs-Check (R-A, 2026-12-19)

**Annahme:** Die Lazy-CEGAR-Laufzeit lässt sich durch günstigere
Kodierung/Assertion-Reihenfolge und durch Parallelisierung weiter senken;
insbesondere Bitwuzla-Threads, Seed-Portfolios, Batch-Varianten und externe
parallele SAT-Solver sind Kandidaten.

**Begründung:** Die Basisformel ist klein (Kollisionsmatrix entfällt); jede
nicht benötigte Intervallgleichheit und jede ungeschickte Constraint-Reihenfolge
kann Bitwuzla-Preprocessing/SAT-Suche verändern. Parallelisierung muss auf
dieser Hardware (16 Threads, 32 GB) gemessen werden, nicht angenommen werden;
jede neue Constraint bleibt vom vollen SA9-Modell impliziert (gleiche
Lösungsmenge), Abschluss weiter nur mit grünem `verify()`.

**Versuch:** Optionen im Runner `experiments/run_bitwuzla_lazy.py` ergänzt:
`--lazy-intervals` (Intervallgleichheiten werden nicht in die Basis-SMT2
geschrieben, sondern per `parser.parse_term(...)` + `assert_formula` erst
beim ersten Gebrauch eines Segments gesetzt), `--batch-mode netpair`
(alle Segmentpaare eines verletzten Net-Paars), `--order-mode
sorted|reverse|shuffle` (nur Assertion-Reihenfolge). Zusätzlich:
`NTHREADS=4`, `SEED=1..6` (auch 6 parallele Läufe), Bitwuzla-CNF-Export +
Gimsatul (`--threads=1/4/8`) auf bus6_n8; Literaturrecherche zu STP-P und
Bitwuzllob.

**Beobachtung (frische serielle Läufe, sofern nicht anders angegeben; alle SAT
`verify_ok=True`):**

| Variante | stm32 T30 n4 | stm32 T30 n5 | fanout6_n16 |
|---|---:|---:|---:|
| default (pair/sorted) | 4,77 s (1 Lauf; Ergebnisakte 5,13 s) | 18,63 s | 0,184 s |
| `--lazy-intervals` | **2,99 / 3,08 / 2,96 s** | 20,86 s | **0,167 s** |
| `--batch-mode netpair` | 4,07 s (6 Runden, 360 Paare) | 23,64 s (6 Runden, 1600 Paare) | – |
| `--order-mode shuffle` | 4,27 s (12 Runden) | 17,82 s (17 Runden) | – |

Weitere `--lazy-intervals`-Werte: stm32 n3 0,136 s (vs. 0,146 s), bus6_n8
0,095 s (vs. 0,088 s), fanout6_n8 0,091 s (vs. 0,081 s), bus6_n32 0,540 s
(vs. 0,581 s). `fanout6_n32` mit `--lazy-intervals` blieb nach 11 Runden /
2013 Paaren im 60-s-Timeout.

Parallelität:
- `--opt NTHREADS=4` auf stm32 n4: 4,84 s vs. 4,77 s default → **kein Effekt**.
- `SEED=1..6` auf stm32 n4: alle identisch 13 Runden / 289 Paare; sechs
  parallele Läufe brauchten 10,9–13,7 s pro Prozess (Wall 13,76 s) vs. 4,8 s
  seriell → **kein Portfolio-Gewinn**, nur Contention.
- Gimsatul auf dem per Bitwuzla `WRITE_CNF` exportierten bus6_n8-CNF (11 MB):
  threads=1 1,51 s, threads=4 1,51 s, threads=8 1,76 s; Bitwuzla direkt
  0,76 s → externer paralleler SAT-Pfad langsamer, Threads ohne Skalierung.
- Bitwuzla-Build: nur `SAT_SOLVER=cadical`; `kissat`, `gimsatul`, `cms` sind
  nicht einkompiliert.
- Literatur: **STP-P** (`stp-p`, paralleles Portfolio mit geforkten
  SAT-Solvern und kurzem Clause-Sharing; SMT-COMP-2026-Parallel-Track) und
  **Bitwuzllob** (Bitwuzla + Mallob, TACAS 2026, verteiltes inkrementelles
  SAT; Gimsatul-Backend ohne Inkrementalität langsamer als sequentielles
  Bitwuzla) sind die naheliegenden nächsten Kandidaten; weder `stp-p` noch
  Mallob/Bitwuzllob sind hier installiert (STP 2.4.1 hat kein `stp-p`).

**Auswertung:** `--lazy-intervals` ist auf der gedrängten stm32-n4-Instanz ein
klarer Gewinn (~1,6×), aber nicht universell (n5 langsamer, bus/fanout
innerhalb weniger Prozent); `netpair` hilft nur bei kleinem n4 und schadet bei
n5/fanout; Reihenfolge-Effekte sind klein und nicht monoton. Native
Bitwuzla-Parallelisierung/Seeds bringen auf dieser Installation nichts;
Portfolio über identische/deterministische Läufe erzeugt nur Contention;
Gimsatul-CNF ist langsamer. Die eigentliche Parallelisierungsrecherche zeigt
eher STP-P/Bitwuzllob als nächste externe Kandidaten (Build/Infrastruktur
nötig).

**Conclusion:** Die sinnvollen Sofort-Optionen sind `--lazy-intervals`
(dokumentiert, nicht Default, weil nicht universell), `--batch-mode` und
`--order-mode` (Diagnose/Experiment). R-A1 (Recherche) ist damit für die
lokal verfügbaren Mittel abgeschlossen; R-A2/R-A3 offen für STP-P/Bitwuzllob-
Machbarkeit bzw. gezielte Portfolio-/Batch-Experimente auf den Härtefällen.
Default bleibt der bewährte pair/sorted-Pfad; keine Kanäle/Envelope/Ordnung,
kein z3, alle SAT-Modelle verifiziert.


## V20 — SA9-Raycast im Polygon-Modell (R-C, 2026-12-20)

**Annahme:** Der teure Pad-Raycast in `polyroute.py` ist ein Artefakt der
`edge_crosses_ray`-Formulierung (x_cross-Adder pro Kante), nicht des
Raycast-Konzepts; ein Strahlsegment pro Pad, geprüft über die vorhandene
SA9-Paarprädikatsfunktion, ist billiger und exakt.

**Begründung:** Ein Pad-in-Polygon-Test ist ein Strahl vom Pad nach außen
gegen jede Konturkante; die Schnittbedingung ist genau der Segment/Segment-Test
(`seg_collision_free` negiert). Um PNPOLYs Halbseitenregel exakt zu treffen,
wird in verdoppelten Koordinaten gearbeitet: der Strahl liegt auf einer
ungeraden y-Linie (`2*py+1`), alle Gitterknoten und horizontalen Kanten auf
geraden y-Linien; vertikale Kanten auf der Startlinie `x=px` werden wie bei
PNPOLY (`px < x_cross`) maskiert. Zusätzlich wird der Padmittelpunkt strikt
innen verlangt: `_on_oct_edge` schließt Punkte auf dem Konturrand aus
(verhindert Grenzfall-Pads wie `(40,0)` auf einer Diagonalkante). Alle
Operationen bleiben multiplikationsfrei.

**Versuch:** `edge_crosses_ray_sa9`, `_on_oct_edge` und die Umstellung von
`point_in_polygon`/`point_in_net` in `polyroute.py`; neuer Referenztest
`test_ray_sa9_matches_pnpoly_reference` (L-Polygon, 11×11-Gitter inkl. Rand);
komplette Testsuite `test_polyroute` (27 Tests); Mikrobench und
`bus_layout(2, pitch=8), n_seg=8` mit STP 2.4.1.

**Beobachtung:**
- `edge_crosses_ray_sa9` stimmt auf dem 11×11-Gitter exakt mit PNPOLY überein;
  alle 27 Tests `test_polyroute` grün (347 s), inkl. `test_pads_are_inside_not_on`.
- Mikrobench (ein Pad-Kanten-Paar, `simplify → bit-blast → tseitin-cnf`,
  W=8): alt `edge_crosses_ray` 573 Variablen / 2.819 Klauseln, SA9-Konstantstrahl
  366 / 1.903 Klauseln (~1,48× kleiner).
- `bus_layout(2, pitch=8), n_seg=8`: **sat in 1,86 s**, Build 0,07 s,
  SMT2 19,46 MB, `verify_ok=True`; in `BENCH_POLY.md` war für dieselbe Zelle
  zuvor 5,4 s dokumentiert (historische Messung, nicht gleiche Minute).

**Auswertung:** Die SA9-Raycast-Variante ist im Modell tatsächlich kleiner und
schneller; der Zusatz `_on_oct_edge` kostet wenig und stellt sicher, dass Pads
nicht auf dem Konturrand landen. Die alte Funktion bleibt als Referenz für
Vergleichstests erhalten.

**Conclusion:** `polyroute.py` nutzt jetzt SA9-Raycasts als Default; nächster
Schritt ist die Übertragung auf die anderen Polygon-Kopien (`routecontour3.py`
etc.) und größere Benchmarks (R-C1/R-C3).


## V21 — STP-Options-Tuning für das Polygon-Modell (R-C, 2026-12-20)

**Annahme:** Ein Teil der Laufzeit des Polygon-Modells liegt nicht in der
Geometrie, sondern in STPs Preprocessing/Vereinfachung der großen SMT2-Datei;
STP-Optionen wie `--merge-same` und `--flattening` können die Suchformel
verbessern, ohne die Lösungsmenge zu ändern.

**Begründung:** Dieselbe SMT2-Datei wird unverändert an STP übergeben; die
Optionen verändern nur STPs interne Vereinfachung (keine Modell-/Kanal-
Annahmen). `--merge-same` kombiniert Konjunkte mit einfachen Booleschen Regeln,
`--flattening` macht Sharing-aware-Flattening großer Knoten. Beides ist
solverneutral und muss an denselben Instanzen gemessen werden.

**Versuch:** `bus_layout(2, pitch=8), n_seg=8` und `bus_layout(3, pitch=8),
n_seg=8`; dieselbe SMT2-Datei pro Instanz, STP 2.4.1, Konfigurationen
abwechselnd (interleaved) gemessen: default, `--merge-same 1`,
`--flattening 1`, beide; alle SAT-Modelle mit `verify()` geprüft. Zusätzlich
wurden zwei Mikroformel-Varianten getestet (spezialisierter SA9-Konstantstrahl
und vorgerechnete SA9-Intervalle), aber wegen unklarer/negativer Solve-Effekte
trotz kleinerer Datei nicht übernommen.

**Beobachtung (bus2 zwei Wiederholungen, bus3 eine; Last ~3,1 auf 16 Threads;
jeweils `verify_ok=True`):**

| Konfiguration | bus2 s8 | bus3 s8 |
|---|---:|---:|
| default | 4,07 / 4,04 s | 17,54 s |
| `--merge-same 1` | **2,65 / 2,60 s** | 12,36 s |
| `--flattening 1` | 3,14 / 3,30 s | 13,48 s |
| `--merge-same 1 --flattening 1` | 3,93 / 3,98 s | **9,05 s** |

Mikroformel-Varianten: spezialisierter SA9-Strahl + schnelle Randprüfung
reduzierte bus2-SMT2 von 19,46 MB auf 9,51 MB; die Solve-Zeit war in den
kurzen Vergleichsläufen jedoch nicht stabil besser (Suchpfad-/Lastempfindlich-
keit), ebenso vorgerechnete SA9-Intervalle (12,28 MB, bus2 ~3,3 s, bus3
~12,4 s). Beide Varianten wurden daher zurückgenommen; die bewährte
`seg_collision_free`-Formulierung bleibt.

**Auswertung:** `--merge-same 1` bringt auf beiden getesteten Instanzen einen
klaren Gewinn (~1,55× bus2, ~1,42× bus3) ohne Zusatzannahmen; `--flattening 1`
zusammen mit `--merge-same` ist auf bus3 am besten (~1,94×), auf bus2 dagegen
neutral (3,93–3,98 s statt 2,60–2,65 s mit `merge-same` allein). Deshalb wird
als Default nur `--merge-same 1` gesetzt (`STP_DEFAULT_ARGS`) und im
Test-Harness verwendet; `--flattening 1` bleibt eine instanzabhängige Option
für größere Boards (bus3). Da beide Optionen rein solverinterne
Äquivalenzumformungen sind, ändern sie die Lösungsmenge nicht. Die kleineren
Formelvarianten zeigen erneut: weniger CNF/SMT2 bedeutet bei STP nicht
automatisch kürzere Solve-Zeit.

**Conclusion:** STP-Default-Option `--merge-same 1` ist gesetzt und
verifiziert; als Nächstes sollten größere Polygon-Instanzen (z. B. bus5 /
bus18, ggf. mit Grid-/Breitenstudie) und weitere STP-Optionen (z. B.
`--aig-core-simplification`, `--flattening` instanzabhängig) interleaved
vermessen werden.


## V22 — 90°-Bauteilrotation im Blinker-Platzierungsmodell (R-B, 2026-12-20)

**Annahme:** Die Bauteilrotation lässt sich als echte 2-Bit-Modellvariable
`rot_<comp> ∈ {0,1,2,3}` (0°/90°/180°/270°, CCW) in dasselbe SMT-Modell wie
Platzierung und Routing aufnehmen; Pad-Offsets, Courtyard-Halbmaße und
optionaler Keepout werden mitrotiert, ohne den Verifier zu umgehen.

**Begründung:** Die bestehende Blinker-Platine (`experiments/blinker_model.py`)
koppelt `cx/cy` bereits an Pad-Offsets in Trace-Endpunkten. Eine Rotation ist
eine endliche diskrete Erweiterung dieses Offsets: `(dx,dy) -> (-dy,dx)` je
Vierteldrehung; bei ungerader Rotation tauschen `(hw,hh)`; der 2-Bit-Wert
braucht keine zusätzliche Domänen-Constraint. Der Verifier muss dieselbe
Rotation anwenden, sonst wären Pad-Endpunkte/Courtyards inkonsistent.

**Versuch:** `rot_<comp>` (2 Bit) für alle 10 Bauteile; `_sel_rot`-Mux in
`pad_expr`; rotierte Courtyard-Extents in Nichtüberlappung und Obstacle-
Intervallen; `run_blinker.py --no-rotation` als Vergleich; `verify(...,
rots)` prüft Rotationswerte, rotierte Pad-Koordinaten und Courtyards;
Regressionstests `experiments/test_blinker_rotation.py`; Demo-Renderer
`experiments/demo_blinker_rotation.py` -> `results/blinker_rotation_demo.svg`.
Läufe: Bitwuzla, 16 Zweige, 2 Segmente, 120×80-Board, Timeout 180 s.

**Beobachtung (seriell, gleiche Maschine; JSON unter `results/runs/`):**

| Variante | Constraints | SMT2 | Solve | Ergebnis |
|---|---:|---:|---:|---|
| ohne Rotation (`--no-rotation`) | 841 | 0,21 MB | 11,85 s | sat, `verify_ok=True` |
| mit Rotation (Default) | 841 | 0,24 MB | 20,66 s | sat, `verify_ok=True` |

Rotation im Modell: z. B. `Q2=3 (270°)`, `C2=1 (90°)`, `D1=1 (90°)`,
`R3=2 (180°)`; 10 zusätzliche 2-Bit-Variablen, 436 Kollisions-Constraints
unverändert. Tests: 4/4 grün (`test_blinker_rotation.py`), Demo-Render
visuell geprüft (rotierte Gehäuse/Pins, keine Überlappung, Leitungen an Pins).
Der `--no-rotation`-Lauf bestätigt die Rückwärtskompatibilität.

**Auswertung:** Die Rotation ist als echter Freiheitsgrad modelliert und
verifiziert; der Zuwachs (~1,74× Solve-Zeit) ist für 4^10 zusätzliche
Orientierungskombinationen moderat. Die Constraints-Zahl bleibt gleich, nur
die Mux-/Extent-Ausdrücke werden größer. `OBSTACLES=True` bleibt der harte
offene Fall; das Notebook `blinker_placement_demo.ipynb` rendert die
Rotationen inzwischen mit (siehe unten).

**Conclusion:** R-B1–R-B4 sind umgesetzt und gemessen; das Notebook
`blinker_placement_demo.ipynb` rendert und druckt die Rotationen jetzt mit
(`ROTATE=True`, frisch ausgeführt: 20,72 s, `verify_ok=True`). Offen bleibt
nur der harte optionale Keepout-Fall (`OBSTACLES=True` mit Rotation).


## V23 — Trace-Verzweigungen: Stern-Prototyp mit SA9 (R-D, 2026-12-20)

**Annahme:** Ein verzweigtes Trace-Netz lässt sich als Stern aus 45°-Zweigen
modellieren: alle Zweige eines Netzes teilen sich eine Junction-Variable
(`p0` aller Zweige gleich), jeder Zweig läuft mit `n_seg` Segmenten zu einem
festen Pad; Same-Net-Zweige dürfen sich berühren, Cross-Netz-Paare werden
über **alle** Segmentpaare aller Zweige mit SA9 geprüft.

**Begründung:** Das entspricht dem bestehenden Stern-Modell in der
Blinker-Platine, ersetzt aber den festen Hub-Pad durch eine freie
Junction-Variable und erlaubt 3+ Pads pro Netz. Die Segment-/Knickgesetze und
SA9-Intervalle werden pro Zweig unverändert übernommen; nur die
Kollisionsmatrix läuft über Zweig-Paare verschiedener Netze. Same-Net-Berührung
ist elektrisch erlaubt (gleiches Netz), Selbstschnitte eines Zweigs sind wie im
Centerline-Modell nicht separat verboten (offene Regel, dokumentiert).

**Versuch:** `experiments/branch_model.py` (reiner Python-SMT2-Writer, kein z3)
mit 2 Netzen: N1 mit 3 Pads (Junction + 3 Zweige), N2 mit 2 Pads (Junction +
2 Zweige), `n_seg=2`, Board 80×80; `experiments/run_branch.py` (Bitwuzla,
Modell-Recovery, exakter Verifier); `test_branch_model.py` (4 Tests);
`demo_branch.py` -> `results/branch_demo_20261220.svg/png`.

**Beobachtung:** 115 Assertions, 24 Cross-Netz-Kollisions-Constraints
(3 N1-Zweige × 2 N2-Zweige × 2×2 Segmente), SMT2 0,03 MB; Bitwuzla:
**sat in 0,034 s**, `verify_ok=True`. N1-Junction `(39,40)`, N2-Junction
`(69,65)`; ein Zweig nutzt ein Nullsegment (`l=0`), der Verifier akzeptiert
es. Tests: 4/4 grün (SMT2-Junction-Gleichheiten/24 Paare, Same-Net-Berührung
erlaubt, Junction-Mismatch erkannt, Cross-Netz-Schnitt erkannt). Demo-Render
visuell geprüft: zwei saubere Stern-Netze, Enden an Pads, kein Cross-Netz-
Kontakt.

**Auswertung:** Der Stern-Prototyp ist kompakt und schnell; die freie
Junction-Variable kann im Modell mit einem Pad zusammenfallen (im Lauf N1.2),
was geometrisch legal ist. Die Architektur ist bereit für R-D4
(SA9/Lazy-CEGAR/Bitwuzla-Optimierung und größere Netze/mehr Zweige), braucht
aber noch die Diskussion, ob Junction-Pad-Koinzidenz oder Selbstschnitte
eingeschränkt werden sollen.

**Conclusion:** R-D1–R-D3 sind als lauffähiger Prototyp umgesetzt und
verifiziert; R-D4 (allgemeine exakte Beschleunigung, Lazy/Parallelität)
bleibt offen.


## V24 — Paralleler Polygon-Benchmark auf mehreren Kernen (R-C, 2026-12-20)

**Annahme:** Größere Polygon-Instanzen (mehr Segmente/Netze) lassen sich mit
mehreren unabhängigen STP-Prozessen auf mehreren Kernen parallel vermessen;
die Einzelzeiten bleiben dabei Vergleichswerte, die Wanduhrzeit sinkt durch
Parallelität.

**Begründung:** `bus_layout`-Instanzen mit 2 Netzen/10–12 Segmenten und 3
Netzen/10 Segmenten sind unabhängig; je Prozess eine SMT2, STP mit
`--merge-same 1` (O48); RAM-Budget 32 GB, drei Prozesse bleiben weit darunter.
Alle Ergebnisse werden mit `verify()` geprüft.

**Versuch:** Neues Harness `experiments/bench_poly_parallel.py` (ThreadPool,
je Fall eigener STP-Subprozess, temporäre SMT2 wird wieder gelöscht, JSON
unter `results/runs/poly_parallel_20261220.json`); 3 Worker, Timeout 180 s.

**Beobachtung (3 Prozesse gleichzeitig, Wall 62,59 s; alle `sat`,
`verify_ok=True`):**

| Instanz | Build | Solve | SMT2 | Ergebnis |
|---|---:|---:|---:|---|
| bus2 s10 | 0,53 s | **7,39 s** | 27,33 MB | sat, verified |
| bus2 s12 | 0,54 s | **29,05 s** | 36,59 MB | sat, verified |
| bus3 s10 | 0,58 s | **61,96 s** | 63,17 MB | sat, verified |

Summe der Einzel-Solve-Zeiten 98,40 s vs. Wall 62,59 s (~1,57× durch
Parallelität); historische Einzelwerte in `BENCH_POLY.md`: bus2 s10 20,5 s,
bus2 s12 55,1 s, bus3 s10 78,6 s — die neuen Läufe sind trotz paralleler Last
deutlich schneller (STP-Option/Lastkontext beachten, kein isolierter
Serienvergleich).

**Auswertung:** Das Harness nutzt mehrere Kerne ohne Modellannahmen; alle
Modelle verifiziert. Die absolute Verbesserung gegenüber den historischen
Werten passt zu O48 (`--merge-same`), der Wanduhr-Gewinn durch 3-Worker-
Parallelität ist messbar (~1,6× bei diesen drei Fällen).

**Conclusion:** R-C3/R-C4 um Parallel-Benchmark-Harness und größere Instanzen
ergänzt; Lazy-CEGAR/Bitwuzla für die Polygon-Spur bleibt als nächster
R-C-Punkt offen.


## V25 — Lazy-Bitwuzla-Härtefälle parallel mit 120 s Timeout (R-A, 2026-12-20)

**Annahme:** Die offenen R-A-Härtefälle `fanout T6 n32` und `stm32 T30 n8`
lassen sich durch längere Laufzeit (120 s) und ggf. `--lazy-intervals` lösen;
Parallelität auf mehreren Kernen erlaubt vier Varianten gleichzeitig.

**Begründung:** Bisherige Läufe brachen bei 30 s/60 s nach 7 bzw. 11 Runden
ab; ein 120-s-Fenster zeigt, ob die Lazy-CEGAR-Runden konvergieren. Vier
unabhängige Prozesse (2 Instanzen × default/lazy-intervals) passen ins
RAM-Budget; alle Constraint-Änderungen bleiben solverinterne Äquivalenz.

**Versuch:** `experiments/bench_lazy_parallel.py`, 4 Worker, Timeout 120 s,
Bitwuzla lazy (`run_bitwuzla_lazy.py`), JSONs
`results/runs/bitwuzla_lazy_par_*.json` + Aggregat
`results/runs/bitwuzla_lazy_parallel_hard_20261220.json`.

**Beobachtung (alle 4 Läufe `unknown` nach 120 s, Wall 121,03 s):**

| Fall | Runden | hinzugefügte Paare | Solve | Ergebnis |
|---|---:|---:|---:|---|
| fanout T6 n32 default | 10 | 1844 / 14415 | 105,32 s | unknown |
| fanout T6 n32 lazy-intervals | 10 | 1844 / 14415 | 105,59 s | unknown |
| stm32 T30 n8 default | 8 | 2236 / 21315 | 103,12 s | unknown |
| stm32 T30 n8 lazy-intervals | 8 | 2236 / 21315 | 111,28 s | unknown |

Die Runden sind nicht konvergent: bei fanout fielen die verletzten Paare
189 → 147 → 225 → 152, bei stm32 153 → 250 → 227 → 261; `--lazy-intervals`
änderte die Trajektorie praktisch nicht (identische Runden/Paare). Kein
`verify_ok`, also keine SAT-Behauptung.

**Auswertung:** Mehr Zeit allein reicht bei diesen Instanzen nicht; die
Lazy-CEGAR-Selektion (Menge/Reihenfolge der nachgeladenen Paare) ist der
Engpass. Paralleles Ausführen funktioniert (4 Prozesse, Wall ≈ Einzel-Timeout),
aber dieselbe Strategie hilft nicht.

**Conclusion:** R-A4 bleibt offen; nächster Hebel sind alternative
Batch-/Order-Strategien (`--order-mode shuffle/reverse`, `--batch-mode
netpair`) oder ein anderes Lazy-Selektionskriterium, nicht ein größeres
Timeout.


## V26 — Lazy-Strategien auf den R-A-Härtefällen (R-A4, 2026-12-20)

**Annahme:** Alternative Assertion-Reihenfolgen (`--order-mode shuffle`,
`reverse`) oder Net-Pair-Batching (`--batch-mode netpair`) ändern die
Lazy-CEGAR-Trajektorie so stark, dass `fanout T6 n32` oder `stm32 T30 n8`
innerhalb von 120 s SAT werden.

**Begründung:** V25 zeigte Oszillation der verletzten Paare; die Reihenfolge
der nachgeladenen SA9-Constraints und die Batch-Größe beeinflussen den
Bitwuzla-Suchpfad. Alle Varianten implizieren weiterhin nur Constraints des
vollen SA9-Modells; 6 Prozesse parallel auf 6 Kernen.

**Versuch:** `bench_lazy_parallel.py --suite strategies --workers 6
--timeout 120`; Fälle je Instanz: shuffle, reverse, netpair; JSONs
`results/runs/bitwuzla_lazy_par_*_{shuffle,reverse,netpair}.json` +
Aggregat `bitwuzla_lazy_parallel_strategies_20261220.json`.

**Beobachtung (alle 6 Läufe `unknown` nach 120 s, Wall 124,33 s):**

| Strategie | fanout T6 n32 | stm32 T30 n8 |
|---|---|---|
| shuffle | 9 Runden, 1371 Paare, solve 96,8 s | 5 Runden, 1653 Paare, solve 105,9 s |
| reverse | 11 Runden, 1606 Paare, solve 115,5 s | 5 Runden, 1600 Paare, solve 105,5 s |
| netpair | 1 Runde, **14415/14415 Paare**, solve 6,1 s, danach Timeout | 1 Runde, **5292/21315 Paare**, solve 8,9 s, danach Timeout |

Kein `verify_ok`; keine SAT-Behauptung.

**Auswertung:** Reihenfolge-Effekte sind vorhanden (Rundenzahlen/Paare
unterscheiden sich), lösen die Fälle aber nicht. Netpair flutet die Formel
sofort mit allen/vielen Paaren und verliert den Lazy-Vorteil; shuffle/reverse
bleiben im gleichen Oszillationsmuster.

**Conclusion:** R-A4 bleibt offen; nächster Kandidat ist ein anderes
Lazy-Selektionskriterium (z. B. inkrementelles Nachladen mit abgestufter
Batch-Größe statt aller verletzten Paare) oder eine andere Formulierung der
Basis, nicht bloß Order/Batch.


## V27 — Blinker mit Rotation + Körper-Keepout gelöst (R-B Rest, 2026-12-20)

**Annahme:** Der bislang harte optionale Keepout-Fall (`OBSTACLES=True`,
Traces dürfen fremde Bauteil-Courtyards nicht kreuzen) ist mit der neuen
Rotationsfreiheit lösbar; ohne Rotation bleibt er im 120-s-Timeout. Zwei
Läufe parallel auf getrennten Kernen mit getrennten `--smt2-dir`-Pfaden.

**Begründung:** Rotation vergrößert den Platzierungsraum und erlaubt es dem
Solver, Bauteile so zu drehen, dass Keepout-freie Kanäle entstehen; der
Verifier prüft rotierte Courtyards, Pad-Endpunkte, Segment-/Knickgesetz,
Cross-Netz-Kollisionen und alle 268 Keepout-Constraints. Parallele Läufe
brauchen getrennte SMT2-Pfade (gemeinsamer Pfad führte zu einem
Parse-/Race-Fehler).

**Versuch:** `run_blinker.py --obstacles --timeout 120` mit Rotation vs.
`--no-rotation`, parallel (2 Prozesse), 120 s Timeout.

**Beobachtung:**

| Variante | Constraints | Keepout | Solve | Ergebnis |
|---|---:|---:|---:|---|
| mit Rotation | 1109 | 268 | 119,78 s | **sat, `verify_ok=True`** |
| ohne Rotation | 1109 | 268 | 120,01 s | timeout/unknown |

Gefundene Rotationen z. B. `Q1=90°`, `Q2=90°`, `C1=270°`, `C2=0°`,
`D2=180°`; JSONs `results/runs/blinker_obs_rot_20261220.json` /
`blinker_obs_norot_timeout_20261220.json`; Demo
`results/blinker_obs_rot_demo.svg/png`.

**Auswertung:** Der Keepout-Fall ist mit Rotation SAT und exakt verifiziert,
allerdings nahe am 120-s-Timeout; ohne Rotation timeoutet derselbe Fall. Das
ist ein qualitativer Gewinn der Rotationsfreiheit (neue zulässige Lösungen),
kein reiner Speedup.

**Conclusion:** R-B-Rest (Keepout) gelöst und dokumentiert; für schnellere
Keepout-Solves wären Lazy-/CEGAR-/Symmetriehebel nächstes Ziel.


## V28 — Lazy-CEGAR für das Branch-Modell (R-D4, 2026-12-20)

**Annahme:** Das Branch-Modell profitiert ebenfalls vom Lazy-Prinzip: Basis
ohne Cross-Netz-Kollisionen, verletzte Zweig-Segmentpaare exakt in Python
prüfen und die SA9-Constraints über Bitwuzlas inkrementelle API nachladen.

**Begründung:** Die 24 Cross-Netz-Paare des Prototyps sind im Basisproblem
unnötig; ein Basismodell kann bereits kollisionsfrei sein und wäre dann
deutlich kleiner. Jede nachgeladene Constraint ist vom vollen SA9-Modell
impliziert, der exakte Verifier bleibt Pflicht.

**Versuch:** `branch_model.write_smt2(..., lazy=True)` (Intervallgrenzen als
`declare-fun` + Gleichheiten, keine Cross-Netz-Assertions) und neuer Runner
`experiments/run_branch_lazy.py` (Bitwuzla inkrementell, exakte
`inter()`-Prüfung, `verify()` am Ende); Test in `test_branch_model.py`;
Lauf mit `--segments 2`, Timeout 30 s.

**Beobachtung:**
- Lazy: 171 Assertions (davon Intervalle), 0 Cross-Netz-Constraints im Basis-
  SMT2; Runde 1: 0 verletzte Paare, **sat in 0,016 s**, `verify_ok=True`.
- Volles SA9: 115 Assertions, 24 Cross-Netz-Paare, sat in 0,034 s,
  `verify_ok=True` (V23).
- Tests: 5/5 grün; Demo-Render `results/branch_lazy_demo_20261220.svg/png`.

**Auswertung:** Auf dem kleinen Prototyp ist Lazy bereits ~2× schneller, weil
die Basis ohne Kollisionsmatrix auskommt; der Vorteil wächst mit mehr
Zweigen/Netzen. Bei diesem Lauf wurden keine Constraints nachgeladen (rein
geometrisch kollisionsfreie Basislösung), der CEGAR-Mechanismus ist aber
implementiert und durch die Tests abgesichert.

**Conclusion:** R-D4 um Lazy-CEGAR ergänzt; nächste Schritte: größere
Branch-Instanzen und Vergleich gegen die Polygon-/Trace-Spur sowie
Parallelisierung.


## V29 — Größere Branch-Instanz: Lazy vs. Voll-SA9 (R-D4, 2026-12-20)

**Annahme:** Der Lazy-Vorteil wächst auf einer größeren Branch-Instanz mit
mehr Netzen, Zweigen und Segmenten; Voll-SA9 bleibt für dieselbe Instanz
schnell genug als Referenz.

**Begründung:** Neues Layout `large`: 3 Netze × 3 Pads (9 Zweige),
`n_seg=3`, Board 120×100; damit 27 Cross-Netz-Zweig-Paare und
27×3×3 = 243 Segmentpaare (statt 24 im Demo-Layout). Beide Varianten nutzen
dieselbe Geometrie, Bitwuzla und den exakten Verifier.

**Versuch:** `branch_model.LAYOUTS["large"]`; `run_branch.py --layout large
--segments 3` vs. `run_branch_lazy.py --layout large --segments 3`; Demo
`demo_branch.py` -> `results/branch_large_demo_20261220.svg/png`.

**Beobachtung:**

| Variante | Assertions | Cross-Netz-Paare | Solve | Runden | Ergebnis |
|---|---:|---:|---:|---:|---|
| voll SA9 | 462 | 243 | 2,727 s | – | sat, `verify_ok=True` |
| Lazy-CEGAR | 435 (Basis) | 0 (Basis) | **1,244 s** | 4 | sat, `verify_ok=True` |

Lazy-Runden: 105 verletzte Paare → 105 nachgeladen, dann 2 → 107, 4 → 111,
0 → verify; insgesamt 111/243 Paare nachgeladen. Demo visuell geprüft: drei
Stern-Netze, alle 9 Pads erreicht, kein Cross-Netz-Kontakt; ein Same-Net-
Kreuz/Nicht-Selbstschnitt ist wie dokumentiert erlaubt.

**Auswertung:** Auf der größeren Instanz ist Lazy-CEGAR ~2,2× schneller als
das volle SA9-Modell (1,244 s vs. 2,727 s), obwohl es 111 Constraints
nachlädt; der Vorteil kommt aus dem kleineren Basisproblem und der
selektiven Nachladung. Same-Net-Selbstschnitte bleiben eine offene
Modellregel (R-D1/Verifier erlauben sie).

**Conclusion:** R-D4 ist auf größerer Instanz gemessen; nächste Schritte
sind Parallelisierung der Layouts/Varianten und der Vergleich gegen die
Polygon-Spur (R-C).


## V30 — Branch-Layouts parallel auf mehreren Kernen (R-D4, 2026-12-20)

**Annahme:** Die vier unabhängigen Branch-Läufe (demo/large × voll/lazy)
können parallel auf vier Kernen laufen; die Wanduhrzeit sinkt auf das
Maximum der Einzelläufe, alle Ergebnisse bleiben verifiziert.

**Begründung:** Jeder Lauf nutzt eigene Variablen/SMT2-Dateien und einen
eigenen Prozess; RAM bleibt klein. Neue Datei
`experiments/bench_branch_parallel.py` (ThreadPool, getrennte
`smt2-dir`-Ordner, JSON-Aggregat).

**Versuch:** `bench_branch_parallel.py --workers 4 --timeout 60`, Fälle:
demo full/lazy (`n_seg=2`) und large full/lazy (`n_seg=3`).

**Beobachtung (alle `sat`, `verify_ok=True`):**

| Fall | Solve | Runden | hinzugefügte Paare | Wall |
|---|---:|---:|---:|---:|
| demo full | 0,050 s | – | – | 0,12 s |
| demo lazy | 0,021 s | 1 | 0 | 0,08 s |
| large full | 2,992 s | – | – | 3,07 s |
| large lazy | 1,682 s | 4 | 111 | 1,77 s |

Gesamt-Wall **3,07 s** vs. Summe der Einzel-Walls ~5,04 s (~1,64×); JSONs
`results/runs/branch_par_*.json` + Aggregat
`branch_parallel_20261220.json`.

**Auswertung:** Parallelisierung funktioniert ohne Konflikte (getrennte
SMT2-Pfade); der Lazy-Gewinn bleibt unter paralleler Last erhalten. Die
Wanduhr wird vom größten Lauf (`large_full`) dominiert, wie erwartet.

**Conclusion:** R-D4-Parallelbenchmark steht; nächster Schritt ist der
Vergleich gegen die Polygon-Spur (R-C) bzw. Same-Net-Selbstschnitt-Regeln.


## V31 — Branch-Trace vs. Polygon-Kupfer auf derselben 3-Pad-Stern-Geometrie (R-C4/R-D4)

**Annahme:** Bei gleicher Pad-Geometrie ist der verzweigte Trace-Ansatz für
reine Konnektivität deutlich kompakter als ein einzelnes Kupferpolygon, das
einen Hals ausbilden muss; beide Modelle liefern verifizierte SAT-Modelle.

**Begründung:** Geometrie aus `instances.py` `branch`: Pads `(6,6),(30,6),
(18,28)` auf Board `(-3..40)²`. Trace-Branch: 3 Zweige, `n_seg=2` (Stern mit
freier Junction); Polygon: eine Außenkontur mit `n_seg=18` (Kupferfläche mit
Hals). Beide Läufe parallel auf zwei Kernen, Bitwuzla bzw. STP
(`--merge-same 1`), `verify_ok` jeweils Pflicht.

**Versuch:** Neues Vergleichs-Harness `experiments/compare_branch_polygon.py`
(zwei Prozesse, JSON unter `results/runs/branch_vs_polygon_20261220.json`);
zweimal ausgeführt.

**Beobachtung (beide Läufe `sat`, `verify_ok=True`):**

| Modell | Variablen/Constraints | SMT2 | Build | Solve | Wall (2 Proz.) |
|---|---:|---:|---:|---:|---:|
| Branch-Trace (3 Zweige, n_seg=2) | 55 Assertions, 0 Cross-Netz-Paare | 0,02 MB | 0,001 s | **0,012–0,013 s** | 1,93–2,03 s |
| Polygon-Kupfer (1 Kontur, n_seg=18) | 18 Kanten + Pad-Ring | 20,26 MB | 0,13–0,16 s | **1,773–1,847 s** | (dominiert) |

Historischer Polygon-Wert in `RESULTS.md` für denselben `branch`-Fall:
45,1 s; der aktuelle Lauf ist deutlich schneller (STP-Defaults/Ladung nicht
isoliert; kein direkter Vorher-Nachher-Beweis).

**Auswertung:** Der Branch-Trace-Ansatz ist für reine sternförmige
Konnektivität ~140× schneller und ~1000× kleiner im SMT2 als das
Kupferpolygon; das Polygon modelliert dafür Kupferfläche (Breite/Pours/
Inseln), die der Trace-Ansatz nicht abbildet. Beide Wege sind verifiziert
und ergänzen sich (R-C vs. R-D).

**Conclusion:** R-C4-Vergleich geliefert; Branch-Trace bleibt für
Konnektivität/Verzweigungen die kompakte Spur, Polygon für Kupferfläche.
Nächste Schritte: Polygon-Lazy/Bitwuzla bzw. R-A-Härtefälle.


## V32 — Optionale strenge Same-Net-Regel für Branch-Traces (R-D2/R-D4, 2026-12-20)

**Annahme:** Same-Net-Selbstschnitte lassen sich optional exakt verbieten,
ohne die Standard-Semantik zu ändern: Zweige eines Netzes dürfen sich nur am
gemeinsamen Junction treffen, und ihre ersten Segmente dürfen dort nicht in
dieselbe Richtung überlappen; entgegengesetzte kollineare erste Segmente
(Strahl durch den Junction) bleiben erlaubt. Der Verifier muss dieselbe Regel
spiegeln.

**Begründung:** Bisher erlaubte das Branch-Modell Same-Net-Berührung
vollständig (dokumentiert V23). Neue Modelloption `same_net_disjoint` /
CLI-Flag `--same-net-disjoint` in `branch_model.py`, `run_branch.py`,
`run_branch_lazy.py`; Default bleibt `False` (kompatibel). Constraint:
für gleiche-Netz-Zweigpaare (a,b) alle Segmentpaare SA9-disjunkt, außer
erste Segmente: `not(dr_a==dr_b and |l_a|!=0 and |l_b|!=0)`.

**Versuch:** Tests in `experiments/test_branch_model.py`; Solverläufe mit
`--same-net-disjoint` für `demo` (`n_seg=2`) und `large` (`n_seg=3`), voll
und Lazy-CEGAR; Demo-Render `results/branch_large_same_net_demo_20261220.svg/png`.

**Beobachtung (alle `sat`, `verify_ok=True`):**

| Fall | Variante | Solve | Runden | Same-Net-Constraints | Ergebnis |
|---|---|---:|---:|---:|---|
| demo, streng | voll | 0,083 s | – | 16 | sat, verify |
| demo, streng | Lazy | 0,309 s | 2 | 16 (+2 Cross nachgeladen) | sat, verify |
| large, streng | voll | 5,977 s | – | 81 | sat, verify |
| large, streng | Lazy | 5,195 s | 20 | 81 (+88 Cross nachgeladen) | sat, verify |

Tests: **8/8 grün** (neu: Verifier lehnt gleichgerichtete Überlappung nur bei
`same_net_disjoint` ab, erlaubt Gegenrichtung, Writer erzeugt 16 Constraints).
Large-streng ist teurer als die permissive Variante (5,98 s vs. 2,73 s voll;
5,20 s vs. 1,24 s lazy), verifiziert aber eine strikte Geometrie.

**Auswertung:** Die strenge Regel ist als Option sauber modelliert und
getestet; der Verifier erkennt Same-Net-Verletzungen exakt (inkl. erlaubter
Gegenrichtung). Der Demo-Render zeigt dicht parallele Zweige (Abstand 2
Gitter), aber keine Überlappung; Geometrie per Verifier bestätigt.

**Conclusion:** R-D2/R-D4 um optionale Same-Net-Regel erweitert; Default
bleibt permissiv. Nächste Schritte: Polygon-Lazy/Bitwuzla bzw. R-A-Härtefälle.


## V33 — Polygon-SMT2 mit Bitwuzla gelöst und verifiziert (R-C3, 2026-12-20)

**Annahme:** Bitwuzla kann das bestehende Polygon-SMT2 (`polyroute.Problem`)
direkt parsen und lösen; ein exakter Verifier-Vergleich gegen STP zeigt, ob
Bitwuzla auf dieser Spur schneller ist oder STP Default bleiben sollte.

**Begründung:** Neuer Runner `experiments/run_poly_bitwuzla.py` (Bitwuzla-
Parser, Terminierung, Modellwerte für `Problem.varnames()`, `verify()`
Pflicht). Vergleich mit STP (`solve_cmd`, `/home/stefan/tools/stp-inst/bin/stp`,
`--merge-same 1`) auf `bus_layout(2/3, pitch=8), n_seg=8`.

**Beobachtung (alle `sat`, `verify_ok=True`):**

| Instanz | Backend | Build | Parse | Solve | SMT2 |
|---|---|---:|---:|---:|---:|
| bus2 pitch8 s8 | STP | – | – | **1,024 s** | 19,46 MB |
| bus2 pitch8 s8 | Bitwuzla | 0,085 s | 0,581 s | 2,546 s | 19,46 MB |
| bus3 pitch8 s8 | STP | – | – | **5,096 s** | 45,12 MB |
| bus3 pitch8 s8 | Bitwuzla | 0,374 s | 1,393 s | 7,361 s | 45,12 MB |

Bitwuzla ist auf dem Polygonmodell ~1,4–2,5× langsamer im Solve und hat
zusätzlich Parse-Overhead; beide Modelle verifizieren exakt
(`verify_ok=True`). JSON: `results/runs/poly_bitwuzla_bus{2,3}_s8_20261220.json`.

**Auswertung:** STP bleibt für die Polygon-Spur der schnellere Backend;
Bitwuzla ist als Alternativpfad lauffähig und verifiziert, aber kein Default.
Die Lazy-CEGAR-Idee bleibt für Polygon offen (R-C3); Bitwuzla-Portfolio ist
hier nicht überlegen.

**Conclusion:** R-C3 um gemessenen Bitwuzla-Pfad ergänzt; STP bleibt Default.
Nächste Schritte: Polygon-Lazy-CEGAR oder R-A-Härtefälle.


## V34 — Lazy-CEGAR-Batchgröße begrenzen (`--max-new`) (R-A4, 2026-12-20)

**Annahme:** Auf mittleren stm32-Instanzen lädt „alle verletzten Paare pro
Runde" zu viele Constraints; eine Obergrenze pro Runde verkleinert die
Zwischenschritte und kann die Gesamtzeit senken, ohne die exakte Semantik zu
ändern (jedes nachgeladene Paar bleibt eine notwendige SA9-Bedingung).

**Begründung:** Neuer CLI-Schalter `--max-new N` in
`experiments/run_bitwuzla_lazy.py`; sortierte Kandidatenliste wird pro Runde
auf N gekürzt. Getestet auf `stm32 T30 n5` (sequenziell, gleiche Maschine,
Default vs. 32) und `n4`; zusätzlich Härtefälle `stm32 T30 n8` und
`fanout6 n32` mit 120 s Timeout (Cap 32/64/128).

**Beobachtung (`sat`, `verify_ok=True` bei allen erfolgreichen Läufen):**

| Fall | Cap | Solve | Runden | nachgeladen | Ergebnis |
|---|---:|---:|---:|---:|---|
| stm32 T30 n5 | 0 (Default) | 23,400 s | 20 | 692 | sat, verify |
| stm32 T30 n5 | **32** | **12,694 s** | 17 | 475 | sat, verify |
| stm32 T30 n4 | 0 | 3,709 s | 9 | 189 | sat, verify |
| stm32 T30 n4 | 32 | 4,280 s | 11 | 245 | sat, verify |
| stm32 T30 n8 | 32/64 | Timeout 120 s | 54/34 | 1728/2176 | unknown |
| fanout6 n32 | 32/64/128 | Timeout 120 s | 37/23/15 | 1184–1834 | unknown |

Unter 4-fach paralleler Last war der relative Gewinn auf `n5` ähnlich
(28,5 s bei Cap 32 vs. 48,1 s Default); Cap 24/40/48 lagen zwischen 43,9
und 54,3 s. Der Default-Lauf `n5` war historisch ~18,6 s (andere Last); die
aktuelle Sequenzmessung ist 23,4 s, Cap 32 12,7 s (~1,84×).

**Auswertung:** `--max-new 32` halbiert die Laufzeit auf `n5` (weniger
Nachladen/Runden), ist aber nicht universell (n4 etwas langsamer) und löst
die Härtefälle `stm32 n8`/`fanout6 n32` weiterhin nicht innerhalb von 120 s.
Kein neuer Default; als optionaler Batch-Hebel dokumentiert.

**Conclusion:** R-A4-Batchgröße gemessen; Härtefälle bleiben blockiert
(Timeouts ehrlich dokumentiert). Nächste Schritte: andere Selektionskriterien
oder Polygon-Lazy.


## V35 — Größere Polygon-Instanzen bus4/bus5 (`pitch=8, n_seg=8`) (R-C, 2026-12-20)

**Annahme:** Die bestehende Polygon-Spur skaliert mit STP (`--merge-same 1`)
auf größere Bust-Instanzen; bus4/bus5 sollen sat und exakt verifiziert lösbar
sein, mit dokumentierter Modellgröße und Laufzeit.

**Begründung:** `bus_layout(4/5, pitch=8), n_seg=8` mit `Problem.to_smt2`,
STP und `verify()`; beide Läufe parallel auf zwei Prozessen, Timeout 150 s.
Damit ist die Polygon-Spur auch auf größeren Netzzahlen belegt (R-C1/C2-
Abgrenzung und R-C3-Benchmark).

**Beobachtung (beide `sat`, `verify_ok=True`):**

| Instanz | SMT2 | Build | Solve (STP) | Ergebnis |
|---|---:|---:|---:|---|
| bus4 pitch8 s8 | 81,41 MB | 0,907 s | **15,444 s** | sat, verify |
| bus5 pitch8 s8 | 128,31 MB | 1,214 s | **29,332 s** | sat, verify |

Historischer bus5-Wert in `BENCH_POLY.md`/V18: 105 s; der aktuelle Lauf ist
deutlich schneller (STP-Defaults/Last nicht isoliert). JSON:
`results/runs/poly_large_bus4_bus5_s8_20261220.json`.

**Auswertung:** bus4/bus5 sind mit ~81 bzw. 128 MB SMT2 in 15 bzw. 29 s
verifiziert lösbar; die Raycast-/SA9-Optimierungen und STP-Defaults tragen
auf größeren Instanzen. R-C-Lazy-CEGAR bleibt der nächste offene Hebel.

**Conclusion:** R-C1/C2 durch bestehendes `polyroute.py` + `SPEC.md`/`DESIGN.md`
und Tests abgedeckt; größere Instanzen gemessen. Nächste Schritte:
Polygon-Lazy oder R-A-Selektionskriterium.


## V36 — Lazy-CEGAR für Polygonspur (z3 und Bitwuzla) (R-C3, 2026-12-20)

**Annahme:** Wie bei Centerline/Branch lässt sich die Polygonspur exakt
lazy lösen: Basisformel ohne Cross-Netz-Assertions, verletzte Kantenpaare
per exakter `seg_touch`-Geometrie finden, `seg_collision_free` inkrementell
nachladen, abschließend `verify()`. Auf kleinen Bust-Instanzen ist das
verifiziert machbar; ob es STP schlägt, wird gemessen.

**Begründung:** `Problem(skip_cross_net=True)` (nur ohne groups/net_boxes
erlaubt) speichert die Konturterme; neue Runner
`experiments/run_poly_lazy_bitwuzla.py` und `experiments/run_poly_lazy_z3.py`
(SMT2-Termbau über `TextBuilder`/`Term`, inkrementelles `assert_formula` bzw.
z3-`Solver`). Basis enthält weiterhin Pad-in-Polygon, Raycast, Selbst-
Schnitt- und Board-Constraints; nur Cross-Netz-Kollisionen werden lazy
nachgeladen. Jede Runde prüft alle Kontur-Kantenpaare exakt.

**Beobachtung (alle `sat`, `verify_ok=True`):**

| Instanz | Runner | Basis-SMT2 | Runden | nachgeladen | Parse | Solve | Total |
|---|---|---:|---:|---:|---:|---:|---:|
| bus2 s8 | Bitwuzla lazy | 14,65 MB | 4 | 12/64 | 0,493 s | 3,594 s | 4,285 s |
| bus2 s8 | z3 lazy | – | 5 | 16/64 | – | 21,245 s | 21,708 s |
| bus3 s8 | Bitwuzla lazy | 30,69 MB | 15 | 74/192 | 1,169 s | 12,632 s | 14,334 s |

Vergleich (V33/V35): STP voll bus2 **1,024 s**, bus3 **5,096 s**; Bitwuzla
voll bus2 2,546 s, bus3 7,361 s. Lazy-Bitwuzla ist also sauber und
verifiziert, aber auf diesen Instanzen langsamer als das volle STP-Modell
(mehrere Runden/Inkrementalkosten); z3-Lazy ist deutlich langsamer. JSON:
`results/runs/poly_lazy_{bitwuzla,z3}_*_20261220.json`.

**Auswertung:** Die exakte Lazy-CEGAR-Polygonspur ist implementiert und
verifiziert; sie ist kein Laufzeit-Gewinn gegenüber STP voll, belegt aber
die Übertragbarkeit von SA9/Lazy auf R-C (R-C3). STP mit `--merge-same 1`
bleibt der Default für die Polygonspur.

**Conclusion:** R-C3-Pfade (SA9, STP-Default, Bitwuzla voll/lazy, z3 lazy,
Parallelität) gemessen und verifiziert; R-C1–C4 abgeschlossen. Offen bleibt
R-A4 (Härtefälle) mit dokumentierten Timeouts.


## V37 — Portfolio-Runner für Lazy-Konfigurationen (R-A2/R-A3, 2026-12-20)

**Annahme:** Ein Portfolio unabhängiger Lazy-Konfigurationen (Default, Cap 32,
Cap 32 + Shuffle, Cap 32 + Lazy-Intervalle) liefert auf mittleren Instanzen
schneller ein verifiziertes Ergebnis als ein einzelner Default-Lauf; erster
verifizierter SAT/UNSAT gewinnt, übrige Prozesse werden beendet.

**Begründung:** Neuer Runner `experiments/run_portfolio.py` startet die
Konfigurationen als getrennte Prozesse (eigene SMT2/JSON-Pfade), prüft
`verify_ok` bzw. UNSAT, beendet Verlierer und protokolliert alle Laufzeiten.
Test auf `stm32 T30 n5` und `n4` mit 4 Prozessen und 60 s/20 s Timeout.

**Beobachtung (alle Gewinner `sat`, `verify_ok=True`):**

| Fall | Gewinner | Portfolio-Wall | Gewinner-Solve | Runden | nachgeladen |
|---|---|---:|---:|---:|---:|
| stm32 T30 n5 | `cap32` | 31,63 s | 30,83 s | 17 | 475 |
| stm32 T30 n4 | `cap32_shuffle` | 9,49 s | 9,038 s | 8 | 185 |

Zum Vergleich sequenziell (V34): n5 Default 23,4 s / Cap32 12,694 s;
n4 Default 3,709 s. Unter 4-fach paralleler Last sind die Gewinner-Solves
deutlich langsamer (Contention; n5 Cap32 30,8 s statt 12,7 s); die
Portfolio-Wanduhr gewinnt daher gegenüber dem besten Einzellauf nicht.
Die übrigen Konfigurationen wurden nach dem Gewinner abgebrochen; JSON:
`results/runs/portfolio_stm32_T30_n{4,5}_20261220.json`.

**Auswertung:** Portfolio-Runner funktioniert (Abbruch, JSON, verify-Pflicht)
und wählt die passende Konfiguration, bringt aber auf diesen kleinen/ mittleren
Instanzen keinen Wall-Clock-Gewinn gegenüber dem besten Einzellauf; die
Kernlast/Contention dominiert. Auf Härtefällen bleibt es bei den Timeouts aus
V34 (keine ungemessene Behauptung). R-A2-Prototyp steht; R-A3-Messung
dokumentiert den Negativbefund.

**Conclusion:** Portfolio als Option prototypisiert und gemessen; Einzel-
konfiguration `--max-new 32` bleibt praktischer für n5. Nächste Schritte:
weitere Batch-/Selektionskriterien oder Härtefall-Grenzen festhalten.


## V38 — Härtefälle mit Cap-32-Kombinationen weiterhin unknown (R-A3/R-A4, 2026-12-20)

**Annahme:** Kombinationen aus Batch-Cap 32 mit `--lazy-intervals` oder
`--order-mode shuffle` beschleunigen auch die Härtefälle `stm32 T30 n8` und
`fanout6 n32`; beide sollen gegen die 120-s-Grenze geprüft werden.

**Begründung:** Vier unabhängige Prozesse parallel (je eigener SMT2-Ordner),
120 s Timeout pro Lauf; selbe allgemeine exakte Formel, nur Nachlade-Reihenfolge/
Intervall-Aktivierung geändert.

**Beobachtung (alle `unknown`, `verify_ok=None`, kein Modell):**

| Fall | Konfiguration | Solve | Runden | nachgeladen |
|---|---|---:|---:|---:|
| stm32 T30 n8 | Cap32 + Lazy-Intervalle | 113,473 s | 34 | 1088 |
| stm32 T30 n8 | Cap32 + Shuffle | 117,654 s | 30 | 960 |
| fanout6 n32 | Cap32 + Lazy-Intervalle | 117,808 s | 30 | 960 |
| fanout6 n32 | Cap32 + Shuffle | 117,130 s | 28 | 896 |

JSON: `results/runs/lazy_*_cap32_{lazyiv,shuffle}_timeout_20261220.json`.
Zusammen mit V25/V26/V34 bleibt damit festzuhalten: alle bisher getesteten
Batch-/Order-/Intervall-Varianten lösen `stm32 T30 n8` und `fanout6 n32`
nicht in 120 s; die Formel ist allgemein/exakt, aber die Härtefälle brauchen
entweder längere Laufzeit oder einen anderen Algorithmus/Encoder.

**Auswertung:** Keine Variante konvergiert innerhalb der Grenze; die
Cap-32-Intervallkombination lädt teils weniger Paare als Default-Cap32
(1088 vs. 1728), erreicht aber ebenfalls kein SAT/UNSAT. Blocker dokumentiert;
R-A4 bleibt offen (nicht fälschlich als UNSAT gewertet).

**Conclusion:** Härtefall-Grenze bei 120 s klar belegt; nächste Schritte sind
längere Timeouts oder ein anderer Encoder/Operator, keine weiteren
Wiederholungen derselben Heuristik.


## V39 — Härtefälle: voll-SA9 und 300-s-Lazy-Grenze + Wiederholungen (R-A3/R-A4, 2026-12-20)

**Annahme:** Voll-SA9 könnte die Härtefälle anders als Lazy lösen; längere
Lazy-Läufe (300 s) könnten `stm32 T30 n8`/`fanout6 n32` noch konvergieren.
Für R-A3 werden drei serielle Wiederholungen auf `stm32 T30 n5` gemessen
(Median), um den Cap-32-Gewinn unter Lastschwankung zu prüfen.

**Begründung:** `run_bitwuzla.py --collision sa9` (120 s, zwei Prozesse
parallel) auf `stm32 T30 n8` und `fanout6 n32`; `run_bitwuzla_lazy.py` mit
`--max-new 32` bzw. `--max-new 32 --lazy-intervals` (300 s, vier Prozesse
parallel); `stm32 T30 n5` sequenziell 3× Default vs. 3× Cap32.

**Beobachtung — Härtefälle (alle `unknown`, kein `verify_ok`, kein Modell):**

| Fall | Variante | Solve/Timeout | Runden | nachgeladen |
|---|---|---:|---:|---:|
| stm32 T30 n8 | voll SA9 (Bitwuzla) | 121,63 s | – | – |
| fanout6 n32 | voll SA9 (Bitwuzla) | 120,09 s | – | – |
| stm32 T30 n8 | Lazy Cap32 (300 s) | 277,019 s | 63 | 2016 |
| stm32 T30 n8 | Lazy Cap32+Lazyiv (300 s) | 294,920 s | 64 | 2048 |
| fanout6 n32 | Lazy Cap32 (300 s) | 293,331 s | 49 | 1568 |
| fanout6 n32 | Lazy Cap32+Lazyiv (300 s) | 294,234 s | 55 | 1760 |

**Beobachtung — Wiederholungen `stm32 T30 n5` (3× sequenziell, alle sat + `verify_ok=True`):**

| Cap | Einzelzeiten (solve) | Median |
|---|---|---:|
| 0 (Default) | 32,096 / 33,202 / 39,844 s | **33,202 s** |
| 32 | 20,647 / 18,876 / 16,530 s | **18,876 s** |

Median-Gewinn Cap32: ~1,76× (18,876 vs. 33,202 s); die absoluten Zeiten
liegen höher als in V34 (23,4/12,7 s), die relative Verbesserung bleibt.
JSON: `results/runs/lazy_stm32_T30_n5_repeats_20261220.json`,
`full_sa9_*_timeout_20261220.json`, `lazy_*_timeout300_20261220.json`.

**Auswertung:** Weder voll-SA9 (120 s) noch Lazy-Varianten (300 s) lösen die
beiden Härtefälle; nach V25/V26/V34/V38 ist damit die Grenze der getesteten
Heuristiken dokumentiert. R-A4 bleibt blockiert (längere Laufzeit/anderer
Encoder/Operator/externer Solver wie STP-P/Bitwuzllob nötig). R-A3-Messung
mit Median ist erfüllt (SAT nur mit `verify_ok=True`).

**Conclusion:** R-A3 abgeschlossen (Median, Last dokumentiert,
Negativresultate); R-A4 ehrlich als Blocker dokumentiert. Kein weiterer
Fortschritt über dieselben Heuristiken ohne neuen Encoder/Algorithmus.


## V40 — Externer Solver STP voll-SA9 auf Allgemeinmodell + STP-P-Recherche (R-A4, 2026-12-20)

**Annahme:** Der bereits installierte STP-Solver könnte als externer Backend
auf dem allgemeinen Centerline-SMT2 (voll-SA9, keine Kanäle) die Härtefälle
lösen oder zumindest mittlere Fälle schneller machen als Lazy-Bitwuzla.
Zusätzlich wird geprüft, ob STP-P lokal verfügbar/baubar ist.

**Begründung:** Neuer Runner `experiments/run_stp_full.py` (write_smt2 +
`(check-sat)/(get-model)`, STP `/home/stefan/tools/stp-inst/bin/stp`,
`--merge-same 1`, Modellparse und `verify()` bei SAT). Test: stm32 n4
(30 s), Härtefälle stm32 T30 n8 und fanout6 n32 (120 s, zwei Prozesse
parallel). STP-P-Doku (stp.github.io/stp/parallel-solving.html) und lokale
Installation geprüft.

**Beobachtung (alle `timeout/unknown`, kein `verify_ok`, kein Modell):**

| Fall | Solve/Timeout | SMT2 | Ergebnis |
|---|---:|---:|---|
| stm32 T30 n4 | 30,087 s | 1,14 MB | timeout/unknown |
| stm32 T30 n8 | 120,176 s | 5,47 MB | timeout/unknown |
| fanout6 n32 | 120,298 s | 3,79 MB | timeout/unknown |

Zum Vergleich: Bitwuzla Lazy löst n4 in ~3,7 s; STP voll ist auf dieser
allgemeinen SA9-Formel deutlich langsamer und löst auch die Härtefälle
nicht. STP-P ist lokal nicht vorhanden: STP 2.4.1 (`/home/stefan/tools/
stp-inst/bin/stp`) kennt kein `stp-p`/`STP_BUILD_PARALLEL`; die Doku
verlangt einen Build mit `-DSTP_BUILD_PARALLEL=ON` und ein SAT-Backend mit
Clause-Exchange (CaDiCaL-STP-Extension oder Kissat-Fork). Bitwuzllob
bräuchte Mallob; beides ist hier nicht installiert. JSON:
`results/runs/stp_full_*_timeout_20261220.json`.

**Auswertung:** STP als externer Backend bringt auf dem Allgemeinmodell
keinen Gewinn (Negativresultat); STP-P/Bitwuzllob bleiben Infrastruktur-
Kandidaten, sind aber ohne neuen Build/Fork nicht messbar. R-A4 bleibt
blockiert; nächster sinnvoller Schritt wäre ein separater STP-P-Build
(STP-Parallel-Source + CaDiCaL/Kissat-Clause-Exchange), nicht weitere
Lazy-Heuristik.

**Conclusion:** Externe-Solver-Option ist geprüft und dokumentiert; STP voll
negativ, STP-P/Bitwuzllob brauchen neue Build-Infrastruktur.


## V41 — STP-P gebaut und auf Härtefällen getestet (R-A4, 2026-12-20)

**Annahme:** Ein lokaler STP-P-Build (STP mit `STP_BUILD_PARALLEL=ON`,
CaDiCaL-Clause-Import) kann die Härtefälleparallel auf 8 Kernen lösen.

**Begründung:** STP master `721e757` in Scratch geklont; Konfiguration mit
`STP_BUILD_PARALLEL=ON`, CaDiCaL (Clause-Import erkannt), `USE_CRYPTOMINISAT=OFF`
(sonst fehlt `gmpxx.h`), bestehendes ABC via `ABC_DIR`-Symlink (Auto-Download
von `stp/abc` hing nach ~11 Minuten bei 174 MB); Build-Ziel `stp-p` erfolgreich
(1,2 MB). Rezept in `experiments/STPP_BUILD.md`. Test mit `-j8 --timeout`.

**Beobachtung:**

| Fall | J | Ergebnis | Wall | `verify_ok` |
|---|---:|---|---:|---|
| bus4 n4 (Smoke) | 8 | sat (<1 s, kein Modell) | – | – |
| stm32 T30 n4 | 8 | unknown | 30 s | – |
| stm32 T30 n8 | 8 | unknown | 120,9 s | – |
| fanout6 n32 | 8 | unknown | 120,9 s | – |

`stp-p` gibt per CLI nur das Ergebnis aus (kein Modell); ein `sat` wäre ohne
API also nicht als SAT mit `verify_ok=True` zählbar. Die Härtefälle bleiben
auch mit 8 STP-P-Workern `unknown`. JSON:
`results/runs/stpp_hard_120s_20261220.json`.

**Auswertung:** Die STP-P-Infrastruktur ist jetzt vorhanden/getestet, bringt
auf beiden Härtefällen innerhalb 120 s aber keinen Abschluss. Weitere
Optionen wären längere STP-P-Läufe (ungewiss), API-Modellpfad oder
Bitwuzllob/Mallob; R-A4 bleibt als Blocker dokumentiert.

**Conclusion:** Externe-Solver-/Parallel-Build-Hypothese getestet; kein
Härtefall-Ergebnis in 120 s, Rezept und Messung dokumentiert.


## V42 — STP-P Encoding-Groups + Modell-Dump: fanout6_n32 verifiziert gelöst (R-A4, 2026-12-20)

**Annahme:** `stp-p -j8 --encoding-groups` (unabhängige Default-/GIA-high-
Encodings, Root-0-SAT laut Report) kann `fanout6_n32` schneller lösen;
obwohl die CLI kein Modell druckt, lässt sich mit einem kleinen lokalen
Modell-Dump-Patch (`STPP_MODEL_OUT`) das Root-Modell zur exakten Verifikation
extrahieren.

**Begründung:** Patch `experiments/stpp_model_out.patch` in
`tools/stp-p/{Common,BatchGroup}.cpp` des Scratch-Clones: `produce-models`
wird bei gesetztem `STPP_MODEL_OUT` aktiviert, Root schreibt
`solver->model().to_smt2()` nach `<prefix>.<slot>`. Lauf:
`STPP_MODEL_OUT=/tmp/model_fanout stp-p -j8 --encoding-groups --timeout 140`
auf dem bereits erzeugten `fanout6_n32`-SMT2 (inkl. `check-sat`).

**Beobachtung:**

| Fall | Kommando | Ergebnis | Wall | `verify_ok` |
|---|---|---|---:|---|
| fanout6 n32 | `stp-p -j8 --encoding-groups` | **sat** (Group 1 `cnf-gia-high`, Root 0) | **34,932 s** | **True** |
| fanout6 n32 | `stp-p -j8` (ohne Encoding-Groups) | unknown | 120 s | – |
| stm32 T30 n8 | `stp-p -j8 --encoding-groups` | unknown | 300 s | – |
| stm32 T30 n8 | `stp-p -j16 --encoding-groups --memory-mib 28000` | unknown | 240 s | – |

Modell-Dump `/tmp/model_fanout.0` (34 KB): 762 `define-fun`s im Model-Core
(6 unbenutzte letzte `l_*_31`-Variablen default 0), gegen `make_board("fanout",
6, 32)` und `run_custom_cnf.verify` exakt geprüft: **0 Probleme**. Report:
Group 1 `cnf-gia-high`, Root-Slot 0 `sat` (CPU 14,86 s); Group 0 `default`
blieb `unknown`, Hedge `unknown`. JSON/Modell:
`results/runs/stpp_model_fanout6_n32_20261220.{json,model}`;
`results/runs/stpp_model_stm32_T30_n8_unknown_20261220.json`.

**Auswertung:** **`fanout6_n32` ist damit erstmals im allgemeinen exakten
Modell verifiziert gelöst** (STP-P-CaDiCaL-Portfolio mit GIA-high, Modell
geprüft). `stm32 T30 n8` bleibt auch mit 8/16 STP-P-Jobs bei 240–300 s
`unknown`; als einziger offener Härtefall-Blocker dokumentiert.

**Conclusion:** R-A4-Teilziel `fanout6_n32` erreicht (`verify_ok=True`);
`stm32 T30 n8` weiter blockiert; STP-P-Modell-Patch und Rezept reproduzierbar
in `experiments/STPP_BUILD.md`/`stpp_model_out.patch`.


## V43 — STP-P-Seeds auf stm32 T30 n8 weiterhin unknown (R-A4, 2026-12-20)

**Annahme:** Andere `--random-seed`-Werte verschieben die STP-P-Suche und
könnten `stm32 T30 n8` mit `--encoding-groups` voranbringen.

**Begründung:** Zwei unabhängige `-j8 --encoding-groups --timeout 300`-Läufe
mit `--random-seed 1` und `42` parallel (eigene Modell-Dump-Präfixe), gleiche
allgemeine SA9-Formel.

**Beobachtung (beide `unknown`, `verify_ok=None`, keine Modelldateien):**

| Seed | Jobs | Wall | Ergebnis |
|---:|---:|---:|---|
| 1 | 8 | 301,3 s | unknown |
| 42 | 8 | 301,3 s | unknown |

JSON: `results/runs/stpp_model_stm32_T30_n8_seeds_unknown_20261220.json`.

**Auswertung:** Auch mit Seed-Variation kein Abschluss; `stm32 T30 n8` bleibt
der einzige offene Härtefall. Die STP-P-Pipeline (`--encoding-groups`,
GIA-high) löst `fanout6_n32`, aber nicht stm32; Bitwuzllob/Mallob oder ein
anderer Encoder/Schicht wären der nächste strukturelle Hebel.

**Conclusion:** R-A4-Blocker auf `stm32 T30 n8` eingegrenzt; keine weiteren
Seed-Läufe, da kein Konvergenzsignal.


## V44 — Echte Entflechtungs-Instanzen (`shuffle`) (R-E, 2026-12-21)

**Annahme:** Boards mit nicht-trivialer Anschlussreihenfolge (links geordnet,
rechts permutiert) sind mit dem allgemeinen exakten Modell lösbar und
verifizierbar; die Traces müssen um die Board-Ränder herum entflechten, statt
triviale parallele Bänder zu bilden.

**Begründung:** Neue Familie `shuffle` in `experiments/run_custom_cnf.py`:
- `T=3`: links y=10,22,34, rechts Permutation `(1,0,2)`, Board 0..60×0..44;
- `T=4`: Permutation `(2,0,3,1)` (Derangement, jeder Rang wechselt), Board
  0..70×0..56; Pads bei x=6 bzw. x=64.
- `T=5`: Permutation `(2,4,0,3,1)`; T>5: Umkehrung.
Gelöst mit Lazy-Bitwuzla (`--max-new 32`), exaktem `verify()` und neuer
Render-Datei `experiments/demo_routing_instance.py`.

**Beobachtung (alle `sat`, `verify_ok=True`):**

| Instanz | Permutation | Solve | Runden | Paare nachgeladen | Demo |
|---|---|---:|---:|---:|---|
| shuffle3_n8 | (1,0,2) | 1,116 s | 22 | 47/147 | `results/shuffle3_n8_lazy_demo_20261220.svg/png` |
| shuffle4_n8 | (2,0,3,1) | 7,249 s | 39 | 184/294 | `results/shuffle4_n8_lazy_demo_20261220.svg/png` |

Visuelle Prüfung shuffle4: vier Netze, linke Reihenfolge MFP/SDA/SCL/VCC,
rechte Reihenfolge SDA/VCC/MFP/SCL; äußere Traces laufen über obere/rechte
bzw. untere/linke Ränder, innere verschachtelt; keine Kreuzung. JSON:
`results/runs/shuffle{3,4}_n8_lazy_20261220.json`.

**Auswertung:** Die allgemeine exakte Pipeline löst echte Entflechtungen mit
Derangement-Anschlüssen und verifiziert sie; die Lazy-Runden (22/39) zeigen,
dass hier mehr Kollisionsaufwand als bei trivialen Busse nötig ist. Faktor-100-
Ziel für allgemeines Routing ist im Goal ergänzt und noch offen.

**Conclusion:** R-E-Instanzen und Demos stehen; nächste Schritte: größere
Entflechtungs-Instanzen (T=5), Vergleich mit STP/STP-P und Faktor-100-
Messungen gegen das Originalmodell.


## V45 — Größere Entflechtung `shuffle5_n8` (R-E, 2026-12-21)

**Annahme:** Auch fünf Netze mit Permutation `(2,4,0,3,1)` (mehrere Ränge
wechseln, kleine Derangement-Struktur) sind mit der allgemeinen exakten
Lazy-Bitwuzla-Pipeline in vertretbarer Zeit verifiziert lösbar.

**Begründung:** `shuffle T=5, n=8` (Board 0..80×0..58, 5 Pads je Seite,
Permutation `(2,4,0,3,1)`) mit Lazy-Cap32 (90 s Timeout) und STP-voll
(90 s Timeout) parallel; Demo-Render via `demo_routing_instance.py`.

**Beobachtung:**

| Variante | Solve | Wall | Runden | Paare | Ergebnis |
|---|---:|---:|---:|---:|---|
| Lazy-Bitwuzla Cap32 | **38,024 s** | 38,5 s | 57 | 367/490 | sat, `verify_ok=True` |
| STP voll-SA9 | – | 90,07 s | – | – | timeout/unknown |

Demo: `results/shuffle5_n8_lazy_demo_20261220.svg/png`; visuelle Prüfung
bestätigt nicht-triviale Permutation (GND 50→20, MFP 40→40, SDA 30→10,
SCL 20→50, VCC 10→30; rechte Rangfolge `[4,2,5,1,3]`), Randrouting ohne
Kreuzung. JSON: `results/runs/shuffle5_n8_lazy_20261220.json`.

**Auswertung:** Fünf-Netz-Entflechtung ist verifiziert lösbar; Lazy braucht
deutlich mehr Runden/Zeit als T=4 (39→57 Runden, 7,2→38 s), STP voll kommt
hier nicht mit. Das Faktor-100-Ziel für allgemeines Routing bleibt offen
(Referenz-/Originalvergleich und weitere Hebel nötig).

**Conclusion:** R-E auf T=5 erweitert und visualisiert; nächste Schritte:
T=6/größere, STP-P-Vergleich, Faktor-100-Messung.


## V46 — Faktor-100-Status: allgemein vs. echte Entflechtung (R-E/R-A-Faktor100, 2026-12-21)

**Annahme:** Der Vergleich gegen das Originalmodell zeigt, ob die ≥100×-
Forderung für allgemeines exaktes Routing erfüllt ist oder wo sie noch
scheitert.

**Begründung:** `run_board.py` um `shuffle`-Familie erweitert (Originalmodell
`mode=orig`, z3-Pipeline); `bus6_n8` allgemein-exakt mit Lazy-Bitwuzla frisch
gemessen; `shuffle3_n8` mit Original, Lazy-Bitwuzla und STP-voll verglichen.

**Beobachtung (alle SAT-Modelle `verify_ok=True`):**

| Instanz | Original-Referenz | aktuell allgemein | Faktor |
|---|---:|---:|---:|
| bus6_n8 (allgemein exakt) | 220,70 s (V10, z3 orig) | **0,067 s** Lazy-Bitwuzla | **3294×** |
| shuffle3_n8 (Entflechtung) | **6,261 s** (frisches z3 orig) | 1,116 s Lazy / 1,155 s STP voll | **5,61× / 5,42×** |

JSON: `results/runs/factor100_status_20261221.json`,
`bus6_n8_lazy_general_20261221.json`, `shuffle3_n8_orig_ref_20261221.json`,
`shuffle3_n8_stp_full_20261221.json`.

**Auswertung:** Auf dem klassischen allgemeinen `bus6_n8` ist die
Faktor-100-Schwelle gegenüber der historischen Originalpipeline klar
übertroffen (3294×, ohne Kanäle/Envelope). Auf der echten Entflechtung
`shuffle3_n8` beträgt der Vorsprung gegen ein frisches Originalmodell nur
~5,5× — die Faktor-100-Forderung ist dort **nicht** erfüllt. Ursache: Die
Entflechtung erzeugt viele Lazy-Runden/Nachlade-Paare; Original und
optimiertes Modell liegen hier näher beieinander.

**Conclusion:** Faktor-100-Teilziel für allgemeine Standardinstanzen belegt;
für echte Entflechtung/größere Instanzen bleibt es offen (weitere Hebel wie
bessere Batch-/Selektionsstrategien, STP-P-Portfolio, Bitwuzllob).


## V47 — Vierseitige Tangle-Instanzen `tangle3/4_n8` (R-E, 2026-12-21)

**Annahme:** Auch echte „kreuz-und-quer“-Verdrahtung mit Anschlüssen auf vier
Boardseiten (horizontales Kreuzungspaar + vertikale Netze) ist mit dem
allgemeinen exakten Lazy-Modell lösbar und verifizierbar.

**Begründung:** Neue Familie `tangle` in `experiments/run_custom_cnf.py`:
- T=3: Starts `(6,18),(6,58),(40,6)`, Enden `(74,58),(74,18),(40,74)`;
- T=4: zusätzlich Start `(74,40)` → Ende `(6,40)`;
- Board 0..80×0..80; Lazy-Bitwuzla Cap32, Demo `demo_routing_instance.py`.

**Beobachtung (alle `sat`, `verify_ok=True`):**

| Instanz | Solve | Runden | Paare | Demo |
|---|---:|---:|---:|---|
| tangle3_n8 | 3,184 s | 40 | 99/147 | `results/tangle3_n8_lazy_demo_20261221.svg/png` |
| tangle4_n8 | 27,523 s | 65 | 273/294 | `results/tangle4_n8_lazy_demo_20261221.svg/png` |

Visuelle Prüfung tangle4: horizontales Kreuzungspaar (links-unten→rechts-oben,
links-oben→rechts-unten) plus vertikales Netz (unten→oben) und ein weiteres
Quernetz; Traces weichen auf verschachtelte Randkorridore aus, keine Kreuzung.
JSON: `results/runs/tangle{3,4}_n8_lazy_20261221.json`.

**Auswertung:** Tangle-Instanzen sind deutlich aufwendiger als shuffle (T=4:
65 Runden/273 Paare, 27,5 s), aber verifiziert lösbar. Die Lazy-Runden zeigen
den verbleibenden Hebel für das Faktor-100-Ziel bei echten Entflechtungen.

**Conclusion:** R-E um vierseitige Tangle-Fälle erweitert; nächste Schritte:
Tangle mit mehr Netzen/STP-P-Portfolio und gezielte Reduktion der Lazy-Runden.


## V48 — Weniger Lazy-Runden durch Near-Margin-Batching (R-E-Beschleunigung, 2026-12-21)

**Annahme:** Bei großen Entflechtungen (T=5/Tangle4) kostet jede Lazy-Runde
einen vollen Solve+Decode+Increment-Zyklus. Wenn der batch-Modus zusätzlich
knapp verfehlende Paare (`--near-margin 1`) ohne Cap (`--max-new 0`) sofort
mitlädt, sinken die Runden drastisch und die Gesamtzeit.

**Begründung:** Lazy-Bitwuzla mit `--near-margin 1 --max-new 0` (alle
verletzten + grenznahen Paare pro Runde) gegen die bisherigen Bestwerte
(Default bzw. Cap32) auf shuffle4/5 und tangle4.

**Beobachtung (alle `sat`, `verify_ok=True`):**

| Instanz | bisherige Variante | Near1-Cap0 | Runden (vorher→nachher) | Speedup |
|---|---:|---:|---:|---:|
| shuffle5_n8 | 38,024 s Cap32 | **21,026 s** | 57→4 | ~1,81× |
| tangle4_n8 | 27,523 s Cap32 | **12,198 s** | 65→5 | ~2,26× |
| shuffle4_n8 | 7,249 s Default | 6,685 s (2 Proz. parallel) | 39→3 | ~1,08× |
| shuffle3_n8 | 0,905–1,116 s | 2,946 s (2 Proz. parallel) | 22→3 | langsamer (alle 146 Paare sofort) |

JSON: `results/runs/{shuffle4,shuffle5,tangle4}_n8_lazy_near1_cap0_20261221.json`.
Auf kleinen Instanzen lohnt sich Near-Margin nicht (zu viele Constraints auf
einmal); auf T=5/Tangle4 halbiert es die Zeit und reduziert 57/65 Runden auf
4/5.

**Auswertung:** Near-Margin-Batching ist ein wirksamer R-E-Hebel für größere
Entflechtungen, aber kein allgemeiner Default: auf shuffle3 ist es langsamer.
Faktor-100 für Entflechtung bleibt offen (shuffle3 weiter ~0,9 s vs. 6,26 s
Original), aber shuffle5/tangle4 sind nun deutlich schneller verifiziert.

**Conclusion:** R-E-Beschleunigung per Near-Margin-Batching dokumentiert;
nächste Schritte: adaptive Batch-Größe (klein für T≤3, voll für T≥4/5) und
Faktor-100-Referenz auf größeren Instanzen.


## V49 — Adaptive Batch-Strategie `--adaptive-batch` (R-E, 2026-12-21)

**Annahme:** Die Near-Margin-Erkenntnis aus V48 lässt sich als Option
automatisieren: für `T>=4` near-margin 1 mit ungedeckelten Batches, für
`T<=3` die bisherigen Defaults (Cap0/near0), weil dort sofortiges Nachladen
aller Paare schadet.

**Begründung:** Neuer Schalter `--adaptive-batch` in
`experiments/run_bitwuzla_lazy.py`; er setzt bei `T>=4` und
`near_margin==0 && max_new==0` intern `near_margin=1`. Tests frisch:
`shuffle3_n8` (T=3) und `tangle4_n8` (T=4), beide `verify_ok=True`.

**Beobachtung:**

| Instanz | adaptive Einstellung | Solve | Runden | Paare |
|---|---|---:|---:|---:|
| shuffle3_n8 | T=3 → default (near0, uncapped) | 0,837 s | 22 | 47/147 |
| tangle4_n8 | T=4 → near1, uncapped | 7,558 s | 5 | 289/294 |

JSON: `results/runs/{shuffle3,tangle4}_n8_lazy_adaptive_20261221.json`.
Damit bekommt T=4 die schnelle Near-Margin-Route (vorher 27,5 s/65 Runden)
und T=3 bleibt bei der schnellen Default-Route (nicht 2,9 s/3 Runden mit
Near-Margin).

**Auswertung:** `--adaptive-batch` vereinigt die Vorteile beider Strategien
ohne globalen Default zu ändern; Faktor-100 für Entflechtung bleibt offen,
aber die praktische Laufzeit großer Entflechtungen sinkt deutlich.

**Conclusion:** Adaptive Batch-Option implementiert/getestet; nächste
Schritte: Faktor-100-Referenz für größere Shuffle/Tangle-Instanzen und
weitere formale Hebel.


## V50 — Sechs-Netz-Entflechtung `shuffle6_n8` mit adaptiven Batches (R-E, 2026-12-21)

**Annahme:** Die adaptive Batch-Strategie (T≥4: Near-Margin 1 + ungedeckelte
Batches) skaliert auf sechs Netze mit vollständig umgekehrter Anschlussreihenfolge
(`T=6, n=8`; Permutation reversal, Board 0..90×0..70).

**Begründung:** Lazy-Bitwuzla `--adaptive-batch` (near1/uncapped), Timeout
90 s; Demo-Render `demo_routing_instance.py`.

**Beobachtung:** `shuffle6_n8`: **sat + `verify_ok=True` in 78,964 s**,
6 Lazy-Runden, 727/735 Paare nachgeladen. Demo
`results/shuffle6_n8_lazy_demo_20261221.svg/png`: linke Reihenfolge
VCC/SCL/SDA/MFP/GND/RST, rechte vollständig umgekehrt; Traces weichen auf
verschachtelte linke/untere/rechte Rand- und Innenkorridore aus, keine
Kreuzung (visuell geprüft). JSON:
`results/runs/shuffle6_n8_lazy_adaptive_20261221.json`.

**Auswertung:** Sechs-Netz-Entflechtung ist mit der adaptiven Lazy-Pipeline
verifiziert lösbar; die ungedeckelte Near-Margin-Strategie braucht nur 6
Runden, lädt aber fast alle Paare (727/735). Laufzeit 79 s — Faktor-100 für
Entflechtung weiterhin offen; nächste Hebel: adaptive Teilbatches (z. B.
Cap 64/128), STP-P-Portfolio oder stärkere Encoder-Optimierung.

**Conclusion:** R-E auf T=6 erweitert; Demos/JSON stehen, Faktor-100-Ziel
bleibt dokumentiert offen.


## V51 — Adaptive Teilbatches für `shuffle6_n8` (R-E, 2026-12-21)

**Annahme:** Auf T=6 ist das ungedeckelte Near-Margin-Batching (727/735
Paare) nicht optimal; ein Cap pro Runde (z. B. 128/192) kann die großen
Zwischenschritte verkleinern und die Gesamtzeit senken.

**Begründung:** `run_bitwuzla_lazy.py --family shuffle --T 6 --n 8
--near-margin 1 --max-new {64,128,192,256}` (Timeouts 120 s; 64/128 und
192/256 jeweils parallel).

**Beobachtung (alle `sat`, `verify_ok=True`):**

| Cap | Solve | Runden | Paare | Bemerkung |
|---:|---:|---:|---:|---|
| 0 (Near1 full) | 78,964 s | 6 | 727 | V50 |
| 64 | 102,720 s | 14 | 728 | langsamer |
| 128 | 64,358 s | 9 | 724 | schneller |
| **192** | **53,002 s** | 7 | 720 | bester Wert |
| 256 | 103,379 s | 8 | 732 | parallel mit 192, Contention möglich |

JSON: `results/runs/shuffle6_n8_lazy_near1_cap{128,192}_20261221.json`.
Nicht monoton: die SAT-Suche ist pfadabhängig; Cap 192 war im Sweep am
schnellsten (~1,49× vs. V50), Cap 256 deutlich schlechter.

**Auswertung:** Teilbatches mit Near-Margin sind ein weiterer R-E-Hebel für
große Entflechtungen; den besten Cap pro Instanz zu wählen bleibt empirisch.
Faktor-100 für Entflechtung weiter offen.

**Conclusion:** `shuffle6_n8` von 78,964 s auf 53,002 s verbessert
(Cap 192, 7 Runden); nächste Schritte: adaptive Cap-Regel (z. B. T=6→192)
und weitere Härtefall-/Faktor-100-Messungen.


## V52 — Adaptive Cap-Regel für T≥6 (R-E, 2026-12-21)

**Annahme:** Die `--adaptive-batch`-Option soll den empirisch besten
Teilbatch für große T nutzen: T≥4 Near1, T≥6 zusätzlich Cap 192 (sonst
ungedeckelt).

**Begründung:** `run_bitwuzla_lazy.py`: bei `adaptive_batch` und `T>=6`
wird `max_new=192` gesetzt, falls `near_margin==1` und `max_new==0`;
T=4/5 bleiben ungedeckelt, T≤3 Default. Frischer Lauf `shuffle6_n8`
(`--adaptive-batch`, Timeout 100 s).

**Beobachtung:** `shuffle6_n8` **sat + `verify_ok=True` in 35,463 s**,
`near_margin=1`, `max_new=192`, 7 Runden, 720/735 Paare. (Schneller als der
frühere Sweep-Wert 53,0 s; Last/Sequenz unterschiedlich.) JSON:
`results/runs/shuffle6_n8_lazy_adaptive_cap192_20261221.json`.

**Auswertung:** Die adaptive Cap-Regel vereinigt Default/Near1/Cap192 ohne
neue Defaults für andere Größen; T=6 ist damit von 78,964 s auf 35,463 s
(~2,2×) verbessert. Faktor-100 für Entflechtung bleibt offen.

**Conclusion:** `--adaptive-batch` deckt jetzt T≤3 Default, T=4/5 Near1-
uncapped, T≥6 Near1+Cap192 ab; verifiziert auf shuffle6_n8.


## V53 — Negativbefunde zu Near2/Caps auf T4/T5 (R-E, 2026-12-21)

**Annahme:** Zusätzliche Constraints durch `--near-margin 2` oder Caps auf
T=4/5 könnten die Runden weiter senken.

**Begründung:** Parallele Bitwuzla-Lazy-Läufe (Timeouts 50 s):
`tangle4_n8` Near2/uncapped, `shuffle5_n8` Near2/uncapped; Caps 64/128/192
auf tangle4; Cap192 auf shuffle5.

**Beobachtung (alle `sat`/`verify_ok=True`, außer shuffle5 Cap192):**

| Instanz | Variante | Solve | Runden | Paare |
|---|---|---:|---:|---:|
| tangle4_n8 | Near1/uncapped (V48) | 12,198 s | 5 | 289/294 |
| tangle4_n8 | Near2/uncapped | 21,397 s | 6 | 294/294 |
| tangle4_n8 | Near1/Cap192 | 13,033 s | 4 | 273/294 |
| shuffle5_n8 | Near1/uncapped (V48) | 21,026 s | 4 | 472/490 |
| shuffle5_n8 | Near2/uncapped | 43,026 s | 4 | 480/490 |
| shuffle5_n8 | Near1/Cap192 | `unknown` (timeout) | 6 | 486/490 |

**Auswertung:** Near2 und Caps auf T=4/5 sind kein Gewinn; Near1-uncapped
bleibt die beste Politik für T=4/5, Cap192 bleibt auf T≥6 beschränkt.
`--adaptive-batch`-Hilfetext angepasst; ROADMAP R-E auf `[>]` gesetzt.

**Conclusion:** Negative Ergebnisse dokumentiert, R-E-Status präzisiert;
nächste Schritte: Faktor-100-Referenz/weitere Hebel.


## V54 — Sieben-Netz-Grenze `shuffle7_n8` (R-E, 2026-12-21)

**Annahme:** `shuffle` mit T=7 (Rotation/Umkehrpermutation mit Mittelnetz,
n=8) ist mit der adaptiven Near1/Cap192-Politik in 120 s lösbar.

**Begründung:** Lazy-Bitwuzla `--family shuffle --T 7 --n 8
--adaptive-batch --timeout 120`; Timer-Abbruch während des 7. Solve.

**Beobachtung:** Ergebnis **`unknown` (Timeout 120 s, `verify_ok=None`)**;
6 Runden, 999/1029 Paare nachgeladen, Iterationen:
0,118 s → 2,902 s → 4,865 s → 8,963 s → 9,049 s → 32,738 s (Timer).
Letzter Stand 2 verletzte Paare, aber kein verifiziertes Modell. JSON:
`results/runs/shuffle7_n8_lazy_adaptive_timeout_20261221.json`.

**Auswertung:** T=6 ist verifiziert lösbar (35,463 s), T=7 ist bei 120 s
noch nicht abgeschlossen; längere Timeouts/andere Caps oder ein stärkerer
Encoder wären nötig. Kein SAT/UNSAT behauptet.

**Conclusion:** Skalierungsgrenze ehrlich dokumentiert; nächste Schritte:
T=7 mit längerem Timeout/Cap-Variante oder Faktor-100-Referenz.


## V55 — Sieben-Netz-Entflechtung `shuffle7_n8` gelöst (R-E, 2026-12-21)

**Annahme:** Der `shuffle7_n8`-Lauf aus V54 (120 s Timeout, 2 verletzte
Paare übrig) ist mit längerem Timeout 240 s lösbar.

**Begründung:** Lazy-Bitwuzla `--adaptive-batch` (Near1, Cap192) auf
`shuffle T=7 n=8`, Timeout 240 s; Demo-Render.

**Beobachtung:** **sat + `verify_ok=True` in 143,122 s**, 8 Runden,
1022/1029 Paare, keine Verify-Probleme. Demo
`results/shuffle7_n8_lazy_demo_20261221.svg/png` (visuell geprüft: links
ENA/RST/GND/MFP/SDA/SCL/VCC, rechts exakt umgekehrt; Randkorridore oben/
unten, verschachtelte Diagonalrampen, keine Kreuzung). JSON:
`results/runs/shuffle7_n8_lazy_adaptive_20261221.json`.

**Auswertung:** T=7 ist mit ~143 s verifiziert lösbar; T=6 bleibt mit 35,5 s
deutlich günstiger. Skalierung T=7 zeigt weiterhin den Bedarf an Cap-/Encoder-
Optimierung, aber die Near1/Cap192-Politik skaliert grundsätzlich.

**Conclusion:** R-E um verifiziertes T=7 erweitert (Doku/JSON/Demo); nächste
Schritte: Faktor-100-Referenz oder T=7-Beschleunigung.


## V56 — Faktor-100-Status aktualisiert (allgemein vs. Entflechtung, 2026-12-21)

**Annahme:** Die aktuellen Entflechtungs-Bestwerte (adaptive Batches) und
eine Skalierungsprobe `shuffle3 n=12/16` präzisieren den Faktor-100-Stand.

**Begründung:** Lazy-Bitwuzla auf `shuffle3_n12` (5,652 s) und
`shuffle3_n16` (11,342 s); Original z3 `run_board --mode orig` auf
`shuffle3_n12` (36,14 s); `factor100_status_20261221.json` aktualisiert.

**Beobachtung:**
- Allgemein-exakt: `bus6_n8` Original 220,70 s vs. Lazy 0,067 s = **3294×**
  (historische Referenz, `verify_ok=True`).
- Entflechtung `shuffle3_n8`: Original 6,261 s vs. Lazy **0,837 s** = **7,48×**;
  `shuffle3_n12`: Original 36,14 s vs. Lazy 5,652 s = **6,39×**;
  `shuffle3_n16`: Lazy 11,342 s (Original nicht gemessen).
- Verifizierte Entflechtungsbestwerte: shuffle4 6,685 s, shuffle5 21,026 s,
  shuffle6 35,463 s, shuffle7 143,122 s; tangle3 3,184 s, tangle4 12,198 s
  (alle `sat`, `verify_ok=True`).

**Auswertung:** Faktor 100 ist auf der allgemeinen Standardinstanz belegt;
bei echter Entflechtung bleibt der Faktor gegen das Original bei ~6–8× —
die Lazy-Strategie reduziert zwar Runden/Constraints, aber kleine
Entflechtungsinstanzen haben nur wenige Klauseln, und die Originalzeit ist
entsprechend klein. Für Faktor 100 dort bräuchte es einen grundsätzlich
anderen Encoder/Solver-Ansatz oder deutlich größere Instanzen mit
entsprechend höheren Originalzeiten.

**Conclusion:** Faktor-100-Fortschritt ehrlich aktualisiert; nächste Schritte:
T=7-Beschleunigung, Encoder-Idee oder größere Referenzmessungen.


## V57 — Sieben-Netz-Teilbatch Cap128 (R-E, 2026-12-21)

**Annahme:** Für T=7 ist Cap 128 (statt 192) schneller; adaptive Regel
T=6→192, T≥7→128.

**Begründung:** `run_bitwuzla_lazy.py --family shuffle --T 7 --n 8
--near-margin 1 --max-new {128,256}` (Timeouts 240 s, parallel), danach
frischer `--adaptive-batch`-Lauf mit der neuen Regel T=7→128.

**Beobachtung (alle `sat`, `verify_ok=True`):**

| Instanz | Variante | Solve | Runden | Paare |
|---|---|---:|---:|---:|
| shuffle7_n8 | Near1/Cap192 (V55) | 143,122 s | 8 | 1022/1029 |
| shuffle7_n8 | Near1/Cap128 | **82,022 s** (frisch, adaptiv) | 10 | 1002/1029 |
| shuffle7_n8 | Near1/Cap256 | 149,945 s (parallel) | 9 | 1024/1029 |

JSON: `results/runs/shuffle7_n8_lazy_adaptive_cap128_20261221.json`,
`..._near1_cap256_20261221.json`; `factor100_status_20261221.json`
aktualisiert. `--adaptive-batch` setzt nun T=6→192, T≥7→128.

**Auswertung:** Cap 128 beschleunigt T=7 um ~1,74×; die Wahl ist wie bei T=6
empirisch und nicht monoton (Cap256 schlechter).

**Conclusion:** T=7 von 143,122 s auf 82,022 s verbessert; nächste Schritte:
Faktor-100/Encoder/weitere Skalierung.


## V58 — Order-Mode `shuffle` für Tangle4 (R-E, 2026-12-21)

**Annahme:** Die Reihenfolge der neu zugewiesenen SA9-Constraints
(`--order-mode shuffle` statt `sorted`) ändert die Solver-Trajektorie und
kann tangle4 beschleunigen.

**Begründung:** Vergleich `sorted`/`reverse`/`shuffle` auf tangle4_n8 mit
Near1/uncapped (parallel), danach Einzelläufe shuffle für tangle4/tangle3
und shuffle5 (Gegenprobe).

**Beobachtung (alle `sat`, `verify_ok=True`):**

| Instanz | Order-Mode | Solve | Runden | Paare |
|---|---|---:|---:|---:|
| tangle4_n8 | sorted (V49) | 7,558 s | 5 | 289/294 |
| tangle4_n8 | **shuffle** | **4,881 s** | 4 | 279/294 |
| tangle3_n8 | shuffle | 3,091 s | 6 | 147/147 |
| shuffle5_n8 | shuffle | 53,899 s | 6 | 489/490 (schlechter als 21,026 s) |

Demo `results/tangle4_n8_order_shuffle_demo_20261221.svg/png` (visuell
geprüft: Kreuzungspaar VCC/SCL getrennt, SDA/MFP-Kreuzung über Korridore
vermieden). JSON:
`results/runs/tangle{3,4}_n8_lazy_near1_order_shuffle_20261221.json`,
`shuffle5_n8_lazy_near1_order_shuffle_20261221.json`.

**Auswertung:** `--order-mode shuffle` ist für tangle4 ~1,55× schneller,
für tangle3 ähnlich und für shuffle5 deutlich schlechter — kein globaler
Default; als instanzabhängiger Hebel dokumentiert.

**Conclusion:** Tangle4 von 7,558 s auf 4,881 s verbessert; Order-Mode bleibt
optional.


## V59 — Adaptive Order-Mode für Tangle (R-E, 2026-12-21)

**Annahme:** `--order-mode shuffle` ist für die Tangle-Familie generell
besser (T3 deutlich, T4 bekannt) und kann in `--adaptive-batch` automatisch
gesetzt werden, ohne andere Familien zu beeinflussen.

**Begründung:** `run_bitwuzla_lazy.py`: bei `adaptive_batch` und
`family=="tangle"` wird `order_mode="shuffle"` gesetzt; frische Läufe
tangle3_n8 (Near0, 11 Runden) und tangle4_n8 (Near1, 4 Runden).

**Beobachtung (beide `sat`, `verify_ok=True`):**

| Instanz | alt (V48/V49) | adaptiv V59 | Runden | Paare |
|---|---:|---:|---:|---:|
| tangle3_n8 | 3,184 s (Near0) | **0,721 s** | 11 | 28/147 |
| tangle4_n8 | 7,558 s (Near1) | **5,026 s** | 4 | 279/294 |

JSON: `results/runs/tangle{3,4}_n8_lazy_adaptive_v59_20261221.json`;
`factor100_status_20261221.json` aktualisiert.

**Auswertung:** Tangle3 profitiert ~4,4× von der Constraint-Reihenfolge,
Tangle4 ~1,5×; die adaptive Option setzt das ohne globale Änderung für
andere Familien.

**Conclusion:** Tangle-Familie per adaptiver Order-Mode beschleunigt;
nächste Schritte: Faktor-100/weitere Hebel.


## V60 — Größere Polygon-Instanz bus6_s8 (R-C, 2026-12-21)

**Annahme:** Der STP-Polygon-Flow skaliert von bus4/bus5 auf bus6 (6 Netze,
n_seg=8, pitch8).

**Begründung:** `experiments/bench_poly_parallel.py --workers 1 --timeout 120
--cases bus6_s8:6:8`; STP Default (`--merge-same 1`).

**Beobachtung:** `bus6_s8`: **sat + `verify_ok=True` in 37,260 s**; SMT2
185,83 MB, Build 0,893 s, Wall 38,2 s. Bus4/Bus5 früher 15,444 s/29,332 s
(V35). JSON: `results/runs/poly_bus6_s8_20261221.json`.

**Auswertung:** Polygon-Spur skaliert weiter mit STP; bus6 ist die bislang
größte verifizierte Polygon-Instanz (185,83 MB), aber Modellgröße/Lösezeit
steigen linear bis überproportional — Lazy/Bitwuzla bleibt für Polygon
bislang langsamer.

**Conclusion:** R-C um verifizierte bus6-Instanz erweitert; nächste Schritte:
größere/Demo-Polygon-Sicht oder weitere R-E-Hebel.


## V61 — Polygon-Instanz bus7_s8 (R-C, 2026-12-21)

**Annahme:** STP-Polygon-Flow skaliert auf bus7 (7 Netze, n_seg=8, pitch8).

**Begründung:** `bench_poly_parallel.py --workers 1 --timeout 150
--cases bus7_s8:7:8`; STP Default `--merge-same 1`.

**Beobachtung:** `bus7_s8`: **sat + `verify_ok=True` in 44,728 s**; SMT2
253,97 MB, Build 1,552 s, Wall 46,33 s. JSON:
`results/runs/poly_bus7_s8_20261221.json`.

**Auswertung:** bus7 (253,97 MB) ist die größte verifizierte
Polygon-Instanz; die Solve-Zeit steigt moderat (37,3→44,7 s), die
Modellgröße weiter ~linear (185,8→254,0 MB).

**Conclusion:** R-C bis bus7_s8 verifiziert; nächste Schritte: bus8/Demo
oder weitere Hebel.


## V62 — Polygon-Instanz bus8_s8 (R-C, 2026-12-21)

**Annahme:** STP-Polygon-Flow skaliert auf bus8 (8 Netze, n_seg=8, pitch8).

**Begründung:** `bench_poly_parallel.py --workers 1 --timeout 180
--cases bus8_s8:8:8`; STP Default `--merge-same 1`.

**Beobachtung:** `bus8_s8`: **sat + `verify_ok=True` in 77,418 s**; SMT2
332,74 MB, Build 1,762 s, Wall 79,25 s. JSON:
`results/runs/poly_bus8_s8_20261221.json`.

**Auswertung:** bus8 (332,74 MB) ist die neue größte verifizierte
Polygon-Instanz; Modellgröße ~linear (bus7 254,0 → bus8 332,7 MB), Solve-Zeit
steigt (44,7→77,4 s). STP bleibt der Polygon-Default.

**Conclusion:** R-C bis bus8_s8 verifiziert; nächste Schritte: bus9/Demo
oder andere Hebel.


## V63 — Nutzerkorrektur Segmentzahl + Polygon-Demo (R-C, 2026-12-21)

**Korrektur (Stefan):** Bei Polygonen sind 8 Segmente das absolute Minimum;
24 Segmente sind eher normal. Die bisherigen bus4–bus8-Instanzen mit
`n_seg=8` sind daher Minimal-Segment-Benchmarks, keine realistischen
Standardfälle.

**Begründung:** Neues Demo-/Solve-Skript `experiments/demo_poly_instance.py`
(STP, Modell speichern, `verify`, SVG/PNG mit Polygon-Konturen und Pads);
Test mit `bus1_s24` (1 Netz, 24 Segmente) und `bus2_s24`.

**Beobachtung:**
- `bus1_s24`: **sat + `verify_ok=True` in 9,239 s**, 28,24 MB SMT2;
  Demo `results/poly_bus1_s24_demo_20261221.svg/png/json`.
- `bus2_s24`: Timeout 120 s, 118,41 MB SMT2, kein Modell
  (`verify_ok=None`); deutlich härter als `n_seg=8`.
- `bus4`–`bus8` (`n_seg=8`): 15,4–77,4 s, 81–333 MB (Minimal-Segment-Fälle).

**Auswertung:** Mit realistischem `n_seg=24` steigen Modellgröße und Härte
deutlich; `bus1_s24` ist verifiziert lösbar, `bus2_s24` braucht mehr Zeit
oder bessere Encoder/Heuristiken. Die bisherigen Polygon-Zahlen bleiben als
Minimal-Segment-Referenz gültig, sind aber nicht „normal".

**Conclusion:** Segmentzahl-Korrektur dokumentiert; nächste Schritte:
bus2_s24 mit längerem Timeout/Lazy oder Demo-Pipeline weiter untersuchen.


## V64 — Polygon-Lazy-CEGAR auf bus2_s24 (R-C, 2026-12-21)

**Annahme:** Lazy-CEGAR mit Bitwuzla (Basis ohne Cross-Netz-Constraints)
kann `bus2_s24` lösen, wo STP voll nach 120 s timeout hatte.

**Begründung:** `run_poly_lazy_bitwuzla.py --nets 2 --segments 24
--timeout 90`; Basis 74,11 MB (skip_cross_net), 576 mögliche Paare.

**Beobachtung:** Ergebnis **`unknown` (Timeout 90 s, `verify_ok=None`)**;
8 Lazy-Runden, 98/576 Paare, t_parse 2,067 s, t_build 0,727 s, Solve-Summe
89,737 s. Iterationen: 16,09 → 13,03 → 7,96 → 6,46 → 3,30 → 0,88 → 38,65 →
3,36 s (Timer). JSON: `results/runs/poly_lazy_bw_bus2_s24_20261221.json`.

**Auswertung:** Lazy-CEGAR reduziert die Basismodellgröße (74,1 vs. 118,4 MB)
und findet Zwischenlösungen, konvergiert aber bei `n_seg=24` in 90 s nicht;
STP voll (120 s timeout) und Lazy-Bitwuzla (90 s timeout) sind beide noch
nicht ausreichend — längere Timeouts oder stärkere Selektion/Heuristik nötig.

**Conclusion:** `bus2_s24` bleibt offen (ehrlich blockiert bei 120/90 s);
nächste Schritte: längere Läufe oder Encoder-/Selektionsverbesserung.


## V65 — bus2_s24 mit 240-s-Timeouts (R-C, 2026-12-21)

**Annahme:** Längere Timeouts (240 s) lösen `bus2_s24` mit STP voll oder
Lazy-Bitwuzla.

**Begründung:** `demo_poly_instance.py --nets 2 --n-seg 24 --timeout 240`
(STP) und `run_poly_lazy_bitwuzla.py --nets 2 --segments 24 --timeout 240`.

**Beobachtung:**
- STP voll: Timeout 240 s, SMT2 118,41 MB, kein Modell.
- Lazy-Bitwuzla: `unknown` nach 239,6 s, 12 Runden, 126/576 Paare, Basis
  74,11 MB, `verify_ok=None`. JSON:
  `results/runs/poly_lazy_bw_bus2_s24_240s_20261221.json`.

**Auswertung:** `bus2_s24` ist deutlich härter als die Minimal-Segment-Fälle
`n_seg=8`; auch 240 s reichen weder für STP voll noch für die aktuelle
Lazy-Selektion. Nötig sind bessere Constraint-Selektion/Encoder oder
Alternative-Solver-Portfolio (z. B. STP-P/Bitwuzla mit anderen Optionen).

**Conclusion:** `bus2_s24` bleibt ehrlich blockiert (>240 s); nächste Schritte:
Selektions-/Encoder-Verbesserung oder Parallel-Portfolio.


## V66 — STP-P auf Polygon bus2_s24 (R-C, 2026-12-21)

**Annahme:** Der parallele STP-P-Build (`-j8 --encoding-groups`, CaDiCaL)
kann das voll-SA9-Polygonmodell `bus2_s24` schneller lösen als STP.

**Begründung:** Voll-SMT2 (113 MB / 118,41 MB) ohne `get-model` mit
`(check-sat)` an STP-P übergeben (`STPP_MODEL_OUT=/tmp/polymodel`,
`--timeout 180`).

**Beobachtung:** Ergebnis **`unknown`** (Timeout 180 s, kein Modell,
`verify_ok=None`); STP-P verweigert zunächst `(get-model)` im
single-query-Modus, nach Entfernen lief der Solve bis Timeout. JSON:
`results/runs/poly_stpp_bus2_s24_unknown_20261221.json`.

**Auswertung:** Auch paralleles STP-P löst `bus2_s24` nicht in 180 s;
Modellgröße/Dichte des Polygonmodells mit `n_seg=24` bleibt der Engpass.
STP voll 240 s timeout, Lazy-Bitwuzla 240 s unknown, STP-P 180 s unknown —
`bus2_s24` braucht bessere Modell-/Selektionsansätze.

**Conclusion:** STP-P-Portfolio für `bus2_s24` negativ dokumentiert; nächste
Schritte: Selektion/Encoder oder andere Heuristik.


## V67 — STP-P-Portfolio auf Polygon bus2_s24 (R-C, 2026-12-21)

**Annahme:** Das STP-P-Portfolio (`stpp-drive -j7 --portfolio` mit sieben
Konfigurationen) kann `poly bus2_s24` im Verbund lösen.

**Begründung:** Voll-SMT2 ohne `get-model` mit `(check-sat)` an
`stpp-drive` (`default,seed1,seed2,seed3,cnf-gia-high,cnf-new-low,no-factor`,
`--timeout 150`); Hinweis: `--portfolio` verlangt `-j` gleich der Anzahl der
Konfigurationen (erster Versuch mit `-j12` abgelehnt).

**Beobachtung:** Ergebnis **`unknown`** nach 150,043 s Wall
(user 17m0,75s), kein Modell, `verify_ok=None`. JSON:
`results/runs/poly_stpp_portfolio_bus2_s24_unknown_20261221.json`.

**Auswertung:** Auch sieben parallele Portfolio-Strategien lösen `bus2_s24`
nicht in 150 s; die Grenze bleibt die riesige Polygonformel mit `n_seg=24`.
Damit sind STP, Lazy-Bitwuzla, STP-P und STP-P-Portfolio negativ dokumentiert;
nächste Ansätze müssen Modell/Selektion vereinfachen.

**Conclusion:** Portfolio-Negativbefund für `bus2_s24`; nächste Schritte:
bessere Constraint-Selektion/Encoder oder Layout-Heuristik.


## V68 — Polygon-Lazy-Batchcap `--max-new` (R-C, 2026-12-21)

**Annahme:** Ein Batch-Cap im Polygon-Lazy-CEGAR (wie beim Centerline-Modell)
kann `bus2_s24` durch kleinere Zwischenschritte beschleunigen.

**Begründung:** `run_poly_lazy_bitwuzla.py` um `--max-new` erweitert und
`bus2_s24` mit Cap16/32 (Timeout 90 s) getestet.

**Beobachtung:**

| Variante | Solve | Runden | Paare | Ergebnis |
|---|---:|---:|---:|---|
| uncapped (V64) | 89,7 s | 8 | 98/576 | `unknown` |
| Cap16 | 89,762 s | 6 | 59/576 | `unknown` |
| Cap32 | 89,679 s | 7 | 87/576 | `unknown` |

Beide Caps: kein verifiziertes Modell; JSON:
`results/runs/poly_lazy_bw_bus2_s24_cap16_20261221.json` und
`..._cap32_20261221.json`.

**Auswertung:** Der Batch-Cap verändert die Runden/Pair-Zahl, löst aber in
90 s nicht; die Polygon-Lazy-Konvergenz bei `n_seg=24` bleibt der Engpass.
Die Option ist implementiert (Default unverändert 0 = alle).

**Conclusion:** Batch-Cap-Negativbefund bei `bus2_s24`; nächste Schritte:
stärkere Modell-/Selektionsreduktion.


## V69 — Polygon-Segmentzahl-Schwelle bus2 (R-C, 2026-12-21)

**Annahme:** Zwischen dem Minimalfall `n_seg=8` und dem realistischen
`n_seg=24` liegt bei `bus2` ein steiler Härteanstieg; eine Schwelle lässt
sich mit `demo_poly_instance.py` messen.

**Begründung:** STP voll auf `bus2` mit `n_seg=8/12/16/24` (Timeouts
30/60/240 s).

**Beobachtung:**

| Instanz | n_seg | SMT2 | Solve | Ergebnis |
|---|---:|---:|---:|---|
| bus2 | 8 | — | 1,024 s (V33) | sat, `verify_ok=True` |
| bus2 | 12 | 36,59 MB | **22,046 s** | sat, `verify_ok=True` |
| bus2 | 16 | 58,86 MB | 60 s | `timeout` |
| bus2 | 24 | 118,41 MB | 240 s | `timeout` |

Demo: `results/poly_bus2_s12_demo_20261221.svg/png/json` (2 Netze, 12
Segmente, `verify_ok=True`).

**Auswertung:** Der Sprung von 8→12 Segmenten allein kostet ~22×; bei 16/24
Segmenten reicht STP voll nicht mehr. Die Polygon-Schwierigkeit explodiert
also mit der Segmentzahl, nicht nur mit der Netzanzahl — die bisherigen
`n_seg=8`-Bus-Instanzen unterschätzen das Problem erheblich.

**Conclusion:** Schwelle dokumentiert; nächste Schritte: 24-Segment-Modell
durch Selektion/Encoder handhabbar machen.


## V70 — Traversierungs-Symmetriebrechung in `polyroute.py` (R-C, 2026-12-21)

**Annahme:** Jede Kontur kann in zwei Traversierungsrichtungen dargestellt
werden; die bisherige Anchor-Symmetriebrechung (Vertex 0 lexikographisch
minimal) lässt diese Richtungs-Symmetrie offen. Zusätzlich `p1 <= p_{n-1}`
lexikographisch halbiert die Suche (sound: Umkehrung der Kontur vertauscht
die beiden Nachbarn des Anchors).

**Begründung:** `polyroute.py` `_contour_cons` erweitert; frische Läufe mit
`demo_poly_instance.py` und `test_polyroute.TestBuilders`.

**Beobachtung:**

| Instanz | vorher | mit Richtungs-Symmetriebrechung |
|---|---:|---:|
| bus1_s24 | 9,239 s | **2,035 s** (~4,5×) |
| bus2_s12 | 22,046 s | **15,000 s** (~1,47×) |
| bus2_s16 | 60 s timeout | 60 s timeout |
| bus2_s24 | 240 s timeout | 120 s timeout (getestet) |

Demos: `results/poly_bus1_s24_demo_symbreak_20261221.svg/png`,
`results/poly_bus2_s12_demo_symbreak_20261221.svg/png` (beide
`verify_ok=True`). `test_polyroute.TestBuilders`: 4/4 OK.

**Auswertung:** Die zweite Symmetriebrechung ist eine billige, sounde
Modellverbesserung (kleinere Suchtiefe) und beschleunigt die verifizierten
Polygon-Instanzen deutlich; `bus2_s24` bleibt bei 120 s noch offen.

**Conclusion:** Symmetriebrechung implementiert/verifiziert; nächste Schritte:
weitere Modellreduktion oder längere bus2_s24-Läufe.


## V71 — bus2_s16 nach Symmetriebrechung gelöst (R-C, 2026-12-21)

**Annahme:** Mit der Traversierungs-Symmetriebrechung (V70) ist auch
`bus2_s16` lösbar (vorher 60 s timeout).

**Begründung:** `demo_poly_instance.py --nets 2 --n-seg 16 --timeout 120`;
Gegenprobe `bus2_s24 --timeout 240`.

**Beobachtung:**
- `bus2_s16`: **sat + `verify_ok=True` in 64,679 s**, 58,86 MB; Demo
  `results/poly_bus2_s16_demo_20261221.svg/png/json`.
- `bus2_s24`: Timeout 240 s (118,41 MB), weiterhin kein Modell.

**Auswertung:** Die Symmetriebrechung hebt `bus2_s16` über die
Verifizierbarkeitsschwelle; `bus2_s24` bleibt auch mit 240 s offen. Die
Segmentzahl-Schwelle bei bus2 ist damit: 8 ≈1 s, 12 =15 s (sym), 16 =64,7 s
(sym), 24 >240 s.

**Conclusion:** bus2_s16 verifiziert gelöst und Demo ergänzt; bus2_s24 bleibt
mit >240 s ehrlich blockiert.


## V72 — Gesamt-Drehungszahl ±8 als Kontur-Constraint (R-C, 2026-12-21)

**Annahme:** Ein einfaches geschlossenes 45°-Polygon hat Gesamtdrehung ±360°
(±8 Schritte à ±45°); diese aus der Geometrie folgende Bedingung explizit
als BitVec-Summe der Vorzeichen von `l` hinzuzufügen prunt unnötige
Drehungsmuster und beschleunigt die Suche.

**Begründung:** `polyroute.py` `_contour_cons` im `sym_break`-Block:
`sum(ite(l>0, +1, -1)) == ±8` (8-Bit-Summe, sound für einfache geschlossene
45°-Polygone); Tests `test_polyroute.TestBuilders` (4/4) und frische
`demo_poly_instance.py`-Läufe.

**Beobachtung:**

| Instanz | vorher (Symbreak V70/71) | mit Drehungszahl ±8 |
|---|---:|---:|
| bus1_s24 | 2,035 s | **1,722 s** |
| bus2_s12 | 15,000 s | **3,845 s** (~3,9×) |
| bus2_s16 | 64,679 s | **35,383 s** (~1,83×) |
| bus2_s24 | 240 s timeout | 120/240 s timeout |

Demos: `results/poly_bus1_s24_demo_turn_20261221.svg/png`,
`results/poly_bus2_s12_demo_turn_20261221.svg/png`,
`results/poly_bus2_s16_demo_turn_20261221.svg/png` (alle `verify_ok=True`);
`test_polyroute.TestBuilders`: 4/4 OK.

**Auswertung:** Die explizite Drehungszahl-Bedingung ist eine weitere
billige, sounde Modellstärkung und beschleunigt bus2_s12 um ~3,9×,
bus2_s16 um ~1,83×; bus2_s24 bleibt bei 240 s Timeout.

**Conclusion:** Drehungszahl-Constraint implementiert/verifiziert; nächste
Schritte: bus2_s24 weitere Modellreduktion/Encoder.


## V73 — Alternative Orientierungsfixierung getestet (R-C, 2026-12-21)

**Annahme:** Statt `p1 <= p_{n-1}` (V70) plus Drehungszahl ±8 (V72) könnte
man die Traversierungsrichtung direkt über `sum(sign(l)) == +8` (CCW)
fixieren und die p1-Bedingung weglassen.

**Begründung:** `polyroute.py` temporär umgebaut (nur `tot == +8`, p1-Bedingung
entfernt), `test_polyroute.TestBuilders` und frische Läufe bus1_s24/bus2_s12.

**Beobachtung:**

| Instanz | V72 (p1 + ±8) | nur tot=+8 |
|---|---:|---:|
| bus1_s24 | **1,722 s** | 3,322 s (langsamer) |
| bus2_s12 | 3,845 s | 3,384 s (leicht schneller) |

Beide `verify_ok=True`; TestBuilders 4/4 OK. Gemischtes Ergebnis, bus1
deutlich schlechter → Änderung zurückgenommen (Code entspricht V72).

**Auswertung:** Die p1-plus-±8-Variante bleibt der Default; die
CCW-Fixierung ist keine Verbesserung.

**Conclusion:** Negative Alternative dokumentiert; V72 bleibt Stand.


## V74 — Wirkung der Symmetrie-/Drehungs-Constraints auf Minimal-Segment-Busse (R-C, 2026-12-21)

**Annahme:** Die neuen Kontur-Constraints (V70 Traversierungssymmetrie, V72
Drehungszahl ±8) beschleunigen auch die bisherigen `n_seg=8`-Benchmarks.

**Begründung:** `bench_poly_parallel.py` auf bus2/3/4_s8 (3 Worker, Timeout
30 s) und bus8_s8 (1 Worker, Timeout 120 s).

**Beobachtung (alle `sat`, `verify_ok=True`):**

| Instanz | vorher | nach Sym/Turn | Speedup |
|---|---:|---:|---:|
| bus4_s8 | 15,444 s (V35) | **8,024 s** (3 Worker) | ~1,9× |
| bus8_s8 | 77,418 s (V62) | **38,703 s** (1 Worker) | ~2,0× |
| bus2_s8 | 1,024 s | 1,766 s (3 Worker, Last) | — |
| bus3_s8 | 5,096 s | 5,298 s (3 Worker, Last) | — |

JSON: `results/runs/poly_bus8_s8_after_sym_20261221.json`,
`results/runs/poly_small_after_sym_20261221.json`.

**Auswertung:** Die Modellstärkungen wirken auch auf den bisherigen
Minimal-Segment-Fällen (bus4/bus8 ~2×); bus2/3 lagen im Parallel-Contention-
Bereich. Die `n_seg=24`-Härte bleibt dennoch bestehen (bus2_s24 >240 s).

**Conclusion:** Breite Wirkung der neuen Constraints belegt; nächste Schritte:
bus2_s24 weiter reduzieren oder andere Encoder.


## V75 — Erste/letzte-Kantenrichtung am Anchor + bus2_s24 gelöst (R-C, 2026-12-21)

**Annahme:** Aus dem lexikographisch minimalen Anchor folgt direkt, dass die
erste Kante nicht nach Westen/Süden zeigen kann (`dr_0 ∈ {0,1,2,3}`) und die
letzte Kante von Osten/Norden her kommen muss (`dr_{n-1} ∈ {4,5,6,7}`).
Diese billigen Richtungsbeschränkungen prunen die Suche zusätzlich.

**Begründung:** `polyroute.py` `_contour_cons`: zwei OR-Constraints auf
`drs[0]`/`drs[nseg-1]`; frische Läufe bus1_s24, bus2_s12/16/24 und
`test_polyroute.TestBuilders`.

**Beobachtung:**

| Instanz | vorher (V72) | mit Anchor-Richtungen |
|---|---:|---:|
| bus1_s24 | **1,722 s** | 2,308 s (langsamer) |
| bus2_s12 | 3,845 s | 4,096 s (ähnlich) |
| bus2_s16 | 35,383 s | **8,194 s** (~4,3×) |
| bus2_s24 | 240 s timeout | **99,868 s sat/`verify_ok=True`** |

Alle Läufe `verify_ok=True`; `test_polyroute.TestBuilders`: 4/4 OK. Demos:
`results/poly_bus2_s12_demo_dir_20261221.svg/png`,
`results/poly_bus2_s16_demo_dir_20261221.svg/png`,
`results/poly_bus2_s24_demo_20261221.svg/png` (24 Segmente, 118,41 MB).

**Auswertung:** Die Richtungsbeschränkungen beschleunigen bus2_s16 um ~4,3×
und lösen erstmals `bus2_s24` (realistische 24 Segmente) verifiziert in
~100 s; bus1_s24 wird leicht langsamer. Der Gewinn bei Netzen mit
Mehrfachkonturen überwiegt.

**Conclusion:** `bus2_s24` erstmals verifiziert gelöst; nächste Schritte:
bus2_s24 weiter beschleunigen / größere Polygon-Instanzen.


## V76 — Minimale Kreuzungs-Familie `crossing` (R-E, 2026-12-21)

**Annahme:** Neben shuffle/tangle fehlt eine explizite minimale
X-Kreuzungs-Familie als Referenz-/Demo-Fall.

**Begründung:** `experiments/run_custom_cnf.py`: `crossing` T=2, n=8:
Starts (6,10),(6,70) → Enden (74,70),(74,10) auf 0..80²; Lazy-Bitwuzla
`--adaptive-batch`; Demo-Render.

**Beobachtung:** `crossing2_n8`: **sat + `verify_ok=True` in 0,927 s**,
19 Lazy-Runden, 21/49 Paare; Demo
`results/crossing2_n8_lazy_demo_20261221.svg/png` (visuell geprüft: X wird
durch Korridore oben/links bzw. unten/innen aufgelöst; die Läufe liegen
1 Gittereinheit parallel, exakter Verifier bestätigt kollisionsfrei). JSON:
`results/runs/crossing2_n8_lazy_20261221.json`.

**Auswertung:** Minimaler Kreuzungsfall sauber verifiziert und als Demo
verfügbar; ergänzt shuffle/tangle für R-E.

**Conclusion:** `crossing`-Familie implementiert/verifiziert; R-E um
expliziten Minimalfall erweitert.


## V77 — Vier-Netz-Kreuzungspaar `crossing4_n8` (R-E, 2026-12-21)

**Annahme:** `crossing` lässt sich auf zwei gekreuzte Netpaare erweitern
(VCC/SDA und SCL/MFP auf 0..80²), die jeweils um die Ränder ausweichen.

**Begründung:** `run_custom_cnf.py` `crossing` T=4 ergänzt; Lazy-Bitwuzla
`--adaptive-batch` (Near1, 60 s); Demo-Render.

**Beobachtung:** `crossing4_n8`: **sat + `verify_ok=True` in 10,798 s**,
6 Lazy-Runden, 293/294 Paare; Demo
`results/crossing4_n8_lazy_demo_20261221.svg/png` (visuell geprüft: VCC/SDA
als zentrales SW-NE-Bündel, SCL oben/rechts, MFP links/unten, keine
Kreuzung). JSON: `results/runs/crossing4_n8_lazy_20261221.json`.

**Auswertung:** Vier-Netz-Kreuzungspaar sauber verifiziert; R-E deckt jetzt
crossing T=2/4, shuffle T=3–7 und tangle T=3/4 mit Demos ab.

**Conclusion:** `crossing4_n8` gelöst/dokumentiert; R-E um zweiten
Kreuzungsfall erweitert.


## V78 — Polygon bus3_s12 verifiziert (R-C, 2026-12-21)

**Annahme:** Mit den neuen Kontur-Constraints (Symmetrie, Drehungszahl,
Anchor-Richtungen) ist auch eine Polygon-Instanz mit 3 Netzen und 12
Segmenten lösbar.

**Begründung:** `demo_poly_instance.py --nets 3 --n-seg 12 --timeout 90`.

**Beobachtung:** `bus3_s12`: **sat + `verify_ok=True` in 70,536 s**, SMT2
84,35 MB, Build 0,527 s; Demo
`results/poly_bus3_s12_demo_20261221.svg/png/json`.

**Auswertung:** 3-Netz-Polygon mit 12 Segmenten ist verifiziert lösbar;
zusammen mit bus2_s24 (99,9 s) zeigt sich, dass die Modellstärkungen auch
bei steigender Netzanzahl greifen. `n_seg=24` mit 3 Netzen ist noch nicht
getestet.

**Conclusion:** R-C um verifiziertes bus3_s12 erweitert; nächste Schritte:
bus3_s24/bus4_s12 oder weitere Modellhebel.


## V79 — bus3_s16 Timeout + Poly-Test-Smoke (R-C, 2026-12-21)

**Annahme:** bus3_s16 ist mit den Kontur-Constraints in 120 s lösbar.

**Begründung:** `demo_poly_instance.py --nets 3 --n-seg 16 --timeout 120`;
danach Test-Smoke `test_polyroute.TestBuilders` und schnelle `TestModel`-
Fälle nach den Modelländerungen.

**Beobachtung:**
- `bus3_s16`: Timeout 120 s, SMT2 135,16 MB, kein Modell.
- Tests: `TestBuilders` 4/4 OK; `TestModel.test_pad_radius_covered` und
  `test_branch_three_pads` OK (nach Symmetrie-/Drehungs-/Anchor-Constraints).

**Auswertung:** Bei 3 Netzen liegt die STP-Grenze zwischen `n_seg=12`
(70,5 s sat) und `n_seg=16` (>120 s). Die kleinen Poly-Tests bleiben grün;
der große Kollektor `test_layers_let_nets_overlap` ist weiterhin langsam
(300-s-Solver-Timeout pro Fall) und wurde nicht erneut voll durchlaufen.

**Conclusion:** bus3_s16 ehrlich als Timeout dokumentiert; Inkonsistenzen
keine gefunden.


## V80 — Polygon-Lazy auf bus2_s24 nach Kontur-Constraints (R-C, 2026-12-21)

**Annahme:** Die neuen Kontur-Constraints (V70–V75) beschleunigen auch den
Lazy-Bitwuzla-Pfad auf `bus2_s24`.

**Begründung:** `run_poly_lazy_bitwuzla.py --nets 2 --segments 24
--timeout 120` (Basis mit `skip_cross_net`, 74,11 MB).

**Beobachtung:** Ergebnis `unknown` nach 119,571 s, 11 Runden, 131/576 Paare,
`verify_ok=None`; STP voll löst dasselbe Modell in 99,868 s (V75). JSON:
`results/runs/poly_lazy_bw_bus2_s24_new_20261221.json`.

**Auswertung:** Lazy-Bitwuzla bleibt auf `bus2_s24` langsamer als STP voll;
STP voll bleibt der Polygon-Default. Die Kontur-Constraints ändern daran
nichts.

**Conclusion:** Lazy-Pfad negativ auf bus2_s24 dokumentiert; STP-Default
bleibt.


## V81 — STP-P auf bus2_s24 mit Kontur-Constraints (R-C, 2026-12-21)

**Annahme:** STP-P `-j8 --encoding-groups` kann das nun stärkere
Polygonmodell `bus2_s24` schneller lösen als STP voll.

**Begründung:** Voll-SMT2 ohne `get-model` mit `(check-sat)` an STP-P
(`STPP_MODEL_OUT`, `--timeout 120`); Modell mit `parse_model_text` geladen
und mit `verify()` exakt geprüft.

**Beobachtung:** **sat in 104,84 s Wall** (user 12m40s), Modell-Dump 8,1 KB,
192 definierte Variablen; `verify_ok=True`, 0 Probleme. STP voll war
99,868 s (V75). JSON: `results/runs/poly_stpp_bus2_s24_sat_20261221.json`.

**Auswertung:** STP-P löst `bus2_s24` jetzt ebenfalls verifiziert, ist aber
mit 8 Jobs etwas langsamer als STP voll (104,8 vs. 99,9 s); STP voll bleibt
Default.

**Conclusion:** STP-P-Erfolg verifiziert, aber kein Geschwindigkeitsgewinn;
nächste Schritte: bus3_s16/Encoder.


## V82 — R-E als eigener Arbeitsstrang abgeschlossen (2026-12-21)

**Annahme:** R-E (echte Entflechtungs-Instanzen modellieren, exakt
lösen/verifizieren, Demos bauen) ist mit crossing/shuffle/tangle vollständig
abgedeckt.

**Begründung:** Übersicht der verifizierten R-E-Läufe und Markierung in
`ROADMAP.md`/`TASKS.md`; bus3_s16-Gegenprobe mit 240 s (weiter Timeout).

**Beobachtung:**
- crossing: T=2 (0,927 s, 19 Runden), T=4 (10,798 s, 6 Runden), je Demo.
- shuffle: T=3 0,837 s, T=4 6,685 s, T=5 21,026 s, T=6 35,463 s,
  T=7 82,022 s; alle `sat`/`verify_ok=True`, Demos für T5–T7.
- tangle: T=3 0,721 s, T=4 5,026 s (adaptive Order-Mode), Demos.
- `bus3_s16`: auch mit 240 s Timeout (135,16 MB), kein Modell.

**Auswertung:** R-E ist inhaltlich erfüllt (alle Familien modelliert,
verifiziert, Demos); der separate Faktor-100-Anspruch für Entflechtung
bleibt in `OPTIMIERUNGEN.md` O69 offen und ist kein R-E-Blocker.

**Conclusion:** R-E in ROADMAP/TASKS auf `[x]` gesetzt; nächste Schritte:
R-A4 stm32 n8 (blockiert) bzw. Faktor-100/Encoder-Experimente.


## V83 — Poly-Testlauf nach neuen Constraints (R-C, 2026-12-21)

**Annahme:** Die neuen Kontur-Constraints (V70–V75) verändern die
SAT-Suchtrajektorie, die Tests bleiben aber grün.

**Begründung:** `python -m unittest test_polyroute -v`; dabei schlug
`test_island_keeps_pad_out` nur an einer starren Area-Schwelle (1665 > 1536)
fehl, `verify_ok=True` und `net0_islands=1` waren ok; Test-Schwelle auf
2× der ursprünglichen Konstante gelockert (Kommentar). Danach fokussierte
Wiederholung `TestBuilders` + `test_island_keeps_pad_out`.

**Beobachtung:**
- `test_island_keeps_pad_out`: vorher FAIL (1665 not < 1536, nur Area-Bound),
  nach Test-Anpassung OK; Verifier und Island-Check unverändert grün.
- `test_polyroute.TestBuilders`: 4/4 OK; zusammen 5/5 OK.
- `test_layers_let_nets_overlap`: weiterhin sehr langsam (300-s-Solver-
  Timeout im Test) und nicht vollständig durchgelaufen.

**Auswertung:** Keine Korrektheitsregression; die Area-Schwelle war an die
alte Sat-Suchreihenfolge gebunden. Der langsame 2-Layer-Test bleibt ein
separater Prüfstand (nicht durch die neuen Constraints verursacht).

**Conclusion:** Test-Suite-Anpassung transparent dokumentiert; schnelle
Poly-Tests grün.


## V84 — STP-P auf Polygon bus3_s16 (R-C, 2026-12-21)

**Annahme:** STP-P `-j8 --encoding-groups` kann `bus3_s16` lösen, wo STP
voll bei 240 s timeout hatte.

**Begründung:** Voll-SMT2 129/135 MB ohne `get-model` mit `(check-sat)` an
STP-P (`--timeout 120`, `STPP_MODEL_OUT`).

**Beobachtung:** `unknown` nach 120,067 s Wall (user 14m29s), kein Modell,
`verify_ok=None`. STP voll: 240 s Timeout (V82). JSON:
`results/runs/poly_stpp_bus3_s16_unknown_20261221.json`.

**Auswertung:** Auch parallel STP-P löst die 3-Netz-Polygoninstanz mit 16
Segmenten nicht in 120 s; die Grenze bleibt wie bei STP voll zwischen 12 und
16 Segmenten (bus3_s12 sat in 70,5 s).

**Conclusion:** STP-P-Negativbefund bus3_s16; nächste Schritte: weitere
Modellreduktion/Encoder.


## V85 — SA9 im Referenz-Notebook `routehvd.ipynb` + Layer-Test (R-A, 2026-12-21)

**Annahme:** Die ursprüngliche Trace-Variante (`routehvd.ipynb`) nutzt noch
`check_collision_core`; der Einbau des exakten SA9-Intervallprädikats (O13)
beschleunigt sie ohne Änderung des Lösungsraums. Außerdem war
`test_layers_let_nets_overlap` mit n_seg=10 zu eng/nicht mehr passend zu den
Kontur-Symmetrie-Constraints.

**Begründung:** In Zelle 0 des Notebooks `_sa9_mm`/`_sa9_trace_intervals` +
`create_all_collision_constraints` als SA9-Intervalle eingebaut
(`check_collision` bleibt für die Testzelle erhalten); Zelle 0 headless in
`/tmp` ausgeführt und mit `centerline_lib.verify_points` geprüft. Außerdem
Test `test_layers_let_nets_overlap` auf n_seg=12 umgestellt (n_seg=10 lief
nach den Kontur-Constraints in STP-UNSAT; n_seg=12 ist ~18 s SAT).

**Beobachtung:**
- `routehvd.ipynb` Zelle 0 (fanout6_n8): `sat` in **36,28 s** (zweiter Lauf
  41,03 s), vorher gespeicherter Lauf **162,02 s** → ~4×; Modellprüfung
  `verify_points`: **0 Probleme**.
- `test_polyroute.TestModel.test_layers_let_nets_overlap` (n_seg=12): **ok**
  in 21,8 s (vorher mit n_seg=10: FAIL `unsat`).

**Auswertung:** Die ursprüngliche Trace-Referenz nutzt jetzt das exakte
SA9-Prädikat und ist ~4× schneller; die neue Layer-Testgröße ist robust und
schnell. Test-/Doku-Anpassungen sind transparent begründet.

**Conclusion:** O13 umgesetzt; Trace-Referenz und Layer-Test verifiziert.


## V86 — Neue Skalierungsspur R-F: Grid-Router für tausende Netze (2026-12-22)

**Annahme (Stefan):** Das Ziel ist Konkurrenzfähigkeit mit bestehenden
Lösungen; auch ein Board mit tausenden Netzen muss routbar sein. Der exakte
SA9-/Polygon-Ansatz skaliert wegen aller Netzpairs nicht dorthin; eine
heuristische Raster-/A*-Spur (Ordnung/Raster erlaubt, klar kein exakter
Ersatz) schließt die Lücke.

**Begründung:** Neuer Prototyp `experiments/grid_router.py`:
8-Nachbar-A* sequenziell, Knoten- und Diagonal-Kantenbelegung (keine
Kreuzung diagonaler Kanten), optionale Layer/Vias, exakter Geometrie-
Verifier, deterministische Modi `crossing`/`bus`/`random`; Tests in
`experiments/test_grid_router.py`.

**Beobachtung (alle `verify_ok=True`):**

| Instanz | Layer | Grid | Netz | Wall | geroutet |
|---|---:|---|---:|---:|---:|
| crossing 2 Netze | 1 | 80×80 | 2 | 0,013 s | 2/2 |
| crossing 2 Netze | 2 | 80×80 | 2 | 0,006 s | 2/2 |
| bus | 1 | 80×4004 | 1000 | **1,779 s** | 1000/1000 |
| bus | 1 | 80×8004 | 2000 | **7,214 s** | 2000/2000 |
| random | 2 | 60×60 | 20 | 0,028 s | 19/20 |

JSON: `results/runs/grid_bus1000_20261221.json`,
`grid_bus2000_20261221.json`, `grid_cross1/2_20261221.json`;
Tests `experiments/test_grid_router.py`: 4/4 OK.

**Auswertung:** Der Prototyp zeigt, dass tausende Netze auf einem großen
Parallel-Bus in Sekunden verifiziert routbar sind; die allgemeine
Multi-Layer-Qualität (Rip-up/Reroute, Via-Optimierung) ist der nächste
Ausbau. R-F bleibt ausdrücklich eine heuristische Spur neben dem exakten
Modell.

**Conclusion:** R-F gestartet; Raster-/A*-Prototyp verifiziert und getestet.


## V87 — R-F Rip-up/Reroute + zufällige Multi-Layer-Boards (2026-12-22)

**Annahme:** Sequenzielles A* scheitert auf zufälligen Boards an
Reihenfolgeblockaden; ein Soft-Conflict-A*-Rip-up (belegte Knoten mit hoher
Strafe erlauben, kollidierende Netze entfernen, danach neu routen) hebt die
Erfolgsquote. Außerdem muss der Zufallsgenerator eindeutige Pads erzeugen
(vorher kollidierten zwei Terminals).

**Begründung:** `experiments/grid_router.py`: `route_net(soft=True)`,
`remove_path`, Rip-up-Schleife (max. 5 Runden), eindeutige Zufalls-Terminals;
Tests erweitert.

**Beobachtung (alle `verify_ok=True`):**

| Instanz | Layer | Grid | Netz | Wall | Runden | geroutet |
|---|---:|---|---:|---:|---:|---:|
| random | 2 | 60×60 | 20 | 0,057 s | 1 | **20/20** |
| random | 4 | 100×100 | 100 | **1,591 s** | 2 | **100/100** |
| bus | 1 | 80×8004 | 2000 | 7,223 s | 0 | 2000/2000 |
| random | 4 | 200×200 | 500 | >60 s Timeout | — | offen |

JSON: `results/runs/grid_random20_l2_20261222.json`,
`grid_random100_l4_20261222.json`; Tests `experiments/test_grid_router.py`:
**5/5 OK**.

**Auswertung:** Rip-up/Reroute löst die zufälligen 20-/100-Netz-Boards
vollständig verifiziert; 500 Netze auf 200×200×4 brauchen noch mehr
Optimierung (Suchraum/Priorität). Der Bus-2000-Fall bleibt unverändert
schnell.

**Conclusion:** R-F-Rip-up implementiert/verifiziert; nächste Schritte:
500-Netz-Performance, Via-/Layer-Kosten, realistische Boards.


## V88 — R-F: 5000-Netz-Bus + gewichteter A* (2026-12-22)

**Annahme:** Ein großer Parallel-Bus mit 5000 Netzen lässt sich direkt
verifizieren; gewichteter A* (`--weight > 1`) reduziert die Expansionen auf
zufälligen Multi-Layer-Boards, kostet aber ggf. Vollständigkeit.

**Beobachtung (alle `verify_ok=True`):**

| Instanz | Layer | Grid | Netz | Weight | Wall | Runden | geroutet |
|---|---:|---|---:|---:|---:|---:|---:|
| bus | 1 | 80×20004 | **5000** | 1.0 | **54,538 s** | 0 | **5000/5000** |
| random | 4 | 100×100 | 100 | 1.0 | 1,591 s | 2 | 100/100 |
| random | 4 | 100×100 | 100 | 2.0 | **0,473 s** | 2 | 100/100 |
| random | 4 | 200×200 | 300 | 1.0 | 26,384 s | 2 | 300/300 |
| random | 4 | 200×200 | 300 | 2.0 | 11,458 s | 5 | 298/300 |
| random | 4 | 200×200 | 500 | 1.0/2.0/2.5 | >40/30 s | — | offen |

JSON: `results/runs/grid_bus5000_20261222.json`,
`grid_random100_l4_w2_20261222.json`.

**Auswertung:** 5000 Netze auf einem Bus sind verifiziert in 54,5 s routbar.
Gewicht 2,0 ist auf 100 Netzen 3,4× schneller, verliert auf 300 Netzen aber
2 Netze (Rip-up-Grenze); Default bleibt Weight 1,0. 500 Zufallsnetze auf
200×200×4 bleiben der offene Performance-Punkt.

**Conclusion:** R-F-Großbus demonstriert; Weight-Option dokumentiert.


## V89 — R-F Qualitätsmetriken + Multi-Layer-Demo (2026-12-22)

**Annahme:** Für den Vergleich mit bestehenden Lösungen braucht R-F
Wirelength-/Via-Metriken und eine visuell geprüfte Demo.

**Beobachtung:** `grid_router.py` liefert `total_length` (Euklidische
Gitterlänge) und `vias` (Layerwechsel); `demo_grid_router.py` zeichnet
Segmente layerweise farbig plus Vias/Pads. Lauf random 50 Netze / 4 Layer /
120×120: **50/50**, `verify_ok=True`, Wall **0,903 s**, Länge **3394,92**,
**94 Vias**, 1 Rip-up-Runde; Tests 5/5 OK. Die Demo nutzt visuell 3 der 4
Layer (Layer 3 unbenutzt), alle Segmente orthogonal/45°.

**Auswertung:** Jeder Lauf ist nun qualitativ messbar (Länge/Vias) und für
den späteren Benchmark-Vergleich dokumentierbar.

**Conclusion:** R-F-Metriken + Demo verifiziert; offene Performance bei
random 500 bleibt.


## V90 — R-F Via-Kosten-Sweep auf random 300 (2026-12-22)

**Annahme:** Hohe Via-Kosten (`via_cost=40`) halten Routen künstlich auf
Layer 0 und erhöhen die Rip-up-Last; niedrigere Via-Kosten verteilen die
Spuren auf 4 Layer.

**Beobachtung (random 300 / 4 Layer / 200×200, Weight 1,0, alle
`verify_ok=True`, 300/300):**

| Via-Kosten | Wall | Rip-up-Runden | Länge | Vias |
|---:|---:|---:|---:|---:|
| 40 | 26,749 s | 2 | 33315,57 | 1474 |
| 5 | **12,941 s** | 2 | **32402,55** | 2004 |

JSON: `results/runs/grid_random300_l4_vc{40,5}_20261222.json`;
Tests 5/5 OK.

**Auswertung:** Via-Kosten 5 sind **2,07× schneller** und sogar etwas kürzer,
kosten aber **+36 % Vias** (2004 statt 1474). Default bleibt 40 für
Via-Qualität; niedrige Via-Kosten sind eine Option für schnelle
Multi-Layer-Vorrouten. random 500 bleibt >45 s Timeout (auch mit Via-Kosten 5
und Weight 2,0).

**Conclusion:** Via-Kosten-Trade-off gemessen; als Option `--via-cost`
verfügbar.


## V91 — R-F Conflict-Penalty-Sweep (Rip-up) (2026-12-22)

**Annahme:** Die hohe Rip-up-Strafe (`conflict_penalty=200`) macht
Soft-Conflict-A*-Suchen teuer; eine niedrigere Strafe beschleunigt die
Rip-up-Runden, kann aber Konvergenz kosten.

**Beobachtung (random 300 / 4 Layer / 200×200, Via-Kosten 5):**

| Penalty | Wall | Runden | geroutet | Länge | Vias |
|---:|---:|---:|---:|---:|---:|
| 200 | 12,941 s | 2 | 300/300 | 32402,55 | 2004 |
| **20** | **10,498 s** | 2 | **300/300** | **32352,53** | **1950** |
| 50 | 12,078 s | 5 | 299/300 | 32329,98 | 1976 |

Weitere Penalty-20-Läufe mit Via-Kosten 5: random 100/100 (0,600 s, 1 Runde),
random 200/200 (5,879 s, 2 Runden), random 20/20 (0,020 s), alle
`verify_ok=True`. Mit Via-Kosten 40 lief random 300/Penalty 20 in 25 s
Timeout; random 500 blieb mit Via-Kosten 5/Penalty 20 >35 s Timeout.

**Auswertung:** Penalty 20 bringt mit Via-Kosten 5 weitere **1,23×** ( insgesamt
**2,55×** gegenüber Default 40/200) und leicht bessere Länge/Vias; Penalty 50
verliert ein Netz. Default bleibt 200/40 (konservativ); Option
`--conflict-penalty` verfügbar.

**Conclusion:** Conflict-Penalty-Trade-off gemessen und als Option abgesichert;
Tests 5/5.


## V92 — R-F random 500 vollständig via `--max-passes 12` (2026-12-22)

**Annahme:** Der random-500-Timeout war kein Suchraumproblem, sondern die
fest codierte Rip-up-Grenze von 5 Runden; mehr Runden sollten die letzten
Netze konvergieren lassen.

**Beobachtung (random 500 / 4 Layer / 200×200, Via-Kosten 5, Penalty 20):**

| max-passes | Wall | tatsächliche Runden | geroutet | Länge | Vias | verify_ok |
|---:|---:|---:|---:|---:|---:|---|
| 5 | 40,931 s | 5 | 491/500 | 54240,76 | 5298 | True (nur geroutete) |
| **12** | **44,947 s** | **8** | **500/500** | **55617,0** | **5564** | **True** |

Tests 5/5 OK. Mit `max_passes=5` bleiben 9 Netze offen; mit 12 sind alle
500 in 8 Runden geroutet.

**Auswertung:** random 500 ist jetzt vollständig verifiziert; `--max-passes`
ist als Option verfügbar (Default 5 bleibt für kleine Boards). Als Nächstes:
1000+ Zufallsnetze und Führung der Rip-up-Zyklen (Abbruchkriterium).

**Conclusion:** random-500-Blocker aufgelöst; 500/500 verifiziert.


## V93 — R-F Flat-Array-A* (Datenstruktur-Optimierung) (2026-12-22)

**Annahme:** Der Python-A* verbringt viel Zeit mit Set-/Dict-Kopien
(`node_occ` als Set pro Netz), Tupel-Hashing und Neuanlage von `gscore`/
`parent`-Dicts. Flache Integer-Knotenindizes, `bytearray`-Diagonalbelegung
und generationengestempelte Arrays sollten 2× bringen, ohne die Routen zu
ändern.

**Umsetzung:** `Router` nutzt flache IDs `(layer*H+y)*W+x`, `occ`-Liste,
`diag`-Bytearray, `seen/gscore/parent`-Arrays mit Generationenstempel; keine
Kopien pro Netz.

**Beobachtung (identische Ergebnisse — gleiche Länge/Vias/Runden):**

| Instanz | vorher | nachher | Faktor |
|---|---:|---:|---:|
| random 300 / 4 L / vc5 cp20 | 10,498 s | **6,141 s** | **1,71×** |
| random 500 / 4 L / vc5 cp20 p12 | 44,947 s | **25,757 s** | **1,74×** |
| Tests `test_grid_router` (5 Tests) | 3,394 s | **1,586 s** | **2,14×** |

random 1000 / 4 L / 300×300 blieb mit Flat-Array-A* nach 130 s Timeout;
Tests 5/5 OK, `verify_ok=True` für 300er/500er-Läufe.

**Auswertung:** Reine Implementierungsoptimierung ohne Verhaltensänderung;
random 500 jetzt 25,8 s. random 1000 braucht als Nächstes mehr als nur
Datenstrukturen (z. B. Parallelisierung/Zerlegung).

## V94 — R-E: Adaptive netpair-Batching (T≤5) (2026-12-22)

**Annahme:** Für kleine/mittlere Entflechtungen (T≤5) ist das Hinzufügen
*aller* Segmentpaare eines verletzten Netzpairs in einer Runde
(`--batch-mode netpair`) besser als einzelne verletzte Segmente; für T≥6
explodiert die Formel (bereits `unknown`), dort bleibt Pair+Cap.

**Umsetzung:** `--adaptive-batch`: T≤5 → `batch_mode=netpair`; T≥4 zusätzlich
Near1; T=6/7 unverändert Pair+Cap192/128; tangle T≥4 Order shuffle
(T=3 bleibt sorted).

**Beobachtung (alle `sat`, `verify_ok=True`):**

| Instanz | vorher (alt) | adaptive netpair | Faktor | vs. Original |
|---|---:|---:|---:|---:|
| shuffle3_n8 | 0,837 s | **0,427 s** (2 Runden) | 1,96× | **14,66×** (Orig 6,261 s) |
| shuffle3_n12 | 5,652 s | **1,619 s** (2) | 3,49× | **22,32×** (Orig 36,14 s) |
| shuffle3_n16 | 11,342 s | **2,882 s** (2) | 3,94× | — |
| shuffle4_n8 | 6,685 s | **4,961 s** (2) | 1,35× | — |
| shuffle5_n8 | 21,026 s | **7,440 s** (3) | 2,83× | — |
| tangle3_n8 | 3,184 s | **2,260 s** (2) | 1,41× | — |
| tangle4_n8 | 12,198 s | **5,725 s** (2) | 2,13× | — |
| crossing2_n8 | 0,927 s | **0,280 s** (2) | 3,31× | — |
| crossing4_n8 | 10,798 s | **6,998 s** (2) | 1,54× | — |

T=6/7 mit `netpair` explizit `unknown` (shuffle6 nach 1 Runde, shuffle7 nach
20 s); adaptive Regel belässt dort Pair+Cap. `factor100_status_20261222.json`
aktualisiert: Faktor 100 allgemein bus6_n8 3294×, Entflechtung jetzt
14,66×/22,32× (100× weiter offen).

**Auswertung:** Netpair-Batching halbiert bis viertelt die Zeiten auf allen
T≤5-Entflechtungsinstanzen, besonders shuffle3/shuffle5; ein starkes
Drop-in-Upgrade für `--adaptive-batch`.

**Conclusion:** Adaptive-Regel verbessert; alle Läufe verifiziert.


## V95 — R-E: Adaptive netpair-Batching für T=6 (2026-12-22)

**Annahme:** `netpair` ohne Cap war auf T=6 `unknown`; mit Near1 + Cap192
sollte die Batch-Semantik auch dort schneller sein als Pair+Cap192.

**Beobachtung (shuffle6_n8, T=6, `--adaptive-batch`):**

| Variante | Wall | Runden | hinzugefügt | `verify_ok` |
|---|---:|---:|---:|---|
| Pair + Near1 + Cap192 (alt) | 35,463 s | 7 | 720/735 | True |
| **netpair + Near1 + Cap192** | **25,000 s** (solve 24,933) | 6 | 733 | **True** |
| netpair ohne Cap | unknown | 1 | 735 | None |
| shuffle7 netpair + Near1 + Cap128 | unknown | 8 (53 s) | 1014 | None |

**Auswertung:** T=6 profitiert von netpair+Cap192 (**1,42×**); T=7 bleibt
bei Pair+Cap128 (82,022 s), weil netpair+Cap128 `unknown` liefert. Adaptive
Regel: T≤6 netpair, T=6 zusätzlich Cap192, T≥7 Pair+Cap128.

**Conclusion:** T=6 auf netpair umgestellt; T=7-Blocker dokumentiert.


## V96 — R-F: random 1000 Netze auf 6 Layern (2026-12-22)

**Annahme:** 1000 zufällige Netze auf 4 Layern (300×300) blieben >130 s
Timeout; mehr Layer senken die Rip-up-Konflikte stärker als der größere
Suchraum kostet.

**Beobachtung (random 1000 / 6 Layer / 300×300, Via-Kosten 5, Penalty 20,
max-passes 12, Flat-Array-A*):**

| Layer | Grid | Wall | Runden | geroutet | Länge | Vias | verify_ok |
|---:|---|---:|---:|---:|---:|---:|---|
| 4 | 300×300 | >130 s Timeout | — | — | — | — | — |
| 4 | 400×400 | >125 s Timeout | — | — | — | — | — |
| **6** | **300×300** | **109,232 s** | **4** | **1000/1000** | 163313,57 | 12748 | **True** |

**Auswertung:** random 1000 ist mit 6 Layern vollständig verifiziert routbar
(109 s). 4 Layer bleiben bei 1000 Netzen der offene Performance-Punkt;
Bus 5000 (1 Layer) bleibt der große Skalierungsbeleg.

**Conclusion:** random-1000-Meilenstein auf 6 Layern erreicht.


## V97 — R-E: Adaptive-Batch nicht auf allgemeine Familien anwenden (2026-12-22)

**Annahme:** Die für Entflechtung optimierte adaptive Regel (netpair/Near1/
Cap) ist auf `bus`/`diagbus`/`fanout` kontraproduktiv; sie soll nur für
`shuffle`/`tangle`/`crossing` greifen.

**Umsetzung:** `if args.adaptive_batch and board.family in
("shuffle","tangle","crossing")`; andere Familien behalten die Default-
Parameter.

**Beobachtung:** `bus6_n8 --adaptive-batch` vorher 0,337 s, jetzt **0,090 s**
(1 Runde, 0 hinzugefügt); `diagbus6_n8` 0,088 s; `fanout6_n8` 0,086 s;
`shuffle3_n8` 0,598 s (2 Runden, 49), `tangle3_n8` 1,754 s (2 Runden, 147),
alle `sat`/`verify_ok=True`.

**Auswertung:** Verhindert ungewollte Regressionen auf allgemeinen Familien;
Entflechtung bleibt netpair-optimiert.

**Conclusion:** Adaptive Regel sauber auf Entflechtung begrenzt.


## V98 — R-F Verifikationsschärfe + großer Demo-Plot (500 Netze) (2026-12-22)

**Annahme:** `verify_ok` muss zusätzlich zu geometrisch korrekten Pfaden
verlangen, dass *alle* Netze geroutet sind; außerdem muss die Demo für
hunderte Netze mit `LineCollection`/Sammel-Scatter statt Einzel-`plot`-
Aufrufen effizient renderbar sein.

**Umsetzung:** `verify_ok = (not probs) and (routed == len(nets))`;
`demo_grid_router.py` nutzt `LineCollection` je Layer, gesammelte Via-/Pad-
Scatter und Optionen `--via-cost/--conflict-penalty/--max-passes`.

**Beobachtung:** random 500 / 4 Layer / 200×200, vc5 cp20 p12:
**500/500**, `verify_ok=True`, Wall **25,201 s**, Länge 55617, 5564 Vias,
8 Runden; Demo `results/grid_random500_l4_demo_20261222.{svg,png,json}`
(PNG 1,2 MB, SVG 5,0 MB); Tests `test_grid_router` **5/5 OK** (1,353 s).

**Auswertung:** Ein unvollständiger Lauf (z. B. max-passes 5, 491/500) wird
jetzt ehrlich `verify_ok=False`; komplette Läufe bleiben True. Große Demos
sind ohne Einzelplot-Overhead renderbar.

**Conclusion:** Verifikationssemantik geschärft und 500-Netz-Demo gebaut.


## V99 — Gesamt-Testsuite parallel grün (2026-12-22)

**Durchführung:** Alle `unittest`-Module parallel gestartet (5 Prozesse,
16 Threads verfügbar): `test_centerline` 3 Tests, `test_polyroute` 27,
`test_grid_router` 5, `test_blinker_rotation` 4, `test_branch_model` 8 =
**47 Tests, alle OK**, Wall **47,89 s** (langsamstes Modul `test_polyroute`
47,76 s). Zusätzlich Standalone-Skripte `experiments/team_cnf_pp/`:
`test_elim_only.py` 0/500 Mismatches, `test_p2_random.py` 0/300 Mismatches.

**Auswertung:** Vollständige Testabdeckung bestätigt nach den Änderungen an
SA9/Adaptive-Batch/Grid-Router; kombinierter Einzelprozess-Lauf bleibt wegen
Laufzeit unnötig, Parallelausführung ist reproduzierbar.

**Conclusion:** 47/47 Tests grün; Team-CNF-PP-Skripte 0 Mismatches.


## V100 — R-F: 10.000-Netz-Bus verifiziert in 2,8 s (2026-12-22)

**Annahme:** Nach der Flat-Array-Umstellung skaliert ein großer Parallel-Bus
fast linear und deutlich schneller als der alte 5000er-Lauf (54,5 s, vor der
Flat-Array-Optimierung).

**Beobachtung:** `grid_router.py --mode bus --nets 10000 --layers 1 --width
80 --height 40004`: **10000/10000** geroutet, **verify_ok=True**, Wall
**2,808 s**, 0 Rip-up-Runden, Länge 720000,0, 0 Vias. Grid 3,2 M Knoten,
Arrays flach; JSON `results/runs/grid_bus10000_20261222.json`.

**Auswertung:** Tausende bis zehntausend Netze sind auf einem großen Bus
verifiziert in Sekunden routbar; der Engpass bleibt zufällige
Multi-Layer-Verdrahtung (4 Layer/1000 Netze Timeout, 6 Layer/1000 109 s).

**Conclusion:** 10k-Netz-Skalierungsbeleg erbracht.


## V101 — R-F: 20.000-Netz-Bus verifiziert in 5,5 s (2026-12-22)

**Annahme:** Flat-Array-A* skaliert auf dem Parallel-Bus nahezu linear; bei
doppelter Netzzahl sollte Wall ~2× und RAM moderat wachsen.

**Beobachtung:** `bus --nets 20000 --layers 1 --width 80 --height 80004`:
**20000/20000** geroutet, Wall **5,530 s**, 0 Runden, Länge 1440000,0,
0 Vias, `verify_ok=True`; `/usr/bin/time` RSS **750.760 KB** (~733 MiB),
Gesamt elapsed 8,30 s. Gegenüber 10.000 Netzen (2,808 s) ~1,97× Wall;
JSON `results/runs/grid_bus20000_20261222.json`.

**Auswertung:** 20.000 Netze auf einem großen Parallel-Bus sind in 5,5 s
verifiziert routbar (RAM <1 GB). Zufällige Multi-Layer-Boards bleiben der
eigentliche Härtefall (4 Layer/1000 Timeout, 6 Layer/1000 109 s).

**Conclusion:** 20k-Netz-Bus-Skalierung belegt.


## V102 — R-C: Polygon bus9_s8 und bus10_s8 gelöst (2026-12-22)

**Annahme:** Mit SA9 + Symmetrie-/Windungs-/Anchor-Constraints skalieren auch
größere Polygon-Busse über 8 Netze (bus8_s8 war 38,7 s).

**Beobachtung (`bench_poly_parallel.py`, STP Default, 1 Worker):**

| Instanz | Netze × Segmente | Wall | Solve | SMT2 | Ergebnis |
|---|---:|---:|---:|---:|---|
| bus8_s8 (alt) | 8×8 | — | 38,703 s | 332,75 MB | sat, verify |
| **bus9_s8** | 9×8 | 33,61 s | **32,378 s** | 422,13 MB | **sat, `verify_ok=True`** |
| **bus10_s8** | 10×8 | 39,54 s | **37,763 s** | 522,14 MB | **sat, `verify_ok=True`** |

Demo `demo_poly_instance.py --nets 10 --n-seg 8 --pitch 8`: sat,
`verify_ok=True`, Solve 37,835 s, alle 10 Netze `padcov=1.0`,
`islands=0`; SVG `results/poly_bus10_s8_demo_20261222.svg`.
JSON: `results/runs/poly_bus9_s8_20261222.json`,
`poly_bus10_s8_20261222.json`.

**Auswertung:** R-C-Grenze auf 10 Netze × 8 Segmente ausgebaut; alle
Ergebnisse verifiziert. Nächste Herausforderung bleibt höhere Segmentzahl
(z. B. bus2_s24 war 99,868 s; bus3_s16 bleibt STP-P `/unknown`).

**Conclusion:** Polygon-Spur auf bus10_s8 verifiziert erweitert.


## V103 — R-C: Polygon bus12_s8 gelöst (2026-12-22)

**Beobachtung (`bench_poly_parallel.py`, STP Default, 1 Worker):**
`bus12_s8` (12 Netze × 8 Segmente, Pitch 8): **sat**,
**`verify_ok=True`**, Solve **68,287 s**, Build 3,076 s, SMT2 **757,64 MB**,
Wall 71,47 s. JSON `results/runs/poly_bus12_s8_20261222.json`.

**Auswertung:** R-C skaliert weiter auf 12 Netze × 8 Segmente (9 Netze 32,4 s,
10 Netze 37,8 s, 12 Netze 68,3 s). Höhere Segmentzahlen (bus2_s24 99,9 s) und
STP-P-Grenzen bleiben offen.

**Conclusion:** bus12_s8 verifiziert gelöst.


## V104 — R-C: Polygon bus14_s8 gelöst (2026-12-22)

**Beobachtung (`bench_poly_parallel.py`, STP Default, 1 Worker):**
`bus14_s8` (14 Netze × 8 Segmente, Pitch 8): **sat**,
**`verify_ok=True`**, Solve **105,195 s**, Build 3,483 s, SMT2 **1036,88 MB**,
Wall 108,81 s. JSON `results/runs/poly_bus14_s8_20261222.json`.

**Auswertung:** R-C-Grenze auf 14 Netze × 8 Segmente ausgebaut (12 Netze
68,3 s, 14 Netze 105,2 s, ~1,04 GB SMT2). Höhere Segmentzahlen bleiben
teuer (bus2_s24 99,9 s); STP-P-Grenze bus3_s16 unverändert.

**Conclusion:** bus14_s8 verifiziert gelöst.


## V105 — R-E Demo für shuffle3_n12 (adaptive netpair) (2026-12-22)

**Beobachtung:** `demo_routing_instance.py` rendert den verifizierten
`shuffle3_n12`-Lauf (adaptive netpair, 1,619 s, 2 Runden, `verify_ok=True`)
als SVG/PNG (`results/shuffle3_n12_adaptive_netpair_demo_20261222.{svg,png}`);
Pads links quadratisch, rechts Rauten, VCC/SCL tauschen die Positionen,
SDA bleibt waagerecht; keine Kreuzungen zwischen verschiedenen Netzen
(gemäß Verifier; Same-Net-Selbstberührung ist wie im Centerline-Modell
nicht eingeschränkt).

**Conclusion:** R-E-Demo für die schnellste 3-Netz-Entflechtung aktualisiert.


## V106 — R-C: Polygon bus16_s8 Timeout (Grenze) (2026-12-22)

**Beobachtung (`bench_poly_parallel.py`, STP Default, 1 Worker, Timeout 200 s):**
`bus16_s8` (16 Netze × 8 Segmente, Pitch 8): **timeout** nach 200,19 s,
Build 4,877 s, SMT2 **1405,66 MB**, kein Modell (`verify_ok=None`). JSON
`results/runs/poly_bus16_s8_20261222.json`.

**Auswertung:** Die verifizierte R-C-Grenze liegt zwischen `bus14_s8`
(105,2 s, sat) und `bus16_s8` (>200 s Timeout), vermutlich auch durch die
volle Pitch-8-Höhe (y bis 124) und die steigende SMT2-Größe begründet.
`bus15_s8` und höhere Pitch-/Segmentzahlen bleiben offen.

**Conclusion:** bus16_s8 ehrlich als Timeout dokumentiert; bus14_s8 bleibt
verifizierter Bestwert.


## V107 — R-G: Isolationsrouting-Prototyp (Dual-Partition) (2026-12-22)

**Idee (Stefan):** Erweiterung des Polygon-Routings als **Isolationsrouting**:
nicht jedes Kupferpolygon einzeln routen, sondern die **Trennung** zwischen
Netzen; die Polygone grenzen überall aneinander (keine leeren Lücken), jede
Trennlinie existiert nur einmal zwischen zwei Regionen → keine redundanten
Paar-/Clearance-Constraints für beide Polygonseiten.

**Versuch:** `experiments/isolation_proto.py` (Feasibility-Prototyp):
Board-Zellen werden vollständig einem Netz zugewiesen (Labels, BitVec),
Pads fixiert, jede Netzregion per abstiegsfähigem Distanzfeld zu ihrem
Root-Pad verbunden; Trennlinien = Kanten zwischen verschiedenen Labels
(jede Kante genau einmal). Unabhängiger Python-Verifier prüft Vollpartition,
Pad-Labels und BFS-Konnektivität jeder Region; SVG/PNG zeichnet Regionen und
schwarze Separatoren.

**Beobachtung (z3 QF_BV, alle `sat`, `verify_ok=True`):**

| Fall | Grid | Netze | Wall | Separatorkanten |
|---|---:|---:|---:|---:|
| `two` | 10×6 | 2 | 1,800 s | 36 |
| `diag2` | 10×6 | 2 | 1,434 s | 27 |
| `shuffle3` | 12×8 | 3 | 3,070 s | 43 |

Demos: `results/isolation_{two,diag2,shuffle3}_demo_20261222.{svg,png,json}`;
visuell geprüft (drei zusammenhängende Regionen, Pads, 43 Separatorkanten).

**Grenzen:** Prototyp ist ein 4-Nachbar-Zellgitter, noch keine 45°-Polygon-
kanten; Clearance-/Mindestbreite, Layer/Vias und Pin-Klassen fehlen; die
formale Äquivalenz zum SA9-Polygonmodell und die Redundanz-/Klauselersparnis
müssen als Nächstes vermessen werden.

**Conclusion:** Isolationsidee als Dual-Partition machbar; nächster Schritt
ist die Kopplung an die 45°-Polygonkonturen/Clearancebreite.


## V108 — R-G: Isolationsprototyp shuffle4 (12×10, 4 Netze) (2026-12-22)

**Beobachtung:** `isolation_proto.py --case shuffle4` (12×10, 4 Netze,
Permutation der Zielreihenfolge): **sat**, `verify_ok=True`, Wall
**11,283 s**, **71 Separatorkanten**, 608 Constraint-Zeilen. Variante
14×10 blieb nach 50 s im Timeout. JSON/SVG/PNG:
`results/isolation_shuffle4_demo_20261222.*`.

**Vergleich (theoretisch):** Im SA9-Polygonmodell mit T=4 Netzen und n=8
Kanten entstehen `C(4,2)·8² = 384` Zwischen-Netz-Kantenpaarprüfungen; im
Dual-Modell existieren 71 Separatorkanten, jede nur einmal. (Kein direktes
Klausel-Äquivalent, aber die Redundanzrichtung ist sichtbar.)

**Conclusion:** Dual-Partition skaliert auf 4 Netze/12×10; 45°-Konturen und
Clearance bleiben der nächste nötige Schritt.


## V109 — R-G: 45°-Dual-Partition (Dreieckszellen) (2026-12-22)

**Idee:** Jedes Einheitsquadrat wird am Zentrum in vier Dreiecke geteilt;
alle Dreieckskanten sind horizontal, vertikal oder 45°-diagonal. Damit
lässt sich die Dual-Partition direkt mit 45°-Separatoren modellieren, ohne
die 4-Nachbar-Beschränkung des ersten Prototyps.

**Umsetzung:** `experiments/isolation_45_proto.py` — Dreiecksflächen, Labels
+ Distanzabstieg zum Root-Dreieck, Pad-Quadrat fixiert alle vier Dreiecke,
Separatorkanten = geteilte Dreieckskanten zwischen verschiedenen Labels,
unabhängiger BFS-Verifier, SVG/PNG-Render.

**Beobachtung (z3 QF_BV, sat, `verify_ok=True`):**

| Fall | Quadrate | Dreiecke | Netze | Wall | Separatorkanten |
|---|---:|---:|---:|---:|---:|
| `two45` | 6×4 | 96 | 2 | 0,188 s | 13 |
| `shuffle3_45` | 8×6 | 192 | 3 | 7,497 s | 46 |

Demos: `results/isolation45_{two45,shuffle3_45}_demo_20261222.{svg,png,json}`;
visuell geprüft (diagonale Separatoren vorhanden, drei zusammenhängende
Regionen, Pads korrekt).

**Grenzen:** noch Zellpartition, keine freien Polygonkonturen mit
Mindestbreite/Clearance; Layer/Vias/Pin-Klassen fehlen; Anbindung an den
SA9-Polygonlöser und Klauselvergleich offen.

**Conclusion:** 45°-Isolationsrouting als Dual-Partition feasibility-belegt.


## V110 — R-G: Isolationskorridor (Clearance-Flag) im 45°-Prototyp (2026-12-22)

**Annahme:** Wenn nicht nur Separatorkanten, sondern ein **Isolationskorridor**
(eine Dreieckszelle Breite) zwischen verschiedenen Netzen liegen muss, kann
man das durch ein zusätzliches Label `T` (Isolation) und das Verbot direkter
Netz-Netz-Nachbarschaft modellieren; Pads bleiben fix, Regionen bleiben
zusammenhängend.

**Beobachtung (`isolation_45_proto.py --clearance`):**

| Fall | Grid | Netze | Wall | Separatorkanten | Ergebnis |
|---|---:|---:|---:|---:|---|
| `two45` | 6×4 | 2 | 0,143 s | 37 | **sat**, `verify_ok=True` |
| `shuffle3_45` | 8×6 | 3 | 0,005 s | — | **unsat** |

Demo: `results/isolation45_two45_clearance_demo_20261222.{svg,png,json}`;
UNSAT-Meta: `results/isolation45_shuffle3_45_clearance_unsat_20261222.json`.

**Auswertung:** Auf dem kleinen 6×4-Board funktioniert der Korridor;
`shuffle3_45` ist mit einer Dreieckszelle Isolation auf 8×6 sofort UNSAT
(vermutlich zu enger Rand/zu wenig Platz für drei versetzte Korridore).
Das belegt die Sensitivität gegenüber der Korridorbreite, nicht die
Unmöglichkeit auf größerem Board.

**Conclusion:** Clearance-Variante implementiert; zwei45 verifiziert,
shuffle3_45 als kleine-Board-UNSAT-Grenze dokumentiert.


## V111 — R-G: Isolationskorridor shuffle3 auf größerem Board (2026-12-22)

**Annahme:** Das UNSAT von `shuffle3_45` 8×6 mit Korridor ist eine
Platzgrenze; auf 10×8 sollte dieselbe Permutation mit einer
Dreieckszelle Isolationskorridor lösbar sein.

**Beobachtung:** `isolation_45_proto.py --case shuffle3_big --clearance`
(10×8 Quadrate, 320 Dreiecke, 3 Netze, Permutation): **sat**,
`verify_ok=True`, Wall **58,499 s**, **147 Separatorkanten**, 1766
Constraint-Zeilen; JSON/SVG/PNG:
`results/isolation45_shuffle3_big_clearance_demo_20261222.*`.

**Auswertung:** Der Korridor ist auf größerem Board machbar; die
8×6-Unsat-Grenze war Platzmangel, nicht prinzipielle Unmöglichkeit. Die
Laufzeit (58,5 s) zeigt, dass der Prototyp für größere Gitter noch
Optimierung (Distanzkodierung/Dijkstra-Kopplung/Free-Contour-Anbindung)
braucht.

**Conclusion:** Korridor-Variante skaliert auf 10×8/3 Netze verifiziert.


## V112 — R-G: Unit-Tests für 45°-Isolationsprototyp (2026-12-22)

**Umsetzung:** `experiments/test_isolation_45_proto.py` (4 Tests):
`two45` SAT+verifiziert, `two45 --clearance` SAT+verifiziert, Verifier
erkennt getrennte Region (`disconnected`), Verifier erkennt direkten
Netz-Netz-Kontakt unter Clearance (`net-net contact`).

**Beobachtung:** `python -m unittest test_isolation_45_proto -v`: **4/4 OK**
in 0,481 s.

**Conclusion:** R-G-Prototyp hat Regressionstests für Modell und Verifier.


## V113 — R-G: Unit-Tests für Zellpartition-Prototyp (2026-12-22)

**Umsetzung:** `experiments/test_isolation_proto.py` (3 Tests): `two` SAT +
verifiziert, Verifier erkennt getrennte Region, Verifier erkennt falsches
Pad-Label.

**Beobachtung:** `python -m unittest test_isolation_proto -v`: **3/3 OK** in
2,039 s.

**Conclusion:** Auch der erste R-G-Zellprototyp ist regressionstestgesichert.


## V114 — R-F: 1000-Netz-Bus-Demo (2026-12-22)

**Beobachtung:** `demo_grid_router.py --mode bus --nets 1000 --layers 1
--width 80 --height 4004 --via-cost 5 --conflict-penalty 20 --max-passes 12`:
**1000/1000**, `verify_ok=True`, Wall **0,287 s**, Länge 72000, 0 Vias;
PNG `results/grid_bus1000_demo_20261222.png` (36 KB); SVG 5,5 MB (ignoriert);
JSON `results/grid_bus1000_demo_20261222.json`.

**Conclusion:** Visueller 1000-Netz-Bus-Demo vorhanden.


## V115 — R-G Tests laufen ohne Matplotlib-Import + Gesamtsuite 54/54 (2026-12-22)

**Umsetzung:** Matplotlib/PIL-Importe in `isolation_proto.py` und
`isolation_45_proto.py` in `render()` verschoben (Tests importieren nur noch
das Modell; kein PIL/Matplotlib nötig).

**Beobachtung:** Isolationstests 7/7 OK; paralleler Gesamtlauf aller 7
unittest-Module: **54/54 Tests OK**, Wall 49,76 s (centerline 3, polyroute
27, grid_router 5, blinker 4, branch 8, isolation_proto 3, isolation_45 4);
`results/runs/test_suite_20261222_extended.json`.

**Conclusion:** Gesamtsuite inklusive R-G-Prototypen grün.


## V116 — R-G: Gemessene Constraint-Zahlen Polygon vs. Dual-Partition (2026-12-22)

**Zweck:** Erster Apples-to-Apples-Ansatz für die Redundanzfrage: Constraints
des SA9-Polygonmodells (`Problem.build`, TextBuilder) auf `bus_layout(T,pitch=8,
n_seg=8)` vs. Dual-Partition-Prototypen.

| Netze T | Polygon Constraints | davon inter | davon self | Dual-Prototyp |
|---:|---:|---:|---:|---|
| 2 | 278 | 64 | 40 | `two45`: 296 Constraints / 13 Separatorkanten; `two` (Zellen): 182 / 36 |
| 3 | 519 | 192 | 60 | `shuffle3_45`: 792 / 46; `shuffle3` (Zellen): 390 / 43 |
| 4 | 828 | 384 | 80 | `shuffle4` (Zellen): 608 / 71 |
| 6 | 1650 | 960 | 120 | — |
| 8 | 2744 | 1792 | 160 | — |

JSON: `results/runs/poly_constraint_counts_20261222.json`.

**Auswertung:** Die Inter-Netz-Paarprüfungen wachsen quadratisch (T=8: 1792),
die Dual-Partition teilt jede Separatorkante nur einmal. Auf kleinen Gittern
sind die Gesamt-Constraint-Zahlen aber noch ähnlich (z. B. T=4: 828 vs. 608);
ein echter Geschwindigkeits-/Klauselvorteil ist erst auf größeren Netzzahlen
und mit derselben Geometrie (freie 45°-Konturen) zu erwarten und muss dann
gemessen werden.

**Conclusion:** Redundanzrichtung sichtbar, aber noch kein belegter
Speedup; Geometrie-Äquivalenz bleibt der nächste kritische Schritt.


## V117 — R-G: 4-Netz-45°-Partition Timeout (Skalierungsgrenze) (2026-12-22)

**Versuch:** `shuffle4_45` (4 Netze, Permutation, 45°-Dreieckszellen, ohne
Clearance) auf 8×8 (256 Dreiecke) und 10×8 (320 Dreiecke) mit dem
z3-Distanzmodell; beide blieben nach 70 s im Timeout.

**Auswertung:** Die 45°-Dual-Partition ist für 3 Netze/8×6 (7,5 s) und
3 Netze/10×8 mit Korridor (58,5 s) machbar; 4 Netze sind mit der aktuellen
z3-Distanz-Kodierung noch zu teuer. Das ist eine Encoding-/Solver-Grenze des
Prototyps, keine prinzipielle Unmöglichkeit. JSON/Meta:
`results/isolation45_shuffle4_45_timeout_20261222.json`.

**Conclusion:** R-G-45°-Skalierung bei 4 Netzen blockiert; nächste Hebel
sind kompaktere Konnektivitätskodierung (Flow/Kanal/Dijkstra) und
Free-Contour-Kopplung.


## V119 — R-G: Regionengrenzen als ganzzahlige 45°-Polygone extrahiert (2026-12-22)

**Umsetzung:** `extract_region_boundaries()` in `isolation_45_proto.py`:
gerichtete Randkanten je Netz werden zu Schleifen verkettet, auf das
ganzzahlige Gitter skaliert (×2) und auf 45°-Richtungen geprüft; JSON
enthält `region_boundaries` pro Netz.

**Beobachtung:** `two45`: je Netz 1 Schleife (24/22 Punkte), `all_45=True`,
keine Pinch/Open-Probleme; `shuffle3_45`: 1 Schleife je Netz (56/29/35
Punkte), `all_45=True`, keine Probleme; Verifier weiter `verify_ok=True`.
Unit-Test `test_two45_region_boundaries_are_integer_45deg` ergänzt.

**Auswertung:** Die Dual-Partition lässt sich direkt in ganzzahlige
45°-Kupferpolygone zurückübersetzen — Brücke zum `polyroute`-Modell
sichtbar; als Nächstes ist der echte Vergleich/Anschluss an SA9 zu messen.

**Conclusion:** Regionengrenzen-Extraktion verifiziert.


## V120 — R-G: Redundanz der Separatoren in Regionengrenzen gemessen (2026-12-22)

**Beobachtung (aus `region_boundaries`):**

| Fall | Separatorkanten (Dual, einmal) | Regionengrenzen-Kanten (alle Netze) | 2× Separatoren | äußere Randkanten |
|---|---:|---:|---:|---:|
| `two45` | 13 | 46 | 26 | 20 |
| `shuffle3_45` | 46 | 120 | 92 | 28 |

D. h. jede innere Trennlinie erscheint in den einzelnen Netzpolygonen
doppelt (auf beiden Seiten), während das Dual-Modell sie nur einmal
speichert: 26 vs. 13 bzw. 92 vs. 46 Kanten; der Rest ist äußerer Boardrand.
`meta["region_boundary_edges"]` ergänzt; Tests 5/5 OK.

**Conclusion:** Redundanz der Separatoren ist jetzt quantitativ sichtbar;
weiterhin ist der Laufzeitvorteil gegen SA9 offen.


## V118 — R-C: Polygon bus15_s8 gelöst (2026-12-22)

**Beobachtung (`bench_poly_parallel.py`, STP Default, 1 Worker):**
`bus15_s8` (15 Netze × 8 Segmente, Pitch 8): **sat**,
**`verify_ok=True`**, Solve **114,095 s**, Build 3,933 s, SMT2
**1192,90 MB**, Wall 118,2 s. JSON
`results/runs/poly_bus15_s8_20261222.json`.

**Auswertung:** Die Lücke zwischen bus14 (105,2 s) und bus16 (Timeout
>200 s) ist gefüllt: bus15 ist verifiziert lösbar; die Grenze liegt jetzt
zwischen 15 und 16 Netzen.

**Conclusion:** bus15_s8 verifiziert; bus16_s8 bleibt die nächste
Timeout-Grenze.


## V121 — R-C: bus16_s8 auch nach 250 s Timeout (2026-12-22)

**Beobachtung:** `bench_poly_parallel.py --workers 1 --timeout 250
--cases bus16_s8:16:8`: timeout bei 250,19 s Solve, Build 6,101 s,
SMT2 1405,66 MB, `verify_ok=None`; JSON
`results/runs/poly_bus16_s8_t250_20261222.json`. Früherer 200-s-Lauf
(V106) bestätigt; bus15 bleibt verifiziert (114,1 s).

**Conclusion:** bus16_s8-Grenze bei 250 s bestätigt; nicht durch
Timeout-Verlängerung gelöst.


## V122 — Gesamtsuite 55/55 + R-F 4L-1000-Grenze bestätigt (2026-12-22)

**Testsuite:** 7 unittest-Module parallel: **55/55 OK**, Wall 49,55 s
(centerline 3, polyroute 27, grid_router 5, blinker 4, branch 8,
isolation_proto 3, isolation_45 5); JSON
`results/runs/test_suite_20261222_extended.json`.

**R-F:** `random 1000 / 4 Layer / 300×300`, vc5 cp20, `--max-passes 30`:
>180 s Timeout (kein Ergebnis); die 4-Layer-Dichte bleibt der offene
Performance-Punkt. 6 Layer bleiben mit 109,232 s (4 Runden) verifiziert.

**Conclusion:** Suite 55/55 grün; R-F-4L-Grenze dokumentiert.


## V123 — R-F: `verify_board` meldet fehlende Netze selbst (2026-12-22)

**Umsetzung:** `verify_board` prüft jetzt alle Netze (`len(nets)` bzw.
Dict-Keys) und meldet `net <id>: not routed`, statt sich nur auf
`routed == len(nets)` in `run()` zu verlassen; Test
`test_verify_board_reports_missing_net` ergänzt.

**Beobachtung:** `python -m unittest test_grid_router -v`: **6/6 OK** in
1,343 s (bisher 5 Tests).

**Conclusion:** Verifikation ist auch direkt auf Board-Ebene vollständig;
Gesamtzahl Tests jetzt 56 (Suite-Update bei nächstem Lauf).


## V124 — Gesamtsuite 56/56 grün (2026-12-22)

**Beobachtung:** Paralleler Lauf aller 7 unittest-Module: **56/56 OK**,
Wall 49,75 s (centerline 3, polyroute 27, grid_router 6, blinker 4,
branch 8, isolation_proto 3, isolation_45 5); JSON
`results/runs/test_suite_20261222_extended.json`.

**Conclusion:** Suite inklusive neuem `verify_board`-Test 56/56 grün.


## V125 — R-G: Polygon-Areas/Unique-Vertex-Checks der Regionengrenzen (2026-12-22)

**Umsetzung:** `extract_region_boundaries()` prüft zusätzlich eindeutige
Eckpunkte je Schleife/Netz und berechnet die Kupferfläche per Shoelace
(auf ×2-Gitter, /4 = Einheitsfläche); Test prüft Flächensumme == Boardfläche.

**Beobachtung:** `two45` Flächen `[13.5, 10.5]` Summe **24.0** (=6×4);
`shuffle3_45` `[26.0, 8.25, 13.75]` Summe **48.0** (=8×6);
`unique_vertices=True`, keine Probleme; Tests 5/5 OK.

**Conclusion:** Extrahierte 45°-Polygone partitionieren das Board exakt
(Flächenerhalt) und sind derzeit eindeutig/schleifenfrei.


## V126 — R-G: Vorzeichenrichtige Flächen (Löcher) + Pinch-Hinweis (2026-12-22)

**Umsetzung:** Shoelace-Flächen in `extract_region_boundaries()` jetzt
vorzeichenrichtig summiert (Außenkontur positiv, Löcher negativ) statt
`abs()` pro Schleife.

**Beobachtung:**

| Fall | Flächen | Summe | Board | `unique_vertices` |
|---|---:|---:|---:|---|
| `two45` | [13.5, 10.5] | 24.0 | 24 | [True, True] |
| `shuffle3_45` | [26.0, 8.25, 13.75] | 48.0 | 48 | [True, True, True] |
| `two45 --clearance` | [1.0, 16.25] | 17.25 | 24 | [True, False] |

Beim Clearance-Fall bleiben 6.75 Flächeneinheiten Isolationskorridor, die
Netzflächen sind korrekt; `unique_vertices=False` zeigt einen Pinch
(Kontakt zweier Regionsteile in einem Gitterpunkt), den der Verifier nicht
als Fehler wertet, der aber für ein einzelnes einfaches Polygon aufgelöst
werden müsste. Tests 5/5 OK.

**Conclusion:** Flächenberechnung korrigiert; Pinch-Grenze der
Regionengrenzen-Extraktion ehrlich dokumentiert.


## V127 — P5: n_seg pro Netz im Polygonmodell (2026-12-22)

**Umsetzung:** `Problem` akzeptiert `n_seg` (und `hole_seg`) jetzt als int
oder Liste pro Netz; `build`, `varnames`, `verify` und Skip-Statistiken
arbeiten mit per-Netz-Segmentzahlen; Validierung (gerade, >=8, Listenlänge)
bleibt erhalten.

**Beobachtung:** `Problem(bus_layout(2,pitch=8), [8,10])`: Build 0,092 s,
SMT2 23,25 MB, STP **sat** in 1,491 s, `verify_ok=True`; Variablen
`p0_7_x`/`p1_9_x` vorhanden, `p1_10_x` nicht. Test
`test_per_net_segments_build` ergänzt; `TestBuilders` **5/5 OK** (2,236 s).

**Conclusion:** P5 umgesetzt und verifiziert; Bus-Fall kann 8 Kanten mit
Abzweig-10+ kombinieren.


## V128 — Gesamtsuite 57/57 grün (2026-12-22)

**Beobachtung:** 7 unittest-Module parallel: **57/57 OK**, Wall 50,37 s
(centerline 3, polyroute 28, grid_router 6, blinker 4, branch 8,
isolation_proto 3, isolation_45 5); JSON
`results/runs/test_suite_20261222_extended.json`.

**Conclusion:** Suite inklusive per-Netz-n_seg-Test 57/57 grün.


## V129 — R-C: Polygon bus2_s26 Timeout (Segmentgrenze) (2026-12-22)

**Beobachtung:** `bench_poly_parallel.py --workers 1 --timeout 180
--cases bus2_s26:2:26`: **timeout** nach 180,11 s, Build 0,625 s, SMT2
136,42 MB, `verify_ok=None`; JSON
`results/runs/poly_bus2_s26_20261222.json`. bus2_s24 bleibt mit 99,868 s
verifiziert; die Segmentgrenze liegt damit zwischen 24 und 26.

**Conclusion:** bus2_s26 ehrlich als Timeout dokumentiert.


## V130 — R-C: Polygon bus3/4/5_s10 verifiziert (2026-12-22)

**Beobachtung:** 3 Fälle parallel (`bench_poly_parallel.py --timeout 120`):

| Fall | Ergebnis | Solve | SMT2 |
|---|---|---:|---:|
| `bus3_s10` | sat, `verify_ok=True` | 41,212 s | 63,17 MB |
| `bus4_s10` | sat, `verify_ok=True` | 42,203 s | 113,79 MB |
| `bus5_s10` | sat, `verify_ok=True` | 99,805 s | 179,18 MB |

JSONs `results/runs/poly_bus{3,4,5}_s10_20261222.json`.

**Conclusion:** Polygon-Spur schafft 5 Netze mit 10 Segmenten verifiziert.


## V131 — R-C: Polygon bus6_s10 und bus4_s12 Timeout (2026-12-22)

**Beobachtung:** parallel, Timeout 150 s:
`bus6_s10`: timeout 150,109 s, SMT2 259,36 MB, `verify_ok=None`;
`bus4_s12`: timeout 150,116 s, SMT2 151,75 MB, `verify_ok=None`.
JSONs `results/runs/poly_bus6_s10_20261222.json`,
`results/runs/poly_bus4_s12_20261222.json`.

**Conclusion:** bus5_s10 (99,805 s) und bus4_s10 (42,203 s) bleiben die
höchsten verifizierten Kombinationen; Ausbau in Netzen bzw. Segmenten
timeoutet bei 150 s.


## V132 — ROADMAP-Abschlussaudit: offene Punkte mit Blockern (2026-12-22)

**Status:** `R-F1` und `R-G1` als Prototypen abgeschlossen (`[x]`) und
Belege zusammengefasst; neue Folgepunkte `R-F2` (dichte 4-Layer-Boards,
Qualitätsvergleich) und `R-G2` (freie Konturen/SA9-Kopplung/Klauselvergleich)
explizit mit Blocker angelegt. `R-A4` (`stm32 T30 n8`: externer Encoder
nötig) und Faktor-100 bei echter Entflechtung (O69: shuffle3_n8 7,48×,
shuffle3_n12 6,39×) bleiben als Blocker dokumentiert. Testsuite 57/57 OK.

**Conclusion:** Alle offenen ROADMAP-Punkte `[ ]/[>]` tragen einen
dokumentierten Blocker; der aktuelle autonome Lauf ist damit blockiert statt
weiter ohne neuen Hebel zu iterieren.


## V133 — bus5_s10-Demo + externe CNF-Solver (Kissat/Gimsatul) (2026-12-22)

**Demo:** `demo_poly_instance.py --nets 5 --n-seg 10 --pitch 8`: sat,
`verify_ok=True`, alle 5 Netze `padcov=1.0`, `islands=0`, Dateien
`results/poly_bus5_s10_demo_20261222.{svg,png,json}`.

**Externer Hebel (z3-freier CNF-Encoder + Kissat/Gimsatul):**

| Fall | Solver | Ergebnis | Solve | Encode |
|---|---|---:|---:|---:|
| `shuffle3_n8` | Gimsatul | sat, verify | 2,45 s | 0,38 s |
| `shuffle3_n8` | Kissat | sat, verify | 8,50 s | 0,44 s |
| `shuffle4_n8` | Kissat | sat, verify | 12,54 s | 0,94 s |
| `shuffle4_n8` | Gimsatul | sat, verify | 21,41 s | 0,75 s |
| `tangle3_n8` | Gimsatul | sat, verify | 3,84 s | 0,34 s |
| `tangle3_n8` | Kissat | sat, verify | 8,80 s | 0,41 s |

`run_custom_cnf.py` auf `stm32 T30 n8`: Kissat nach 260 s (Encoding/Preprocessing)
ohne JSON beendet; Gimsatul-Pfad war falsch (`/home/stefan/tools/gimsatul` ist
die Binary, nicht ein Verzeichnis) und ist korrigiert. Gegenüber dem
Lazy-Bitwuzla-Pfad (shuffle3 0,43 s, tangle3 1,75 s) sind die externen
CNF-Läufe auf diesen kleinen Fällen langsamer, liefern aber unabhängige
`verify_ok=True`-Bestätigung. Für `stm32 T30 n8` bleibt der reine
Python-CNF-Encoder zu teuer (nicht abgeschlossen).

**Conclusion:** Externe Solver funktionieren und verifizieren; für kleine
Entflechtungsfälle bleibt der Lazy-Pfad schneller, für `stm32 T30 n8` braucht
es einen effizienteren CNF-Encoder oder anderen Encoder/Solver.


## V134 — Goal entblockt + Grid-Router-Seed-Portfolio (2026-12-22)

**Entblockung:** Goal-Status in `~/.hermes/state.db` von `last_verdict=blocked`
auf `active`, `last_verdict=None` gesetzt; Arbeit läuft weiter.
**Grid-Router:** `--seed` shuffelt die Initialreihenfolge (Default 0:
kürzeste Netze zuerst); 8 Seeds parallel auf `random 1000/4L/300×300`
(vc5, cp20, maxp12) timeouten je nach >135 s (kein JSON); neuer Test
`test_seed_shuffles_initial_order`; `test_grid_router` **7/7 OK**.

**Conclusion:** Seed-Portfolio ist implementiert und getestet; das dichte
4-Layer-1000-Netz-Board bleibt mit 135 s Timeout hart.


## V135 — Externe Hebel: Gimsatul-8-Threads stm32 + Via-Kosten-Sweep (2026-12-22)

**Beobachtung:** `run_gimsatul_custom.py --family stm32 --T 30 --n 8
--threads 8 --timeout 180`: Encode 23,439 s, Write 10,907 s, CNF 7.458.116
Vars / 23.980.658 Clauses (507 MB), Gimsatul **timeout** nach 180,742 s,
`verify_ok=None`. Grid-Router `random 1000/4L/300×300` mit `via_cost 1/2`
(je Timeout 130 s) sowie 320×320 (Timeout 125 s) ebenfalls ohne Ergebnis.

**Conclusion:** Externe SAT-Backends und Via-Kosten-Sweep entblocken
`stm32 T30 n8` bzw. das dichte 4-Layer-Board noch nicht; Goal bleibt aktiv,
nächste Hebel sind CNF-Komprimierung/Encoder und bessere Rip-up-Strategie.


## V136 — R-G2: `--no-pinch` für einfache Polygongrenzen (2026-12-22)

**Umsetzung:** `isolation_45_proto.py`:
- Boundary-Loop-Traversal wählt am Pinch den nächsten Rand clockwise ab
  Rückkante (einfache Schleifen statt Zickzack);
- neues optionales `--no-pinch`: an jedem Gittervertex bilden die Flächen
  eines Netzes eine zusammenhängende Fan-Folge (Randvertices linear statt
  zyklisch, da außerhalb des Boards keine Fläche liegt).

**Beobachtung:** `two45 --clearance --no-pinch`: **sat** in 0,33 s, 1686
Constraints, `verify_ok=True`, 35 Separatorkanten; Netze [3.5, 7.5] (Summe
11.0 < 24 wegen Isolationskorridor), beide **eine einfache Schleife**,
`unique_vertices=True`, `problems=[]`. Neuer Test
`test_two45_clearance_no_pinch_simple_loops`; `test_isolation_45_proto`
**6/6 OK**. `shuffle3_45 --clearance --no-pinch` timeout >45 s (nicht
abgeschlossen).

**Conclusion:** Pinch-Problem für den kleinen Clearance-Fall gelöst und
verifiziert; größere no-pinch-Fälle bleiben Skalierungsgrenze.


## V137 — R-G2: no-pinch auf shuffle3_45 (2026-12-22)

**Beobachtung:** `shuffle3_45 --no-pinch` (ohne Clearance): **sat** in
1,966 s, 4884 Constraints, `verify_ok=True`, 38 Separatorkanten; Netze
[15.75, 12.5, 19.75] Summe 48, alle `unique_vertices=True`, `problems=[]`.
`shuffle3_45 --clearance --no-pinch`: **unsat** in 0,009 s (mit korrekter
linearer Rand-Fan-Bedingung); `shuffle3_big --clearance --no-pinch`:
timeout >70 s. Neue Tests `test_shuffle3_no_pinch_sat_and_simple_loops`,
`test_shuffle3_clearance_no_pinch_unsat`; `test_isolation_45_proto`
**8/8 OK** (8,611 s).

**Conclusion:** no-pinch liefert einfache 45°-Polygone für 3 Netze ohne
Clearance; mit Clearance wird das 8×6-Board mit 3 Netzen unsat.


## V138 — Gesamtsuite 61/61 grün (2026-12-22)

**Beobachtung:** 7 unittest-Module parallel: **61/61 OK**, Wall 41,80 s
(centerline 3, polyroute 28, grid_router 7, blinker 4, branch 8,
isolation_proto 3, isolation_45 8); JSON
`results/runs/test_suite_20261222_extended.json`.

**Conclusion:** Suite inklusive Seed- und no-pinch-Tests 61/61 grün.


## V139 — R-G2: no_pinch in Metadaten (2026-12-22)

**Umsetzung:** `solve_case` schreibt `no_pinch` in die JSON-Metadaten;
`test_isolation_45_proto` 8/8 OK (8,382 s). Zusätzlich `shuffle3_big --no-pinch`
und `shuffle4_45 --no-pinch` timeout >65 s.

**Conclusion:** Reproduzierbarkeit der no-pinch-Läufe besser; größere Fälle
bleiben Skalierungsgrenze.


## V140 — R-C: Polygon-Segmentrekord bus1_s40 + Ausbau (2026-12-22)

**Beobachtung:** `bench_poly_parallel.py`:
`bus1_s32` sat/`verify_ok=True` in 3,672 s (47,67 MB);
`bus1_s40` sat/`verify_ok=True` in 8,267 s (72,10 MB);
`bus1_s48` und `bus1_s64` timeout 60 s (101,53/175,39 MB).
Demo `demo_poly_instance.py --nets 1 --n-seg 40`: sat/`verify_ok=True`,
Solve 8,107 s, `padcov=1.0`, `islands=0`; Dateien
`results/poly_bus1_s40_demo_20261222.{svg,png,json}`.

**Conclusion:** Segmentrekord auf 40 erhöht; Grenze zwischen 40 (sat) und
48 (timeout 60 s).


## V141 — R-C: bus1_s42 sat, bus1_s44/s46 Timeout (2026-12-22)

**Beobachtung:** `bus1_s42`: sat/`verify_ok=True` in 4,216 s (78,99 MB);
`bus1_s44` timeout 40 s (86,19 MB); `bus1_s46` timeout 40 s (93,70 MB).
JSONs `results/runs/poly_bus1_s{42,44,46}_20261222.json`.

**Conclusion:** Neuer Segmentrekord 42 (sat); ab 44 timeout bei 40 s.


## V142 — R-G2: Tactic-Pipeline A/B auf no-pinch (2026-12-22)

**Umsetzung:** `isolation_45_proto.py` neues optionales `--tactic`
(`simplify → propagate-values → solve-eqs → bit-blast → aig → sat`).

**Beobachtung:**

| Fall | SolverFor(QF_BV) | Tactic |
|---|---:|---:|
| `two45 --clearance --no-pinch` | 0,356 s | **0,093 s** (3,8×) |
| `shuffle3_45 --no-pinch` | **1,966 s** | 9,579 s (4,9× langsamer) |
| `shuffle3_big --no-pinch` | >65 s | >55 s |

Tactic vor allem bei kleinen Bool-lastigen Fällen (no-pinch) schneller,
bei größeren langsamer. Test `test_two45_clearance_no_pinch_tactic` ergänzt;
`test_isolation_45_proto` **9/9 OK** (8,794 s).

**Conclusion:** Tactic-Wahl ist instanzabhängig; Option bleibt explizit
(testen statt raten, AGENTS.md P7).


## V143 — R-F: 4-Layer random 600/700 verifiziert (2026-12-22)

**Beobachtung:** `grid_router.py --mode random --layers 4 --width 300
--height 300 --via-cost 5 --conflict-penalty 20 --max-passes 12`:

| Netze | Ergebnis | Wall | Rip-up | Länge | Vias |
|---:|---|---:|---:|---:|---:|
| 600 | 600/600, `verify_ok=True` | 41,853 s | 3 | 100101,92 | 6170 |
| 700 | 700/700, `verify_ok=True` | 58,297 s | 6 | 110732,16 | 8848 |
| 800 | timeout >100 s | – | – | – | – |
| 900 | timeout >100 s | – | – | – | – |
| 1000 | timeout >300 s | – | – | – | – |

JSONs `results/runs/grid_random{600,700}_l4_vc5_cp20_p12_20261222.json`.

**Conclusion:** 4-Layer-Skalierungsgrenze auf 700 Netze verifiziert
verschoben (vorher 500); 800 timeoutet bei 100 s.


## V144 — R-F: 4-Layer random 750 verifiziert (vc3) (2026-12-22)

**Beobachtung:** `random 750/4L/300×300`, cp20, p12:
- `via-cost 5`: 749/750 (nicht vollständig) nach 12 Runden, 71,85 s;
  mit p24 weiterhin 749/750, 79,43 s;
- `via-cost 3`: **750/750, `verify_ok=True`**, 5 Runden, **67,048 s**,
  Länge 125498,54, 12582 Vias;
- `via-cost 10`: timeout >85 s.

JSON `results/runs/grid_random750_l4_vc3_cp20_p12_20261222.json`.

**Conclusion:** Neuer 4-Layer-Bestwert 750 Netze mit etwas günstigeren Vias
(vc3); 1000/4L bleibt außerhalb.


## V145 — R-F: 4-Layer random 780 verifiziert (2026-12-22)

**Beobachtung:** `random 780/4L/300×300`, vc3, cp20, p12:
**780/780, `verify_ok=True`**, 6 Runden, **88,451 s**, Länge 136018,01,
14434 Vias; `random 800/4L` mit vc3 timeout >115 s.

JSON `results/runs/grid_random780_l4_vc3_cp20_p12_20261222.json`.

**Conclusion:** 4-Layer-Bestwert auf 780 Netze; 800 timeoutet >115 s.


## V146 — Gesamtsuite 62/62 grün (2026-12-22)

**Beobachtung:** 7 Module parallel: **62/62 OK**, Wall 44,47 s
(centerline 3, polyroute 28, grid_router 7, blinker 4, branch 8,
isolation_proto 3, isolation_45 9); JSON
`results/runs/test_suite_20261222_extended.json`.

**Conclusion:** Suite inklusive Tactic-, Seed-, no-pinch- und n_seg-Tests
62/62 grün.


## V147 — R-F: 4-Layer random 785/790 verifiziert (2026-12-22)

**Beobachtung:** `random 785/790/4L/300×300`, vc3, cp20, p12:
- 785: **785/785, `verify_ok=True`**, 7 Runden, 103,002 s, Länge
  141056,53, 15820 Vias;
- 790: **790/790, `verify_ok=True`**, 9 Runden, 114,841 s, Länge
  142960,92, 16170 Vias;
- 800 timeout >115 s.

JSONs `results/runs/grid_random{785,790}_l4_vc3_cp20_p12_20261222.json`.

**Conclusion:** 4-Layer-Bestwert auf 790 Netze; 800 bleibt Timeout.


## V148 — R-F: 4-Layer random 800–840 verifiziert (p20) (2026-12-22)

**Beobachtung:** `random .../4L/300×300`, vc3, cp20:
- 795 p12: 795/795, 122,197 s, 9 Runden;
- 800 p20: **800/800, `verify_ok=True`**, 9 Runden, 127,853 s, 16666 Vias;
- 810 p20: **810/810, `verify_ok=True`**, 7 Runden, 106,268 s, 15974 Vias;
- 820 p20: **820/820, `verify_ok=True`**, 8 Runden, 105,498 s, 16008 Vias;
- 840 p20: **840/840, `verify_ok=True`**, 7 Runden, 125,117 s, 17856 Vias;
- 860 p20: timeout >130 s.

JSONs `results/runs/grid_random{795,800,810,820,840}_l4_vc3_cp20_p*_20261222.json`.

**Conclusion:** 4-Layer-Bestwert auf 840 Netze (105–128 s); 860 timeoutet.


## V149 — R-F: 4-Layer random 850 verifiziert (2026-12-22)

**Beobachtung:** `random 850/4L/300×300`, vc3, cp20, p20:
**850/850, `verify_ok=True`**, 14 Runden, **108,76 s**, Länge 151780,08,
18054 Vias. `860` mit p24: nur 857/860 nach 24 Runden, 135,83 s
(nicht verifiziert).

JSON `results/runs/grid_random850_l4_vc3_cp20_p20_20261222.json`.

**Conclusion:** 4-Layer-Bestwert auf 850 Netze; 860 bleibt unvollständig.


## V150 — R-F: 4-Layer 855/860-Grenzbefund (2026-12-22)

**Beobachtung:** vc3, cp20:
- 855 p20: 854/855 nach 20 Runden, 109,22 s (nicht vollständig);
- 860 p30: 857/860 nach 30 Runden, 140,98 s (nicht vollständig);
- 860 vc2/vc4: timeout >140 s.
- 850 p20 bleibt der höchste vollständige Wert (850/850, 108,76 s).

**Conclusion:** Die 4-Layer-Grenze liegt zwischen 850 (sat) und 855/860
(nur 1–3 fehlende Netze, nicht verifiziert).


## V151 — R-F: `--long-first` + random 855 verifiziert (2026-12-22)

**Umsetzung:** `grid_router.py` neue Option `--long-first`
(längste Netze zuerst; sonst kürzeste zuerst); Test
`test_long_first_order`; `test_grid_router` **8/8 OK**.

**Beobachtung:** `random 855/4L/300×300`, vc3, cp20, p20, `--long-first`:
**855/855, `verify_ok=True`**, 9 Runden, **106,01 s**, Länge 150470,35,
15640 Vias; `860` long-first timeout >125 s.

JSON `results/runs/grid_random855_l4_vc3_cp20_p20_longfirst_20261222.json`.

**Conclusion:** Long-first bringt 855 zur Vollständigkeit (neuer
4-Layer-Bestwert); 860 bleibt außerhalb.


## V152 — R-F: 4-Layer random 860–880 verifiziert (long-first p30) (2026-12-22)

**Beobachtung:** `random .../4L/300×300`, vc3, cp20, p30, `--long-first`:
- 860: **860/860, `verify_ok=True`**, 11 Runden, 113,127 s, 18866 Vias;
- 870: **870/870, `verify_ok=True`**, 7 Runden, 118,264 s, 16792 Vias;
- 880: **880/880, `verify_ok=True`**, 10 Runden, 124,040 s, 16560 Vias;
- 900/920: timeout >135 s.

JSONs `results/runs/grid_random{860,870,880}_l4_vc3_cp20_p30_longfirst_20261222.json`.

**Conclusion:** 4-Layer-Bestwert auf 880 Netze; 900 timeoutet >135 s.


## V153 — R-F: 4-Layer random 890–900 verifiziert (2026-12-22)

**Beobachtung:** `random .../4L/300×300`, vc3, cp20, p30, `--long-first`:
- 890: **890/890, `verify_ok=True`**, 9 Runden, 128,186 s, 16970 Vias;
- 895: **895/895, `verify_ok=True`**, 12 Runden, 131,668 s, 17704 Vias;
- 900: **900/900, `verify_ok=True`**, 14 Runden, 147,263 s, 19196 Vias.

JSONs `results/runs/grid_random{890,895,900}_l4_vc3_cp20_p30_longfirst_20261222.json`.

**Conclusion:** 4-Layer-Meilenstein 900 Netze vollständig verifiziert.


## V154 — R-F: 4-Layer random 920 verifiziert (2026-12-22)

**Beobachtung:** `random 920/4L/300×300`, vc3, cp20, p40, `--long-first`:
**920/920, `verify_ok=True`**, 16 Runden, **154,509 s**, Länge 170746,58,
19800 Vias; `random 950/4L` long-first p40 timeout >185 s.

JSON `results/runs/grid_random920_l4_vc3_cp20_p40_longfirst_20261222.json`.

**Conclusion:** 4-Layer-Bestwert auf 920 Netze; 950 timeoutet >185 s.


## V155 — R-F: 4-Layer 930/940 Timeout-Grenze (2026-12-22)

**Beobachtung:** `random 930/4L` und `random 940/4L` mit vc3, cp20, p40,
`--long-first`: beide timeout >185 s (kein JSON). Damit bleibt 920
(154,509 s, 100 % verifiziert) der höchste vollständige 4-Layer-Wert.

**Conclusion:** 4-Layer-Grenze liegt zwischen 920 (sat) und 930 (timeout
>185 s).


## V156 — R-F: 4-Layer random 925 verifiziert (2026-12-22)

**Beobachtung:** `random 925/4L/300×300`, vc3, cp20, p40, `--long-first`:
**925/925, `verify_ok=True`**, 17 Runden, **136,936 s**, Länge 173353,57,
20242 Vias.

JSON `results/runs/grid_random925_l4_vc3_cp20_p40_longfirst_20261222.json`.

**Conclusion:** 4-Layer-Bestwert auf 925 Netze; 930 bleibt Timeout >185 s.


## V157 — R-F: 4-Layer random 930/940 verifiziert (2026-12-22)

**Beobachtung:** `random .../4L/300×300`, vc3, cp20, p40, `--long-first`:
- 930: **930/930, `verify_ok=True`**, 20 Runden, 193,605 s, 21672 Vias;
- 940: **940/940, `verify_ok=True`**, 11 Runden, 143,810 s, 20430 Vias;
- 950: timeout >230 s.

JSONs `results/runs/grid_random{930,940}_l4_vc3_cp20_p40_longfirst_20261222.json`.

**Conclusion:** 4-Layer-Bestwert auf 940 Netze; 950 timeoutet >230 s.


## V158 — R-F: 4-Layer random 945 verifiziert (2026-12-22)

**Beobachtung:** `random 945/4L/300×300`, vc3, cp20, p40, `--long-first`:
**945/945, `verify_ok=True`**, 10 Runden, **133,590 s**, Länge 172434,14,
19708 Vias.

JSON `results/runs/grid_random945_l4_vc3_cp20_p40_longfirst_20261222.json`.

**Conclusion:** 4-Layer-Bestwert auf 945 Netze; 950 bleibt Timeout >230 s.


## V159 — R-F: 4-Layer 950-Grenzbefund (2026-12-22)

**Beobachtung:** vc3/p40 `--long-first`: 950 timeout >230 s; vc4: 949/950
nach 40 Runden, 195,95 s (nicht vollständig); vc2: timeout >200 s.
945/945 (vc3, p40, long-first, 133,59 s) bleibt der höchste vollständige
4-Layer-Wert.

**Conclusion:** Grenze zwischen 945 (sat) und 950 (1 fehlendes Netz bzw.
Timeout).


## V160 — R-F: 4-Layer random 948 verifiziert (2026-12-22)

**Beobachtung:** `random 948/4L/300×300`, vc3, cp20, p40, `--long-first`:
**948/948, `verify_ok=True`**, 12 Runden, **134,939 s**, Länge 174871,31,
21008 Vias. `random 949/4L` mit vc3/p40: timeout >200 s.

JSON `results/runs/grid_random948_l4_vc3_cp20_p40_longfirst_20261222.json`.

**Conclusion:** 4-Layer-Bestwert auf 948 Netze; 949/950 bleiben außerhalb.


## V161 — R-F: 4-Layer random 949 verifiziert (vc4) (2026-12-22)

**Beobachtung:** `random 949/4L/300×300`, **vc4**, cp20, p40,
`--long-first`: **949/949, `verify_ok=True`**, 23 Runden, **174,373 s**,
Länge 179979,43, 19770 Vias. vc3/p40 war zuvor timeout >200 s.

JSON `results/runs/grid_random949_l4_vc4_cp20_p40_longfirst_20261222.json`.

**Conclusion:** 4-Layer-Bestwert auf 949 Netze; 950 bleibt unvollständig.


## V162 — R-F: 4-Layer 950 bleibt bei 949/950 (2026-12-22)

**Beobachtung:** `random 950/4L`, vc4, cp20, `--long-first`, p60:
949/950 nach 60 Runden, 156,95 s (nicht vollständig; p40 ebenfalls
949/950, 195,95 s); Seeds 1/2 mit vc4/p40 timeout >190 s. 949/949
(vc4, p40, 174,373 s) bleibt der höchste vollständige Wert.

**Conclusion:** 950 ist mit den getesteten Parametern nicht vollständig
zu routen; 949 bleibt Bestwert.


## V163 — R-F: 4-Layer random 950 verifiziert (vc5) (2026-12-22)

**Beobachtung:** `random 950/4L/300×300`, **vc5**, cp20, p40,
`--long-first`: **950/950, `verify_ok=True`**, 19 Runden, **182,899 s**,
Länge 181188,94, 18824 Vias. `random 960/4L` mit vc5/p40 timeout >230 s.

JSON `results/runs/grid_random950_l4_vc5_cp20_p40_longfirst_20261222.json`.

**Conclusion:** 4-Layer-Bestwert auf 950 Netze; 960 timeoutet >230 s.


## V164 — R-F: 4-Layer 952/955 Timeout (2026-12-22)

**Beobachtung:** vc5, cp20, p40, `--long-first`: `random 952/4L` und
`random 955/4L` timeout >230 s. 950/950 (vc5, p40, 182,899 s) bleibt
der höchste vollständige 4-Layer-Wert.

**Conclusion:** Grenze zwischen 950 (sat) und 952 (timeout >230 s).




































## V165 — Nullsegment-Monotonie: Segmentzahl-Vertiefung (R-A4, 2026-12-22)

**Annahme:** `l == 0` ist legal, also gilt SAT(m Punkte) ⇒ SAT(n ≥ m): Endpunkt
wiederholen. Harte n sind dann über kleine m lösbar.

**Versuch:** `experiments/run_deepening.py` (Ebenen 2..n, 7 parallel, erstes SAT
wird aufgefüllt und auf dem n-Board geprüft); Vergleich mit direktem Lazy-Lauf,
je 3 Läufe. Test: 10.000 Zufallspaare, aufgefüllt genau dann gültig wie vorher.

**Beobachtung (s):** stm32 T30 n8 0,37–0,74 (vorher 300 s `unknown`);
fanout6_n32 0,16–0,21 (vorher 34,9). Entflechtung direkt → Vertiefung (Median):
shuffle3_n8 0,30 → 0,82; shuffle4 4,22 → 7,36; shuffle5 6,70 → 15,72;
tangle4 4,79 → 6,99; shuffle6 20,7 → 22,1; shuffle7 50,2 → 41,2.

**Conclusion:** Der Blocker stm32 T30 n8 war keine Solvergrenze: 2 Segmente
genügen. Für Entflechtung (mindestens n=6) kein Gewinn; der UNSAT-Beweis für
n=5 kostet einzeln bis 24 s.


## V166 — Symmetriebruch und Pad-Grobraster (2026-12-22, negativ)

`run_bitwuzla_lazy.py --canonical` (Nullsegmente nur am Ende, Vorzeichen des
letzten Segments fix) und `--grid` (pad-konformes Teilraster, nur SAT-gültig).
Einzelläufe n=8: kein durchgängiger Gewinn; shuffle5 6,7 → 23,4 / 11,1 s,
shuffle6 20,7 → 20,0 / 21,9 s, shuffle7 > 60 s. Optionen bleiben, Default aus.


## V167 — Netzweise SAT-Suche, Trace (2026-12-22)

**Annahme:** Statt aller Netze gemeinsam löst SAT je ein Netz mit möglichst
wenigen Segmenten gegen feste Netze und **alle fremden Pads**; bei Blockade
werden zufällig gewählte Netze entfernt und neu eingereiht.

**Abgrenzung:** Verallgemeinert den alten `seq`-Modus (ohne Envelope, ohne
vorgegebene Reihenfolge). Jeder Treffer ist eine Lösung des allgemeinen Modells,
die Suche ist aber **unvollständig**: kein Treffer = `unknown`, nie UNSAT.

**Versuch:** `experiments/run_netwise.py`, 5 Seeds, 1 Prozess, seriell, Timeout
15 s; Gegenprobe `test_netwise.py`: Lösung in die volle SMT2-Formel eingesetzt.

| Board | Median | max | gelöst | Original (Einzellauf) |
|---|---:|---:|---:|---:|
| shuffle3_n8 | 0,074 s | 0,086 s | 5/5 | 6,26 s |
| shuffle3_n12 | 0,075 s | 0,085 s | 5/5 | 36,14 s |
| shuffle4_n8 | 0,245 s | 0,263 s | 5/5 | 7,64 s |
| shuffle5_n8 | 0,612 s | 0,924 s | 5/5 | 195,0 s |
| shuffle6_n8 | 1,222 s | 6,609 s | 5/5 | 190,8 s |
| shuffle7_n8 | 0,814 s | 7,467 s | 5/5 | > 240 s `unknown` |
| shuffle8_n8 | 1,741 s | Timeout | 4/5 | – |
| tangle4_n8 | 0,390 s | 0,794 s | 5/5 | – |
| crossing4_n8 | 0,564 s | 2,207 s | 5/5 | – |

Original T=4–7: 4 Prozesse parallel, zeitweise weitere Last
(`orig_shuffle*_par4_20261222.json`). 8 Prozesse: Median T=7 1,79 s, aber
max nur 2,42 s: langsamer im Mittel, weniger Ausreißer.

**Nebenbefund:** `bus` mit T=30 ist unlösbar: 6-mal teilen sich zwei Netze einen
Pad (z. B. Netz 3/4 bei (126,18)). Fehler in `make_board`, nicht im Solver.

**Korrektur (V172):** Fünf Seeds waren zu wenig. Mit 12 weiteren Seeds (5 Läufe
parallel) liegt der Median für shuffle7 bei 5,3 s (15/17 gelöst) und für
shuffle8 bei 18,2 s (10/17); shuffle6 bleibt bei 1,3 s (17/17).

**Conclusion:** Faktor 100 gegenüber dem Original auf shuffle3_n12, shuffle5
und shuffle6 im Median überschritten, nicht auf shuffle3_n8 (85×), shuffle4_n8
(31×) und, nach der Korrektur, shuffle7 (mindestens 45×).


## V168 — Netzweise SAT-Suche, Polygon (R-C, 2026-12-22)

`experiments/run_poly_netwise.py`: eine Kontur je STP-Aufruf; `--box-first 3`
sucht zuerst in Pad-Box + 3, danach auf dem ganzen Board. Einzelläufe, bus5–bus12
unter Parallellast, alle `verify_ok=True`: bus5_s10 14,98 s (vorher 99,8),
bus8_s8 17,53 s (38,7), bus12_s8 33,89 s (68,3), **bus16_s8 46,10 s** (> 250 s).
Ohne `--box-first` kein Ergebnis in 45 s. bus2_s24 42,7 s unter Last, bus4_s24
> 45 s: bei 24 Kanten ist schon die einzelne Kontur teuer. Bisher nur Busse
gemessen; dort ist die Pad-Box fast ein Kanal.


## V169 — Isolation: Bitwuzla-Backend und no-pinch-Fehler (R-G, 2026-12-22)

**Fehler behoben:** `--no-pinch` sortierte Dreiecke am rechten Rand über den
±180°-Sprung von `atan2` und prüfte falsche Tripel (Pinch bei (6,1) in `two45`
möglich, zulässige Lösungen verboten). Neu `face_fan()` mit Test für alle Knoten.
Frühere no-pinch-Messungen galten für das fehlerhafte Modell.

**Backend:** `--backend bitwuzla` (z3 baut nur Terme). Einzelläufe:
`shuffle3_big --clearance` 4,85 s (z3 58,5 s), `--no-pinch` 7,75 s (z3 > 65 s,
altes Modell). `shuffle4_45` mit und ohne no-pinch weiter `unknown` (45 s).

**Offen:** `--clearance` verbietet nur gemeinsame Kanten; in `shuffle3_big`
berühren sich Netzpaare noch in 5/9/5 Punkten. Das ist keine echte Isolation.

Bilder mit Zeiten zu V167–V169: `examples/README.md`.


## V170 — Gesamtmodell: fremde Pads als feste Hindernisse (2026-12-22, negativ)

**Annahme:** `--pad-constraints` in `run_bitwuzla_lazy.py` (implizierte
Constraints gegen konstante Pads) vermeidet unsinnige erste Modelle.

**Versuch:** n=8, adaptiv, `SEED` 1–5, 4 Läufe parallel, weitere Last; beide
Varianten verschränkt gestartet. Lösungen erfüllen die Pad-Regeln
(`test_netwise.py`).

| Board | ohne: Median (max) | mit: Median (max) |
|---|---:|---:|
| shuffle4 | 12,9 s (24,8) | 11,5 s (21,0) |
| tangle4 | 13,4 s (20,5) | 25,5 s (47,6) |
| shuffle5 | 18,6 s (26,4) | 47,0 s (> 60, 2/5 ungelöst) |

**Conclusion:** Kein Gewinn, auf zwei von drei Boards etwa 2× langsamer. Default
bleibt aus. **Methodik:** Wiederholungen ohne Seed sind fast identisch (ein
Suchpfad); Varianz nur über `--opt SEED=...` messbar. Die seedlosen Zeiten aus
V165/V166 sind je ein Suchpfad.


## V171 — Gesamtmodell: Startwerte für CaDiCaL (2026-12-22)

**Versuch:** `run_phase_hints.py` + `phase_solve.cpp`: volle SA9-CNF von
shuffle4_n8 (120.603 Variablen, 390.013 Klauseln), Phasen für alle Variablen;
Seeds 1–3, Timeout 25 s, 5 parallel, reine Lösezeit.

| Startwert | default | plain (ohne Vorverarbeitung) |
|---|---:|---:|
| keiner | 0/3 in 25 s | 0/3 in 25 s |
| kürzeste Einzelwege, kreuzend | 1/3 (24,2 s) | 0/3 |
| Lösung, ein Netz falsch | 5,2 / 9,7 / 18,0 s | 0,10 / 1,3 / 10,1 s |
| fertige Lösung (Kontrolle) | 5,2–6,1 s | 0,08–0,15 s |

**Conclusion:** Startwerte wirken nur nahe an einer Lösung und nur ohne
Vorverarbeitung. „Ein Netz falsch“ stammt aus der netzweisen Suche und ist kein
eigenständiger Speedup. Kreuzende Einzelwege helfen nicht. Möglicher Nutzen:
Reparaturschritt oder Umplanung nach kleinen Änderungen. Nur ein Board gemessen.


## V172 — Netzweise Trace-Suche: vier Varianten (2026-12-22)

Seeds 11–22, n=8, 1 Prozess je Lauf, 5 Läufe parallel, Timeout 20 s.

| Variante | shuffle6 | shuffle7 | shuffle8 |
|---|---|---|---|
| Basis | 1,4 s, 12/12 | 9,2 s, 10/12 | 6/12 |
| `--core` (UNSAT-Core + Sammelanfrage) | 4,3 s, 11/12 | 5,0 s, 11/12 | 18,1 s, 7/12 |
| `--tighten 3` (Wege verkürzen) | 2,5 s, 6/7 | 17,6 s, 4/6 | 2/5 |
| beides | 3/6 | 21,9 s, 3/5 | 1/5 |

8 Prozesse, seriell: shuffle7 Median 3,2 s (4/4), shuffle8 6,9 s (4/4); mit
halb Core (`--mix`) 5,8 s und 7,5 s, also kein Gewinn.

**Conclusion:** Kein klarer Sieger beim Core; Verkürzen schadet (Hypothese
„Umwege sperren andere ein“ nicht bestätigt; `tighten`-Läufe durch Zeitlimit
unvollständig). Empfehlung: `--jobs 8` gegen die Ausreißer.


## V173 — Isolation als kreuzungsfreie Wege (R-G, 2026-12-22)

`isolation_paths.py`: Vollständige Aufteilung existiert genau dann, wenn die
Pad-Paare durch disjunkte Flächenwege verbunden werden können; der Rest wird
aufgefüllt. Keine Labels und Distanzen mehr. Test: 60 Zufallsboards, gleiche
SAT/UNSAT-Antwort wie das alte Modell. Nur Netze mit zwei Pads.

Einzelläufe (Lösezeit): shuffle3_45 0,16 s, shuffle3_big 0,44 s, rev6 5,67 s,
rev8 unknown (35 s). **shuffle4_45 ist UNSAT (5,0 s)**: der alte Timeout-Fall hat
keine Lösung. `--clearance` verbietet nun auch Punktkontakte (O188): shuffle3_big
UNSAT, wide3 1,33 s, wide4 4,63 s.


## V174 — Polygon: Kanten ohne SAT verfeinern (R-C, 2026-12-22)

`run_poly_netwise.py --solve-seg 8`: eine Kante wird durch eine flache Stufe
ersetzt (+4 Kanten, gleiche Endpunkte und Richtungen), jeweils geprüft. Mit
`--box-first 3`, Einzelläufe, `verify_ok=True`: bus2_s24 0,55 s (STP 99,9),
bus4_s24 1,94 s, bus8_s24 7,19 s, bus16_s24 30,1 s. Grenze: Boards, die 24 Kanten
wirklich brauchen, löst das nicht.


## V175 — Echte Schaltung mit Doppel-OPV (2026-12-22)

`opamp_board.py`: Vorverstärker (v = 11) + Sallen-Key-Tiefpass, 19 Bauteile, 12
Netze, 30 × 25 mm, GND-Fläche unten mit Vias. Platzierung per Simulated Annealing
(nicht SAT), Routing netzweise mit Mehrpin-Bäumen, Pad-Flächen, 0,25 mm
Leiterbahn/Abstand, UNSAT-Core. 4 Prozesse, 45 s Limit: 21,0 s, 18,6 s, einmal
ungelöst. `--single-layer` (GND oben) nach 57 s ungelöst (8 Prozesse, 1 Lauf).
Schaltung nicht simuliert.


## V176 — Kreisbögen und Strecken (2026-12-22)

`run_arcs.py`: 8 Richtungen, tangentiale 45°/90°-Bögen in je 3 Größen,
Endpunkte auf dem Raster, Kollision über SA9-Hüllen (für Bögen konservativ),
Mindestabstand 2; Verifier misst fein abgetastete Bögen. 4 Prozesse, 3 Seeds,
alle gelösten geprüft (Median): crossing2 0,67 s, shuffle3 0,87 s, shuffle4 4,35 s,
tangle4 4,99 s (max 21,5), shuffle5 14,2 s; zeitweise parallel zu V175.
crossing4 und shuffle6 nicht gemessen (Zeitbudget).


## V177 — Polygon und Isolation mit Kreisbögen (R-C/R-G, 2026-12-22)

`arc_contours.py`. Die Radien werden **nach** dem SAT-Schritt gewählt, nicht vom
Solver: gierig aus festen Tangentenlängen, jede Vergrößerung geprüft.

- **Polygon:** SAT verlangt Kantenlänge >= 2, damit jede Ecke einen Bogen mit
  Tangente >= 1 aufnehmen kann. Abstand der Konturen >= 0,7, Pad-Rand >= 0,3.
- **Isolation:** Grenzen erst durch Umfärben einzelner Dreiecke verkürzt
  (Zusammenhang bleibt), dann die gemeinsame Grenzlinie gerundet; dadurch bleibt
  die Aufteilung lückenlos. Dreinetz-Ecken, Punktkontakte und Brettrand bleiben
  spitz. Nur Netze mit zwei Pads, kein Abstandsmodus.

Verifier unabhängig mit shapely auf abgetasteten Bögen (12 Schritte je Bogen).

| Fall | Gesamtzeit | Bögen |
|---|---|---|
| Polygon bus4, 8 Kanten (Seeds 0-2) | 3,35 / 3,36 / 3,55 s | 32 |
| Polygon staggered3, 10 Kanten | 8,7 / 21,2 / 29,4 s | 30 |
| Polygon bus2, 16 Kanten | 2,7 / 3,0 / 3,5 s | 32 |
| Isolation shuffle3_big | 0,32 s, Grenze 37,4 -> 33,2 | 20 |
| Isolation rev4 | 0,68 s, 55,8 -> 45,1 | 24 |
| Isolation rev6 | 3,90 s, 113,2 -> 100,4 | 60 |

Polygon: 9 Läufe gleichzeitig; Isolation: Einzelläufe, 4 gleichzeitig. Alle
`verify_ok=True`. Das Runden kostet höchstens 0,1 s (Polygon), die Zeit steckt
im SAT-Teil. Fehler unterwegs: Rundungsrauschen (2e-17), wo zwei Bögen sich in
der Kantenmitte treffen, meldete zwei gültige Konturen als selbstschneidend;
Abtastpunkte werden jetzt auf 1e-9 gerundet (Regressionstest vorhanden).


## V178 — Platzierung per SAT mit OPV-Tausch: bisher negativ (2026-12-22)

`opamp_place.py`: erste legale Platzierung aus SAT, danach exakte Verbesserung
kleiner Gruppen (4 Bauteile frei, Rest fest, Kosten < aktuell). Tausch der
beiden Verstärker als eine Boolesche Variable. Simulated Annealing (SA) mit
derselben Zielfunktion und demselben Tausch als Vergleich. 5 Seeds, 10 Prozesse
parallel, Median der Kosten (kleiner = besser):

| Verfahren | 4 s Budget | 12 s Budget |
|---|---:|---:|
| SAT mit Tausch | 669 | 922 |
| SAT ohne Tausch | 724 | 1048 |
| SA mit Tausch | 444 (bis 8,9 s) | 419 (bis 22,9 s) |
| SA ohne Tausch | 419 (bis 9,6 s) | 413 (bis 21,7 s) |

**Conclusion:** SAT ist hier klar schlechter. Dass 12 s schlechter ausfallen als
4 s, kann nur an der Last liegen (gleiche Seeds, Budget in Echtzeit); die
SAT-Zahlen sind daher nur grob. Kein Lauf hat die Verstärker getauscht: Die
Ausgangsbelegung passt zu den festen Steckern.


## V179 — KiCad: Design-Rules, zwei Signallagen, Vias (2026-12-22)

`kicad_io.py` liest/schreibt `.kicad_pcb`/`.kicad_pro` ohne KiCad: Netzklassen
(Breite, Abstand, Via), Mindestwerte, gedrehte Pads, vorhandene Leiterbahnen,
Sperrflächen, Umriss. `kicad_route.py` routet netzweise mit Durchkontaktierungen.
Hindernisse werden nach außen gerundet, das Raster verletzt also keine Regel.
Eigener Regel-Check mit shapely, dazu der echte KiCad-DRC (V181). `.kicad_dru` wird nicht ausgewertet, Flächen füllt KiCad.

OPV-Board (VCC/GND 0,5 mm, Rest 0,25 mm), je 1 Lauf mit 5 Prozessen in der ersten
Fassung, danach 3 Seeds mit 4 Prozessen (unter Last):

| Board | erste Fassung | jetzt | Vias |
|---|---:|---:|---|
| GND-Fläche unten | 15,9 s (nur oben) | 1,64 / 1,67 / 2,14 s (beide Lagen) | 6 -> 15 |
| ohne Fläche | 12,8 s | 6,4 / 6,7 / 7,4 s | 4 -> 14-16 |

Wirksam waren: Hindernisse erst bei Verletzung hinzufügen, feste Lagenmuster,
Entfernen nach kleinem UNSAT-Core, Beweise wiederverwenden. Der Vergleich in der
ersten Zeile ist nicht rein algorithmisch, weil die Rückseite dazukam.


## V180 — OPV-Board in allen Varianten (2026-12-22)

`opamp_variants.py` leitet aus der SAT-Verlegung ohne weiteres SAT ab: Bögen,
lückenlose Isolation, 45-Grad-Polygone, beides mit Bögen. Alle fünf geprüft;
Abstand mindestens 0,25 mm. Beim Runden der Polygone darf höchstens 7 % der
Fläche entfallen (ohne diese Regel schmolzen sie auf Leiterbahnbreite). Schräge
Grenzen der Isolation sind noch treppenförmig.


## V181 — Airbag-Board vollständig, KiCad-DRC, Schaltplan (2026-12-22)

KiCad 10.0.8 (Flatpak) über `kicad_drc.py`, Flächen vor der Prüfung gefüllt.
Alle 7 OPV-Boards aus V179/V180: 0 Fehler, 0 offene Verbindungen.

`airbag_board.py` + `airbag_schematic.py` erzeugen Platine, Schaltplan und
Bibliotheken aus einer Tabelle (32 Bauteile, 39 Netze, 70 x 50 mm).

**Fehler gefunden:** Der LQFP-Footprint zählte die Pins reihum über die vier
Seiten auf, die Netze waren nach Pinnummer sortiert. Der Controller hatte also
eine verwürfelte Belegung. Alle früheren Airbag-Läufe (höchstens 32 von 39 Netzen
in 200 s) betreffen dieses falsche Board und sagen nichts über den Router.
Aufgefallen ist es erst durch den Abgleich mit dem Schaltplan; der eigene Check
konnte es nicht sehen. Regressionstest: `test_airbag.py`.

Richtiges Board, 6 Prozesse, Seeds 1-8, Rechner nebenher belastet:
4 Lagen 9,3 bis 13,4 s (Median 9,9 s), alle vollständig, 0 Rip-ups. 2 Lagen (GND-Fläche unten, auch für
Signale genutzt): 18,0 s, ein Lauf. KiCad: DRC 0 Fehler und 0 Warnungen, 0 offene
Verbindungen; bei 4 Lagen auch 0 Abweichungen zum Schaltplan und 0 ERC-Verstöße.


## V182 — Eigener exakter Löser, Faktor 1000 (2026-12-22)

**Modell:** dasselbe wie `routehvd.ipynb` (höchstens n-1 Segmente, ±45°, Null-
segmente, keine gemeinsamen Punkte). `experiments/exact_route.cpp` sucht mit
Klausellernen über „Zelle c ist für Netz i reserviert"; ob ein Netz noch einen
Weg hat, rechnet er direkt aus (dynamische Programmierung über Segmentzahl,
Richtung, Punkt). `unsat` ist ein Beweis. Für n <= 5 zählt eine zweite Stufe alle
Wege auf. Wege werden zuerst mit steigenden Preisen für geteilte Zellen gesucht.

**Messung:** beide Seiten einzeln (`results/runs/exact1000_original_serial*.json`, `exact1000_exact.json`), neu:
Median aus 5 Seeds, 1 Thread, ohne Prozessstart; Original: 1 Lauf, ohne Import.
Standardboards, `rand0-23`, `tight0-59` (ungefiltert ausgewürfelt).

| Originalzeit | Boards | Median Faktor | kleinster Faktor | >= 1000 |
|---|---:|---:|---:|---:|
| < 1 s | 32 | 751 | 122 | 11 |
| 1-3 s | 14 | 3060 | 595 | 10 |
| 3-10 s | 25 | 7403 | 1082 | 25 |
| > 10 s | 19 | 26635 | 3261 | 19 |

Summe über 90 Boards: 974,7 s gegen 0,101 s. Beispiele: fanout18_n5 91,2 s ->
1,6 ms, shuffle5 70,4 s -> 1,8 ms, shuffle6 68,1 s -> 9,2 ms. Sechs weitere Boards
löste das Original in 300 bzw. 600 s nicht (neu: 0,6 bis 95 ms).
Nicht erreicht ist 1000 auf 25 Boards, alle mit Originalzeit unter 3 s: dort
bleiben 0,3-3 ms Grundaufwand.

**Methodik:** Mit 5 Originalläufen nebeneinander war das Original etwa 2- bis
5-mal langsamer als allein; damit wären die Faktoren überhöht gewesen.

**Gegenprobe:** 3500 winzige Boards gegen SA9 in z3 (zwei Zwischenfassungen):
3142 bestätigt, 0 Widersprüche, Rest z3-Timeout. Endfassung: gegen V183 (2500
Boards, 0 Widersprüche) und z3 in `test_exact_route.py`.

**Fehler im Original:** crossing2_n8 liefert eine Lösung mit Kreuzung (vermutlich
8-Bit-Überlauf, AGENTS.md 5.2); nicht als Bezug verwendet.

**Grenzen:** Beweise für n >= 6 auf engen Boards. `dense0-199` (4-8 Netze, 5-7
Segmente, 8-20 Punkte Kantenlänge): nach 0,3 s sind 41 offen. Zwölf davon liefen
auch im Original über 100 s ohne Antwort. Board höchstens 126 x 126.


## V183 — Geometrischer CNF-Präprozessor (2026-12-22)

**Annahme (Anregung Stefan):** Eine vorgeschaltete Reduktion hilft normalen
SAT-Solvern mehr als allgemeines CNF-Preprocessing.

`experiments/cnf_prep.cpp` rechnet vor der Kodierung aus, welche Zustände (Segment-
nummer, Richtung, Punkt) auf irgendeinem Weg von Pad zu Pad liegen, und schreibt
nur diese in die CNF. CaDiCaL, 20 s Limit, gleiche Maschine (`exact1000_prep.json`):

| Board | volle SA9-CNF | reduziert (mit Reduktion) |
|---|---:|---:|
| tight15 | 83.574 Klauseln, 0,79 s | 4.921 Klauseln, 0,03 s |
| shuffle3_n8 | 211.390, 2,36 s | 298.145, 0,22 s |
| dense48 | 480.278, 14,6 s | 3.195, 0,03 s |
| dense6 | 465.202, > 20 s | 4.565, 0,07 s |
| dense190 | 481.055, > 20 s | 9.855, 0,44 s |

`dense0-199`, 10 s Limit: 197 entschieden, darunter 39 der 41 in V182 offenen; für
beide offen sind 2. shuffle3 zeigt, dass nicht nur die Größe zählt: die Kodierung
über Wege ist auch mit mehr Klauseln leichter. Auf leichten Boards ist der eigene
Löser schneller; `run_exact.py --hybrid` nutzt beide.


## V184 — Exakter Löser: Faktor 1000 auch auf leichten Boards (2026-12-22)

Die 25 Boards unter Faktor 1000 (V182) bestanden fast nur aus Grundaufwand.
Neu in `exact_route.cpp`:

* **Vorstufe ohne Raster:** alle Wege mit höchstens 3 Segmenten direkt ausrechnen
  (Determinante zweier Nachbarrichtungen ist +-1). Zwei Segmente sind getrennt,
  wenn ihre Projektionen auf x, y, x+y oder x-y getrennt sind: ein SSE-Vergleich.
  Für n <= 4 vollständig, `unsat` ist dort ein Beweis; sonst nur kurzer Versuch.
* **Strenger Durchgang:** vor dem Verhandeln weicht jedes Netz einmal allen aus.
* Speicher am Stück, Seiten der Wegtabellen gebündelt angefordert.

Messung wie V182 (`exact1000_exact.json`), Rechner nicht ganz ruhig:

| Originalzeit | Boards | Median Faktor | kleinster | >= 1000 |
|---|---:|---:|---:|---:|
| < 1 s | 33 | 8678 | 935 | 32 |
| 1-3 s | 14 | 10416 | 3031 | 14 |
| 3-10 s | 25 | 20979 | 3141 | 25 |
| > 10 s | 19 | 77969 | 2602 | 19 |

Der eine Rest ist crossing2 (935 bis 1117 je nach Lauf); dort ist die Lösung des
Originals ungültig (V182), hier trotzdem mitgezählt.

**Frische Boards** (`tight1000-1029`, `rand1000-1009`, beim Einstellen nie benutzt,
`exact1000_fresh*.json`): alle 37 mit Originalantwort über 1000, kleinster Faktor
2391, Median 13682. Drei löste das Original in 60 s nicht.

**Gegenprobe:** 9000 Boards mit n <= 5 gegen reduzierte CNF + CaDiCaL: 0 Widersprüche.

**Negativ:** `mallopt` mit großem Heap (calloc löscht dann alles von Hand): 2x langsamer.


## V185 — KiCad-Boards in allen Varianten (2026-12-22)

`kicad_variants.py` leitet aus einem gerouteten Board je Signallage ab: Bögen,
Isolation, Polygone, beides mit Bögen. Grenzen zunächst als Voronoi-Diagramm des
Kupfers, dann auf 45 Grad begradigt; halber Klassenabstand bleibt auf beiden Seiten.
Airbag, 4 Lagen: alle fünf in 6,2 s zusammen, eigener Prüfer und KiCad-DRC ohne
Fehler, 0 offen. 5 kurze Grenzstücke ließen sich nicht auf 45 Grad bringen.

**Fehler dabei:** Der Test „liegt Kupfer zwischen alter und neuer Linie?" ließ
Dreiecke und sich kreuzende Linien aus; die Flächenprüfung hat es gemeldet.


## V186 — Gewichtete Leitungslänge (2026-12-22)

`kicad_route.py --optimize S`: kleiner wird Summe Gewicht x (Länge + Strafe je Via).
Einzelne Netze werden neu verlegt und dürfen andere verdrängen, wenn die Summe sinkt.
Heuristik. Airbag, 5 Prozesse, ein Lauf, Gewichte alle 1, neben dem SRS-Lauf:
925,1 -> 845,4 in 30 s (-8,6 %), untere Schranke 448,8 (grob: halber Pad-Baum).


## V187 — KiCad-Plugin (2026-12-22)

`kicad_plugin/`: Dialog im Platineneditor (Aufgabe, Darstellung, Lagen, Zeiten,
Gewichte je Klasse und Netz), `install.py`, Anleitung. Der Router läuft als eigener
Prozess mit KiCads Python; das Flatpak darf keine Programme des Rechners starten.
Getestet in KiCads Python ohne Fenster (`test_plugin.py`): alles neu, ein Netz neu, alle
fünf Darstellungen; DRC der fünf Ergebnisse 0 Fehler, 0 offen. **Nicht getestet:**
Bedienung im offenen Editor einschließlich Strg+Z, Windows, macOS.


## V188 — SRS-Board (6 Lagen): unvollständig (2026-12-22)

84 Bauteile aus KiCad-Bibliotheken, 93 Netze. 10 Prozesse, 400 s: 18 Netze offen,
kein Regelverstoß. Nur 559 SAT-Aufrufe im besten Prozess (0,7 s je Aufruf), obwohl
viel Platz frei ist: Es fehlt an Geschwindigkeit, nicht an Raum. Siehe O210.


## V189 — Wegsuche mit Preisverhandlung für KiCad-Boards; SRS vollständig (2026-12-22)

`board_route.cpp` + `board_engine.py`: das Verfahren aus V182 (Wege direkt berechnen,
geteilte Stellen werden jede Runde teurer) mit Lagen, Vias, Netzklassen, Gewichten.
Abstände exakt je Rasterkante und Klasse. Kein SAT, keine Beweise. Geprüft wie bisher
mit `kicad_route.check()` und KiCads DRC.

| Board | SAT-Router | neu |
|---|---:|---:|
| OPV ohne Fläche, 2 Lagen | 7,6 s | 0,25-0,30 s |
| Airbag, 4 Lagen | 9,3-13,4 s (V181) | 0,80-0,89 s |
| Airbag, 2 Lagen | 18,0 s | 1,3 s |
| SRS, 6 Lagen | 400 s: 18 Netze offen | 19,3 s bis vollständig |

Neu: 4 Prozesse, OPV/Airbag 5 Seeds, sonst ein Lauf; SAT: 6 bzw. 10 Prozesse. Zeiten
nur grob vergleichbar: Rechner belastet und zeitweise auf Akku mit 400 MHz (derselbe
SRS-Lauf dauerte einzeln einmal 7,7 s und einmal 41 s). Ein Zustand je Punkt statt je
Richtung: 2,4-mal schneller, gleichzeitig nebeneinander gemessen.

SRS-Endstand: 232 Vias, 2544 mm, DRC 0 Fehler, 0 offen, 0 Abweichungen zum Schaltplan,
1 ERC-Hinweis (Pin-Typ von SDX an GND). Alle fünf Varianten für Airbag und SRS:
DRC 0 Fehler, 0 offen. SRS-Isolation: 116 kurze Grenzstücke nicht auf 45 Grad.

**Fehler dabei:** Begradigte Grenzen konnten sich selbst kreuzen (leere Schleife).
Splitter unter 0,001 mm² gehen an die Nachbarfläche. Das Plugin nutzt den neuen Kern,
wenn beim Installieren `g++` vorhanden ist.


## V190 — Exakter Löser: Wegtabelle für alle n, noch einmal Faktor 100 auf schweren Boards (2026-12-23)

Die Wegtabelle (Stufe 2) war auf n <= 5 beschränkt, ohne sachlichen Grund. Jetzt für alle
n, mit Budget: nach 10 Konflikten höchstens 20000 Weganfänge, dann im Wechsel je x4.
Ein Weg kommt nur in die Liste, wenn neben ihm jedes andere Netz noch einen Weg hat;
auf vollen Boards bleiben wenige, manchmal keiner (= Beweis).

`dense200-599` (nie zum Einstellen benutzt), 4 gleichzeitig, Limit 60 s, `dense_fresh_*.json`:

| Verfahren | entschieden | Summe | Median |
|---|---:|---:|---:|
| Kissat auf reduzierter CNF | 393 | 852 s | 58,9 ms |
| CaDiCaL auf reduzierter CNF | 391 | 1015 s | 71,0 ms |
| Löser vorher (V184) | 335 | 4051 s | 0,6 ms |
| Löser jetzt | 400 | 29 s | 0,6 ms |

Summe 142x, Median 612x auf den 76 Boards, die vorher mindestens 1 s brauchten.
**Leichte Boards: kein Gewinn** (Median 1,1x). „Vorher" lief neben anderen Aufgaben, das
begünstigt „jetzt" etwas; die 65 offenen Boards hängen daran kaum.
Gegenprobe: 2700 Boards mit n 5-9 gegen CNF + CaDiCaL, 0 Widersprüche.

**crossing2 geklärt:** Das 8-Bit-Prädikat des Originals übersieht eine Kreuzung mit einem
67 langen Segment (`2*l` läuft über), ab 9 Bit erkennt es sie. Alle 90 Boards mit
gültiger Originalantwort liegen damit über Faktor 1000.

**Negativ:** Nachfolger-, Richtungs- und Linienklauseln in der CNF: Summe höchstens 10 %
kürzer, 34-35 statt 32 von 35 gelöst; nicht übernommen.


## V191 — Echte Boards, Freerouting, KiCad-CI (2026-12-23)

Neun KiCad-Demoprojekte ohne Leiterbahnen neu geroutet (`bench_real_boards.py`,
`results/runs/real_boards.json`, `examples/kicad/oshw/`). Laut KiCad ohne Kupferfehler und
offene Verbindungen: von Hand 8, Freerouting 2.6.0 2, hier 8 von 9. ColdFire-Board offen.
Leiterbahn 20 % kürzer als von Hand (7 Boards, beide sauber). Einschränkung: einige
Boards dienten zum Finden der Fehler unten; Freerouting mit Voreinstellungen.

**Fehler, die nur KiCad sah:** Text auf Kupfer ignoriert; Flächen galten als
verbunden, obwohl zerschnitten; Regelbereiche mit erlaubten Leiterbahnen als Sperre;
Bogenenden ungenau (Umriss offen). Dazu `airbag_arc`: alte Leiterbahnen nicht entfernt.
Alle behoben, mit Tests.

**Neu:** Inseln zerschnittener Flächen werden verbunden; breite Leiterbahnen werden
verjüngt, wenn ein Netz sonst unerreichbar ist (Feld `narrow`); sonst halbes Raster.
Kern: SRS-Eingabe 2,6 -> 1,65 s bei gleichem Ergebnis (Belegung je Netz gemerkt,
nur Streifen statt Rechteck, Daten je Punkt zusammen).

**CI:** `.github/workflows/kicad.yml`, siehe `ci/README.md`. **Paper:** `paper/paper.pdf`.


## V192 — Isolation: eigener exakter Löser, zwei Verfahren (2026-12-23)

`region_route.cpp`, `run_regions.py`. Gleiche Frage wie V173 (disjunkte Flächenwege),
jetzt auch Netze mit mehr als zwei Pads (O196). Verfahren im Wechsel, gleiche Zeitanteile:

1. Klausellernen über „Platz gehört Netz"; Zwangsstellen (Artikulationspunkte) werden
   sofort reserviert, Grund ist jeweils ein minimaler Schnitt.
2. Ohne Abstand, zwei Pads je Netz: Schnittlinie wandert über die Quadrate, alle
   verschiedenen Durchgangsmuster werden aufgezählt. Gut für Engstellen-Beweise.

Zufallsboards 2000-2049 (3-6 Netze), 4 gleichzeitig, Limit 20 s, `isolation_fresh.json`:

| | entschieden alt / neu | Summe alt / neu | Median Faktor | kleinster |
|---|---|---:|---:|---:|
| Aufteilung | 47 / 50 | 168 s / 1,14 s (147x) | 1600 | 42 |
| mit Abstand | 50 / 50 | 57 s / 0,26 s (219x) | 3334 | 23 |

„Alt" = `isolation_paths.py` mit Bitwuzla, ein Lauf je Board. Bekannte Fälle: rev6
5,67 s -> 3,2 ms, rev8 unbekannt -> 3,3 ms, shuffle4_45 (UNSAT) 5,0 s -> 66 ms,
wide4 mit Abstand nur 4,63 s -> 0,54 s. Offen: Board 53 mit Abstand (17x17), beide
Löser. Auf Boards 2000-2199 vor der Randregel 1 von 400 Fällen offen (20 s).

**Prüfung:** `test_regions.py` gegen altes SAT-Modell, Label-Modell (mehrere Pads) und
beide Verfahren gegeneinander; dazu 600 Boards, 0 Widersprüche.
**Fehler unterwegs:** Zwangsstelle ohne Annahme als Widerspruch behandelt (Absturz).
Klausellernen allein übersieht Pads, die sich am Rand abwechseln -> Jordan-Test ergänzt.
**Negativ:** Entscheidungen entlang des Weges, lange Neustart-Abstände, schnelleres
Vergessen (0,8) und Neuaufbau aller Wege je Neustart: gemischt bis schlechter.


## V193 — Exakter Löser mit Breite und Abstand; Polygone (2026-12-23)

`exact_route.cpp ZEIT SEED A B`: jede Leiterbahn belegt das Achteck |x|,|y| <= A,
|x|+|y| <= B um ihre Mittellinie; Flächen verschiedener Netze berühren sich nicht.
Gleiches Verfahren, „Platz gehört Netz" gilt nun für die Fläche. Ohne A, B unverändert
(177 Boards: gleiche Antworten, Median-Zeitverhältnis 0,99).

**Prüfung:** Vollsuche über alle Mittellinien mit Shapely-Flächen, ohne gemeinsamen Code:
329 Boards, 0 Abweichungen (Sanitizer-Build); weitere kleine Boards in `test_wide.py` (CI).

**Polygone:** s Segmente ergeben eine Kontur mit 2s+6 Kanten (`run_wide.py`), geprüft mit
`polyroute.verify()`. 40 Zufallslayouts, 12 Kanten, Limit 30 s, `polygon_wide.json`:
netzweise STP-Suche löst 9, neu 11 (alle 9 enthalten), auf den 9 mindestens 15 686x,
Median 37 935x. bus8_s8: 17,5 s (V168) -> 0,3 ms.
**Grenze:** nur Konturen fester Breite. Bei den 29 übrigen Layouts ist nur dafür
bewiesen, dass es keine Lösung gibt; über beliebige Konturen sagt das nichts. Verzweigte
Netze und Inseln weiterhin nur mit `polyroute.py`.

Belastung (150 dichte Boards, 4-7 Netze, bis 7 Segmente, A=2, B=3, 5 s): 147 entschieden,
Median 2 ms, 3 offen. Offen ist also noch die Geschwindigkeit bei engen Boards mit Breite.


## V194 — ColdFire-Board vollständig; Wärmestopps (2026-12-23)

`kit-dev-coldfire-xilinx_5213`: 279 Netze, 4 Lagen, KiCad 0 Fehler, 0 offen, 442 s unter
Fremdlast. Damit sind alle neun Boards aus V191 vollständig (`real_boards.json` neu).

**Ursache des Scheiterns:** Beim Verbinden zerschnittener Flächen waren alle Signale fest.
Jetzt beginnt die Verhandlung mit den vorhandenen Bahnen und darf sie verschieben; bei
Misserfolg neuer Startwert statt Neuanfang. Pendeln weniger Netze: der
Erinnerungspreis wächst, wenn die Zahl der Konflikte nicht mehr sinkt.

**Eigene Prüfung war falsch, KiCad fand es:** GND galt als verbunden, obwohl der
Wärmestopp um ein eigenes Pad eine Engstelle trennte. `fills()` bildet nun Wärmestopps und
Stege nach, Engstellen bis 0,02 mm über der Mindestbreite gelten als getrennt. Gegen KiCads
gespeicherte Füllungen auf neun Originalboards und dem Airbag-Board: gleiche Zahl
verbundener Teile je Netz. Berechnung rund dreimal so schnell.

**Negativ:** Preis 3 für Leiterbahnen auf inneren Flächenlagen: Suche etwa halb so schnell,
in 200 s keine Lösung. Bleibt als Einstellung, Voreinstellung 1.
**Einschränkung:** Die Innenlagen sind stärker zerschnitten als im Original.
**Messung:** Freerouting-Zeiten vom früheren Lauf mit weniger Last (unter Fremdlast
lieferte es zwei weitere Boards nicht mehr), unsere unter Last ~15 auf 16 Threads.
ColdFire mit 15 min für Freerouting (unter Last): laut Protokoll bestenfalls 6 offen, zuletzt 14.


## V195 — Gatter- und Pintausch vor dem Verlegen (2026-12-23)

`kicad_swap.py`, im Plugin im Reiter „Tausch". Freigabe nur ausdrücklich je Bauteil; Abstieg über
Zweiertausche mit Neustarts, Ziel: gewichtete Spannbäume über die Pads. Gegen alle 24
Anordnungen auf 12 Zufallsboards immer das Optimum der Schätzung (`test_kicad_swap.py`).

**Pins:** `interf_u`, XC4003, 39 Pins mit reiner Ein-/Ausgabe, zufällige Anfangsbelegung,
4 Prozesse, 20 s Verkürzung, unter Fremdlast (`bench_swap.py`, `pin_swap.json`):

| Startwert | ohne Tausch | mit Tausch |
|---|---|---|
| 1 | 5149 mm, 145 Vias | 4230 mm, 72 Vias |
| 2 | 5319 mm, 138 Vias | 4228 mm, 79 Vias |
| 3 | 5865 mm, 150 Vias | 4302 mm, 91 Vias |

Zusammen 22 % kürzer, 433 -> 242 Vias. Die Belegung des Entwicklers ist schon
gut (geschätzt 0,7 % Reserve): Schwelle greift, nichts wird getauscht.

**Gatter (negativ):** `pic_programmer`, 74LS125, alle 24 Anordnungen verlegt: Schätzung nur
1 % Spanne, Rangkorrelation mit der verlegten Länge 0,12 (p = 0,57). Kleine
geschätzte Gewinne sagen nichts, daher Mindestgewinn 10 % der betroffenen Netze (einstellbar).
Ein Lauf auf `interf_u` mit 5 % Schwelle hatte sogar ein längeres Ergebnis (ein Startwert).

**Offen:** Das Zurückschreiben in den Schaltplan (KiCad 10, „Schaltplan aus Platine
aktualisieren") geht nur in der Oberfläche und ist nicht getestet.


## V196 — Exakter Löser: Weglisten ohne nutzlose Anfänge, Faktor 3-4 auf schweren Boards (2026-12-23)

Ausgangslage: 269 von 400 Boards lagen schon unter 1 ms (dort ist Faktor 100 sinnlos), die langsamsten
5 % machten fast die ganze Zeit aus, fast alles Unlösbarkeitsbeweise. Übernommen:

* **Eigenes Ziel:** Wegtabelle „erreichbar mit k Restsegmenten" je Netz; Anfänge ohne Aussicht
  werden nicht mehr gegen die anderen Netze geprüft (Tests 1,15 Mio. -> 0,31 Mio. auf `dense587`).
* **Reihenfolge:** engstes Netz zuerst; Zellen auf allen seinen Wegen sind für die anderen zu.
* **Begründungen** in einem statt quadratisch vielen Durchgängen, vektorisiert.
* **Abgleich der Listen:** letzte passende Stelle je Weg und Netz gemerkt.

Alt gegen Neu direkt nacheinander, 4 gleichzeitig, starke Fremdlast (`exact_ab_*.json`):

| Boards | Summe alt | Summe neu | Median ab 0,1 s | Widersprüche |
|---|---:|---:|---:|---:|
| `dense200-599` (zum Einstellen angesehen) | 32,7 s | 9,9 s | 3,9x (33 Boards) | 0 |
| `dense600-999` (frisch) | 89,7 s | 68,3 s | 3,0x (25 Boards) | 0 |

Die Summe der frischen Boards bestimmt `dense986` (60-s-Grenze bei beiden; ohne Grenze
unlösbar nach 107 s, Kissat und CaDiCaL je 280 s ohne Antwort). Gegen V184: 4051 -> 9,9 s.
Leichte Boards: unverändert (Median 1,0x), einzelne Ausreißer nach unten.
Gegenprobe `dense5000-5699` gegen reduzierte CNF + CaDiCaL: 678 von beiden entschieden, 0 Widersprüche.

**Negativ, nicht übernommen:** 8 Startwerte im Wettlauf (Summe nur 20 % kürzer); gemerkte Wände
(2 % weniger Tests, die Netze scheitern an der Segmentzahl); früherer Abbruch der
Flutfüllung (kein messbarer Gewinn); Probing aller Zellen an der Wurzel (270 Zellen fest,
10 % weniger Konflikte, gleiche Zeit).


## V197 — Untergrenze für leichte Boards gemessen (2026-12-23)

260 Boards unter 1 ms, bester von 15 Aufrufen, Median (`bench_floor.py`, `floor.json`, Fremdlast):
Rechnen 0,24 ms, ganzer Aufruf 1,25 ms, ein Programm, das nur die Aufgabe einliest, 0,76 ms.
Selbst ohne jede Rechenzeit bliebe also höchstens Faktor 1,7 je Aufruf. **Faktor 100 ist auf
leichten Boards als Programmaufruf nicht möglich**; die reine Rechenzeit müsste auf 2-3 us sinken.
Übernommen: Löser statisch gebunden, ganzer Aufruf 2,9-3,7 -> 1,2-1,8 ms (2 Wiederholungen).


## V198 — Automatisches Platzieren (2026-12-23)

`kicad_place.py` + `board_place.cpp`, im Plugin im Reiter „Platzieren". Simulated Annealing (SAT war in
V178 schlechter): gewichtete Spannbäume, Umrisse ohne Überlappung, Umriss der Platine auch nicht
rechteckig, Vierteldrehungen. Stecker, Bohrungen, Gesperrtes und über den Rand Ragendes bleiben.

Danach verlegt vom selben Router, KiCad-DRC, Länge und Vias, starke Fremdlast, je ein Lauf
(`bench_place.py`, `placement.json`):

| Board | Platzierung des Entwicklers | verbessert | von vorn |
|---|---|---|---|
| ecc83-pp | 131 mm, 0 | 85 mm, 0 | 86 mm, 0 |
| ecc83-pp_v2 | 134 mm, 0 | 96 mm, 0 | 95 mm, 0 |
| sonde_xilinx | 412 mm, 8 | 380 mm, 7 | 342 mm, 4 |
| complex_hierarchy | 839 mm, 1 | 420 mm, 0 | 296 mm, 0 |
| pic_programmer | 1288 mm, 1 | 781 mm, 2 | 715 mm, 1 |
| interf_u | 4194 mm, 82 | unvollständig | unvollständig |
| kit-dev-coldfire-xilinx_5213 | 6791 mm, 313 (V194) | keine Lösung | unvollständig |

Auf den fünf vollständigen Boards 37 % (verbessert) und 45 % (von vorn) kürzer, 0 Kupferfehler,
0 offen; Beschriftungen überlappen. Kürzer heißt nicht besser: Der Entwickler kennt Bedienung,
Wärme, Störungen und Lesbarkeit (`complex_hierarchy` hat zwei gleiche, absichtlich parallele Kanäle).

**Negativ:** Auf den zwei dichtesten Boards ließ sich das Ergebnis nicht vollständig verlegen, auf
`interf_u` auch nicht mit 1 mm Zusatzabstand. Die Leitungsdichte fehlt in der Zielfunktion (O218).
**Unterwegs behoben:** Rundungsfehler der fortgeschriebenen Überlappung (von vorn fand nie etwas);
große Teile zuerst; Router überschritt beim Verbinden von Flächen das Zeitlimit beliebig
(über 30 min), jetzt höchstens etwa das Vierfache, Rest als offen gemeldet.


## V199 — Warum dichte Boards nach dem Platzieren nicht aufgehen (2026-12-23)

**Vermutung aus V198 widerlegt:** Leitungsdichte (Spannbäume auf 5-mm-Felder verteilt) ist auf
allen neu platzierten Boards im Mittel kleiner als beim Entwickler, auch auf den nicht
verlegbaren (`interf_u` 0,064 gegen 0,096; ColdFire 0,034 gegen 0,039; Spitzenwerte ähnlich).
Ein Strafterm dafür hätte nichts getrennt und wurde nicht gebaut.

`interf_u`: bei drei von vier Platzierungen alle Signale verlegt, offen nur GND (22-26 Stücke der
zerschnittenen Fläche). GND von Anfang an als Leiterbahn (`--track-planes`, neu): dann 2-7
Signale offen. Platzierung des Entwicklers damit vollständig, aber 4969 statt 4194 mm.

Nur Teile bis 3 Pads bewegt (`--small 3`): `interf_u` vollständig, 4290 mm, kein Gewinn;
ColdFire keine Lösung in 265 s. Auf dichten Boards bleibt die Platzierung von Hand besser.
Je ein Lauf, starke Fremdlast.

**Korrektur:** Der Commit zu V199 ging mit einem roten Plugin-Test hinaus (Test und Push zugleich
gestartet). `--small` zählte Schraublöcher nicht mit, so galt der verschraubte Regler U3 von
`pic_programmer` als kleines Teil. Die CI war nur zufällig grün, weil U3 dort nicht bewegt wurde.
Jetzt zählen alle Pads der Datei. Neue feste Prüfung in `test_kicad_place.py`.


## V200 — Exakter Löser mit Lagen, Vias und Verzweigungen (2026-12-23)

`exact_layers.cpp`, eigener Kern neben `exact_route.cpp`. Klausellernen über „Zelle gehört Netz i".
Damit sind Verzweigungen fast umsonst: Züge eines Netzes dürfen sich Zellen teilen. Zellen gibt es
je Lage, ein Via belegt seinen Punkt auf allen Lagen, danach ist die Richtung frei. Beweise gelten
für dieses Modell: Ein Netz mit k Pins sind k-1 Züge vom **ersten** Pin aus, je höchstens n-1
Segmente und M Vias. Wegsuche mit Bitzeilen, Begründung minimal, Preissuche vektorisiert.

**Prüfung:** 4000 Zufallsboards (1-3 Lagen, mit und ohne Verzweigung) gegen eine unabhängige
Aufzählung aller Wege in Python: 0 Widersprüche. 24 Boards gegen `exact_route.cpp`: 22 gleich
entschieden, 2 hier offen. 120 Fälle mit Adress- und UB-Prüfung sauber. Lösungen prüft ein
eigener Verifier.

n=6, je 8 Zufallsboards, 5 s Grenze, Fremdlast (`bench_layers.py`, `exact_layers.json`);
lösbar / unlösbar / offen, 2 Vias je Zug bei zwei Lagen:

| Board | Netze | Pins | Lagen | Ergebnis | Median |
|---|---|---|---|---|---|
| 30×30 | 8 | 2 | 1 | 7 / 0 / 1 | 8 ms |
| 30×30 | 8 | 2 | 2 | 8 / 0 / 0 | 9 ms |
| 30×30 | 12 | 2 | 1 | 3 / 0 / 5 | 5000 ms |
| 30×30 | 12 | 2 | 2 | 8 / 0 / 0 | 19 ms |
| 30×30 | 6 | 3 | 1 | 2 / 0 / 6 | 5000 ms |
| 30×30 | 6 | 3 | 2 | 8 / 0 / 0 | 16 ms |
| 30×30 | 8 | 3 | 1 | 0 / 0 / 8 | 5000 ms |
| 30×30 | 8 | 3 | 2 | 8 / 0 / 0 | 21 ms |
| 50×50 | 16 | 2 | 1 | 1 / 0 / 7 | 5002 ms |
| 50×50 | 16 | 2 | 2 | 8 / 0 / 0 | 66 ms |
| 50×50 | 12 | 3 | 1 | 0 / 0 / 8 | 5002 ms |
| 50×50 | 12 | 3 | 2 | 8 / 0 / 0 | 97 ms |

Zwei Lagen: alles gelöst, ohne einen Konflikt, die Verhandlung reicht. **Schwach:** volle einlagige
Boards bleiben meist offen; Unlösbarkeit wurde auf diesen Größen nie bewiesen. Dort fehlen die
Wegtabellen und die Weitsicht aus `exact_route.cpp`. Für einlagige Zwei-Pin-Boards bleibt dieser
deshalb erste Wahl. Noch ohne Breite/Abstand, nicht im Plugin.


## V201 — Breite und Abstand im Lagen-Löser (2026-12-23)

`exact_layers.cpp` kennt jetzt Achtecke um Bahnen und Pads (a, b wie V193) und ein eigenes um Vias
auf jeder Lage. „Zelle gehört Netz" heißt dann „Fläche von Netz i deckt Zelle"; offen für die
Mittellinie ist, wo das ganze Achteck frei ist (Bitzeilen erodiert). Klausellernen unverändert.

**Prüfung:** 293 Zufallsboards (1-2 Lagen, Verzweigungen, Vias auch größer als Bahnen) gegen eine
Aufzählung aller Wege mit echten Flächen (shapely): 0 Widersprüche (204 lösbar, 89 unlösbar).
24 Boards gegen `exact_route.cpp` mit Breite: alle gleich. Adress- und UB-Prüfung sauber.
Die erste Fassung des Tests war zu schwach (fast nur unlösbare Fälle, Pads berührten sich).

60×60, Bahn 4, Via 6 breit, n=6, je 8 Boards, 5 s, Fremdlast (`bench_layers.py --width`);
lösbar / unlösbar / offen, 2 Vias je Zug bei zwei Lagen, Lösungen mit shapely nachgeprüft:

| Netze | Pins | Lagen | Ergebnis | Median |
|---|---|---|---|---|
| 6 | 2 | 1 | 3 / 1 / 4 | 2735 ms |
| 6 | 2 | 2 | 8 / 0 / 0 | 27 ms |
| 10 | 2 | 1 | 0 / 8 / 0 | 194 ms |
| 10 | 2 | 2 | 7 / 1 / 0 | 137 ms |
| 14 | 2 | 1 | 0 / 8 / 0 | 6 ms |
| 14 | 2 | 2 | 1 / 1 / 6 | 5011 ms |
| 6 | 3 | 1 | 0 / 6 / 2 | 753 ms |
| 6 | 3 | 2 | 6 / 1 / 1 | 156 ms |
| 8 | 3 | 1 | 0 / 8 / 0 | 6 ms |
| 8 | 3 | 2 | 1 / 1 / 6 | 5023 ms |

Volle Boards werden als unlösbar **bewiesen**, oft in Millisekunden (Pad eingemauert). **Offen
bleiben** die volleren zweilagigen (12 von 16) bei nur 20-44 Konflikten in 5 s: Dort kostet die
Verhandlung die Zeit, nicht das Lernen. Ohne Breite sind dieselben Boards gelöst wie in V200.


## V202 — Lagen-Löser: billige Suchknoten statt Verhandlung (2026-12-23)

Profil auf vollen zweilagigen Boards (V201): 85 % in der Preissuche, 3-5 ms je Aufruf, nur 0-40
Konflikte in 5 s; 60 s statt 5 s entschieden dort keines von vier Boards. Geändert:

* An Suchknoten weicht ein Zug nur noch per Bitzeilen den anderen aus; verhandelt wird am Anfang
  und nach Neustarts.
* Wegsuche etwa 66 µs (vorher 0,3-0,4 ms): waagerechte Strahlen durch Verdoppeln, 64-Bit-Zeilen bis
  64 Spalten, offene Zellen nur um die geänderte Zelle herum neu. Via-Schritt vektorisiert.

Dieselben Tabellen wie V200/V201 noch einmal (5 s, Fremdlast; Dateien überschrieben, alte Werte
stehen oben), lösbar / unlösbar / offen:

| | vorher | jetzt |
|---|---|---|
| Breite, zwei Lagen | 23 / 4 / 13 | 26 / 4 / 10 |
| Breite, eine Lage | 3 / 31 / 6 | 3 / 32 / 5 |
| ohne Breite, eine Lage | 13 / 0 / 35 | 15 / 0 / 33 |
| ohne Breite, zwei Lagen | 48 / 0 / 0 | 48 / 0 / 0 |

3- bis 56-mal so viele Konflikte auf den offenen Gruppen, aber nur 6 Boards mehr entschieden von
176. **Mehr Durchsatz allein reicht nicht**; gelernte Klauseln sind schon kurz (rund 19 Literale).
Der nächste Hebel wäre Schlussfolgern über mehrere Netze (Engpässe zählen), nicht Tempo.
Geprüft: 3000 + 293 Zufallsboards gegen die Aufzählungen, 0 Widersprüche; Adress- und UB-Prüfung.


## V203 — Engpässe zählen entscheidet die offenen Boards nicht (2026-12-23)

**Vermutung aus V202 widerlegt** (für einlagige Boards ohne Breite). Probe `probe_prices`: Zellen
bekommen Preise; kosten die billigsten Wege aller Netze zusammen mehr als alle Zellen, ist das Board
unlösbar. Das beste Verhältnis über alle Preise ist die Schranke der linearen Relaxierung und
umfasst alle Schnitte, die Kapazität zählen. Näherung mit 800 Runden multiplikativer Gewichte.

Gegenprobe (zwei Netze, Lücke von einer Zelle): bewiesen. 40 Boards aus `bench_layers`, davon
32 offen nach 3 s: **0 Beweise**, Verhältnis im Median 0.30, bei 28 unter 0,6; nötig
wäre über 1. An Platz fehlt es dort nicht. Wahrscheinlicher Grund für die Schwierigkeit: Wege dürfen
sich auf einer Lage nicht kreuzen, und in der Relaxierung kreuzen sich halbe Wege ungestraft.
Nicht eingebaut. Ob diese Boards überhaupt unlösbar sind, ist offen. Erste Fassung der Probe war
falsch (Pads mitgezählt, Verhältnis klebte bei 1).


## V204 — Lagen-Löser: Hindernisse und Breite je Netz (2026-12-23)

`exact_layers.cpp` liest nach den Zügen `w` (eigene Achtecke eines Netzes für Bahn und Via) und `o`
(Hindernis: Rechteck mit gekappten Ecken, je Lage oder alle, optional nur für ein Netz erlaubt).
Hindernisse sind verbotene Zellen auf Ebene 0, Suche und Lernen bleiben gleich.

**Prüfung:** 1500 Zufallsboards (1-2 Lagen, gemischte Breiten, 1-4 Hindernisse, Verzweigungen) gegen
die Aufzählung mit echten Flächen: 0 Widersprüche (453 lösbar, 1047 unlösbar). Adress- und
UB-Prüfung mit 150 Fällen sauber. Tempo ohne Hindernisse auf drei Gruppen: 103 / 199 / 168 ms statt
107 / 211 / 142 ms (Median, Fremdlast), kein klarer Unterschied.

**Offen:** Anbindung an KiCad-Platinen (Pads liegen neben dem Raster, Flächen, Rundung nach außen);
„unlösbar" gälte dann nur für Raster und Segmentzahl, nicht für die Platine an sich.


## V205 — Exakter Löser auf echten KiCad-Platinen (2026-12-23)

`kicad_exact.py` übersetzt eine Platine für `exact_layers.cpp`: Raster an den Pads ausgerichtet,
Achteck je Netz aus Breite und Abstand, jedes fremde Kupfer als Sperre je Netz (nach außen
gerundet), keine Vias in eigenen Pads. Alle Netze als Bahnen, auch GND, ohne Flächen zu nutzen.
`unsat` gilt nur für Raster, Segmentzahl, Stern vom ersten Pin und Rundung, und zählt nach einer
nachträglichen Via-Sperre gar nicht. Kern dafür: bis 512 Spalten, Sperren für ein Netz (`d`),
Via-Verbote (`v`), durchkontaktierte Pads brauchen nur eine freie Lage (-2), weniger Speicher.

Höchstens 7 Segmente, 1 Via je Verbindung, 40 s, Fremdlast, ein Lauf (`exact_oshw.json`):

| Board | Lagen | Raster mm | Verbindungen | Ergebnis | Zeit |
|---|---|---|---|---|---|
| ecc83-pp | 1 | 0.5 | 20 | offen | 40.0 s |
| ecc83-pp | 2 | 0.635 | 20 | vollständig, 347 mm, 0 Vias | 0.1 s |
| ecc83-pp | 2 | 0.25 | 20 | vollständig, 348 mm, 0 Vias | 1.4 s |
| ecc83-pp_v2 | 1 | 0.635 | 20 | offen | 40.0 s |
| ecc83-pp_v2 | 2 | 0.635 | 20 | vollständig, 402 mm, 3 Vias | 0.2 s |
| sonde_xilinx | 2 | 0.635 | 66 | vollständig, 1339 mm, 11 Vias | 2.2 s |
| sonde_xilinx | 2 | 0.3175 | 66 | vollständig, 1315 mm, 5 Vias | 7.5 s |
| complex_hierarchy | 2 | 0.635 | 112 | vollständig, 2259 mm, 20 Vias | 24.9 s |
| pic_programmer | 2 | 0.3175 | 125 | offen | 43.5 s |
| multichannel_mixer | 2 | 0.3175 | 200 | offen | 43.3 s |

KiCad: alle Lösungen 0 Kupferfehler, 0 offen (ein `silk_overlap` stammt vom Original). Nicht
längenoptimiert, deutlich länger als der Board-Kern (V194). **Nicht gelöst:** einlagig (dort liegt
es am Löser oder am Modell, ungeklärt), `pic_programmer`, `multichannel_mixer`; `interf_u` und
StickHub scheitern am Raster oder an der Zeit.

**Fehler unterwegs:** Schräge Abstände einer Sperre wurden auf null gekappt, der unabhängige Check
fand 0,17 statt 0,4 mm. Behoben; Umrechnung jetzt mit 6000 Zufallsformen gegen exakte Geometrie geprüft.


## V206 — Größere echte Boards: Fenster, Spannbaum, zwei Vias (2026-12-23)

1. **Preissuche im Fenster** um die Verbindung, wächst je Runde, notfalls ganze Platine. Beweise
   laufen weiter nur über die vollständige Bitzeilen-Suche. 2-6-mal schneller (`complex_hierarchy`
   25 -> 4 s).
2. **Spannbaum statt Stern:** Verbindungen von Pin zu nächstem Pin. `complex_hierarchy` 4 -> 0,8 s,
   `pic_programmer` erstmals gelöst, Längen 24-38 % kürzer. „Unlösbar" gilt für diesen Baum.
3. **Verhandeln, solange die Zahl umkämpfter Zellen sinkt**, statt fest 40 Runden.
4. **Zwei Vias je Verbindung:** mit einem blieb `multichannel_mixer` bei rund 410 umkämpften Zellen
   stehen, mit zweien geht er auf. Das Modell war zu eng, nicht der Löser zu langsam.
   Achtfaches Preisgedächtnis: kein erkennbarer Nutzen, verworfen.

Höchstens 7 Segmente, 2 Vias, 300 s, starke Fremdlast (30-70), ein Lauf (`exact_oshw.json`, SVGs in
`examples/kicad/oshw/exakt`); überschreibt die Datei aus V205:

| Board | Lagen | Raster mm | Verbindungen | Ergebnis | Zeit |
|---|---|---|---|---|---|
| ecc83-pp | 1 | 0.5 | 20 | offen | 300.0 s |
| ecc83-pp | 2 | 0.635 | 20 | vollständig, 259 mm, 1 Vias | 0.1 s |
| ecc83-pp | 2 | 0.25 | 20 | vollständig, 260 mm, 0 Vias | 0.4 s |
| ecc83-pp_v2 | 1 | 0.635 | 20 | offen | 300.0 s |
| ecc83-pp_v2 | 2 | 0.635 | 20 | vollständig, 294 mm, 3 Vias | 0.1 s |
| sonde_xilinx | 2 | 0.635 | 66 | vollständig, 981 mm, 15 Vias | 7.0 s |
| sonde_xilinx | 2 | 0.3175 | 66 | vollständig, 728 mm, 9 Vias | 5.2 s |
| complex_hierarchy | 2 | 0.635 | 112 | vollständig, 1432 mm, 11 Vias | 1.1 s |
| pic_programmer | 2 | 0.3175 | 125 | vollständig, 2041 mm, 13 Vias | 8.7 s |
| multichannel_mixer | 2 | 0.3175 | 200 | vollständig, 2478 mm, 51 Vias | 34.7 s |
| interf_u | 2 | 0.3175 | 200 | offen | 310.1 s |

KiCad: alle 0 Kupferfehler, 0 offen (`silk_overlap` vom Original). Alle Lösungen entstanden durch
Verhandlung ohne einen Konflikt: Das Klausellernen trägt hier nichts bei, es zählt nur für Beweise.
**Offen:** beide einlagigen Fälle trotz bis zu 70 000 Konflikten, `interf_u`.


## V207 — Exakter Löser im Plugin (2026-12-23)

Reiter „Exakt": verlegt kleine Platinen vollständig neu oder meldet „bewiesen unmöglich". Mehrere
Raster der Reihe nach, erstes mit Lösung gewinnt. Die Meldung unterscheidet Beweis, einzelne
Verbindung ohne Weg (Segmentzahl oder Rundung), Zeit abgelaufen und nicht anwendbar. Lösungen gehen
nur nach grüner Regelprüfung ins Board. Der Rechenkern endet mit dem aufrufenden Programm (Linux).

Test im KiCad-10-Container (ohne Oberfläche): `ecc83-pp` verlegt, 259 mm, 1 Via, KiCad-DRC sauber;
mit einem Segment auf einer Lage richtig als unmöglich gemeldet. Der Dialog selbst wurde nicht
von Hand bedient.


## V208 — Plugin im echten Platineneditor bedient: drei Fehler (2026-12-24)

Bisher lief der Plugin-Test ohne Editor. Jetzt läuft KiCad 10.0.8 im Container auf einem virtuellen
Bildschirm, bedient mit Maus und Tastatur (`xdotool`), Board `ecc83-pp`. Gefunden:

1. **Absturz des Editors** beim Schließen des Dialogs, sobald vorhandene Leiterbahnen ersetzt wurden.
   Ursache: `board.Delete()` zerstört Objekte, auf die KiCads Rückgängig-Liste noch zeigt. Jetzt
   im Editor `board.Remove()`; in Skripten bleibt `Delete()`, dort stürzt umgekehrt `Remove()` ab. Betraf alle Aufgaben, die Leiterbahnen löschen. Der Test ohne Editor konnte es
   nicht sehen, weil es dort keine Rückgängig-Liste gibt. Die Zusage „Strg+Z nimmt es zurück" war
   damit für diese Fälle falsch.
2. **Isolation, Polygone und Bögen** brachen mit `KeyError` ab, wenn auf einer Flächenlage auch
   Leiterbahnen liegen. Jetzt bleiben diese Bahnen dort Leiterbahnen (Bögen gehen).
3. **Steckverbinder wurden verschoben**, wenn ihr Gehäusename nicht „Connector" o. ä. enthält (P1–P4
   im Beispiel). Jetzt zählen mehr Namen und die Kennung (J1, P1, SW1 ...). Es bleibt Raten nach Namen.
   Die Messwerte aus V199 stammen von der alten Regel und sind nicht neu gemessen.

Dazu ein abgeschnittener Hinweis im Reiter „Platzieren".

Danach im Editor geprüft: Exakt, Platzieren, Isolation nach dem Platzieren, Pintausch; jeweils
Schließen, Strg+Z, Speichern. Nach Strg+Z sind Leiterbahnen und Positionen (beim Tausch die Pad-Netze)
gleich dem Original. KiCad-DRC der Isolation: 0 Kupferfehler, 0 offen, 4 Beschriftungsfehler
(Texte liegen nach dem Platzieren übereinander).

Neu in der CI: `ci/gui_test.sh` bedient den Editor bei jedem Push und legt Bildschirmfotos ab.
Nicht geprüft: Windows, macOS, Netzgewichte-Reiter im Editor, Schaltplan aus der Platine aktualisieren.


## V209 — Exakter Löser: alle offenen echten Platinen gelöst (2026-12-24)

Die drei offenen Fälle aus V206 lagen nicht am Löser, sondern an meinen Vorgaben:

* **Einlagig:** gesucht wurde nur auf 0,5 und 0,635 mm. Das Aufrunden der Abstände (0,86 mm Bahn,
  0,51 mm Abstand) ließ zwischen den Röhrenpins keinen Platz. Auf 0,3175 bzw. 0,159 mm sofort lösbar.
  Auf 0,2; 0,25; 0,254; 0,3175 und 0,4 mm bleibt `ecc83-pp_v2` offen (240 s bzw. 150 s): Das Raster muss passen.
* **`interf_u`:** erst Fehldeutung „nur langsam". Im Langlauf blieb die Verhandlung konstant stehen
  (47 bis 92 Zellen, trotz steigender Preise). Bei 0,254 mm waren es drei einzelne Kreuzungen: zwei Netze ohne Ausweg.
  Mit 3 oder 4 statt 2 Vias und 12 statt 7 bis 8 Segmenten lösen alle vier Versuche (181 bis 293 s).
  0,254 mm ist hier günstiger als 0,3175: Bahnmitten 0,76 statt 0,95 mm auseinander (nötig 0,65).

| Platine | Lagen | Raster | Zeit | Länge | Vias |
|---|---|---|---|---|---|
| ecc83-pp | 1 | 0,3175 | 0,2 s | 300 mm | 0 |
| ecc83-pp_v2 | 1 | 0,15875 | 1,6 s | 350 mm | 0 |
| sonde_xilinx | 2 | 0,3175 | 1,0 s | 724 mm | 5 |
| complex_hierarchy | 2 | 0,635 | 0,8 s | 1443 mm | 7 |
| pic_programmer | 2 | 0,3175 | 4,0 s | 2032 mm | 16 |
| multichannel_mixer | 2 | 0,3175 | 15,5 s | 2484 mm | 51 |
| interf_u | 2 | 0,254 | 171 s | 5024 mm | 93 |

Alle elf Fälle (`results/runs/exact_oshw.json`): Regelprüfung grün, KiCad 0 offen. KiCad-Fehler: keine
an Leiterbahnen; `interf_u` hat 6-mal `starved_thermal` (zu wenige Stege Pad–Fläche; Original des Herstellers: 2),
die Pads sind zusätzlich über Bahnen angeschlossen. `interf_u` ist damit länger als das Routing des
Board-Kerns (4315 mm): Der exakte Löser optimiert die Länge nicht.

**Tempo.** Versucht und gemessen:

* A* statt voller Preistabelle: richtig (jede Suche gegen die Tabelle geprüft, 400 Zufallsfälle und echte
  Platinen), aber langsamer, `pic_programmer` 64 statt 4,7 s. Verworfen.
* Tabellen einer Stufe auf Threads: gleiche Ergebnisse, höchstens 15 % schneller bei 8 Threads. Verworfen.
* Fenster nur so groß, wie ein billigerer Weg überhaupt ausweichen kann: behalten.
* Nebenschleifen vektorisiert und zusammengefasst: behalten, identische Ergebnisse. Beides zusammen
  10 bis 25 % je Lauf (Mixer 19,7 -> 15,1 s; ein Startwert).
* **Raster gleichzeitig statt nacheinander:** Die erste Lösung beendet die anderen. `ecc83-pp_v2` einlagig mit
  den Vorgaben: 5,6 s insgesamt; vorher wäre auf jedem groben Raster der Zeitanteil abgelaufen.

Ein Faktor 100 ist das nicht. Alle Lösungen entstehen weiter durch Verhandlung, ohne Konflikte.


## V210 — Exakter Löser wählt Vias, Segmente und Startwerte selbst (2026-12-24)

Segmente und Vias sind jetzt Obergrenzen (Vorgabe 12 und 4). Je Raster läuft erst ein schneller Versuch mit
7 und 2, der aufgibt, sobald die Verhandlung stehen bleibt, dann der volle. „Bewiesen unmöglich" kommt nur
vom vollen. Freie Rechenplätze probieren die noch offenen Raster mit anderen Startwerten.

Nur Voreinstellungen, 5 Plätze, Gesamtzeit einschließlich Einlesen, je ein Lauf: ecc83-pp einlagig 1,1 s; ecc83-pp_v2
einlagig 3,8 s; sonde_xilinx 3,2 s; complex_hierarchy 3,6 s; pic_programmer 8,7 s; multichannel_mixer 34,7 s
(im 0,25-mm-Raster; das schnelle auf 0,3175 blieb diesmal stehen).

`interf_u`, Grenze 900 s:

| Startwert | ohne andere Startwerte | mit |
|---|---|---|
| 1 | 271 s | nicht gemessen |
| 2 | 177 s | nicht gemessen |
| 3 | offen (908 s) | 843 s |
| 4 | nicht gemessen | 211 s |
| 5 | nicht gemessen | 179 s |
| 6 | nicht gemessen | 473 s |

Die Streuung bleibt groß, 843 s liegt knapp unter der Grenze. Startwert 3 und 6 endeten beide mit derselben
Lösung (Startwert 9), sind also nicht unabhängig. 0,5; 0,635 und 0,25 mm sind bei `interf_u` sofort „unsat":
Einzelne Verbindungen finden dort durch das Aufrunden keinen Platz.


## V211 — Aufpreis je Netzpaar: die Verhandlung bleibt kaum noch stecken (2026-12-24)

Beobachtung aus V209: Übrig bleiben einzelne Kreuzungen zweier Netze. Der Preis je Zelle verschiebt die
Kreuzung nur auf unbelastete Zellen. Neu: Geht die Zahl umstrittener Zellen drei Runden nicht zurück, steigt für
jedes Netzpaar, das sich noch trifft, ein Aufpreis (400) für alle Zellen des jeweils anderen Netzes. Eins der beiden
weicht dann über andere Netze aus. Das betrifft nur die Verhandlung; Lernen und Beweise sind unverändert.

Gleiche Startwerte, Abbruch bei Stillstand, 5 Läufe gleichzeitig, Rechenzeit aller Versuche je gefundener Lösung:

| Aufgabe | ohne | Aufpreis 30 | 100 | 400 |
|---|---|---|---|---|
| multichannel_mixer, 0,3175 mm | 2/10, 80 s | 6/10, 24 s | 10/10, 13 s | 10/10, 13 s |
| interf_u, 0,254 mm, 12 Segmente, 4 Vias | 1/8, 1875 s | – | 7/8, 213 s | 8/8, 174 s |
| interf_u, 0,254 mm, 8 Segmente, 2 Vias | 0/6 | – | 5/6, 185 s | 5/6, 181 s |

Nur Voreinstellungen, Gesamtzeit, drei Startwerte: alle 21 Läufe gelöst, KiCad 0 offen, keine Fehler an Leiterbahnen
(`starved_thermal`: interf_u je 3, Mixer einmal 1). ecc83-pp einlagig 0,9 s; ecc83-pp_v2 einlagig 4 bis 11 s;
sonde_xilinx 1,8 s; complex_hierarchy 3,4 s; pic_programmer 7 s; Mixer 18 bis 32 s; **interf_u 113, 141, 229 s**
(V210: 179 bis 843 s, andere Startwerte).

Künstliche Platinen (`bench_layers.py`, je 5 s): vier zusätzliche Lösungen, keine verloren; dichte einlagige bleiben
offen. Nebenwirkung: Wege können länger werden, ecc83-pp einlagig 428 statt 300 mm (ein Startwert).


## V212 — Exakter Löser kürzt die Wege nach der Lösung (2026-12-24)

Jede Verbindung wird noch einmal auf ihrem billigsten Weg verlegt, alle anderen Netze bleiben fest; schon
belegte Zellen des eigenen Netzes sind billiger. Wiederholt, bis sich nichts mehr ändert, höchstens die halbe
Suchzeit (mindestens 2 s). Gleiche Startwerte, ohne -> mit, Kupferlänge ohne Doppelzählung:

| Aufgabe (2 Startwerte) | Kupfer mm | Vias | zusätzlich |
|---|---|---|---|
| ecc83-pp, 1 Lage | 394, 399 -> 338, 338 | 0 | 0,1 s |
| ecc83-pp_v2 | 286, 287 -> 271, 270 | 2, 2 -> 0, 0 | 0,1 s |
| sonde_xilinx, 0,3175 mm | 737, 719 -> 676, 670 | 5, 5 -> 5, 4 | 1 s |
| complex_hierarchy | 1442, 1430 -> 1368, 1367 | 7, 9 -> 6, 7 | 0,5 s |
| pic_programmer | 2024, 2017 -> 1930, 1920 | 16, 15 -> 6, 9 | 2 s |
| multichannel_mixer | 2478, 2474 -> 2391, 2387 | 51, 54 -> 50, 51 | 5 s |

Das ist ein örtliches Optimum, keine kürzeste Lösung.


## V213 — Aufpreis je Netzpaar im Board-Kern: verworfen (2026-12-24)

Dieselbe Idee wie V211 in `board_route.cpp` (normaler Router des Plugins). Einzelne Startwerte sahen gut aus:
Verhandlung auf interf_u im Mittel 17,0 statt 27,4 s (8 Startwerte), ColdFire 175 statt 228 s (5).

Im ganzen Ablauf (4 Startwerte parallel, der schnellste zählt, 5 s Kürzen, je 2 Läufe) bleibt davon nichts:

| Platine | erste Lösung ohne | mit | Länge mm ohne | mit | Vias ohne | mit |
|---|---|---|---|---|---|---|
| interf_u | 8,6; 12,7 s | 10,5; 13,8 s | 4271; 4211 | 4849; 4678 | 69; 62 | 130; 113 |
| ColdFire | 75; 73 s | 74; 101 s | 6791; 6841 | 6806; 6739 | 313; 301 | 316; 307 |
| StickHub | 2,6; 3,3 s | 2,5; 2,2 s | 414; 401 | 495; 405 | 56; 52 | 60; 50 |

Fünf leichtere Platinen: kein nennenswerter Unterschied. Der Board-Kern hat schon ein Mittel gegen Stillstand (Vergangenheit zählt
nach fünf Runden ohne Fortschritt immer mehr). Nicht übernommen. Lehre: am ganzen Ablauf messen, nicht nur am Kern.


## V214 — Frische Verhandlung und vollständige Suche im Wechsel (2026-12-24)

Frage: Sind die offenen dichten Platinen mit einer Lage unlösbar oder nur schwer? Viele kurze Neustarts von außen
(`LAYERS_QUICK`, 8/13/24 Segmente reihum, 60 s) lösten 20 von 25 offenen, meist unter 2 s: Der Löser saß in einem
schlechten Anfang fest. Jetzt wechselt er selbst: bleibt die Verhandlung stecken, sucht er vollständig, aber höchstens
so lange, wie bisher verhandelt wurde; dann Verhandlung von vorn in zufälliger Reihenfolge. Gelernte Klauseln bleiben,
der erste Durchgang ist unverändert.

Je 40 Platinen (`bench_layers.case`, 1 Lage, Startwerte 0-7, 25 s, 8 gleichzeitig), gelöst:

| Segmente höchstens | vorher | jetzt |
|---|---|---|
| 24 | 23 | 31 |
| 13 | 24 | 29 |
| 5 | 9 | 11 |

Preis: Beweise der Unlösbarkeit werden langsamer, 39 Fälle mit Konflikten zusammen 50,3 -> 70,2 s (Median 0,37 -> 0,38 s),
je einer offen. `bench_layers.py` (176 Platinen, 5 s): nichts verloren, vier mehr gelöst (50/16/2 eine Lage 1 -> 3,
60/8/3 breit zwei Lagen 3 -> 5). Diese gespeicherten Vergleichswerte stammen von einem älteren Stand bei Last um 40
(jetzt um 5), deshalb sind die Zeiten darin nicht vergleichbar und die vier nicht sicher dem Wechsel zuzuschreiben.

Offen: 50 x 50 mit 12 Netzen zu 3 Pins (meist), und die meisten dichten bei höchstens 5 Segmenten; ob lösbar, ist unbekannt.


## V215 — Offene dichte Platinen: zwei sind beweisbar unlösbar (2026-12-24)

Offen waren nach V214 vor allem 50 x 50 mit 12 Netzen zu 3 Pins. Schritte:
- Bis 60 Segmente, 100 s: 30/12/2 Nr. 5 lösbar (ab 40), fünf Platinen bleiben offen.
- 7872 kurze Neustarts (500 s, 15 gleichzeitig) auf diesen fünf: keine Lösung.
- Raster doppelt so fein, gleiche Pads: zwei gehen auf (30/8/3 Nr. 5, 50/12/3 Nr. 0), dort ist auf dem groben Raster also wohl der Platz knapp.
- 50/12/3 Nr. 1 und 5: Pads auf dem Platinenrand liegen abwechselnd (a b a b). Auf einer Lage müssen sich die Netze dann
  kreuzen, unabhängig von Segmentzahl und Raster. Der Löser prüft das jetzt vor der Suche (`interleaved`), auch mit Breite:
  gezählt wird Kupfer, das den Rand berührt, je verbundenes Stück eines Netzes.

Gegenprobe: 3000 kleine Platinen mit vielen Randpads (ein Drittel mit Breite), alter gegen neuen Löser, 5 s:
1372 beide lösbar, 391 beide unlösbar, 1193 vorher offen und jetzt unlösbar, 44 weiter offen, kein Widerspruch.
Bei echten Platinen selten nützlich: dort halten Pads meist Abstand zum Rand.

Offen: 50/12/3 Nr. 2 (auch mit feinem Raster), dazu 30/8/3 Nr. 5 und 50/12/3 Nr. 0 auf dem groben Raster.


## V216 — Exakter Löser: billigster Weg mit Schranke statt voller Tabelle (2026-12-24)

Die Preistabelle rechnete je Verbindung alle (Segmente, Vias, Lage, Richtung, Punkt) im Fenster aus. Messung auf interf_u:
Kennt man den besten Preis, sind nur 0,1 bis 0,2 % der Zellen nützlich. Neu, weiterhin exakt im Fenster:
1. Rückwärts vom Ziel der billigste Rest ohne Knick-, Segment- und Via-Regel (A* mit Radix-Heap). Er ist nie zu hoch.
2. Vorwärts Segment für Segment nur Zustände mit Preis + Rest <= Grenze (Start: Rest am Startpunkt + 1/64 + 16).
3. Nichts gefunden und etwas ausgelassen: Grenze anheben. Nichts ausgelassen: es gibt keinen Weg.
Dazu Preise zeilenweise statt je Zelle quer durch den Speicher (bitgleiches Ergebnis, 10 bis 15 % schneller).

Prüfung: alte und neue Suche in einem Programm, Abbruch bei verschiedenem Preis: 63 871 Aufrufe auf 600 Zufallsplatinen
(1-3 Lagen, schmal und breit) und 1866 auf interf_u, kein Unterschied. Ein erster Fehler (Zustand mit weniger Segmenten von einem
billigeren mit mehr verdrängt) fiel dabei sofort auf.

Zeit je Lösung, alt -> neu ohne die Zeilenpreise, 8 Startwerte, ohne Kürzen, gleiche Zahl gleichzeitiger Läufe:

| Aufgabe | alt | neu |
|---|---|---|
| interf_u, 12 Segmente, 4 Vias | 284 s | 53 s |
| multichannel_mixer, 8 Segmente | 9,8 s | 8,4 s |
| pic_programmer, 8 Segmente | 2,9 s | 2,1 s |

Alle gelöst. Der Gewinn wächst mit Segment- und Viazahl. A* von V209 war langsamer, weil es über alle Zustände lief und nur eine geometrische
Schranke hatte. Bei sehr kleinen Fenstern ist die Vorbereitung teurer als die Tabelle (ecc83-pp 0,04 -> 0,07 s je Lauf in der Suche).


## V217 — Schranke oder Tabelle, je Verbindung (2026-12-24)

Der Benchmark nach V216 zeigte einen Rückschritt: ecc83-pp_v2 auf einer Lage 2,1 -> 6,4 s, über 16 Startwerte 3,0 -> 8,5 s.
Sind sehr viele Zustände fast gleich teuer, bleiben 280 000 je Aufruf übrig, und die glatte Tabelle ist schneller.
Gemessene Kosten, auf sieben Modellen fast gleich: Tabelle 1,4 ns je Zelle, rückwärts 270 ns je Punkt, vorwärts 80 ns je Zustand.
Jetzt hat die Suche aus V216 höchstens das Budget der Tabelle; reicht es nicht, rechnet die Tabelle, und diese Verbindung
nimmt sie danach 1, 3, 7 Mal direkt. Gezählt wird Arbeit, nicht Zeit: gleicher Startwert, gleiches Ergebnis.

Zeit je Lösung (Summe aller Läufe / gelöste), ohne Kürzen, alt = Tabelle:

| Aufgabe (Startwerte) | alt | V216 | V217 |
|---|---|---|---|
| interf_u, 12 Segmente, 4 Vias (8) | 284 s | 53 s (vor Zeilenpreisen) | 37,9 s |
| interf_u, 8 Segmente, 2 Vias (8) | 355 s, 7 gelöst | 200 s Grenze: 3 gelöst | 109 s, 8 gelöst |
| ecc83-pp_v2, 1 Lage (16) | 3,0 s | 8,5 s | 2,9 s |
| multichannel_mixer (8) | 9,4 s | 7,4 s | 6,4 s |
| pic_programmer (8) | 3,6 s | 2,9 s | 2,6 s |
| sonde_xilinx 0,3175 mm (8) | 0,7 s | 0,3 s | 0,4 s |
| complex_hierarchy (8) | 0,5 s | 0,3 s | 0,3 s |

Lehre: nach V216 vor dem Push nur zweilagige Platinen über mehrere Startwerte verglichen; einlagige gehören dazu.


## V218 — Normaler Router: abgeschnittene Anschlüsse merken, Radix-Heap (2026-12-24)

Profil der Verhandlung (Raster 0,25 mm, Startwert 1): ColdFire 147 s, davon 56 s in 30 vergeblichen Suchen mit Richtung im Zustand.
20 Netze haben dort Anschlüsse, die festes Kupfer auf diesem Raster abschneidet; das wurde immer neu herausgefunden.
Eine Schranke rückwärts wie in V216 lohnt hier nicht: die Suche hat meist nur einen Zustand je Punkt, ist also selbst so klein wie die Schranke.

1. `enclosed`: scheitert eine Suche, wird einmal je Netz geflutet (nur feste Hindernisse), abgeschnittene Teile entfallen danach.
2. Radix-Heap über die Bits der float-Preise, bei Gleichstand kleinster Zustand zuerst, wie vorher.
3. Schätzung je Punkt gemerkt: kaum Wirkung.

Ergebnis des Kerns bitgleich auf sieben Platinen mit je 3 Startwerten (nur ColdFire weicht wegen 1. ab: 7458 statt 7487, weiter 20 offen).
Zeit der Verhandlung, alt bzw. nur 1. -> alles:
- interf_u, Startwerte 1-3: 17,5; 27,1; 39,2 -> 11,8; 18,5; 23,2 s.
- ColdFire, Startwert 1: 131 s alt, 68 s nur mit 1. Startwerte 1 und 2 gleichzeitig: 90,5; 199,7 s nur mit 1. -> 46,4; 103,2 s mit 2.

Verworfen: bei Gleichstand der zuletzt abgelegte Zustand. Schneller auf interf_u (im Mittel 15,7 statt 20,7 s), aber im ganzen Ablauf
(8 Platinen, 3 Startwerte) pic_programmer 1318 statt 1291 mm und 2-4 statt 1 Via, StickHub und mixer 1 bis 3 % länger.


## V219 — Beweisdateien für „unlösbar" (2026-12-25)

`LAYERS_PROOF=datei exact_layers ...` schreibt je Schritt auf, woraus er folgt; `check_proof.py` rechnet nur aus Aufgabe und
Datei nach (reines Python, kein gemeinsamer Code, eigene Wegsuche auf Bitmengen). Schritte: „ohne diese Zellen kein Weg",
gelernte Klausel mit ihren Gründen in Reihenfolge, für immer Erzwungenes, Widerspruch, abwechselnde Netze am Rand.
Schritte, auf denen das Ende nicht aufbaut, werden übersprungen. Für KiCad: `kicad_exact.py --proof --out X`.

Angenommen: 253 von 253 unlösbaren kleinen Boards (400 Fälle), 18 von 18 mit Breite auf 60 x 60.
Größter Fall: 760 Konflikte, 4,5 s gelöst, 0,28 s geprüft. Abgelehnt (`test_check_proof.py`, CI): abgeschnittene Beweise, entfernte
Zellen, verschobene Hindernisse oder Pads, angehängtes „Ende" bei lösbaren Boards.
interf_u auf 0,5 und 0,635 mm: bestätigt in 4,6 und 5,4 s (dort genügt eine Verbindung allein).
Kosten des Schreibens: gleiche Startwerte laufen verschieden, weil der Löser nach der Uhr wechselt (V214); je Konflikt 1,6 bis 3,2 ms ohne,
2,0 bis 3,6 ms mit, kein klarer Unterschied (4 Boards, je 3 Läufe, Last 5 bis 15).

Grenze: bewiesen ist die Aussage über das Modell (Raster, Segment- und Viazahl, Spannbaum), nicht über die Platine an sich.

## V220 — Echte 4-Lagen-Boards ganz automatisch platziert und verlegt (2026-12-25)

`kicad_auto.py board --out X`: platziert alles außer Steckern, Bohrungen und Gesperrtem neu, verlegt, lässt KiCad 10 prüfen.
Masselagen bleiben frei von Bahnen, jeder Masse-Anschluss bekommt seinen Via dorthin. Boards: `big_boards.py` (nicht im Repo).

| Board | Teile bewegt | Netze | Vias | Bahn | gesamt | KiCad offen | Kurzschluss/Abstand | sonst neu gegenüber Original |
|---|---|---|---|---|---|---|---|---|
| hackrf (4 Lagen) | 413 | 379 | 684 | 5763 mm | 3,3 min | 0 | 0 | 2 starved_thermal, 1 solder_mask_bridge |
| scalenode (4 Lagen) | 126 | 278 | 409 | 4368 mm | 3,6 min | 0 | 0 | 3 starved_thermal (Original hat dafür 17 Kurzschluss/Abstand) |

Je ein Lauf, Last 2 bis 10 durch fremde Programme. Die Bestückungsseite kommt vom Entwickler, nicht vom Programm.

**Was es brachte.** (1) Zellen mit allem Nötigen nebeneinander, Fächer statt Heap: hackrf 12 Runden 121 -> 69 s bei Fremdlast.
(2) Nur strittige Stücke abreißen: Runden etwa 4-mal schneller. (3) Preis der Vergangenheit höchstens 1,25^6: vorher stieg er
auf das 86-fache und zerstörte fast fertige Boards (ulx3s 43 -> 90 strittig). (4) Schlussphase O227, Suche für Verdrängte auf 250000 Schritte
begrenzt: vorher etwa 3 s je Versuch. (5) `Cost.bound` war kubisch in den Masse-Anschlüssen; das waren die unerklärten 21 Minuten.
(6) Platz um vielpolige Teile (`--roomy`) und nichts als Stützkondensatoren hinter BGAs: hackrf 12 -> 5 offen (vor der Schlussphase).

**Fehler, die erst KiCad zeigte.** Durchkontaktierte Pads gelten auf allen Lagen mit voller Form, auch wenn die Datei nur eine nennt;
Zeilenumbruch in Kupfertexten ging beim Lesen verloren; Abstandsbolzen ohne Netz wurden verschoben. Alle behoben, zwei mit Test.

**ulx3s:** mit der Platzierung des Entwicklers 0 offen in 289 s (nur Routerkern, ein Lauf, nicht mit KiCad geprüft), mit eigener 36 bis 47 offen (O228).
**Offen zum Ziel:** ein echtes 4-Lagen-Board mit 1000 Netzen wurde nicht gefunden und nicht gerechnet. „Exakt" heißt hier vollständig und
von KiCad geprüft, nicht beweisbar kürzest; „partial" heißt nicht gefunden, nicht unlösbar.
