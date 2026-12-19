"""Generate the illustrated SA9 explanation (Markdown + figures + HTML)."""
import base64
import io
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

ROOT = Path(__file__).resolve().parent.parent
FIG_DIR = ROOT / "sa9_figures"
FIG_DIR.mkdir(exist_ok=True)


def save_fig(fig, path):
    fig.savefig(path, format="svg", bbox_inches="tight", facecolor="white")
    plt.close(fig)


def fig_to_uri(path):
    data = base64.b64encode(Path(path).read_bytes()).decode("ascii")
    return "data:image/svg+xml;base64," + data


# Figure 1: two segments, collision vs separated
fig, axes = plt.subplots(1, 2, figsize=(9.2, 4.0))
ax = axes[0]
ax.plot([0, 4], [0, 0], color="#d62728", lw=4, solid_capstyle="round")
ax.plot([2, 2], [-2, 2], color="#1f77b4", lw=4, solid_capstyle="round")
ax.scatter([2], [0], color="black", s=45, zorder=5)
ax.text(2.15, 0.15, "A∩B: alle 4 Achsen überlappen", fontsize=8)
ax.text(0.1, 0.25, "A", color="#d62728", fontsize=11, fontweight="bold")
ax.text(2.15, 1.65, "B", color="#1f77b4", fontsize=11, fontweight="bold")
ax.set_xlim(-0.8, 5.0); ax.set_ylim(-2.8, 2.8)
ax.set_xticks(range(0, 5)); ax.set_yticks(range(-2, 3))
ax.grid(True, alpha=0.35)
ax.set_aspect("equal")
ax.set_title("Kollision: Berührung zählt als Kollision")
ax = axes[1]
ax.plot([0, 4], [0, 0], color="#d62728", lw=4, solid_capstyle="round")
ax.plot([0, 4], [2, 2], color="#2ca02c", lw=4, solid_capstyle="round")
ax.text(0.1, 0.25, "A: y ∈ [0,0]", color="#d62728", fontsize=9)
ax.text(0.1, 2.25, "C: y ∈ [2,2]", color="#2ca02c", fontsize=9)
ax.annotate("", xy=(4.6, 2), xytext=(4.6, 0),
            arrowprops=dict(arrowstyle="<->", color="0.3"))
ax.text(4.75, 1.0, "y getrennt\n0 < 2", fontsize=8, va="center")
ax.set_xlim(-0.8, 5.6); ax.set_ylim(-1.2, 3.2)
ax.set_xticks(range(0, 5)); ax.set_yticks(range(-1, 4))
ax.grid(True, alpha=0.35)
ax.set_aspect("equal")
ax.set_title("Kollisionsfrei: eine Achse trennt")
fig.tight_layout()
FIG1 = FIG_DIR / "fig1_segments.svg"
save_fig(fig, FIG1)

# Figure 2: interval/projection bars
fig, axes = plt.subplots(1, 2, figsize=(10.0, 4.6))
for ax, title, B_y, B_col, note in [
    (axes[0], "A ∩ B: alle 4 Achsen überlappen", (-2, 2), "#1f77b4", "→ Kollision"),
    (axes[1], "A vs C: y-Achse ist getrennt", (2, 2), "#2ca02c", "→ kollisionsfrei"),
]:
    A = {"x": (0, 4), "y": (0, 0), "x+y": (0, 4), "x−y": (0, 4)}
    if B_y == (-2, 2):
        B = {"x": (2, 2), "y": (-2, 2), "x+y": (0, 4), "x−y": (0, 4)}
    else:
        B = {"x": (0, 4), "y": (2, 2), "x+y": (2, 6), "x−y": (-2, 2)}
    rows = ["x", "y", "x+y", "x−y"]
    for idx, r in enumerate(rows):
        y = len(rows) - idx
        a0, a1 = A[r]; b0, b1 = B[r]
        ax.barh(y + 0.16, a1 - a0, left=a0, height=0.28, color="#d62728", alpha=0.8)
        ax.barh(y - 0.16, b1 - b0, left=b0, height=0.28, color=B_col, alpha=0.8)
        ax.text(-2.4, y, r, fontsize=10, ha="right", va="center", fontweight="bold")
        overlap = max(a0, b0) <= min(a1, b1)
        ax.text(6.25, y, "überlappt" if overlap else "DISJUNKT", fontsize=8,
                va="center", color="0.2" if overlap else "#2ca02c",
                fontweight="normal" if overlap else "bold")
    ax.set_xlim(-3.0, 8.2); ax.set_ylim(0.2, 5.1)
    ax.set_yticks([]); ax.set_xticks(range(-2, 8))
    ax.grid(True, axis="x", alpha=0.3)
    ax.set_xlabel("Projektionswert (Gitter)")
    ax.set_title(title + "\n" + note, fontsize=10)
