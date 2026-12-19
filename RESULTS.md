# Verified routing results

**Kurzfassung (DE):** Jedes Bild ist ein vom Solver erzeugtes Layout, das der
unabhängige Python-Prüfer `verify()` vollständig abgenickt hat: Kontur
geschlossen, keine Selbstberührung, alle Pads innen (Rasterabdeckung 100 %), kein
Fremdkupfer verunreinigt. Die Modelle zeigen genau die Dinge, die ein
Centerline-Modell nicht kann: beliebig viele Pads an einer Bahn, Verzweigungen,
variable Breiten, ganze Flächen, Inseln, Layer und Vias, Pin-Tausch.

**Summary (EN):** every picture below is a solver layout that the independent
Python verifier accepted in full: closed contour, no self-touch, every pad
inside (raster coverage 100 %), no foreign copper contaminated.

| case | file | nets | pads | n_seg | STP | neck | area |
|---|---|---|---|---|---|---|---|
| branch (T-junction) | `branch.svg` | 1 | 3 | 18 | 45.1 s | 1.41 | 1378.5 |
| pour (5 pads, one area) | `pour.svg` | 1 | 5 | 20 | 106.4 s | 1.00 | 1434.0 |
| pour + island | `pour_island.svg` | 2 | 4+2 | 20 / 12 | — | — | — |
| pour + pour pad, signal around it | `pour_cutout.svg` | 2 | 5+2 | 20 | — | — | — |
| cross on two layers | `polybus…` / `cross_2layer` | 2 | 2+2 | 14 | 23.4 s | — | — |
| ground plane + vias | `layers_via.svg` | 3 | — | 16 | — | — | — |
| pin swap | `pin_swap.svg` | 2 | 2+2 | 14 | — | — | — |

`neck` is the measured narrowest constriction, `area` the copper area. Both are
*measured*, not constrained — a real DRC would additionally demand a minimum
width, which is the most obvious next constraint (see `POLYROUTE.md` §7).

## branch — one net, three pads

![branch](results/branch.png)

A single copper polygon, a narrow neck out to the third pad. This is the case a
centerline chain cannot express at all: a chain has one start and one end.

## pour — one copper area, five pads

![pour](results/pour.png)

Five pads inside one polygon, no prescribed order, variable thickness. This is
the "ground pour" primitive.

## bus, five nets — parallel bands

![bus 5 nets](results/bus5_s8.png)

Five nets side by side at 8 edges each, 105 s, all verified, every pad covered
1.0. This is the instance family that scales today: the polygon model solves it
up to 5 nets while the same board at 10 edges already misses the window.

## bus, eighteen nets — the notebook board as polygons

![bus 18 nets 8 edges](results/bus18_s8.png)

The 18-net board from `routehvd.ipynb`, routed as copper polygons with the pads
inside, 8 edges per net: SAT after 1434.7 s (24 min), python-verified, pad
coverage 1.0 on every net. The centerline baseline needs 143 s for the same
board, so the expressiveness premium is ~10×, not orders of magnitude.

![bus 18 nets 12 edges, channels](results/bus18_s12.png)

The same board with per-net channels (margin 3) and 12 edges per net: SAT in
~21 s, verified, pad coverage 1.0. Read this as a *benchmark bound*, not a
routing result: inside a channel the solver effectively draws a rectangle with
clipped corners, so the 45-degree freedom — the point of the model — is largely
gone. Channels make sense as a hierarchical decomposition *after* an
un-channelled route has decided where each net goes, not instead of it.

## one net — 8, 18 and 28 edges

![bus 1 net 8 edges](results/bus1_s8.png)

![bus 1 net 18 edges](results/bus1_s18.png)

![bus 1 net 28 edges](results/bus1_s28.png)

The smallest instance three times: 8 edges solve in 0.3 s, 18 in 5.7 s, 28 in
6.3 s, all verified. The copper gets *smaller* with more edges (784 → 554 → 634)
because the contour hugs the pads instead of bulging out — more edges are an
accuracy gain, and a single net can afford them. Note that the 1-net curve is
not monotone: 12 edges (16.7 s) is the worst point of the row.

## cross on two layers

![cross 2 layer](results/cross_2layer.png)

Two nets whose pads face each other across each other's path; on separate layers
they simply overlap, and only the pad rings have to keep them honest.

## Notes on reading the pictures
* pads are drawn as white squares when they have a radius, as crosses when they
  are points (`r = 0`); the model treats them as a square/pixel with a 1-unit
  probe ring, never as a fattened marker.
* one panel per layer, grid = 10 board units.
* every panel title names instance, solver and `n_seg` so the artefact can be
  traced back to `results/<key>.json` and the run record.
