# Geroutete Beispiele

Erzeugt mit `python experiments/make_examples.py` aus den Ergebnis-JSONs. Alle vollständigen Lösungen
haben den exakten Verifier bestanden. Bei mehreren Läufen ist der Medianlauf gezeigt.
Vergleichszeiten sind Einzelläufe, teils unter Parallellast; Quelle siehe Tabelle.
Trace-Läufe: 5 Seeds seriell, bei shuffle6-8 und crossing4 weitere 12 Seeds mit 5 parallelen Läufen.

## Echte Open-Source-Boards

[Neu geroutet und mit Handlayout und Freerouting verglichen](kicad/oshw/README.md)

![interf_u](kicad/oshw/interf_u.svg)

## Exakter Löser

[Alle Bilder mit Zeit und Faktor gegenüber dem Original](exakt/README.md) (`python experiments/exact_gallery.py`)

![Exakter Löser](exakt/uebersicht.svg)

## OPV-Board in allen Varianten

Gleiche Platzierung und gleiches SAT-Routing; die Varianten werden daraus ohne weitere SAT-Aufrufe abgeleitet
(`experiments/opamp_variants.py`). Zeit = Platzierung + Routing + Ableitung.

| Variante | Zeit | geprüft |
|---|---:|---|
| [Leiterbahnen mit Bögen](opamp_arc.svg) | 21,10 s | ja |
| [Isolation](opamp_iso.svg) | 32,93 s | ja |
| [Isolation mit Bögen](opamp_arc_iso.svg) | 44,02 s | ja |
| [Kupferpolygone](opamp_poly.svg) | 33,48 s | ja |
| [Kupferpolygone mit Bögen](opamp_arc_poly.svg) | 35,77 s | ja |

![Leiterbahnen mit Bögen](opamp_arc.svg)
![Isolation](opamp_iso.svg)
![Isolation mit Bögen](opamp_arc_iso.svg)
![Kupferpolygone](opamp_poly.svg)
![Kupferpolygone mit Bögen](opamp_arc_poly.svg)

## KiCad-Boards mit Design-Rules und Vias

`python experiments/kicad_route.py board.kicad_pcb --use-planes --out board_routed` liest Breite, Abstand und Via-Maße
aus den Netzklassen der `.kicad_pro`. Geprüft mit eigenem Regel-Check und mit dem DRC von KiCad 10.0.8 (`experiments/kicad_drc.py`).
Beim OPV-Board die Flächen nach dem Öffnen in KiCad mit `B` füllen.

| Board | Zeit | Ergebnis | Vias | Leiterbahn |
|---|---:|---|---:|---:|
| [OPV, GND-Fläche unten](kicad/opamp_routed.svg) | 1,73 s | vollständig | 13 | 110,30 mm |
| [OPV ohne Fläche, 2 Lagen](kicad/opamp_noplane_routed.svg) | 7,60 s | vollständig | 14 | 184,30 mm |
| [Airbag-Steuergerät, 4 Lagen](kicad/airbag/airbag.svg) | 14,08 s | vollständig | 71 | 712,10 mm |
| [Airbag-Steuergerät, 2 Lagen](kicad/airbag/airbag_2lagen.svg) | 17,95 s | vollständig | 66 | 804,40 mm |

Das Airbag-Board ist nur ein Routing-Beispiel mit erfundener Pinbelegung, kein Sicherheitsentwurf.
Projekt: [`kicad/airbag/`](kicad/airbag/) mit [Schaltplan (PDF)](kicad/airbag/airbag_schaltplan.pdf), Symbol- und Footprint-Bibliothek.
DRC, Schaltplan-Abgleich und ERC in KiCad: 0 Fehler.

![Schaltplan](kicad/airbag/airbag_schaltplan.svg)

## SRS-Steuergerät, 6 Lagen

84 Bauteile aus den KiCad-Bibliotheken, 93 Netze: erste vollständige Lösung nach 19,25 s, danach Leitungslänge verkürzt; 232 Vias, 2544,10 mm.
**Generisches Routing-Beispiel, mit keinem Fahrzeug kompatibel, nicht simuliert, kein Sicherheitsentwurf, nicht für den Einbau.**
Projekt: [`kicad/srs/`](kicad/srs/). KiCad: DRC 0 Fehler, 0 offen, 0 Abweichungen zum Schaltplan, 1 ERC-Hinweis (SDX der IMU liegt laut Datenblatt auf GND).

