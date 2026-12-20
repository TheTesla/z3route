"""Tests for the branched trace model and its exact verifier."""
import os
import tempfile
import unittest

import branch_model as bm
import run_branch as rb


class TestBranchModel(unittest.TestCase):
    def test_smt2_has_shared_junction_and_cross_net_pairs(self):
        fd, path = tempfile.mkstemp(suffix=".smt2", dir="/tmp")
        os.close(fd)
        try:
            meta = bm.write_smt2(path, n_seg=2)
            txt = open(path).read()
            self.assertEqual(meta["n_branches"], 5)
            self.assertEqual(meta["n_nets"], 2)
            self.assertEqual(meta["n_collision_constraints"], 24)
            # N1 has three branches; their starts are tied to branch 0.
            self.assertIn("(= x_b01_00 x_b00_00)", txt)
            self.assertIn("(= y_b01_00 y_b00_00)", txt)
            self.assertIn("(= x_b02_00 x_b00_00)", txt)
        finally:
            os.unlink(path)

    def _meta(self, nets):
        brs = [{"net": n, "pad": p} for n, p in nets]
        return {"branches": brs, "n_seg": 1, "n_points": 2,
                "board": {"xlim": (0, 20), "ylim": (0, 20)},
                "nets": [(n, [p]) for n, p in nets]}

    def test_same_net_touching_junction_is_allowed(self):
        meta = self._meta([("N1", (10, 10)), ("N1", (5, 20))])
        pts = [[(5, 10), (10, 10)], [(5, 10), (5, 20)]]
        drls = [([2], [5]), ([0], [10])]
        self.assertEqual(rb.verify(meta, pts, drls), [])

    def test_junction_mismatch_is_rejected(self):
        meta = self._meta([("N1", (10, 10)), ("N1", (5, 20))])
        pts = [[(5, 10), (10, 10)], [(4, 10), (5, 20)]]
        drls = [([2], [5]), ([1], [5])]
        probs = rb.verify(meta, pts, drls)
        self.assertTrue(any("junction" in p for p in probs), probs)

    def test_cross_net_crossing_is_rejected(self):
        meta = self._meta([("N1", (10, 10)), ("N2", (5, 20))])
        pts = [[(0, 10), (10, 10)], [(5, 0), (5, 20)]]
        drls = [([2], [10]), ([0], [20])]
        probs = rb.verify(meta, pts, drls)
        self.assertTrue(any("cross_net_collisions=1" == p for p in probs), probs)

    def test_lazy_writer_omits_collision_constraints(self):
        fd, path = tempfile.mkstemp(suffix=".smt2", dir="/tmp")
        os.close(fd)
        try:
            meta = bm.write_smt2(path, n_seg=2, lazy=True)
            txt = open(path).read()
            self.assertTrue(meta["lazy"])
            self.assertEqual(meta["n_collision_constraints"], 0)
            self.assertNotIn("(bvslt s", txt)
            # interval bounds are materialized as declared vars + equalities
            self.assertIn("(declare-fun s0_0_0lo () (_ BitVec 9))", txt)
            self.assertIn("(assert (= s0_0_0lo", txt)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
