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
  exaktes Routing ≥ Faktor 100 schneller als Ausgangsmodell: bus6_n8 3294×
  erreicht, echte Entflechtung shuffle3_n8 7,48×/shuffle3_n12 6,39×; **Blocker**:
  stm32 T30 n8 externer Encoder, shuffle/tangle-Faktor-100 offen.)*
- [x] **R-E** — echte Entflechtungs-Instanzen (permutierte Anschlüsse,
  Derangement/Kreuzungen) modellieren, exakt lösen/verifizieren, Demos bauen.
  *(crossing T=2/4, shuffle T=3–7 (bis 82,022 s), tangle T=3/4 (0,721 s/
  5,026 s) alle sat/`verify_ok=True` mit Demos; V44–V78. Faktor-100-Ziel
  separat in O69 offen.)*
- [~] **R-F** — *(2026-12-22 von Stefan gestoppt)* Skalierung auf tausende Netze (heuristische Grid-Router-Spur,
  kein exakter Ersatz): `experiments/grid_router.py`, Flat-Array-A*,
  Rip-up/Reroute, Layer/Vias, Demo `demo_grid_router.py`. Belege: Bus 1000
  0,287 s, Bus 5000 54,5 s (vor Flat-Array), Bus 10000 2,808 s,
  Bus 20000 5,530 s alle `verify_ok=True`; random 500/4L 25,2 s,
  random 700/4L 58,3 s, random 850/4L **108,76 s**, random 1000/6L
  109,2 s; **Blocker**: random 860/4L >135 s (nur 857/860), random
  1000/4L >300 s Timeout, Via-/Qualitätsvergleich fehlt; Tests
  `test_grid_router` 7/7.
- [x] **R-B** — Bauteile in 90°-Schritten drehbar (Platzierungs-Freiheitsgrad)
- [x] **R-C** — polygonbasiertes Routing als Parallelspur zum Trace-Ansatz
  (geschlossene Schleife mit Trace-Rand; verzweigte Netze = ein Polygon)
  *(bus10_s8 37,763 s, bus12_s8 68,287 s, bus14_s8 105,195 s verifiziert;
  bus16_s8 >250 s Timeout; bus5_s10 99,805 s; bus1_s42 4,216 s
  (Segmentrekord); V102–V106, V130, V141.)*
- [x] **R-D** — Verzweigungen im Trace-Ansatz (Junction/Zweige,
  Cross-Netz-Kollisionen über alle Zweigsegmente)
- [>] **R-G** — Isolationsrouting als Dual-Partition (Stefan-Idee):
  nur Trennung zwischen Netzen routen, Polygone grenzen an. Prototypen
  `isolation_proto.py` (Zellen) und `isolation_45_proto.py` (45°-Dreiecke,
  optional `--clearance`, `--no-pinch`, `--tactic`); `shuffle4` 12×10
  11,283 s, `shuffle3_45` 7,497 s, `shuffle3_45 --no-pinch` 1,966 s,
  `shuffle3_big --clearance` 58,499 s, alle verifiziert; Tests 9/9+3/3.
  **Blocker:** freie Konturen/SA9-Kopplung nicht implementiert,
  `shuffle3_big --no-pinch` >65 s Timeout, `shuffle4_45 --no-pinch` >65 s,
  kein Geschwindigkeitsvorteil gemessen.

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
*(2026-12-22 erledigt: 47/47 unittest-Tests parallel grün, V99/O116;
team_cnf_pp-Skripte 0/500 und 0/300 Mismatches.)*

### P4 — pour_island lösen
Signal in der Insel der Massefläche: >1200 s Timeout. Härtester Fall, weil zwei
Konturen stärkstmöglich gekoppelt sind (Signal lebt in der Insel). Ideen:
Inselgröße vorgeben, Aufteilungsheuristic, oder erst grob (Signal route) dann
Massefläche drumherum.

### P5 — n_seg pro Netz statt global
*(2026-12-22 erledigt: `Problem(layout,[8,10])` sat/verifiziert in 1,491 s,
`verify_ok=True`; V127/O144.)*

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
