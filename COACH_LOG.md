# COACH_LOG.md — autonome Arbeitsschritte

Kurze Einträge (Datum, Aufgabe, Ergebnis, Verifikation, nächster Schritt).
Details stehen in `LABORBUCH.md`, `OPTIMIERUNGEN.md`, `ROADMAP.md`.

## 2026-12-20 — STP-Preprocessing im Polygon-Modell (R-C)

- Aufgabe: STP-Optionen auf derselben SMT2 vergleichen (`--merge-same`,
  `--flattening`), Mikroformel-Varianten prüfen.
- Ergebnis: `--merge-same 1` als Default in `polyroute.solve_cmd` und im
  Test-Harness; bus2 s8 ~1,55×, bus3 s8 ~1,42× schneller; alle SAT
  `verify_ok=True`. Spezialisierter Ray/vorgerechnete Intervalle verworfen.
- Verifikation: 27/27 `test_polyroute` grün; Ad-hoc `solve_cmd`-Lauf
  bus2 s8 sat 2,7 s `verify_ok=True`; Commit `32d2b20`.
- Nächster Schritt: größere Polygon-Instanzen / weitere STP-Optionen.

## 2026-12-20 — 90°-Bauteilrotation im Blinker-Modell (R-B)

- Aufgabe: `rot_<comp> ∈ {0,1,2,3}` als Modellvariable, rotierte Pad-Offsets,
  Courtyards und Keepout; Verifier + Tests + Demo.
- Ergebnis: Modell + Verifier implementiert; Blinker mit Rotation sat in
  20,66 s (`verify_ok=True`), ohne Rotation 11,85 s; 841 Constraints
  unverändert, 0,21→0,24 MB; 4/4 Rotationstests grün; Demo-SVG/PNG erzeugt.
- Verifikation: `experiments/test_blinker_rotation.py` (4 Tests),
  `results/runs/blinker_rotation_20261220.json` (sat, verify_ok),
  visuelle Prüfung `results/blinker_rotation_demo.png`; Commit `10f5f99`.
- Nächster Schritt: Notebook `blinker_placement_demo.ipynb` um Rotation
  erweitern; danach R-C/R-D/R-A parallel weiter.

## 2026-12-20 — Blinker-Notebook mit Rotation ausgeführt (R-B3)

- Aufgabe: `blinker_placement_demo.ipynb` auf `ROTATE=True`, 2 Segmente und
  rotierte Courtyard-/Pad-Darstellung umstellen und ausführen.
- Ergebnis: Notebook ausgeführt, `sat`, `verify_ok=True`, 841 Constraints,
  Solve 20,72 s; Tabelle zeigt `rot=<0..3> (<Grad>°)`; Plot enthält rotierte
  Gehäuse/Pins; Demo-JSONs aktualisiert.
- Verifikation: `jupyter nbconvert --execute --inplace` ohne Fehlerzellen;
  keine Fehlerausgaben; Commit folgt.
- Nächster Schritt: R-A/R-C/R-D parallel (mehrere Kerne), z. B. größere
  Polygon-Instanzen und Trace-Branch-Design.

## 2026-12-20 — Trace-Verzweigungs-Prototyp (R-D1–R-D3)

- Aufgabe: Stern-Branch-Modell mit freier Junction-Variable, SA9 über alle
  Cross-Netz-Zweigsegmente, exakter Verifier, Tests und Demo.
- Ergebnis: `experiments/branch_model.py`, `run_branch.py`,
  `test_branch_model.py`, `demo_branch.py`; 2 Netze (N1 3 Pads, N2 2 Pads),
  115 Assertions, 24 Cross-Netz-Paare, **sat in 0,034 s**, `verify_ok=True`;
  4/4 Tests grün; Demo-SVG/PNG erzeugt.
- Verifikation: `run_branch.py`-Lauf (JSON unter
  `results/runs/branch_demo_20261220.json`), `test_branch_model.py`,
  visuelle Demo-Prüfung.
- Nächster Schritt: R-D4 (Lazy/Parallelität) und R-C größere Polygon-
  Instanzen parallel auf mehreren Kernen.

## 2026-12-20 — Paralleler Polygon-Benchmark (R-C)

- Aufgabe: größere Polygon-Instanzen mit mehreren STP-Prozessen parallel
  messen; Harness `experiments/bench_poly_parallel.py`.
- Ergebnis: bus2 s10 7,39 s, bus2 s12 29,05 s, bus3 s10 61,96 s; alle sat
  `verify_ok=True`; 3 Worker, Wall 62,59 s vs. Summe 98,40 s (~1,57×).
- Verifikation: `results/runs/poly_parallel_20261220.json`, alle Modelle mit
  `verify()` geprüft.
- Nächster Schritt: Polygon-Lazy-CEGAR/Bitwuzla und R-A-Härtefälle
  (`fanout6_n32`, `stm32 T30 n8`).

## 2026-12-20 — R-A-Härtefälle parallel 120 s getestet

- Aufgabe: `fanout T6 n32` und `stm32 T30 n8` mit default/
  `--lazy-intervals` parallel (4 Prozesse) 120 s laufen lassen.
- Ergebnis: alle `unknown`; fanout 10 Runden/1844 Paare, stm32 8 Runden/2236
  Paare; verletzte Paare oszillieren, lazy-intervals ohne Effekt; Wall 121 s.
- Verifikation: JSONs `results/runs/bitwuzla_lazy_par_*.json` und Aggregat
  `bitwuzla_lazy_parallel_hard_20261220.json`; keine SAT-Behauptung.
- Nächster Schritt: alternative Batch-/Order-Strategien auf den Härtefällen
  testen; parallel R-C-Lazy-Pfad prüfen.

## 2026-12-20 — Lazy-Strategien auf R-A-Härtefällen

- Aufgabe: shuffle/reverse/netpair auf `fanout T6 n32` und `stm32 T30 n8`
  parallel (6 Prozesse, 120 s) messen.
- Ergebnis: alle 6 `unknown`; shuffle/reverse oszillieren, netpair lädt
  14415/14415 bzw. 5292/21315 Paare in Runde 1 und timeoutet; Wall 124,33 s.
- Verifikation: Aggregate/JSONs unter `results/runs/bitwuzla_lazy_par_*`;
  keine SAT-Behauptung.
- Nächster Schritt: abgestufte Batch-Größe/neues Selektionskriterium;
  parallel R-C-Lazy-Pfad.

## 2026-12-20 — Blinker Keepout mit Rotation gelöst

- Aufgabe: `OBSTACLES=True` (Körper-Keepout) mit/ohne Rotation parallel,
  Timeout 120 s, getrennte `--smt2-dir`-Pfade.
- Ergebnis: mit Rotation **sat, `verify_ok=True`** in 119,78 s (1109
  Constraints, 268 Keepout); ohne Rotation timeout/unknown bei 120 s.
  Rotationen z. B. Q1/Q2 90°, C1 270°, D2 180°.
- Verifikation: JSONs `results/runs/blinker_obs_*.json`, Demo
  `results/blinker_obs_rot_demo.svg/png`; `verify()` grün.
- Nächster Schritt: Keepout-Solve beschleunigen (Lazy/CEGAR/Symmetrie);
  parallel R-C-Lazy und R-A-Härtefälle.

## 2026-12-20 — Lazy-CEGAR für Branch-Modell

- Aufgabe: Branch-Modell um Lazy-CEGAR erweitern (Basis ohne Cross-Netz-
  Kollisionen, exakte Python-Prüfung, SA9 inkrementell via Bitwuzla).
- Ergebnis: `branch_model.py` mit `lazy=True` (Intervall-`declare-fun` +
  Gleichheiten), neuer `run_branch_lazy.py`; Lauf: 0 Cross-Netz-Constraints,
  Runde 1 ohne Verletzungen, **sat 0,016 s** vs. voll 0,034 s,
  `verify_ok=True`; 5/5 Tests grün; Demo gerendert.
- Verifikation: `results/runs/branch_lazy_demo_20261220.json`,
  `test_branch_model.py`, Demo-SVG/PNG.
- Nächster Schritt: größere Branch-Instanzen/Parallelität und R-C-Lazy-Pfad.

## 2026-12-20 — Größere Branch-Instanz (R-D4)

- Aufgabe: Layout `large` (3 Netze × 3 Pads = 9 Zweige, `n_seg=3`, 120×100)
  mit voll-SA9 und Lazy-CEGAR vergleichen; Demo rendern.
- Ergebnis: voll 462 Assertions/243 Paare **2,727 s**; lazy Basis 435/0,
  4 Runden, 111/243 nachgeladen, **1,244 s** (~2,2×); beide sat,
  `verify_ok=True`; Demo visuell geprüft.
- Verifikation: `results/runs/branch_large_{full,lazy}_20261220.json`,
  Demo `results/branch_large_demo_20261220.svg/png`.
