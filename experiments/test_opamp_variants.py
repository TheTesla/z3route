"""Variants of the op-amp board: arcs, partition checks, copper checks."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import opamp_variants as ov
from shapely.geometry import LineString, box
from shapely.ops import unary_union


class VariantTest(unittest.TestCase):
    isl = [("A", LineString([(10, 10), (60, 10), (80, 30)]).buffer(0.5)), ("B", LineString([(10, 13), (55, 13)]).buffer(0.5)),
           ("GND", box(20, 40, 24, 44)), ("GND", box(30, 40, 34, 44))]

    def test_arc_is_tangent(self):
        for q, sg in (((4, 4), 1), ((4, -4), -1)):
            pts = ov.sample_path([("arc", (0, 0), q, 4, sg)], 64)
            c = (0, 4 * sg)
            self.assertTrue(all(abs(math.dist(p, c) - 4) < 1e-9 for p in pts))
            self.assertLess(abs(pts[1][1]), 0.01)            # starts along +x

    def test_partition_and_copper(self):
        labels, fixed = ov.partition(self.isl)
        isl, labels = ov.merge_same_net(self.isl, labels)
        self.assertEqual([n for n, _ in isl], ["A", "B", "GND"])
        regions = [ov.ac.shape(lp, {}) for lp in ov.ac.iso_loops(ov.W, ov.H, len(isl), labels)]
        self.assertEqual(ov.verify_regions(regions, isl), [])
        self.assertTrue(ov.verify_regions(regions[:-1] + [regions[-1].buffer(-0.1)], isl))      # gap
        cop = ov.copper_from(regions, isl, ov.GROW)
        self.assertEqual(ov.verify_copper(cop, isl)[0], [])
        cop, used = ov.round_copper(cop, isl)
        self.assertGreater(max(used), 0)
        self.assertEqual(ov.verify_copper(cop, isl)[0], [])
        self.assertTrue(ov.verify_copper([cop[0].buffer(1)] + cop[1:], isl)[0])               # clearance
        self.assertTrue(ov.verify_copper([unary_union([cop[0], box(100, 80, 104, 84)])] + cop[1:], isl)[0])   # floating
        self.assertTrue(ov.verify_copper([box(10, 9.5, 20, 10.5)] + cop[1:], isl)[0])           # copper lost


if __name__ == "__main__":
    unittest.main()
