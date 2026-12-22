# ROADMAP.md — weitere Ziele für z3route

Stand: 2026-12-19. Diese Datei hält die nächsten Arbeitsstränge fest; die
konkreten offenen Punkte des bestehenden Polygonmodells stehen in `TASKS.md`,
der Speed-Tracker in `OPTIMIERUNGEN.md`, die Experimente in `LABORBUCH.md`.

**Leitplanken für alle Stränge**

* **Allgemein und exakt zuerst:** keine Kanäle, Envelope- oder
  Reihenfolge-Annahmen als allgemeine Optimierung; jede Änderung muss dieselbe
  zulässige Lösungsmenge haben (oder klar als eigener Topologie-/Heuristik-
  Strang gekennzeichnet werden).
* **Verifikation ist Pflicht:** Jedes SAT-Modell wird mit dem unabhängigen
  `verify()` (exakte Ganzzahl-Geometrie) geprüft; nur `verify_ok=True` zählt.
* **Messen statt behaupten:** frische Prozesse, Wiederholungen/Median wo
  nötig; parallele Last dokumentieren. Host: 16 Threads, **RAM-Budget 32 GB**.
* **Sauber dokumentieren:** Ergebnisse in `LABORBUCH.md`, Tracker in
  `OPTIMIERUNGEN.md`, bestätigte Gewinne in `HIGHLIGHTS.md`, Quellen in
  `REFERENCES.md`; Negativresultate bleiben sichtbar.

---

## R-A — Allgemein & exakt weiter beschleunigen (inkl. Parallelisierung)

**Ziel:** Laufzeit der allgemeinen exakten Centerline-/SA9-Formel weiter
senken, ohne die Lösungsmenge einzuschränken und ohne z3 im Solve-Pfad.
Ausgangspunkt ist der Lazy-CEGAR-Pfad mit Bitwuzla
(`experiments/run_bitwuzla_lazy.py`, H9/V18/O42); offene Härtefälle:
`fanout6_n32` (Timeout 30 s) und `stm32 T30 n8` (Timeout 60 s).

- [x] **R-A1 — Parallelisierungsmöglichkeiten recherchieren.**
  *(V19: STP-P/Bitwuzllob als Literaturkandidaten, native Threads/Seeds ohne
  Effekt; Details in `REFERENCES.md`.)*
  Kandidaten und Fragen systematisch prüfen und in `REFERENCES.md` belegen:
  * **Portfolio** unabhängiger Läufe (verschiedene Seeds, Bitwuzla-Optionen,
    Backends wie Bitwuzla/CaDiCaL/Kissat) auf einer Instanz: erster SAT/UNSAT
    gewinnt; Wall-Clock-Gewinn vs. Speicher/CPU-Last messen.
  * **Parallel-CEGAR / Batch-Auswahl:** Verletztenliste parallel prüfen;
    selektives Net-Pair-Batching; ggf. mehrere Kandidatenmodelle/Runden
    parallel explorieren (ohne die Sequenzabhängigkeit der Klauseln zu
    verlieren).
  * **Cube-and-Conquer / paralleles SAT:** Aufteilen der Suchformel in Cubes
    (CaDiCaL/Kissat/Mallob/Bitwuzllob-Ansätze); prüfen, ob das für die harten
    Instanzen auf 16 Threads praktikabel ist.
  * **Solver-Threads und Inkrementalität:** Bitwuzla-`NTHREADS` und
    Backend-Optionen prüfen; CaDiCaL ist inkrementell, Kissat nicht;
    Bitwuzlas inkrementelle API ist aktuell der Kern von R-A.
  * **Grenzen:** 16 Threads, 32 GB; Parallelität darf keine Kanäle/Envelope/
    Ordnungsbeschränkungen einführen; Ergebnisse müssen reproduzierbar
    vergleichbar bleiben.

- [x] **R-A2 — Entwickeln.** Prototypen für die vielversprechendsten Hebel:
  Portfolio-Runner (mehrere Seeds/Optionen, Abbruch bei erstem Ergebnis,
  `verify()` pro Modell), selektives Net-Pair-Batching, ggf.
  Cube-and-Conquer-Anbindung; saubere CLI/JSON-Metriken, Abbruch- und
  Speichergrenzen. *(V37: `experiments/run_portfolio.py` mit vier
  Lazy-Konfigurationen, erstem verifiziertem Ergebnis, Prozessabbruch und
  JSON; V34: `--max-new`-Batchgröße; V25/V26: Net-Pair-/Order-Experimente.)*

