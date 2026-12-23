"""Exact solver on existing open hardware boards, all nets as tracks, judged by KiCad.

  python experiments/bench_exact_oshw.py ~/.cache/z3route/oshw --work DIR --out results/runs/exact_oshw.json
"""
import argparse
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kicad_drc
import kicad_exact as ke

CASES = [("ecc83-pp", ["B.Cu"], 0.5, 0), ("ecc83-pp", ["F.Cu", "B.Cu"], 0.635, 2), ("ecc83-pp", ["F.Cu", "B.Cu"], 0.25, 2), ("ecc83-pp_v2", ["B.Cu"], 0.635, 0),
         ("ecc83-pp_v2", ["F.Cu", "B.Cu"], 0.635, 2), ("sonde_xilinx", ["F.Cu", "B.Cu"], 0.635, 2), ("sonde_xilinx", ["F.Cu", "B.Cu"], 0.3175, 2),
         ("complex_hierarchy", ["F.Cu", "B.Cu"], 0.635, 2), ("pic_programmer", ["F.Cu", "B.Cu"], 0.3175, 2), ("multichannel_mixer", ["F.Cu", "B.Cu"], 0.3175, 2), ("interf_u", ["F.Cu", "B.Cu"], 0.3175, 2)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--work", required=True)
    ap.add_argument("--timeout", type=float, default=60)
    ap.add_argument("--out")
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)
    rows = []
    for name, layers, g, vias in CASES:
        src = os.path.join(a.folder, name, "ungeroutet")
        r = ke.solve(src + ".kicad_pcb", layers, g, 7, vias, limit=a.timeout)
        text = r.pop("text", None)
        r.pop("tracks", None), r.pop("via_list", None)
        if text:
            out = os.path.join(a.work, f"{name}_{g}_{len(layers)}")
            with open(out + ".kicad_pcb", "w", encoding="utf-8") as f:
                f.write(text)
            if os.path.exists(src + ".kicad_pro"):
                shutil.copy(src + ".kicad_pro", out + ".kicad_pro")
            d = kicad_drc.drc(out + ".kicad_pcb")
            r["kicad"] = {"errors": dict(d["errors"]), "open": d["unconnected"]}
        rows.append({"board": name, **r})
        print(json.dumps(rows[-1]), flush=True)
    if a.out:
        with open(a.out, "w") as f:
            json.dump({"timeout_s": a.timeout, "load": os.getloadavg(), "runs": rows}, f, indent=1)


if __name__ == "__main__":
    main()