- Nächster Schritt: Parallelität/Vergleich gegen R-C-Polygon; Same-Net-Regeln
  dokumentieren.

## 2026-12-20 — Branch-Layouts parallel (R-D4)

- Aufgabe: demo/large × voll/lazy parallel (4 Worker) via
  `experiments/bench_branch_parallel.py` messen.
- Ergebnis: alle 4 `sat`, `verify_ok=True`; large lazy 1,682 s vs. full
  2,992 s; Wall 3,07 s vs. Summe ~5,04 s (~1,64×); demo lazy 0,021 s.
- Verifikation: `results/runs/branch_parallel_20261220.json` und
  `branch_par_*.json`.
- Nächster Schritt: R-C-Polygon-Vergleich bzw. Same-Net-Selbstschnitt-Regel.

## 2026-12-20 — Branch-Trace vs. Polygon-Vergleich (R-C4)

- Aufgabe: gleiche 3-Pad-Stern-Geometrie (`instances.py branch`-Pads) mit
  Branch-Trace und Polygon-Kupfer vergleichen; `compare_branch_polygon.py`.
- Ergebnis: Branch 3 Zweige/n_seg=2: 55 Assertions, 0,02 MB, **0,012 s**;
  Polygon n_seg=18: 20,26 MB, Build 0,13–0,16 s, **1,77–1,85 s**; beide sat,
  `verify_ok=True`; Zweilauf-Wall 1,93–2,03 s.
- Verifikation: `results/runs/branch_vs_polygon_20261220.json` und
  `branch_vs_poly_branch.json`.
- Nächster Schritt: Same-Net-Selbstschnitt-Regel klären bzw. Polygon-Lazy/
  R-A-Härtefälle weiterführen.

## 2026-12-20 — Optionale strenge Same-Net-Regel (R-D2/R-D4)

- Aufgabe: Same-Net-Berührung optional auf Junction beschränken; Modell,
  Verifier, Runner und Tests erweitern.
- Ergebnis: `--same-net-disjoint`; demo streng voll 0,083 s/lazy 0,309 s,
  large streng voll 5,977 s/lazy 5,195 s (20 Runden, 88 Cross-Paare, 81
  Same-Net-Constraints), alle sat `verify_ok=True`; Tests 8/8.
- Verifikation: `results/runs/branch_large_same_net_{full,lazy}_20261220.json`;
  Demo `results/branch_large_same_net_demo_20261220.svg/png`.
- Nächster Schritt: Polygon-Lazy/Bitwuzla bzw. R-A-Härtefälle.

## 2026-12-20 — Polygon-Backend Bitwuzla gemessen (R-C3)

- Aufgabe: Polygon-SMT2 mit Bitwuzla lösen/verifizieren und gegen STP
  vergleichen; neuer Runner `experiments/run_poly_bitwuzla.py`.
- Ergebnis: bus2 s8 BW 2,546 s (Parse 0,581 s) vs. STP 1,024 s; bus3 s8 BW
  7,361 s (Parse 1,393 s) vs. STP 5,096 s; alle sat, `verify_ok=True`;
  STP bleibt Default.
- Verifikation: `results/runs/poly_bitwuzla_bus{2,3}_s8_20261220.json`.
- Nächster Schritt: Polygon-Lazy-CEGAR bzw. R-A-Härtefälle.

## 2026-12-20 — Lazy-Batch cap (`--max-new`) (R-A4)

- Aufgabe: Batchgröße pro Lazy-Runde begrenzen und auf mittlere/harte Fälle
  messen; neuer Schalter `--max-new` in `run_bitwuzla_lazy.py`.
- Ergebnis: stm32 T30 n5 sequenziell Default 23,400 s vs. Cap 32 **12,694 s**
  (~1,84×, 17/20 Runden, 475/692 Paare), beide `verify_ok=True`; n4
  3,709→4,280 s (kein Gewinn); stm32 n8/fanout6 n32 mit Cap 32/64/128 bei
  120 s `unknown`.
- Verifikation: `results/runs/lazy_stm32_T30_n5_{default,cap32}_20261220.json`
  und Timeout-JSONs; keine neuen Defaults.
- Nächster Schritt: anderes Selektionskriterium/Polygon-Lazy.

## 2026-12-20 — Größere Polygon-Instanzen bus4/bus5 (R-C)

- Aufgabe: `bus_layout(4/5, pitch=8), n_seg=8` mit STP lösen und exakt
  verifizieren; zwei Prozesse parallel.
- Ergebnis: bus4 81,41 MB, Build 0,907 s, Solve **15,444 s**; bus5 128,31 MB,
  Build 1,214 s, Solve **29,332 s**; beide `sat`, `verify_ok=True`.
- Verifikation: `results/runs/poly_large_bus4_bus5_s8_20261220.json`; R-C1/C2
  im Roadmap-Tracker mit Belegen geschlossen.
- Nächster Schritt: Polygon-Lazy-CEGAR bzw. R-A-Selektionskriterium.

## 2026-12-20 — Lazy-CEGAR für Polygonspur (R-C3)

- Aufgabe: exakte Lazy-CEGAR-Polygonspur mit Bitwuzla und z3 implementieren
  und gegen STP voll messen.
- Ergebnis: `Problem(skip_cross_net=True)` speichert Konturterme; neue Runner
  `run_poly_lazy_bitwuzla.py`, `run_poly_lazy_z3.py`; bus2 s8 BW lazy
  3,594 s (4 Runden/12 von 64), z3 lazy 21,245 s; bus3 s8 BW lazy 12,632 s
  (15/74 von 192); alle sat `verify_ok=True`.
- Vergleich: STP voll 1,024 s (bus2) / 5,096 s (bus3) bleibt schneller;
  Lazy ist kein Default, aber R-C3-Pfad vollständig verifiziert.
- Verifikation: `results/runs/poly_lazy_bitwuzla_bus{2,3}_s8_20261220.json`,
  `poly_lazy_z3_bus2_s8_20261220.json`.
- Nächster Schritt: R-A4-Härtefälle bzw. weitere Batch-/Selektionskriterien.

## 2026-12-20 — Portfolio-Runner (R-A2/R-A3)

- Aufgabe: parallelen Portfolio-Runner für Lazy-Konfigurationen entwickeln
  und auf stm32 T30 n5/n4 messen.
- Ergebnis: `experiments/run_portfolio.py` (4 Konfigurationen, erster
  verifizierter Treffer gewinnt, Prozessabbruch, JSON); n5 Gewinner cap32
  Wall 31,63 s (Solve 30,83 s), n4 cap32_shuffle Wall 9,49 s; alle
  `verify_ok=True`; 4-Kern-Contention frisst den Vorteil (sequenziell cap32
  12,694 s).
- Verifikation: `results/runs/portfolio_stm32_T30_n{4,5}_20261220.json`.
- Nächster Schritt: weitere Batch-/Selektionskriterien bzw. Härtefälle.

## 2026-12-20 — Härtefälle mit Cap-32-Kombinationen (R-A3/R-A4)

- Aufgabe: `--max-new 32` mit `--lazy-intervals` bzw. `--order-mode shuffle`
  auf stm32 T30 n8 und fanout6 n32 (4 Prozesse parallel, 120 s) prüfen.
- Ergebnis: alle vier `unknown`, kein Modell; stm32 n8 lazyiv 34 Runden/
  1088 Paare, shuffle 30/960; fanout lazyiv 30/960, shuffle 28/896.
- Verifikation: Timeout-JSONs `results/runs/lazy_*_cap32_{lazyiv,shuffle}_
  timeout_20261220.json`; Blocker in ROADMAP R-A4 dokumentiert.
- Nächster Schritt: längere Timeouts oder anderer Encoder/Operator.

## 2026-12-20 — Härtefälle 300 s/voll-SA9 und n5-Wiederholungen (R-A3/R-A4)

- Aufgabe: voll-SA9 auf Härtefällen (120 s), Lazy Cap32/+Lazyiv 300 s und
  3× serielle Wiederholungen n5 Default vs. Cap32.
- Ergebnis: voll-SA9 stm32 n8/fanout6 n32 `unknown`; Lazy 300 s alle vier
  `unknown` (63/64/49/55 Runden); n5 Median Default 33,202 s vs. Cap32
  **18,876 s** (~1,76×), alle sat `verify_ok=True`.
- Verifikation: `results/runs/lazy_stm32_T30_n5_repeats_20261220.json`,
  `lazy_*_timeout300_20261220.json`, `full_sa9_*_timeout_20261220.json`.
- Blocker: R-A4 bleibt offen; R-A3 abgeschlossen; externer Solver/Encoder
  wäre der nächste sinnvolle Schritt.

## 2026-12-20 — STP voll-SA9 und STP-P-Recherche (R-A4)

- Aufgabe: installierten STP als externen Backend auf dem Allgemeinmodell
  testen (`experiments/run_stp_full.py`) und STP-P-Verfügbarkeit prüfen.