- [x] **R-A3 — Prüfen und messen.** Serielle vs. parallele Messungen mit
  dokumentierter Last, Wiederholungen/Median, alle SAT-Modelle verifiziert;
  Erfolgskriterien: messbarer Wall-Clock-Gewinn bei allgemeiner exakter Formel,
  kein falsches SAT, RAM < 32 GB; Negativresultate in `OPTIMIERUNGEN.md`.
  Zusätzlich weitere Formel-/CEGAR-Hebel prüfen: Basismodell-Reihenfolge,
  Constraint-Selektion, Batch-Größen, ggf. stärkere Redundanz-/Implikat-
  Constraints (nur wenn nachweislich äquivalent). *(V34/O56: `--max-new 32`
  bringt auf stm32 T30 n5 1,84×; V37/O59: Portfolio 4 Prozesse wählt gute
  Konfiguration, aber 31,6 s Wall auf n5 vs. 12,7 s bester Einzellauf
  (Contention); V38/O60: Cap32+Lazy-Intervalle/Shuffle lösen stm32 n8 und
  fanout6 n32 nicht in 120 s; V39/O61-O62: 3× Median n5 Default 33,202 s vs.
  Cap32 18,876 s (1,76×), Härtefälle auch 300 s/voll-SA9 `unknown`.)*

- [>] **R-A4 — Härtefälle abschließen.** `fanout6_n32` und `stm32 T30 n8`
  gezielt angehen (Portfolio/Parallelisierung/Algorithmus), Limits und
  Timeouts dokumentieren. *(V25/O50: 120 s parallel default/lazy-intervals
  beide `unknown`, nicht konvergent; V26/O51: shuffle/reverse/netpair alle
  `unknown`, netpair flutet die Formel; V34/O56: `--max-new 32` macht
  stm32 T30 n5 23,4→12,7 s (~1,84×), aber stm32 n8/fanout6 n32 bleiben bei
  120 s `unknown`; V38/O60: Cap32+Lazy-Intervalle/Shuffle ebenfalls vier
  Läufe 120 s `unknown`; V39/O61: voll-SA9 120 s und Lazy Cap32/+Lazyiv
  300 s alle `unknown` (63/64/49/55 Runden). **Blocker:** keine getestete
  Lazy-/Pool-Heuristik konvergiert; V40/O63: STP voll-SA9 auf n4/Härtefällen
  `timeout/unknown`; V41/O64: STP-P aus STP-master gebaut (`STP_BUILD_PARALLEL`,
  CaDiCaL-Clause-Import), `-j8`: stm32 n8/fanout6 n32 120 s `unknown`, CLI
  ohne Modell; Rezept `experiments/STPP_BUILD.md`; V42/O65: Modell-Dump-Patch
  + `--encoding-groups`: **fanout6_n32 sat in 34,932 s, `verify_ok=True`**;
  stm32 n8 auch mit 8/16 Jobs und 240–300 s `unknown`; V43/O66: Seeds 1/42
  `-j8 --encoding-groups` 300 s ebenfalls `unknown`. **Blocker:** nur noch
  `stm32 T30 n8`; nächster Schritt wäre Bitwuzllob/Mallob oder anderer
  Encoder, kein weiterer Lazy-/Seed-Lauf.)*
