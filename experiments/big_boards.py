"""Fetches large open hardware boards and removes their tracks, for bench runs.

  python experiments/big_boards.py [name ...]        (~/.cache/z3route/big/boards/NAME/{original,un}.kicad_pcb)

The boards keep their own licences and are not stored in this repository.
"""
import collections
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kicad_io as kio

ROOT = os.path.expanduser("~/.cache/z3route/big")
OLIMEX = "HARDWARE/%s/1. Latest hardware revision/%s"
# repository, path without extension, and for boards without .kicad_pro: width, clearance, via, drill (from the old project file)
BOARDS = {
    "scalenode": ("antmicro/scalenode-cm4-baseboard", "scalenode-cm4-baseboard", None),
    "ulx3s": ("emard/ulx3s", "ulx3s", (0.127, 0.127, 0.419, 0.2)),
    "hackrf": ("greatscottgadgets/hackrf", "hardware/hackrf-one/hackrf-one", None),
    "a64": ("OLIMEX/OLINUXINO", OLIMEX % ("A64-OLinuXino", "A64-OLinuXino hardware revision H/A64-OlinuXino_Rev_H"), (0.1066, 0.10668, 0.327, 0.2)),
    "stmp157": ("OLIMEX/OLINUXINO", OLIMEX % ("STMP157-OLinuXino-LIME2", "STMP157-OLinuXino-LIME2_Rev_B1/STMP157-OLinuXino-LIME2_Rev_B1"), (0.10668, 0.10668, 0.327, 0.2)),
    "jetson-nano": ("antmicro/jetson-nano-baseboard", "jetson-nano-baseboard", None),
    "jetson-orin": ("antmicro/jetson-orin-baseboard", "jetson-orin-baseboard", None),
    "cm5": ("schlae/cm5-reveng", "CM5RevEng", None),
}


def strip(text):
    """Board text without tracks, arcs and vias at the top level."""
    out, depth, start, last, quoted, k = [], 0, 0, 0, False, 0
    for m in re.finditer(r'\\.|"|\(|\)', text):              # brackets inside quoted names do not count
        c, k = m.group(), m.start()
        if c == '"':
            quoted = not quoted
        elif quoted or len(c) > 1:
            continue
        elif c == "(":
            depth += 1
            if depth == 2:
                start = k
        else:
            if depth == 2 and re.match(r"\((segment|via|arc)\s", text[start:start + 10]):
                out.append(text[last:start])
                last = k + 1
            depth -= 1
    return re.sub(r"\n(\s*\n)+", "\n", "".join(out + [text[last:]]))


def fetch(name):
    repo, path, rules = BOARDS[name]
    clone, d = os.path.join(ROOT, repo.split("/")[1]), os.path.join(ROOT, "boards", name)
    if not os.path.isdir(clone):
        subprocess.run(["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--no-checkout", f"https://github.com/{repo}", clone], check=True)
    os.makedirs(d, exist_ok=True)
    for ext in ("kicad_pcb", "kicad_pro"):
        r = subprocess.run(["git", "-C", clone, "show", f"HEAD:{path}.{ext}"], capture_output=True)
        if r.returncode == 0:
            with open(f"{d}/original.{ext}", "wb") as f:
                f.write(r.stdout)
    if rules:
        w, c, v, h = rules
        pro = {"board": {"design_settings": {"rules": {"min_track_width": w, "min_clearance": c, "min_via_diameter": v, "min_through_hole_diameter": h, "min_copper_edge_clearance": 0.2,
                                                       "min_hole_to_hole": 0.2, "min_hole_clearance": c}}},
               "net_settings": {"classes": [{"name": "Default", "track_width": w, "clearance": c, "via_diameter": v, "via_drill": h}]}}
        with open(f"{d}/original.kicad_pro", "w") as f:
            json.dump(pro, f, indent=1)
    with open(f"{d}/original.kicad_pcb", encoding="utf-8") as f, open(f"{d}/un.kicad_pcb", "w", encoding="utf-8") as g:
        g.write(strip(f.read()))
    shutil.copy(f"{d}/original.kicad_pro", f"{d}/un.kicad_pro")
    return d


def main():
    for name in sys.argv[1:] or BOARDS:
        b = kio.load(fetch(name) + "/un.kicad_pcb")
        pads = collections.Counter(i.net for i in b.items if i.kind == "pad" and i.net)
        left = sum(i.kind in ("track", "via") for i in b.items)
        rules = collections.Counter(tuple(round(b.rules.of(n)[k], 3) for k in ("width", "clearance", "via", "drill")) for n, c in pads.items() if c > 1)
        print(name, "layers", b.copper, "nets", sum(c > 1 for c in pads.values()), "pads", sum(pads.values()), "tracks left", left, "planes", b.planes, "rules", dict(rules), flush=True)


if __name__ == "__main__":
    main()