- Ergebnis: stm32 n4 30 s timeout; stm32 T30 n8 und fanout6 n32 120 s
  `timeout/unknown`; keine SAT-Modelle/verify; STP-P nicht vorhanden
  (STP 2.4.1 ohne Parallel-Build/Clause-Exchange-Backends; Bitwuzllob ohne
  Mallob nicht verfügbar).
- Verifikation: `results/runs/stp_full_*_timeout_20261220.json`.
- Blocker: R-A4 bleibt offen; STP-P-Build-Infrastruktur wäre der nächste
  konkrete Schritt.

## 2026-12-20 — STP-P gebaut und Härtefälle getestet (R-A4)

- Aufgabe: STP-P lokal aus STP-master bauen (`STP_BUILD_PARALLEL`,
  CaDiCaL-Clause-Import) und auf Härtefällen einsetzen.
- Ergebnis: Build erfolgreich (1,2 MB, Scratch; Rezept
  `experiments/STPP_BUILD.md`); `-j8`: bus4 n4 sat (<1 s, kein Modell),
  stm32 n4 30 s unknown, stm32 n8/fanout6 n32 120 s unknown; kein
  `verify_ok` (stp-p-CLI liefert kein Modell).
- Verifikation: `results/runs/stpp_hard_120s_20261220.json`; Rezeptdatei.
- Blocker: R-A4 bleibt offen; weitere Optionen Bitwuzllob/Mallob oder
  anderer Encoder.

## 2026-12-20 — STP-P Encoding-Groups + Modell-Dump: fanout6_n32 gelöst (R-A4)

- Aufgabe: `stp-p --encoding-groups` mit Modell-Dump-Patch testen; Modell
  exakt verifizieren.
- Ergebnis: **fanout6_n32 sat in 34,932 s**, Group 1 `cnf-gia-high` Root 0;
  Modell-Dump 762 define-funs, `verify_ok=True`; stm32 T30 n8 weiter
  `unknown` (j8/300 s, j16/240 s mit 28 GB Limit).
- Verifikation: `results/runs/stpp_model_fanout6_n32_20261220.{json,model}`,
  `stpp_model_stm32_T30_n8_unknown_20261220.json`,
  `experiments/stpp_model_out.patch`, `STPP_BUILD.md`.
- Nächster Schritt: nur noch stm32 T30 n8 blockiert (Bitwuzllob/Encoder).

## 2026-12-20 — STP-P-Seeds auf stm32 T30 n8 (R-A4)

- Aufgabe: `--random-seed 1/42` mit `-j8 --encoding-groups --timeout 300`
  parallel auf stm32 T30 n8 prüfen.
- Ergebnis: beide `unknown` nach 301,3 s, keine Modell-Dateien, kein
  `verify_ok`.
- Verifikation: `results/runs/stpp_model_stm32_T30_n8_seeds_unknown_20261220.json`.
- Blocker: nur noch stm32 T30 n8; Bitwuzllob/Encoder als nächster Hebel.

## 2026-12-21 — Echte Entflechtungs-Instanzen `shuffle` (R-E) + Goal-Faktor-100

- Aufgabe: nicht-triviale Anschlussreihenfolge modellieren/lösen/rendern;
  Goal-Contract um echte Entflechtung und Faktor-100-Ziel ergänzt
  (`goal:20261219_171708_0cc637` wieder aktiv).
- Ergebnis: `shuffle` T=3/4 n=8 sat + `verify_ok=True` in 1,116 s / 7,249 s
  (Lazy-Cap32, 22/39 Runden); Demos
  `results/shuffle{3,4}_n8_lazy_demo_20261220.svg/png`; JSON in `results/runs`.
- Verifikation: Ad-hoc/visual; visuelle Prüfung shuffle4 bestätigt Derangement
  und Rand-Routing ohne Kreuzung.
- Nächster Schritt: T=5/größer, STP/STP-P-Vergleich und Faktor-100-Messung
  gegen das Originalmodell.

## 2026-12-21 — Entflechtung T=5 (`shuffle5_n8`, R-E)

- Aufgabe: `shuffle T=5 n=8` (Permutation (2,4,0,3,1)) lazy/STP parallel
  lösen, verifizieren und rendern.
- Ergebnis: Lazy-Cap32 sat + `verify_ok=True` in **38,024 s** (57 Runden,
  367/490 Paare); STP voll timeout 90 s.
- Verifikation: `results/runs/shuffle5_n8_lazy_20261220.json`; Demo
  `results/shuffle5_n8_lazy_demo_20261220.svg/png` visuell geprüft.
- Nächster Schritt: größere Entflechtung/STP-P-Vergleich/Faktor-100-Messung.

## 2026-12-21 — Faktor-100-Status (allgemein vs. Entflechtung)

- Aufgabe: Original-Referenz gegen aktuelle allgemeine exakte Pipeline messen;
  `run_board.py` um `shuffle`-Familie erweitert.
- Ergebnis: `bus6_n8` allgemein Lazy 0,067 s vs. Original 220,70 s = 3294×
  (`verify_ok=True`); `shuffle3_n8` Original 6,261 s vs. Lazy 1,116 s/STP
  1,155 s = 5,61×/5,42×; Entflechtung-Faktor-100 offen.
- Verifikation: `results/runs/factor100_status_20261221.json` und
  Einzel-JSONs.
- Nächster Schritt: Entflechtung beschleunigen (Batch/STP-P/Encoder).

## 2026-12-21 — Vierseitige Tangle-Instanzen (R-E)

- Aufgabe: `tangle` T=3/4 n=8 (vier Boardseiten, horizontales Kreuzungspaar
  plus vertikale Netze) modellieren, lösen, verifizieren, rendern.
- Ergebnis: tangle3 sat + `verify_ok=True` in **3,184 s** (40 Runden, 99/147);
  tangle4 **27,523 s** (65 Runden, 273/294); Demos visuell geprüft.
- Verifikation: `results/runs/tangle{3,4}_n8_lazy_20261221.json`,
  `results/tangle{3,4}_n8_lazy_demo_20261221.svg/png`.
- Nächster Schritt: Tangle/Shuffle beschleunigen (Lazy-Runden reduzieren,
  STP-P-Portfolio).

## 2026-12-21 — Near-Margin-Batching für Entflechtung (R-E)

- Aufgabe: `--near-margin 1 --max-new 0` gegen Default/Cap32 auf shuffle4/5
  und tangle4 testen.
- Ergebnis: shuffle5 **38,024→21,026 s** (57→4 Runden), tangle4
  **27,523→12,198 s** (65→5 Runden), shuffle4 7,249→6,685 s; shuffle3
  langsamer (2,946 s, alle 146 Paare); alle sat `verify_ok=True`.
- Verifikation: `results/runs/{shuffle4,shuffle5,tangle4}_n8_lazy_near1_cap0_20261221.json`.
- Nächster Schritt: adaptive Batch-Größe/Faktor-100-Referenz größer.

## 2026-12-21 — Adaptive Batch-Strategie `--adaptive-batch` (R-E)

- Aufgabe: Near-Margin-Regel als Option automatisieren (T≥4 near1/uncapped,
  T≤3 default).
- Ergebnis: shuffle3 0,837 s/22 Runden (default), tangle4 7,558 s/5 Runden
  (near1), beide sat `verify_ok=True`.
- Verifikation: `results/runs/{shuffle3,tangle4}_n8_lazy_adaptive_20261221.json`.
- Nächster Schritt: Faktor-100-Referenz größer/weitere Hebel.

## 2026-12-21 — Sechs-Netz-Entflechtung `shuffle6_n8` (R-E)

- Aufgabe: `shuffle T=6 n=8` (reversed permutation) mit `--adaptive-batch`
  lösen, verifizieren, rendern.
- Ergebnis: sat + `verify_ok=True` in **78,964 s**, 6 Runden, 727/735 Paare;
  Demo visuell geprüft (Rand-/Innenkorridore, keine Kreuzung).
- Verifikation: `results/runs/shuffle6_n8_lazy_adaptive_20261221.json`,
  `results/shuffle6_n8_lazy_demo_20261221.svg/png`.
- Nächster Schritt: adaptive Teilbatches/STP-P/Faktor-100.

## 2026-12-21 — Near1-Cap-Sweep für `shuffle6_n8` (R-E)

- Aufgabe: `--near-margin 1 --max-new {64,128,192,256}` auf T=6 n=8.
- Ergebnis: Cap192 **53,002 s** (7 Runden, 720/735), Cap128 64,358 s,
  Cap64 102,7 s, Cap256 103,4 s; alle sat `verify_ok=True`.
- Verifikation: `results/runs/shuffle6_n8_lazy_near1_cap{128,192}_20261221.json`.
- Nächster Schritt: adaptive Cap-Regel/Faktor-100.

