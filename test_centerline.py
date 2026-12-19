"""Fast regression tests for the centerline experiments (SA9 + decomposition)."""
import os
import random
import sys
import unittest

import z3

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "experiments"))
import centerline_lib as cl


DIRS = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]


def _orient(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_seg(a, b, p):
    return (min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and
            min(a[1], b[1]) <= p[1] <= max(a[1], b[1]) and
            _orient(a, b, p) == 0)


def _inter(a1, a2, b1, b2):
    o1, o2 = _orient(a1, a2, b1), _orient(a1, a2, b2)
    o3, o4 = _orient(b1, b2, a1), _orient(b1, b2, a2)
    if ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and \
       ((o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0)):
        return True
    if o1 == 0 and _on_seg(a1, a2, b1):
        return True
    if o2 == 0 and _on_seg(a1, a2, b2):
        return True
    if o3 == 0 and _on_seg(b1, b2, a1):
        return True
    if o4 == 0 and _on_seg(b1, b2, a2):
        return True
    return False


def _eval_bool(formula, mapping):
    subs = [(v, z3.BitVecVal(val, v.size())) for v, val in mapping.items()]
    r = z3.simplify(z3.substitute(formula, *subs))
    if z3.is_true(r):
        return True
    if z3.is_false(r):
        return False
    raise AssertionError(f"not concrete: {r}")


class TestCenterline(unittest.TestCase):
    def test_sa9_matches_exact_geometry(self):
        # variable segment A vs fixed segment B, both on the 45-degree lattice
        random.seed(123)
        x0, y0, x1, y1 = [z3.BitVec(n, 8) for n in ("x0", "y0", "x1", "y1")]
        f = None
        mismatches = 0
        N = 1200
        for _ in range(N):
            # random lattice segment A inside a 0..60 board
            ax = random.randint(0, 60); ay = random.randint(0, 60)
            adr = random.randint(0, 7); alabs = random.randint(0, 60)
            dx, dy = DIRS[adr]
            ax1, ay1 = ax + dx * alabs, ay + dy * alabs
            if not (0 <= ax1 <= 70 and 0 <= ay1 <= 70):
                continue
            bx = random.randint(0, 60); by = random.randint(0, 60)
            bdr = random.randint(0, 7); blabs = random.randint(0, 60)
            dx, dy = DIRS[bdr]
            bx1, by1 = bx + dx * blabs, by + dy * blabs
            if not (0 <= bx1 <= 70 and 0 <= by1 <= 70):
                continue
            f = cl.sa9_free_var_vs_fixed((x0, y0), (x1, y1),
                                         (bx, by), (bx1, by1))
            got = _eval_bool(f, {x0: ax, y0: ay, x1: ax1, y1: ay1})
            exact_free = not _inter((ax, ay), (ax1, ay1),
                                    (bx, by), (bx1, by1))
            if got != exact_free:
                mismatches += 1
        self.assertEqual(mismatches, 0, f"{mismatches}/{N} mismatches")

    def test_channels_are_pairwise_disjoint(self):
        for board in (cl.board_bus("b6", T=6, n=16),
                      cl.board_bus("b8", T=8, n=16),
                      cl.board_diagbus("d6", T=6, n=16),
                      cl.board_diagbus("d8", T=8, n=16)):
            bounds = board.channel_bounds
            self.assertEqual(len(bounds), board.T)
            for i in range(len(bounds)):
                self.assertLessEqual(bounds[i][0], bounds[i][1])
            for i in range(1, len(bounds)):
                self.assertLess(bounds[i - 1][1], bounds[i][0],
                                f"{board.name}: channels {i-1},{i} overlap")

    def test_channel_solve_small(self):
        for fam, board in (("bus", cl.board_bus("b6", T=6, n=8)),
                           ("diagbus", cl.board_diagbus("d6", T=6, n=8))):
            traces, cons = cl.build_problem(board, use_channels=True)
            s = z3.Then("simplify", "propagate-values", "solve-eqs",
                        "bit-blast", "aig", "sat").solver()
            s.set("timeout", 30000)
            s.add(*cons)
            self.assertEqual(s.check(), z3.sat, fam)
            polys, drl = cl.extract_model(s.model(), board, traces)
            probs = cl.verify_points(board, polys, drl, check_channels=True)
            self.assertEqual(probs, [], f"{fam}: {probs[:3]}")


if __name__ == "__main__":
    unittest.main()
