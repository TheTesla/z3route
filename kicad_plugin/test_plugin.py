"""End-to-end test in KiCad's Python, without opening the editor.

  flatpak run --command=python3 org.kicad.KiCad kicad_plugin/test_plugin.py PLUGIN_FOLDER WORK_FOLDER

WORK_FOLDER gets a copy of the op-amp board, routed in several styles.
"""
import os
import shutil
import sys
import time

import pcbnew
import wx

folder, work = map(os.path.abspath, sys.argv[1:3])
sys.path.insert(0, folder)
import z3route.boardio as bio
from z3route import dialog
from z3route.job import Job

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "examples", "kicad", "opamp_noplane")
os.makedirs(work, exist_ok=True)
for ext in (".kicad_pcb", ".kicad_pro"):
    shutil.copy(SRC + ext, os.path.join(work, "t" + ext))
b = pcbnew.LoadBoard(os.path.join(work, "t.kicad_pcb"))
app = wx.App()
d = dialog.Dialog(None, b)                                   # built, never shown
d.fill(bio.suggestion(b))
d.ng.SetCellValue(0, 3, "7,5")
d.ng.SetCellValue(1, 4, "40")
d.on_save(None)
cfg = bio.load_settings(b)
assert cfg["nets"][d.rows[0][0]] == 7.5 and cfg["max_mm"][d.rows[1][0]] == 40, cfg
print("settings", cfg)


def drain(job, stream):
    lines = [l for l in stream]
    code = job.p.wait()
    if code:
        print("".join(lines[-15:]))
    return lines


def route(redo):
    job = Job()
    bio.write_copy(b, job.board, redo)
    t = time.time()
    lines = drain(job, job.route(cfg, ["F.Cu", "B.Cu"], 60, 5, 6, False, redo))
    r = job.result(".json")
    assert r["result"] == "sat" and r["verify_ok"], r
    bio.apply_route(b, r, redo)
    job.close()
    print("route", redo, f"{time.time() - t:.1f} s", {k: r[k] for k in ("vias", "track_mm", "cost_first", "cost", "cost_bound")}, len(lines), "progress lines")


route([])
n = len(b.GetTracks())
net = d.rows[0][0]
route([net])                                                 # one net again, all others stay
print("tracks", n, "->", len(b.GetTracks()))
for style in ("iso", "arc-iso", "poly", "arc-poly", "arc"):
    job = Job()
    bio.write_copy(b, job.board)
    drain(job, job.style(style))
    bio.apply_style(b, job.result(".items.json"), style)
    job.close()
    out = os.path.join(work, style + ".kicad_pcb")
    pcbnew.SaveBoard(out, b, True)
    shutil.copy(SRC + ".kicad_pro", os.path.join(work, style + ".kicad_pro"))
    print(style, len(b.Zones()), "zones", len(b.GetTracks()), "tracks", flush=True)
d.Destroy()

# exchange of gates: cross two gates of a real board, the plugin has to find a better arrangement
SRC = os.path.join(os.path.dirname(SRC), "oshw", "pic_programmer")
for ext in (".kicad_pcb", ".kicad_pro"):
    shutil.copy(SRC + ext, os.path.join(work, "swap" + ext))
b = pcbnew.LoadBoard(os.path.join(work, "swap.kicad_pcb"))
pads = lambda: {(f.GetReference(), p.GetNumber()): p.GetNetname() for f in b.GetFootprints() for p in f.Pads()}
good = pads()
bio.apply_swap(b, [["U2", x, good["U2", y]] for x, y in zip("2 1 3 12 13 11".split(), "12 13 11 2 1 3".split())])
crossed = pads()
assert crossed != good
d = dialog.Dialog(None, b)
row = [r[0] for r in d.parts].index("U2")
assert d.parts[row][1] == 4, d.parts
d.sg.SetCellValue(row, 2, "Gatter")
d.gain.SetValue("0")                                         # the gates matter little on this board
d.on_save(None)
cfg = bio.load_settings(b)
d.Destroy()
d = dialog.Dialog(None, b)                                   # settings survive
assert cfg["swap"] == {"U2": "Gatter"} == d.swaps(), (cfg, d.swaps())
d.Destroy()
job = Job()
bio.write_copy(b, job.board, [])
drain(job, job.route(cfg, ["F.Cu", "B.Cu"], 60, 3, 4, True, []))
r = job.result(".json")
assert r["result"] == "sat" and r["verify_ok"] and r["swap"]["estimate_after"] < r["swap"]["estimate_before"], r
bio.apply_route(b, r, [])
job.close()
now = pads()
units = lambda n: sorted(tuple(n["U2", p] for p in u.split()) for u in ("2 1 3", "5 4 6", "9 10 8", "12 13 11"))
assert units(now) == units(good) and now != crossed
assert {k: v for k, v in now.items() if k[0] != "U2"} == {k: v for k, v in good.items() if k[0] != "U2"}
pcbnew.SaveBoard(os.path.join(work, "swap.kicad_pcb"), b, True)
print("swap", r["swap"])

