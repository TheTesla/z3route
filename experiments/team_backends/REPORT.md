# Team B – Nicht-z3-Backends (Bitwuzla, STP, Gimsatul) auf der allgemeinen SA9-Centerline-Formel

Datum: 19.12.2026 · Board-Instanzen: `bus6_n8`, `diagbus6_n8` (T=6, n=8, 735 Kollisionspaare) ·
Formel: allgemeine SA9-Centerline-Formel **ohne Channels** (`build_problem(..., collision_mode='sa9', use_channels=False)`),
d. h. exakt dieselbe Constraint-Menge wie die z3-Baseline. Alle Zeiten in Sekunden, Timeout 120 s.

## Methodik

- **SMT2-Export** (`export_smt2.py`): z3 wird *nur* als AST/Serialisierer benutzt (kein Solve):
  `build_problem()` → Solver-sexpr → `.smt2` (QF_BV, produce-models). Build und Export separat gemessen.
- **Bitwuzla 0.10.0** (`run_bitwuzla.py`): Python-API, `Parser.parse(parse_only=True)` → `check_sat()` →
  `get_value()` pro 8-Bit-Variable → exakte Geometrie-Verifikation mit `centerline_lib.verify_points`.
  Eingebauter SAT-Backend-Modus `--sat-solver`: nur **cadical** ist in dieser Installation einkompiliert
  (kissat/gimsatul/cms → `BitwuzlaException: not compiled in`).
- **STP 2.4.1** (`run_stp.py`): Binary auf derselben `.smt2`-Datei (`--SMTLIB2 -p`), Modell-Output
  (`define-fun |x_VCC_00| ... #x…`) geparst → gleiche exakte Verifikation.
- **Gimsatul 1.1.3** (`run_gimsatul_custom.py`): auf dem z3-freien Pure-Python-CNF-Encoder
  (`cnf_encoder.py`, Option (c)), threads=1 und 4; Modell → Verifikation wie in `run_custom_cnf.py`.

## Ergebnisse (alle Runs `sat` und geometrisch verifiziert ✓)

| Backend | Board | Build/Export (s) | Parse/Encode (s) | Solve (s) | Recovery (s) | Ergebnis | Verifiziert |
|---|---|---|---|---|---|---|---|
| Bitwuzla+CaDiCaL | bus6_n8 SA9 | 0.25 / 1.53 | 0.05 | **0.73** | 0.01 | sat | ✓ ja |
| Bitwuzla+CaDiCaL | diagbus6_n8 SA9 | 0.23 / 1.83 | 0.05 | **0.92** | 0.01 | sat | ✓ ja |
| Bitwuzla+CaDiCaL | bus6_n8 orig | 1.59 / 1.59 | 0.06 | 5.54 | 0.01 | sat | ✓ ja |
| STP 2.4.1 | bus6_n8 SA9 | 0.25 / 1.53 | – | 74.50 | 0.00 | sat | ✓ ja |
| STP 2.4.1 | diagbus6_n8 SA9 | 0.23 / 1.83 | – | 37.88 | 0.00 | sat | ✓ ja |
| STP 2.4.1 | bus6_n8 orig | 1.59 / 1.59 | – | 63.79 | 0.00 | sat | ✓ ja |
| Gimsatul t=1 (custom CNF) | bus6_n8 SA9 | 1.61 Encode / 0.71 Write | – | 21.67 | 0.08 | sat | ✓ ja |
| Gimsatul t=4 (custom CNF) | bus6_n8 SA9 | 1.60 Encode / 0.71 Write | – | 12.59 | 0.08 | sat | ✓ ja |
| Gimsatul t=1 (custom CNF) | diagbus6_n8 SA9 | 1.50 Encode / 0.69 Write | – | 21.68 | 0.07 | sat | ✓ ja |
| Gimsatul t=4 (custom CNF) | diagbus6_n8 SA9 | 1.49 Encode / 0.74 Write | – | 11.64 | 0.08 | sat | ✓ ja |

CNF-Größe (custom Encoder): bus6_n8: 281.574 vars / 908.503 Klauseln; diagbus6_n8: 281.440 / 908.045.

### Vergleich mit den z3-Baselines (aus dem Auftrag, bus6_n8)

| Pfad | Gesamtkosten (Build+Export+Solve+Recovery, s) |
|---|---|
| z3 orig | 220.70 (solve) |
| z3 SA9 | 28.17 (solve) |
| z3-Bitblast + Kissat | 41.22 + 25.97 (Export) + 31.21 (Recovery) |
| custom CNF Kissat / CaDiCaL | 22.11 / 14.59 (+ Encode) |
| **Bitwuzla+CaDiCaL (SA9)** | **≈ 2.5 gesamt** (0.25+1.53+0.73+0.01) |
| STP (SA9) | ≈ 76.3 gesamt |
| Gimsatul t=4 (custom CNF) | ≈ 15.0 gesamt |

