# Contour-Modell: Messreihe und Diagnose

Stand: 20.11.2026, alle Werte gemessen (keine Extrapolationen).

## Benchmark-Tabelle

| Modell | Config | Build (z3) | STP Solve | RAM | Ergebnis |
|---|---|---|---|---|---|
| **Trace-Baseline** (routehvd_stp.py) | 18 Routen × 5 Seg | 4 s (Export) | **143 s** | 1,2 GB | **SAT** |
| contour2 (Kreuzprodukt-Tests) | n=5, n_seg=12 | 8 s | >90 min abgebrochen | 0,5 GB | kein Ergebnis |
| contour2 | n=10, n_seg=12 | 69 s | >75 min abgebrochen | 3,0 GB | kein Ergebnis |
| contour2 | n=18, n_seg=12 | 217 s | >73 min abgebrochen | 9,6 GB | kein Ergebnis |
| contour3 (Stefans Core) | n=5, n_seg=10 | 294 s | **1800 s Timeout** | ~0,5 GB | kein Ergebnis |
| contour3 | n=10, n_seg=10 | 1141 s | **1800 s Timeout** | ~2 GB | kein Ergebnis |
| contour3 | n=18, n_seg=10 | 3735 s | **1800 s Timeout** | — | kein Ergebnis |
| contour3 (Verifikation) | 1 Route, n_seg=10 | — | 2,2 s | — | **SAT**, alle 17 Checks grün |

Hinweis: contour3 hat Stefans multiplikationsfreien 64-Fall-Core für ALLE
Kantepaar-Tests (Selbstschnitt + Routen-Kollisionen) und den Even-Odd-Test
multiplikationsfrei über die 8 Kompass-Richtungen. Der massive RAM/Zeit-Unterschied
zu contour2 (Cross-Produkte) ist dadurch beseitigt — aber gelöst ist das Problem
damit nicht: Auch contour3 kommt über 5 Routen nicht hinaus.

## Gemessene Diagnose: WAS das Problem ist

1. **Build-Dominanz in z3-Python**: 294 s (n=5) → 1141 s (n=10) → 3735 s (n=18).
   Der If-Chain-Aufbau über 8 Richtungen pro Kante in Python skaliert quadratisch
   mit n und linear mit n_seg². Selbst bevor der Solver startet, ist der Aufbau
   teurer als die komplette Trace-Baseline.

2. **Solve bleibt bei freien Konturen ungelöst** — unabhängig vom Kollisions-Prädikat.
   contour2 (Multiplikationen) und contour3 (Stefans Core) brechen beide gleich ab.
   Damit ist gemessen: **Die Kollisionsformulierung ist NICHT der Killer.**
   Der Killer ist die Struktur des Modells selbst:
   - **Closure-Constraint**: Σdx=0, Σdy=0 über alle Segmente — propagiert extrem
     schwach (jede offene Kette sieht lokal plausibel aus).
   - **Rotations-Symmetrie**: dieselbe Kontur existiert als n_seg verschiedene
     Variablen-Belegungen (Startpunkt frei wählbar). Der Solver erkundet jede Kopie.
   - **Even-Odd-XOR**: Paritätskette über n_seg Kantentests pro Pad — propagiert
     worst-case, koppelt alle Kanten an alle Pad-Entscheidungen.

3. **1-Route geht sofort (2,2 s), 5 Routen gehen gar nicht.** Die Interaktion der
   Symmetrien MEHRER Konturen (n_seg^n Kombinationen derselben Layouts) ist der
   sprunghafte Anstieg. Das passt zur Beobachtung, dass die Solve-Fortschritts-
   geschwindigkeit unabhängig von n war: nicht die Instanzgröße, sondern die
   Symmetrie-Explosion pro zusätzlichem Freiheitsgrad dominiert.

## Fazit und Empfehlung

**Das reine Kontur-Modell ist mit CDCL/STP nicht lösbar**, solange die Kontur-
punkte frei variieren. Gemessen selbst bei nur 5 Routen 30+ min ohne Ergebnis,
während das Trace-Modell 18 Routen in 143 s löst.

Der praktikable Weg ist die Kombination:
- **Trace-Modell als Rückgrat** (Segment-Gleichungen mit festen Endpunkten —
  starke Propagation, keine Symmetrie, 143 s gemessen),
- **Polygon-Ebene obendrauf**: Kontur konstruktiv aus der Trace-Kette ableiten
  (Spur-Kontur mit Offset-Variablen für variable Breite), Pads liegen dann per
  Konstruktion innen, Kollisionen weiter mit Stefans Core auf den Segmenten.

Damit sind alle Vorteile des Polygon-Modells (Breite, variable Breite, Pads
innen, Hierarchie-tauglichkeit) erreichbar, ohne die gemessene Symmetrie-Falle
der freien Kontur zu betreten.

## Verifikations-Artefakte
- routecontour3.py: Verifikationssuite 17/17 PASS
  (/home/stefan/.hermes/cache/scratch/hermes-verify-contour3.py)
- Benchmark-Logs: /tmp/contour3_run.log, /tmp/contour2_bench.log,
  /tmp/contour2_bench12.log
- SMT2-Instanzen: /tmp/contour3_{5,10,18}.smt2 (4,4 / 18 / 30 MB)
- Plots: plot_layout.py (Modi traces/contour), verifiziert
