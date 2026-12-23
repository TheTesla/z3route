"""Render verified runs as SVG boards with their measured time.

Reads result JSONs only (nothing is solved here) and writes
examples/*.svg plus examples/README.md.  With several repetitions the run
with the median time is shown.
"""
import colorsys
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)
import arc_contours
import opamp_board
import polyroute as pr
import run_arcs
from run_custom_cnf import make_board

RUNS = os.path.join(ROOT, "results", "runs")
OUT = os.path.join(ROOT, "examples")
# earlier times: (text, source)
TRACE = [
    ("shuffle3_n12", "Original 36,14 s", "V56"),
    ("shuffle5_n8", "Original 195,0 s", "orig_shuffle5_n8_par4"),
    ("shuffle6_n8", "Original 190,8 s", "orig_shuffle6_n8_par4"),
    ("shuffle7_n8", "Original > 240 s (ungelöst)", "orig_shuffle7_n8_par4"),
    ("shuffle8_n8", "Original nicht gemessen", ""),
    ("tangle4_n8", "Lazy 4,8 s; Original nicht gemessen", "deepen_direct_tangle4_n8"),
    ("crossing4_n8", "Lazy 7,0 s; Original nicht gemessen", "V94"),
    ("stm3230_n8", "bisher > 300 s (ungelöst)", "V39/V43"),
    ("fanout6_n32", "STP-P 34,9 s", "V42"),
]
POLY = [("bus2_s24", "STP 99,9 s", "V75"), ("bus16_s24", "nicht gemessen", ""),
        ("bus5_s10", "STP 99,8 s", "V130"), ("bus8_s8", "STP 38,7 s", "V74"),
        ("bus12_s8", "STP 68,3 s", "V102-V106"), ("bus16_s8", "STP > 250 s (ungelöst)", "V102-V106")]
ISO = [("shuffle3_big", "", "z3/Bitwuzla-Dreiecksmodell 7,75 s (mit no-pinch)", "V169"),
       ("rev6", "", "neu", ""), ("wide3", "--clearance", "neu", "")]
ARCS = ["crossing2", "shuffle3", "tangle4", "shuffle4", "shuffle5"]
ARC_POLY = ["bus4_n8", "staggered3_n10", "bus2_n16"]
ARC_ISO = ["shuffle3_big", "rev4", "rev6"]


def color(i):
    # hex, because several SVG viewers do not support the hsl() notation
    rgb = colorsys.hls_to_rgb(i * 137.508 % 360 / 360, 0.42, 0.7)
    return "#" + "".join(f"{round(255 * c):02x}" for c in rgb)


def de(t):
    return f"{t:.2f}".replace(".", ",") + " s"


def svg(name, title, sub, xlim, ylim, body, flip=True):
    s = min(860 / (xlim[1] - xlim[0]), 640 / (ylim[1] - ylim[0]))
    w, h = s * (xlim[1] - xlim[0]), s * (ylim[1] - ylim[0])
    X = lambda x: round(20 + s * (x - xlim[0]), 1)
    Y = lambda y: round(70 + (s * (ylim[1] - y) if flip else s * (y - ylim[0])), 1)
    W = max(w + 40, 11 * max(len(title), len(sub) * 0.75) + 40)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {h + 90:.0f}" '
             f'font-family="sans-serif"><rect width="100%" height="100%" fill="#fff"/>',
             f'<text x="20" y="28" font-size="20" font-weight="bold">{title}</text>',
             f'<text x="20" y="52" font-size="15" fill="#444">{sub.replace(">", "&gt;")}</text>',
             f'<rect x="20" y="70" width="{w:.1f}" height="{h:.1f}" fill="#f6f8f6" stroke="#333"/>']
    parts += body(X, Y, s) + ["</svg>"]
    with open(os.path.join(OUT, name), "w") as f:
        f.write("\n".join(parts) + "\n")


def pads(X, Y, s, items, r):
    out = []
    for i, label, (x, y) in items:
        out.append(f'<circle cx="{X(x)}" cy="{Y(y)}" r="{r}" fill="#fff" stroke="{color(i)}" '
                   f'stroke-width="2.5"><title>{label}</title></circle>')
    return out


