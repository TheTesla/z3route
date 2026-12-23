# Echte Open-Source-Boards, neu geroutet

Demoprojekte aus KiCad 10 (Autoren: KiCad-Projekt und Mitwirkende, [Quelle](https://gitlab.com/kicad/code/kicad/-/tree/10.0/demos), Lizenz
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)). **Geändert:** alle Leiterbahnen und Vias entfernt und mit `board_engine.py` neu verlegt;
Klassenwerte unter dem Board-Minimum angehoben. Die Dateien hier stehen unter derselben Lizenz. Nicht gebaut, nicht elektrisch geprüft.

F/O: Kupferfehler / offene Verbindungen laut KiCad-DRC. Freerouting 2.6.0 mit Voreinstellungen, höchstens 300 s; es bekommt
die Regeln über KiCads DSN-Export, ein Teil seiner Fehler kann daher kommen. Je ein Lauf, `experiments/bench_real_boards.py`.

| Board | Netze | von Hand: mm, Vias, F/O | Freerouting: mm, Vias, F/O, Zeit | hier: mm, Vias, F/O | erste Lösung |
|---|---:|---|---|---|---:|
| [ecc83-pp](ecc83-pp.svg) | 14 | 211, 0, 0/0 | 162, 0, 0/0, 7 s | 131, 0, 0/0 | 0,1 s |
| [ecc83-pp_v2](ecc83-pp_v2.svg) | 14 | 219, 0, 0/0 | 162, 0, 0/0, 8 s | 134, 0, 0/0 | 0,1 s |
| [sonde_xilinx](sonde_xilinx.svg) | 43 | 638, 3, 0/0 | 596, 6, 2/1, 16 s | 412, 8, 0/0 | 0,4 s |
| [complex_hierarchy](complex_hierarchy.svg) | 54 | 1.265, 0, 0/0 | 711, 0, 72/86, 165 s | 839, 1, 0/0 | 0,3 s |
| [pic_programmer](pic_programmer.svg) | 112 | 1.746, 6, 0/0 | 1.600, 0, 27/1, 26 s | 1.288, 1, 0/0 | 0,4 s |
| [interf_u](interf_u.svg) | 174 | 5.102, 84, 0/0 | 4.604, 55, 0/3, 63 s | 4.584, 92, 0/0 | 77,9 s |
| [multichannel_mixer](multichannel_mixer.svg) | 81 | 1.959, 29, 12/0 | 2.529, 49, 2/0, 46 s | 1.984, 44, 0/0 | 1,2 s |
| StickHub | 48 | 743, 87, 0/0 | 588, 62, 6/0, 270 s | 501, 57, 0/0 | 12,7 s |
| kit-dev-coldfire-xilinx_5213 | 279 | 9.412, 253, 0/0 | kein Ergebnis, 302 s | 6.621, 315, 0/31 | unvollständig |

StickHub (eigene Lizenz, nicht kommerziell) und das unvollständige ColdFire-Board liegen nicht bei.

![ecc83-pp](ecc83-pp.svg)
![ecc83-pp_v2](ecc83-pp_v2.svg)
![sonde_xilinx](sonde_xilinx.svg)
![complex_hierarchy](complex_hierarchy.svg)
![pic_programmer](pic_programmer.svg)
![interf_u](interf_u.svg)
![multichannel_mixer](multichannel_mixer.svg)