# placement: the same board, one part locked
b.FindFootprintByReference("U1").SetLocked(True)
state = lambda: {f.GetReference(): (f.GetPosition().x, f.GetPosition().y, f.GetOrientationDegrees()) for f in b.GetFootprints()}
old = state()
job = Job()
assert job.can_place()
bio.write_copy(b, job.board)
drain(job, job.place(cfg, None, False, 5, 0.25, True, 2))
r = job.result(".json")
job.close()
assert r["result"] == "ok" and r["estimate_after"] < r["estimate_before"], r
bio.apply_place(b, r)
new = state()
moved = {k for k in old if old[k] != new[k]}
assert moved == {p[1] for p in r["parts"]} and "U1" not in moved and "J1" not in moved and "P3" not in moved, moved
job = Job()                                                  # the open board and the engine's file agree: nothing left to gain in no time
bio.write_copy(b, job.board, [])
drain(job, job.route(cfg, ["F.Cu", "B.Cu"], 120, 3, 4, True, []))
r2 = job.result(".json")
assert r2["result"] == "sat" and r2["verify_ok"], r2
bio.apply_route(b, r2, [])
job.close()
b.FindFootprintByReference("U1").SetLocked(False)
pcbnew.SaveBoard(os.path.join(work, "place.kicad_pcb"), b, True)
shutil.copy(SRC + ".kicad_pro", os.path.join(work, "place.kicad_pro"))
one = [b.FindFootprintByReference("R1").m_Uuid.AsString()]     # only the selection
job = Job()
bio.write_copy(b, job.board)
drain(job, job.place(cfg, one, True, 2, 0.25, True, 2))
r = job.result(".json")
job.close()
assert r["result"] == "ok" and {p[0] for p in r["parts"]} <= set(one), r
job = Job()
bio.write_copy(b, job.board)
drain(job, job.place(cfg, None, False, 2, 0.25, True, 2, 3))   # small parts only
r = job.result(".json")
job.close()
assert r["result"] == "ok" and all(b.FindFootprintByReference(p[1]).GetPadCount() <= 3 for p in r["parts"]), r
print("place", {k: r2[k] for k in ("track_mm", "vias")}, len(moved), "parts")

# exact solver: a small board completely, and a proof that one layer and one segment are not enough
SRC = os.path.join(os.path.dirname(SRC), "ecc83-pp")
for ext in (".kicad_pcb", ".kicad_pro"):
    shutil.copy(SRC + ext, os.path.join(work, "e" + ext))
b = pcbnew.LoadBoard(os.path.join(work, "e.kicad_pcb"))
before = len(b.GetTracks())
job = Job()
assert job.can("exact_layers")
bio.write_copy(b, job.board, [])
assert before and len(b.GetTracks()) == before
drain(job, job.exact(["F.Cu", "B.Cu"], [0.635, 0.5], 7, 2, 60))
r = job.result(".json")
job.close()
assert r["result"] == "sat" and r["verify_ok"], r["tried"]
bio.apply_route(b, r, [])
pcbnew.SaveBoard(os.path.join(work, "exact.kicad_pcb"), b, True)
shutil.copy(SRC + ".kicad_pro", os.path.join(work, "exact.kicad_pro"))
job = Job()
bio.write_copy(b, job.board, [])
drain(job, job.exact(["B.Cu"], [0.635], 1, 0, 60))
r2 = job.result(".json")
job.close()
assert r2["result"] == "unsat", r2
print("exact", r["track_mm"], r["vias"], r2["tried"])
print("PLUGIN TEST OK")
