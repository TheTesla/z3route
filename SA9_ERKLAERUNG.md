# SA9 — Kollisionsprüfung in 4 Achsen

*Bebilderte, geometrische und intuitive Erklärung für das Centerline-Modell in z3route*

> **Die Idee in einem Satz:** Statt zwei Segmente mit aufwendiger Rotation und
> 8 Fallunterscheidungen zu prüfen, wirft SA9 die beiden Segmente wie Schatten
> auf vier feste Achsen (`x`, `y`, `x+y`, `x−y`). Fallen die Schatten auf
> **einer** Achse auseinander, gibt es eine Trennlinie und die Segmente können
> sich nicht berühren. Überlappen die Schatten auf allen vier Achsen, ist die
> Kollision unvermeidlich.

## 1. Zwei Segmente, ein einfaches Bild

![Kollision vs. getrennt](sa9_figures/fig1_segments.svg)

Die roten und blauen Segmente liegen auf dem 45°-Gitter des Routers. Ein
Segment ist durch Startpunkt und Richtung (0°…315° in 45°-Schritten) festgelegt.
Berührung, also auch ein gemeinsamer Endpunkt, zählt als Kollision – deshalb
reicht für „frei“ ein Mindestabstand von mindestens 1 Gittereinheit auf einer
Achse.

## 2. Die vier Projektionen

Für jeden Punkt `(x, y)` bildet SA9 vier Werte:

```text
p0 = x
p1 = y
p2 = x + y
p3 = x − y
```

Für ein Segment werden daraus **einmalig** vier Intervalle gebildet:

```text
x:   [min(xa, xb), max(xa, xb)]
y:   [min(ya, yb), max(ya, yb)]
x+y: [min(xa+ya, xb+yb), max(xa+ya, xb+yb)]
x−y: [min(xa−ya, xb−yb), max(xa−ya, xb−yb)]
```

![Intervall-Projektionen](sa9_figures/fig2_intervals.svg)

**So liest man die Grafik:** Links überlappen sich die Intervalle von A (rot)
und B (blau) auf allen vier Achsen → die Segmente berühren sich. Rechts ist auf
der `y`-Achse `[0,0]` gegen `[2,2]` getrennt → die Segmente sind frei; die
anderen drei Achsen dürfen überlappen.

### Warum genau diese vier Achsen?

Alle Segmentkanten in diesem Modell sind waagerecht, senkrecht oder 45°-diagonal.
Die Normalen dieser Richtungen sind `x`, `y`, `x+y` und `x−y`. Der
**Separating-Axis-Satz** für konvexe Mengen sagt: Zwei konvexe Objekte sind genau
dann disjunkt, wenn es eine Achse gibt, auf der ihre Projektionen disjunkt sind.
Für Segmente aus diesen 8 Richtungen genügen daher die vier Achsen.

## 3. Dein ursprünglicher Ansatz (Referenzmodell)

So funktioniert die Kollisionsprüfung in `routehvd.ipynb` bzw.
`centerline_lib.check_collision_original`:

- Ein Trace ist eine Punktfolge. Segment `i` hat einen Startpunkt, eine Richtung
  `dr` (3 Bit, 0…7 = N, NO, O, SO, S, SW, W, NW) und eine Länge `l` (8 Bit
  signed). Der Betrag ist die Länge, das **Vorzeichen von `l`** kodiert den
  45°-Knick (`bend_45`). Geschickt: keine Winkelvariable, keine Multiplikation.
- Für ein Segmentpaar A, B wird zuerst **B in den lokalen Rahmen von A**
  transformiert:
  1. **Translation:** `xd = xb − xa`, `yd = yb − ya` → A beginnt im Ursprung;
     die absolute Position fällt heraus.
  2. **Rotation über die Bits von `dra`:** Bit 2 macht ggf. 180°
     (`(x,y) → (−x,−y)`), Bit 1 macht ggf. 90° (Achsen tauschen/Vorzeichen),
     Bit 0 macht bei diagonaler Richtung die **45°-Scherung**
     `(x,y) → (x−y, x+y)`. Danach zeigt A immer in dieselbe kanonische Richtung.
     Diagonale Längen werden dabei mit Faktor 2 skaliert (`lat = 2*la`), weil
     die Scherung mit √2 skaliert.
  3. **Relative Richtung:** `drd = drb − dra` (3-Bit-Arithmetik, mod 8). Damit
     werden aus 8×8 = 64 Richtungskombinationen nur **8 relative Fälle**.
