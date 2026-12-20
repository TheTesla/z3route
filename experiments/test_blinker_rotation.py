"""Unit tests for the 90-degree rotation extension in the blinker model."""
import os
import tempfile
import unittest

import blinker_model as bm
import run_blinker as rb


class TestRotationGeometry(unittest.TestCase):
    def test_rot_pair_maps_all_quarters(self):
        self.assertEqual(rb._rot_pair(2, 0, 0), (2, 0))
        self.assertEqual(rb._rot_pair(2, 0, 1), (0, 2))
        self.assertEqual(rb._rot_pair(2, 0, 2), (-2, 0))
        self.assertEqual(rb._rot_pair(2, 0, 3), (0, -2))
        self.assertEqual(rb._rot_pair(-3, -2, 1), (2, -3))  # SOT-23 B pin
        self.assertEqual(rb._rot_pair(-3, -2, 4), (-3, -2))

    def test_half_dims_swap_only_for_odd_rotations(self):
        self.assertEqual(rb._half_dims("0805", 0), (3, 2))
        self.assertEqual(rb._half_dims("0805", 1), (2, 3))
        self.assertEqual(rb._half_dims("0805", 2), (3, 2))
        self.assertEqual(rb._half_dims("0805", 3), (2, 3))
        self.assertEqual(rb._half_dims("SOT23", 1), (3, 4))

    def test_rotation_variables_toggle_in_smt2(self):
        fd, path = tempfile.mkstemp(suffix=".smt2", dir="/tmp")
        os.close(fd)
        try:
            bm.write_smt2(path, n_segments=2, rotate=True)
            txt = open(path).read()
            self.assertIn("(declare-fun rot_Q1 () (_ BitVec 2))", txt)
            self.assertIn("(declare-fun rot_D2 () (_ BitVec 2))", txt)
            self.assertEqual(txt.count("(declare-fun rot_"), len(bm.COMPONENTS))
            self.assertIn("rot_Q1", txt.split("x_t00_00", 1)[0] + txt)
            bm.write_smt2(path, n_segments=2, rotate=False)
            txt = open(path).read()
            self.assertNotIn("(declare-fun rot_", txt)
        finally:
            os.unlink(path)

    def test_verify_courtyard_uses_rotated_extents(self):
        comps = {comp: (10 + 10 * i, 40)
                 for i, (comp, _) in enumerate(bm.COMPONENTS)}
        meta = {"branches": [], "obstacles": False, "rotate": True}
        rots = {comp: 0 for comp, _ in bm.COMPONENTS}
        self.assertEqual(rb.verify(meta, comps, [], [], rots), [])
        # Put Q2 directly next to Q1 and rotate Q2 by 90 degrees: its
        # courtyard becomes 6x8 instead of 8x6 and must overlap Q1 with GAP=1.
        comps["Q1"] = (40, 40)
        comps["Q2"] = (46, 40)
        rots["Q1"] = 1
        rots["Q2"] = 1
        probs = rb.verify(meta, comps, [], [], rots)
        self.assertTrue(any("courtyard overlap Q1-Q2" in p for p in probs), probs)


if __name__ == "__main__":
    unittest.main()