fig.tight_layout()
FIG2 = FIG_DIR / "fig2_intervals.svg"
save_fig(fig, FIG2)

# Figure 3: workflow comparison boxes
fig, ax = plt.subplots(figsize=(10.5, 4.4))
ax.set_xlim(0, 10.5); ax.set_ylim(0, 4.4); ax.axis("off")


def box(x, y, w, h, text, fc="#f4f7fb", ec="#355070", fs=8.5):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.08",
                                facecolor=fc, edgecolor=ec, lw=1.2))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs)


def arrow(x1, y1, x2, y2):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>",
                                 mutation_scale=12, color="0.35", lw=1.4))


ax.text(0.15, 4.05, "Original: pro Segmentpaar", fontsize=11,
        fontweight="bold", color="#8b1a1a")
box(0.15, 3.05, 2.0, 0.65, "Translation\nxd = xb−xa, yd = yb−ya", "#fdecec")
box(2.35, 3.05, 2.1, 0.65, "Rotation über dra\n180° / 90° / 45°-Scherung", "#fdecec")
box(4.65, 3.05, 2.0, 0.65, "drd = drb − dra\n8 relative Fälle", "#fdecec")
box(6.85, 3.05, 2.1, 0.65, "8-fache If-Kaskade\nmit Intervallvergleichen", "#fdecec")
for x in (2.15, 4.45, 6.65):
    arrow(x, 3.37, x + 0.18, 3.37)

ax.text(0.15, 2.25, "SA9: geteilte Projektionen + 4 Achsen", fontsize=11,
        fontweight="bold", color="#1b5e20")
box(0.15, 1.25, 2.4, 0.7, "pro Segment EINMAL:\n4 Projektionen x, y, x+y, x−y", "#edf8ed")
box(3.05, 1.25, 2.25, 0.7, "pro Segment EINMAL:\nIntervalle (min,max) je Achse", "#edf8ed")
box(5.8, 1.25, 1.8, 0.7, "pro Paar:\n4 Achsen prüfen", "#edf8ed")
box(8.05, 1.25, 2.2, 0.7, "frei, wenn EINE Achse\nstrikt getrennt ist", "#edf8ed")
for x in (2.55, 5.3, 7.6):
    arrow(x, 1.6, x + 0.42, 1.6)
ax.text(0.15, 0.35,
        "9 Bit signed für Projektionen:  x+y bis 254,  x−y bis ±127  →  8 Bit würde überlaufen.",
        fontsize=8.5, color="0.25")
FIG3 = FIG_DIR / "fig3_workflow.svg"
save_fig(fig, FIG3)

MD = f"""# SA9 — Kollisionsprüfung in 4 Achsen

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
"""

(ROOT / "SA9_ERKLAERUNG.md").write_text(MD, encoding="utf-8")