- Für jeden Fall `drd = 0…7` prüft eine `If`-Kaskade mit Intervallvergleichen
  auf `xt, yt, lat, lbt`, ob sich die beiden Segmente schneiden
  (`collision`); die Constraint ist `Not(collision)`. Berührung zählt als
  Kollision.

**Warum war das gut?** Alles bleibt kleine `BitVec`-Arithmetik ohne `Int`,
Multiplikation oder Division; 64 → 8 relative Fälle; der Rahmen wird
statt neuer Geometrievariablen gedreht. **Der Preis:** pro Paar eine
rekursive Rotation/Scherung plus 8-Wege-`If`-Kaskade, und die Geometrie steckt
in acht handgeschriebenen Fällen. Genau dort entstanden subtile Fehler — die
`lbt`-Verdopplung darf nur gelten, wenn `dra` **und** `drb` diagonal sind, und
`xt = xd − yd` kann in 8 Bit überlaufen. Beides ist im Projekt dokumentiert und
behoben.

## 4. Wie man daraus SA9 ableitet

![Achsen und Rotation](sa9_figures/fig4_axes_and_rotation.svg)

### Schritt 1: Was macht die Rotation wirklich?

Die Rotation in deinem Original ist nur ein **Wechsel des Koordinatensystems**;
sie ändert nicht, ob sich zwei Segmente schneiden. Die 45°-Scherung
`(x−y, x+y)` ist bereits eine Projektion auf die Diagonalbasis
(`(1,−1)` und `(1,1)`, Länge √2); dein Faktor `2*la` kompensiert genau diese
Skalierung. 90°- und 180°-Rotationen vertauschen bzw. negieren nur `x` und `y`.
Alle Transformationen zusammen betreffen also nur die vier
**Geradenrichtungen** des 45°-Gitters (0°, 45°, 90°, 135°; Gegenrichtung ist
dieselbe Gerade).

### Schritt 2: Satz über trennende Achsen (Separating-Axis-Theorem)

Zwei konvexe Objekte — hier zwei Segmente — sind genau dann disjunkt, wenn es
eine Achse gibt, auf der ihre Projektionen disjunkt sind. Man muss dafür nur
die Normalen der Kanten beider Objekte testen. Auf dem 45°-Gitter gibt es nur
vier Geradenrichtungen; ihre Normalen sind (bis auf Vorzeichen/Vertauschung):

```text
x,  y,  x+y,  x−y
```

Also: statt B für jedes Paar in den Rahmen von A zu drehen und 8 Fälle zu
prüfen, berechnet man für jedes Segment die vier Projektionsintervalle
**einmal** und prüft für jedes Paar, ob **eine** dieser vier Achsen die
Intervalle strikt trennt.

### Schritt 3: Konkretisierung

- Für Achse `k` sei `I_k(S) = [min_k(S), max_k(S)]` das Projektionsintervall
  eines Segments (siehe Abschnitt 2).
- Das Segmentpaar ist **frei**, wenn für mindestens eine Achse `k` gilt:
  `max_k(A) < min_k(B)` **oder** `max_k(B) < min_k(A)`.
- **Berührung** (Gleichheit) ist keine strikte Trennung → Kollision.
- Die vier Achsen decken alle 8 relativen Richtungen ab; die
  `If`-Kaskade wird zu einem `OR` über 4 Achsen (8 Vergleiche).
- Das `lat`/`lbt`-Doubling entfällt: Die Projektion der Endpunkte auf `x+y`
  bzw. `x−y` enthält den Faktor 2 automatisch; der `lbt`-Paritätsfehler kann
  gar nicht mehr entstehen.

