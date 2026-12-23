"""Pictures of the exact solver's boards: examples/exakt/*.svg and README.md.

The solutions are computed here (seed 1) and verified before drawing.  The
printed times are not from this run: they are the measured medians of
results/runs/exact1000_exact.json, each with the time of the original model.
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from exact_boards import STANDARD, board
from make_examples import color
from run_exact import solve

OUT = os.path.join(ROOT, "examples", "exakt")
EXTRA = ["rand5", "rand11", "rand12", "rand17", "rand23", "tight17", "tight28", "tight45", "tight51", "tight54"]


def num(x, d=0):
    return f"{x:,.{d}f}".translate(str.maketrans(",.", ".,"))


def drawing(b, polys, x0, y0, w, h, dot):
    """SVG elements of one board, fitted into the box x0, y0, w, h."""
    s = min(w / (b.xlim[1] + 2), h / (b.ylim[1] + 2))
    x0, y0 = x0 + (w - s * b.xlim[1]) / 2, y0 + (h - s * b.ylim[1]) / 2
    P = lambda p: f"{x0 + s * p[0]:.1f},{y0 + s * (b.ylim[1] - p[1]):.1f}"
    out = [f'<rect x="{x0 - s:.1f}" y="{y0 - s:.1f}" width="{s * (b.xlim[1] + 2):.1f}" height="{s * (b.ylim[1] + 2):.1f}" fill="#f6f8f6" stroke="#333"/>']
    for i, t in enumerate(polys):
        pts = [p for k, p in enumerate(t) if not k or p != t[k - 1]]
        out.append(f'<polyline points="{" ".join(map(P, pts))}" fill="none" stroke="{color(i)}" stroke-width="{dot * .6:.1f}" stroke-linejoin="round" stroke-linecap="round"><title>{b.names[i]}</title></polyline>')
        for p in (b.starts[i], b.ends[i]):
            x, y = P(p).split(",")
            out.append(f'<circle cx="{x}" cy="{y}" r="{dot}" fill="{color(i)}" stroke="#222"><title>{b.names[i]}</title></circle>')
    return out


def page(path, w, h, parts):
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join([f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" font-family="sans-serif">', '<rect width="100%" height="100%" fill="#fff"/>', *parts, "</svg>"]) + "\n")


def main():
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(ROOT, "results", "runs", "exact1000_exact.json")) as f:
        ref = {r["board"]: r for r in json.load(f)["runs"]}
    done = []
    for name in STANDARD + EXTRA:
        b, m = board(name), ref[name]
        r = solve(b)
        assert r["result"] == "sat" and r["verify_ok"], name
        open_ = m["original_result"] == "unknown"
        old = f"{'> ' if open_ else ''}{num(m['original_s'], 1 if m['original_s'] > 9 else 2)} s" + (" (ungelöst)" if open_ else "")
        if m["original_verify_ok"] is False:
            old += ", Lösung ungültig"
        d = dict(name=name, b=b, polys=r["polylines"], ms=f"{num(m['median_ms'], 2)} ms", old=old, factor=f"{'> ' if open_ else ''}{num(m['factor_median'])}×")
        done.append(d)
        page(f"{OUT}/{name}.svg", 760, 760, [
            f'<text x="20" y="32" font-size="22" font-weight="bold">{name}: {d["ms"]}</text>',
            f'<text x="20" y="58" font-size="15" fill="#444">{b.T} Netze, max. {b.n - 1} Segmente, geprüft. Original: {old.replace(">", "&gt;")}. Faktor {d["factor"].replace(">", "&gt;")}</text>',
            *drawing(b, r["polylines"], 20, 75, 720, 665, 7)])
    cols, cw, ch = 5, 250, 290
    parts = ['<text x="20" y="36" font-size="24" font-weight="bold">Exakter Löser: Zeit und Faktor gegenüber dem Original</text>']
    for k, d in enumerate(done):
        x, y = 15 + k % cols * cw, 55 + k // cols * ch
        parts += drawing(d["b"], d["polys"], x + 5, y + 45, cw - 20, ch - 65, 3.5)
        parts += [f'<text x="{x + 5}" y="{y + 18}" font-size="15" font-weight="bold">{d["name"]}</text>',
                  f'<text x="{x + 5}" y="{y + 36}" font-size="13" fill="#444">{d["ms"]}, {d["factor"].replace(">", "&gt;")}</text>']
    english = [p.replace("Exakter Löser: Zeit und Faktor gegenüber dem Original", "Exact solver: time and factor against the original model") for p in parts]
    page(f"{ROOT}/paper/fig_boards.svg", cols * cw + 20, 60 + math.ceil(len(done) / cols) * ch, english[1:])
    page(f"{OUT}/uebersicht.svg", cols * cw + 20, 60 + math.ceil(len(done) / cols) * ch, parts)
    md = ["# Exakter Löser: gelöste Boards", "", "Erzeugt mit `python experiments/exact_gallery.py`. Jede gezeigte Lösung hat den Verifier bestanden.",
          "Zeiten: Median aus 5 Seeds, Quelle `results/runs/exact1000_exact.json`; Original: ein Lauf. `>`: das Original war",
          "nach dieser Zeit nicht fertig, der Faktor ist dann eine Untergrenze.", "", "![Übersicht](uebersicht.svg)", "",
          "| Board | Netze | Segmente | Zeit | Original | Faktor |", "|---|---:|---:|---:|---:|---:|"]
    md += [f"| [{d['name']}]({d['name']}.svg) | {d['b'].T} | {d['b'].n - 1} | {d['ms']} | {d['old']} | {d['factor']} |" for d in done]
    with open(f"{OUT}/README.md", "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print(len(done), "boards")


if __name__ == "__main__":
    main()
