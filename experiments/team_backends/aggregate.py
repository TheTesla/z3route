"""Aggregate all team_backends result JSONs into one summary table."""
import glob
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
rows = []
for path in sorted(glob.glob(os.path.join(HERE, "results", "*.json"))):
    if path.endswith("_polys.json"):
        continue
    with open(path) as f:
        r = json.load(f)
    rows.append(r)

keys = ["backend", "board", "collision", "result", "verify_ok",
        "t_build_s", "t_export_s", "t_parse_s", "t_encode_s", "t_write_s",
        "t_solve_s", "t_recover_s", "cnf_vars", "cnf_clauses"]
out = []
for r in rows:
    out.append({k: r.get(k) for k in keys})
with open(os.path.join(HERE, "results", "summary.json"), "w") as f:
    json.dump(out, f, indent=2)
for r in out:
    print(r)