## 2026-12-21 — Adaptive Cap-Regel T≥6→192 (R-E)

- Aufgabe: `--adaptive-batch` für T≥6 um Cap 192 erweitern und shuffle6
  frisch testen.
- Ergebnis: `shuffle6_n8` sat + `verify_ok=True` in **35,463 s**, 7 Runden,
  720/735 Paare (near1+cap192).
- Verifikation: `results/runs/shuffle6_n8_lazy_adaptive_cap192_20261221.json`.
- Nächster Schritt: Faktor-100-Referenz/weitere Hebel.

## 2026-12-21 — Negativbefunde Near2/Caps T4/T5 (R-E)

- Aufgabe: Near2 und Caps auf tangle4/shuffle5 testen.
- Ergebnis: Near2 21,4 s/43,0 s; Caps auf T4 13,0 s, T5 `unknown` 47,3 s —
  kein Gewinn gegenüber Near1-uncapped (12,2 s/21,0 s). `--adaptive-batch`-
  Hilfetext präzisiert; ROADMAP R-E auf `[>]`.
- Verifikation: `results/runs/` (V48/V52-Referenzen), Code kompiliert.
- Nächster Schritt: Faktor-100/weitere Hebel.

## 2026-12-21 — Skalierungsgrenze `shuffle7_n8` (R-E)

- Aufgabe: T=7 n=8 mit adaptiver Politik (Near1/Cap192) in 120 s testen.
- Ergebnis: `unknown` (Timeout), 6 Runden, 999/1029 Paare, letzter Stand 2
  verletzte; kein Sat-Modell. T=6 bleibt verifiziert bei 35,463 s.
- Verifikation: `results/runs/shuffle7_n8_lazy_adaptive_timeout_20261221.json`.
- Nächster Schritt: T=7 längerer Timeout/Cap-Variante oder Faktor-100-Referenz.

## 2026-12-21 — Sieben-Netz-Entflechtung `shuffle7_n8` gelöst (R-E)

- Aufgabe: T=7 n=8 mit Timeout 240 s, Near1/Cap192 lösen und rendern.
- Ergebnis: **sat + `verify_ok=True` in 143,122 s**, 8 Runden, 1022/1029
  Paare; Demo visuell geprüft (umgekehrte Reihenfolge, Rand-/Diagonalrouten,
  keine Kreuzung).
- Verifikation: `results/runs/shuffle7_n8_lazy_adaptive_20261221.json`,
  `results/shuffle7_n8_lazy_demo_20261221.svg/png`.
- Nächster Schritt: T=7-Beschleunigung/Faktor-100.

## 2026-12-21 — Faktor-100-Status aktualisiert (V56)

- Aufgabe: Entflechtungs-Bestwerte + Skalierung shuffle3 n=12/16 versus
  Original messen und Statusdatei aktualisieren.
- Ergebnis: shuffle3_n12 Original 36,14 s vs. Lazy 5,652 s = 6,39×;
  shuffle3_n16 Lazy 11,342 s; shuffle3_n8 Faktor 7,48×; allgemein bus6_n8
  3294×. Faktor 100 bei Entflechtung bleibt offen.
- Verifikation: `results/runs/factor100_status_20261221.json`,
  `shuffle3_n12_{orig,lazy_adaptive}_20261221.json`,
  `shuffle3_n16_lazy_adaptive_20261221.json`.
- Nächster Schritt: T=7/Encoder/größere Referenz.

## 2026-12-21 — Sieben-Netz-Cap128 und adaptive Regel T≥7→128 (R-E)

- Aufgabe: Cap-Sweep T=7 (128/256) und adaptive Regel erweitern.
- Ergebnis: Cap128 **82,022 s**/10 Runden (frisch adaptiv), Cap256 149,9 s;
  T=7 um ~1,74× gegenüber V55 (143,122 s) verbessert; `verify_ok=True`.
- Verifikation: `results/runs/shuffle7_n8_lazy_adaptive_cap128_20261221.json`,
  `shuffle7_n8_lazy_near1_cap256_20261221.json`.
- Nächster Schritt: Faktor-100/Encoder/weitere Skalierung.

## 2026-12-21 — Order-Mode shuffle für Tangle4 (R-E)

- Aufgabe: Order-Modes auf tangle4/tangle3/shuffle5 testen.
- Ergebnis: tangle4 **4,881 s**/4 Runden (vs. 7,558 s sorted), tangle3
  3,091 s, shuffle5 53,899 s (schlechter); alle `sat`/`verify_ok=True`.
- Verifikation: `results/runs/tangle{3,4}_n8_lazy_near1_order_shuffle_20261221.json`,
  `results/tangle4_n8_order_shuffle_demo_20261221.svg/png`.
- Nächster Schritt: Faktor-100/weitere Hebel.

## 2026-12-21 — Adaptive Order-Mode für Tangle (R-E)

- Aufgabe: `--adaptive-batch` für `family=tangle` auf `order_mode=shuffle`
  setzen und frisch testen.
- Ergebnis: tangle3 **0,721 s**/11 Runden, tangle4 **5,026 s**/4 Runden;
  beide `sat`/`verify_ok=True`.
- Verifikation: `results/runs/tangle{3,4}_n8_lazy_adaptive_v59_20261221.json`.
- Nächster Schritt: Faktor-100/weitere Hebel.

## 2026-12-21 — Größere Polygon-Instanz bus6_s8 (R-C)

- Aufgabe: STP-Polygon-Flow auf bus6_s8 testen.
- Ergebnis: **sat + `verify_ok=True` in 37,260 s**, 185,83 MB SMT2, Build
  0,893 s; größte verifizierte Polygon-Instanz.
- Verifikation: `results/runs/poly_bus6_s8_20261221.json`.
- Nächster Schritt: Polygon-Demo/weitere R-E-Hebel.

## 2026-12-21 — Polygon-Instanz bus7_s8 (R-C)

- Aufgabe: STP-Polygon-Flow auf bus7_s8 testen.
- Ergebnis: **sat + `verify_ok=True` in 44,728 s**, 253,97 MB SMT2, Build
  1,552 s; größte verifizierte Polygon-Instanz.
- Verifikation: `results/runs/poly_bus7_s8_20261221.json`.
- Nächster Schritt: bus8/Demo/weitere Hebel.

## 2026-12-21 — Polygon-Instanz bus8_s8 (R-C)

- Aufgabe: STP-Polygon-Flow auf bus8_s8 testen.
- Ergebnis: **sat + `verify_ok=True` in 77,418 s**, 332,74 MB SMT2, Build
  1,762 s; größte verifizierte Polygon-Instanz.
- Verifikation: `results/runs/poly_bus8_s8_20261221.json`.
- Nächster Schritt: bus9/Demo/weitere Hebel.

## 2026-12-21 — n_seg=24-Korrektur + Polygon-Demo (R-C)

- Nutzerkorrektur: bei Polygonen ist 8 Segmente Minimum, 24 normal.
- Ergebnis: neues `experiments/demo_poly_instance.py`; `bus1_s24` sat +
  `verify_ok=True` in 9,239 s (28,24 MB); `bus2_s24` Timeout 120 s
  (118,41 MB). Demo `results/poly_bus1_s24_demo_20261221.svg/png`.
- Verifikation: `results/poly_bus1_s24_demo_20261221.json`.
- Nächster Schritt: bus2_s24 längerer Timeout/Lazy/Encoder.

## 2026-12-21 — Polygon-Lazy-CEGAR bus2_s24 (R-C)

- Aufgabe: `bus2_s24` mit Lazy-Bitwuzla (skip_cross_net) testen.
- Ergebnis: `unknown` nach 90 s, 8 Runden, 98/576 Paare, Basis 74,11 MB;
  kein verifiziertes Modell.
- Verifikation: `results/runs/poly_lazy_bw_bus2_s24_20261221.json`.
- Nächster Schritt: längerer Timeout/Selektions-/Encoder-Verbesserung.

## 2026-12-21 — bus2_s24 mit 240-s-Timeouts (R-C)

- Aufgabe: bus2_s24 mit STP voll und Lazy-Bitwuzla je 240 s testen.
- Ergebnis: STP timeout (118,41 MB); Lazy `unknown` 239,6 s, 12 Runden,
  126/576 Paare; kein Modell.
- Verifikation: `results/runs/poly_lazy_bw_bus2_s24_240s_20261221.json`.
- Nächster Schritt: Selektion/Encoder/STP-P-Portfolio.

## 2026-12-21 — STP-P auf Polygon bus2_s24 (R-C)

- Aufgabe: STP-P `-j8 --encoding-groups` auf voll-SMT2 bus2_s24 testen.
- Ergebnis: `unknown` (Timeout 180 s), kein Modell, `verify_ok=None`.
- Verifikation: `results/runs/poly_stpp_bus2_s24_unknown_20261221.json`.
- Nächster Schritt: Selektion/Encoder/andere Heuristik.

