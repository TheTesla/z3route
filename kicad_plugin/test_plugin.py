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
print("PLUGIN TEST OK")
