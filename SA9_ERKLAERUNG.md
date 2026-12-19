# SA9 — Kollisionsprüfung in 4 Achsen

*Bebilderte, leichte Erklärung für das Centerline-Modell in z3route*

> **Die Idee in einem Satz:** Statt zwei Segmente mit aufwendiger Rotation und
> 8 Fallunterscheidungen zu prüfen, projiziert SA9 jedes Segment auf vier Achsen
> (`x`, `y`, `x+y`, `x−y`). Sind die Intervalle auf **einer** Achse strikt
> getrennt, können sich die Segmente nicht berühren. Sonst berühren/kreuzen sie
> sich.

## 1. Zwei Segmente, ein einfaches Bild

![Kollision vs. getrennt](sa9_figures/fig1_segments.svg)

Die roten und blauen Segmente liegen auf dem 45°-Gitter des Routers. Ein Segment
ist durch Startpunkt und Richtung (0°…315° in 45°-Schritten) festgelegt.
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

## 3. Original vs. SA9: der Rechenweg

![Workflow-Vergleich](sa9_figures/fig3_workflow.svg)

Im Original wird jedes Segmentpaar zuerst in den Rahmen von Segment A
transformiert: Translation, Rotation über die Bits von `dra` (inklusive
45°-Scherung) und relative Richtung `drd = drb − dra`. Danach folgt eine
8-fache `If`-Kaskade für die relativen Richtungen. SA9 verschiebt den Aufwand:
Die vier Intervalle werden pro Segment **einmal** berechnet und von allen
Partnern wiederverwendet; pro Paar bleiben nur acht 9-Bit-Vergleiche.

## 4. Die Formel in Worten (und als Pseudocode)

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

## 5. Warum ist SA9 exakt?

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

## 6. Was bringt es?

| Instanz | Original-Prädikat | SA9 | Faktor (Solve) |
|---|---:|---:|---:|
| bus6_n8 (735 Paare) | 220,70 s | 28,17 s | **7,8×** |
| diagbus6_n8 | 30,97 s | 11,12 s | 2,8× |
| fanout6_n8 | 90,03 s | 51,56 s | 1,75× |

In Kombination mit Bitwuzla (Word-Level-SMT) und dem eigenen SMT2-Writer sinkt
bus6_n8 auf **0,73 s Solve** (bzw. ~1,0–3,4 s End-to-End je nach Lauf); die
Kernidee bleibt dieselbe vierachsige Intervallprüfung.

---

*Dateien: `experiments/centerline_lib.py` (SA9), `test_centerline.py`
(Regression), `LABORBUCH.md` V10/V15, `HIGHLIGHTS.md` H2/H7/H8.*
