# Geroutete Beispiele

Erzeugt mit `python experiments/make_examples.py` aus den Ergebnis-JSONs. Alle Lösungen
haben den exakten Verifier bestanden. Bei mehreren Läufen ist der Medianlauf gezeigt.
Vergleichszeiten sind Einzelläufe, teils unter Parallellast; Quelle siehe Tabelle.
Bei Isolation mit `--clearance` sind Punktkontakte zwischen Netzen noch möglich.

## Trace (netzweise SAT-Suche, 1 Prozess, Gesamtzeit)

| Board | Netze | Zeit (Median) | gelöst/Läufe | längster gelöster Lauf | Vorher | Quelle vorher |
|---|---:|---:|---:|---:|---|---|
| [shuffle3_n12](trace_shuffle3_n12.svg) | 3 | **0,07 s** | 5/5 | 0,09 s | Original 36,14 s | V56 |
| [shuffle5_n8](trace_shuffle5_n8.svg) | 5 | **0,61 s** | 5/5 | 0,92 s | Original 195,0 s | orig_shuffle5_n8_par4 |
| [shuffle6_n8](trace_shuffle6_n8.svg) | 6 | **1,22 s** | 5/5 | 6,61 s | Original 190,8 s | orig_shuffle6_n8_par4 |
| [shuffle7_n8](trace_shuffle7_n8.svg) | 7 | **0,81 s** | 5/5 | 7,47 s | Original > 240 s (ungelöst) | orig_shuffle7_n8_par4 |
| [shuffle8_n8](trace_shuffle8_n8.svg) | 8 | **1,74 s** | 4/5 | 2,53 s | Original nicht gemessen |  |
| [tangle4_n8](trace_tangle4_n8.svg) | 4 | **0,39 s** | 5/5 | 0,79 s | Lazy 4,8 s; Original nicht gemessen | deepen_direct_tangle4_n8 |
| [crossing4_n8](trace_crossing4_n8.svg) | 4 | **0,56 s** | 5/5 | 2,21 s | Lazy 7,0 s; Original nicht gemessen | V94 |
| [stm3230_n8](trace_stm3230_n8.svg) | 30 | **0,71 s** | 5/5 | 0,77 s | bisher > 300 s (ungelöst) | V39/V43 |
| [fanout6_n32](trace_fanout6_n32.svg) | 6 | **0,08 s** | 5/5 | 0,08 s | STP-P 34,9 s | V42 |

### shuffle3_n12: 0,07 s

![shuffle3_n12](trace_shuffle3_n12.svg)

### shuffle5_n8: 0,61 s

![shuffle5_n8](trace_shuffle5_n8.svg)

### shuffle6_n8: 1,22 s

![shuffle6_n8](trace_shuffle6_n8.svg)

### shuffle7_n8: 0,81 s

![shuffle7_n8](trace_shuffle7_n8.svg)

### shuffle8_n8: 1,74 s

![shuffle8_n8](trace_shuffle8_n8.svg)

### tangle4_n8: 0,39 s

![tangle4_n8](trace_tangle4_n8.svg)

### crossing4_n8: 0,56 s

![crossing4_n8](trace_crossing4_n8.svg)

### stm3230_n8: 0,71 s

![stm3230_n8](trace_stm3230_n8.svg)

### fanout6_n32: 0,08 s

![fanout6_n32](trace_fanout6_n32.svg)

## Polygon (netzweise SAT-Suche, 1 Prozess, Gesamtzeit)

| Board | Netze | Zeit (Median) | gelöst/Läufe | längster gelöster Lauf | Vorher | Quelle vorher |
|---|---:|---:|---:|---:|---|---|
| [bus5_s10](polygon_bus5_s10.svg) | 5 | **14,98 s** | 1/1 | 14,98 s | STP 99,8 s | V130 |
| [bus8_s8](polygon_bus8_s8.svg) | 8 | **17,53 s** | 1/1 | 17,53 s | STP 38,7 s | V74 |
| [bus12_s8](polygon_bus12_s8.svg) | 12 | **33,89 s** | 1/1 | 33,89 s | STP 68,3 s | V102-V106 |
| [bus16_s8](polygon_bus16_s8.svg) | 16 | **46,10 s** | 1/1 | 46,10 s | STP > 250 s (ungelöst) | V102-V106 |

### bus5_s10: 14,98 s

![bus5_s10](polygon_bus5_s10.svg)

### bus8_s8: 17,53 s

![bus8_s8](polygon_bus8_s8.svg)

### bus12_s8: 33,89 s

![bus12_s8](polygon_bus12_s8.svg)

### bus16_s8: 46,10 s

![bus16_s8](polygon_bus16_s8.svg)

## Isolation (Bitwuzla, reine Lösezeit)

| Board | Netze | Zeit (Median) | gelöst/Läufe | längster gelöster Lauf | Vorher | Quelle vorher |
|---|---:|---:|---:|---:|---|---|
| [shuffle3_big --clearance](isolation_shuffle3_big_clearance.svg) | 3 | **4,85 s** | 1/1 | 4,85 s | z3 58,5 s | V111 |
| [shuffle3_big --no-pinch](isolation_shuffle3_big_no-pinch.svg) | 3 | **7,75 s** | 1/1 | 7,75 s | z3 > 65 s (ungelöst) | V139 |

### shuffle3_big --clearance: 4,85 s

![shuffle3_big --clearance](isolation_shuffle3_big_clearance.svg)

### shuffle3_big --no-pinch: 7,75 s

![shuffle3_big --no-pinch](isolation_shuffle3_big_no-pinch.svg)
