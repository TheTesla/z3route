# Echte Open-Source-Boards, neu geroutet

Demoprojekte aus KiCad 10 (Autoren: KiCad-Projekt und Mitwirkende, [Quelle](https://gitlab.com/kicad/code/kicad/-/tree/10.0/demos), Lizenz
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)). **Geändert:** alle Leiterbahnen und Vias entfernt und mit `board_engine.py` neu verlegt;
Klassenwerte unter dem Board-Minimum angehoben. Die Dateien hier stehen unter derselben Lizenz. Nicht gebaut, nicht elektrisch geprüft.

F/O: Kupferfehler / offene Verbindungen laut KiCad-DRC. Freerouting 2.6.0 mit Voreinstellungen, höchstens 300 s; es bekommt
die Regeln über KiCads DSN-Export, ein Teil seiner Fehler kann daher kommen. Je ein Lauf, `experiments/bench_real_boards.py`. Unsere
Läufe fanden bei hoher Fremdlast statt, die von Freerouting nicht.

| Board | Netze | von Hand: mm, Vias, F/O | Freerouting: mm, Vias, F/O, Zeit | hier: mm, Vias, F/O | erste Lösung | gesamt |
|---|---:|---|---|---|---:|---:|
| [ecc83-pp](ecc83-pp.svg) | 14 | 211, 0, 0/0 | 162, 0, 0/0, 7 s | 131, 0, 0/0 | 0,1 s | 11 s |
| [ecc83-pp_v2](ecc83-pp_v2.svg) | 14 | 219, 0, 0/0 | 162, 0, 0/0, 8 s | 134, 0, 0/0 | 0,1 s | 11 s |
| [sonde_xilinx](sonde_xilinx.svg) | 43 | 638, 3, 0/0 | 596, 6, 2/1, 16 s | 412, 8, 0/0 | 0,4 s | 27 s |
| [complex_hierarchy](complex_hierarchy.svg) | 54 | 1.265, 0, 0/0 | 711, 0, 72/86, 165 s | 839, 1, 0/0 | 0,6 s | 15 s |
| [pic_programmer](pic_programmer.svg) | 112 | 1.746, 6, 0/0 | 1.600, 0, 27/1, 26 s | 1.288, 1, 0/0 | 0,7 s | 19 s |
| [interf_u](interf_u.svg) | 174 | 5.102, 84, 0/0 | 4.604, 55, 0/3, 63 s | 4.315, 74, 0/0 | 14,1 s | 95 s |
| [multichannel_mixer](multichannel_mixer.svg) | 81 | 1.959, 29, 12/0 | 2.529, 49, 2/0, 46 s | 1.753, 32, 0/0 | 1,3 s | 70 s |
| StickHub | 48 | 743, 87, 0/0 | 588, 62, 6/0, 270 s | 425, 51, 0/0 | 3,6 s | 97 s |
| [coldfire_kit](coldfire_kit.svg) | 279 | 9.412, 253, 0/0 | kein Ergebnis, 302 s | 6.791, 313, 0/0 | 154,2 s | 442 s |

Kürzer heißt nicht besser: Rückströme und Störungen kennt der Router nicht. Beim ColdFire-Board laufen viele Signale durch die
Innenlagen und zerschneiden die Versorgungsflächen stärker als im Original (alles ist verbunden, die Flächen sind aber unruhiger).
Freerouting wurde beim ColdFire-Board auch in 15 Minuten nicht fertig (laut Protokoll bestenfalls 6 Verbindungen offen).
StickHub hat eine eigene, eingeschränkte Lizenz und liegt nicht bei.

![ecc83-pp](ecc83-pp.svg)
![ecc83-pp_v2](ecc83-pp_v2.svg)
![sonde_xilinx](sonde_xilinx.svg)
![complex_hierarchy](complex_hierarchy.svg)
![pic_programmer](pic_programmer.svg)
![interf_u](interf_u.svg)
![multichannel_mixer](multichannel_mixer.svg)
![coldfire_kit](coldfire_kit.svg)
