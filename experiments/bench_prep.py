"""Same SAT solver, two formulas: full SA9 CNF against the reduced CNF."""
import json
import subprocess
import sys
import tempfile
import time

from cnf_encoder import encode_board
from exact_boards import board
from run_custom_cnf import SOLVERS
from run_prep import run

if __name__ == "__main__":
    out, limit, names = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
    rows = []
    for name in names:
        b = board(name)
        cnf, traces, _ = encode_board(b)
        assert len(traces) == b.T
        with tempfile.TemporaryDirectory() as t:
            with open(t + "/f.cnf", "w") as f:
                f.write(cnf.dimacs())
            head = open(t + "/f.cnf").readline().split()
            t0 = time.perf_counter()
            r = subprocess.run([SOLVERS["cadical"], "-q", "-n", "-t", str(limit), t + "/f.cnf"], capture_output=True)
            full = {"vars": int(head[2]), "clauses": int(head[3]), "solve_s": round(time.perf_counter() - t0, 3),
                    "result": {10: "sat", 20: "unsat"}.get(r.returncode, "unknown")}
        rows.append({"board": name, "full": full, "reduced": run(b, "cadical", limit)})
        print(json.dumps(rows[-1]), flush=True)
    with open(out, "w") as f:
        json.dump({"solver": "cadical", "timeout_s": limit, "runs": rows}, f, indent=1)
