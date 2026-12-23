"""Our board engine and Freerouting on real boards, judged by KiCad's DRC.

  python experiments/bench_real_boards.py FOLDER --out results/runs/real_boards.json

FOLDER/<board>/original.kicad_pcb + .kicad_pro: hand-made boards (here KiCad's
demo projects); tracks and vias are removed (ungeroutet.kicad_pcb) and routed
again.  Both routers run alone on the machine and get the same rules: class
values below the board minimum are raised first, because KiCad's DSN export
passes on class values only.  Freerouting runs with its defaults in a container
without network access (it wants to send usage data) and is stopped after
--limit seconds; then there is no result file.
"""
import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kicad_drc

SCRIPT = '''
import sys, pcbnew
mode, d = sys.argv[1], sys.argv[2]
def stats(b):
    T = list(b.GetTracks()); v = [t for t in T if t.Type() == pcbnew.PCB_VIA_T]
    print("STATS", round(sum(t.GetLength() for t in T if t.Type() != pcbnew.PCB_VIA_T) / 1e6, 1), len(v), len(b.GetFootprints()), b.GetNetCount(), b.GetCopperLayerCount())
if mode == "strip":
    b = pcbnew.LoadBoard(d + "/original.kicad_pcb"); stats(b)
    for t in list(b.GetTracks()): b.Delete(t)
    pcbnew.SaveBoard(d + "/ungeroutet.kicad_pcb", b)
elif mode == "dsn":
    b = pcbnew.LoadBoard(d + "/ungeroutet.kicad_pcb"); print(pcbnew.ExportSpecctraDSN(b, d + "/b.dsn"))
else:
    b = pcbnew.LoadBoard(d + "/ungeroutet.kicad_pcb"); print(pcbnew.ImportSpecctraSES(b, d + "/b.ses")); stats(b)
    pcbnew.SaveBoard(d + "/freerouting.kicad_pcb", b)
'''


def pcbnew(mode, d):
    with open(d + "/run.py", "w") as f:
        f.write(SCRIPT)
    o = subprocess.run(["flatpak", "run", "--command=python3", "org.kicad.KiCad", d + "/run.py", mode, d], capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout
    return next(([float(v) for v in x.split()[1:]] for x in o.splitlines() if x.startswith("STATS")), None)


def rules(d):
    with open(d + "/original.kicad_pro") as f:
        p = json.load(f)
    m = p["board"]["design_settings"]["rules"]
    for c in p["net_settings"]["classes"]:
        ring = m.get("min_via_annular_width", 0)
        for k, v in (("track_width", m.get("min_track_width", 0)), ("clearance", m.get("min_clearance", 0)), ("via_drill", m.get("min_through_hole_diameter", 0))):
            if k in c:
                c[k] = max(c[k], v)
        if "via_diameter" in c:
            c["via_diameter"] = max(c["via_diameter"], m.get("min_via_diameter", 0), c.get("via_drill", 0) + 2 * ring)
    for n in ("ungeroutet", "freerouting", "neu"):
        with open(f"{d}/{n}.kicad_pro", "w") as f:
            json.dump(p, f, indent=1)


def verdict(path):
    r = kicad_drc.drc(path)
    copper = {k: v for k, v in r["errors"].items() if k in ("clearance", "shorting_items", "track_width", "via_diameter", "annular_width", "hole_clearance", "hole_to_hole", "copper_edge_clearance", "tracks_crossing")}
    return {"copper_errors": copper, "other_errors": {k: v for k, v in r["errors"].items() if k not in copper}, "open": r["unconnected"]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--boards", nargs="*")
    ap.add_argument("--jar", default=os.path.expanduser("~/.cache/z3route/freerouting/fr.jar"))
    ap.add_argument("--limit", type=int, default=300)
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--fine", nargs="*", default=["StickHub"], help="boards started on a 0.1 mm grid instead of 0.25 mm")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rows = []
    for n in a.boards or sorted(x for x in os.listdir(a.folder) if os.path.exists(f"{a.folder}/{x}/original.kicad_pro")):
        d = os.path.join(os.path.abspath(a.folder), n)
        mm, vias, parts, nets, layers = pcbnew("strip", d)
        rules(d)
        row = {"board": n, "parts": int(parts), "nets": int(nets), "layers": int(layers), "human": {"mm": mm, "vias": int(vias), **verdict(d + "/original.kicad_pcb")}}
        pcbnew("dsn", d)
        if os.path.exists(d + "/b.ses"):
            os.remove(d + "/b.ses")
        t0 = time.time()
        subprocess.run(["podman", "run", "--rm", "--network", "none", "-v", os.path.dirname(a.jar) + ":/f:ro", "-v", d + ":/w", "docker.io/library/eclipse-temurin:25-jre", "timeout", str(a.limit),
                        "java", "-jar", "/f/" + os.path.basename(a.jar), "--gui.enabled=false", "-de", "/w/b.dsn", "-do", "/w/b.ses"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        row["freerouting"] = {"wall_s": round(time.time() - t0, 1), "result": os.path.exists(d + "/b.ses")}
        if row["freerouting"]["result"]:
            mm, vias, *_ = pcbnew("ses", d)
            row["freerouting"].update(mm=mm, vias=int(vias), **verdict(d + "/freerouting.kicad_pcb"))
        layers = "F.Cu,B.Cu" if layers == 2 else "F.Cu,In1.Cu,In2.Cu,B.Cu"
        t0 = time.time()
        subprocess.run([sys.executable, HERE + "/board_engine.py", d + "/ungeroutet.kicad_pcb", "--use-planes", "--layers", layers, "--grid", "0.1" if n in a.fine else "0.25",
                        "--jobs", str(a.jobs), "--timeout", str(a.limit * 4 // 5), "--optimize", "10", "--out", d + "/neu"], stdin=subprocess.DEVNULL, capture_output=True)
        with open(d + "/neu.json") as f:
            r = json.load(f)
        row["ours"] = {"wall_s": round(time.time() - t0, 1), "result": r["result"]}
        if r["result"] in ("sat", "partial"):
            row["ours"].update(first_s=r.get("t_first_s"), mm=r["track_mm"], vias=r["vias"], own_check=r["verify_ok"], grid_mm=r["grid_mm"], narrow=len(r.get("narrow", {})), **verdict(d + "/neu.kicad_pcb"))
        rows.append(row)
        print(json.dumps(row), flush=True)
        with open(a.out, "w") as f:
            json.dump({"freerouting": os.path.basename(a.jar), "limit_s": a.limit, "jobs": a.jobs, "cpus": os.cpu_count(), "load": os.getloadavg(), "runs": rows}, f, indent=1)


if __name__ == "__main__":
    main()
