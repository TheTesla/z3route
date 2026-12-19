"""Generate the illustrated SA9 explanation (Markdown + SVG figures)."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Polygon as MplPolygon

ROOT = Path(__file__).resolve().parent.parent
FIG_DIR = ROOT / "sa9_figures"
FIG_DIR.mkdir(exist_ok=True)

AXES = [("x", 1, 0), ("y", 0, 1), ("x+y", 1, 1), ("x−y", 1, -1)]


def intervals(seg):
    """Return {axis_name: (lo, hi)} for a segment ((x0,y0),(x1,y1))."""
    (x0, y0), (x1, y1) = seg
    out = {}
    for name, ax, ay in AXES:
        v0, v1 = x0 * ax + y0 * ay, x1 * ax + y1 * ay
        out[name] = (min(v0, v1), max(v0, v1))
    return out


def save_fig(fig, path):
    fig.savefig(path, format="svg", bbox_inches="tight", facecolor="white")
    plt.close(fig)


# ---------------------------------------------------------------------------
# Figure 1: two segments, collision vs separated
# ---------------------------------------------------------------------------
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
ax.grid(True, alpha=0.35); ax.set_aspect("equal")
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
ax.grid(True, alpha=0.35); ax.set_aspect("equal")
ax.set_title("Kollisionsfrei: eine Achse trennt")
fig.tight_layout()
FIG1 = FIG_DIR / "fig1_segments.svg"
save_fig(fig, FIG1)

# ---------------------------------------------------------------------------
# Figure 2: interval/projection bars
# ---------------------------------------------------------------------------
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

# ---------------------------------------------------------------------------
# Figure 3: workflow comparison boxes
# ---------------------------------------------------------------------------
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

# ---------------------------------------------------------------------------
# Figure 4: 8 directions -> 4 line directions / normal axes + diagonal example
# ---------------------------------------------------------------------------
fig, axes = plt.subplots(1, 2, figsize=(10.2, 4.8))
ax = axes[0]
dirs = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]
pair_colors = {0: "#1f77b4", 4: "#1f77b4", 2: "#d62728", 6: "#d62728",
               1: "#2ca02c", 5: "#2ca02c", 3: "#ff7f0e", 7: "#ff7f0e"}
for dr, (dx, dy) in enumerate(dirs):
    col = pair_colors[dr]
    ax.annotate("", xy=(dx * 1.9, dy * 1.9), xytext=(0, 0),
                arrowprops=dict(arrowstyle="-|>", color=col, lw=2.2))
    ax.text(dx * 2.25, dy * 2.25, f"dr={dr}", color=col, fontsize=8,
            ha="center", va="center")
ax.set_xlim(-2.9, 2.9); ax.set_ylim(-2.9, 2.9)
ax.set_aspect("equal"); ax.grid(True, alpha=0.25)
ax.set_xlabel("x"); ax.set_ylabel("y")
ax.set_title("8 Richtungen = 4 Geradenrichtungen (mod 180°)\n→ 4 Normalachsen",
             fontsize=10)
ax = axes[1]
ax.plot([0, 2], [0, 2], color="#2ca02c", lw=4, solid_capstyle="round", label="A")
ax.plot([0, 3], [-1, 2], color="#ff7f0e", lw=4, solid_capstyle="round", label="B")
ax.plot([-0.5, 2.5], [-0.5, 2.5], "--", color="0.5", lw=1)
ax.plot([-0.5, 2.5], [-1.5, 1.5], "--", color="0.5", lw=1)
ax.text(2.0, 2.35, "x−y = 0  (A)", color="#2ca02c", fontsize=9)
ax.text(1.0, -0.95, "x−y = 1  (B)", color="#ff7f0e", fontsize=9)
ax.annotate("", xy=(2.7, 2), xytext=(2.7, 1),
            arrowprops=dict(arrowstyle="<->", color="0.3"))
ax.text(2.85, 1.5, "x−y getrennt\n0 vs 1", fontsize=8, va="center")
ax.set_xlim(-0.8, 4.3); ax.set_ylim(-1.8, 3.1)
ax.set_aspect("equal"); ax.grid(True, alpha=0.25)
ax.set_xlabel("x"); ax.set_ylabel("y")
ax.set_title("Parallele NE-Segmente:\nProjektion auf x−y trennt sie", fontsize=10)
fig.tight_layout()
FIG4 = FIG_DIR / "fig4_axes_and_rotation.svg"
save_fig(fig, FIG4)

# ---------------------------------------------------------------------------
# Figure 5: three concrete geometric cases + interval bars
# ---------------------------------------------------------------------------
cases = [
    ("Kollision: keine Achse trennt", ((1, 1), (4, 1)), ((2, 0), (2, 3)), "#1f77b4"),
    ("Frei: y-Achse trennt (Trennlinie y=1)", ((1, 0), (4, 0)), ((1, 2), (4, 2)), "#1f77b4"),
    ("Frei: x−y-Achse trennt (Trennlinie x−y=−1)", ((0, 0), (2, 2)), ((0, 2), (2, 4)), "#ff7f0e"),
]
fig, axes = plt.subplots(3, 2, figsize=(12.2, 10.0),
                         gridspec_kw={"width_ratios": [1.0, 1.35]})
for row, (title, A, B, bcol) in enumerate(cases):
    axg, axb = axes[row]
    axg.plot([A[0][0], A[1][0]], [A[0][1], A[1][1]], color="#d62728", lw=4,
             solid_capstyle="round")
    axg.plot([B[0][0], B[1][0]], [B[0][1], B[1][1]], color=bcol, lw=4,
             solid_capstyle="round")
    axg.text(A[0][0] + 0.05, A[0][1] + 0.18, "A", color="#d62728",
             fontsize=10, fontweight="bold")
    axg.text(B[0][0] + 0.05, B[0][1] + 0.18, "B", color=bcol,
             fontsize=10, fontweight="bold")
    ia, ib = intervals(A), intervals(B)
    sep_axes = [n for n, _, _ in AXES if ia[n][1] < ib[n][0] or ib[n][1] < ia[n][0]]
    if not sep_axes:
        axg.scatter([2], [1], color="black", s=45, zorder=5)
        axg.text(2.12, 1.12, "Schnitt (2,1)", fontsize=8)
    elif sep_axes == ["y"]:
        axg.plot([0.2, 4.8], [1, 1], "--", color="0.15", lw=1.5)
        axg.text(1.1, 1.15, "Trennlinie P: y = 1", fontsize=8)
        axg.annotate("", xy=(5.0, 1.9), xytext=(5.0, 1.1),
                     arrowprops=dict(arrowstyle="<->", color="0.3"))
        axg.text(5.1, 1.5, "Achse L\n= y", fontsize=8, va="center")
    else:
        axg.plot([-0.2, 2.2], [0.8, 3.2], "--", color="0.15", lw=1.5)
        axg.text(2.55, 4.15, "Trennlinie P:\nx−y = −1", fontsize=8)
        axg.annotate("", xy=(3.7, 2.1), xytext=(3.1, 2.7),
                     arrowprops=dict(arrowstyle="-|>", color="0.3"))
        axg.text(3.75, 2.35, "Achse L\n= x−y", fontsize=8)
    axg.set_xlim(-0.4, 5.9); axg.set_ylim(-0.5, 4.7)
    axg.set_aspect("equal"); axg.grid(True, alpha=0.3)
    axg.set_xticks(range(0, 6)); axg.set_yticks(range(0, 5))
    axg.set_title(title, fontsize=9.5)
    for idx, (name, _, _) in enumerate(AXES):
        y = len(AXES) - idx
        a0, a1 = ia[name]; b0, b1 = ib[name]
        for val, lo, hi, col, yy in [
            (0, a0, a1, "#d62728", y + 0.16),
            (1, b0, b1, bcol, y - 0.16),
        ]:
            if lo == hi:
                axb.plot([lo, lo], [yy - 0.14, yy + 0.14], color=col, lw=4,
                         solid_capstyle="butt")
            else:
                axb.barh(yy, hi - lo, left=lo, height=0.28, color=col, alpha=0.85)
        axb.text(-4.4, y, name, fontsize=9, ha="right", va="center", fontweight="bold")
        disjoint = a1 < b0 or b1 < a0
        if disjoint:
            axb.axhspan(y - 0.42, y + 0.42, color="#dff3df", zorder=0)
            axb.text(8.2, y, "LÜCKE → frei", fontsize=8, va="center",
                     color="#1b5e20", fontweight="bold")
        elif a1 == b0 or b1 == a0:
            axb.text(8.2, y, "berührt (keine Lücke)", fontsize=8, va="center",
                     color="#9a5b00")
        else:
            axb.text(8.2, y, "überlappt", fontsize=8, va="center", color="0.35")
    axb.set_xlim(-5.0, 13.0); axb.set_ylim(0.3, 4.9)
    axb.set_yticks([]); axb.set_xticks(range(-3, 8))
    axb.grid(True, axis="x", alpha=0.3)
    axb.set_xlabel("Projektionswert")
    axb.set_title("Projektionen auf die vier Achsen", fontsize=9.5)
fig.tight_layout()
FIG5 = FIG_DIR / "fig5_sa9_geometry.svg"
save_fig(fig, FIG5)

# ---------------------------------------------------------------------------
# Figure 6: literature picture (Ericson Fig. 5.13): hyperplane P, axis L
# ---------------------------------------------------------------------------
fig, axes = plt.subplots(2, 1, figsize=(7.4, 7.0))
for ax, intersecting in zip(axes, [False, True]):
    if not intersecting:
        A = [(0.4, 1.1), (1.9, 1.5), (2.4, 2.9), (0.7, 2.6)]
        B = [(3.5, 1.0), (5.0, 1.3), (5.3, 2.8), (3.7, 2.5)]
    else:
        A = [(0.4, 1.1), (2.4, 1.5), (2.8, 2.9), (0.7, 2.5)]
        B = [(1.7, 0.8), (4.9, 1.2), (5.1, 2.7), (1.9, 2.4)]
    ax.add_patch(MplPolygon(A, closed=True, facecolor="#fde0dd", edgecolor="#d62728",
                            lw=2, alpha=0.55))
    ax.add_patch(MplPolygon(B, closed=True, facecolor="#deebf7", edgecolor="#1f77b4",
                            lw=2, alpha=0.55))
    bx = sum(p[0] for p in B) / 4
    by = sum(p[1] for p in B) / 4
    if not intersecting:
        by = 1.55
    ax.text(sum(p[0] for p in A) / 4, sum(p[1] for p in A) / 4, "A",
            ha="center", va="center", fontsize=12, color="#8b1a1a", fontweight="bold")
    ax.text(bx, by, "B",
            ha="center", va="center", fontsize=12, color="#123b63", fontweight="bold")
    if not intersecting:
        ax.axvline(3.0, color="0.15", ls="--", lw=1.8)
        ax.text(3.08, 3.15, "Trennlinie P", fontsize=9)
        ax.annotate("", xy=(5.8, 2.0), xytext=(3.2, 2.0),
                    arrowprops=dict(arrowstyle="-|>", color="0.25", lw=1.5))
        ax.text(5.85, 2.0, "Achse L (senkrecht P)", fontsize=8, va="center")
        a0 = min(p[0] for p in A); a1 = max(p[0] for p in A)
        b0 = min(p[0] for p in B); b1 = max(p[0] for p in B)
        ax.set_title("getrennt: Projektionen auf L sind disjunkt\n"
                     "(Ericson §5.2.1, Bild 5.13a)", fontsize=10)
    else:
        a0 = min(p[0] for p in A); a1 = max(p[0] for p in A)
        b0 = min(p[0] for p in B); b1 = max(p[0] for p in B)
        ax.set_title("überlappend: auf der Beispielachse überlappen die Projektionen\n"
                     "(Bild 5.13b: kein Trennhyperraum)", fontsize=10)
    # 1D projection axis below shapes: two visible tracks + overlap marker
    ax.plot([0.2, 5.7], [0.30, 0.30], color="0.3", lw=1.2)
    ax.plot([a0, a1], [0.56, 0.56], color="#d62728", lw=5, solid_capstyle="butt")
    ax.plot([b0, b1], [0.40, 0.40], color="#1f77b4", lw=5, solid_capstyle="butt")
    if not intersecting:
        ax.annotate("", xy=(b0, 0.48), xytext=(a1, 0.48),
                    arrowprops=dict(arrowstyle="<->", color="0.2", lw=1.2))
        ax.text((a1 + b0) / 2, 0.08, "Lücke", ha="center", fontsize=8)
    else:
        ov0, ov1 = max(a0, b0), min(a1, b1)
        ax.axvspan(ov0, ov1, ymin=0.0, ymax=0.22, color="#ffe8b0", alpha=0.8, zorder=0)
        ax.text((ov0 + ov1) / 2, 0.08, "Überlappung", ha="center", fontsize=8)
    ax.set_xlim(0, 8.0); ax.set_ylim(-0.15, 3.5)
    ax.set_aspect("equal"); ax.axis("off")
fig.tight_layout()
FIG6 = FIG_DIR / "fig6_separating_axis.svg"
save_fig(fig, FIG6)

# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------
MD = """# SA9 — Kollisionsprüfung in 4 Achsen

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
"""

(ROOT / "SA9_ERKLAERUNG.md").write_text(MD, encoding="utf-8")
print("wrote", ROOT / "SA9_ERKLAERUNG.md", "and",
      len(list(FIG_DIR.glob('*.svg'))), "figures")