- [x] **R-E — Echte Entflechtungs-Instanzen:** Anschlüsse in nicht-trivialer
  Reihenfolge (Permutation/Derangement, Kreuzungen), allgemeine exakte Modelle
  lösen/verifizieren und Demos bauen. *(V44: `shuffle` T=3/4 n=8
  sat/verifiziert in 1,116 s / 7,249 s, Demos; V45: `T=5 n=8` Lazy
  38,024 s/57 Runden sat+`verify_ok=True`, STP voll timeout 90 s;
  V47: `tangle` T=3/4 (vier Boardseiten) sat/verifiziert in 3,184 s /
  27,523 s (40/65 Runden), Demos; V48: Near-Margin-Batching (`--near-margin
  1 --max-new 0`) halbiert shuffle5/tangle4 auf 21,026 s/12,198 s (4/5
  Runden); größere/STP-P-Vergleich offen.)*
  *(Nachtrag V49: `--adaptive-batch` setzt für T≥4 automatisch Near1/uncapped,
  für T≤3 Default; shuffle3 0,837 s/22 Runden, tangle4 7,558 s/5 Runden,
  beide `verify_ok=True`. V50: `shuffle6_n8` (T=6, reversal) sat/verifiziert
  in 78,964 s, 6 Runden, 727/735 Paare, Demo. V51: Near1-Cap-Sweep T6:
  Cap192 **53,002 s** (7 Runden), Cap128 64,358 s, Cap64/256 >100 s;
  Teilbatch-Hebel bestätigt. V52/O75: adaptive Cap-Regel T≥6→192:
  shuffle6 frisch **35,463 s**/7 Runden, `verify_ok=True`. V54/O77:
  `shuffle7_n8` (T=7) nach 120 s `unknown` (6 Runden, 999/1029 Paare,
  letzter Stand 2 verletzte; kein Modell). V55: mit Timeout 240 s sat +
  `verify_ok=True` in **143,122 s**/8 Runden, 1022/1029 Paare, Demo.
  V56/O69: Faktor-100-Status aktualisiert: allgemein bus6_n8 3294×;
  Entflechtung shuffle3_n8 7,48×, shuffle3_n12 6,39× (Original 36,14 s vs.
  Lazy 5,652 s), shuffle3_n16 Lazy 11,342 s — Faktor 100 dort offen.
  V57/O78: adaptive Cap-Regel T=6→192, T≥7→128; shuffle7_n8 frisch
  **82,022 s**/10 Runden, `verify_ok=True`. V58/O79: `--order-mode shuffle`
  tangle4 **4,881 s**/4 Runden (statt 7,558 s), tangle3 3,091 s, shuffle5
  schlechter 53,899 s. V59/O80: adaptive Order-Mode für tangle: tangle3
  **0,721 s**/11 Runden, tangle4 **5,026 s**/4 Runden, beide verifiziert.)
  V94/O112: adaptive netpair-Batching für T≤5: shuffle3_n8 **0,427 s**
  (14,66× vs. Orig 6,261 s), shuffle3_n12 **1,619 s** (22,32× vs. 36,14 s),
  shuffle3_n16 2,882 s, shuffle4 4,961 s, shuffle5 7,440 s, tangle3 2,260 s,
  tangle4 5,725 s, crossing2 0,280 s, crossing4 6,998 s, alle verifiziert;
  T=6/7 netpair `unknown`, Pair+Cap bleibt. Faktor 100 Entflechtung offen.
  V95/O113: T=6 netpair + Near1 + Cap192: shuffle6_n8 **25,000 s**/6 Runden
  (1,42× vs. 35,463 s), `verify_ok=True`; T=7 netpair+Cap128 `unknown`,
  bleibt Pair+Cap128 82,022 s. V97/O115: adaptive Batch nur noch für
  shuffle/tangle/crossing; bus6_n8 0,090 s, diagbus6 0,088 s, fanout6 0,086 s.*

**Zwischenstand 2026-12-19 (LABORBUCH V19):** `--lazy-intervals` in
`run_bitwuzla_lazy.py` (Intervallgleichheiten erst bei Gebrauch) bringt auf
stm32 T30 n4 ~1,6× (4,77→~3,0 s), ist aber nicht universell (n5 etwas
langsamer). Native Bitwuzla-Threads (`NTHREADS=4`) und Seeds zeigen keinen
Effekt; 6er-Seed-Portfolio erzeugt nur Contention; Gimsatul auf Bitwuzla-CNF
(1/4/8 Threads: 1,51/1,51/1,76 s vs. Bitwuzla 0,76 s) bringt nichts.
Bitwuzla ist hier nur mit CaDiCaL gebaut. Literaturkandidaten für R-A2:
STP-P (`stp-p`, paralleles Portfolio) und Bitwuzllob (Bitwuzla + Mallob,
TACAS 2026) — Build/Infrastruktur offen; Details in `REFERENCES.md`.

**Faktor-100-Ziel (2026-12-21 ergänzt):** Die Geschwindigkeit für das
allgemeine exakte Routing muss mindestens **Faktor 100** gegenüber dem
Ausgangsmodell steigen; Fortschritt mit gemessenen Laufzeiten/Referenz und
ehrlichen Blockern dokumentieren (nicht mit Kanälen/Envelope/Ordnung als
Allgemein-Optimierung). *(V46: bus6_n8 allgemein-exakt 0,067 s vs. Original
220,70 s = 3294×; echte Entflechtung shuffle3_n8 1,116 s vs. frisches
Original 6,261 s = nur 5,61× → für Entflechtung noch offen.)*

---

## R-B — Bauteile in 90°-Schritten drehbar (Platzierungs-Freiheitsgrad)

**Ziel:** Die Platzierung im SMT-Modell (siehe Blinker-Platine,
`experiments/blinker_model.py`) um eine diskrete Rotation als Freiheitsgrad
erweitern: jedes Bauteil `c` erhält `rot_c ∈ {0°, 90°, 180°, 270°}`
(2-Bit-BitVec bzw. 4-Wege-Selektor). `cx, cy` bleiben Variablen; Pad-Offsets
werden mit `rot_c` rotiert, d. h. Pad-Koordinaten und Trace-Endpunkte sind
`(cx,cy) + R(rot_c)·(dx,dy)`.

- [x] **R-B1 — Modell:** Rotation für alle Footprints (0805, SOT-23 und
  weitere) definieren; Pad-Offsets in den vier Orientierungen; Courtyard/
  Bounding-Box bei 90°/270° tauschen (Breite/Höhe), Nichtüberlappung mit
  Abstand 1; optionaler Körper-Keepout ebenfalls rotieren. *(V22: 2-Bit
  `rot_<comp>`, CCW 0/90/180/270, Pad-/Courtyard-/Keepout-Mux.)*
