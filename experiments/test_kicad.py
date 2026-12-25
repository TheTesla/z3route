"""KiCad import/export, net-class rules, and the router's DRC."""
import json
import math
import os
import random
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kicad_io as kio
import kicad_route as kr
import opamp_board as ob

HEAD = """(kicad_pcb (version 20221018) (generator test) (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (44 "Edge.Cuts" user))
 (net 0 "") (net 1 "A") (net 2 "VCC") (net 3 "x[1]")
 (gr_rect (start 0 0) (end 20 10) (stroke (width 0.1) (type solid)) (fill none) (layer "Edge.Cuts"))
"""


def pad(ref, x, y, net, ang=0, shape="smd rect", size="1 0.5", extra='(layers "F.Cu")'):
    return (f'(footprint "t" (layer "F.Cu") (at {x} {y} {ang}) (property "Reference" "{ref}") '
            f'(pad "1" {shape} (at 1 0 {ang}) (size {size}) {extra} {net}))\n')


def load(body, pro=None):
    with tempfile.TemporaryDirectory() as d:
        with open(d + "/b.kicad_pcb", "w") as f:
            f.write(HEAD + body + ")")
        if pro:
            with open(d + "/b.kicad_pro", "w") as f:
                json.dump(pro, f)
        return kio.load(d + "/b.kicad_pcb")


PRO = {"board": {"design_settings": {"rules": {"min_clearance": 0.1, "min_track_width": 0.3, "min_copper_edge_clearance": 0.4}}},
       "net_settings": {"classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.25, "via_diameter": 0.6, "via_drill": 0.3},
                                    {"name": "Power", "clearance": 0.35, "track_width": 0.8}],
                        "netclass_patterns": [{"netclass": "Power", "pattern": "V*"}],
                        "netclass_assignments": {"x[1]": "Power"}}}


class IoTest(unittest.TestCase):
    def test_rotated_pad(self):
        b = load(pad("R1", 5, 5, '(net 1 "A")', 90))
        p = b.items[0]
        self.assertAlmostEqual(p.centre[0], 5)           # KiCad: 90 deg turns +x to -y (up)
        self.assertAlmostEqual(p.centre[1], 4)
        w, h = (hi - lo for lo, hi in kr.iv_points(p.pts)[:2])
        self.assertAlmostEqual(w, 0.5)
        self.assertAlmostEqual(h, 1)

    def test_rules(self):
        b = load(pad("R1", 5, 5, '(net 1 "A")'), PRO)
        self.assertEqual(b.rules.of("A")["width"], 0.3)               # board minimum wins
        self.assertEqual(b.rules.of("VCC")["clearance"], 0.35)        # by pattern
        self.assertEqual(b.rules.of("VCC")["via"], 0.6)               # inherited from Default
        self.assertEqual(b.rules.of("x[1]")["class"], "Power")        # literal name, not a pattern

    def test_round_trip(self):
        b = load(pad("R1", 5, 5, '(net 1 "A")'))
        with tempfile.TemporaryDirectory() as d:
            with open(d + "/o.kicad_pcb", "w") as f:
                f.write(kio.add_routes(b, [("A", "F.Cu", (6, 5), (8, 5), 0.25)], [("A", (8, 5), 0.6, 0.3)],
                                       [("A", "B.Cu", (8, 5), (9, 6), (8, 7), 0.25)]))
            c = kio.load(d + "/o.kicad_pcb")
        self.assertEqual([i.kind for i in c.items].count("via"), 1)
        self.assertEqual({i.net for i in c.items}, {"A"})
        self.assertLess(max(p[0] for i in c.items if "B.Cu" in i.layers and i.kind == "track" for p in i.pts), 9.001)
        self.assertEqual(c.text.count("(segment"), 1)


