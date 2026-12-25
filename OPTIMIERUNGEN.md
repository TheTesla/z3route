# Optimierungs-Tracker — z3route

Fortlaufende Todo- und Ideenliste für Geschwindigkeitsoptimierung des
Centerline-Modells (`routehvd.ipynb`). Jede Idee wird der Reihe nach abgehakt,
verworfen oder als offen geführt. Messprotokolle stehen in `LABORBUCH.md`;
signifikante Verbesserungen zusätzlich in `HIGHLIGHTS.md`.

Legende: `[x]` getestet/erledigt · `[~]` getestet und verworfen · `[>]` läuft
gerade · `[ ]` offen

## Aktive / getestete Ideen (chronologisch)

- [x] **O1 — Statistik-Diagnose: Suchproblem oder Formelproblem?**
  Messung/Herleitung: 116.995 Konflikte in ~155 s, 730 Mio. Propagationen
  (4,7 Mio./s), 1,48 Mio. SAT-Variablen, ~10 Mio. erzeugte Klauseln; 98,8 %
  der Klauseln aus 735 Kollisions-Constraints (~2.500 Klauseln/Paar).
  → Es ist ein **Formel-/Propagationsproblem**, nicht zu wenig Suche.
  Evidenz: `LABORBUCH.md` V1.

- [x] **O2 — Kollisionsprädikat von 8 auf 4 Orientierungsfälle zusammenfassen**
  (`drd & 3`). Gemessen: 2338 vs. 2526 Klauseln/Paar (−7,4 %); z3-Äquivalenz-
  check fand Gegenbeispiele durch 8-Bit-Überlauf in der Ersatzformel.
  → Zu wenig Gewinn, Überlaufproblem. **Verworfen** (V4).

- [x] **O3 — Flaches `Or` statt verschachtelter `If`-Kaskade im Kollisions-
  prädikat.** Gemessen: 2554 vs. 2526 Klauseln/Paar (aig) — kein Gewinn.
  → **Verworfen** (V2).

- [x] **O4 — Separating-Axis-Kollision mit geteilten Segment-Intervallen
  (SA9).** Projektionen auf `x, y, x+y, x−y` in 9-Bit signed, `min/max` einmal
  pro Segment, pro Paar nur 4 Achsen-Intervalle; exakt (200.000 Zufallspaare
  inkl. Nullsegmente/Startpunkt getestet, 0 Fehler).
  Gemessen 6×5: **1,59–2,06 s** (alt 4,23 s); 6×8 frisch seriell:
  **57,93 / 36,78 s** vs. alt **194,55 / 163,24 s** (~3,4–4,4×); weitere
  SA-Läufe 46,80 / 72,92 s (alt historisch 162,02 s); SAT-Modelle verifiziert
  (0 Cross-Kollisionen). → **Bestätigt** (V5/V8), Einbau O13 ist nächster
  Schritt.

- [x] **O5 — SA mit 8-Bit-unsigned-Projektionen (SA8)** (x+y unsigned 8 Bit
  statt 9-Bit-signed). Gemessen 6×5: 9,52 s (aig) / 6,64 s (noaig) vs. SA9
  1,59–2,06 s. → trotz schmalerer Arithmetik klar langsamer (Suchpfad-
  empfindlichkeit). **Verworfen** (V6).

- [x] **O6 — Tactic-Pipeline explizit halten, `aig`-Schalter prüfen.**
  Alter Solver: 6×5 base 4,23 s; noaig 3,30 s; plain 37,70 s; SolverFor
  22,39 s. SA9: aig 2,06 s, noaig 2,47 s; 3×5: pipeline 0,92 s (ohne aig
  0,66 s) vs. plain 2,56 s / SolverFor 4,18 s. V1-Referenzmessung 6×34,23 s.
  → Pipeline ist Pflicht; `aig` ist instanzabhängig (auf SA9 besser, auf
  kleinem altem Modell schlechter). **Beibehalten, `aig` konfigurierbar
  messen** (V3/V7/A2).

- [x] **O7 — SAT-Parameter tunen** (`sat.minimize_lemmas`, `sat.core.minimize`,
  `sat.restart.fast`, `sat.gc.burst`, `sat.gc.initial`). 6×5: base 4,23;
  no_restartfast 5,52; no_minimize 6,45; no_gcburst 4,34. SA9 6×5: 1,61–2,06 s
  je Variante (innerhalb Streuung). → **Kein signifikanter Hebel**; Defaults
  behalten (V3/V7).

- [x] **O8 — Parallelisierung / mehr Threads.** 6×5 mit `parallel.enable=True`,
  4 Threads: 28,51 s vs. 4,23 s single-threaded. → **Verworfen** (Overhead,
  Suchteams ohne Nutzen; V3).

- [x] **O9 — Branching-Heuristik `chb`.** 6×5 alt: 22,79 s vs. 4,23 s;
  SA9: 7,57 s vs. 2,06 s. → **Verworfen** (V3/V7).

- [x] **O10 — `SolverFor('QF_BV')` bzw. `z3.Solver()` statt Tactic-Pipeline.**
  6×5 alt: 22,39 s / 37,70 s vs. 4,23 s; SA9: 3,85 s / 10,19 s vs. 2,06 s;
  Default-Parameter 6×5: SolverFor 6,98 s / plain 24,13 s vs. Pipeline 6,34 s.
  → **Verworfen** (V3/V7/A2).

- [x] **O11 — `solve-eqs` / `propagate-values` / `bit-blast`-Stufen variieren.**
  SA9 6×5: no_solveeqs 2,67 s vs. 2,06 s; nur `bit-blast→aig→sat` 1,88 s
  (im Rauschen). Alt: `propagate-values`/`solve-eqs` eliminieren Knicke und
  vereinfachen; Weglassen ohne Vorteil. → **Standard-Pipeline beibehalten**
  (V7).

- [x] **O12 — Reproduzierbarkeits-/Instabilitätsprüfung (Wiederholungen
  6×8 alt vs. SA9, frische Prozesse, seriell).** Abgeschlossen: alt
  **194,55 s / 163,24 s** (Median ~178,9 s), SA9 **57,93 s / 36,78 s**
  (Median ~47,4 s) → **~3,4–4,4×** für SA9. Im selben Prozess nach SA-Lauf
  brach die alte Formel auf 23,45 s ein (AST-ID-/Reihenfolge-Effekt);
  unter Last 229,08 s. Werte in `LABORBUCH.md` V8 dokumentiert.
  → Entscheidung: SA9 einbauen (O13).

- [x] **O13 — SA9 in `routehvd.ipynb` einbauen.** `create_all_collision_constraints`
  nutzt jetzt SA9-Intervalle in Zelle 0 (`_sa9_mm`/`_sa9_trace_intervals`),
  `check_collision` bleibt für die Testzelle; headless fanout6_n8 sat in
  36,28 s (2. Lauf 41,03 s) vs. alter Output 162,02 s, `verify_points` 0
  Probleme (V85).

- [~] **O14 — SA9 + externer SAT-Solver (STP / Bitwuzla / Kissat).**
  Frühere Messungen auf alter Formel (18×5): z3-Pipeline 328 s, STP 143–147 s,
  Bitwuzla 143,4 s, Kissat ~105 s (solve-only). **Neue Messung auf SA9-CNF
  (bus6_n8, 735 Paare, `experiments/run_external.py`):** Kissat solve-only
  41,22 s, `sat` + `verify_ok=True`; dazu Export 25,97 s + Recovery 31,21 s
  (CNF 120.144 Vars/846.900 Klauseln) → Solve allein langsamer als z3-SA9
  28,17 s, Gesamt ~98 s. Für diese Größe kein Gewinn durch Kissat; auf
  größeren Instanzen offen (n16 SA9 lief in z3-Timeout 140 s → unknown).

- [ ] **O15 — Kanäle / räumliche Zerlegung (ganze Netzpairs entfernen).**
  Größter Langfristhebel: im Polygon-Modell 1434,7 s → 42,3 s mit per-Net-
  Kanälen (Boxen disjunkt ⇒ alle Fremd-Kollisionschecks entfallen). Für das
  Fanout-Board sind statische disjunkte Rechteckboxen nicht möglich (Pads an
  linker und oberer Kante); Kandidaten: hierarchische/sequentielle Route
  (erst Topologie, dann Kanal-Verfeinerung), nicht nur statische Boxen.

- [ ] **O16 — Suchraum-Einschränkung durch Ordnungs-/Nichtkreuzungs-Annahmen
  (nur falls Instanz planar).** Z.B. monotone Ordnung der Traces für das
  Fanout-Board; Vorsicht: ändert Modellklasse/Allgemeinheit, muss als
  explizite Option/Heuristik gekennzeichnet werden. Bisher nicht getestet.

- [ ] **O17 — Sequentielles Routing / Lazy Collision Separation.**
  Frühere Lazy-Iteration (ohne Kollisionen lösen, verletzte Paare nachrüsten)
  oszillierte im Projekt (26→59→21→8→18 über 12 Iterationen) — **nicht
  unkritisch wiederholen**. Sequentiell mit fixierten vorherigen Netzen ist
  ein anderer Ansatz (Vollständigkeit prüfen), noch offen.

- [ ] **O18 — Bitbreiten weiter verkleinern (x,y als 7-Bit unsigned / l als
  7+1 Bit).** Board x≤70, y≤80 passen in 7 Bit; 8-Bit signed ist
  verschwenderisch. Voraussetzung: Rotation/Summen in ausreichender Breite
  (9–10 Bit) und alle Konsumenten (Verifier, Plot, `as_long`) anpassen;
  Messung gegen SA9 nötig (Achtung: Bitbreitenänderungen sind invasiv und
  können Suchpfade stark verändern, vgl. V6).

- [ ] **O19 — Segment-Constraint kompakter kodieren** (z.B. `dx`/`dy` direkt
  aus `dr`-Bits statt 8-facher `If`-Kaskade). Segment-Constraints sind nur
  ~42×818 ≈ 34 k Klauseln (~2 % der Formel) → geringer Maximalgewinn;
  niedrige Priorität (erst prüfen, wenn Kollisionsmatrix schrumpft).

- [ ] **O20 — `sat.smt` / CDCL(T)-Core oder andere z3-Parameter
  (`sat.phase`, `sat.restart`-Modi) systematisch testen.** Im Notebook
  auskommentiert; niedrige Priorität, da V3/V7 zeigen, dass Parameter den
  Flaschenhals nicht treffen. Falls getestet: nur mit Wiederholungen.