- [x] **R-B2 — Constraints/Verifier:** Platzierungs- und Routing-Constraints
  bleiben gekoppelt; `rot_c` als echte Modellvariable (keine Nachbearbeitung);
  Verifier prüft Region, Courtyard-Nichtüberlappung, Pad-Koordinaten aus
  Rotation, Segment-/Knickgesetz und exakte Cross-Netz-Kollisionen. *(V22:
  `verify(..., rots)` + 4 Regressionstests.)*
- [x] **R-B3 — Demo/Tests:** Blinker-Beispiel mit Rotation lösen (SAT +
  `verify_ok=True`); Notebook `blinker_placement_demo.ipynb` um Rotations-
  anzeige/Tabelle erweitern; kleine Regressionsfälle (z. B. ein gedrehtes
  0805, gedrehtes SOT-23, zwei Bauteile mit 90°-Versatz). *(V22: SAT+
  verifiziert in 20,66 s; Tests + `demo_blinker_rotation.py`/SVG fertig;
  Notebook mit `ROTATE=True` ausgeführt: 20,72 s, `verify_ok=True`,
  Rotationsspalten `rot=<n> (<deg>°)`.)*
- [x] **R-B4 — Messen:** Laufzeit-/Constraint-Zuwachs gegenüber der festen
  Orientierung dokumentieren; offene Fragen: Pin-Nummerierung bei Rotation,
  symmetrische Footprints, Wechselwirkung mit optionalem Keepout. *(V22:
  841 Constraints unverändert, 0,21→0,24 MB, 11,85→20,66 s; V27: Keepout
  `OBSTACLES=True` mit Rotation sat/verifiziert in 119,78 s, ohne Rotation
  Timeout bei 120 s.)*

---

## R-C — Polygonbasiertes Routing (Parallelspur zum Trace-Ansatz)

**Ziel:** Ein Trace wird durch ein Polygon ersetzt — eine **geschlossene
Schleife**, deren Rand wie unsere bisherigen Traces modelliert ist
(45°-Gitter, `dr`, `l`, Knickgesetz). Dadurch werden **verzweigte Netze mit
einem einzigen Polygon** abgebildet. Dieser Ansatz wird **parallel** zum
Trace-Ansatz entwickelt (eigene Spur, gemeinsame Lehren/Prüfungen wo sinnvoll).

**Ausgangspunkt/Abgrenzung:** Das Repo hat bereits das Polygon-/Kupfermodell
`polyroute.py` (`SPEC.md`, `DESIGN.md`: geschlossene 45°-Konturen, Even-Odd-
Kupfer, Pads innen, Inseln, Layer/Vias, u. a. `instance branch`). Vor der
Implementierung mit Stefan abgleichen, was genau neu/anders ist:

- [x] **R-C1 — Zieldefinition fixieren:** Verhältnis zum bestehenden
  `polyroute.py` klären; ein Außenpolygon pro verzweigtem Netz (inkl.
  Abzweigungen) vs. Außenkontur + Inseln; Rand-/Knickgesetz; Pads strikt
  innen; Kupferbreite/Clearance (vgl. `TASKS.md` P1); Layer/Vias-Umfang;
  Selbstschnitt-/Selbstberührungsregeln. Ergebnis in `SPEC.md`/`DESIGN.md`.
  *(Bestehendes `polyroute.py` mit `SPEC.md`/`DESIGN.md`, Tests und
  Feature-Instanzen deckt die Zieldefinition ab; V35 referenziert sie.)*
- [x] **R-C2 — Modell:** verzweigtes Netz als **ein** geschlossenes Polygon
  (z. B. Y/T mit mehreren Pads) formulieren; 45°-Randsegmente exakt mit
  SA9; Pads/Anschlüsse im Polygon; Topologie-Constraints und exakten
  Verifier erweitern; Tests für ein Netz mit 3+ Pads und für zwei Netze.
  *(Bestehendes `polyroute.py`: geschlossene 45°-Kontur, SA9, Pads-in-Polygon
  per SA9-Raycast, `instance branch` 3 Pads, `test_polyroute.py`; V35 größere
  bus-Instanzen sat/verifiziert.)*
