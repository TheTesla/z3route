# Exakter Löser: gelöste Boards

Erzeugt mit `python experiments/exact_gallery.py`. Jede gezeigte Lösung hat den Verifier bestanden.
Zeiten: Median aus 5 Seeds, Quelle `results/runs/exact1000_exact.json`; Original: ein Lauf. `>`: das Original war
nach dieser Zeit nicht fertig, der Faktor ist dann eine Untergrenze.

![Übersicht](uebersicht.svg)

| Board | Netze | Segmente | Zeit | Original | Faktor |
|---|---:|---:|---:|---:|---:|
| [fanout6_n8](fanout6_n8.svg) | 6 | 7 | 0,15 ms | 42,8 s | 285.540× |
| [fanout18_n5](fanout18_n5.svg) | 18 | 4 | 0,63 ms | 91,2 s | 144.030× |
| [bus6_n8](bus6_n8.svg) | 6 | 7 | 0,16 ms | 100,0 s | 632.665× |
| [shuffle3_n8](shuffle3_n8.svg) | 3 | 7 | 0,47 ms | 5,51 s | 11.843× |
| [shuffle3_n12](shuffle3_n12.svg) | 3 | 11 | 0,45 ms | 21,2 s | 47.703× |
| [shuffle4_n8](shuffle4_n8.svg) | 4 | 7 | 0,53 ms | 7,06 s | 13.353× |
| [shuffle5_n8](shuffle5_n8.svg) | 5 | 7 | 1,07 ms | 70,4 s | 65.677× |
| [shuffle6_n8](shuffle6_n8.svg) | 6 | 7 | 10,44 ms | 68,1 s | 6.522× |
| [shuffle7_n8](shuffle7_n8.svg) | 7 | 7 | 30,37 ms | > 604,5 s (ungelöst) | > 19.904× |
| [tangle3_n8](tangle3_n8.svg) | 3 | 7 | 0,85 ms | 9,5 s | 11.149× |
| [tangle4_n8](tangle4_n8.svg) | 4 | 7 | 1,42 ms | 22,2 s | 15.705× |
| [crossing2_n8](crossing2_n8.svg) | 2 | 7 | 0,49 ms | 0,46 s, Lösung ungültig | 935× |
| [crossing4_n8](crossing4_n8.svg) | 4 | 7 | 4,41 ms | 11,5 s | 2.602× |
| [rand5](rand5.svg) | 7 | 6 | 1,32 ms | > 604,7 s (ungelöst) | > 458.421× |
| [rand11](rand11.svg) | 6 | 7 | 0,15 ms | 76,5 s | 506.358× |
| [rand12](rand12.svg) | 6 | 6 | 0,17 ms | 35,2 s | 208.148× |
| [rand17](rand17.svg) | 7 | 7 | 0,19 ms | > 607,1 s (ungelöst) | > 3.229.324× |
| [rand23](rand23.svg) | 5 | 4 | 0,13 ms | 2,33 s | 18.516× |
| [tight17](tight17.svg) | 8 | 4 | 2,14 ms | 13,9 s | 6.488× |
| [tight28](tight28.svg) | 8 | 4 | 0,84 ms | > 303,8 s (ungelöst) | > 360.774× |
| [tight45](tight45.svg) | 8 | 4 | 119,81 ms | > 303,0 s (ungelöst) | > 2.529× |
| [tight51](tight51.svg) | 7 | 4 | 2,05 ms | > 302,4 s (ungelöst) | > 147.284× |
| [tight54](tight54.svg) | 7 | 4 | 1,42 ms | 27,3 s | 19.205× |