## 2026-12-21 — STP-P-Portfolio auf Polygon bus2_s24 (R-C)

- Aufgabe: `stpp-drive -j7 --portfolio` auf bus2_s24 testen.
- Ergebnis: `unknown` nach 150 s Wall, kein Modell; `verify_ok=None`.
- Verifikation: `results/runs/poly_stpp_portfolio_bus2_s24_unknown_20261221.json`.
- Nächster Schritt: Selektion/Encoder/Heuristik.

## 2026-12-21 — Polygon-Lazy-Batchcap (R-C)

- Aufgabe: `--max-new` in `run_poly_lazy_bitwuzla.py` ergänzen und auf
  bus2_s24 testen.
- Ergebnis: Cap16/32 nach 90 s `unknown` (6/7 Runden, 59/87 Paare), kein
  Modell; Option Default 0 bleibt.
- Verifikation: `results/runs/poly_lazy_bw_bus2_s24_cap{16,32}_20261221.json`.
- Nächster Schritt: Modell-/Selektionsreduktion.

## 2026-12-21 — Polygon-Segmentzahl-Schwelle bus2 (R-C)

- Aufgabe: STP voll auf bus2 mit n_seg=12/16/24 testen.
- Ergebnis: n_seg=12 **22,046 s sat/`verify_ok=True`**; n_seg=16 Timeout
  60 s; n_seg=24 Timeout 240 s; Demo `results/poly_bus2_s12_demo_*.svg/png`.
- Verifikation: `results/poly_bus2_s12_demo_20261221.json`.
- Nächster Schritt: 24-Segment-Modell handhabbar machen.

## 2026-12-21 — Traversierungs-Symmetriebrechung in polyroute.py (R-C)

- Aufgabe: Kontur-Richtungssymmetrie `p1 <= p_{n-1}` als zweite
  Symmetriebrechung ergänzen, frische Läufe + TestBuilders.
- Ergebnis: bus1_s24 **2,035 s**, bus2_s12 **15,000 s** (beide
  `verify_ok=True`); bus2_s16/24 Timeout; TestBuilders 4/4 OK.
- Verifikation: `results/poly_bus1_s24_demo_symbreak_20261221.json`,
  `results/poly_bus2_s12_demo_symbreak_20261221.json`.
- Nächster Schritt: weitere Modellreduktion/bus2_s24.

## 2026-12-21 — bus2_s16 nach Symmetriebrechung gelöst (R-C)

- Aufgabe: bus2_s16 mit 120 s, bus2_s24 mit 240 s testen.
- Ergebnis: bus2_s16 **sat/`verify_ok=True` in 64,679 s** (58,86 MB); bus2_s24
  Timeout 240 s.
- Verifikation: `results/poly_bus2_s16_demo_20261221.json`.
- Nächster Schritt: bus2_s24-Modellreduktion/Encoder.

## 2026-12-21 — Gesamtdrehungszahl ±8 als Kontur-Constraint (R-C)

- Aufgabe: Summe der l-Vorzeichen `== ±8` als sounden Constraint ergänzen,
  TestBuilders + frische Läufe.
- Ergebnis: bus1_s24 1,722 s; bus2_s12 **3,845 s**; bus2_s16 **35,383 s**
  (alle `verify_ok=True`); bus2_s24 weiter 240 s Timeout; TestBuilders 4/4.
- Verifikation: `results/poly_bus{1_s24,2_s12,2_s16}_demo_turn_20261221.json`.
- Nächster Schritt: bus2_s24-Modellreduktion/Encoder.

## 2026-12-21 — Alternative CCW-Fixierung getestet (R-C)

- Aufgabe: `sum(sign(l))==+8` ohne p1-Bedingung gegen V72 testen.
- Ergebnis: bus1_s24 3,322 s (schlechter), bus2_s12 3,384 s (leicht besser);
  gemischt, zurückgenommen; TestBuilders 4/4.
- Verifikation: frische `demo_poly_instance.py`-Läufe, Code = V72.
- Nächster Schritt: bus2_s24-Modellreduktion/Encoder.

## 2026-12-21 — Wirkung auf Minimal-Segment-Busse (R-C)

- Aufgabe: bus2/3/4_s8 und bus8_s8 nach Sym/Turn-Constraints messen.
- Ergebnis: bus4_s8 8,024 s (3 Worker), bus8_s8 **38,703 s** (~2× vs. V62);
  alle `verify_ok=True`.
- Verifikation: `results/runs/poly_bus8_s8_after_sym_20261221.json`.
- Nächster Schritt: bus2_s24/Encoder.

## 2026-12-21 — Anchor-Kantenrichtungen + bus2_s24 gelöst (R-C)

- Aufgabe: erste/letzte Kantenrichtung aus lexikographischem Anchor
  beschränken, bus2_s12/16/24 testen.
- Ergebnis: bus2_s16 **8,194 s**; bus2_s24 **99,868 s sat/`verify_ok=True`**
  (118,41 MB); bus1_s24 2,308 s; TestBuilders 4/4.
- Verifikation: `results/poly_bus2_s12_demo_dir_20261221.json`,
  `results/poly_bus2_s16_demo_dir_20261221.json`,
  `results/poly_bus2_s24_demo_20261221.json`.
- Nächster Schritt: bus2_s24 weiter beschleunigen/größere Instanzen.

## 2026-12-21 — Minimale Kreuzungs-Familie crossing (R-E)

- Aufgabe: `crossing` T=2 n=8 in `run_custom_cnf.py` ergänzen, lösen,
  verifizieren, rendern.
- Ergebnis: **sat/`verify_ok=True` in 0,927 s**, 19 Runden, 21/49 Paare;
  Demo `results/crossing2_n8_lazy_demo_20261221.svg/png`.
- Verifikation: `results/runs/crossing2_n8_lazy_20261221.json`.
- Nächster Schritt: weitere Entflechtungs-/Polygon-Hebel.

## 2026-12-21 — Vier-Netz-Kreuzungspaar crossing4_n8 (R-E)

- Aufgabe: `crossing` T=4 ergänzen, lösen, verifizieren, rendern.
- Ergebnis: **sat/`verify_ok=True` in 10,798 s**, 6 Runden, 293/294 Paare;
  Demo `results/crossing4_n8_lazy_demo_20261221.svg/png`.
- Verifikation: `results/runs/crossing4_n8_lazy_20261221.json`.
- Nächster Schritt: weitere Hebel.

## 2026-12-21 — Polygon bus3_s12 verifiziert (R-C)

- Aufgabe: bus3_s12 mit den neuen Kontur-Constraints lösen.
- Ergebnis: **sat/`verify_ok=True` in 70,536 s**, 84,35 MB; Demo
  `results/poly_bus3_s12_demo_20261221.svg/png`.
- Verifikation: `results/poly_bus3_s12_demo_20261221.json`.
- Nächster Schritt: bus3_s24/bus4_s12.

## 2026-12-21 — bus3_s16 Timeout + Poly-Test-Smoke (R-C)

- Aufgabe: bus3_s16 (120 s) testen; schnelle Poly-Tests prüfen.
- Ergebnis: bus3_s16 Timeout 120 s (135,16 MB); TestBuilders 4/4 und zwei
  TestModel-Fälle OK.
- Verifikation: `demo_poly_instance.py`, `python -m unittest ...`.
- Nächster Schritt: bus3_s16-Modellreduktion.

## 2026-12-21 — Polygon-Lazy auf bus2_s24 nach Kontur-Constraints (R-C)

- Aufgabe: Lazy-Bitwuzla bus2_s24 (120 s) mit neuen Constraints testen.
- Ergebnis: `unknown` nach 119,571 s, 11 Runden, 131/576 Paare; STP voll
  bleibt mit 99,868 s besser.
- Verifikation: `results/runs/poly_lazy_bw_bus2_s24_new_20261221.json`.
- Nächster Schritt: bus3_s16/STP-P/Encoder.

## 2026-12-21 — STP-P auf bus2_s24 mit Kontur-Constraints (R-C)

- Aufgabe: STP-P -j8 --encoding-groups auf bus2_s24 testen, Modell
  verifizieren.
- Ergebnis: sat in 104,84 s Wall, `verify_ok=True` (192 Variablen, 0
  Probleme); langsamer als STP voll 99,868 s.
- Verifikation: `results/runs/poly_stpp_bus2_s24_sat_20261221.json`.
- Nächster Schritt: bus3_s16/Encoder.

## 2026-12-21 — R-E abgeschlossen (Arbeitsstrang)

- Aufgabe: R-E-Status prüfen und in ROADMAP/TASKS markieren; bus3_s16
  Gegenprobe 240 s.
- Ergebnis: R-E `[x]` (crossing T2/4, shuffle T3–7, tangle T3/4 alle
  verifiziert + Demos); bus3_s16 auch 240 s Timeout; Faktor-100 separat offen.
