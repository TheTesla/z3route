"""Tests for the exact solver: solutions, proofs of UNSAT, agreement with z3."""
import os
import random
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_prep
from exact_boards import STANDARD, board
from run_exact import solve, solve_hybrid


def make(starts, ends, n, w, h):
    return SimpleNamespace(name="t", T=len(starts), n=n, starts=starts, ends=ends, xlim=(0, w), ylim=(0, h), names=[])


class ExactRoute(unittest.TestCase):
    def test_standard_boards(self):
        for name in STANDARD:
            r = solve(board(name), 20)
            self.assertEqual((r["result"], r["verify_ok"]), ("sat", True), name)

    def test_segment_limit(self):
        # (0,0)-(5,2) needs two segments, a knight's move cannot be one
        self.assertEqual(solve(make([(0, 0)], [(5, 2)], 2, 9, 9))["result"], "unsat")
        self.assertEqual(solve(make([(0, 0)], [(5, 2)], 3, 9, 9))["result"], "sat")

    def test_crossing_diagonals_collide(self):
        # both diagonals of a unit square share no lattice point but do cross
        self.assertEqual(solve(make([(0, 0), (1, 0)], [(1, 1), (0, 1)], 8, 1, 1))["result"], "unsat")

    def test_shared_pad(self):
        self.assertEqual(solve(make([(1, 1), (1, 1)], [(5, 5), (7, 2)], 6, 9, 9))["result"], "unsat")

    def test_forced_crossing_on_the_edge(self):
        for n in (4, 8, 12):
            self.assertEqual(solve(make([(0, 20), (20, 0)], [(40, 20), (20, 40)], n, 40, 40), 5)["result"], "unsat")
        # one step inside the edge there is a way around
        self.assertEqual(solve(make([(1, 20), (20, 1)], [(39, 20), (20, 39)], 8, 40, 40), 5)["result"], "sat")

    def test_wide_boards(self):
        # more than 64 points per row, in both orientations
        rng = random.Random(3)
        for _ in range(6):
            p = [(rng.randrange(127), rng.randrange(90)) for _ in range(8)]
            a = solve(make(p[:4], p[4:], 6, 126, 89))
            b = solve(make([q[::-1] for q in p[:4]], [q[::-1] for q in p[4:]], 6, 89, 126))
            self.assertEqual((a["result"], a["verify_ok"]), ("sat", True))
            self.assertEqual((b["result"], b["verify_ok"]), ("sat", True))

    def test_reduced_cnf(self):
        for name, answer in (("shuffle3_n8", "sat"), ("rand2", "sat"), ("tight15", "unsat"), ("dense6", "unsat")):
            r = run_prep.run(board(name))
            self.assertEqual(r["result"], answer, name)
            self.assertIsNot(r["verify_ok"], False)
        self.assertEqual(solve_hybrid(board("dense6"), 5)["result"], "unsat")

    def test_agrees_with_z3(self):
        import z3
        from centerline_lib import build_problem
        seen = {"sat": 0, "unsat": 0}
        for seed in range(60):
            rng = random.Random(seed)
            T, n, w, h = rng.randint(2, 4), rng.randint(2, 6), rng.randint(3, 6), rng.randint(3, 6)
            p = rng.sample([(x, y) for x in range(w + 1) for y in range(h + 1)], 2 * T)
            b = make(p[:T], p[T:], n, w, h)
            s = z3.SolverFor("QF_BV")
            s.set("timeout", 2000)
            s.add(*build_problem(b, "sa9")[1])
            ref = str(s.check())
            if ref == "unknown":
                continue
            for r in (solve(b), run_prep.run(b)):
                self.assertEqual(r["result"], ref, seed)
                self.assertIsNot(r["verify_ok"], False)
            seen[ref] += 1
        self.assertGreater(min(seen.values()), 10, seen)


if __name__ == "__main__":
    unittest.main()