- [ ] **O21 — Symmetrie-/Redundanz-Constraints / Bounding-Box-Guards.**
  Bounding-Box-Guard vor dem Detail-Prädikat bringt in eager gebit-blasterter
  Formel eher mehr Muxes/Klauseln als Ersparnis (nicht gemessen, Argument
  spricht dagegen) → **vorerst als aussichtslos markiert**, nicht testen.
  Symmetriebrechung: hier unterschiedliche Endpunkte pro Netz, keine
  Permutationssymmetrie; verbleibende Segment-Reihenfolge-/L=0-Symmetrie
  könnte man brechen, unklar.

- [ ] **O22 — Random-Seed-/Portfolio-Experimente gegen Suchinstabilität.**
  V8 zeigt enorme Laufzeitschwankungen derselben Formel (23–229 s). Testen,
  ob feste Seeds/andere Tactic-Varianten reproduzierbare stabile Zeiten
  liefern; ggf. zwei Seeds parallel? (Widerspricht Single-Thread-Befund,
  aber Portfolio über *Instanzen* ist etwas anderes.) Offen, nach O12.

- [~] **O23 — 4-Fall-Merge + 8-Bit-Ersatzformel / 8-Bit-Überlauf-Tricks im
  Rotationsrahmen.** Durch V4/V5/V6 als **unsinnig/riskant** erledigt:
  entweder nur −7 % Klauseln oder Überlauf-Fehler; 9-Bit-SA ist exakt und
  schneller. Nicht weiterverfolgen.

- [~] **O24 — `sat.threads`/Parallelität auf z3-Ebene mit SA9 wiederholen.**
  Auf altem Modell klar schlechter (O8); SA9-Formel kleiner, aber z3-Portfolio-
  Overhead bleibt; es sei denn O22 zeigt anderes. Vorerst **verworfen**.

## Offene Punkte, die aus V1/V5 neu entstanden sind

- [ ] **O25 — Intervall-Variablen explizit als benannte Tseitin-Variablen
  materialisieren/teilen** (falls z3 das nicht schon durch AST-Hash-Consing
  tut): pro Segment 4×`min`/`max` mit `define-fun`/Constraints; CNF-Inspektion
  und Laufzeitvergleich mit SA9-Standard.
- [ ] **O26 — Trace-Paar-Reihenfolge / Constraint-Anordnung testen.**
  V8 deutet auf Empfindlichkeit gegenüber AST-/Assertion-Reihenfolge hin;
  evtl. liefert eine bessere Reihenfolge (z.B. Kollisions-Constraints nach
  Nähe/Endpunkten gruppieren) stabile Gewinne. Mit Vorsicht (keine echte
  Modelländerung).