- [x] **R-C3 — Allgemeine exakte Beschleunigung übertragen:** SA9,
  Lazy-CEGAR/Bitwuzla und ggf. R-A-Parallelisierung auf die Polygon-Spur
  übertragen; keine Kanäle als Default; alle SAT-Modelle exakt verifizieren.
  *(V20/O47 SA9-Raycast, O48 `--merge-same`, V24/O49 Parallel-Benchmark;
  V33: Bitwuzla-Polygon-Runner `run_poly_bitwuzla.py`: bus2/bus3 s8 sat
  `verify_ok=True`, aber 1,4–2,5× langsamer als STP; STP bleibt Default;
  V35: bus4/bus5 s8 sat/verifiziert in 15,444/29,332 s (81/128 MB);
  V36/O58: exakte Lazy-CEGAR-Runner für Bitwuzla und z3 implementiert und
  verifiziert (bus2/bus3), aber langsamer als STP voll; kein Kanal-Default.
  V60/O81: Polygon bus6_s8 sat/verifiziert in 37,26 s (185,83 MB); größere
  Instanz bus6 bestätigt STP-Skalierung. V61/O82: bus7_s8 sat/verifiziert in
  44,728 s (253,97 MB); bislang größte Polygon-Instanz. V62/O83: bus8_s8
  sat/verifiziert in 77,418 s (332,74 MB). V63: Nutzerkorrektur n_seg=8 ist
  Minimum, 24 normal; neues Demo-Skript, bus1_s24 9,239 s sat/verifiziert,
  bus2_s24 120 s Timeout (118,41 MB); bus4–bus8 bleiben Minimal-Segment-
  Benchmarks. V64/O85: Lazy-Bitwuzla bus2_s24 nach 90 s `unknown`
  (8 Runden, 98/576, Basis 74,11 MB). V65/O86: auch 240 s: STP timeout,
  Lazy `unknown` (12 Runden, 126/576), kein Modell. V66/O87: STP-P -j8
  --encoding-groups 180 s ebenfalls `unknown` (kein Modell). V67/O88:
  STP-P-Portfolio -j7 150 s `unknown` (kein Modell). V68/O89: Polygon-
  Lazy-Cap16/32 90 s `unknown` (59/87 Paare). V69/O90: Schwelle bus2:
  n_seg=8 1,024 s, n_seg=12 22,046 s sat/verifiziert, n_seg=16/24 Timeout
  (60/240 s); Demo bus2_s12. V70/O91: Traversierungs-Symmetriebrechung
  `p1<=p_{n-1}` in polyroute.py: bus1_s24 2,035 s, bus2_s12 15,000 s,
  beide `verify_ok=True`; bus2_s24 weiter 120 s Timeout. V71/O92:
  bus2_s16 mit Symmetriebrechung 64,679 s sat/verifiziert; bus2_s24 auch
  mit 240 s Timeout. V72/O93: Gesamtdrehungszahl ±8 als Kontur-Constraint:
  bus1_s24 1,722 s, bus2_s12 3,845 s, bus2_s16 35,383 s (alle
  `verify_ok=True`); bus2_s24 weiter 240 s Timeout. V74/O95: auf
  Minimal-Segment-Fällen bus4_s8 8,024 s, bus8_s8 38,703 s (~2×).
  V83/O103: `test_island_keeps_pad_out` Area-Schwelle an neue SAT-Lösung
  (1665) gelockert; schnelle Poly-Tests grün; 2-Layer-Test langsam.
  V84/O104: STP-P -j8 bus3_s16 120 s `unknown` (kein Modell).
  V85/O13: SA9 in `routehvd.ipynb` (Trace-Referenz) eingebaut: fanout6_n8
  36,28 s vs. 162,02 s, `verify_points` 0 Probleme; Layer-Test n_seg=12.)*
  V75/O96: Anchor-Richtungsbeschränkungen für erste/letzte Kante: bus2_s16
  8,194 s, **bus2_s24 99,868 s sat/`verify_ok=True`** (erste realistische
  24-Segment-Lösung). V76/O97: minimale `crossing`-Familie (T=2 X) sat/
  verifiziert in 0,927 s, Demo. V77/O98: `crossing4_n8` (zwei
  Kreuzungspaare) 10,798 s/6 Runden, `verify_ok=True`, Demo. V78/O99:
  Polygon bus3_s12 sat/`verify_ok=True` in 70,536 s (84,35 MB), Demo.
  V79/O100: bus3_s16 120 s Timeout (135,16 MB); Test-Smoke grün.
  V80/O101: Polygon-Lazy bus2_s24 120 s `unknown` (11 Runden, 131/576);
  STP voll bleibt Default (99,868 s). V81/O102: STP-P -j8 löst bus2_s24
  verifiziert in 104,84 s (langsamer als STP voll).)*
- [x] **R-C4 — Parallelität dokumentieren:** Trace- und Polygon-Spur getrennt
  benchmarken und vergleichen (Ausdrucksstärke, Laufzeit, Modellgröße);
  Demos/Notebooks und `LABORBUCH`/`OPTIMIERUNGEN`/`HIGHLIGHTS` pflegen.
  *(V24: bus2 s10/s12, bus3 s10 parallel verifiziert; V31: Branch-Trace vs.
  Polygon auf gleicher 3-Pad-Stern-Geometrie: 0,012 s/0,02 MB vs. 1,82 s/
  20,26 MB, beide `verify_ok=True`.)*

