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

    def test_tracks_on_a_plane_layer(self):
        """ecc83-pp has tracks inside the ground plane of the back layer; they stay what they are."""
        for name in ("arc", "iso"):
            with tempfile.TemporaryDirectory() as t:
                r = subprocess.run([sys.executable, HERE + "/kicad_variants.py", f"{EX}/oshw/ecc83-pp_v2.kicad_pcb", "--only", name, "--out", t + "/v"], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertTrue(json.loads(r.stdout.splitlines()[-1].split(" ", 1)[1])["verify_ok"])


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


class EngineSpecialCases(unittest.TestCase):
    """Situations of real boards, built small."""
    HEAD = """(kicad_pcb (version 20221018) (generator test) (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (44 "Edge.Cuts" user))
 (net 0 "") (net 1 "VCC") (net 2 "A") (net 3 "GND")
 (gr_rect (start 0 0) (end 20 14) (stroke (width 0.1) (type solid)) (fill none) (layer "Edge.Cuts"))
"""

    def route(self, body, classes, patterns, *args):
        pro = {"board": {"design_settings": {"rules": {"min_track_width": 0.15, "min_copper_edge_clearance": 0.3}}},
               "net_settings": {"classes": classes, "netclass_patterns": patterns}}
        with tempfile.TemporaryDirectory() as t:
            with open(t + "/b.kicad_pcb", "w") as f:
                f.write(self.HEAD + body + ")")
            with open(t + "/b.kicad_pro", "w") as f:
                json.dump(pro, f)
            r = subprocess.run([sys.executable, HERE + "/board_engine.py", t + "/b.kicad_pcb", "--jobs", "1", "--timeout", "20", "--out", t + "/o", *args], capture_output=True, text=True)
            with open(t + "/o.json") as f:
                return json.load(f), r.stderr

    @staticmethod
    def pad(ref, x, y, net, name, size="0.3 1.5", layer="F.Cu"):
        return f'(footprint "t" (layer "{layer}") (at {x} {y}) (property "Reference" "{ref}") (pad "1" smd rect (at 0 0) (size {size}) (layers "{layer}") (net {net} "{name}")))\n'

    def test_wide_track_is_narrowed_between_fine_pads(self):
        c = {"clearance": 0.15, "via_diameter": 0.6, "via_drill": 0.3}
        body = "".join(self.pad(f"U{k}", round(5.1 + 0.45 * k, 2), 5, 1 if k == 2 else 0, "VCC" if k == 2 else "") for k in range(5)) + self.pad("R1", 15, 10, 1, "VCC", "1 1")
        r, _ = self.route(body, [{"name": "Default", "track_width": 0.2, **c}, {"name": "P", "track_width": 0.4, **c}], [{"netclass": "P", "pattern": "VCC"}])
        self.assertEqual((r["result"], r["verify_ok"], r["narrow"]), ("sat", True, {"VCC": 0.2}))

    def test_islands_of_a_cut_plane_are_joined(self):
        zone = '(zone (net 3) (net_name "GND") (layer "B.Cu") (connect_pads (clearance 0.2)) (min_thickness 0.2) (polygon (pts (xy 0 0) (xy 20 0) (xy 20 14) (xy 0 14))))'
        wall = '(segment (start 10 0.5) (end 10 13.5) (width 0.2) (layer "B.Cu") (net 2))\n'
        body = self.pad("C1", 4, 7, 3, "GND", "1 1") + self.pad("C2", 16, 7, 3, "GND", "1 1") + wall + zone
        r, err = self.route(body, [{"name": "Default", "track_width": 0.2, "clearance": 0.2, "via_diameter": 0.6, "via_drill": 0.3}], [], "--use-planes")
        self.assertEqual((r["result"], r["verify_ok"]), ("sat", True), r["problems"])
        self.assertIn("plane islands joined: GND", err)

    def test_thermal_relief_cuts_a_narrow_neck(self):
        """The ring around an own pad may be what separates a plane."""
        sys.path.insert(0, HERE)
        import kicad_io as kio
        import kicad_route as kr
        wall = "".join(f'(segment (start 10 {a}) (end 10 {b}) (width 0.2) (layer "B.Cu") (net 2))\n' for a, b in ((0.5, 6), (8, 13.5)))
        pads = self.pad("C1", 4, 7, 3, "GND", "1 1", "B.Cu") + self.pad("C2", 16, 7, 3, "GND", "1 1", "B.Cu") + self.pad("C3", 10, 7, 3, "GND", "0.6 0.6", "B.Cu")
        pieces = {}
        for mode in ("yes", ""):
            zone = f'(zone (net 3) (net_name "GND") (layer "B.Cu") (connect_pads {mode} (clearance 0.2)) (min_thickness 0.2) (fill yes (thermal_gap 0.5) (thermal_bridge_width 0.3)) (polygon (pts (xy 0 0) (xy 20 0) (xy 20 14) (xy 0 14))))'
            with tempfile.TemporaryDirectory() as t:
                with open(t + "/b.kicad_pcb", "w") as f:
                    f.write(self.HEAD + pads + wall + zone + ")")
                b = kio.load(t + "/b.kicad_pcb")
            pieces[mode] = (len(kr.fills(b, b.items, "GND")), len(kr.components([i for i in b.items if i.net == "GND"], (), kr.fills(b, b.items, "GND"))))
        # solid: one island through the gap; relief: two islands, joined by the bridges of C3
        self.assertEqual(pieces, {"yes": (1, 1), "": (2, 1)})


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
