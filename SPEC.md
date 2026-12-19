# SPEC.md — z3route

Spezifikation des Polygon-Modells (Stand 2026-12-12). Baseline: das
Centerline-Modell aus `routehvd.ipynb` / `routehvd_stp.py`.

## 1. Geometrie (Stefans Trace-Modell, geschlossen gedeutet)

* Konturpunkte `p_0 .. p_{n-1}`, geschlossen durch Wraparound (`p_n = p_0`).
* Pro Kante: Richtung `dr_k ∈ 0..7` (0=Norden, dann im Uhrzeigersinn
  45°-Schritte), vorzeichenbehaftete Länge `l_k ∈ [-l_max, -1] ∪ [1, l_max]`.
* Schrittgleichung: `p_{k+1} = p_k + |l_k| · dir(dr_k)`, multiplikationsfrei als
  Select über `{labs, -labs, 0}`.
* Knickgesetz: `dr_{k+1} = dr_k + 1` falls `l_k > 0`, sonst `dr_k - 1`.
* Schließung ist Konsequenz der Schrittgleichungen, keine Zusatzbedingung.
* Bend-Balance: `P - M = 8` (P Linksdrehungen, M Rechtsdrehungen).
  `n_seg = 8` ⇒ konvex; konkav ab `n_seg ≥ 10`; Abzweigung ≈ +6 Kanten.

## 2. Kupfer

* Ein Netz = eine äußere Kontur + `holes` Inselkonturen (gleiche Maschinerie,
  Name `i h<h>`).
* Kupfer = Even-Odd-Fläche: innen XOR Inseln.
* Pads sind Punkte `Pad(x, y, r)`; Kupfer muss das Pad-Zentrum **und** 8
  Ringpunkte bei `r+1` enthalten — damit kann keine Kante durch das Pad laufen.
* Fremdkupfer-Test nur am Pad-Zentrum (Ring gehört zum Pad; der Ring gegen
  Nachbarn zu testen erzwingt bei Pitch 2 den gemeinsamen Gitterpunkt in beide
  Netze → instant UNSAT).

## 3. Constraints (Vollständige Liste, `Problem.build`)

1. Schrittgleichungen + Knickgesetz pro Kante (Wraparound)
2. Boardgrenzen auf jedem Konturpunkt
3. Optional Kanäle (`net_boxes`): jeder Konturpunkt bleibt im Kasten seines
   Netzes; Kasten = Pad-Bounding-Box + Margin; Kästen müssen disjunkt sein
   (sonst ValueError). Sound: alle Netze-fremd-Checks entfallen.
4. Optional Gruppen (`groups`, `group_boxes`): Gruppen-Mitglieder bleiben in der
   Gruppenbox; nur dann entfallen die paaren Checks zwischen verschiedenen
   Gruppen. Überlappen die Boxen, werden die Checks behalten
   (`stats["group_unsound"] = 1`).
5. Selbstschnitt: alle nicht-adjazenten Kantenpaare einer Kontur disjunkt
   (Separating-Axis auf x, y, x+y, x−y; Touching = Kollision)
6. Konturpaare eines Netzes disjunkt (Außen vs Insel); Insel-Anker: Eckpunkt 0
   der Insel liegt in der Außenkontur (mit 5 = keine Kantenkreuzungen genügt
   das für vollständige Enthaltung)
7. Netz-fremd: alle Kantenpaare von Netzen mit gemeinsamer Layer disjunkt
   (entfällt bei Kanälen)
8. Pads strikt im eigenen Kupfer (Zentrum + Ring)
9. Pads außerhalb fremden Kupfers auf geteilten Layern (nur Zentrum)
10. Via-Abstand: zwei Vias verschiedener Netze auf gemeinsamer Layer halten
    Chebyshev-Abstand `r_a + r_b + 1`
11. Pin-Klassen: Selektorvariable `s<net>_<cls>` mit Breite
    `(n-1).bit_length()` (min 1); alle Nutzer einer Klasse wählen verschiedene
    Member

Alle Arithmetik in signed BitVecs. Bitbreite W = 8 standardmäßig; steigt
automatisch auf 16, wenn Board + Kanal-Margin > 127 reicht
(`Problem._effective_W`). Keine Multiplikation außer `|l|·dir` als Select.

## 4. Prädikate

* `seg_collision_free(a, b)`: True iff a, b disjunkt. Exakt per Separating
  Axis: Projekte beide Segmente auf x, y, x+y, x−y; disjunkt iff eine
  Projektion strikt getrennt ist. Touching trennt nicht. Gegen exakte Geometrie
  (`seg_touch`, integer orientation) auf 16,4 Mio Paaren verifiziert (0 Fehler).
* `point_in_polygon`: Even-Odd-Raycasting, +y Strahl, PNPOLY-Halbsegen-Regel,
  exakt in 2W Bit, divisionsfrei (Steigungen nur 0, ±1, ∞).
* `point_in_net`: Außenkontur XOR Inseln.

## 5. Verifier (`verify`)

Unabhängige Plain-Python-Implementierung ohne z3: closure, Schritt-/Knickgesetz,
Boardgrenzen, adjacent-doubling-back, Selbstschnitt **und** Selbstberührung
(exakte Integer-Orientierung), Insel-Enthaltung, Kreuzungen netzübergreifend
(auf geteilten Layern), Pads: Vollrasterung des Pad-Quadrats gegen Even-Odd,
Abdeckung in Prozent, Via-Distanz, Pin-Klassen-Permutation. Metriken:
Kupferfläche (Außen minus Inseln), engster Hals (`neck`), breiteste Stelle,
Pad-Abdeckung. **Ein SAT gilt nur mit grünem Recheck.**

## 6. Instanzen (`instances.py`)

| Name | Inhalt |
|---|---|
| `ported<N>` | Notebook-Board, Netz i: (1, 4·(18−i)) → (4·(10+i), 80) |
| `bus`-Familie (`probe_speed --layout bus`) | Netz i: (1, 8i) → (40, 8i), parallele Bänder |
| `staggered` | Bus, jedes zweite Netz +6 versetzt → Biegen nötig |
| `branch` | 1 Netz, 3 Pads (T-Abzweigung), n_seg 18 |
| `pour` | 1 Netz, 5 Pads in einer Fläche, n_seg 20 |
| `pour_island` | Massefläche mit Insel, Signal lebt in der Insel |
| `pour_cutout` | Massefläche mit Pad in der Mitte, Signal drumherum |
| `layers_via` | Massefläche + Signal auf L2 + Via-Netz auf beiden Layern |
| `pin_swap` | 2 Netze, eine Pin-Klasse mit 2 Membern |
| `cross_1layer` / `cross_2layer` | Kreuzung auf einer bzw. zwei Layern |

## 7. Ausdrückbarkeit / Grenzen

* Pitch < 3 pro Ring-Einheit ⇒ UNSAT aus Geometrie.
* Fan-out mit gemeinsamer Chip-Kante: ab 3 Netzen UNSAT (Modellklassen-Limit,
  drei Solver bestätigen in Sekunden).
* Kanäle: limitieren die Formfreiheit; mit Margin 3 und 8 Kanten entsteht
  effektiv ein Rechteck mit angefasten Ecken. Kanäle = Schranke/Zerlegung,
  kein Routing-Ergebnis.
* Mindestbreite/Clearance sind **gemessen** (neck 1,0 oder √2 — Rasterabstände),
  nicht als Constraint modelliert.