# Keep a self-contained HTML version as well.
HTML = """<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<title>SA9 verständlich erklärt</title>
<style>
body { font-family: -apple-system, Segoe UI, Roboto, sans-serif; line-height: 1.55;
       max-width: 1000px; margin: 0 auto; padding: 30px 24px 60px; color: #1f2933; background: #fff; }
h1 { font-size: 30px; margin-bottom: 4px; }
h2 { margin-top: 36px; border-bottom: 2px solid #e3e8ee; padding-bottom: 6px; }
h3 { margin-top: 24px; }
.sub { color: #5b6775; font-size: 16px; margin-top: 0; }
.card { background: #f7f9fc; border: 1px solid #dce3ec; border-radius: 10px; padding: 14px 18px; margin: 14px 0; }
.note { background: #fff8e6; border-left: 4px solid #e0a800; padding: 10px 14px; margin: 14px 0; }
.good { background: #eef8ee; border-left: 4px solid #2e7d32; padding: 10px 14px; margin: 14px 0; }
code, pre { font-family: SFMono-Regular, Consolas, monospace; font-size: 13.5px; }
pre { background: #0f172a; color: #e2e8f0; padding: 14px 16px; border-radius: 8px; overflow-x: auto; }
img { max-width: 100%; height: auto; display: block; margin: 10px auto; }
table { border-collapse: collapse; margin: 12px 0; width: 100%; }
th, td { border: 1px solid #d5dde7; padding: 6px 9px; text-align: left; font-size: 14px; }
th { background: #eef2f7; }
.small { font-size: 13px; color: #5b6775; }
</style>
</head>
<body>
<h1>SA9 — Kollisionsprüfung in 4 Achsen</h1>
<p class="sub">Bebilderte, leichte Erklärung für das Centerline-Modell in z3route</p>

<div class="good"><b>Die Idee in einem Satz:</b> Statt zwei Segmente mit aufwendiger
Rotation und 8 Fallunterscheidungen zu prüfen, projiziert SA9 jedes Segment auf vier
Achsen (<code>x</code>, <code>y</code>, <code>x+y</code>, <code>x−y</code>). Sind die
Intervalle auf <b>einer</b> Achse strikt getrennt, können sich die Segmente nicht
berühren. Sonst berühren/kreuzen sie sich.</div>

<h2>1. Zwei Segmente, ein einfaches Bild</h2>
<img src="__FIG1__" alt="Kollision vs getrennt">
<p>Die roten und blauen Segmente liegen auf dem 45°-Gitter des Routers. Ein Segment
ist durch Startpunkt und Richtung (0°…315° in 45°-Schritten) festgelegt. Berührung,
also auch ein gemeinsamer Endpunkt, zählt als Kollision – deshalb reicht für „frei“
ein Mindestabstand von mindestens 1 Gittereinheit auf einer Achse.</p>

<h2>2. Die vier Projektionen</h2>
<p>Für jeden Punkt <code>(x, y)</code> bildet SA9 vier Werte:</p>
<pre>p0 = x
p1 = y
p2 = x + y
p3 = x − y</pre>
<p>Für ein Segment werden daraus <b>einmalig</b> vier Intervalle gebildet:</p>
<pre>x:   [min(xa, xb), max(xa, xb)]
y:   [min(ya, yb), max(ya, yb)]
x+y: [min(xa+ya, xb+yb), max(xa+ya, xb+yb)]
x−y: [min(xa−ya, xb−yb), max(xa−ya, xb−yb)]</pre>
<img src="__FIG2__" alt="Intervall-Projektionen">

<div class="card"><b>So liest man die Grafik:</b>
Links überlappen sich die Intervalle von A (rot) und B (blau) auf allen vier Achsen
→ die Segmente berühren sich. Rechts ist auf der <code>y</code>-Achse
<code>[0,0]</code> gegen <code>[2,2]</code> getrennt → die Segmente sind frei; die
anderen drei Achsen dürfen überlappen.</div>

<h3>Warum genau diese vier Achsen?</h3>
<p>Alle Segmentkanten in diesem Modell sind waagerecht, senkrecht oder 45°-diagonal.
Die Normalen dieser Richtungen sind <code>x</code>, <code>y</code>,
<code>x+y</code> und <code>x−y</code>. Der <b>Separating-Axis-Satz</b> für konvexe
Mengen sagt: Zwei konvexe Objekte sind genau dann disjunkt, wenn es eine Achse gibt,
auf der ihre Projektionen disjunkt sind. Für Segmente aus diesen 8 Richtungen
genügen daher die vier Achsen.</p>

<h2>3. Original vs. SA9: der Rechenweg</h2>
<img src="__FIG3__" alt="Workflow-Vergleich">
<p>Im Original wird jedes Segmentpaar zuerst in den Rahmen von Segment A
transformiert: Translation, Rotation über die Bits von <code>dra</code> (inklusive
45°-Scherung) und relative Richtung <code>drd = drb − dra</code>. Danach folgt eine
8-fache <code>If</code>-Kaskade für die relativen Richtungen. SA9 verschiebt den
Aufwand: Die vier Intervalle werden pro Segment <b>einmal</b> berechnet und von allen
Partnern wiederverwendet; pro Paar bleiben nur acht 9-Bit-Vergleiche.</p>

<h2>4. Die Formel in Worten (und als Pseudocode)</h2>
<pre># pro Segment (einmal, geteilt für alle Paare)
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
assert frei   # im SAT-Modell</pre>

<div class="note"><b>Wichtig: 9 Bit statt 8 Bit.</b> Auf einem Board bis 127 sind
<code>x+y</code> bis 254 und <code>x−y</code> zwischen −127 und +127. In 8 Bit signed
läuft <code>x+y</code> über (z. B. 100+100 → negative Zahl) und die Intervallordnung
würde falsch. Deshalb werden x und y vor der Projektion auf 9 Bit
<i>sign-extended</i>; das deckt den gesamten Wertebereich ab.</div>

<h2>5. Warum ist SA9 exakt?</h2>
<ul>
<li><b>Berührung = Kollision:</b> Die Trennung wird mit striktem <code>&lt;</code>
geprüft. Berühren sich Intervalle an einem Punkt, sind sie nicht „strikt getrennt“,
also gibt es keine Freigabe.</li>
<li><b>Nullsegmente:</b> Ein Segment mit Länge 0 hat ein Punktintervall
<code>[p,p]</code>; die Prüfung bleibt korrekt.</li>
<li><b>Tests:</b> 200.000 zufällige gitterlegale Segmentpaare gegen exakte
Ganzzahl-Geometrie: 0 Abweichungen. Jedes SAT-Modell wird zusätzlich mit dem
unabhängigen <code>verify_points</code>-Checker (exakte Ganzzahlschnitte) geprüft;
<code>test_centerline.py</code> enthält einen Regressionstest.</li>
<li><b>Gleiche Lösungsmenge:</b> SA9 ist nur eine kompaktere Formel für dieselbe
Kollisionsbedingung – keine Kanäle, keine Envelope, keine Reihenfolge-Annahme.</li>
</ul>

<h2>6. Was bringt es?</h2>
<table>
<tr><th>Instanz</th><th>Original-Prädikat</th><th>SA9</th><th>Faktor (Solve)</th></tr>
<tr><td>bus6_n8 (735 Paare)</td><td>220,70 s</td><td>28,17 s</td><td><b>7,8×</b></td></tr>
<tr><td>diagbus6_n8</td><td>30,97 s</td><td>11,12 s</td><td>2,8×</td></tr>
<tr><td>fanout6_n8</td><td>90,03 s</td><td>51,56 s</td><td>1,75×</td></tr>
</table>
<p>In Kombination mit Bitwuzla (Word-Level-SMT) und dem eigenen SMT2-Writer sinkt
bus6_n8 auf <b>0,73 s Solve</b> (bzw. ~1,0–3,4 s End-to-End je nach Lauf); die
Kernidee bleibt dieselbe vierachsige Intervallprüfung.</p>

<p class="small">Dateien: <code>experiments/centerline_lib.py</code> (SA9),
<code>test_centerline.py</code> (Regression), <code>LABORBUCH.md</code> V10/V15,
<code>HIGHLIGHTS.md</code> H2/H7/H8.</p>
</body>
</html>
"""
HTML = (HTML.replace("__FIG1__", fig_to_uri(FIG1))
            .replace("__FIG2__", fig_to_uri(FIG2))
            .replace("__FIG3__", fig_to_uri(FIG3)))
(ROOT / "SA9_ERKLAERUNG.html").write_text(HTML, encoding="utf-8")
print("wrote", ROOT / "SA9_ERKLAERUNG.md", "and figures + HTML")
