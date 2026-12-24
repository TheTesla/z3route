"""check_proof.py accepts the proofs of exact_layers.cpp and rejects damaged ones."""
import json
import os
import random
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_proof
import run_exact
from bench_layers import case
from test_exact_layers import random_case


def prove(traces, n, X, Y, L, M, limit, width=(), more=""):
    text = f"{len(traces)} {n} {X} {Y} {L} {M}\n" + "".join(" ".join(map(str, t)) + "\n" for t in traces) + more
    with tempfile.TemporaryDirectory() as d:
        env = {**os.environ, "LAYERS_PROOF": d + "/p", "LAYERS_RAW": "1"}
        r = json.loads(subprocess.run([run_exact.binary("exact_layers.cpp"), str(limit), "1", *map(str, width)], input=text, capture_output=True, text=True, check=True, env=env).stdout)
        with open(d + "/p") as f:
            return r["result"], text, f.read()


class Proofs(unittest.TestCase):
    def rejected(self, *args):
        with self.assertRaises(check_proof.Wrong):
            check_proof.check(*args)

    def test_small(self):
        n = 0
        for seed in range(200):
            rng = random.Random(seed)
            result, text, proof = prove(*random_case(rng, rng.choice((1, 2, 2, 3))), 20)
            if result == "unsat":
                check_proof.check(text, proof)
                n += 1
            else:                                            # no proof of something wrong: the unfinished one plus an end
                self.rejected(text, proof + "e 0\n")
        self.assertGreater(n, 50)

    def test_larger_and_damaged(self):
        rng, damaged = random.Random(1), 0
        for width, size, nets, pins, seeds in (((2, 3, 3, 4), 60, 6, 3, (0, 1, 4)), ((2, 3, 3, 4), 60, 10, 2, (1, 2, 4))):
            for seed in seeds:
                result, text, proof = prove(case(seed, nets, pins, size, 6, 3), 6, size, size, 1, 0, 60, width)
                self.assertEqual(result, "unsat")
                used = check_proof.check(text, proof, width)
                self.assertGreater(used["clauses"], 0)
                lines = proof.splitlines()
                self.rejected(text, "\n".join(lines[:len(lines) // 2]), width)
                for k in rng.sample([k for k, r in enumerate(lines) if r[0] == "p" and len(r.split()) > 2], 3):
                    r = lines[k].split()                     # reasons are minimal: without any one of the cells there is a path
                    r.pop(rng.randrange(2, len(r)))
                    try:
                        check_proof.check(text, "\n".join(lines[:k] + [" ".join(r)] + lines[k + 1:]), width)
                    except check_proof.Wrong:
                        damaged += 1                         # else the step was not needed
        self.assertGreater(damaged, 3)

    def test_obstacles_and_edge(self):
        t = [(0, 2, 10, 0, 18, 10, 0)]
        wall = "o -1 0 10 0 10 20 0\n"
        result, text, proof = prove(t, 9, 20, 20, 1, 0, 5, more=wall)
        self.assertEqual(result, "unsat")
        check_proof.check(text, proof)
        self.rejected(text.replace(wall, "o -1 0 10 0 10 19 0\n"), proof)
        self.rejected(text.replace(wall, "o 0 0 10 0 10 20 0\n"), proof)
        result, text, proof = prove([(0, 0, 10, 0, 20, 10, 0), (1, 10, 0, 0, 10, 20, 0)], 25, 20, 20, 1, 0, 5)
        self.assertEqual((result, proof[0]), ("unsat", "x"))
        check_proof.check(text, proof)
        self.rejected(text.replace("1 10 0 0 10 20 0", "1 10 0 0 10 19 0"), proof)


if __name__ == "__main__":
    unittest.main()