---

## R-D — Verzweigungen im Trace-Ansatz

**Ziel:** Das lineare Trace-Modell (Punktfolge `p_0..p_{n-1}`, `n-1`
Segmente) um Verzweigungen erweitern: mehrere 45°-Zweigpfade laufen an einem
gemeinsamen Junction-Punkt zusammen (Stern/T-Baum), jeder Zweig hat eigene
Endpunkte/Pads; die elektrische Verbindung entsteht am Junction. Das ist die
Trace-Parallelspur zu R-C.

- [x] **R-D1 — Topologie festlegen:** Stern mit gemeinsamer Junction-Variable
  vs. allgemeiner Baum; gemeinsamer Punkt vs. gemeinsame Kante; variabler oder
  fester Grad; Datenstruktur und Zählung `n` pro Zweig/Trace. *(V23: Stern mit
  freier Junction; ein Zweig pro Pad; `n_seg` Segmente je Zweig; Same-Net-
  Berührung erlaubt.)*
- [x] **R-D2 — Constraints:** Segment-/Knick-/Bend-Gesetz pro Zweig;
  Junction-Gleichheit (gemeinsamer Punkt) und Connectivity; Endpunkte/Pads;
  Cross-Netz-SA9 über **alle** Segmentpaare aller Zweige; Same-Net-Regeln
  klären (Berührung nur am Junction/Pad erlaubt? Selbstschnitt innerhalb
  desselben Netzes verbieten/erlauben? Das Centerline-Modell hat bisher keine
  Selbstkollisionschecks). *(V23: Prototyp `experiments/branch_model.py` +
  `run_branch.py`; V32: optionale strenge Same-Net-Regel
  `same_net_disjoint`/`--same-net-disjoint`: Zweige gleichen Netzes nur am
  Junction, erste Segmente nicht gleichgerichtet überlappend;
  Gegenrichtung/Default permissiv, Verifier + 8/8 Tests.)*
- [x] **R-D3 — Verifier/Tests:** exakter Verifier um Junction-Connectivity,
  Zweig-Schnittregeln und Cross-Netz-Schnitte erweitern; Testfälle: T-/Y-Netz
  mit 3 Pads, 2 Netze mit Verzweigungen, Randfälle (Nullsegmente, gleicher
  Startpunkt). *(V23: 4/4 Tests, Demo, Nullsegment im SAT-Modell akzeptiert.)*
- [x] **R-D4 — Allgemeine exakte Beschleunigung:** SA9/Lazy-CEGAR/Bitwuzla
  (und R-A-Parallelisierung) auf verzweigte Traces übertragen; mit R-C
  vergleichen (ein Polygon vs. verzweigte Traces). *(V28: Lazy-Branch-Runner
  `run_branch_lazy.py`: Basis 0 Kollisions-Constraints, Demo sat 0,016 s vs.
  voll 0,034 s; V29: `large` 3×3 Pads/n_seg=3: lazy 1,244 s (4 Runden,
  111/243 Paare) vs. voll 2,727 s, beide `verify_ok=True`; V30: 4 Läufe
  parallel, Wall 3,07 s, alle verifiziert; V31: R-C-Vergleich 3-Pad-Stern
  0,012 s vs. 1,82 s; V32: optionale Same-Net-Regel, demo/large streng
  verifiziert (large voll 5,977 s, lazy 5,195 s; 81 Same-Net-Constraints).)*

---

## Vorgeschlagene Reihenfolge

1. **R-A1 + R-A2** (Parallelisierungsrecherche und erster Prototyp) auf den
   offenen Härtefällen `fanout6_n32` und `stm32 T30 n8` — größter direkter
   Hebel für das Ziel „allgemein & exakt weiter beschleunigen“.
2. **R-C1 + R-D1** (Modellabgleich Polygon vs. bestehendes `polyroute.py`;
   Topologie der Trace-Verzweigungen) — vor der Implementierung mit Stefan
   bestätigen, damit keine falsche Geometrie-Semantik gebaut wird.
3. **R-B** (Bauteilrotation) unabhängig davon; nutzt die bestehende
   Platzierungs-/Blinker-Infrastruktur.
4. Danach Implementierung/Benchmarks R-C2–C4 und R-D2–D4 parallel.

---

## R-F — Skalierung auf tausende Netze (neu, 2026-12-22)

**Ziel (Stefan):** Konkurrenzfähigkeit mit bestehenden Routing-Lösungen; ein
Board mit **tausenden Netzen** muss routbar sein. Der bisherige exakte
SA9-/Polygon-Ansatz prüft alle Netzpairs und skaliert nicht dorthin.

