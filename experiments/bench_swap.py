"""Does exchanging free FPGA pins before routing help?  KiCad demo interf_u (XC4003, 39 pure I/O pins).

  python experiments/bench_swap.py BOARD_WITHOUT_TRACKS --out results/runs/pin_swap.json [--seeds 3]

Original assignment and random ones ("before layout"), each routed with and
without the exchange.  Same board engine, time limits and seeds."""
import argparse
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kicad_io as kio
import kicad_swap as ks

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("pcb")
ap.add_argument("--part", default="U9")
ap.add_argument("--function", default="P", help="pin function that marks a free pin")
ap.add_argument("--seeds", type=int, default=3)
ap.add_argument("--out", required=True)
a = ap.parse_args()
with open(a.pcb) as f:
    text = f.read()
fp = next(f for f in kio.kids(kio.parse(text), "footprint") if any(p[1] == "Reference" and p[2] == a.part for p in kio.kids(f, "property")))
pins = [str(p[1]) for p in kio.kids(fp, "pad") if (kio.kid(p, "pinfunction") or ["", ""])[1] == a.function]
spec, rows = {a.part: ",".join(pins)}, []
net = {i.name: i.net for i in kio.load(a.pcb).items if i.kind == "pad"}
with tempfile.TemporaryDirectory() as t:
    with open(t + "/w.json", "w") as f:
        json.dump({"swap": spec}, f)
    for start in ("original", "random"):
        for seed in range(1, a.seeds + 1):
            board, new = f"{t}/{start}{seed}.kicad_pcb", {}
            if start == "random":
                other = random.Random(seed).sample(pins, len(pins))
                new = {(a.part, p): net[f"{a.part}.{q}"] for p, q in zip(pins, other)}
            with open(board, "w") as f:
                f.write(ks.rewrite(text, new))
            shutil.copy(os.path.splitext(a.pcb)[0] + ".kicad_pro", os.path.splitext(board)[0] + ".kicad_pro")
            for swap in (False, True):
                cmd = [sys.executable, HERE + "/board_engine.py", board, "--use-planes", "--layers", "F.Cu,B.Cu", "--jobs", "4", "--timeout", "200", "--optimize", "20", "--seed", str(seed), "--weights", t + "/w.json", "--out", t + "/o"]
                subprocess.run(cmd + ([] if swap else ["--no-swap"]), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                with open(t + "/o.json") as f:
                    r = json.load(f)
                s = r.get("swap") or {}
                rows.append({"start": start, "seed": seed, "swap": swap, **{k: r.get(k) for k in ("result", "verify_ok", "t_first_s", "track_mm", "vias", "cost")},
                             "changed": len(s.get("pads", [])), "estimate": [s.get("estimate_before"), s.get("estimate_after")]})
                print(rows[-1], flush=True)
                with open(a.out, "w") as f:
                    json.dump({"pins": len(pins), "load": os.getloadavg(), "runs": rows}, f, indent=1)