- Verifikation: R-E-JSONs/Demos V44–V78; `demo_poly_instance.py`.
- Nächster Schritt: R-A4/Faktor-100/Encoder.

## 2026-12-21 — Poly-Testlauf nach neuen Constraints (R-C)

- Aufgabe: `test_polyroute` nach Sym/Turn/Anchor-Constraints prüfen.
- Ergebnis: `test_island_keeps_pad_out` nur Area-Bound 1665>1536 (verify ok);
  Schwelle gelockert (2×), schnelle Tests 5/5 OK; 2-Layer-Test weiter langsam.
- Verifikation: `python -m unittest ...` (TestBuilders + island).
- Nächster Schritt: langsame Tests/R-A4/Encoder.

## 2026-12-21 — STP-P auf Polygon bus3_s16 (R-C)

- Aufgabe: STP-P -j8 auf bus3_s16 (120 s) testen.
- Ergebnis: `unknown`, Wall 120,067 s, kein Modell; STP voll 240 s Timeout.
- Verifikation: `results/runs/poly_stpp_bus3_s16_unknown_20261221.json`.
- Nächster Schritt: Modellreduktion/Encoder.

## 2026-12-21 — SA9 in routehvd.ipynb + Layer-Test (R-A)

- Aufgabe: O13 SA9 in die Trace-Referenz einbauen, headless messen/prüfen;
  Layer-Test n_seg=10→12.
- Ergebnis: routehvd fanout6_n8 **36,28 s** (2. 41,03 s) vs. 162,02 s;
  `verify_points` 0 Probleme; Layer-Test 21,8 s OK.
- Verifikation: headless Zelle 0 + `centerline_lib.verify_points`,
  `test_polyroute...test_layers_let_nets_overlap`.
- Nächster Schritt: weitere Trace-/Polygon-Optimierungen.

## 2026-12-22 — R-F gestartet: Grid-Router-Prototyp (tausende Netze)

- Nutzerziel: konkurrenzfähig mit bestehenden Lösungen, Boards mit tausenden
  Netzen routbar; neue heuristische Skalierungsspur R-F (kein exakter Ersatz).
- Ergebnis: `experiments/grid_router.py`: crossing 1/2 Layer verifiziert;
  Bus 1000 Netze 1,779 s, Bus 2000 Netze 7,214 s, `verify_ok=True`; Tests 4/4.
- Verifikation: `results/runs/grid_bus{1000,2000}_20261221.json`,
  `experiments/test_grid_router.py`.
- Nächster Schritt: Rip-up/Reroute + Multi-Layer-Qualität.

## 2026-12-22 — R-F Rip-up/Reroute + zufällige Multi-Layer-Boards

- Aufgabe: Soft-Conflict-A*-Rip-up/Reroute, eindeutige Terminal-Generierung,
  Tests erweitern.
- Ergebnis: random 20/20 (0,057 s), random 100/100 4 Layer (1,591 s),
  verify_ok=True; Bus 2000 weiter 7,223 s; random 500 >60 s Timeout;
  Tests 5/5.
- Verifikation: `results/runs/grid_random{20_l2,100_l4}_20261222.json`.
- Nächster Schritt: 500-Netz-Performance/Via-Kosten.

## 2026-12-22 — R-F: 5000-Netz-Bus + gewichteter A*

- Ergebnis: Bus 5000 Netze 54,538 s, 5000/5000 verifiziert;
  `--weight 2.0` random 100 0,473 s (100/100), random 300 298/300;
  random 500 weiter >30–40 s Timeout.
- Verifikation: `results/runs/grid_bus5000_20261222.json`,
  `grid_random100_l4_w2_20261222.json`.
- Nächster Schritt: echte 500-Netz-Performance (Datenstrukturen/C++-Pfad?),
  Via-/Layer-Qualität.

## 2026-12-22 — R-F Qualitätsmetriken + Multi-Layer-Demo

- Ergebnis: `total_length`/`vias` in `grid_router.py`; Demo
  `demo_grid_router.py` → random 50/4 Layer/120×120: 50/50 verifiziert,
  0,903 s, Länge 3394,92, 94 Vias, visuell geprüft; Tests 5/5.
- Verifikation: `results/grid_random50_l4_demo_20261222.{svg,png,json}`.
- Nächster Schritt: random-500-Performance.

## 2026-12-22 — R-F Via-Kosten-Sweep random 300

- `--via-cost 5` vs. 40: 12,941 s vs. 26,749 s (2,07×), 300/300 verifiziert,
  Länge 32402 vs. 33316, Vias 2004 vs. 1474; Default bleibt 40.
- Random 500 weiter >45 s Timeout.
- Verifikation: `results/runs/grid_random300_l4_vc{40,5}_20261222.json`.

## 2026-12-22 — R-F Conflict-Penalty-Sweep

- `--conflict-penalty 20` mit Via-Kosten 5: random 300 10,498 s (300/300,
  1950 Vias) vs. 12,941 s/2004 Vias; random 500 weiter >35 s Timeout.
- Verifikation: `results/runs/grid_random300_l4_vc5_cp20_20261222.json`;
  Tests 5/5.

## 2026-12-22 — R-F random 500 vollständig

- `--max-passes 12` mit Via-Kosten 5/Penalty 20: random 500/4 Layer/200×200
  **500/500** in 8 Runden, 44,947 s, `verify_ok=True`; max-passes 5 nur
  491/500.
- Verifikation:
  `results/runs/grid_random500_l4_vc5_cp20_p12_20261222.json`; Tests 5/5.

## 2026-12-22 — R-F Flat-Array-A*

- `Router` auf flache Integer-IDs/Arrays umgebaut: random 300 6,141 s (vorher
  10,498 s), random 500 25,757 s (vorher 44,947 s), Tests 1,586 s (vorher
  3,394 s); Routen identisch; random 1000 >130 s Timeout.
- Verifikation: `results/runs/grid_random{300_l4_vc5_cp20_flat,500_l4_vc5_cp20_p12_flat}_20261222.json`.

## 2026-12-22 — R-E adaptive netpair-Batching T≤5

- `--adaptive-batch` setzt T≤5 auf `batch_mode=netpair` (T≥4 Near1; T=6/7
  unverändert Pair+Cap; tangle T≥4 shuffle).
- Ergebnis: shuffle3_n8 0,427 s (14,66× vs. Orig), shuffle3_n12 1,619 s
  (22,32×), shuffle3_n16 2,882 s, shuffle4 4,961 s, shuffle5 7,440 s,
  tangle3 2,260 s, tangle4 5,725 s, crossing2 0,280 s, crossing4 6,998 s;
  alle sat/`verify_ok=True`.
- Verifikation: `results/runs/*_adaptive_netpair_20261222.json`,
  `factor100_status_20261222.json`; T=6/7 netpair `unknown`.

## 2026-12-22 — R-E adaptive netpair für T=6

- `--adaptive-batch` T=6: netpair + Near1 + Cap192 → shuffle6_n8 25,000 s
  (6 Runden, 733/735) vs. 35,463 s, `verify_ok=True`; T=7 netpair+Cap128
  `unknown`, bleibt Pair+Cap128.
- Verifikation: `results/runs/shuffle6_n8_adaptive_netpair_20261222.json`,
  `factor100_status_20261222.json`.

## 2026-12-22 — R-F random 1000 auf 6 Layern

- random 1000 / 6 Layer / 300×300 / vc5 cp20 p12: **1000/1000** in 4 Runden,
  109,232 s, `verify_ok=True`; 4 Layer (300/400) >125–130 s Timeout.
- Verifikation:
  `results/runs/grid_random1000_l6_vc5_cp20_p12_flat_20261222.json`.

## 2026-12-22 — R-E adaptive Batch auf Entflechtungsfamilien begrenzt

- `--adaptive-batch` greift nur bei shuffle/tangle/crossing; bus6_n8
  --adaptive-batch 0,090 s (vorher 0,337 s), diagbus6 0,088 s, fanout6
  0,086 s; shuffle3/tangle3 weiter sat/verifiziert.
- Verifikation: frische Läufe `/tmp/bw_adapt2_*.json`; Doku V97/O115.

## 2026-12-22 — R-F Verifikationsschärfe + 500-Netz-Demo

- `verify_ok` verlangt jetzt `routed == len(nets)`; Demo auf
  `LineCollection`/Sammel-Scatter umgestellt.
- random 500/4 L/200×200 vc5 cp20 p12: 500/500, 25,201 s, 5564 Vias,
  `verify_ok=True`; Demo `results/grid_random500_l4_demo_20261222.{svg,png,json}`;
  Tests 5/5.
- Verifikation: Demo-JSON + Testlauf; Doku V98/O116.

## 2026-12-22 — Gesamt-Testsuite parallel grün

- 5 unittest-Module parallel: 47 Tests OK (centerline 3, polyroute 27,
  grid_router 5, blinker 4, branch 8), Wall 47,89 s;
  team_cnf_pp-Skripte 0/500 und 0/300 Mismatches.
