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
            with open(t + "/v.json") as f:
                v = json.load(f)["variants"]
            self.assertEqual({k for k in v if v[k]["verify_ok"]}, set(kv.TITLE))
            old = {tuple(sorted(i.pts)) for i in kio.load(f"{EX}/airbag/airbag.kicad_pcb").items if i.kind == "track"}
            new = [tuple(sorted(i.pts)) for i in kio.load(f"{t}/v_arc.kicad_pcb").items if i.kind == "track"]
            self.assertLess(sum(p in old for p in new), len(old))      # the tracks are replaced, not doubled
            self.assertEqual(len(new), len(set(new)))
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
            with open(t + "/w.json", "w") as f:
                json.dump({"nets": {"OUT": 10}}, f)
            subprocess.run([sys.executable, HERE + "/kicad_route.py", f"{EX}/opamp.kicad_pcb", "--jobs", "4", "--optimize", "4", "--weights", t + "/w.json", "--out", t + "/o"],
                           check=True, capture_output=True)
            with open(t + "/o.json") as f:
                r = json.load(f)
            self.assertEqual((r["result"], r["verify_ok"]), ("sat", True))
            self.assertLessEqual(r["cost"], r["cost_first"])
            self.assertLessEqual(r["cost_bound"], r["cost"])


class Engine(unittest.TestCase):
    def route(self, board, *args):
        with tempfile.TemporaryDirectory() as t:
            subprocess.run([sys.executable, HERE + "/board_engine.py", f"{EX}/{board}.kicad_pcb", "--jobs", "2", "--timeout", "60", "--out", t + "/o", *args], check=True, capture_output=True)
            with open(t + "/o.json") as f:
                return json.load(f)

    def test_complete_and_checked(self):
        for b, args in (("opamp_noplane", []), ("airbag/airbag_ungeroutet", []), ("airbag/airbag_2lagen_ungeroutet", ["--use-planes"])):
            r = self.route(b, *args)
            self.assertEqual((r["result"], r["verify_ok"]), ("sat", True), (b, r["problems"]))

    def test_weight_shortens_a_net(self):
        with tempfile.TemporaryDirectory() as t:
            out = []
            for w in (0.1, 50):
                with open(t + "/w.json", "w") as f:
                    json.dump({"nets": {"GND": w}}, f)
                r = self.route("opamp_noplane", "--optimize", "4", "--weights", t + "/w.json")
                self.assertTrue(r["verify_ok"])
                out.append(r["net_mm"]["GND"] + 3 * sum(v[0] == "GND" for v in r["via_list"]))
            self.assertLessEqual(out[1], out[0])


if __name__ == "__main__":
    unittest.main()
