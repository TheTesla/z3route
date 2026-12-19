# DESIGN.md — z3route

Architektur-Entscheidungen und warum sie so getroffen wurden. Ergänzt
`SPEC.md` (Was) um das Warum.

## 1. Zwei Formular-Backends, eine Geometrie

`polyroute.py` spricht eine kleine Term-DSL (`_Builder`), die zwei Backends
füttert:

* `Z3Builder` — erzeugt z3-Terme (lesbar, für Tests und Gegenproben)
* `TextBuilder` — schreibt SMT-LIB2 direkt (schnell; 18 Netze × 8 Kanten in 4 s
  statt ~17 min über z3-Sexpr)

Die Geometrie (Prädikate, Constraints) existiert genau einmal. Jede Änderung an
der Geometrie gilt automatisch für beide Backends; der Backend-Vergleich ist ein
Unit-Test.

**Warum Text?** Der z3-Sexpr-Build war bei 18 Netzen die dominierende Kostenstelle
(~17 min). Der Text-Backend-Build liegt bei Sekunden. Der Solver (STP) liest
SMT-LIB2 ohnehin.

**Warum die DSL statt zwei Implementierungen?** Weil bei zwei Implementierungen
die Geometrie driftet. Der Fehler „`net_boxes` wurde nach dem Build gesetzt"
war genau so ein Drift-Symptom.

## 2. Separating-Axis statt Stefans Core

Stefans `check_collision_core` (Rotation per Bit-Tricks + 64-Fall-Matrix) ist für
Centerlines korrekt genug, für Konturen aber inexakt: nulldicke Segmente
(`l = 0`) und der Fall „zwei Segmente starten am selben Punkt in
Gegenrichtung" wurden als frei gemeldet (21 % Fehlpaarungen im Brute-Force).
Für die Kontur ist Selbstberührung aber der Kernfall.

Ersetzt durch Separating-Axis auf x, y, x+y, x−y: multiplikationsfrei, exakt
(lattice Richtungen, Touching trennt nicht), 5,3× weniger Klauseln pro Paar.
Falsifikationssuche auf 16,4 Mio Paaren: 0 Fehler.

**Lektion:** „multiplication-free" war Stefanursprünglich ein
Performance-Argument; hier wird es zum Korrektheitsargument — Multiplikation
wäre erlaubt gewesen, aber die Axis-Form ist beides.

## 3. Der Pad-Ring und der Fremdkupfer-Test

Pads müssen strikt innen liegen. Ein Punkt allein reicht nicht (Kante kann
durchlaufen), also Zentrum + 8 Ringpunkte bei r+1.

**Fehler, der kostete:** denselben 9-Punkt-Test gegen *fremdes* Kupfer zu
stellen. Bei Pitch 2 liegt der Ringpunkt eines Pads im Gitterpunkt zwischen
beiden Netzen → beide Netze beanspruchen ihn → UNSAT in 0,1 s, und die ganze
18-Netz-Familie war „unlösbar". Fix: Ring nur gegen das eigene Kupfer, Zentrum
auch gegen fremdes.

**Lektion:** Die 9 Punkte sind die *Definition* von „Pad wird von Kupfer
getragen", nicht von „Pad-Exklusivität". Exklusivität ist ein Punkt-Test.

## 4. Adaptive Bitbreite

Koordinaten laufen signed BitVec. 8 Bit reichen bis 127; das 18-Netz-Board mit
Kanälen braucht y bis 139 → Überlauf, das Bitmuster kippt, Kanalbedingungen
werden leer, UNSAT in 0,1 s.

Fix: `Problem._effective_W()` wählt die kleinste Breite, die Board + Margin
deckt (hier 16). Die Builder bekommen W0 mit; der Verifier bekommt W als
Parameter (`sgn8(v, W)`).

**Lektion:** „UNSAT in Sekunden" ist fast nie ein Solver-Ergebnis, sondern ein
Formel-Bug. Erst Bitbreite/Deklarationen im SMT2-File prüfen, dann reden.

## 5. Kanäle und Gruppen — Hierarchie, nicht Ersatz

Stefans Gruppierungsidee („Polygone in übergeordneten Polygonen") auf zwei
Stufen umgesetzt:

* `groups` + `group_boxes`: Gruppenbox, Mitglieder bleiben drin; paare Checks
  nur innerhalb + gegen andere Gruppen-Boxen.
* `net_boxes`: ein Kasten pro Netz — der Grenzfall, bei dem *alle*
  Netze-fremd-Checks entfallen (18 Netze: 9792 Checks weg).

Sound-Bedingung in beiden Fällen: Boxen disjunkt, sonst werden die Checks
behalten bzw. ValueError. Kein „Trust me".

**Stefans Korrektur (wichtig):** Im Kanal mit 8 Kanten zeichnet der Solver
effektiv ein Rechteck mit Fase — die Formfreiheit ist weg. Kanäle sind daher
eine *Schranke* (Benchmark-Obergrenze, hierarchische Zerlegung nach einer
freien Route), kein Routing-Ergebnis. Die unkanelierten Läufe sind die ehrlichen.

## 6. Verifier statt Trust

`verify()` teilt keinen Code mit der Formel: closure via Schrittsumme,
Knickgesetz, exakte Integer-Orientierung für Schnitte, `Fraction`-PNPOLY für
Pads, Vollrasterung für Pad-Abdeckung. Ein SAT gilt nur mit grünem Recheck.

**Wofür das sich bezahlt hat** (jeder dieser Fälle wäre sonst als Erfolg
gezählt worden): Free-Vertex-Modell 100× „schneller" (SAT bewies nichts),
inexakter Core, Stale-SMT2 mit alter Bitbreite, „UNSAT" bei 18 Netzen.

## 7. Solver-Strategie

STP ist auf dieser Formelfamilie der beste Einzel-Solver (Kissat nur Status,
kein Modell; Bitwuzla gleichauf mit STP auf SMT2; z3 am langsamsten).
Parallele Läufe sind erlaubt (Stefans Vorgabe), aber coarse — Zahlen werden als
cross-contaminated markiert. Portfolio über Instanzen statt Threads pro
Instanz: die Solver sind single-threaded, und 16 Threads sind sonst verschenkt.

## 8. Benchmarks als Datenfluss

Jeder Lauf schreibt ein JSON pro Fall (`results/runs/*.json`), Build- und
Solve-Zeit getrennt, SAT nur mit `verified=true` admissible. Aggregation
(`bench_polyroute.py agg`) und Matplotlib-Charts (`plot_bench.py`) lesen nur
diese JSONs — keine Handzahlen in Diagrammen. `BENCH_POLY.md` referenziert
Messwerte, behauptet nichts Ungemessenes.

## 9. Offene Architektur-Punkte

* Mindestbreite/Clearance als Constraint (neck ist bisher Messwert)
* zweistufige Hierarchie: freie Route → Kanalrefinement (der Kanal als
  *Verfeinerung* einer bereits gerouteten Topologie, nicht als Vorgabe)
* n_seg pro Netz statt global
* Pin-Klassen über mehrere Klassen hinweg (n-1-Bit-Selektoren sind da, die
  Kombinatorik ist offen)