def median_run(*patterns):
    runs = [json.load(open(f)) for p in patterns for f in sorted(glob.glob(os.path.join(RUNS, p)))]
    good = sorted((r for r in runs if r["result"] == "sat" and r["verify_ok"]),
                  key=lambda r: r["t_total_s"])
    if not good:
        return None, ""
    # median over ALL runs: unsolved ones count as slowest
    pick = good[min(len(runs) // 2, len(good) - 1)]
    return pick, f"{len(good)}/{len(runs)} | {de(good[-1]['t_total_s'])}"


def main():
    os.makedirs(OUT, exist_ok=True)
    rows = {"trace": [], "poly": [], "iso": []}
    for board, before, src in TRACE:
        d, cnt = median_run(f"netwise1_{board}_j1_s*_20261222.json",
                            f"netcore_{board}_base_s*_20261222.json")
        if not d:
            print("no verified run:", board)
            continue
        b = make_board(d["family"], d["T"], d["n"])
        used = max(sum(p != q for p, q in zip(t, t[1:])) for t in d["polys"])

        def body(X, Y, s):
            out = [f'<polyline points="{" ".join(f"{X(x)},{Y(y)}" for x, y in t)}" fill="none" '
                   f'stroke="{color(i)}" stroke-width="3" stroke-linejoin="round" '
                   f'stroke-linecap="round"><title>{b.names[i]}</title></polyline>'
                   for i, t in enumerate(d["polys"])]
            it = [(i, b.names[i], p) for i in range(b.T) for p in (b.starts[i], b.ends[i])]
            return out + pads(X, Y, s, it, 3.5 if b.T > 10 or board.startswith("fanout") else 6)
        fn = f"trace_{board}.svg"
        svg(fn, f"{board}: {de(d['t_total_s'])}",
            f"{d['T']} Netze, max. {d['n'] - 1} Segmente (genutzt {used}), 1 Prozess, geprüft. Vorher: {before}",
            b.xlim, b.ylim, body)
        rows["trace"].append((board, d["T"], de(d["t_total_s"]), cnt, before, src, fn))
    for board, before, src in POLY:
        d, cnt = median_run(f"poly_netwise_{board}_{'from8' if board.endswith('s24') else 'box3'}_20261222.json")
        if not d:
            print("no verified run:", board)
            continue
        lay = pr.bus_layout(d["nets"])
        W = pr.Problem(lay, d["n_seg"]).W

        def body(X, Y, s):
            out = []
            for i in range(d["nets"]):
                pts = [(pr.sgn8(d["sol"][f"p{i}_{k}_x"], W), pr.sgn8(d["sol"][f"p{i}_{k}_y"], W))
                       for k in range(d["n_seg"])]
                out.append(f'<polygon points="{" ".join(f"{X(x)},{Y(y)}" for x, y in pts)}" '
                           f'fill="{color(i)}" fill-opacity="0.35" stroke="{color(i)}" stroke-width="1.5"/>')
            it = [(i, n.name, (p.x, p.y)) for i, n in enumerate(lay.nets) for p in n.pads]
            return out + pads(X, Y, s, it, 3.5)
        fn = f"polygon_{board}.svg"
        svg(fn, f"Polygon {board}: {de(d['t_total_s'])}",
            f"{d['nets']} Netze, {d['n_seg']} Kanten je Kontur, geprüft. Vorher: {before}",
            lay.xlim, lay.ylim, body)
        rows["poly"].append((board, d["nets"], de(d["t_total_s"]), cnt, before, src, fn))
    for case, opt, before, src in ISO:
        path = os.path.join(ROOT, "results", f"isopath_{case}{opt[1:]}_20261222.json")
        d = json.load(open(path))
        assert d["result"] == "sat" and d["verify_ok"]

        def body(X, Y, s):
            out = [f'<path d="{" ".join("M" + " L".join(f"{X(x / 2)},{Y(y / 2)}" for x, y in lp) + "Z" for lp in r["loops"])}" '
                   f'fill="{color(int(t))}" fill-opacity="0.4" fill-rule="evenodd" stroke="#222" stroke-width="2"/>'
                   for t, r in d["region_boundaries"].items()]
            it = [(int(t), f"Netz {t}", (x + 0.5, y + 0.5)) for t, ps in d["pads"].items() for x, y in ps]
            return out + pads(X, Y, s, it, 9)
        fn = f"isolation_{case}{opt[1:]}.svg"
        svg(fn, f"Isolation {case} {'mit Abstand' if opt else 'ohne Lücken'}: {de(d['wall_s'])} Lösezeit",
            f"{d['T']} Netze, {d['n_faces']} Dreiecke, geprüft. Vorher: {before}",
            (0, d["W"]), (0, d["H"]), body)
        rows["iso"].append((f"{case} {opt}".strip(), d["T"], de(d["wall_s"]), f"1/1 | {de(d['wall_s'])}", before, src, fn))
    rows["arc"] = []
    run_arcs.init_hulls()
    for name in ARCS:
        d, cnt = median_run(f"arcs_{name}_j4_s*_20261222.json")
        b = make_board(d["family"], d["T"], 8)

        def body(X, Y, s):
            out = []
            for i, path in enumerate(d["paths"]):
                cmd = [f"M{X(b.starts[i][0])},{Y(b.starts[i][1])}"]
                for e in path:
                    if e[0] == "line":
                        cmd.append(f"L{X(e[2][0])},{Y(e[2][1])}")
                    else:               # exact SVG arc between the tangent points
                        pts, R = run_arcs.arc(*e[1:])
                        (ax, ay), (bx, by), end = pts[1], pts[-2], pts[-1]
                        cmd.append(f"L{X(ax)},{Y(ay)} A{R * s:.2f} {R * s:.2f} 0 0 {int(e[3] > 0)} "
                                   f"{X(bx)},{Y(by)} L{X(end[0])},{Y(end[1])}")
                out.append(f'<path d="{" ".join(cmd)}" fill="none" stroke="{color(i)}" stroke-width="4" '
                           f'stroke-linecap="round"/>')
            it = [(i, b.names[i], p) for i in range(b.T) for p in (b.starts[i], b.ends[i])]
            return out + pads(X, Y, s, it, 6)
        fn = f"arcs_{name}.svg"
        svg(fn, f"Bögen {name}: {de(d['t_total_s'])}",
            f"{d['T']} Netze, {d['n_arcs']} Bögen, tangential, Abstand mind. {d['gap']} Raster, 4 Prozesse, geprüft",
            b.xlim, b.ylim, body)
        rows["arc"].append((name, d["T"], de(d["t_total_s"]), cnt, "neu", "", fn))
    rows["arcpoly"], rows["arciso"] = [], []
    for key, name, pat in ([("arcpoly", n, f"arcpoly_{n}_s*_20261222.json") for n in ARC_POLY]
                           + [("arciso", n, f"arcs_iso_{n}_20261222.json") for n in ARC_ISO]):
        d, cnt = median_run(pat)
        tan = {(x, y): t for x, y, t in d["corners"]}

        def body(X, Y, s):
            out = []
            for i, region in enumerate(d["loops"]):
                cmd = []
                for lp in region:
                    for k, (a, b, R, sg) in enumerate(arc_contours.pieces([tuple(v) for v in lp], tan)):
                        cmd.append(f"{'L' if k else 'M'}{X(a[0])},{Y(a[1])}")
                        if R:
                            cmd.append(f"A{R * s:.2f} {R * s:.2f} 0 0 {int(sg < 0)} {X(b[0])},{Y(b[1])}")
                    cmd.append("Z")
                out.append(f'<path d="{" ".join(cmd)}" fill="{color(i)}" fill-opacity="0.4" fill-rule="evenodd" '
                           f'stroke="{color(i) if key == "arcpoly" else "#222"}" stroke-width="2"/>')
            return out + pads(X, Y, s, [(i, f"N{i}", p) for i, ps in enumerate(d["pads"]) for p in ps], 6)
        fn = f"{key}_{name}.svg"
        svg(fn, f"{'Polygon' if key == 'arcpoly' else 'Isolation'} mit Bögen {name}: {de(d['t_total_s'])}",
            f"{d['T']} Netze, {d['n_arcs']} Bögen, geprüft", d["xlim"], d["ylim"], body)
        rows[key].append((name, d["T"], de(d["t_total_s"]), cnt, "neu", "", fn))
    ops = sorted((json.load(open(f)) for f in glob.glob(os.path.join(ROOT, "results", "opamp_preamp_s*_20261222.json"))),
                 key=lambda r: (not r["verify_ok"], r["t_total_s"]))
    good = [r for r in ops if r["verify_ok"]]
    pick = ops[len(ops) // 2]
    opamp_board.render(pick, os.path.join(OUT, "opamp_preamp.svg"))
    rows["op"] = [("Audio-Vorverstärker", len(opamp_board.NETS), de(pick["t_total_s"]),
                   f"{len(good)}/{len(ops)} | {de(good[-1]['t_total_s'])}", "neu", "", "opamp_preamp.svg")]
    extra = ["## OPV-Board in allen Varianten", "",
             "Gleiche Platzierung und gleiches SAT-Routing; die Varianten werden daraus ohne weitere SAT-Aufrufe abgeleitet",
             "(`experiments/opamp_variants.py`). Zeit = Platzierung + Routing + Ableitung.", "", "| Variante | Zeit | geprüft |", "|---|---:|---|"]
    with open(os.path.join(OUT, "opamp_varianten.json")) as f:
        var = json.load(f)["variants"]
    names = {"arc": "Leiterbahnen mit Bögen", "iso": "Isolation", "arc-iso": "Isolation mit Bögen", "poly": "Kupferpolygone",
             "arc-poly": "Kupferpolygone mit Bögen"}
    for k, v in var.items():
        extra.append(f"| [{names[k]}](opamp_{k.replace('-', '_')}.svg) | {de(v['t_total_s'])} | {'ja' if v['verify_ok'] else 'NEIN'} |")
    extra += [""] + [f"![{names[k]}](opamp_{k.replace('-', '_')}.svg)" for k in var]
    extra += ["", "## KiCad-Boards mit Design-Rules und Vias", "",
              "`python experiments/kicad_route.py board.kicad_pcb --use-planes --out board_routed` liest Breite, Abstand und Via-Maße",
              "aus den Netzklassen der `.kicad_pro`. Geprüft mit eigenem Regel-Check und mit dem DRC von KiCad 10.0.8 (`experiments/kicad_drc.py`).",
              "Beim OPV-Board die Flächen nach dem Öffnen in KiCad mit `B` füllen.", "",
              "| Board | Zeit | Ergebnis | Vias | Leiterbahn |", "|---|---:|---|---:|---:|"]
    boards = [("opamp", "OPV, GND-Fläche unten"), ("opamp_noplane", "OPV ohne Fläche, 2 Lagen"),
              ("airbag/airbag", "Airbag-Steuergerät, 4 Lagen"), ("airbag/airbag_2lagen", "Airbag-Steuergerät, 2 Lagen")]
    boards = [(b if "/" in b else b + "_routed", t) for b, t in boards]
    for b, title in boards:
        with open(os.path.join(OUT, "kicad", b + ".json")) as f:
            d = json.load(f)
        state = "vollständig" if d["verify_ok"] else f"**unvollständig**, offen: {len({m.split('|')[0] for m in d['missing']})} Netze"
        extra.append(f"| [{title}](kicad/{b}.svg) | {de(d['t_total_s'])} | {state} | {d['vias']} | {de(d['track_mm'])[:-2]} mm |")
    extra += ["", "Das Airbag-Board ist nur ein Routing-Beispiel mit erfundener Pinbelegung, kein Sicherheitsentwurf.",
              "Projekt: [`kicad/airbag/`](kicad/airbag/) mit [Schaltplan (PDF)](kicad/airbag/airbag_schaltplan.pdf), Symbol- und Footprint-Bibliothek.",
              "DRC, Schaltplan-Abgleich und ERC in KiCad: 0 Fehler.", "",
              "![Schaltplan](kicad/airbag/airbag_schaltplan.svg)", ""]
    names = {"arc": "Leiterbahnen mit Bögen", "iso": "Isolation", "arc-iso": "Isolation mit Bögen", "poly": "Kupferpolygone", "arc-poly": "Kupferpolygone mit Bögen"}
    with open(os.path.join(OUT, "kicad", "srs", "srs.json")) as f:
        d = json.load(f)
    extra += ["## SRS-Steuergerät, 6 Lagen", "",
              f"84 Bauteile aus den KiCad-Bibliotheken, 93 Netze: erste vollständige Lösung nach {de(d['t_first_s'])}, danach Leitungslänge verkürzt; {d['vias']} Vias, {de(d['track_mm'])[:-2]} mm.",
              "**Generisches Routing-Beispiel, mit keinem Fahrzeug kompatibel, nicht simuliert, kein Sicherheitsentwurf, nicht für den Einbau.**",
              "Projekt: [`kicad/srs/`](kicad/srs/). KiCad: DRC 0 Fehler, 0 offen, 0 Abweichungen zum Schaltplan, 1 ERC-Hinweis (SDX der IMU liegt laut Datenblatt auf GND).", "",
              "![SRS, 6 Lagen](kicad/srs/srs.svg)", ""]
    for head, folder, name in (("Airbag-Board (4 Lagen)", "airbag", "airbag"), ("SRS-Board (6 Lagen)", "srs", "srs")):
        with open(os.path.join(OUT, "kicad", folder, "varianten", name + ".json")) as f:
            var = json.load(f)["variants"]
        link = lambda k: f"kicad/{folder}/varianten/{name}_{k.replace('-', '_')}.svg"
        extra += [f"### {head} in allen Varianten", "", "Aus dem fertigen Routing abgeleitet mit `experiments/kicad_variants.py`. DRC in KiCad 10.0.8: 0 Fehler, 0 offene Verbindungen.", "",
                  "| Variante | Ableitung | Flächen | Bögen | geprüft |", "|---|---:|---:|---:|---|"]
        extra += [f"| [{t}]({link(k)}) | {de(var[k]['t_s'])} | {var[k].get('areas', '')} | {var[k].get('arcs', '')} | {'ja' if var[k]['verify_ok'] else 'nein'} |" for k, t in names.items()]
        extra += [""] + [f"![{t}]({link(k)})" for k, t in names.items()] + [""]
    extra += [f"![{t}](kicad/{b}.svg)" for b, t in boards]
    md = ["# Geroutete Beispiele", "",
          "Erzeugt mit `python experiments/make_examples.py` aus den Ergebnis-JSONs. Alle vollständigen Lösungen",
          "haben den exakten Verifier bestanden. Bei mehreren Läufen ist der Medianlauf gezeigt.",
          "Vergleichszeiten sind Einzelläufe, teils unter Parallellast; Quelle siehe Tabelle.",
          "Trace-Läufe: 5 Seeds seriell, bei shuffle6-8 und crossing4 weitere 12 Seeds mit 5 parallelen Läufen.", ""]
    md += ["## Echte Open-Source-Boards", "", "[Neu geroutet und mit Handlayout und Freerouting verglichen](kicad/oshw/README.md)", "", "![interf_u](kicad/oshw/interf_u.svg)", ""]
    md += ["## Exakter Löser", "", "[Alle Bilder mit Zeit und Faktor gegenüber dem Original](exakt/README.md) (`python experiments/exact_gallery.py`)", "", "![Exakter Löser](exakt/uebersicht.svg)", ""]
    md += extra + [""]
    for key, head in (("op", "Echte Schaltung: Doppel-OPV, 19 Bauteile (Platzierung und Routing, 4 Prozesse)"),
                      ("arc", "Kreisbögen und Strecken (netzweise SAT-Suche, 4 Prozesse)"),
                      ("arcpoly", "Polygone mit Kreisbögen (1 Prozess, 9 Läufe gleichzeitig)"),
                      ("arciso", "Isolation mit Kreisbögen (1 Prozess, Gesamtzeit)"),
                      ("trace", "Trace (netzweise SAT-Suche, 1 Prozess, Gesamtzeit)"),
                      ("poly", "Polygon (netzweise SAT-Suche, 1 Prozess, Gesamtzeit)"),
                      ("iso", "Isolation (Wege-Reduktion, reine Lösezeit)")):
        md += [f"## {head}", "", "| Board | Netze | Zeit (Median) | gelöst/Läufe | längster gelöster Lauf | Vorher | Quelle vorher |", "|---|---:|---:|---:|---:|---|---|"]
        md += [f"| [{b}]({fn}) | {T} | **{t}** | {c} | {bef} | {src} |" for b, T, t, c, bef, src, fn in rows[key]]
        md += [""] + [f"### {r[0]}: {r[2]}\n\n![{r[0]}]({r[6]})\n" for r in rows[key]]
    with open(os.path.join(OUT, "README.md"), "w") as f:
        f.write("\n".join(md))
    print({k: len(v) for k, v in rows.items()})


if __name__ == "__main__":
    main()