### Schritt 4: Warum das dieselbe Lösungsmenge ist

Die Separating-Axis-Prüfung ist **geometrisch exakt** (keine Übernäherung);
SA9 ändert nur die Darstellung der Kollisionsbedingung. Segmentgleichung,
`bend_45`, Endpunkte, Boardbox und Paarreduktion bleiben unverändert. Einzige
bewusste Abweichung: Den bekannten Startpunkt-Pinch bei entgegengesetzten
Nullsegmenten (`AGENTS.md` §5.3) wertet das Original fälschlich als
kollisionsfrei; SA9 zählt Berührung korrekt als Kollision. Jedes Modell wird
zusätzlich mit exakter Ganzzahl-Geometrie verifiziert.

## 5. Geometrische Intuition — und ihr Ursprung in der Originalliteratur

### Das Bild: Trennlinie, Achse, Schatten

Der Separating-Axis-Test ist kein Trick des Projekts, sondern ein klassischer
Satz der Kollisionserkennung. **Christer Ericson** formuliert ihn in
*Real-Time Collision Detection* (2005), §5.2.1, so:

> „Given two convex sets A and B, either the two sets are intersecting or there
> exists a separating hyperplane P such that A is on one side of P and B is on
> the other. … A separating axis is a line L perpendicular to P. … the
> orthogonal projections of A and B onto L result in two nonoverlapping
> intervals (Figure 5.13).“

Auf Deutsch und bildlich: Zwei **konvexe** Objekte können nicht „umeinander
herumkrümmen“. Berühren sie sich nicht, passt eine gerade Trennlinie `P` in die
Lücke. Projiziert man beide Objekte senkrecht zu `P` auf eine Achse `L` (wie
Schatten auf eine Wand), liegen ihre Schattenintervalle auf `L` getrennt.

![Trennlinie, Achse und Projektionen](sa9_figures/fig6_separating_axis.svg)

Genau das ist die geometrische Bedeutung von SA9: **Eine Achse mit einer Lücke
zwischen den Schattenintervallen ist eine Trennachse; das Paar ist frei. Gibt
es keine solche Lücke, schneiden sich die Segmente.**

### Woher die vier Achsen kommen

**Gottschalk, Lin und Manocha** führen in *OBBTree: A Hierarchical Structure
for Rapid Interference Detection* (SIGGRAPH 1996) aus:

> „One trivial test for disjointness is to project the boxes onto some axis
> (not necessarily a coordinate axis) in space. This is an ‘axial projection.’
> Under this projection, each box forms an interval on the axis. If the
> intervals don’t overlap, then the axis is called a ‘separating axis’ for the
> boxes, and the boxes must then be disjoint.“

und begründen, warum man nur endlich viele Achsen testen muss: Zwei disjunkte
konvexe Polytope lassen sich immer durch eine Ebene trennen, die parallel zu
einer Fläche des einen oder parallel zu je einer Kante beider Polytope ist. Im
3D-Fall der OBBs führt das auf 15 Kandidatenachsen (3 Flächennormalen pro Box
plus 9 Kreuzprodukte von Kantenpaaren).

Für unser **2D-45°-Gitter** schrumpft das drastisch:

1. In 2D sind die Kandidatenachsen die Normalen der Kanten beider konvexer
   Polygone.
2. Auf dem 45°-Gitter existieren nur vier Geradenrichtungen: 0°, 45°, 90°,
   135° (die Gegenrichtung ist dieselbe Gerade).
3. Ihre Normalen sind — bis auf Vorzeichen und Vertauschung — genau
   `x`, `y`, `x+y`, `x−y`.
4. Also genügen **vier feste Achsen** für alle Segmentpaare. Man muss nie
   „die richtige“ Achse suchen oder das Koordinatensystem pro Paar drehen.

