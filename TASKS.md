# TASKS.md — z3route

Offene Punkte, priorisiert. Erledigtes steht in `BENCH_POLY.md` / `RESULTS.md`.
Die übergreifenden nächsten Arbeitsstränge (Beschleunigung + Parallelisierung,
Bauteilrotation, Polygon-Spur, Trace-Verzweigungen) stehen mit Scope und
Akzeptanzkriterien in `ROADMAP.md`.

## Langfristige Workstreams (Details: `ROADMAP.md`)

- [>] **R-A** — allgemein & exakt weiter beschleunigen, inkl.
  Parallelisierungsmöglichkeiten recherchieren, entwickeln, prüfen.
  *(R-A1–A3 erledigt: Cap32-Median 1,76× auf stm32 T30 n5; R-A4: fanout6_n32
  mit STP-P `--encoding-groups` + Modell-Dump verifiziert gelöst (34,932 s,
  `verify_ok=True`); stm32 T30 n8 weiter blockiert (8/16 Jobs 240–300 s
  `unknown`), externer Solver/Encoder nötig. Zusatz-GOAL: allgemeines
  exaktes Routing ≥ Faktor 100 schneller als Ausgangsmodell.)*
- [x] **R-E** — echte Entflechtungs-Instanzen (permutierte Anschlüsse,
  Derangement/Kreuzungen) modellieren, exakt lösen/verifizieren, Demos bauen.
  *(crossing T=2/4, shuffle T=3–7 (bis 82,022 s), tangle T=3/4 (0,721 s/
  5,026 s) alle sat/`verify_ok=True` mit Demos; V44–V78. Faktor-100-Ziel
  separat in O69 offen.)*
- [>] **R-F** — Skalierung auf tausende Netze (heuristische Grid-Router-Spur,
  kein exakter Ersatz): Prototyp `experiments/grid_router.py`, Bus 2000 Netze
  7,21 s `verify_ok=True`; Rip-up/Reroute und Multi-Layer-Qualität offen.
- [x] **R-B** — Bauteile in 90°-Schritten drehbar (Platzierungs-Freiheitsgrad)
- [x] **R-C** — polygonbasiertes Routing als Parallelspur zum Trace-Ansatz
  (geschlossene Schleife mit Trace-Rand; verzweigte Netze = ein Polygon)
- [x] **R-D** — Verzweigungen im Trace-Ansatz (Junction/Zweige,
  Cross-Netz-Kollisionen über alle Zweigsegmente)

## Offen

### P1 — Mindestbreite/Clearance als Constraint
Die Hälse liegen currently bei exakt 1,0 oder √2 (Rasterabstände) — der Solver
nimmt das Minimum, weil Breite nur *gemessen* wird. Als Constraint ausdrücken
(jeder Konturpunkt ≥ w_min von jedem nicht-adjazenten Kantenstück entfernt) und
messen, was es kostet. Das ist der Punkt, der die Ergebnisse DRC-tauglich macht.

### P2 — Zweistufige Hierarchie (Stefans Idee, richtig eingesetzt)
Kanäle als *Verfeinerung* nach einer freien Route, nicht als Vorgabe:
1. freie Route (unkanalisiert, langsam aber formfrei)
2. aus dem Modell Kanäle ableiten, Verfeinerung/Optimierung im Kanal
Nicht: Kanäle von Anfang an vorgeben (Formfreiheit weg — Stefan-Korrektur).

### P3 — Suite-Grün als Abschluss
`python -m unittest test_polyroute.py` komplett durchlaufen lassen (zuletzt
Prädikate/Builder/Verifier grün, Modell-Tests unter Last in Timeouts gelaufen).
Danach Commit der offenen Änderungen (polyroute.py, test_polyroute.py,
check_bus1.py, probe_speed.py, make_gallery.py, run_features_par.py,
solve_one.py, plot_bench.py, Doku).

### P4 — pour_island lösen
Signal in der Insel der Massefläche: >1200 s Timeout. Härtester Fall, weil zwei
Konturen stärkstmöglich gekoppelt sind (Signal lebt in der Insel). Ideen:
Inselgröße vorgeben, Aufteilungsheuristic, oder erst grob (Signal route) dann
Massefläche drumherum.

### P5 — n_seg pro Netz statt global
Der Kanal-/Bus-Fall will 8 Kanten, der Abzweig 18. Globales n_seg zwingt beide
auf denselben Wert. Per-Netz-Segmentzahlen machen die Formel kleiner.

### P6 — layers_via / weitere Feature-Cases abschließen
`layers_via` läuft (Stand: >580 s); `pour_cutout` >900 s. Beide sollen wie die
anderen Fälle verifizierte Artefakte + Bild liefern.

## Erledigt (Referenz)

- Polygon-Modell mit Pads innen, Inseln, Layer, Vias, Pin-Tausch, Gruppierung
- exaktes Separating-Axis-Prädikat (multiplikationsfrei, 16,4 Mio Paare geprüft)
- Pad-Ring nur gegen eigenes Kupfer (Pitch-2-UNSAT-Bug)
- adaptive Bitbreite (8→16 bei y>127, Überlauf-Bug)
- Symmetriebruch (Rotation), Assert-pro-Constraint-Emission
- Pin-Selektor-Breite (Out-of-Range-Bug)
- 18 Netze verifiziert geroutet: 1435 s frei, 42/19/21 s mit Kanälen
- Verifier mit Pad-Abdeckung, Hals, Fläche; Galerie, Charts, Doku
- AGENTS.md/SPEC.md/DESIGN.md/TASKS.md (dieses Set)

## Bewusst nicht geplant

- Thermische Reliefs, Lötstopp-Maske, Bohrregeln, Impedanz
- Neuro/GNN-Solver (siehe Skill: nur auf Spielzeuginstanzen brauchbar)
- Kanäle als Standard-Ansatz (Formfreiheit geht verloren — Stefan-Korrektur)