![SRS, 6 Lagen](kicad/srs/srs.svg)

### Airbag-Board (4 Lagen) in allen Varianten

Aus dem fertigen Routing abgeleitet mit `experiments/kicad_variants.py`. DRC in KiCad 10.0.8: 0 Fehler, 0 offene Verbindungen.

| Variante | Ableitung | Flächen | Bögen | geprüft |
|---|---:|---:|---:|---|
| [Leiterbahnen mit Bögen](kicad/airbag/varianten/airbag_arc.svg) | 1,19 s |  | 45 | ja |
| [Isolation](kicad/airbag/varianten/airbag_iso.svg) | 7,35 s | 137 |  | ja |
| [Isolation mit Bögen](kicad/airbag/varianten/airbag_arc_iso.svg) | 8,61 s | 137 | 468 | ja |
| [Kupferpolygone](kicad/airbag/varianten/airbag_poly.svg) | 8,01 s | 183 |  | ja |
| [Kupferpolygone mit Bögen](kicad/airbag/varianten/airbag_arc_poly.svg) | 9,75 s | 183 |  | ja |

![Leiterbahnen mit Bögen](kicad/airbag/varianten/airbag_arc.svg)
![Isolation](kicad/airbag/varianten/airbag_iso.svg)
![Isolation mit Bögen](kicad/airbag/varianten/airbag_arc_iso.svg)
![Kupferpolygone](kicad/airbag/varianten/airbag_poly.svg)
![Kupferpolygone mit Bögen](kicad/airbag/varianten/airbag_arc_poly.svg)

### SRS-Board (6 Lagen) in allen Varianten

Aus dem fertigen Routing abgeleitet mit `experiments/kicad_variants.py`. DRC in KiCad 10.0.8: 0 Fehler, 0 offene Verbindungen.

| Variante | Ableitung | Flächen | Bögen | geprüft |
|---|---:|---:|---:|---|
| [Leiterbahnen mit Bögen](kicad/srs/varianten/srs_arc.svg) | 19,81 s |  | 500 | ja |
| [Isolation](kicad/srs/varianten/srs_iso.svg) | 48,62 s | 843 |  | ja |
| [Isolation mit Bögen](kicad/srs/varianten/srs_arc_iso.svg) | 63,82 s | 842 | 3132 | ja |
| [Kupferpolygone](kicad/srs/varianten/srs_poly.svg) | 55,73 s | 1107 |  | ja |
| [Kupferpolygone mit Bögen](kicad/srs/varianten/srs_arc_poly.svg) | 70,26 s | 1107 |  | ja |

![Leiterbahnen mit Bögen](kicad/srs/varianten/srs_arc.svg)
![Isolation](kicad/srs/varianten/srs_iso.svg)
![Isolation mit Bögen](kicad/srs/varianten/srs_arc_iso.svg)
![Kupferpolygone](kicad/srs/varianten/srs_poly.svg)
![Kupferpolygone mit Bögen](kicad/srs/varianten/srs_arc_poly.svg)

![OPV, GND-Fläche unten](kicad/opamp_routed.svg)
![OPV ohne Fläche, 2 Lagen](kicad/opamp_noplane_routed.svg)
![Airbag-Steuergerät, 4 Lagen](kicad/airbag/airbag.svg)
![Airbag-Steuergerät, 2 Lagen](kicad/airbag/airbag_2lagen.svg)

## Echte Schaltung: Doppel-OPV, 19 Bauteile (Platzierung und Routing, 4 Prozesse)

| Board | Netze | Zeit (Median) | gelöst/Läufe | längster gelöster Lauf | Vorher | Quelle vorher |
|---|---:|---:|---:|---:|---|---|
| [Audio-Vorverstärker](opamp_preamp.svg) | 12 | **21,01 s** | 2/3 | 21,01 s | neu |  |

### Audio-Vorverstärker: 21,01 s

![Audio-Vorverstärker](opamp_preamp.svg)

## Kreisbögen und Strecken (netzweise SAT-Suche, 4 Prozesse)

