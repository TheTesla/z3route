"""Net-wise search: routes must satisfy the complete general SMT2 formula."""
import os
import sys
import tempfile
import time
import unittest
import multiprocessing as mp

import bitwuzla

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_custom_cnf import make_board, verify
from run_bitwuzla_lazy import pad_asserts, seg_intervals
from run_deepening import pad, recover_drl
from run_netwise import route_one, search
from smt2_writer import write_smt2


def full_formula(board, polys, extra=()):
    """Result of the full SA9 model with every variable fixed to `polys`."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "f.smt2")
        write_smt2(board, path)
        with open(path, "a") as f:
            for nm, pts in zip(board.names, polys):
                drs, ls = recover_drl(pts)
                for j, (x, y) in enumerate(pts):
                    for kind, v, w in (("x", x, 8), ("y", y, 8), ("dr", drs[j], 3), ("l", ls[j], 8)):
                        f.write(f"(assert (= {kind}_{nm}_{j:02d} (_ bv{v % (1 << w)} {w})))\n")
            f.write("\n".join(extra) + "\n")
        p = bitwuzla.Parser(bitwuzla.TermManager(), bitwuzla.Options())
        p.parse(path, parse_only=True, parse_file=True)
        return p.bitwuzla().check_sat()


class NetwiseTest(unittest.TestCase):
    def test_solutions_satisfy_full_model(self):
        for family, T, n in (("shuffle", 3, 8), ("tangle", 4, 8), ("stm32", 30, 8)):
            with self.subTest(family=family):
                q = mp.Queue()
                search(family, T, n, 1, time.time() + 60, q)
                polys = [[tuple(p) for p in t] for t in q.get(timeout=5)["polys"]]
                b = make_board(family, T, n)
                self.assertEqual(full_formula(b, polys), bitwuzla.Result.SAT)
                # --pad-constraints must not exclude valid routings
                self.assertEqual(full_formula(b, polys, pad_asserts(b)), bitwuzla.Result.SAT)

    def test_full_formula_rejects_collision(self):
        b = make_board("crossing", 2, 8)
        polys = [pad([(6, 10), (66, 70), (74, 70)], 8), pad([(6, 70), (66, 10), (74, 10)], 8)]
        self.assertTrue(verify(b, polys, [recover_drl(p) for p in polys]))
        self.assertEqual(full_formula(b, polys), bitwuzla.Result.UNSAT)

    def test_route_one_blocked_by_wall(self):
        b = make_board("crossing", 2, 8)
        wall = [seg_intervals(((40, 0), (40, 80)))]
        self.assertIsNone(route_one(b, 0, wall, 5))
        self.assertIsNotNone(route_one(b, 0, [], 3))


if __name__ == "__main__":
    unittest.main()
