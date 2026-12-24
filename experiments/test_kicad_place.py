"""Placement: legal by an own geometric check, only allowed parts move, file stays consistent."""
import math
import os
import random
import sys
import tempfile
import unittest

from shapely.geometry import Polygon, box

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kicad_io as kio
import kicad_place as kp


def part(ref, at, w, h, pads, layer="F", lib="R", more="", uid=None):
    """pads: [(number, x, y, net)] in footprint coordinates; w, h: courtyard"""
    a = at[2] if len(at) > 2 else 0
    ps = "".join(f'(pad "{k}" smd rect (at {x} {y} {a}) (size 0.6 0.4) (layers "{layer}.Cu") (net "{n}"))\n' for k, x, y, n in pads)
    return f'(footprint "{lib}" {more} (layer "{layer}.Cu") (uuid "{uid or ref}") (at {" ".join(map(str, at))})\n(property "Reference" "{ref}" (at 0 1 {a}) (layer "{layer}.SilkS"))\n' \
           f'(fp_rect (start {-w / 2} {-h / 2}) (end {w / 2} {h / 2}) (stroke (width 0.05) (type solid)) (layer "{layer}.CrtYd"))\n{ps})\n'


def random_board(rng, n=14):
    """L-shaped outline, parts anywhere (overlapping), one locked, one connector, one across the edge."""
    pts = [(0, 0), (40, 0), (40, 15), (20, 15), (20, 30), (0, 30)]
    s = '(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) (2 "B.Cu" signal))\n'
    s += "".join(f'(gr_line (start {p[0]} {p[1]}) (end {q[0]} {q[1]}) (layer "Edge.Cuts"))\n' for p, q in zip(pts, pts[1:] + pts[:1]))
    s += part("J1", (5, 5), 4, 6, [("1", 0, -1, "A"), ("2", 0, 1, "B")], lib="Connector_X:J") + part("H1", (30, 7, 30), 5, 3, [("1", 0, 0, "C")], more="(locked yes)")
    s += part("K1", (0, 22), 4, 4, [("1", 1, 0, "D")])
    for k in range(n):
        w, h = rng.choice([(2, 1.2), (3, 2), (5, 4)])
        pads = [(str(j + 1), rng.uniform(-w / 2 + .4, w / 2 - .4), rng.uniform(-h / 2 + .3, h / 2 - .3), rng.choice("ABCDEFGH")) for j in range(rng.randint(2, 4))]
        s += part(f"R{k}", (round(rng.uniform(2, 18), 3), round(rng.uniform(2, 28), 3), rng.choice([0, 90, 45])), w, h, pads, layer=rng.choice("FFB"))
    s += '(segment (start 1 1) (end 2 1) (width 0.2) (layer "F.Cu") (net "A"))\n(segment (start 38 1) (end 39 1) (width 0.2) (layer "F.Cu") (net "Z"))\n'
    return s + ")"


def read(path):
    with open(path) as f:
        return f.read()


def load(path):
    b = kio.load(path)
    return b, kp.parts_of(kio.parse(b.text), b)