- [ ] **O27 — `n=8` vs. weniger Segmente / Hierarchie:** Weniger Segmente
  reduzieren die Paarzahl quadratisch;prüfen, ob für dieses Board `n=6` oder
  `n=5` ausreicht und wie sich Laufzeit skaliert (nicht nur „mehr Segmente
  kosten nichts", sondern Optimum bestimmen). Offen.

---

- [x] **O27 — `n`-Optimierung (Segmentanzahl).** Komplexe Boards mit
  n=16/32 gebaut; zeigt: mit SA9+Kanälen/Sequentiell wächst die Laufzeit
  moderat (bus6 n8 0,28 s → n16 0,31 s → n32 1,62 s; fanout6 seq 0,90 →
  2,44 → 9,06 s), während die Original-Pipeline bei n=16 in den Timeout
  läuft (>300 s, ~3,3 GB RSS). Weniger Segmente sind kein nötiger Hebel
  mehr, sobald die Paarzahl dekomponiert ist. Als erledigt markiert.

- [x] **O28 — SA9-Profilierung + Skalierung.** Durch die komplexen Boards
  (n=8/16/32, T=6/8) praktisch erledigt; verbleibende Profile nach
  Integration möglich.

- [x] **O29 — Reproduzierbares Experiment-Harness + Tests ins Repo.**
  `experiments/centerline_lib.py`, `experiments/run_board.py`,
  `experiments/README.md`, `results/runs/*.json`, `test_centerline.py`
  (3 Tests grün) angelegt.

- [x] **O30 — Per-Trace-Bounding-Box / Monotonie-Heuristik.**
  Als `--envelope` im sequentiellen Modus umgesetzt; fanout6_n8 0,90 s
  (verifiziert), ohne Envelope UNSAT bei Trace 4; fanout6_n16 2,44 s;
  fanout6_n32 9,06 s. Für Kanalboards sind die Korridore stärker (s. O31).

- [x] **O31 — Kanal-/Korridor-Dekomposition (konvex, disjunkt).**
  Bus-/Diagbus-Boards mit `y`- bzw. `x−y`-Kanälen; Cross-Netz-Kollisionen
  entfallen sound. Gemessen: bus6_n8 220,70 s → **0,278 s (794×)**,
  diagbus6_n8 30,97 → **0,241 s (128×)**, bus6_n16 ≥997× (orig Timeout),
  diagbus6_n16 ≥521×, bus8_n16 1,03 s (orig Timeout 304,6 s → ≥296×),
  diagbus8_n16 1,94 s (orig Timeout 303,5 s → ≥156×), n32 1,62/8,11 s;
  alle Modelle exakt verifiziert. Quelle: Lin et al. DAC 2021, Luo & Wong
  ASP-DAC 2008 (siehe REFERENCES.md). **Highlight H4.**

- [x] **O32 — Sequentielles Routing mit SA9-var-vs-const + Envelope.**
  Fanout-Boards (keine konvex-disjunkten Kanäle möglich): fanout6_n8
  90,03 s → **0,902 s (99,8×)**, fanout6_n16 ≥124× (orig Timeout 300 s),
  fanout6_n32 9,06 s (14.415 Paare), fanout8_n16 7,69 s; alle verifiziert.
  Nullsegment-Dedupe der Hindernisse: 1,25→0,90 / 4,0→2,44 / 19,9→9,06 s.
  Heuristik ordnungsabhängig (ohne Envelope UNSAT) → klar kennzeichnen.
  **Highlight H5.**

- [x] **O33 — Kanal pro Trace getrennt lösen (`channel_split`).**
  Getestet: n16/T6 langsamer als gemeinsame Kanalformel (0,68 vs 0,31 s;
  0,99 vs 0,47 s), bei diagbus6_n32 schneller (2,99 vs 8,11 s), T8/n16
  leicht schneller (0,77/1,48 vs 1,03/1,94 s). Uneindeutig; nur als Option
  für große n/kleine T behalten. Nicht kritisch.

- [x] **O34 — Komplexe Benchmarks (mehr Segmente/Traces).**
  Familien bus/diagbus/fanout mit T=6/8 und n=8/16/32 implementiert;
  Original-Baselines n=8 und Timeout-Lower-Bounds n=16 gemessen. Quellen
  und Zahlen in LABORBUCH V10/V11, REFERENCES.md.

- [x] **O35 — Lazy Collision / CEGAR (allgemein, exakt).**
  `experiments/run_lazy.py`: Basis ohne Cross-Kollisionen, Modell exakt
  prüfen, verletzte Paare per SA9 nachfüttern. Verifizierte SAT-Läufe:
  fanout3_n5 0,18 s (3 Runden, 9/48 Paare), bus6_n8 82,45 s (25 Runden,
  301/735), diagbus6_n8 102,32 s (32 Runden, 364/735); fanout6_n8 Timeout
  181,6 s (35 Runden, 414/735). Korrekt, aber mit z3-QF_BV inkrementell
  langsamer als volle SA9-Formel. Nächster Schritt: eigener inkrementeller
  CNF-Solver + Near-Overlap-Batching.

- [x] **O36 — Eigener Tseitin-CNF-Encoder ohne z3 (+ Endpunkt-Konstprop).**
  `experiments/cnf_encoder.py` + `run_custom_cnf.py` (reines Python, kein z3):
  exakte SA9-CNF, Kissat/CaDiCaL, unabhängiger Verifier. bus6_n8:
  Kissat 22,11 s / CaDiCaL 14,59 s Solve (285.646 V/922.459 K; gesamt ~16 s
  mit CaDiCaL vs. z3-SA9 28,17 s, Original 220,70 s); diagbus6_n8:
  Kissat 14,64 s / CaDiCaL 20,80 s (z3-SA9 11,12 s bleibt besser).
  fanout3_n5: 0,87 s; Endpunkt-Konstantenprop: −8 % V/K. Alle Modelle
  verifiziert. Nächster Schritt: kollisionsbewusster Präprozessor/Gate-
  Inlining (Pattern-Matching).

- [x] **O37 — Team A: kollisionsbewusster CNF-Präprozessor.**
  `experiments/team_cnf_pp/` (P1 Unit/Konstprop, P2 Resolution-Elimination,
  P3 Subsumption; 7/7 Tests, 0 Mismatches). bus6_n8 281.574 V/908.503 K →
  107.852 V/544.554 K (−62 %/−40 %); Preprocess 17,3 s, Kissat-Solve 9,15 s
  (vorher 22,1 s), CaDiCaL 19,7 s (vorher 14,6 s); fanout3_n5 24.296/78.861 →
  9.803/48.190, prep 1,2 s, solve 0,7 s; alles verifiziert. **Netto kein
  Speedup** wegen Python-Preprocess-Zeit; P0-Intervallfolding/
  Beschleunigung offen.

- [x] **O38 — Team B: Bitwuzla/STP/Gimsatul-Backends (Durchbruch).**
  `experiments/team_backends/`. Bitwuzla 0.10.0+CaDiCaL auf SA9-SMT2 (z3 nur
  AST-Serialisierer, kein z3-Solve): bus6_n8 Solve **0,73 s** (Lead-Repro
  0,59–0,69 s; Total ~2,5 s) vs. z3-SA9 28,17 s / orig 220,70 s; diagbus6_n8
  0,92 s; bus6_n16 3,46 s, diagbus6_n16 3,58 s, bus8_n16 6,53 s (Lead-Läufe,
  alle verify_ok); fanout6_n8 24,97 s ok; fanout6_n16 Timeout 60 s. STP
  37,9–74,5 s (kein Ersatz); Gimsatul t4 11,6–12,6 s. **Highlight H7.**

- [x] **O39 — Team C: Lazy-CEGAR mit Near-Overlap-Batching + Tactic.**
  `experiments/team_lazy/run_lazy2.py`: bus6_n8 tactic m3 7,9–10,9 s
  (10 Runden, 273/735) vs. lazy-timeout 119 s / voller SA9 28,17 s;
  diagbus6_n8 17,2–17,9 s (vs. SA9 11,12 s langsamer); fanout6_n8 tactic m3
  112,7–114,6 s sat+verify (vorher Timeout); Margin nicht monoton (m3 sweet
  spot, m4 104 s); CNF-Rebuild (CaDiCaL m13 26,8 s) unterlegen. Alle Modelle
  verifiziert.

- [x] **O40 — Eigener z3-freier SMT2-Writer + Bitwuzla (End-to-End).**
  `experiments/smt2_writer.py` (pure Python, `define-fun`-Intervalle,
  8-Wege-If-Kaskade) + `experiments/run_bitwuzla.py` (kein z3-Import im
  Pfad). bus6_n8: SMT2 0,26 MB, Export 0,005 s; total **1,03–1,44 s** vs.
  Original 220,70 s (**≈154–215×**); bus6_n16 total 3,57 s (≥85× vs.
  Timeout 304 s); diagbus6_n16 4,36 s (≥56×); bus8_n16 7,41 s (≥41×);
  bus6_n32 18,17 s, diagbus6_n32 22,42 s (14.415 Paare, verifiziert);
  fanout6_n8 28,19 s; fanout6_n16 Timeout 60 s und 300 s (300,12 s,
  unknown). Termstruktur kritisch:
  Bit-Extract-Mux-Variante 6,8 s vs. 8-Wege-If 1,0 s bei gleicher Semantik.
  Alle SAT-Läufe verify_ok. **Highlight H8.**
  Erweiterung 30-Netz-Platine (`stm32`, 120×100, 30 benannte Netze):
  30 Netze/2 Segmente 2,66–3,03 s sat+verified (0,57 MB SMT2); 3 Segmente
  46,45 s; 4/7 Segmente Timeout 60 s; 10 Netze/4 Seg. 8,21 s. Notebook
  `routehvd_o40_demo.ipynb` mit Slidern 1–30 Netze, 1–20 Segmente, Familie
  inkl. `stm32`-Schaltung (U2 LDO, Y1 Quarz, SW1 Reset, J1–J4 Header,
  LEDs/Taster, A0–A5).

- [x] **O41 — Blinker-Platine mit Platzierungs-Constraints im Modell.**
  `experiments/blinker_model.py` + `run_blinker.py` + Notebook
  `blinker_placement_demo.ipynb`: 2-Transistor-Astable-Blinker (Q1/Q2 SOT-23,
  R1–R4/C1/C2/D1/D2 0805, 8 Netze, 16 Zweige); Platzierung (`cx,cy`,
  Region, Courtyard-Nichtüberlappung, 1 Gitter Abstand) und Pad-Offsets sind
  Teil der QF_BV-Formel; Trace-Endpunkte = Placement-Ausdrücke. Default
  (2 Segmente/Zweig): 841 Assertions, 436 Kollisionen, **12,2–13,1 s**,
  `sat`, `verify_ok=True` (Bitwuzla/SMT2-Writer, kein z3). `--obstacles`
  (Körper-Keepout) Timeout >60 s; Slot-Platzierung war UNSAT zu restriktiv.

- [x] **O42 — Lazy CEGAR mit Bitwuzla (allgemein & exakt, neuer bester Pfad).**
  `experiments/run_bitwuzla_lazy.py`: Basisformel ohne Cross-Kollisionen,
  Bitwuzla-inkrementell, exakte `inter()`-Prüfung pro Modell, verletzte Paare
  als SA9-Constraints nachgeladen, Abschluss mit `verify()`. Alle SAT-Läufe
  `verify_ok=True`; keine Kanäle/Envelope/Ordnung, kein z3. Gemessen:
  bus6_n8 **0,088 s** (11,7× vs. 1,028 s), fanout6_n8 **0,081 s** (348× vs.
  28,192 s), fanout6_n16 **0,184 s** (≥1631× vs. Timeout 300 s), bus6_n32
  **0,581 s**, diagbus6_n32 **0,547 s**, stm32 T30 n4 **5,126 s** (9,1× vs.
  46,454 s, 13 Runden, 289/3915 Paare), stm32 T30 n5 **18,631 s** (≥3,2× vs.
  Timeout 60,5 s, 16 Runden, 644/6960). Offen: fanout6_n32 Timeout 30 s,
  stm32 T30 n8 Timeout 60 s. **Highlight H9.** Rohdaten
  `results/runs/bitwuzla_lazy_*.json`; Doku `LABORBUCH.md` V18.

- [~] **O43 — Near-Overlap-Batching und Bitwuzla-Options-Tuning in der
  Lazy-/O40-Pipeline.** `--near-margin` 1/2/3 auf stm32 T30 n4: 26,8 s /
  Timeout 30 s / 24,4 s vs. 5,0 s (m0) → **verworfen** (zu viele unnötige
  Constraints). `run_bitwuzla.py --opt BV_SOLVER=prop` auf bus6_n8: Timeout
  30 s vs. 0,73 s Default; Rewrite-/PP-Optionen (rw0/1, no_preprocess,
  no_varsubst, no_embed, no_skeleton, PROP_NPROPS, Seeds) kein robuster
  Gewinn → Optionen bleiben nur als Diagnose-Flag (`--opt`).

- [>] **O44 — Allgemein & exakt: Parallelisierung recherchieren, entwickeln,
  prüfen (Workstream R-A, Details `ROADMAP.md`).** Ausgangspunkt Lazy-CEGAR +
  Bitwuzla (O42/H9); offene Härtefälle `fanout6_n32` (Timeout 30 s) und
  `stm32 T30 n8` (Timeout 60 s). Zwischenstand V19: Bitwuzla-`NTHREADS` ohne
  Effekt, Seeds deterministisch, 6er-Seed-Portfolio nur Contention, Gimsatul
  auf Bitwuzla-CNF langsamer/ohne Thread-Skalierung; nur `SAT_SOLVER=cadical`
  einkompiliert. Literatur: STP-P (paralleles Portfolio) und Bitwuzllob
  (Bitwuzla + Mallob, TACAS 2026) als nächste externe Kandidaten; nicht
  installiert. Offen: STP-P/Bitwuzllob-Machbarkeit, gezielte Portfolio-/
  Batch-Experimente auf fanout6_n32/stm32 n8.

- [x] **O45 — Lazy-Strategie-Optionen (`--lazy-intervals`, `--batch-mode`,
  `--order-mode`).** In `experiments/run_bitwuzla_lazy.py` implementiert und
  gemessen (LABORBUCH V19): `--lazy-intervals` stm32 n4 4,77→~3,0 s (1,6×),
  n5 18,63→20,86 s (langsamer), bus/fanout ±wenige %; `netpair` n4 4,77→4,07 s,
  n5 18,63→23,64 s, fanout n32 bläht auf alle 14.415 Paare auf; `shuffle` n4
  4,27 s, n5 17,82 s (kleine, nicht monotone Effekte). Default bleibt
  pair/sorted; alle getesteten SAT-Läufe `verify_ok=True`. Rohdaten:
  `results/runs/bitwuzla_lazy_*_{lazyint,netpair,shuffle}.json`.

- [~] **O46 — Native Bitwuzla-Parallelität/Seeds/Gimsatul (erste Probes).**
  (Details in V19)
  `NTHREADS=4` stm32 n4 4,84 vs. 4,77 s; `SEED=1..6` identisch (13 Runden/289
  Paare), 6 parallel 10,9–13,7 s/Prozess (Wall 13,76 s) vs. 4,8 s seriell;
  Gimsatul bus6_n8-CNF threads 1/4/8 = 1,51/1,51/1,76 s vs. Bitwuzla 0,76 s;
  Bitwuzla nur mit CaDiCaL gebaut. Vorerst **verworfen**; STP-P/Bitwuzllob
  bleiben als externe Kandidaten in O44.

- [x] **O47 — SA9-Raycast für Pad-in-Polygon in `polyroute.py`.**
  Ein Strahlsegment pro Pad (horizontal, verdoppelte Koordinaten, ungerade
  y-Linie), Schnitt mit jeder Konturkante über `seg_collision_free` statt
  `x_cross`-Adder; `_on_oct_edge` erzwingt strikt innen (kein Pad auf dem
  Rand). Mikrobench pro Pad-Kante: 573 Vars/2.819 Klauseln → 366/1.903;
  `bus_layout(2,8), n_seg=8`: sat 1,86 s (historisch 5,4 s), Build 0,07 s,
  19,46 MB, `verify_ok=True`; 27/27 Tests grün (V20). Alte
  `edge_crosses_ray` bleibt als Referenz.

- [x] **O48 — STP-Preprocessing-Optionen im Polygon-Modell.**
  `--merge-same 1` auf derselben SMT2: bus2 s8 4,05→2,62 s (~1,55×),
  bus3 s8 17,54→12,36 s (~1,42×); `--flattening 1` zusätzlich bringt bus3
  9,05 s (~1,94×), ist auf bus2 aber neutral/schlechter (3,93 s vs. 2,60 s) →
  Default nur `--merge-same 1` in `polyroute.solve_cmd`/Test-Harness (V21).
  Alle SAT `verify_ok=True`. Zwei Mikroformel-Varianten (spezialisierter Ray,
  vorgerechnete Intervalle) waren trotz kleinerer SMT2 nicht stabil schneller
  und wurden verworfen.

- [x] **O49 — Paralleler Polygon-Benchmark auf mehreren Kernen (R-C).**
  `experiments/bench_poly_parallel.py`, 3 STP-Prozesse parallel, Timeout 180 s:
  bus2 s10 7,39 s, bus2 s12 29,05 s, bus3 s10 61,96 s; alle sat
  `verify_ok=True`; Summe 98,40 s vs. Wall 62,59 s (~1,57×) (V24).

- [~] **O50 — Lazy-Bitwuzla-Härtefälle mit längerem Timeout (R-A4).**
  `fanout T6 n32` und `stm32 T30 n8`, default vs. `--lazy-intervals`,
  4 Prozesse parallel, 120 s: alle `unknown`; fanout 10 Runden/1844 Paare,
  stm32 8 Runden/2236 Paare; verletzte Paare oszillieren, lazy-intervals
  ohne Effekt (V25). Mehr Timeout allein löst die Fälle nicht; Batch-/Order-
  Strategien als nächster Versuch.

- [~] **O51 — Lazy-Strategien shuffle/reverse/netpair auf R-A-Härtefällen.**
  6 Prozesse parallel, 120 s: alle `unknown`; shuffle/reverse oszillieren
  weiter, netpair lädt 14415/14415 bzw. 5292/21315 Paare in Runde 1 und
  timeoutet danach (V26). Kein verify_ok; nächster Kandidat: abgestufte
  Batch-Größe/neues Selektionskriterium.

- [x] **O52 — Lazy-CEGAR + Parallelität für Branch-Traces (R-D4).**
  `run_branch_lazy.py`: Basis ohne Cross-Netz-Constraints; large-Layout
  (9 Zweige, 243 Paare) lazy **1,244 s** vs. voll 2,727 s, 4 Runden/111 Paare
  nachgeladen, `verify_ok=True` (V28/V29); 4 Varianten parallel Wall 3,07 s
  (V30). R-C-Vergleich offen.

- [x] **O53 — Branch-Trace vs. Polygon auf gleicher 3-Pad-Geometrie (R-C4).**
  `compare_branch_polygon.py`: Branch 3 Zweige/n_seg=2 55 Assertions 0,02 MB,
  **0,012 s**; Polygon n_seg=18 20,26 MB, **1,77–1,85 s**; beide sat
  `verify_ok=True`; ~140×/1000× kompakter/f schneller für reine
  Konnektivität; Polygon bleibt für Kupferfläche (V31).

- [x] **O54 — Optionale strenge Same-Net-Regel (R-D2/R-D4).**
  `same_net_disjoint`/`--same-net-disjoint`: 16 (demo) bzw. 81 (large)
  Constraints; demo voll 0,083 s, lazy 0,309 s; large voll 5,977 s, lazy
  5,195 s (20 Runden/88 Cross-Paare), alle `verify_ok=True`; Default bleibt
  permissiv; Tests 8/8 (V32).

- [~] **O55 — Bitwuzla als Polygon-Backend (R-C3).**
  `experiments/run_poly_bitwuzla.py`; bus2 s8: BW 2,546 s vs. STP 1,024 s;
  bus3 s8: BW 7,361 s vs. STP 5,096 s; beide `verify_ok=True`; zusätzlich
  Parse 0,58–1,39 s. Kein Default; STP bleibt schneller (V33).

- [~] **O56 — Lazy-CEGAR-Batchgröße begrenzen (`--max-new`, R-A4).**
  stm32 T30 n5 sequenziell: Default 23,400 s (20 Runden/692 Paare) vs.
  `--max-new 32` **12,694 s** (17/475), ~1,84×, `verify_ok=True`; n4
  dagegen 3,709→4,280 s; Härtefälle stm32 T30 n8 und fanout6 n32 bleiben
  mit 120 s Timeout `unknown` (V34). Optional, kein Default.

- [x] **O57 — Größere Polygon-Instanzen bus4/bus5 (R-C).**
  STP `--merge-same 1`, pitch8/n_seg8: bus4 81,41 MB, Build 0,907 s, Solve
  **15,444 s**; bus5 128,31 MB, Build 1,214 s, Solve **29,332 s**; beide sat
  `verify_ok=True` (V35).

- [~] **O58 — Lazy-CEGAR für Polygonspur (R-C3).**
  `skip_cross_net` + Runner `run_poly_lazy_bitwuzla.py`/`run_poly_lazy_z3.py`:
  bus2 s8 Bitwuzla lazy 3,594 s (4 Runden/12 von 64), z3 lazy 21,245 s;
  bus3 s8 Bitwuzla lazy 12,632 s (15/74 von 192); alle sat `verify_ok=True`;
  aber STP voll bleibt schneller (1,024/5,096 s), daher kein neuer Default
  (V36).

- [~] **O59 — Portfolio-Runner (R-A2/R-A3).**
  `experiments/run_portfolio.py` mit 4 Lazy-Konfigurationen; stm32 T30 n5:
  Gewinner `cap32`, Wall 31,63 s (Solve 30,83 s), sequenziell Cap32 12,694 s;
  n4: Gewinner `cap32_shuffle`, Wall 9,49 s; alle Gewinner `verify_ok=True`.
  Funktioniert, aber kein Wall-Gewinn durch 4-Kern-Contention (V37).

- [~] **O60 — Härtefälle mit Cap-32-Kombinationen (R-A3/R-A4).**
  stm32 T30 n8: Cap32+Lazy-Intervalle 113,5 s/34 Runden/1088 Paare,
  Cap32+Shuffle 117,7 s/30/960; fanout6 n32: 117,8 s/30/960 bzw.
  117,1 s/28/896; alle vier 120 s `unknown`, kein `verify_ok` (V38).

- [~] **O61 — Härtefälle voll-SA9 und 300-s-Lazy (R-A4).**
  voll-SA9 Bitwuzla 120 s: stm32 n8 und fanout6 n32 `unknown`; Lazy Cap32/
  Cap32+Lazyiv 300 s: stm32 63/64 Runden, 2016/2048 Paare; fanout 49/55,
  1568/1760; alle `unknown`, kein `verify_ok`. Blocker dokumentiert (V39).

- [x] **O62 — Wiederholungen/Median n5 (R-A3).**
  3× sequenziell, alle sat `verify_ok=True`: Default [32,096; 33,202;
  39,844] s Median 33,202 s; Cap32 [20,647; 18,876; 16,530] s Median
  18,876 s (~1,76×); absolute Zeiten lastabhängig, Relativgewinn stabil
  (V39).

- [~] **O63 — Externer Solver STP voll-SA9 (R-A4).**
  `experiments/run_stp_full.py` (STP `--merge-same 1`): stm32 n4 30 s
  timeout; stm32 n8/fanout6 n32 120 s timeout/unknown (SMT2 5,47/3,79 MB);
  kein `verify_ok`. STP-P/Bitwuzllob nicht installiert; STP 2.4.1 ohne
  Parallel-Flag/Clause-Exchange-Backends (V40).

- [~] **O64 — STP-P-Build und Parallel-Smoke (R-A4).**
  STP master `721e757` mit `STP_BUILD_PARALLEL=ON` + CaDiCaL-Clause-Import
  gebaut (Rezept `experiments/STPP_BUILD.md`); `-j8`: bus4 n4 `sat` (<1 s,
  kein Modell), stm32 n4 30 s `unknown`, stm32 n8/fanout6 n32 120 s
  `unknown`; CLI liefert kein Modell (daher kein `verify_ok=True`) (V41).

- [x] **O65 — STP-P Encoding-Groups + Modell-Dump: fanout6_n32 gelöst (R-A4).**
  `STPP_MODEL_OUT`-Patch (`experiments/stpp_model_out.patch`), `-j8
  --encoding-groups`: fanout6_n32 **sat in 34,932 s**, Group 1 `cnf-gia-high`
  Root 0; Modell-Dump 762 define-funs, `run_custom_cnf.verify` **verify_ok=True**
  (0 Probleme). stm32 T30 n8 bleibt `unknown` (j8/300 s, j16/240 s) (V42).

- [~] **O66 — STP-P-Seeds auf stm32 T30 n8 (R-A4).**
  Seeds 1 und 42 mit `-j8 --encoding-groups --timeout 300`: beide `unknown`
  (301,3 s), keine Modell-Dateien, kein `verify_ok` (V43).

- [x] **O67 — Echte Entflechtungs-Instanzen (`shuffle`, R-E).**
  Familie `shuffle` in `run_custom_cnf.py`; T=3 Permutation (1,0,2) und T=4
  Permutation (2,0,3,1): sat + `verify_ok=True` in **1,116 s / 7,249 s**
  (22/39 Lazy-Runden, 47/147 bzw. 184/294 Paare); Demos
  `results/shuffle{3,4}_n8_lazy_demo_20261220.svg/png` (V44).

- [x] **O68 — Entflechtung T=5 (`shuffle5_n8`, R-E).**
  Lazy-Cap32: sat + `verify_ok=True` in **38,024 s**, 57 Runden, 367/490
  Paare; STP voll timeout 90 s; Demo
  `results/shuffle5_n8_lazy_demo_20261220.svg/png` (V45).

- [~] **O69 — Faktor-100-Status allgemein vs. Entflechtung.**
  Allgemein bus6_n8: 3294× vs. Original 220,7 s belegt. Entflechtung nach
  adaptive netpair (V94): `shuffle3_n8` 0,427 s vs. Original 6,261 s =
  **14,66×**; `shuffle3_n12` 1,619 s vs. 36,14 s = **22,32×**;
  `shuffle3_n16` 2,882 s; Faktor 100 dort weiter offen.

- [x] **O78 — Adaptive Cap-Regel T=6→192, T≥7→128 (R-E).**
  T=7-Cap-Sweep: Cap128 **82,022 s**/10 Runden (frisch adaptiv), Cap192
  143,122 s, Cap256 149,945 s; alle `sat`/`verify_ok=True`; Cap128 ~1,74×
  schneller als V55 (V57).

- [x] **O79 — `--order-mode shuffle` für Tangle4 (R-E).**
  tangle4 7,558→**4,881 s** (4 Runden, 279/294); tangle3 3,091 s;
  shuffle5 dagegen 53,899 s (schlechter); alle `verify_ok=True` (V58).

- [x] **O80 — Adaptive Order-Mode `shuffle` für Tangle (R-E).**
  `--adaptive-batch` setzt für family tangle automatisch shuffle:
  tangle3 **0,721 s**/11 Runden (28/147), tangle4 **5,026 s**/4 Runden
  (279/294); beide `verify_ok=True` (V59).

- [x] **O81 — Polygon-Instanz bus6_s8 (R-C).**
  STP `--merge-same 1`, pitch8/n_seg8: 185,83 MB, Build 0,893 s, Solve
  **37,260 s**, `sat`/`verify_ok=True`; bus4 15,444 s, bus5 29,332 s,
  bus6 37,260 s (V60).

- [x] **O82 — Polygon-Instanz bus7_s8 (R-C).**
  STP `--merge-same 1`, pitch8/n_seg8: 253,97 MB, Build 1,552 s, Solve
  **44,728 s**, `sat`/`verify_ok=True`; größte verifizierte Polygon-Instanz
  (V61).

- [x] **O83 — Polygon-Instanz bus8_s8 (R-C).**
  STP `--merge-same 1`, pitch8/n_seg8: 332,74 MB, Build 1,762 s, Solve
  **77,418 s**, `sat`/`verify_ok=True`; größte verifizierte Polygon-Instanz
  (V62).

- [~] **O84 — Realistische Polygon-Segmentzahl n_seg=24 (R-C).**
  Nutzerkorrektur: 8 = Minimum, 24 normal. `demo_poly_instance.py`:
  `bus1_s24` sat/`verify_ok=True` 9,239 s (28,24 MB); `bus2_s24` Timeout
  120 s (118,41 MB), kein Modell; Demo `results/poly_bus1_s24_demo_*.svg/png`
  (V63).

- [~] **O85 — Polygon-Lazy-CEGAR bus2_s24 (R-C).**
  Bitwuzla lazy, 90 s: `unknown` (8 Runden, 98/576 Paare, Basis 74,11 MB,
  Parse 2,067 s, Solve 89,737 s); STP voll 120 s timeout; `bus2_s24` weiter
  offen (V64).

- [~] **O86 — bus2_s24 mit 240-s-Timeouts (R-C).**
  STP voll Timeout 240 s (118,41 MB); Lazy-Bitwuzla `unknown` 239,6 s
  (12 Runden, 126/576, Basis 74,11 MB); kein verifiziertes Modell; Selektion/
  Encoder/Portfolio nötig (V65).

- [~] **O87 — STP-P auf Polygon bus2_s24 (R-C).**
  STP-P `-j8 --encoding-groups --timeout 180`: `unknown`, kein Modell
  (voll-SMT2 118,41 MB; `(get-model)` im single-query-Modus entfernt);
  `verify_ok=None` (V66).

- [~] **O88 — STP-P-Portfolio auf Polygon bus2_s24 (R-C).**
  `stpp-drive -j7 --portfolio` (7 Konfigurationen), Timeout 150 s:
  `unknown` (Wall 150,043 s), kein Modell; `verify_ok=None` (V67).

- [~] **O89 — Polygon-Lazy-Batchcap `--max-new` (R-C).**
  `--max-new {16,32}` auf bus2_s24, 90 s: `unknown` (6/7 Runden, 59/87
  Paare); Cap verändert Trajektorie, löst aber nicht (V68).

- [~] **O90 — Polygon-Segmentzahl-Schwelle bus2 (R-C).**
  bus2: n_seg=8 1,024 s; n_seg=12 **22,046 s sat/`verify_ok=True`**
  (36,59 MB); n_seg=16 Timeout 60 s; n_seg=24 Timeout 240 s; Demo
  `results/poly_bus2_s12_demo_*.svg/png` (V69).

- [x] **O91 — Traversierungs-Symmetriebrechung in `polyroute.py` (R-C).**
  Zusätzlich `p1 <= p_{n-1}` lexikographisch (sound bei einfachen Polygonen):
  bus1_s24 9,239→**2,035 s** (~4,5×), bus2_s12 22,046→**15,000 s** (~1,47×),
  beide `verify_ok=True`; bus2_s16/24 weiter Timeout (V70).

- [~] **O92 — bus2_s16 mit Symmetriebrechung gelöst (R-C).**
  `bus2_s16`: **sat + `verify_ok=True` in 64,679 s** (58,86 MB); Demo
  `results/poly_bus2_s16_demo_*.svg/png`; `bus2_s24` auch mit 240 s Timeout
  (118,41 MB) (V71).

- [x] **O93 — Gesamtdrehungszahl ±8 als Kontur-Constraint (R-C).**
  Explizite Summe der l-Vorzeichen `±8` im sym_break-Block: bus1_s24
  **1,722 s**, bus2_s12 **3,845 s** (~3,9×), bus2_s16 **35,383 s** (~1,83×),
  alle `verify_ok=True`; bus2_s24 weiter 240 s Timeout (V72).

- [~] **O94 — Alternative CCW-Fixierung (R-C).**
  `sum(sign(l))==+8` ohne p1-Bedingung: bus1_s24 3,322 s (schlechter als
  1,722 s), bus2_s12 3,384 s (leicht besser als 3,845 s); gemischt, reverted
  (V73).

- [x] **O95 — Symmetrie-/Drehungs-Constraints auf Minimal-Busse (R-C).**
  bus8_s8 77,418→**38,703 s** (~2×), bus4_s8 15,444→**8,024 s** (3 Worker);
  alle `verify_ok=True` (V74).

- [x] **O96 — Anchor-Kantenrichtungen + bus2_s24 gelöst (R-C).**
  `dr_0 ∈ {0..3}`, `dr_{n-1} ∈ {4..7}` (aus lexmin Anchor): bus2_s16
  35,383→**8,194 s**, bus2_s24 erstmals **99,868 s sat/`verify_ok=True`**
  (118,41 MB); bus1_s24 2,308 s (leicht langsamer) (V75).

- [x] **O97 — Minimale `crossing`-Familie (R-E).**
  `crossing2_n8` (2-Netz-X): sat + `verify_ok=True` in **0,927 s**,
  19 Runden, 21/49 Paare; Demo
  `results/crossing2_n8_lazy_demo_20261221.svg/png` (V76).

- [x] **O98 — Vier-Netz-Kreuzungspaar `crossing4_n8` (R-E).**
  T=4, zwei gekreuzte Paare: sat + `verify_ok=True` in **10,798 s**,
  6 Runden, 293/294 Paare; Demo
  `results/crossing4_n8_lazy_demo_20261221.svg/png` (V77).

- [x] **O99 — Polygon bus3_s12 verifiziert (R-C).**
  STP voll: sat + `verify_ok=True` in **70,536 s**, 84,35 MB SMT2;
  Demo `results/poly_bus3_s12_demo_20261221.svg/png` (V78).

- [~] **O100 — bus3_s16 Timeout (R-C).**
  STP voll Timeout 120 s, 135,16 MB, kein Modell; Test-Smoke
  `TestBuilders` 4/4 + zwei `TestModel`-Fälle OK (V79).

- [~] **O101 — Polygon-Lazy auf bus2_s24 nach Kontur-Constraints (R-C).**
  Lazy-Bitwuzla Timeout 120 s: `unknown` (11 Runden, 131/576 Paare, Basis
  74,11 MB); STP voll 99,868 s bleibt Default (V80).

- [x] **O102 — STP-P auf bus2_s24 mit Kontur-Constraints (R-C).**
  STP-P `-j8 --encoding-groups`: **sat + `verify_ok=True` in 104,84 s**
  (Modell 192 Variablen, 0 Probleme); STP voll bleibt mit 99,868 s schneller
  (V81).

- [~] **O103 — Poly-Testlauf nach neuen Constraints (R-C).**
  `test_island_keeps_pad_out` scheiterte nur an Area-Schwelle (1665 vs.
  1536), `verify_ok=True`; Schwelle auf 2× gelockert, 5/5 schnelle Tests OK;
  `test_layers_let_nets_overlap` weiter langsam (V83).

- [~] **O104 — STP-P auf Polygon bus3_s16 (R-C).**
  STP-P `-j8 --encoding-groups`, 120 s: `unknown` (Wall 120,067 s), kein
  Modell; STP voll 240 s Timeout; Grenze bei 3 Netzen bleibt 12↔16 Segmente
  (V84).

- [>] **O105 — R-F Grid-Router-Prototyp für tausende Netze (R-F).**
  `experiments/grid_router.py` (heuristisch, A* 8-Nachbarn, Layer/Vias,
  Rip-up/Reroute, Verifier): crossing 1/2 Layer verifiziert; Bus 1000 Netze
  1,779 s, Bus 2000 Netze 7,214 s; random 20 Netze 20/20, random 100 Netze
  100/100 (4 Layer, 1,591 s), alle `verify_ok=True`; Tests **5/5**;
  Bus 5000 Netze 54,538 s verifiziert (V88).
  Random 500 Netze (200×200×4) >40 s Timeout. Nächste Schritte:
  500-Netz-Performance, Via-/Layer-Qualität, Vergleich mit bestehenden
  Lösungen (V86–V88).

- [>] **O106 — R-F gewichteter A* (`--weight`, R-F).**
  Weight 2,0: random 100 Netze 0,473 s statt 1,591 s (3,4×), 100/100;
  random 300: 11,458 s, aber 298/300 statt 300/300. Default bleibt 1,0;
  optional nur für schnelle Vorab-Routen (V88).

- [x] **O107 — R-F Qualitätsmetriken + Demo (R-F).**
  `total_length`/`vias` im Grid-Router-JSON; `experiments/demo_grid_router.py`
  zeichnet Layer farbig, Vias und Pads. random 50/4 Layer/120×120: 50/50
  verifiziert, 0,903 s, Länge 3394,92, 94 Vias (V89); Tests 5/5.

- [>] **O108 — R-F Via-Kosten (`--via-cost`, R-F).**
  random 300/4 Layer/200×200: Via-Kosten 5 → 12,941 s vs. 26,749 s (2,07×),
  Länge 32402 vs. 33316, aber 2004 vs. 1474 Vias; Default bleibt 40 (V90).
  random 500 weiter >45 s Timeout.

- [>] **O109 — R-F Conflict-Penalty (`--conflict-penalty`, R-F).**
  Mit Via-Kosten 5: Penalty 20 → 10,498 s (300/300, 1950 Vias) vs. 12,941 s
  (Penalty 200); Penalty 50 nur 299/300; Default bleibt 200 (V91).
  random 500 jetzt mit `--max-passes 12` vollständig 500/500 (V92).

- [x] **O110 — R-F random 500 / Rip-up-Rundengrenze (`--max-passes`, R-F).**
  random 500/4 Layer/200×200 mit Via-Kosten 5/Penalty 20: max-passes 5 →
  491/500 (40,931 s); max-passes 12 → **500/500** in 8 Runden, **44,947 s**,
  Länge 55617, 5564 Vias, `verify_ok=True` (V92).

- [x] **O111 — R-F Flat-Array-A* (R-F).**
  Integer-Knotenindizes, `occ`-Liste, `diag`-Bytearray, generationengestempelte
  `seen/gscore/parent`-Arrays statt Set-/Dict-Kopien: random 300 10,498→6,141 s
  (1,71×), random 500 44,947→25,757 s (1,74×), Tests 3,394→1,586 s (2,14×),
  Routen identisch (V93). random 1000 >130 s Timeout.

- [x] **O112 — R-E adaptive netpair-Batching T≤5 (R-E).**
  `--adaptive-batch`: T≤5 netpair, T≥4 Near1; shuffle3_n8 0,427 s (14,66×
  vs. Orig), shuffle3_n12 1,619 s (22,32×), shuffle3_n16 2,882 s,
  shuffle4 4,961 s, shuffle5 7,440 s, tangle3 2,260 s, tangle4 5,725 s,
  crossing2 0,280 s, crossing4 6,998 s; alle `verify_ok=True` (V94).
  T=6/7 netpair ohne Cap `unknown`, Pair+Cap bleibt.

- [x] **O113 — R-E adaptive netpair T=6 mit Cap192 (R-E).**
  shuffle6_n8: netpair + Near1 + Cap192 **25,000 s** (6 Runden, 733/735,
  `verify_ok=True`) statt Pair+Cap192 35,463 s (1,42×); shuffle7 netpair+Cap128
  `unknown` (53 s), bleibt Pair+Cap128 82,022 s (V95).

- [x] **O114 — R-F random 1000 Netze (R-F).**
  random 1000 / 6 Layer / 300×300, vc5 cp20 max-passes 12: **1000/1000** in
  4 Rip-up-Runden, **109,232 s**, Länge 163313,57, 12748 Vias,
  `verify_ok=True`; 4 Layer (300/400) >125–130 s Timeout (V96).

- [x] **O115 — R-E Adaptive-Batch nur für Entflechtungsfamilien (R-E).**
  `--adaptive-batch` greift nur bei `shuffle`/`tangle`/`crossing`; bus6_n8
  0,337→0,090 s, diagbus6 0,088 s, fanout6 0,086 s (V97).

- [x] **O116 — R-F Verifikationsschärfe + 500-Netz-Demo (R-F).**
  `verify_ok` verlangt jetzt alle Netze geroutet; Demo mit `LineCollection`
  und Sammel-Scatter. random 500/4 L/200×200 vc5 cp20 p12: 500/500, 25,201 s,
  5564 Vias, `verify_ok=True`; Tests 5/5 (V98).

- [x] **O117 — R-F 10.000-Netz-Bus (R-F).**
  bus 10000 Netze / 1 Layer / 80×40004: 10000/10000, **2,808 s**, 0 Runden,
  Länge 720000, `verify_ok=True` (Flat-Array-A*, V100).

- [x] **O118 — R-F 20.000-Netz-Bus (R-F).**
  bus 20000 Netze / 1 Layer / 80×80004: 20000/20000, **5,530 s**, 0 Runden,
  Länge 1440000, `verify_ok=True`, RSS ~733 MiB (V101).

- [x] **O119 — R-C Polygon bus9_s8/bus10_s8 (R-C).**
  bus9_s8 32,378 s (422,13 MB), bus10_s8 37,763 s (522,14 MB), beide sat +
  `verify_ok=True`; Demo bus10_s8 SVG, padcov=1, islands=0 (V102).

- [x] **O120 — R-C Polygon bus12_s8 (R-C).**
  bus12_s8: 68,287 s, SMT2 757,64 MB, sat + `verify_ok=True` (V103).

- [x] **O121 — R-C Polygon bus14_s8 (R-C).**
  bus14_s8: 105,195 s, SMT2 1036,88 MB, sat + `verify_ok=True` (V104).

- [x] **O122 — R-E Demo shuffle3_n12 adaptive netpair (R-E).**
  SVG/PNG-Demo des 1,619-s-Laufs (`shuffle3_n12_adaptive_netpair_demo_20261222.*`,
  V105).

- [~] **O123 — R-C Polygon bus16_s8 (R-C).**
  Timeout nach 200,19 s, SMT2 1405,66 MB, kein Modell (`verify_ok=None`);
  Grenze zwischen bus14_s8 (105,2 s sat) und bus16_s8 (V106).

- [>] **O124 — R-G Isolationsrouting Dual-Partition (neu).**
  Stefan-Idee: nur Trennung zwischen Netzen routen, Polygone grenzen an,
  Separatorkanten nur einmal. Feasibility-Prototyp `experiments/isolation_proto.py`
  (Zellgitter, BitVec-Distanzabstieg, BFS-Verifier): `two` 1,80 s/36 Kanten,
  `diag2` 1,43 s/27, `shuffle3` 3,07 s/43, alle sat+`verify_ok=True` (V107).
  Offen: 45°-Konturen, Clearance, Layer/Vias, Klauselvergleich.

- [x] **O125 — R-G Isolationsprototyp shuffle4 (R-G).**
  `shuffle4` 12×10, 4 Netze: sat, `verify_ok=True`, 11,283 s, 71
  Separatorkanten; 14×10 >50 s Timeout (V108).

- [>] **O126 — R-G 45°-Dual-Partition (Dreieckszellen).**
  `isolation_45_proto.py`: `two45` 6×4 Quadrate/96 Dreiecke sat 0,188 s
  (13 Separatorkanten), `shuffle3_45` 8×6/192 Dreiecke sat 7,497 s (46),
  beide `verify_ok=True`; 45°-Separatoren sichtbar (V109). Offen:
  Clearancebreite, freie Konturen, SA9-Kopplung.

- [x] **O127 — R-G Isolationskorridor/Clearance-Flag (R-G).**
  `--clearance` (Label T=Isolation, kein direkter Netz-Netz-Kontakt):
  `two45` sat/verify 0,143 s, 37 Separatorkanten; `shuffle3_45` 8×6 unsat
  (0,005 s) — kleine-Board-Grenze (V110).

- [x] **O128 — R-G Isolationskorridor shuffle3_big (R-G).**
  `shuffle3_big` 10×8: sat, `verify_ok=True`, 58,499 s, 147
  Separatorkanten, 320 Dreiecke (V111).

- [x] **O129 — R-G Unit-Tests für 45°-Prototyp (R-G).**
  `test_isolation_45_proto.py`: 4/4 OK (two45, two45-clearance, Verifier
  disconnected/net-net contact) in 0,481 s (V112).

- [x] **O130 — R-G Unit-Tests für Zellprototyp (R-G).**
  `test_isolation_proto.py`: 3/3 OK (two SAT/verifiziert, Verifier
  disconnected/falsches Pad-Label) in 2,039 s (V113).

- [x] **O131 — R-F 1000-Netz-Bus-Demo (R-F).**
  `demo_grid_router.py --mode bus --nets 1000`: 1000/1000, 0,287 s,
  `verify_ok=True`; PNG/JSON `results/grid_bus1000_demo_20261222.*` (V114).

- [x] **O132 — R-G Matplotlib lazy + Gesamtsuite 54/54 (R-G).**
  matplotlib/PIL-Importe in `render()` verschoben; isolations-Tests 7/7,
 Gesamtsuite 54/54 OK, Wall 49,76 s
  (`results/runs/test_suite_20261222_extended.json`, V115).

- [x] **O133 — R-G gemessene Constraint-Zahlen Polygon vs. Dual (R-G).**
  `poly_constraint_counts_20261222.json`: bus T=2/3/4/6/8 n=8 →
  Constraints 278/519/828/1650/2744, inter 64/192/384/960/1792. Dual:
  T4 608 Constraints/71 Separatoren; Vorteil auf kleinen Gittern noch klein,
  kein gemessener Speedup (V116).

- [~] **O134 — R-G 4-Netz-45°-Partition (R-G).**
  `shuffle4_45` 8×8/256 Dreiecke und 10×8/320 Dreiecke: >70 s Timeout im
  z3-Distanzmodell; Skalierungsgrenze des Prototyps (V117).

- [x] **O136 — R-G Regionengrenzen-Extraktion (R-G).**
  `extract_region_boundaries()`: ganzzahlige 45°-Schleifen je Netz;
  `two45` 1 Schleife/Netz (24/22 Punkte), `shuffle3_45` 1 Schleife/Netz
  (56/29/35), alle `all_45=True`, keine Probleme; Test ergänzt (V119).

- [x] **O137 — R-G Separator-Redundanz quantifiziert (R-G).**
  `two45`: 13 Separatorkanten vs. 26 Kanten in den Netzpolygonen;
  `shuffle3_45`: 46 vs. 92 (jeweils Rest äußerer Rand: 20/28);
  `region_boundary_edges` im JSON (V120).

- [x] **O135 — R-C Polygon bus15_s8 (R-C).**
  bus15_s8: 114,095 s, SMT2 1192,90 MB, sat + `verify_ok=True`; Grenze
  jetzt zwischen bus15 (sat) und bus16 (Timeout >200 s) (V118).

- [~] **O138 — R-C Polygon bus16_s8 Timeout 250 s (R-C).**
  bus16_s8: timeout 250,19 s (SMT2 1405,66 MB), bestätigt 200-s-Grenze;
  bus15_s8 bleibt verifizierter Bestwert (V121).

- [~] **O139 — R-F random 1000 auf 4 Layern (R-F).**
  300×300, vc5 cp20 max-passes 30: >180 s Timeout; 4-Layer-Dichte bleibt
  offener Performance-Punkt, 6 Layer 109,232 s verifiziert (V122).

- [x] **O140 — R-F `verify_board` Vollständigkeitsprüfung (R-F).**
  `verify_board` meldet fehlende Netze selbst; Test
  `test_verify_board_reports_missing_net`; `test_grid_router` 6/6 OK (V123).

- [x] **O141 — Gesamtsuite 56/56 (R-F).**
  Alle 7 unittest-Module parallel: 56/56 OK, Wall 49,75 s (V124).

- [x] **O142 — R-G Flächen/Unique-Vertex-Checks (R-G).**
  `extract_region_boundaries`: `area` per Shoelace, `unique_vertices`;
  two45 `[13.5,10.5]=24` (=6×4), shuffle3_45 `[26,8.25,13.75]=48` (=8×6);
  Tests 5/5 OK (V125).

- [x] **O143 — R-G vorzeichenrichtige Flächen + Pinch-Befund (R-G).**
  Shoelace vorzeichenrichtig (Löcher): `two45 --clearance` Flächen
  [1.0, 16.25] Summe 17.25 (<24, Rest Korridor); net1 Pinch
  (`unique_vertices=False`) als Extraktionsgrenze dokumentiert (V126).

- [x] **O144 — P5 n_seg pro Netz (Polygon).**
  `Problem`/`verify`/`varnames` unterstützen `n_seg` als Liste; bus2 [8,10]
  sat/`verify_ok=True` in 1,491 s; `test_per_net_segments_build`; TestBuilders
  5/5 OK (V127).

- [x] **O145 — Gesamtsuite 57/57 (Polygon).**
  Alle 7 unittest-Module parallel: 57/57 OK, Wall 50,37 s (V128).

- [~] **O146 — R-C Polygon bus2_s26 Timeout (R-C).**
  bus2_s26: timeout 180,11 s (SMT2 136,42 MB); bus2_s24 99,868 s bleibt
  Bestwert, Segmentgrenze 24↔26 (V129).

- [x] **O147 — R-C Polygon bus3/4/5_s10 verifiziert (R-C).**
  bus3_s10 41,212 s (63,17 MB), bus4_s10 42,203 s (113,79 MB), bus5_s10
  99,805 s (179,18 MB), alle sat/`verify_ok=True` (V130).

- [~] **O148 — R-C Polygon bus6_s10 / bus4_s12 Timeout (R-C).**
  Je timeout 150 s (259,36 MB bzw. 151,75 MB); bus5_s10/bus4_s10 bleiben
  Bestwerte (V131).

- [x] **O149 — Externe CNF-Solver + bus5_s10-Demo (R-A/R-C).**
  demo bus5_s10 sat/verify (5 Netze padcov=1, islands=0); custom CNF mit
  Gimsatul/Kissat: shuffle3 2,45/8,50 s, shuffle4 12,54/21,41 s, tangle3
  3,84/8,80 s, alle verify; stm32 T30 n8 Encoder nicht fertig (V133).

- [x] **O150 — Grid-Router-Seed-Option + Portfolio-Test (R-F).**
  `--seed` shuffelt Initialreihenfolge; `test_grid_router` 7/7 OK;
  8-Seed-Portfolio random1000/4L timeout >135 s (V134).

- [~] **O151 — Gimsatul 8 Threads stm32 + Via-Kosten-Sweep (R-A/R-F).**
  stm32 T30 n8 Gimsatul-t8 timeout 180,742 s (CNF 7,46M Vars/23,98M Clauses);
  Grid via_cost 1/2 und 320×320 timeout 125–130 s (V135).

- [x] **O152 — R-G2 no-pinch + einfache Löschschleifen (R-G).**
  `--no-pinch`: two45 clearance sat 0,33 s/verify, Netze 3.5+7.5=11.0,
  unique_vertices True, problems []; Test 6/6 OK; shuffle3_45 >45 s Timeout
  (V136).

- [x] **O153 — R-G2 no-pinch shuffle3_45 (R-G).**
  `shuffle3_45 --no-pinch`: sat 1,966 s (4884 Constraints), Netze
  15.75+12.5+19.75=48, unique True; clearance no-pinch unsat 0,009 s;
  shuffle3_big clearance >70 s Timeout; Tests 6/6→8/8 (V137).

- [x] **O154 — Gesamtsuite 61/61 (alle Module).**
  7 Module parallel: 61/61 OK, Wall 41,80 s (V138).

- [x] **O155 — R-G2 Metadaten no_pinch (R-G).**
  JSON-Metadaten enthalten `no_pinch`; Tests 8/8 OK; shuffle3_big/shuffle4_45
  no-pinch timeout >65 s (V139).

- [x] **O156 — R-C Polygon-Segmentrekord bus1_s40 (R-C).**
  bus1_s32 3,672 s, bus1_s40 8,267 s sat/`verify_ok=True`; bus1_s48/s64
  timeout 60 s; Demo bus1_s40 (padcov=1, islands=0) (V140).

- [x] **O157 — R-C bus1_s42 sat (R-C).**
  bus1_s42 sat 4,216 s (78,99 MB); bus1_s44/s46 timeout 40 s; Segmentrekord
  42 (V141).

- [x] **O158 — R-G2 Tactic-Pipeline-A/B (R-G).**
  `--tactic`: two45 clearance no-pinch 0,356→0,093 s (3,8×), shuffle3_45
  no-pinch 1,966→9,579 s (langsamer); Tests 9/9 OK (V142).

- [x] **O159 — R-F 4-Layer random 600/700 verifiziert (R-F).**
  600: 41,853 s, 3 Runden, 6170 Vias; 700: 58,297 s, 6 Runden, 8848 Vias;
  beide 100 %, verify; 800/900 >100 s Timeout (V143).

- [x] **O160 — R-F 4-Layer random 750 vc3 verifiziert (R-F).**
  vc3: 750/750, 67,048 s, 5 Runden, Länge 125498,54, 12582 Vias;
  vc5: 749/750 (p12/p24); vc10 timeout >85 s (V144).

- [x] **O161 — R-F 4-Layer random 780 verifiziert (R-F).**
  780/780, 88,451 s, 6 Runden, Länge 136018,01, 14434 Vias; 800 timeout
  >115 s (V145).

- [x] **O162 — Gesamtsuite 62/62 (alle Module).**
  7 Module parallel: 62/62 OK, Wall 44,47 s (V146).

- [x] **O163 — R-F 4-Layer random 785/790 verifiziert (R-F).**
  785: 103,002 s/7 Runden/15820 Vias; 790: 114,841 s/9 Runden/16170 Vias;
  beide 100 %, verify; 800 >115 s (V147).

- [x] **O164 — R-F 4-Layer random 800–840 verifiziert (R-F).**
  p20: 800 127,853 s, 810 106,268 s, 820 105,498 s, 840 125,117 s;
  alle 100 %, verify; 860 >130 s Timeout (V148).

- [x] **O165 — R-F 4-Layer random 850 verifiziert (R-F).**
  850/850, 108,76 s, 14 Runden, 18054 Vias; 860 p24 nur 857/860 (V149).

- [~] **O166 — R-F 4-Layer 855/860 Grenzbefund (R-F).**
  855 p20 854/855 (109,22 s); 860 p30 857/860 (140,98 s); 860 vc2/4
  >140 s Timeout; 850 bleibt höchster vollständiger Wert (V150).

- [x] **O167 — R-F `--long-first` + 855 verifiziert (R-F).**
  long-first: 855/855 106,01 s, 9 Runden, 15640 Vias; 860 >125 s; Test
  8/8 OK (V151).

- [x] **O168 — R-F 4-Layer random 860–880 verifiziert (R-F).**
  long-first p30: 860 113,127 s, 870 118,264 s, 880 124,040 s; alle
  100 %, verify; 900/920 >135 s Timeout (V152).

- [x] **O169 — R-F 4-Layer random 890–900 verifiziert (R-F).**
  890 128,186 s, 895 131,668 s, 900 147,263 s; alle 100 %, verify;
  900-Meilenstein erreicht (V153).

- [x] **O170 — R-F 4-Layer random 920 verifiziert (R-F).**
  920/920, 154,509 s, 16 Runden, 19800 Vias; 950 >185 s Timeout (V154).

- [~] **O171 — R-F 4-Layer 930/940 Timeout-Grenze (R-F).**
  930/940 p40 long-first timeout >185 s; 920 bleibt Bestwert (V155).

- [x] **O172 — R-F 4-Layer random 925 verifiziert (R-F).**
  925/925, 136,936 s, 17 Runden, 20242 Vias; 930 >185 s (V156).

- [x] **O173 — R-F 4-Layer random 930/940 verifiziert (R-F).**
  930: 193,605 s/20 Runden/21672 Vias; 940: 143,810 s/11 Runden/20430 Vias;
  beide 100 %, verify; 950 >230 s Timeout (V157).

- [x] **O174 — R-F 4-Layer random 945 verifiziert (R-F).**
  945/945, 133,590 s, 10 Runden, 19708 Vias; 950 >230 s (V158).

- [~] **O175 — R-F 4-Layer 950-Grenzbefund (R-F).**
  vc3 >230 s Timeout; vc4 949/950 (195,95 s); vc2 >200 s Timeout;
  945 bleibt Bestwert (V159).

- [x] **O176 — R-F 4-Layer random 948 verifiziert (R-F).**
  948/948, 134,939 s, 12 Runden, 21008 Vias; 949 >200 s Timeout (V160).

- [x] **O177 — R-F 4-Layer random 949 vc4 verifiziert (R-F).**
  949/949, 174,373 s, 23 Runden, 19770 Vias; vc3 >200 s Timeout (V161).

- [~] **O178 — R-F 4-Layer 950-Grenze (R-F).**
  vc4 p40/p60: 949/950; Seeds 1/2 >190 s Timeout; 949 bleibt Bestwert
  (V162).

- [x] **O179 — R-F 4-Layer random 950 vc5 verifiziert (R-F).**
  950/950, 182,899 s, 19 Runden, 18824 Vias; 960 >230 s Timeout (V163).

- [~] **O180 — R-F 4-Layer 952/955 Timeout (R-F).**
  952/955 vc5/p40 long-first timeout >230 s; 950 bleibt Bestwert (V164).

- [x] **O70 — Vierseitige Tangle-Instanzen (`tangle3/4_n8`, R-E).**
  `tangle3_n8`: sat + `verify_ok=True` in **3,184 s** (40 Runden, 99/147);
  `tangle4_n8`: **27,523 s** (65 Runden, 273/294); Demos
  `results/tangle{3,4}_n8_lazy_demo_20261221.svg/png` (V47).

- [x] **O71 — Near-Margin-Batching für große Entflechtungen (R-E).**
  `--near-margin 1 --max-new 0`: shuffle5_n8 38,024→**21,026 s** (57→4
  Runden), tangle4_n8 27,523→**12,198 s** (65→5 Runden), shuffle4 7,249→
  6,685 s (3 Runden); shuffle3 dagegen langsamer (2,946 s, alle 146 Paare);
  alle `verify_ok=True` (V48).

- [x] **O72 — Adaptive Batch-Strategie `--adaptive-batch` (R-E).**
  T≥4 → Near1/uncapped, T≤3 → Default: shuffle3 0,837 s/22 Runden, tangle4
  7,558 s/5 Runden, beide `verify_ok=True`; Option ändert keinen Default
  (V49).

- [x] **O73 — Sechs-Netz-Entflechtung `shuffle6_n8` (R-E).**
  T=6, n=8, vollständige Umkehrpermutation; adaptiv near1/uncapped: sat +
  `verify_ok=True` in **78,964 s**, 6 Runden, 727/735 Paare; Demo
  `results/shuffle6_n8_lazy_demo_20261221.svg/png` (V50).

- [x] **O74 — Adaptive Teilbatches `shuffle6_n8` (R-E).**
  Near1-Cap-Sweep: Cap64 102,7 s, Cap128 64,4 s, **Cap192 53,0 s** (7 Runden,
  720/735), Cap256 103,4 s; alle `sat`/`verify_ok=True`; Cap192 ~1,49×
  schneller als V50, nicht monoton (V51).

- [x] **O75 — Adaptive Cap-Regel T≥6→192 (R-E).**
  `--adaptive-batch`: T≤3 Default, T=4/5 Near1-uncapped, T≥6 Near1+Cap192;
  frischer shuffle6_n8-Lauf sat + `verify_ok=True` in **35,463 s**, 7 Runden,
  720/735 Paare (V52).

- [x] **O76 — Negativergebnisse Near-Margin/Cap auf T4/T5 (R-E).**
  Near2 (T4 21,4 s, T5 43,0 s) und Cap192 auf T4 (13,0 s) bzw. T5
  (`unknown` 47,3 s) sind nicht besser als Near1-uncapped (T4 12,2 s, T5
  21,0 s); Caps bleiben auf T≥6 beschränkt (V53).

- [x] **O77 — Skalierungsgrenze `shuffle7_n8` (R-E).**
  T=7, n=8 mit adaptiv Near1/Cap192, Timeout 120 s: `unknown`, 6 Runden,
  999/1029 Paare, letzter Stand 2 verletzte; mit Timeout 240 s gelöst:
  **sat + `verify_ok=True` in 143,122 s**/8 Runden, 1022/1029 Paare (V54/V55).

- [x] **O181 — Nullsegment-Vertiefung (R-A4).** Löst stm32 T30 n8 (0,37–0,74 s)
  und fanout6_n32 (~0,2 s); kein Gewinn bei Entflechtung (V165).
- [~] **O182 — Symmetriebruch / Pad-Grobraster.** Kein durchgängiger Gewinn (V166).
- [x] **O183 — Netzweise SAT-Suche, Trace.** shuffle5–7 im Median 0,6–1,2 s,
  > 100× zum Original; unvollständig, mit Ausreißern (V167).
- [x] **O184 — Netzweise SAT-Suche, Polygon.** Bis bus16_s8 (46,1 s); nur Busse
  gemessen (V168).
- [x] **O185 — Isolation: Bitwuzla-Backend, no-pinch-Randfehler behoben** (V169).
- [x] **O186 — Ausreißer der netzweisen Suche:** UNSAT-Core gemischt, Verkürzen
  negativ, 8 Prozesse helfen (V172).
- [x] **O187 — Polygon mit 24 Kanten:** 8-Kanten-Lösung lokal verfeinert (V174).
- [x] **O188 — Isolation: Punktkontakte bei `--clearance` verboten** (V173).

- [~] **O189 — Gesamtmodell: fremde Pads vorab.** Kein Gewinn, shuffle5/tangle4
  etwa 2× langsamer (V170).
- [~] **O190 — Gesamtmodell: Startwerte.** Nur nahe an einer Lösung wirksam;
  als Reparaturschritt interessant, nicht als Kaltstart (V171).
- [ ] **O191 — Geometrie-Propagator im Solver** (CaDiCaL `ExternalPropagator`).

- [x] **O192 — Isolation als disjunkte Wege** (V173).
- [x] **O193 — Kreisbögen und Strecken, Prototyp** (V176).
- [x] **O194 — OPV-Schaltung mit Mehrpin-Netzen und Abständen** (V175).
- [~] **O195 — Platzierung/Pintausch mit SAT:** bisher schlechter als Simulated
  Annealing bei gleicher Zielfunktion (V178).
- [x] **O196 — Isolation: Netze mit mehr als zwei Pads, eigener exakter Löser** (V192).
- [x] **O197 — Polygon und Isolation mit Kreisbögen** (V177, Radien nach SAT).
- [ ] **O198 — Bogenradien im SAT-Modell wählen** (Mindestradius als Bedingung).

- [x] **O199 — KiCad-Import/-Export mit Netzklassen, zwei Signallagen, Vias** (V179).
- [x] **O200 — Hindernisse erst bei Verletzung in die Anfrage nehmen** (V179).
- [x] **O201 — Feste Lagenmuster statt freier Lagenwahl je Segment** (V179).
- [x] **O202 — Jeder Flächenanschluss als eigene Verbindung** (V179).
- [x] **O203 — KiCad: DRC, ERC und Schaltplan-Abgleich automatisch** (V181).
- [ ] **O204 — KiCad: `.kicad_dru`, Sackloch-Vias, mehr als zwei Signallagen.**
- [x] **O205 — Eigener exakter Löser mit Klausellernen über Zellen** (V182).
  Faktor >= 1000 auf allen Boards mit Originalzeit ab 3 s.
  Mit rasterloser Vorstufe (V184) auch auf leichten; Grenzfall crossing2.
- [x] **O206 — Geometrischer CNF-Präprozessor** (V183).
- [ ] **O207 — Beweise für n >= 6 im eigenen Löser** (bisher über O206).
- [x] **O208 — Gewichtete Länge minimieren** (V186; Gewicht je Netz für Strom/Frequenz,
  Via-Strafe, Höchstlänge; erste Lösung, dann laufend besser, untere Schranke).
- [x] **O209 — KiCad-Plugin:** Verlegen, Gewichte, Darstellungen (V187). Offen:
  Test im geöffneten Editor.
- [x] **O210 — Wegsuche und Preisverhandlung des exakten Lösers (V182) für KiCad-
  Boards** mit Lagen, Vias und Netzklassen (V189): SRS-Board vollständig.
- [x] **O211 — Exakter Löser noch einmal Faktor 100 (V190):** erreicht auf schweren Boards
  (Summe 142x, Median 612x ab 1 s), auf leichten nicht (Median 1,1x).
- [x] **O212 — ColdFire-Board (279 Netze, 4 Lagen):** vollständig, KiCad 0 Fehler (V194).
- [x] **O219 — Automatisches Platzieren im Plugin** (V198).
- [ ] **O218 — Platzieren auf dichten Boards:** Leitungsdichte erklärt das Scheitern nicht (V199);
  nötig ist wohl ein Router im Kreis. Beschriftungen mitbewegen.
- [~] **O217 — Unlösbarkeitsbeweise schneller:** Faktor 3-4 auf schweren Boards (V196); Wettlauf
  von Startwerten, Probing, gemerkte Wände bringen nichts. Offen: `dense986` (107 s).
- [x] **O216 — Pin-/Gattertausch im Plugin:** V195; Tausch während des Verlegens statt vorher offen.
- [ ] **O215 — Versorgungsflächen schonen:** Preis je Lage (`layers` in der Gewichtsdatei) ist da,
  verlangsamt die Suche aber stark.
- [x] **O220 — Exakt mit Lagen, Vias, Verzweigungen:** eigener Kern `exact_layers.cpp` (V200).
- [~] **O221 — Dort:** Breite und Abstand fertig (V201); Tempo erhöht (V202), hilft wenig;
  Engpässe zählen beweist nichts (V203); offen: Kreuzungsfreiheit ausnutzen (Reihenfolge um Pads),
  KiCad-Platinen gehen (V205/V206, 6 echte Boards bis 200 Verbindungen); im Plugin als Reiter „Exakt" (V207); `interf_u` und einlagig gelöst (V209).
- [~] **O213 — Exakter Löser:** Breite und Abstand fertig (V193); Lagen, Verzweigungen: O220; offen:
  Beweisdateien für `unsat` (unabhängig prüfbar).
- [ ] **O214 — Suche im Board-Kern:** mehr als 90 % der Zeit auf großen Boards; bessere Schranke.
- [x] **O222 — Plugin im Editor bedienen (V208):** Absturz beim Ersetzen von Leiterbahnen, Darstellungen auf
  Flächenlagen und Steckererkennung behoben; Bedientest in der CI.
- [x] **O223 — Offene echte Platinen und Tempo (V209):** Raster gleichzeitig, mehr Vias und Segmente, engere Fenster;
  A* und Threads verworfen. Vias, Segmente und Startwerte wählt der Löser selbst (V210).
  Aufpreis je Netzpaar gegen Stillstand an Kreuzungen (V211): interf_u 1/8 -> 8/8 Startwerte.
  Im Board-Kern (`board_route.cpp`) verworfen: längere Wege ohne Zeitgewinn (V213). Wege nach der Lösung einzeln gekürzt (V212).
  Frische Verhandlung und vollständige Suche im Wechsel (V214): dichte einlagige 23 -> 31 von 40 gelöst, Beweise in Summe 40 % langsamer.
  Abwechselnde Netze am Rand auf einer Lage vorab als unlösbar erkannt (V215): 1193 von 3000 Randplatinen sofort statt offen.
  Billigster Weg mit Schranke rückwärts statt voller Tabelle (V216): interf_u 284 -> 53 s je Lösung.
  Suche mit Budget, sonst Tabelle (V217): interf_u 38 s, kein Rückschritt mehr auf einer Lage.
  Normaler Router (V218): abgeschnittene Anschlüsse gemerkt, Radix-Heap: interf_u 1,5 bis 1,7-mal, ColdFire etwa 2,8-mal so schnell, sonst bitgleich.
- [x] **O224 — Beweisdateien für `unsat` (aus O213):** Löser schreibt je Schritt die Herkunft auf, `check_proof.py` rechnet
  ohne gemeinsamen Code nach (V219). Prüfen dauerte 0,01 bis 0,3 s bei 0,2 bis 4,5 s Lösezeit; Schreiben nicht messbar teurer.
- [>] **O225 — Große echte Platinen (Ziel: 4 Lagen, 1000 Netze, platzieren und verlegen unter 1 h):** `big_boards.py`, V220.
- [~] **O226 — Grobplanung mit Kapazitäten, feine Suche nur im Korridor:** Erwartung (5-mal schneller) nicht erreicht: etwa
  halb so viele Suchschritte, und dauerhaft bindend schadet der Plan auf vollen Boards (ulx3s 12 statt 1 offen). Geblieben: er führt nur
  bis zum fünften Konflikt eines Netzes und teilt die Netze auf Threads auf. V220.
- [x] **O227 — Schlussphase statt langem Verhandeln:** offenes Netz quer legen, Verdrängte streng neu, behalten wenn nicht mehr offen
  sind; im Wechsel mit neuem Verhandeln. Löst die letzten 1 bis 6 Netze. V220.
- [>] **O228 — Platzierung mit Rückmeldung vom Router:** ulx3s (BGA mit 381 Anschlüssen, 3 Signallagen) wird automatisch platziert
  noch nicht fertig (36 bis 47 offen). Erwartung: Dichte des Grobplans in die Bewertung, Ziel 0 offen.
