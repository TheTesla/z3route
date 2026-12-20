# z3route — Agenten-Notizen (keine instructive Datei, Referenz)

Projekt: SAT-basiertes PCB-Routing. Zwei Modellfamilien auf Stefans
45°-Trace-Geometrie: trace (Centerline-Baseline, `routehvd_stp.py`) und poly
(geschlossene Kupferkonturen, `polyroute.py`).

## Wo was steht

* `SPEC.md` — Modell-Spezifikation: Geometrie, Constraints, Prädikate, Verifier,
  Instanzen, Ausdrückbarkeitsgrenzen
* `SA9_ERKLAERUNG.md` — bebilderte, geometrische und intuitive SA9-Erklärung
  (4 Projektionen/Separating-Axis, Original ableiten, Beispiele, 9-Bit-Überlauf,
  Quellen); Bilder unter `sa9_figures/`
* `DIALOG.md` — kuratierter Dialog-Export dieser Session (Nutzer- und
  Assistentenbeiträge; Tool-/Code-/Systemmeldungen ausgelassen)
* `blinker_placement_demo.ipynb` — Blinker-Schaltung (Q1/Q2 SOT-23,
  R1–R4/C1/C2/D1/D2 0805) mit Platzierung + Routing in einer gemeinsamen
  SMT-Formel; Default 2 Segmente/Zweig, ~12 s, verifiziert
* `routehvd_o40_demo.ipynb` — interaktiver O40-Demonstrator (nur z3-freier
  SMT2-Writer + Bitwuzla): Familie (`stm32`/`bus`/`diagbus`/`fanout`),
  1–30 Netze, 1–20 Segmente, Timeout; Default: echte 30-Netz-STM32-Platine
  (U1 STM32F103C8-Breakout, U2 LDO, Y1 Quarz, SW1, J1–J4, LEDs/Taster, A0–A5),
  30 Netze / 2 Segmente, Live-Solve + Verifikation + Plot
* `routehvd_demo.ipynb` — lauffähiger Centerline-Optimierungs-Demonstrator:
  allgemeine/exakte Wege (Original, SA9, Kissat auf SA9-CNF) live mit
  Verifikation, Plots, CNF-Größen, SA9-Geometrietest und Vergleichstabelle
  (channel/seq klar als Topologie-/Heuristik-Trick gekennzeichnet)
* `REFERENCES.md` — Quellen zu SA9/Kollision, SAT-Routing, Zerlegung, Solvern
* `experiments/README.md` — Benchmarks (bus/diagbus/fanout), Modi, Nutzung;
  Code `experiments/centerline_lib.py`, `run_board.py`,
  `run_bitwuzla_lazy.py`; Tests `test_centerline.py`; Rohdaten `results/runs/`
* `DESIGN.md` — Architektur-Entscheidungen mit Begründungen (zwei Backends,
  Separating-Axis statt Core, Pad-Ring-Semantik, adaptive Bitbreite, Kanäle als
  Schranke)
* `TASKS.md` — offene Punkte priorisiert (P1 Mindestbreite, P2 Hierarchie,
  P3 Suite-Grün, P4 pour_island, …)
* `BENCH_POLY.md` / `RESULTS.md` — Messwerte und geroutete Beispiele mit Bildern
* `POLYROUTE.md` — ältere Gesamt-Doku (Modell + Kosten + Nutzung)
* `AGENTS.md` — Projektkontext für KI-Agenten: Design-Paradigmen der
  Centerline-Referenz, Review-Befunde, harte Regeln
* `AGENT_RULES.md` — lebende Arbeitsregeln (Messhygiene, Selbst-Review,
  Methoden-Historie); wird von `AGENTS.md` §8 als Pflichtlektüre genannt
* `LABORBUCH.md` — Messprotokoll (Annahme → Begründung → Versuch → Beobachtung
  → Auswertung → Conclusion) aller Versuche
* `ROADMAP.md` — weitere Ziele/Workstreams R-A..R-D (allgemeine exakte
  Beschleunigung + Parallelisierung, 90°-Bauteilrotation, Polygon-Spur,
  Trace-Verzweigungen) mit Scope, offenen Fragen und Akzeptanzkriterien
* `OPTIMIERUNGEN.md` — Todo-/Ideen-Tracker der Geschwindigkeitsoptimierung
* `HIGHLIGHTS.md` — signifikante Verbesserungen mit Begründung

## Hart gelernte Regeln (nicht wieder anfassen)

1. Jedes SAT wird von `verify()` nachgeprüft (unabhängiger Code); ohne grünen
   Recheck zählt es nicht.
2. Keine Multiplikation in Prädikaten; Segmenttest = Separating-Axis
   (x, y, x+y, x−y), Touching = Kollision. `check_collision_core` ist für
   nulldicke Segmente inexakt — nicht wiederverwenden.
3. Bitbreite: signed 8 Bit reicht bis 127. „UNSAT in 0,1 s" → zuerst Overflow
   prüfen (`_effective_W` wählt 16 Bit automatisch).
4. `net_boxes` wird im Problem-Konstruktor gesetzt, nicht nach dem Build.
5. Solver-Timeout ≠ UNSAT (18 Netze seg 12: >600 s Timeout, dann SAT ~586 s).
   z3 liefert unter Last `unknown`.
6. Kanäle sind eine Schranke/Benchmark-Obergrenze, kein Routing-Ergebnis
   (im Kanal entsteht effektiv ein Rechteck mit Fase — Stefan-Korrektur).
7. Stale-SMT2-Files in /tmp haben alte Bitbreiten — vor Diagnose frisch bauen.
8. Benchmarks parallel (Stefan will das), aber als cross-contaminated kennzeichnen;
   Build/Solve getrennt messen.
9. Pad-Pitch ≥ 3 pro Ring-Einheit; Fan-out mit gemeinsamer Chip-Kante ist ab
   3 Netzen UNSAT (Modellklassen-Limit, drei Solver bestätigen).
10. Pin-Selektoren: Breite (n−1).bit_length(), min 1 Bit.

## Umgebung

* `source ~/.venv-default/bin/activate` — z3 4.16, matplotlib, numpy
* STP `~/tools/stp-inst/bin/stp`; Kissat `~/tools/kissat/kissat` (kein Modell);
  Bitwuzla via `python bench_polyroute.py --bz FILE`
* 16 Threads, 38 GB; Solver single-threaded → Worker ≤ 12
* Skill `sat-pcb-routing` (STP-Build-Rezepte, Messhistorie)

## Typischer Workflow

1. Instanz in `instances.py` anlegen → `python instances.py /tmp/inst`
2. `python probe_speed.py --layout bus --nets 5 --seg 8 --net_boxes -1` oder
   `python solve_one.py <case>` — SAT landet verifiziert in `results/`
3. `python plot_poly.py layout results/<case>.json results/<case>.model out.svg`
   → Bild ansehen (Stefan erkennt Formfehler am Bild)
4. Geometrie-Änderung → Brute-Force/Integer-Semantik-Test gegen exakte Geometrie,
   dann `python -m unittest test_polyroute.py`
5. Messwerte → `BENCH_POLY.md`; nichts behaupten, was nicht in einer Tabelle steht
