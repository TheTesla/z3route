"""examples/kicad/oshw/README.md from results/runs/real_boards.json."""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = {"kit-dev-coldfire-xilinx_5213": "coldfire_kit", "StickHub": None}
de = lambda x, d=0: f"{x:,.{d}f}".translate(str.maketrans(",.", ".,"))


def cell(d):
    return "kein Ergebnis" if "mm" not in d else f"{de(d['mm'])}, {d['vias']}, {sum(d['copper_errors'].values())}/{d['open']}"


with open(ROOT + "/results/runs/real_boards.json") as f:
    R = json.load(f)["runs"]
md = ["""# Echte Open-Source-Boards, neu geroutet

Demoprojekte aus KiCad 10 (Autoren: KiCad-Projekt und Mitwirkende, [Quelle](https://gitlab.com/kicad/code/kicad/-/tree/10.0/demos), Lizenz
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)). **Geändert:** alle Leiterbahnen und Vias entfernt und mit `board_engine.py` neu verlegt;
Klassenwerte unter dem Board-Minimum angehoben. Die Dateien hier stehen unter derselben Lizenz. Nicht gebaut, nicht elektrisch geprüft.

F/O: Kupferfehler / offene Verbindungen laut KiCad-DRC. Freerouting 2.6.0 mit Voreinstellungen, höchstens 300 s; es bekommt
die Regeln über KiCads DSN-Export, ein Teil seiner Fehler kann daher kommen. Je ein Lauf, `experiments/bench_real_boards.py`. Unsere
Läufe fanden bei hoher Fremdlast statt, die von Freerouting nicht.

| Board | Netze | von Hand: mm, Vias, F/O | Freerouting: mm, Vias, F/O, Zeit | hier: mm, Vias, F/O | erste Lösung | gesamt |
|---|---:|---|---|---|---:|---:|"""]
for r in R:
    n, o = FILES.get(r["board"], r["board"]), r["ours"]
    md.append(f"| {f'[{n}]({n}.svg)' if n else r['board']} | {r['nets']} | {cell(r['human'])} | {cell(r['freerouting'])}, {de(r['freerouting']['wall_s'])} s | {cell(o)} | {de(o['first_s'], 1)} s | {de(o['wall_s'])} s |")
md += ["", "Kürzer heißt nicht besser: Rückströme und Störungen kennt der Router nicht. Beim ColdFire-Board laufen viele Signale durch die",
       "Innenlagen und zerschneiden die Versorgungsflächen stärker als im Original (alles ist verbunden, die Flächen sind aber unruhiger).",
       "Freerouting wurde beim ColdFire-Board auch in 15 Minuten nicht fertig (laut Protokoll bestenfalls 6 Verbindungen offen).",
       "StickHub hat eine eigene, eingeschränkte Lizenz und liegt nicht bei.", ""]
md += [f"![{n}]({n}.svg)" for n in (FILES.get(r["board"], r["board"]) for r in R) if n]
with open(ROOT + "/examples/kicad/oshw/README.md", "w") as f:
    f.write("\n".join(md) + "\n")