| Board | Netze | Zeit (Median) | gelöst/Läufe | längster gelöster Lauf | Vorher | Quelle vorher |
|---|---:|---:|---:|---:|---|---|
| [crossing2](arcs_crossing2.svg) | 2 | **0,67 s** | 3/3 | 0,78 s | neu |  |
| [shuffle3](arcs_shuffle3.svg) | 3 | **0,87 s** | 3/3 | 0,92 s | neu |  |
| [tangle4](arcs_tangle4.svg) | 4 | **4,99 s** | 3/3 | 21,47 s | neu |  |
| [shuffle4](arcs_shuffle4.svg) | 4 | **4,35 s** | 3/3 | 7,45 s | neu |  |
| [shuffle5](arcs_shuffle5.svg) | 5 | **14,22 s** | 3/3 | 15,06 s | neu |  |

### crossing2: 0,67 s

![crossing2](arcs_crossing2.svg)

### shuffle3: 0,87 s

![shuffle3](arcs_shuffle3.svg)

### tangle4: 4,99 s

![tangle4](arcs_tangle4.svg)

### shuffle4: 4,35 s

![shuffle4](arcs_shuffle4.svg)

### shuffle5: 14,22 s

![shuffle5](arcs_shuffle5.svg)

## Polygone mit Kreisbögen (1 Prozess, 9 Läufe gleichzeitig)

| Board | Netze | Zeit (Median) | gelöst/Läufe | längster gelöster Lauf | Vorher | Quelle vorher |
|---|---:|---:|---:|---:|---|---|
| [bus4_n8](arcpoly_bus4_n8.svg) | 4 | **3,36 s** | 3/3 | 3,54 s | neu |  |
| [staggered3_n10](arcpoly_staggered3_n10.svg) | 3 | **21,24 s** | 3/3 | 29,42 s | neu |  |
| [bus2_n16](arcpoly_bus2_n16.svg) | 2 | **3,00 s** | 3/3 | 3,51 s | neu |  |

### bus4_n8: 3,36 s

![bus4_n8](arcpoly_bus4_n8.svg)

### staggered3_n10: 21,24 s

![staggered3_n10](arcpoly_staggered3_n10.svg)

### bus2_n16: 3,00 s

![bus2_n16](arcpoly_bus2_n16.svg)

## Isolation mit Kreisbögen (1 Prozess, Gesamtzeit)

| Board | Netze | Zeit (Median) | gelöst/Läufe | längster gelöster Lauf | Vorher | Quelle vorher |
|---|---:|---:|---:|---:|---|---|
| [shuffle3_big](arciso_shuffle3_big.svg) | 3 | **0,32 s** | 1/1 | 0,32 s | neu |  |
| [rev4](arciso_rev4.svg) | 4 | **0,68 s** | 1/1 | 0,68 s | neu |  |
| [rev6](arciso_rev6.svg) | 6 | **3,90 s** | 1/1 | 3,90 s | neu |  |

### shuffle3_big: 0,32 s

![shuffle3_big](arciso_shuffle3_big.svg)

### rev4: 0,68 s

![rev4](arciso_rev4.svg)

### rev6: 3,90 s

![rev6](arciso_rev6.svg)

## Trace (netzweise SAT-Suche, 1 Prozess, Gesamtzeit)

| Board | Netze | Zeit (Median) | gelöst/Läufe | längster gelöster Lauf | Vorher | Quelle vorher |
|---|---:|---:|---:|---:|---|---|
| [shuffle3_n12](trace_shuffle3_n12.svg) | 3 | **0,07 s** | 5/5 | 0,09 s | Original 36,14 s | V56 |
| [shuffle5_n8](trace_shuffle5_n8.svg) | 5 | **0,61 s** | 5/5 | 0,92 s | Original 195,0 s | orig_shuffle5_n8_par4 |
| [shuffle6_n8](trace_shuffle6_n8.svg) | 6 | **1,31 s** | 17/17 | 6,61 s | Original 190,8 s | orig_shuffle6_n8_par4 |
| [shuffle7_n8](trace_shuffle7_n8.svg) | 7 | **5,34 s** | 15/17 | 18,74 s | Original > 240 s (ungelöst) | orig_shuffle7_n8_par4 |
| [shuffle8_n8](trace_shuffle8_n8.svg) | 8 | **18,15 s** | 10/17 | 19,19 s | Original nicht gemessen |  |
| [tangle4_n8](trace_tangle4_n8.svg) | 4 | **0,39 s** | 5/5 | 0,79 s | Lazy 4,8 s; Original nicht gemessen | deepen_direct_tangle4_n8 |
| [crossing4_n8](trace_crossing4_n8.svg) | 4 | **1,28 s** | 17/17 | 4,42 s | Lazy 7,0 s; Original nicht gemessen | V94 |
| [stm3230_n8](trace_stm3230_n8.svg) | 30 | **0,71 s** | 5/5 | 0,77 s | bisher > 300 s (ungelöst) | V39/V43 |
| [fanout6_n32](trace_fanout6_n32.svg) | 6 | **0,08 s** | 5/5 | 0,08 s | STP-P 34,9 s | V42 |

