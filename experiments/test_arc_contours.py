"""Rounded contours: tangency, shared boundaries, and the verifiers' teeth."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import arc_contours as ac
import isolation_paths as ip
from shapely.geometry import Polygon


class SampleTest(unittest.TestCase):
    def test_arcs_meeting_mid_edge_stay_simple(self):
        # contour of bus2_s16 that failed through floating-point noise
        lp = [(-2, -3), (-2, 3), (0, 5), (4, 5), (6, 3), (40, 3), (42, 1), (42, -1), (40, -3), (35, -3),
              (31, 1), (22, 1), (20, -1), (20, -3), (18, -5), (0, -5)]
        self.assertTrue(Polygon(ac.sample(lp, {v: 1 for v in lp})).is_valid)

    def test_circle_and_real_self_intersection(self):
        sq = [(0, 0), (4, 0), (4, 4), (0, 4)]
        for lp in (sq, sq[::-1]):
            area = Polygon(ac.sample(lp, {v: 2 for v in lp}, 200)).area
            self.assertAlmostEqual(area, math.pi * 4, places=3)
        bow = [(0, 0), (9, 9), (9, 0), (0, 9)]
        self.assertFalse(Polygon(ac.sample(bow, {v: 1 for v in bow})).is_valid)


class PolyTest(unittest.TestCase):
    def setUp(self):
        self.lay = ac.pr.bus_layout(2, pitch=12)
        self.loops = []
        for net in self.lay.nets:
            xs, ys = [p.x for p in net.pads], [p.y for p in net.pads]
            x0, x1, y0, y1 = min(xs) - 3, max(xs) + 3, min(ys) - 4, max(ys) + 4
            self.loops.append([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])

    def test_round_and_verify(self):
        tan = ac.round_poly(self.lay, self.loops, 0.7, 0.3)
        self.assertGreater(max(tan.values()), 1)
        self.assertEqual(ac.verify_poly(self.lay, self.loops, tan, 0.7, 0.3)[0], [])

    def test_verify_detects_errors(self):
        tan = {}
        self.assertTrue(ac.verify_poly(self.lay, self.loops, tan, 99, 0.3)[0])        # clearance
        self.assertTrue(ac.verify_poly(self.lay, self.loops[::-1], tan, 0.7, 0.3)[0])  # wrong pads


class IsoTest(unittest.TestCase):
    def test_smooth_round_verify(self):
        W, H, T, pads = ip.make_case("shuffle3_45")
        labels = ip.solve(W, H, T, pads)[1]
        for seed in range(5):
            lab = ac.smooth(W, H, T, pads, labels, seed)
            self.assertEqual(ip.verify(W, H, T, pads, lab, False), [])
            loops = ac.iso_loops(W, H, T, lab)
            tan = ac.round_iso(W, H, pads, loops, lab, 0.3)
            self.assertTrue(tan)
            self.assertEqual(ac.verify_iso(W, H, pads, loops, tan, 0.3)[0], [])
        # rounding only one of the two neighbours must show up as a gap/overlap
        v = next(v for v in tan if sum(v in lp for reg in loops for lp in reg) == 2)
        t = next(t for t, reg in enumerate(loops) if any(v in lp for lp in reg))
        i = next(i for i, lp in enumerate(loops[t]) if v in lp)
        lp = loops[t][i]
        loops[t][i] = [(x + 1e-7, y) if (x, y) == v else (x, y) for x, y in lp]
        self.assertTrue(ac.verify_iso(W, H, pads, loops, tan, 0.3)[0])


if __name__ == "__main__":
    unittest.main()