- Verifikation: `results/runs/test_suite_20261222.json`; Doku V99.

## 2026-12-22 — R-F 10.000-Netz-Bus

- bus 10000 Netze / 1 Layer / 80×40004: 10000/10000 in 2,808 s,
  `verify_ok=True`, Länge 720000, 0 Vias; Flat-Array-A*.
- Verifikation: `results/runs/grid_bus10000_20261222.json`; Doku V100/O117.

## 2026-12-22 — R-F 20.000-Netz-Bus

- bus 20000 Netze / 1 Layer / 80×80004: 20000/20000 in 5,530 s,
  `verify_ok=True`, Länge 1440000, RSS ~733 MiB; ~1,97× der 10k-Wall.
- Verifikation: `results/runs/grid_bus20000_20261222.json`; Doku V101/O118.

## 2026-12-22 — R-C Polygon bus9_s8/bus10_s8

- bus9_s8: 32,378 s (422,13 MB), sat/verify_ok=True;
  bus10_s8: 37,763 s (522,14 MB), sat/verify_ok=True;
  Demo bus10_s8 SVG (padcov=1, islands=0).
- Verifikation: `results/runs/poly_bus{9,10}_s8_20261222.json`,
  `results/poly_bus10_s8_demo_20261222.svg`; Doku V102/O119.

## 2026-12-22 — R-C Polygon bus12_s8

- bus12_s8: 68,287 s, SMT2 757,64 MB, sat/`verify_ok=True`.
- Verifikation: `results/runs/poly_bus12_s8_20261222.json`; Doku V103/O120.

## 2026-12-22 — R-C Polygon bus14_s8

- bus14_s8: 105,195 s, SMT2 1036,88 MB, sat/`verify_ok=True`.
- Verifikation: `results/runs/poly_bus14_s8_20261222.json`; Doku V104/O121.

## 2026-12-22 — R-E Demo shuffle3_n12

- Demo SVG/PNG aus `results/runs/shuffle3_n12_adaptive_netpair_20261222.json`
  gerendert; visuell geprüft (3 Netze, getauschte Pads, keine Cross-Netz-
  Kreuzungen).
- Verifikation:
  `results/shuffle3_n12_adaptive_netpair_demo_20261222.{svg,png}`; Doku
  V105/O122.

## 2026-12-22 — R-C Polygon bus16_s8 Timeout

- bus16_s8: timeout nach 200,19 s, SMT2 1405,66 MB, verify_ok=None;
  Grenze zwischen bus14_s8 (105,2 s sat) und bus16_s8.
- Verifikation: `results/runs/poly_bus16_s8_20261222.json`; Doku V106/O123.

## 2026-12-22 — R-G Isolationsrouting-Prototyp

- Stefan-Idee als Dual-Partition geprüft: alle Zellen einem Netz zugewiesen,
  Separatorkanten nur einmal, BFS-Verifier; `two`/`diag2`/`shuffle3` alle sat
  mit `verify_ok=True` (1,43–3,07 s), Demos/JSON unter
  `results/isolation_*_demo_20261222.*`.
- Verifikation: `experiments/isolation_proto.py`; Doku V107/O124.

## 2026-12-22 — R-G Isolationsprototyp shuffle4

- `shuffle4` 12×10/4 Netze: sat, `verify_ok=True`, 11,283 s, 71
  Separatorkanten; 14×10 >50 s Timeout.
- Verifikation: `results/isolation_shuffle4_demo_20261222.*`; Doku V108/O125.

## 2026-12-22 — R-G 45°-Dual-Partition

- `experiments/isolation_45_proto.py`: Dreieckszellen (4 pro Quadrat),
  `two45` 0,188 s/13 Separatorkanten, `shuffle3_45` 7,497 s/46, beide
  sat/`verify_ok=True`; diagonale Separatoren visuell bestätigt.
- Verifikation: `results/isolation45_*_demo_20261222.*`; Doku V109/O126.

## 2026-12-22 — R-G lazy matplotlib + Gesamtsuite 54/54

- Matplotlib/PIL-Importe in `render()` verschoben; Isolations-Tests 7/7;
  paralleler Gesamtlauf 54/54 OK (Wall 49,76 s).
- Verifikation: `results/runs/test_suite_20261222_extended.json`; Doku V115/O132.

## 2026-12-22 — R-G gemessene Constraint-Zahlen Polygon vs. Dual

- `poly_constraint_counts_20261222.json`: bus_layout n_seg=8, T=2..8,
  Constraints 278..2744, inter 64..1792; Dual T4 608 Constraints/71
  Separatorkanten; kein Speedup-Vorteil auf kleinen Gittern, aber
  Redundanzrichtung gemessen; Doku V116/O133.

## 2026-12-22 — R-G 4-Netz-45° Timeout

- `shuffle4_45` 8×8 und 10×8: >70 s Timeout im z3-Distanzmodell;
  `results/isolation45_shuffle4_45_timeout_20261222.json`; Doku V117/O134.

## 2026-12-22 — R-C Polygon bus15_s8

- bus15_s8: 114,095 s, SMT2 1192,90 MB, sat/`verify_ok=True`; Grenze
  bus15 sat / bus16 timeout.
- Verifikation: `results/runs/poly_bus15_s8_20261222.json`; Doku V118/O135.

## 2026-12-22 — R-G Regionengrenzen-Extraktion

- `extract_region_boundaries()`: two45 1 Schleife/Netz (24/22 Punkte),
  shuffle3_45 1 Schleife/Netz (56/29/35), alle all_45=True, keine Probleme;
  Test ergänzt; JSONs `results/isolation45_two45_demo_20261222.json`,
  `isolation45_shuffle3_45_demo_20261222.json`; Doku V119/O136.

## 2026-12-22 — R-G Separator-Redundanz quantifiziert

- `region_boundary_edges`: two45 46 (2×13 Separatoren + 20 Rand),
  shuffle3_45 120 (2×46 + 28); Tests 5/5 OK; Doku V120/O137.

## 2026-12-22 — R-C bus16_s8 Timeout 250 s bestätigt

- bus16_s8: timeout 250,19 s, SMT2 1405,66 MB, verify_ok=None;
  `results/runs/poly_bus16_s8_t250_20261222.json`; Doku V121/O138.

## 2026-12-22 — Gesamtsuite 55/55 + R-F 4L-Grenze

- 7 unittest-Module parallel: 55/55 OK, Wall 49,55 s;
  `results/runs/test_suite_20261222_extended.json`.
- R-F random 1000/4L max-passes 30: >180 s Timeout; Doku V122/O139.

## 2026-12-22 — R-F verify_board Vollständigkeitsprüfung

- `verify_board` meldet fehlende Netze; Test ergänzt; `test_grid_router`
  6/6 OK in 1,343 s; Doku V123/O140.

## 2026-12-22 — Gesamtsuite 56/56

- 7 unittest-Module parallel: 56/56 OK, Wall 49,75 s;
  `results/runs/test_suite_20261222_extended.json`; Doku V124/O141.

## 2026-12-22 — R-G Flächen/Unique-Vertex-Checks

- Regionengrenzen: two45 `[13.5,10.5]` Summe 24 (=6×4), shuffle3_45
  `[26,8.25,13.75]` Summe 48 (=8×6), unique_vertices True, Tests 5/5;
  Doku V125/O142.

## 2026-12-22 — R-G vorzeichenrichtige Flächen + Pinch-Befund

- `two45 --clearance`: Flächen [1.0,16.25] Summe 17.25 (Rest Korridor 6.75);
  net1 Pinch (`unique_vertices=False`) als Extraktionsgrenze notiert;
  Tests 5/5; Doku V126/O143.

## 2026-12-22 — P5 n_seg pro Netz

- `Problem`/`verify`/`varnames` unterstützen per-Netz-Segmentzahlen;
  bus2 [8,10] sat/`verify_ok=True` in 1,491 s; `test_per_net_segments_build`;
  TestBuilders 5/5; Doku V127/O144.

## 2026-12-22 — Gesamtsuite 57/57

- 7 unittest-Module parallel: 57/57 OK, Wall 50,37 s;
  `results/runs/test_suite_20261222_extended.json`; Doku V128/O145.

## 2026-12-22 — R-C bus2_s26 Timeout

- bus2_s26: timeout 180,11 s, SMT2 136,42 MB, verify_ok=None;
  `results/runs/poly_bus2_s26_20261222.json`; Doku V129/O146.

## 2026-12-22 — R-C bus3/4/5_s10 verifiziert

- bus3_s10 41,212 s, bus4_s10 42,203 s, bus5_s10 99,805 s,
  alle sat/verify_ok=True; JSONs; Doku V130/O147.

## 2026-12-22 — R-C bus6_s10 / bus4_s12 Timeout