## Parser-/Werkzeug-Probleme (chronologisch, alle gelöst)

1. **Bitwuzla-Python-API**: Konstruktor ist `Parser(TermManager(), Options)` – `Parser(options)` und
   ein `Language`-Enum existieren in 0.10.0 nicht (anders als in neueren Versionen dokumentiert).
2. `Parser.parse(..., parse_only=False)` führt `check-sat` + Modell-Druck *während* des Parse aus und
   gibt `None` zurück (kein bool) – deshalb `parse_only=True` + `configure_auto_print_model(False)`,
   damit sich Parse- und Solve-Zeit sauber trennen lassen.
3. z3s `sexpr()`-Export deklariert nur Variablen, die in Constraints vorkommen (`dr_*`/`l_*` des letzten
   Tracepunkts fehlen) – Recovery defaultet diese auf 0 (semantisch unbeobachtbar, Verifikation bestätigt).
4. Bitwuzla-Modellwerte sind Binärstrings (`str(term.value())` → `#b…`), STP druckt hex/binär mit
   Pipes-Symbolen (`|x_VCC_00|`) und Leerzeichen (`( define-fun …`) – beide Parser darauf angepasst.
5. STP schreibt `sat`/`unsat` klein (nicht `SATISFIABLE`) – Status-Erkennung per Regex `\b(sat|unsat)\b`.
6. STP-Option `--binary` existiert in 2.4.1 nicht (rc=255); korrekt ist nur `--SMTLIB2`.
7. **Gimsatul-Pfad**: `/home/stefan/tools/gimsatul/gimsatul` existiert nicht – die Binary liegt direkt
   unter `/home/stefan/tools/gimsatul` (Datei, nicht Verzeichnis).
8. Bitwuzla-SAT-Backends kissat/gimsatul/cms sind in der Python-Installation nicht einkompiliert
   (nur cadical) – deshalb nur ein Bitwuzla-Backend getestet.

## Fazit: Hilft es, z3 zu entfernen?

**Ja, deutlich – mit Bitwuzla.** Bitwuzla+CaDiCaL löst die identische allgemeine SA9-Formel auf
bus6_n8 in **0,73 s solve** (z3: 28,17 s; z3-orig: 220,7 s) und diagbus6_n8 in 0,92 s (z3 SA9: 11,12 s).
Selbst inklusive SMT2-Export (1,5–1,8 s, z3 nur als Serialisierer) liegt der Gesamtpfad bei **≈ 2,5 s** –
>10× schneller als z3 SA9 und ohne z3 im Solve-Pfad. Modell-Extraktion und exakte Geometrie-Verifikation
funktionieren in allen Fällen (alle Runs verified ✓); ein Recovery-Problem wie beim z3-Bitblast-Pfad
(31 s Recovery) existiert hier nicht, da Bitwuzla/STP direkt über die Original-Variablen modellieren.

**STP ist kein Ersatz**: 37–75 s solve (≈ z3-orig-Niveau), trotz korrekter, verifizierter Modelle.

**Gimsatul auf dem custom CNF** liegt mit 21,7 s (t=1) bzw. 11,6–12,6 s (t=4) etwas hinter Kissat
(22,1 s) bzw. CaDiCaL (14,6 s) auf derselben Instanz – Parallelität (4 Threads) bringt hier ~45 %,
reicht aber nicht an Bitwuzla heran. Auffällig: Bitwuzla braucht für dieselbe Semantik nur ~0,7–0,9 s,
während alle CNF-Pfade 12–22 s brauchen – Bitwuzlas word-level-Preprocessing (Prop/Bitblast-Pipeline)
verdichtet die Formel stark.

Keine Timeouts; kein Run blieb unverifiziert.

## Dateien

- `export_smt2.py` – SA9/orig-Formel → SMT2 (z3 nur als AST-Serialisierer)
- `run_bitwuzla.py` – Bitwuzla-Python-API: parse → check_sat → get_value → verify
- `run_stp.py` – STP-Binary auf SMT2 → Modell-Parser → verify
- `run_gimsatul_custom.py` – Gimsatul auf custom pure-Python CNF → verify
- `aggregate.py` – fasst alle result-JSONs zu `results/summary.json` zusammen
- `data/*.smt2` + `data/*_meta.json` – exportierte Formeln (bus6_n8_sa9, diagbus6_n8_sa9, bus6_n8_orig, Smoke bus3_n5)
- `results/*.json`, `results/*_polys.json` – Rohdaten + rekonstruierte Polylinien
- `results/summary.json` – aggregierte Tabelle
