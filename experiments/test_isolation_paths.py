"""Path reduction vs. the independent label/distance model on random boards."""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolation_45_proto as iso
import isolation_paths as ip


class IsolationPathsTest(unittest.TestCase):
    def test_same_answer_as_distance_model(self):
        rng, seen = random.Random(3), {"sat": 0, "unsat": 0}
        for _ in range(60):
            W, H, T = rng.randint(3, 5), rng.randint(3, 4), rng.randint(2, 3)
            cells = rng.sample([(x, y) for x in range(W) for y in range(H)], 2 * T)
            pads = {t: cells[2 * t:2 * t + 2] for t in range(T)}
            st, labels, _, _ = ip.solve(W, H, T, pads)
            old = iso.solve_case(W, H, T, pads, backend="bitwuzla", timeout=20)[0]["result"]
            self.assertEqual(st, old, (W, H, pads))
            if labels:
                self.assertEqual(ip.verify(W, H, T, pads, labels, False), [])
            seen[st] += 1
        self.assertGreater(min(seen.values()), 5, seen)

    def test_clearance_has_no_point_contacts(self):
        pads = {0: [(1, 1), (7, 1)], 1: [(1, 4), (7, 4)]}
        st, labels, _, _ = ip.solve(9, 6, 2, pads, clearance=True)
        self.assertEqual(st, "sat")
        self.assertEqual(ip.verify(9, 6, 2, pads, labels, True), [])
        # crossing connections on the border of the board are impossible
        pads = {0: [(0, 0), (4, 4)], 1: [(4, 0), (0, 4)]}
        self.assertEqual(ip.solve(5, 5, 2, pads)[0], "unsat")


if __name__ == "__main__":
    unittest.main()