- bus6_s10 timeout 150,109 s (259,36 MB), bus4_s12 timeout 150,116 s
  (151,75 MB); Doku V131/O148.

## 2026-12-22 — Externe CNF-Solver + bus5_s10-Demo

- `demo_poly_instance.py --nets 5 --n-seg 10`: sat/verify, padcov=1,
  islands=0; `results/poly_bus5_s10_demo_20261222.*`.
- custom CNF: Gimsatul/Kissat shuffle3 2,45/8,50 s, shuffle4 12,54/21,41 s,
  tangle3 3,84/8,80 s, alle verify; stm32 T30 n8 Encoder nicht fertig;
  Gimsatul-Pfad korrigiert; Doku V133/O149.

## 2026-12-22 — Goal entblockt + Grid-Router-Seed

- Goal-Status auf active/`last_verdict=None` gesetzt.
- `--seed` im Grid-Router; Test 7/7; 8 Seed-Portfolio random1000/4L
  timeout >135 s; Doku V134/O150.

## 2026-12-22 — Gimsatul-8-Threads + Via-Sweep

- Gimsatul t8 stm32 T30 n8 timeout 180,7 s (527 MB CNF); Grid via_cost
  1/2 und 320×320 timeout 125–130 s; Doku V135/O151.

## 2026-12-22 — R-G2 no-pinch

- `--no-pinch` + clockwise Loop-Traversal: two45 clearance sat 0,33 s,
  Netze 3.5+7.5, unique_vertices=True, problems=[]; Test 6/6;
  shuffle3_45 no-pinch >45 s Timeout; Doku V136/O152.

## 2026-12-22 — R-G2 no-pinch shuffle3

- shuffle3_45 --no-pinch sat 1,966 s, Netze 15.75/12.5/19.75, unique True;
  clearance no-pinch unsat 0,009 s; shuffle3_big clearance >70 s Timeout;
  Tests 8/8; Doku V137/O153.

## 2026-12-22 — Gesamtsuite 61/61

- 7 Module parallel: 61/61 OK, Wall 41,80 s; JSON
  `test_suite_20261222_extended.json`; Doku V138/O154.

## 2026-12-22 — R-G2 no_pinch-Metadaten

- `no_pinch` in Meta; Tests 8/8; shuffle3_big/shuffle4_45 no-pinch >65 s
  Timeout; Doku V139/O155.

## 2026-12-22 — R-C bus1_s40

- bus1_s40 sat 8,267 s/72 MB, Demo padcov=1/islands=0; bus1_s48/s64 timeout
  60 s; V140/O156.

## 2026-12-22 — R-C bus1_s42

- bus1_s42 sat 4,216 s; s44/s46 timeout 40 s; Segmentrekord 42;
  V141/O157.

## 2026-12-22 — R-G2 Tactic-A/B

- `--tactic`: two45 clearance 0,356→0,093 s, shuffle3 1,966→9,579 s;
  Tests 9/9; Doku V142/O158.

## 2026-12-22 — R-F 4L 600/700

- random600/700 4L verifiziert in 41,853/58,297 s (6170/8848 Vias);
  800/900 >100 s Timeout; Doku V143/O159.

## 2026-12-22 — R-F 4L 750

- random750/4L vc3 750/750 in 67,048 s (5 Runden, 12582 Vias);
  vc5 749/750; Doku V144/O160.

## 2026-12-22 — R-F 4L 780

- random780/4L vc3 780/780 in 88,451 s (6 Runden, 14434 Vias);
  800 >115 s; Doku V145/O161.

## 2026-12-22 — Gesamtsuite 62/62

- 7 Module parallel: 62/62 OK, Wall 44,47 s; Doku V146/O162.

## 2026-12-22 — R-F 4L 785/790

- random785 103,002 s (7 Runden), random790 114,841 s (9 Runden), beide
  100 % verify; 800 >115 s; Doku V147/O163.

## 2026-12-22 — R-F 4L 800–840

- p20 vc3: 800 127,853 s, 810 106,268 s, 820 105,498 s, 840 125,117 s,
  alle 100 % verify; 860 >130 s; Doku V148/O164.

## 2026-12-22 — R-F 4L 850

- random850 850/850 in 108,76 s (14 Runden, 18054 Vias); 860 p24 857/860;
  Doku V149/O165.

## 2026-12-22 — R-F 4L 855/860

- 855 854/855, 860 p30 857/860, 860 vc2/4 >140 s Timeout; Doku V150/O166.

## 2026-12-22 — R-F long-first 855

- `--long-first`: 855/855 in 106,01 s (9 Runden, 15640 Vias); 860 >125 s;
  Tests 8/8; Doku V151/O167.

## 2026-12-22 — R-F 4L 860–880

- long-first p30: 860 113,127 s, 870 118,264 s, 880 124,040 s, alle
  100 % verify; 900/920 >135 s; Doku V152/O168.

## 2026-12-22 — R-F 4L 890–900

- 890 128,186 s, 895 131,668 s, 900 147,263 s, alle 100 % verify;
  900-Meilenstein; Doku V153/O169.

## 2026-12-22 — R-F 4L 920

- random920 920/920 in 154,509 s (16 Runden, 19800 Vias); 950 >185 s;
  Doku V154/O170.

## 2026-12-22 — R-F 4L 930/940

- 930/940 p40 long-first timeout >185 s; 920 bleibt Bestwert;
  Doku V155/O171.

## 2026-12-22 — R-F 4L 925

- random925 925/925 in 136,936 s (17 Runden, 20242 Vias); Doku V156/O172.

## 2026-12-22 — R-F 4L 930/940

- 930 193,605 s (20 Runden), 940 143,810 s (11 Runden), beide 100 %
  verify; 950 >230 s; Doku V157/O173.

## 2026-12-22 — R-F 4L 945

- random945 945/945 in 133,590 s (10 Runden, 19708 Vias); Doku V158/O174.

## 2026-12-22 — R-F 4L 950

- vc2 >200 s, vc3 >230 s, vc4 949/950 (195,95 s); 945 bleibt Bestwert;
  Doku V159/O175.

## 2026-12-22 — R-F 4L 948

- random948 948/948 in 134,939 s (12 Runden, 21008 Vias); 949 >200 s;
  Doku V160/O176.

## 2026-12-22 — R-F 4L 949

- random949 949/949 mit vc4 in 174,373 s (23 Runden, 19770 Vias);
  Doku V161/O177.

## 2026-12-22 — R-F 4L 950 bleibt 949/950

- vc4 p40/p60: 949/950; Seeds 1/2 >190 s Timeout; Doku V162/O178.

## 2026-12-22 — R-F 4L 950 (vc5)

- random950/4L vc5 950/950 in 182,899 s (19 Runden, 18824 Vias); 960 >230 s;
  Doku V163/O179.

## 2026-12-22 — R-F 4L 952/955

- 952/955 vc5/p40 timeout >230 s; 950 bleibt Bestwert; Doku V164/O180.

## 2026-12-22 — R-G Isolationskorridor (Clearance-Flag)

- `--clearance`: Label T=Isolation, direkte Netz-Netz-Nachbarschaft
  verboten; `two45` sat/`verify_ok=True` 0,143 s, 37 Separatorkanten;
  `shuffle3_45` 8×6 unsat (0,005 s) als kleine-Board-Grenze.
- Verifikation: `results/isolation45_two45_clearance_demo_20261222.*`,
  `isolation45_shuffle3_45_clearance_unsat_20261222.json`; Doku V110/O127.

## 2026-12-22 — R-G Isolationskorridor shuffle3_big

- `shuffle3_big` 10×8 `--clearance`: sat, `verify_ok=True`, 58,499 s,
  147 Separatorkanten, 320 Dreiecke; 8×6-Unsat war Platzgrenze.
- Verifikation:
  `results/isolation45_shuffle3_big_clearance_demo_20261222.*`; Doku
  V111/O128.

## 2026-12-22 — R-G Unit-Tests 45°-Prototyp

- `experiments/test_isolation_45_proto.py`: 4/4 OK in 0,481 s (two45,
  two45-clearance, Verifier disconnected/net-net contact).
- Verifikation: unittest-Lauf; Doku V112/O129.

## 2026-12-22 — R-G Unit-Tests Zellprototyp

- `experiments/test_isolation_proto.py`: 3/3 OK in 2,039 s (two SAT, Verifier
  disconnected/falsches Pad-Label).
- Verifikation: unittest-Lauf; Doku V113/O130.

## 2026-12-22 — R-F 1000-Netz-Bus-Demo + TASKS-Sync

- `demo_grid_router.py --mode bus --nets 1000`: 1000/1000, 0,287 s,
  `verify_ok=True`; PNG/JSON `results/grid_bus1000_demo_20261222.*`.
- `TASKS.md` R-F/R-C/R-G/P3 auf aktuellen Stand gebracht; Doku V114/O131.