Die Rotationsschritte deines Originals (`dra`-Bits) sind damit nur ein
**Umbenennen und Vertauschen dieser vier Achsen**. Statt B für jedes Paar in
den Rahmen von A zu drehen, projiziert SA9 beide Segmente direkt auf alle vier
globalen Achsen — das ist die ganze Ableitung.

### Ein wichtiger Unterschied zur Originalarbeit

Ericson diskutiert in §5.2.1.1 die **Robustheit** des Tests bei
Fließkommazahlen: Im 3D-Fall entstehen manche Achsen als Kreuzprodukt zweier
Kanten; sind die Kanten parallel, wird das Kreuzprodukt der Nullvektor und die
Projektionen kollabieren. Im z3route-Modell gibt es dieses Problem nicht:
Die vier Achsen sind feste, ganzzahlige Vektoren `(1,0)`, `(0,1)`, `(1,1)`,
`(1,−1)`, und alle Projektionen werden exakt in `BitVec`-Arithmetik gerechnet.
Der einzige numerische Fallstrick ist der **9-Bit-Überlauf** (siehe unten),
nicht ein Nullvektor.

## 6. Drei konkrete Beispiele (zum Nachrechnen)

![Drei geometrische Fälle mit Projektionen](sa9_figures/fig5_sa9_geometry.svg)

Jede Zeile zeigt links die Geometrie und rechts die vier Schattenintervalle
(rot = A, B in der jeweiligen Farbe).

| Fall | A | B | trennende Achse | Ergebnis |
|---|---|---|---|---|
| Kollision | `(1,1)–(4,1)` | `(2,0)–(2,3)` | keine | Schnitt bei `(2,1)`; alle 4 Achsen überlappen |
| frei (y) | `(1,0)–(4,0)` | `(1,2)–(4,2)` | `y`: `[0,0]` vs. `[2,2]` | Lücke 2; Trennlinie `y = 1` |
| frei (diagonal) | `(0,0)–(2,2)` | `(0,2)–(2,4)` | `x−y`: `[0,0]` vs. `[−2,−2]` | Lücke 2; Trennlinie `x−y = −1` |

Beim dritten Fall ist besonders schön zu sehen, warum man die Diagonalachsen
braucht: Auf `y` berühren sich die Intervalle `[0,2]` und `[2,4]` nur
(keine strikte Trennung), auf `x+y` überlappen sie — erst `x−y` liefert die
Lücke. Genau diese Lücke entspricht der schrägen Trennlinie zwischen den
beiden parallelen NE-Segmenten.

## 7. Original vs. SA9: der Rechenweg

![Workflow-Vergleich](sa9_figures/fig3_workflow.svg)

Im Original wird jedes Segmentpaar zuerst in den Rahmen von Segment A
transformiert: Translation, Rotation über die Bits von `dra` (inklusive
45°-Scherung) und relative Richtung `drd = drb − dra`. Danach folgt eine
8-fache `If`-Kaskade für die relativen Richtungen. SA9 verschiebt den Aufwand:
Die vier Intervalle werden pro Segment **einmal** berechnet und von allen
Partnern wiederverwendet; pro Paar bleiben nur acht 9-Bit-Vergleiche.

## 8. Die Formel in Worten (und als Pseudocode)

```python
# pro Segment (einmal, geteilt für alle Paare)
X9 = SignExt(1, x);  Y9 = SignExt(1, y)
lo_x = min(x0, x1);  hi_x = max(x0, x1)
lo_y = min(y0, y1);  hi_y = max(y0, y1)
lo_s = min(x0+y0, x1+y1);  hi_s = max(x0+y0, x1+y1)
lo_d = min(x0−y0, x1−y1);  hi_d = max(x0−y0, x1−y1)

# pro Segmentpaar (A, B)
frei = (hi_xA < lo_xB) or (hi_xB < lo_xA) or
       (hi_yA < lo_yB) or (hi_yB < lo_yA) or
       (hi_sA < lo_sB) or (hi_sB < lo_sA) or
       (hi_dA < lo_dB) or (hi_dB < lo_dA)
assert frei   # im SAT-Modell
```

