"""Does the translation to the grid keep every distance?  Checked with exact geometry."""
import math
import json
import subprocess
import os
import random
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kicad_exact as ke
from shapely.geometry import MultiPoint, Point
from test_exact_layers import octagon


def poly(x0, y0, x1, y1, c):
    return MultiPoint([(x0 + c, y0), (x1 - c, y0), (x1, y0 + c), (x1, y1 - c), (x1 - c, y1), (x0 + c, y1), (x0, y1 - c), (x0, y0 + c)]).convex_hull


def strip(text):
    """The board without tracks and vias."""
    out, depth, start, quoted, k = [], 0, 0, False, 0
    while k < len(text):
        c = text[k]
        if c == '"' and text[k - 1] != "\\":
            quoted = not quoted
        elif not quoted and c == "(":
            depth += 1
            if depth == 2:
                out.append(text[start:k])
                start = k
        elif not quoted and c == ")":
            depth -= 1
            if depth == 1:
                e = text[start:k + 1]
                if e[1:].split(None, 1)[0] not in ("segment", "via", "arc"):
                    out.append(e)
                start = k + 1
        k += 1
    return "".join(out) + text[start:]


class Exact(unittest.TestCase):
    def test_blocks_keep_the_distance(self):
        free = tight = 0
        for seed in range(6000):
            rng = random.Random(seed)
            g, need = rng.choice((0.25, 0.5, 0.635, 1.0)), rng.uniform(0.05, 1.5)
            a, b = ke.shape_of(need, g)
            pts = [(rng.uniform(0, 3), rng.uniform(0, 3)) for _ in range(rng.choice((1, 2, 4)))]
            dist = rng.uniform(0.05, 2.5)
            wall, real = poly(*ke.block(pts, dist, a, b, g)), MultiPoint(pts).convex_hull
            for _ in range(12):
                x, y = rng.randint(-8, 20), rng.randint(-8, 20)
                far = real.distance(Point(x * g, y * g))
                if not wall.intersects(MultiPoint(octagon(x, y, a, b)).convex_hull):
                    free += 1
                    self.assertGreaterEqual(far, dist - 1e-6, (seed, x, y))
                elif far > dist + 2 * g:
                    tight += 1
        self.assertGreater(free, 20000)
        self.assertLess(tight, 0.02 * free)                  # not wastefully cautious

    def test_shapes_keep_the_distance(self):
        for seed in range(3000):
            rng = random.Random(seed)
            g, p, q = rng.choice((0.25, 0.5, 0.635)), rng.uniform(0.05, 1.2), rng.uniform(0.05, 1.2)
            s, t = ke.shape_of(p, g), ke.shape_of(q, g)
            for _ in range(10):
                x, y = rng.randint(-9, 9), rng.randint(-9, 9)
                if not MultiPoint(octagon(0, 0, *s)).convex_hull.intersects(MultiPoint(octagon(x, y, *t)).convex_hull):
                    self.assertGreaterEqual(math.hypot(x, y) * g, p + q - 1e-9, (seed, x, y))

    def test_real_boards(self):
        """Open hardware boards without their tracks: every layout passes the independent design rule check."""
        here = os.path.dirname(os.path.abspath(__file__))
        for name, g in (("ecc83-pp", 0.635), ("ecc83-pp_v2", 0.635), ("sonde_xilinx", 0.635)):
            with open(os.path.join(here, "..", "examples", "kicad", "oshw", name + ".kicad_pcb"), encoding="utf-8") as f:
                text = f.read()
            with tempfile.TemporaryDirectory() as t:
                shutil.copy(os.path.join(here, "..", "examples", "kicad", "oshw", name + ".kicad_pro"), t + "/b.kicad_pro")
                with open(t + "/b.kicad_pcb", "w", encoding="utf-8") as f:
                    f.write(strip(text))
                r = ke.solve(t + "/b.kicad_pcb", ["F.Cu", "B.Cu"], g, 7, 1, limit=60)
                self.assertEqual((r["result"], r.get("verify_ok")), ("sat", True), (name, r.get("problems")))
                with open(t + "/b.kicad_pcb", "w", encoding="utf-8") as f:
                    f.write(r["text"])
                with self.assertRaises(ke.NotPossible):      # a routed board is refused, not misread
                    ke.solve(t + "/b.kicad_pcb", ["F.Cu", "B.Cu"], g, 7, 1)

    def test_race_of_grids(self):
        """One layer: the coarse grid is hopeless, the fine one is quick and must not wait for it."""
        here = os.path.dirname(os.path.abspath(__file__))
        src = os.path.join(here, "..", "examples", "kicad", "oshw", "ecc83-pp_v2")
        with tempfile.TemporaryDirectory() as t:
            shutil.copy(src + ".kicad_pro", t + "/b.kicad_pro")
            with open(src + ".kicad_pcb", encoding="utf-8") as f, open(t + "/b.kicad_pcb", "w", encoding="utf-8") as g:
                g.write(strip(f.read()))
            def run(*args):
                subprocess.run([sys.executable, os.path.join(here, "kicad_exact.py"), t + "/b.kicad_pcb", "--layers", "B.Cu", "--out", t + "/o", *args], check=True, capture_output=True, timeout=400)
                with open(t + "/o.json") as f:
                    return json.load(f)
            r = run("--grid", "0.635,0.15875", "--timeout", "300", "--jobs", "2")
            self.assertEqual((r["result"], r["grid_mm"], r["verify_ok"]), ("sat", 0.15875, True))
            self.assertEqual([x["result"] for x in r["tried"]], ["stopped", "sat"])
            for jobs in "12":                                # all answers in the order of the grids, however many at once
                r = run("--grid", "0.635,0.05,0.5", "--segments", "1", "--timeout", "60", "--jobs", jobs)
                self.assertEqual([(x["grid_mm"], x["result"]) for x in r["tried"]][1], (0.05, "not applicable"))
                self.assertEqual(r["tried"][0]["result"], "unsat")


if __name__ == "__main__":
    unittest.main()