### shuffle3_n12: 0,07 s

![shuffle3_n12](trace_shuffle3_n12.svg)

### shuffle5_n8: 0,61 s

![shuffle5_n8](trace_shuffle5_n8.svg)

### shuffle6_n8: 1,31 s

![shuffle6_n8](trace_shuffle6_n8.svg)

### shuffle7_n8: 5,34 s

![shuffle7_n8](trace_shuffle7_n8.svg)

### shuffle8_n8: 18,15 s

![shuffle8_n8](trace_shuffle8_n8.svg)

### tangle4_n8: 0,39 s

![tangle4_n8](trace_tangle4_n8.svg)

### crossing4_n8: 1,28 s

![crossing4_n8](trace_crossing4_n8.svg)

### stm3230_n8: 0,71 s

![stm3230_n8](trace_stm3230_n8.svg)

### fanout6_n32: 0,08 s

![fanout6_n32](trace_fanout6_n32.svg)

## Polygon (netzweise SAT-Suche, 1 Prozess, Gesamtzeit)

| Board | Netze | Zeit (Median) | gelöst/Läufe | längster gelöster Lauf | Vorher | Quelle vorher |
|---|---:|---:|---:|---:|---|---|
| [bus2_s24](polygon_bus2_s24.svg) | 2 | **0,55 s** | 1/1 | 0,55 s | STP 99,9 s | V75 |
| [bus16_s24](polygon_bus16_s24.svg) | 16 | **30,12 s** | 1/1 | 30,12 s | nicht gemessen |  |
| [bus5_s10](polygon_bus5_s10.svg) | 5 | **14,98 s** | 1/1 | 14,98 s | STP 99,8 s | V130 |
| [bus8_s8](polygon_bus8_s8.svg) | 8 | **17,53 s** | 1/1 | 17,53 s | STP 38,7 s | V74 |
| [bus12_s8](polygon_bus12_s8.svg) | 12 | **33,89 s** | 1/1 | 33,89 s | STP 68,3 s | V102-V106 |
| [bus16_s8](polygon_bus16_s8.svg) | 16 | **46,10 s** | 1/1 | 46,10 s | STP > 250 s (ungelöst) | V102-V106 |

### bus2_s24: 0,55 s

![bus2_s24](polygon_bus2_s24.svg)

### bus16_s24: 30,12 s

![bus16_s24](polygon_bus16_s24.svg)

### bus5_s10: 14,98 s

![bus5_s10](polygon_bus5_s10.svg)

### bus8_s8: 17,53 s

![bus8_s8](polygon_bus8_s8.svg)

### bus12_s8: 33,89 s

![bus12_s8](polygon_bus12_s8.svg)

### bus16_s8: 46,10 s

![bus16_s8](polygon_bus16_s8.svg)

## Isolation (Wege-Reduktion, reine Lösezeit)

| Board | Netze | Zeit (Median) | gelöst/Läufe | längster gelöster Lauf | Vorher | Quelle vorher |
|---|---:|---:|---:|---:|---|---|
| [shuffle3_big](isolation_shuffle3_big.svg) | 3 | **0,44 s** | 1/1 | 0,44 s | z3/Bitwuzla-Dreiecksmodell 7,75 s (mit no-pinch) | V169 |
| [rev6](isolation_rev6.svg) | 6 | **5,67 s** | 1/1 | 5,67 s | neu |  |
| [wide3 --clearance](isolation_wide3-clearance.svg) | 3 | **1,33 s** | 1/1 | 1,33 s | neu |  |

### shuffle3_big: 0,44 s

![shuffle3_big](isolation_shuffle3_big.svg)

### rev6: 5,67 s

![rev6](isolation_rev6.svg)

### wide3 --clearance: 1,33 s

![wide3 --clearance](isolation_wide3-clearance.svg)