> **Wichtig: 9 Bit statt 8 Bit.** Auf einem Board bis 127 sind `x+y` bis 254
> und `x−y` zwischen −127 und +127. In 8 Bit signed läuft `x+y` über
> (z. B. 100+100 → negative Zahl) und die Intervallordnung würde falsch.
> Deshalb werden x und y vor der Projektion auf 9 Bit *sign-extended*; das deckt
> den gesamten Wertebereich ab.

## 9. Warum ist SA9 exakt?

- **Berührung = Kollision:** Die Trennung wird mit striktem `<` geprüft.
  Berühren sich Intervalle an einem Punkt, sind sie nicht „strikt getrennt“,
  also gibt es keine Freigabe.
- **Nullsegmente:** Ein Segment mit Länge 0 hat ein Punktintervall `[p,p]`;
  die Prüfung bleibt korrekt.
- **Tests:** 200.000 zufällige gitterlegale Segmentpaare gegen exakte
  Ganzzahl-Geometrie: 0 Abweichungen. Jedes SAT-Modell wird zusätzlich mit dem
  unabhängigen `verify_points`-Checker (exakte Ganzzahlschnitte) geprüft;
  `test_centerline.py` enthält einen Regressionstest.
- **Gleiche Lösungsmenge:** SA9 ist nur eine kompaktere Formel für dieselbe
  Kollisionsbedingung – keine Kanäle, keine Envelope, keine Reihenfolge-Annahme.
- **Grenzen des Satzes:** SAT gilt für **konvexe** Objekte; Segmente sind
  konvex. Für beliebige (nicht-45°-)Segmente bräuchte man zusätzliche
  Normalenrichtungen; für konkave Kupferpolygone müsste man zerlegen.

## 10. Was bringt es?

| Instanz | Original-Prädikat | SA9 | Faktor (Solve) |
|---|---:|---:|---:|
| bus6_n8 (735 Paare) | 220,70 s | 28,17 s | **7,8×** |
| diagbus6_n8 | 30,97 s | 11,12 s | 2,8× |
| fanout6_n8 | 90,03 s | 51,56 s | 1,75× |

In Kombination mit Bitwuzla (Word-Level-SMT) und dem eigenen SMT2-Writer sinkt
bus6_n8 auf **0,73 s Solve** (bzw. ~1,0–3,4 s End-to-End je nach Lauf); die
Kernidee bleibt dieselbe vierachsige Intervallprüfung.

## 11. Quellen (Originalliteratur)

- **Christer Ericson**, *Real-Time Collision Detection*, Morgan Kaufmann 2005,
  §5.2.1 „Separating-axis Test“ (S. 156–159), insbesondere Bild 5.13
  (Trennlinie `P`, Achse `L`, nicht überlappende Projektionen) und §5.2.1.1
  „Robustness of the Separating-axis Test“.
  Buch-Website: <https://realtimecollisiondetection.net/books/rtcd/>
- **S. Gottschalk, M. C. Lin, D. Manocha**, „OBBTree: A Hierarchical Structure
  for Rapid Interference Detection“, SIGGRAPH 1996, S. 171–180,
  DOI <https://doi.org/10.1145/237170.237244> — definiert „axial projection“
  und die Kandidatenachsen (15 Achsen für 3D-OBBs; zitiert den Beweis in
  Gottschalk, *Separating axis theorem*, TR96-024, UNC Chapel Hill 1996).
- **Hyperplane Separation Theorem** (Minkowski/Rockafellar, konvexe Analysis):
  allgemeiner mathematischer Hintergrund; zwei disjunkte konvexe Mengen werden
  durch eine Hyperebene getrennt.
- Projektinterne Einordnung und weitere Routing-Literatur: `REFERENCES.md`.

---

*Dateien: `experiments/centerline_lib.py` (SA9), `test_centerline.py`
(Regression), `LABORBUCH.md` V10/V15, `HIGHLIGHTS.md` H2/H7/H8.*
