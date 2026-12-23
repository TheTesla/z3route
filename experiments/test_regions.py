"""region_route.cpp against independent models on random boards."""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import isolation_45_proto as iso
import isolation_paths as ip
import run_regions as rr


def boards(seed, count, size, nets, pads=(2, 2)):
    rng = random.Random(seed)
    for _ in range(count):
        W, H, T = rng.randint(*size), rng.randint(size[0], size[1] - 1), rng.randint(*nets)
        n = [rng.randint(*pads) for _ in range(T)]
        if sum(n) > W * H:
            continue
        c = rng.sample([(x, y) for x in range(W) for y in range(H)], sum(n))
        yield W, H, T, {t: [c.pop() for _ in range(n[t])] for t in range(T)}


class RegionTest(unittest.TestCase):
    def compare(self, cases, clearance, other, at_least=10, only=0):
        seen = {"sat": 0, "unsat": 0, "unknown": 0}
        for W, H, T, pads in cases:
            d, lab = rr.solve(W, H, T, pads, clearance, 5 if only else 30, only=only)
            if only and d["result"] == "unknown":
                seen["unknown"] += 1
                continue
            self.assertEqual(d["result"], other(W, H, T, pads), (W, H, pads))
            if lab:
                self.assertEqual(ip.verify(W, H, T, pads, lab, clearance), [], (W, H, pads))
            seen[d["result"]] += 1
        self.assertGreater(min(seen["sat"], seen["unsat"]), at_least, seen)
        self.assertLess(seen["unknown"], 5, seen)          # one method alone may give up

    def test_same_answer_as_sat_model(self):
        for clearance, size in ((False, (4, 7)), (True, (6, 10))):
            self.compare(boards(1, 100, size, (2, 4)), clearance, lambda W, H, T, p: ip.solve(W, H, T, p, clearance, 30)[0])

    def test_clause_learning_and_sweep_agree(self):
        self.compare(boards(2, 150, (4, 8), (2, 5)), False, lambda W, H, T, p: rr.solve(W, H, T, p, False, 30, only=2)[0]["result"], only=1)

    def test_several_pads_per_net(self):
        self.compare(boards(3, 50, (3, 5), (2, 3), (2, 3)), False, lambda W, H, T, p: iso.solve_case(W, H, T, p, backend="bitwuzla", timeout=30)[0]["result"], 5)

    def test_sweep_solutions_are_valid(self):
        for W, H, T, pads in boards(4, 60, (5, 8), (2, 4)):
            lab = rr.solve(W, H, T, pads, False, 30, only=2)[1]
            if lab:
                self.assertEqual(ip.verify(W, H, T, pads, lab, False), [], (W, H, pads))


if __name__ == "__main__":
    unittest.main()
