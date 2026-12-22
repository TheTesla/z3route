"""Styles derived from routed KiCad boards; weighted length optimization."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

from shapely.geometry import LineString
from shapely.ops import polygonize, unary_union

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kicad_io as kio
import kicad_route as kr
import kicad_variants as kv

EX = os.path.join(HERE, "..", "examples", "kicad")


class Variants(unittest.TestCase):
    def test_partition(self):
        b = kio.load(f"{EX}/opamp_noplane_routed.kicad_pcb")
        area = max(polygonize(unary_union([LineString(e) for e in b.edges])), key=lambda p: p.area)
        L = kv.Layer(b, "F.Cu", area)
        chains, left = L.straighten(L.borders())
        reg = L.regions(chains)
        self.assertNotIsInstance(reg, str, reg)
        self.assertAlmostEqual(sum(g.area for _, g in reg), area.area, 3)
        zones = L.copper(reg)
        self.assertEqual(L.verify(zones)[0], [])
        # the checker notices copper that is too wide
        grown = [(n, g.buffer(0.1)) for n, g in zones]
        self.assertTrue(L.verify(grown)[0])

    def test_all_styles(self):
        with tempfile.TemporaryDirectory() as t:
            r = subprocess.run([sys.executable, HERE + "/kicad_variants.py", f"{EX}/airbag/airbag.kicad_pcb", "--out", t + "/v"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            v = json.load(open(t + "/v.json"))["variants"]
            self.assertEqual({k for k in v if v[k]["verify_ok"]}, set(kv.TITLE))
            for n in ("iso", "arc"):                         # written files load and keep all pads
                self.assertEqual(sum(i.kind == "pad" for i in kio.load(f"{t}/v_{n}.kicad_pcb").items), sum(i.kind == "pad" for i in kio.load(f"{EX}/airbag/airbag.kicad_pcb").items))


class Weights(unittest.TestCase):
    def test_cost(self):
        b = kio.load(f"{EX}/airbag/airbag_ungeroutet.kicad_pcb")
        c = kr.Cost(b, {"via_mm": 2, "classes": {"Power": 4}, "nets": {"OSC*": 10}, "max_mm": {"WDI": 5}})
        t = lambda n: kio.Item("track", n, frozenset(["F.Cu"]), [(0, 0), (6, 0)], 0.1)
        v = lambda n: kio.Item("via", n, frozenset(b.copper), [(0, 0)], 0.3)
        self.assertEqual(c.net("VIN", [t("VIN")]), 24)
        self.assertEqual(c.net("OSC1", [t("OSC1"), v("OSC1")]), 80)
        self.assertEqual(c.net("WDI", [t("WDI")]), 106)

    def test_optimize_keeps_board_valid(self):
        with tempfile.TemporaryDirectory() as t:
            json.dump({"nets": {"OUT": 10}}, open(t + "/w.json", "w"))
            subprocess.run([sys.executable, HERE + "/kicad_route.py", f"{EX}/opamp.kicad_pcb", "--jobs", "4", "--optimize", "4", "--weights", t + "/w.json", "--out", t + "/o"],
                           check=True, capture_output=True)
            r = json.load(open(t + "/o.json"))
            self.assertEqual((r["result"], r["verify_ok"]), ("sat", True))
            self.assertLessEqual(r["cost"], r["cost_first"])
            self.assertLessEqual(r["cost_bound"], r["cost"])


if __name__ == "__main__":
    unittest.main()
