"""Tests for the null-segment monotonicity used by run_deepening.py."""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_custom_cnf import make_board, verify, inter, DIRS
from run_deepening import pad, recover_drl


def random_trace(rng, m, size=60):
    while True:
        p, dr, pts = (rng.randint(0, size), rng.randint(0, size)), rng.randrange(8), []
        pts.append(p)
        for _ in range(m - 1):
            l = rng.choice([0, 1, -1]) * rng.randint(1, 25)
            p = (p[0] + DIRS[dr][0] * abs(l), p[1] + DIRS[dr][1] * abs(l))
            pts.append(p)
            dr = (dr + (l > 0) - (l < 0)) & 7
        if all(0 <= c <= size for q in pts for c in q):
            return pts


def crossings(A, B):
    return any(inter(A[i], A[i + 1], B[j], B[j + 1])
               for i in range(len(A) - 1) for j in range(len(B) - 1))


class DeepeningTest(unittest.TestCase):
    def test_padding_preserves_validity(self):
        """Padded pairs are valid at n exactly when the originals are."""
        rng = random.Random(1)
        seen = {True: 0, False: 0}
        for _ in range(10000):
            A, B = (random_trace(rng, rng.randint(2, 6)) for _ in range(2))
            n = rng.randint(6, 10)
            PA, PB = pad(A, n), pad(B, n)
            b = make_board("shuffle", 3, n)
            b.T, b.xlim, b.ylim = 2, (0, 60), (0, 60)
            b.starts, b.ends = [A[0], B[0]], [A[-1], B[-1]]
            drls = [recover_drl(PA), recover_drl(PB)]
            self.assertNotIn(None, drls)
            free = not crossings(A, B)
            self.assertEqual(verify(b, [PA, PB], drls) == [], free)
            seen[free] += 1
        self.assertGreater(min(seen.values()), 500)

    def test_recover_rejects_illegal_bends(self):
        self.assertIsNone(recover_drl([(0, 0), (5, 0), (5, 5)]))   # 90 degrees
        self.assertIsNone(recover_drl([(0, 0), (5, 0), (9, 0)]))   # no turn
        self.assertIsNone(recover_drl([(0, 0), (5, 3)]))           # off 45 grid
        self.assertIsNotNone(recover_drl([(0, 0), (5, 0), (9, 4)]))


if __name__ == "__main__":
    unittest.main()
