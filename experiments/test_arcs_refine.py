"""Arc hulls enclose the true arc; refined polygons pass the full verifier."""
import math
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_arcs as ra
import run_poly_netwise as rp
from run_custom_cnf import DIRS


class ArcTest(unittest.TestCase):
    def test_corner_geometry(self):
        for d in range(8):
            for turn, t, s in ra.corner_shapes(d, 3):
                pts, R = ra.arc((0, 0), d, turn, t, s, 0.003)
                u, v = DIRS[d], DIRS[(d + turn) & 7]
                self.assertEqual(pts[-1], (u[0] * t + v[0] * s, u[1] * t + v[1] * s))
                self.assertGreaterEqual(R, 2)
                h = ra.hull(d, turn, t, s)
                for x, y in pts:
                    for (ax, ay), (lo, hi) in zip(ra.AX, h):
                        self.assertTrue(lo - 1e-5 <= x * ax + y * ay <= hi + 1e-5)
                ang = [math.atan2(b[1] - a[1], b[0] - a[0]) for a, b in zip(pts, pts[1:])
                       if math.dist(a, b) > 1e-6]
                for w, z in ((ang[0], u), (ang[-1], v)):      # tangent at both ends
                    self.assertLess(abs((w - math.atan2(z[1], z[0]) + math.pi) % (2 * math.pi) - math.pi), 0.01)

    def test_verify_detects_crossing(self):
        class B:
            starts, ends, xlim, ylim = [(0, 0), (0, 9)], [(9, 9), (9, 0)], (0, 9), (0, 9)
        bad, best = ra.verify(B, [[("line", a, b)] for a, b in zip(B.starts, B.ends)], 1)
        self.assertEqual(best, 0)
        self.assertTrue(bad)


class RefineTest(unittest.TestCase):
    def test_refined_contours_verify(self):
        lay = rp.pr.staggered_layout(2)
        with tempfile.TemporaryDirectory() as tmp:
            sols = {}
            for net in range(2):
                sols[net] = rp.solve_one(lay, net, 8, list(sols.values()), 6, tmp, 30)
                self.assertIsNotNone(sols[net])
        sol = {k.replace("0_", f"{i}_", 1): v for i, s in sols.items() for k, v in s.items()}
        for n in (12, 24):
            fine = rp.refine(lay, 8, n, sol)
            self.assertIsNotNone(fine)
            rep = rp.pr.verify(lay, n, fine)
            self.assertTrue(rep.ok, rep.problems)


if __name__ == "__main__":
    unittest.main()