**Abgrenzung:** R-F ist eine **heuristische Skalierungsspur** (darf
Ordnung/Sequenz/Raster nutzen), ausdrücklich **kein** Ersatz für den
allgemeinen exakten Löser; Ergebnisse werden in eigenen Benchmarks geführt,
nicht als allgemeiner Exaktheits-Speedup gezählt.

- [>] **R-F1 — Grid-Router-Prototyp für große Boards.** Sequenzieller
  8-Nachbar-A* mit Knoten-/Diagonal-Kollisionsbelegung, optionalen Layern/Vias
  und exaktem Geometrie-Verifier (`experiments/grid_router.py`).
  *(2026-12-22: 2-Netz-Kreuzung 1/2 Layer verifiziert; Bus 1000 Netze in
  1,78 s, Bus 2000 Netze in 7,21 s, alle `verify_ok=True`; Tests 4/4.
  V87: Rip-up/Reroute + eindeutige Zufalls-Terminals: random 20/20 (0,057 s),
  random 100/100 (4 Layer, 1,591 s), Tests 5/5; random 500 nach 60 s Timeout.
  V88: Bus 5000 Netze in 54,538 s verifiziert; `--weight 2.0` random 100 in
  0,473 s, aber random 300 nur 298/300 (Default Weight 1,0).
  V89: Qualitätsmetriken (`total_length`, `vias`) + Multi-Layer-Demo
  (`demo_grid_router.py`): random 50/4 Layer 50/50, 0,903 s, 94 Vias.
  V90: `--via-cost 5` random 300: 12,941 s statt 26,749 s (2,07×), aber 2004
  statt 1474 Vias; random 500 bleibt Timeout.
  V91: `--conflict-penalty 20` + Via-Kosten 5: random 300 10,498 s (2,55×),
  300/300; random 500 bleibt >35 s Timeout.
  V92: `--max-passes 12` random 500: **500/500** in 8 Runden, 44,947 s,
  `verify_ok=True`; max-passes 5 nur 491/500.
  V93: Flat-Array-A*: random 500 25,757 s, random 300 6,141 s, Tests 2,14×
  schneller, Routen identisch; random 1000 >130 s Timeout.
  V96: random 1000 / 6 Layer / 300×300: **1000/1000**, 109,232 s,
  4 Runden, `verify_ok=True`; 4 Layer >125–130 s Timeout.
  V98: `verify_ok` verlangt alle Netze; 500-Netz/4-Layer-Demo
  (`grid_random500_l4_demo_20261222.png`) mit 500/500, 25,201 s, 5564 Vias.
  V99: Gesamt-Testsuite parallel: **47/47 Tests OK** (Wall 47,89 s),
  team_cnf_pp-Skripte 0/500 und 0/300 Mismatches.
  V100: Bus **10000 Netze** / 1 Layer / 80×40004: 10000/10000 in **2,808 s**,
  `verify_ok=True` (Flat-Array-A*).
  V101: Bus **20000 Netze** / 1 Layer / 80×80004: 20000/20000 in **5,530 s**,
  `verify_ok=True`, RSS ~733 MiB.
  V102: Polygon bus9_s8 32,378 s, bus10_s8 37,763 s, beide sat/verifiziert;
  Demo `poly_bus10_s8_demo_20261222.svg` (padcov=1, islands=0).
  V103: Polygon bus12_s8 68,287 s (757,64 MB), sat/`verify_ok=True`.
  V104: Polygon bus14_s8 105,195 s (1036,88 MB), sat/`verify_ok=True`.
  V105: R-E-Demo `shuffle3_n12_adaptive_netpair_demo_20261222.{svg,png}`
  (adaptive netpair, 1,619 s, verifiziert).
  V106: Polygon bus16_s8 Timeout nach 200 s (1405,66 MB, kein Modell);
  Grenze zwischen bus14_s8 sat und bus16_s8 timeout.
  Nächste Schritte: 500-Netz-Performance, Via-Kosten, realistische Multi-Layer-
  Boards, Qualitäts-/Laufzeitvergleich mit bestehenden Lösungen.)*

---

## R-G — Isolationsrouting als Dual-Partition (Idee, 2026-12-22)

**Idee (Stefan):** Erweiterung des Polygon-Routings: nur die **Trennung**
zwischen Netzen routen; Kupferpolygone grenzen immer aneinander (keine
Lücken), jede Separatorkante existiert nur einmal → Redundanz der doppelten
Paar-/Clearance-Constraints entfällt.