class Place(unittest.TestCase):
    def check(self, seed, fresh):
        rng = random.Random(seed)
        with tempfile.TemporaryDirectory() as t:
            with open(t + "/a.kicad_pcb", "w") as f:
                f.write(random_board(rng))
            new, parts, res = kp.solve(t + "/a.kicad_pcb", seconds=0.6, fresh=fresh, seed=seed + 1, jobs=2)
            with open(t + "/b.kicad_pcb", "w") as f:
                f.write(kp.rewrite(read(t + "/a.kicad_pcb"), new, set(res["nets"])))
            (a, before), (b, after) = load(t + "/a.kicad_pcb"), load(t + "/b.kicad_pcb")
        self.assertEqual([p["ref"] for p in before], [p["ref"] for p in after])
        for k, (p, q) in enumerate(zip(before, after)):
            if p["ref"][0] != "R":
                self.assertEqual(p, q)                       # locked, connector and edge part untouched
            self.assertEqual(k in new, p["at"] != q["at"])
            for i, (_, c, n) in enumerate(p["pads"]):        # rigid motion, nets unchanged
                self.assertEqual(n, q["pads"][i][2])
                for j in range(i):
                    self.assertAlmostEqual(math.dist(c, p["pads"][j][1]), math.dist(q["pads"][i][1], q["pads"][j][1]), 4)
        area = Polygon([(0, 0), (40, 0), (40, 15), (20, 15), (20, 30), (0, 30)]).buffer(1e-4)
        for i, p in enumerate(after):
            for s in (0, 1):
                if i in new and p["side"][s]:
                    self.assertTrue(area.contains(box(*p["side"][s])), p["ref"])
                for j, q in enumerate(after):
                    if j != i and (i in new) and p["side"][s] and q["side"][s]:
                        g = 0.25 - 2e-3
                        self.assertGreaterEqual(box(*p["side"][s]).distance(box(*q["side"][s])), g * 0.99, (p["ref"], q["ref"]))
        self.assertEqual([i.net for i in b.items if i.kind == "track"], ["Z"])        # tracks at moved parts are gone, others stay
        return res

    def test_random_boards(self):
        done = 0
        for seed in range(8):
            for fresh in (False, True):
                try:
                    self.check(seed, fresh)
                    done += 1
                except ValueError:                           # reported as not found, never as an illegal result
                    pass
        self.assertGreaterEqual(done, 12)

    def test_selection_and_duplicate_references(self):
        with tempfile.TemporaryDirectory() as t:
            with open(t + "/a.kicad_pcb", "w") as f:
                f.write('(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) (2 "B.Cu" signal)) (gr_rect (start 0 0) (end 30 30) (layer "Edge.Cuts"))\n' +
                        part("U1", (5, 5), 4, 4, [("1", 0, 0, "A")]) + part("R1", (25, 25), 2, 2, [("1", 0, 0, "A")], uid="x1") + part("R1", (25, 5), 2, 2, [("1", 0, 0, "A")], uid="x2") + ")")
            new, parts, _ = kp.solve(t + "/a.kicad_pcb", uuids={"x2"}, seconds=0.3, jobs=1)
            self.assertEqual([parts[k]["uuid"] for k in new], ["x2"])
            new, parts, res = kp.solve(t + "/a.kicad_pcb", patterns=["R*"], seconds=0.3, jobs=1)
            self.assertEqual([parts[k]["uuid"] for k in new], ["x1", "x2"])
            self.assertLess(res["estimate_after"], 8)
            with self.assertRaises(ValueError):
                kp.solve(t + "/a.kicad_pcb", patterns=["U*"], most_pads=0.5, seconds=0.1, jobs=1)
            with self.assertRaises(ValueError):
                kp.solve(t + "/a.kicad_pcb", patterns=["X*"], seconds=0.1, jobs=1)

    def test_connectors_and_switches_stay(self):
        stays = lambda kind, ref: bool(kp.STAY.search(kind) or kp.STAY_REF.fullmatch(ref))
        for kind, ref in (("Footprints:Altech_AK300_1x02_P5.00mm", "X9"), ("easyeda2kicad:CONN-SMD_8P-P1.25", "PM2"), ("a:JST_SH_SM04B", "A1"), ("a:Plain_Hole_3mm", "Z1"),
                          ("Button_Switch_SMD:SW_Push", "B1"), ("Potentiometer_SMD:Potentiometer_X", "RV1"), ("own:thing", "J3"), ("own:thing", "P12"), ("own:thing", "SW1")):
            self.assertTrue(stays(kind, ref), kind)
        for kind, ref in (("Resistor_SMD:R_0603_1608Metric", "R1"), ("Package_SO:SOIC-8", "U1"), ("Capacitor_THT:CP_Radial_D8.0mm", "C1"), ("Crystal:Crystal_HC49-U", "Y1"),
                          ("Package_TO_SOT_SMD:SOT-23", "Q2"), ("Diode_SMD:D_SMA", "D1"), ("Inductor_SMD:L_0805", "L1"), ("own:thing", "PS1")):
            self.assertFalse(stays(kind, ref), kind)

    def test_screw_holes_count_as_pads(self):
        """A regulator with three pins and a screw hole is no small part."""
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "examples", "kicad", "oshw", "pic_programmer.kicad_pcb")
        b = kio.load(path)
        u3 = next(p for p in kp.parts_of(kio.parse(b.text), b) if p["ref"] == "U3")
        self.assertEqual((len(u3["pads"]), u3["holes"]), (3, 4))
        with self.assertRaises(ValueError):
            kp.solve(path, patterns=["U3"], most_pads=3, seconds=0.1, jobs=1)

    def test_decoupling_capacitors_stay_at_their_pins(self):
        zones = "".join(f'(zone (net "{n}") (layer "{l}.Cu") (connect_pads yes (clearance 0.2)) (min_thickness 0.2) (fill yes) (polygon (pts (xy 0 0) (xy 40 0) (xy 40 40) (xy 0 40))))\n' for n, l in (("GND", "B"), ("VCC", "F")))
        ic = part("U1", (20, 20), 8, 8, [("1", -3, 0, "VCC"), ("2", 0, 3, "GND"), ("3", 3, 0, "VCC"), ("4", 0, -3, "GND"), ("5", 0, 0, "GND")])
        caps = "".join(part(f"C{k}", (3 + 4 * k, 3), 2, 1.2, [("1", -.6, 0, "VCC"), ("2", .6, 0, "GND")]) for k in range(2))
        with tempfile.TemporaryDirectory() as t:
            with open(t + "/a.kicad_pcb", "w") as f:
                f.write('(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) (2 "B.Cu" signal)) (gr_rect (start 0 0) (end 40 40) (layer "Edge.Cuts"))\n' + ic + caps + zones + ")")
            new, parts, res = kp.solve(t + "/a.kicad_pcb", patterns=["C*"], seconds=0.5, fresh=True, jobs=2)
            self.assertEqual(res["tied"], 2)
            with open(t + "/b.kicad_pcb", "w") as f:
                f.write(kp.rewrite(read(t + "/a.kicad_pcb"), new))
            _, q = load(t + "/b.kicad_pcb")
        at = {(p["ref"], k): c for p in q for k, c, _ in p["pads"]}
        near = [min(("1", "3"), key=lambda j: math.dist(at[f"C{k}", "1"], at["U1", j])) for k in range(2)]
        self.assertEqual(sorted(near), ["1", "3"])           # one at each supply pin
        for k in range(2):
            self.assertLess(math.dist(at[f"C{k}", "1"], at["U1", near[k]]), 3)


if __name__ == "__main__":
    unittest.main()
