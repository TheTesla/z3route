"""Run KiCad's own DRC (kicad-cli, also from the flatpak) with refilled zones.

Works on temporary copies, so the given boards are not changed.  Prints errors,
warnings by type, and unconnected items.
"""
import collections
import json
import os
import shutil
import subprocess
import sys
import tempfile

SKIP = {"lib_footprint_issues", "lib_footprint_mismatch", "silk_over_copper", "silk_overlap", "silk_edge_clearance"}


def command(folder):
    if shutil.which("kicad-cli"):
        return ["kicad-cli"]
    return ["flatpak", "run", "--no-session-bus", "--no-a11y-bus", "--command=kicad-cli", f"--filesystem={folder}", "org.kicad.KiCad"]


def drc(pcb, save=False):
    """{'version', 'errors': Counter, 'warnings': Counter, 'unconnected', 'parity', 'erc', 'samples'}

    With a schematic of the same name the board is also compared with it and
    the ERC is run (else parity and erc are None).  save: store the filled
    zones in the given board (written in the format of the installed KiCad).
    """
    base = os.path.splitext(os.path.abspath(pcb))[0]
    folder, name = os.path.split(base)
    sch = os.path.exists(base + ".kicad_sch")
    with tempfile.TemporaryDirectory(dir=os.path.dirname(base)) as d:      # flatpak has its own /tmp
        for ext in (".kicad_pcb", ".kicad_pro", ".kicad_dru", ".kicad_sch"):
            if os.path.exists(base + ext):
                shutil.copy(base + ext, d)
        for f in os.listdir(folder):
            if f in ("fp-lib-table", "sym-lib-table") or f.endswith(".kicad_sym"):
                shutil.copy(os.path.join(folder, f), d)
            elif f.endswith(".pretty"):
                shutil.copytree(os.path.join(folder, f), os.path.join(d, f))
        r = subprocess.run(command(d) + ["pcb", "drc", "--refill-zones", "--severity-all", "--format", "json", *(["--schematic-parity"] if sch else []),
                                         *(["--save-board"] if save else []), "-o", d + "/r.json", f"{d}/{name}.kicad_pcb"], capture_output=True, text=True, timeout=900)
        if not os.path.exists(d + "/r.json"):
            raise RuntimeError(r.stdout + r.stderr)
        with open(d + "/r.json") as f:
            rep = json.load(f)
        erc, kinds = None, collections.Counter()
        if sch:
            subprocess.run(command(d) + ["sch", "erc", "--severity-all", "--format", "json", "-o", d + "/e.json",
                                         f"{d}/{name}.kicad_sch"], capture_output=True, timeout=900)
            with open(d + "/e.json") as f:
                kinds.update(v["type"] for s in json.load(f)["sheets"] for v in s["violations"])
            erc = sum(kinds.values())
        if save:
            shutil.copy(f"{d}/{name}.kicad_pcb", base + ".kicad_pcb")
    count = lambda s: collections.Counter(v["type"] for v in rep["violations"] if v["severity"] == s)
    return {"version": rep["kicad_version"], "errors": count("error"), "warnings": count("warning"),
            "unconnected": len(rep["unconnected_items"]), "parity": len(rep["schematic_parity"]) if sch else None, "erc": erc, "erc_types": dict(kinds),
            "samples": [v["description"] for v in rep["violations"] if v["severity"] == "error" or v["type"] not in SKIP][:4]}


if __name__ == "__main__":
    bad = 0
    for p in [a for a in sys.argv[1:] if a != "--save"]:
        r = drc(p, "--save" in sys.argv)
        bad += bool(r["errors"] or r["unconnected"] or r["parity"] or r["erc"])
        print(f"{os.path.basename(p)}: KiCad {r['version']}, errors {dict(r['errors'])}, unconnected {r['unconnected']}, schematic differences {r['parity']}, ERC {r['erc']}, "
              f"warnings {dict(r['warnings'])}", *r["samples"], sep="\n    " if r["samples"] else "")
    sys.exit(bool(bad))