- [>] **R-G1 — Feasibility-Prototyp Zellpartition.**
  `experiments/isolation_proto.py`: alle Zellen einem Netz zugewiesen, Pads
  fixiert, Regionen per Distanzabstieg zum Root-Pad zusammenhängend,
  Separatorkanten = Kanten zwischen verschiedenen Labels; unabhängiger
  Python-Verifier (Vollpartition, Pads, BFS-Konnektivität). Ergebnis V107:
  `two` 10×6 sat/verify 1,80 s (36 Kanten), `diag2` 1,43 s (27),
  `shuffle3` 12×8×3 sat 3,07 s (43), Demos
  `results/isolation_{two,diag2,shuffle3}_demo_20261222.*`.
  **Offen:** 45°-Polygonkonturen/Clearancebreite, Layer/Vias/Pin-Klassen,
  Äquivalenz-/Klauselvergleich gegen SA9-Polygonmodell.
  V108/O125: `shuffle4` 12×10/4 Netze sat/verifiziert in 11,283 s (71
  Separatorkanten); 14×10 >50 s Timeout; Demo
  `results/isolation_shuffle4_demo_20261222.*`.
  V109/O126: 45°-Dual-Partition mit Dreieckszellen
  (`experiments/isolation_45_proto.py`): `two45` 0,188 s/13 Kanten,
  `shuffle3_45` 7,497 s/46 Kanten, beide sat/verifiziert; Demo
  `results/isolation45_shuffle3_45_demo_20261222.{svg,png}`.
  V110/O127: `--clearance` (Isolationskorridor): `two45` sat 0,143 s/37
  Kanten, `shuffle3_45` 8×6 unsat (0,005 s) — kleine-Board-Grenze.
  V111/O128: `shuffle3_big` 10×8 `--clearance`: sat/verifiziert in 58,499 s
  (147 Kanten); Demo `results/isolation45_shuffle3_big_clearance_demo_20261222.*`.
  V112/O129: Unit-Tests `test_isolation_45_proto.py` 4/4 OK (Modell +
  Verifier-Negativfälle).
  V113/O130: Unit-Tests `test_isolation_proto.py` 3/3 OK (Zellprototyp +
  Verifier-Negativfälle).
  V116/O133: Gemessene Constraint-Zahlen Polygon vs. Dual
  (`poly_constraint_counts_20261222.json`): bus T=2/3/4/6/8 n=8 →
  278/519/828/1650/2744 Constraints, inter 64/192/384/960/1792; Dual T=4
  608/71 Separatoren; Redundanzrichtung sichtbar, aber noch kein Speedup.
  V117/O134: `shuffle4_45` (4 Netze, 8×8/10×8) >70 s Timeout im
  z3-Distanzmodell — Prototyp-Skalierungsgrenze.
  V118/O135: Polygon bus15_s8 114,095 s (1192,90 MB), sat/verifiziert;
  bus16_s8 bleibt Timeout >200 s.
  V119/O136: Regionengrenzen-Extraktion in `isolation_45_proto.py`:
  ganzzahlige 45°-Schleifen je Netz (two45 24/22 Punkte, shuffle3_45
  56/29/35), `all_45=True`, Test ergänzt.
  V120/O137: Separatoren doppelt in Netzpolygonen (two45 13 vs. 26,
  shuffle3_45 46 vs. 92); `region_boundary_edges` im JSON.
  V121/O138: bus16_s8 auch nach 250 s Timeout (1405,66 MB); bus15 bleibt Bestwert.
  V122/O139: Gesamtsuite 55/55 OK (Wall 49,55 s); R-F random 1000/4L auch
  mit max-passes 30 >180 s Timeout; 6L 109,232 s bleibt verifiziert.
  V123/O140: `verify_board` meldet fehlende Netze selbst; `test_grid_router`
  6/6 OK (Gesamtzahl Tests 56).
  V124/O141: Gesamtsuite 56/56 OK (Wall 49,75 s).
  V125/O142: Regionengrenzen zusätzlich mit Fläche/Unique-Vertex-Checks;
  two45 Summe 24 (=6×4), shuffle3_45 Summe 48 (=8×6), Tests 5/5.
  V126/O143: vorzeichenrichtige Flächen: `two45 --clearance` [1.0,16.25]
  Summe 17.25 (<24, Korridor 6.75); Pinch in net1 (`unique_vertices=False`)
  als Extraktionsgrenze dokumentiert.
  V127/O144: P5 n_seg pro Netz in `polyroute.py`: bus2 [8,10] sat/verifiziert
  in 1,491 s; Test `test_per_net_segments_build`.
  V128/O145: Gesamtsuite 57/57 OK (Wall 50,37 s).
  V129/O146: Polygon bus2_s26 Timeout 180 s (136,42 MB); bus2_s24 bleibt
  Bestwert (Segmentgrenze 24↔26).
  V130/O147: Polygon bus3_s10 41,212 s, bus4_s10 42,203 s, bus5_s10
  99,805 s, alle sat/verifiziert (5 Netze mit 10 Segmenten).
  V131/O148: bus6_s10 und bus4_s12 timeout 150 s; bus5_s10/bus4_s10 bleiben
  Bestwerte.