class ImportTest(unittest.TestCase):
    """Found on real boards: KiCad saw errors that the own check missed."""

    def test_copper_text_is_an_obstacle(self):
        text = '(gr_text "1=>>" (at 10 5 {}) (layer "F.Cu") (effects (font (size 1 1) (thickness 0.2))))'
        for ang, size in ((0, (5.0, 2.0)), (90, (2.0, 5.0))):
            it = [i for i in load(text.format(ang)).items if i.name == "text"][0]
            for k in (0, 1):
                v = [p[k] for p in it.pts]
                self.assertAlmostEqual((min(v) + max(v)) / 2, (10, 5)[k], 6)
                self.assertAlmostEqual(max(v) - min(v), size[k], 6)
        self.assertFalse([i for i in load(text.format(0).replace("F.Cu", "F.SilkS")).items])
        two = [i for i in load(text.format(0).replace("1=>>", "1=>>\\nab")).items if i.name == "text"][0]      # line break as in the file
        v = [[p[k] for p in two.pts] for k in (0, 1)]
        self.assertAlmostEqual(max(v[0]) - min(v[0]), 5.0, 6)
        self.assertAlmostEqual(max(v[1]) - min(v[1]), 3.7, 6)

    def test_plated_pad_named_on_one_side_blocks_all_layers(self):
        p = '(footprint "S" (layer "B.Cu") (at 10 5) (property "Reference" "S1" (at 0 0)) (pad "1" thru_hole circle (at 0 0) (size 4 4) (drill 1) (layers "B.Cu") (net 1 "A")))'
        at = {l: i for i in load(p).items for l in i.layers}
        self.assertEqual((at["F.Cu"].r, at["F.Cu"].net, at["B.Cu"].net), (2.0, "", "A"))

    def test_rule_area_that_allows_tracks(self):
        z = '(zone (net 0) (net_name "") (layers "F.Cu") (keepout (tracks {0}) (vias {0}) (pads allowed)) (polygon (pts (xy 1 1) (xy 9 1) (xy 9 9))))'
        self.assertEqual([len(load(z.format(w)).items) for w in ("allowed", "not_allowed")], [0, 1])

    def test_arc_ends_are_exact(self):
        s, m, e = (0.1, 0.2), (1.3, 0.7), (1.9, 2.1)
        pts = kio.arc_points(s, m, e)
        self.assertEqual((pts[0], pts[-1]), (s, e))

    def test_cut_plane_is_noticed(self):
        zone = '(zone (net 1) (net_name "A") (layer "F.Cu") (connect_pads (clearance 0.2)) (min_thickness 0.2) (polygon (pts (xy 0 0) (xy 20 0) (xy 20 10) (xy 0 10))))'
        b = load(pad("R1", 3, 5, '(net 1 "A")') + pad("R2", 15, 5, '(net 1 "A")') + zone)
        wall = lambda y: kio.Item("track", "VCC", frozenset(["F.Cu"]), [(10, 0.7), (10, y)], 0.1)
        pieces = lambda new: [p for p in kr.check(b, new)[0] if p.startswith("A:")]
        self.assertEqual(pieces([]), [])
        self.assertEqual(pieces([wall(6)]), [])              # the copper flows around the end
        self.assertEqual(pieces([wall(9.3)]), ["A: 2 pieces"])


class CheckTest(unittest.TestCase):
    body = pad("R1", 2, 5, '(net 1 "A")') + pad("R2", 12, 5, '(net 1 "A")') + pad("R3", 7, 5, '(net 2 "VCC")')

    def item(self, p, q, net="A", w=0.3):
        return kio.Item("track", net, frozenset(["F.Cu"]), [p, q], w / 2)

    def test_detects(self):
        b = load(self.body, PRO)
        bad = lambda its: " ".join(kr.check(b, its)[0])
        self.assertIn("2 pieces", bad([]))
        self.assertIn("A/VCC", bad([self.item((3, 5), (13, 5))]))
        ok = [self.item(p, q) for p, q in (((3, 5), (5, 7)), ((5, 7), (11, 7)), ((11, 7), (13, 5)))]
        self.assertEqual(bad(ok), "")
        near = [self.item(p, q) for p, q in (((3, 5), (4, 5.7)), ((4, 5.7), (12, 5.7)), ((12, 5.7), (13, 5)))]
        self.assertIn("0.300 < 0.35", bad(near))                    # VCC class clearance applies
        self.assertIn("edge", bad(ok + [self.item((5, 7), (5, 9.7))]))
        self.assertIn("too small", bad([self.item((3, 5), (4, 5), w=0.2)]))
        via = kio.Item("via", "A", frozenset(b.copper), [(3, 5)], 0.3, "via", drill=0.3, centre=(3, 5))
        self.assertIn("via in pad", bad([via]))


class RouterTest(unittest.TestCase):
    def test_wall_forces_vias_and_lazy_equals_eager(self):
        wall = '(segment (start 10 0.5) (end 10 9.5) (width 0.3) (layer "F.Cu") (net 2))\n'
        body = pad("R1", 2, 5, '(net 1 "A")') + pad("R2", 14, 5, '(net 1 "A")') + wall
        b = load(body, PRO)
        got, _ = kr.Router(b, 0.25, ["F.Cu", "B.Cu"], 5000, 6).route_net("A", {}, random.Random(1))
        self.assertEqual(sum(i.kind == "via" for i in got), 2)
        self.assertEqual(kr.check(b, got)[0], [])
        self.assertIsNone(kr.Router(b, 0.25, ["F.Cu"], 5000, 6).route_net("A", {}, random.Random(1))[0])

    def test_lazy_equals_eager(self):
        rng, seen = random.Random(5), set()
        for _ in range(25):
            blocks = "".join(pad(f"B{k}", rng.randint(4, 14), rng.randint(1, 9), '(net 2 "VCC")', 0, size="1 2") for k in range(7))
            b = load(pad("R1", 1, 5, '(net 1 "A")') + pad("R2", 16, 5, '(net 1 "A")') + blocks, PRO)
            ans = []
            for eager in (False, True):
                r = kr.Router(b, 0.25, ["F.Cu"], 20000, 6, eager)
                t = [r.terminals([i], 0.3) for i in b.items[:2]]
                ans.append(r.connect("A", *t, {None: b.items}, 4, 90, 0, True, 1)[0] is not None)
            self.assertEqual(*ans)
            seen.add(ans[0])
        self.assertEqual(seen, {True, False})


class SwapTest(unittest.TestCase):
    def test_amplifier_exchange_is_equivalent(self):
        a, b = ob.nets_of("U1", 0), ob.nets_of("U1", 4)
        units = lambda n: {(n["1"], n["2"], n["3"]), (n["7"], n["6"], n["5"])}
        self.assertEqual(units(a), units(b))
        self.assertNotEqual(a, b)
        self.assertEqual((a["4"], a["8"]), (b["4"], b["8"]))


if __name__ == "__main__":
    unittest.main()
