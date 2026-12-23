"""Designer's placement against kicad_place.py, both routed by board_engine.py and judged by KiCad.

  python experiments/bench_place.py FOLDER --boards ... --out results/runs/placement.json [--seconds 20]

FOLDER/<board>/ungeroutet.kicad_pcb as made by bench_real_boards.py.  Connectors,
locked parts and parts across the outline keep their places."""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from bench_real_boards import verdict

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("folder")
ap.add_argument("--boards", nargs="+", required=True)
ap.add_argument("--work", required=True)
ap.add_argument("--seconds", type=int, default=20)
ap.add_argument("--timeout", type=int, default=200)
ap.add_argument("--gap", default="0.25")
ap.add_argument("--only", nargs="*", default=["designer", "improved", "fresh"])
ap.add_argument("--four", nargs="*", default=["kit-dev-coldfire-xilinx_5213"], help="boards with inner layers")
ap.add_argument("--out", required=True)
a = ap.parse_args()
os.makedirs(a.work, exist_ok=True)
rows = []
for n in a.boards:
    src = f"{a.folder}/{n}/ungeroutet.kicad_pcb"
    for how, more in (("designer", None), ("improved", []), ("fresh", ["--fresh"])):
        if how not in a.only:
            continue
        pcb, row = src, {"board": n, "placement": how, "gap": float(a.gap)}
        if more is not None:
            out = f"{a.work}/{n}_{how}"
            subprocess.run([sys.executable, HERE + "/kicad_place.py", src, "--seconds", str(a.seconds), "--gap", a.gap, "--out", out, *more], stdout=subprocess.DEVNULL)
            with open(out + ".json") as f:
                r = json.load(f)
            row.update({k: r.get(k) for k in ("result", "estimate_before", "estimate_after", "movable", "moved", "tied")})
            pcb = out + ".kicad_pcb"
            if r["result"] != "ok":
                rows.append(row)
                continue
        out = f"{a.work}/{n}_{how}_routed"
        subprocess.run([sys.executable, HERE + "/board_engine.py", pcb, "--use-planes", "--layers", "F.Cu,In1.Cu,In2.Cu,B.Cu" if n in a.four else "F.Cu,B.Cu", "--jobs", "4", "--timeout", str(a.timeout),
                        "--optimize", "20", "--out", out], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with open(out + ".json") as f:
            r = json.load(f)
        row["route"] = {k: r.get(k) for k in ("result", "verify_ok", "track_mm", "vias", "t_first_s", "t_total_s")}
        if r["result"] == "sat":
            row["kicad"] = verdict(out + ".kicad_pcb")
        rows.append(row)
        print(json.dumps(row), flush=True)
        with open(a.out, "w") as f:
            json.dump({"load": os.getloadavg(), "runs": rows}, f, indent=1)
