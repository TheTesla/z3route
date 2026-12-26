"""One command from unplaced parts to a checked board, and the choices it makes itself."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import board_engine
import kicad_auto
import kicad_io as kio

LAYERS = '(layers (0 "F.Cu" signal) (4 "In1.Cu" power) (6 "In2.Cu" power) (2 "B.Cu" signal))'


def zone(net, layer, w, h):
    return f'(zone (net_name "{net}") (net "{net}") (layer "{layer}") (connect_pads (clearance 0.2)) (min_thickness 0.2) (fill yes (thermal_gap 0.3) (thermal_bridge_width 0.3)) ' \
           f'(polygon (pts (xy 0 0) (xy {w} 0) (xy {w} {h}) (xy 0 {h}))))\n'


def part(ref, x, y, pads, size=(0.9, 0.9), shape="rect"):
    ps = "".join(f'(pad "{n}" smd {shape} (at {px} {py}) (size {size[0]} {size[1]}) (layers "F.Cu") (net "{net}"))\n' for n, px, py, net in pads)
    return f'(footprint "X:{len(pads)}" (layer "F.Cu") (uuid "{ref}") (at {x} {y}) (property "Reference" "{ref}" (at 0 0) (layer "F.SilkS"))\n{ps})\n'


def board(parts, zones, w=24, h=16):
    edge = [(0, 0), (w, 0), (w, h), (0, h)]
    return f'(kicad_pcb (version 20260206) (generator "t") {LAYERS}\n' + "".join(
        f'(gr_line (start {p[0]} {p[1]}) (end {q[0]} {q[1]}) (stroke (width 0.1) (type solid)) (layer "Edge.Cuts"))\n' for p, q in zip(edge, edge[1:] + edge[:1])) + parts + zones + ")"


def load(text):
    with tempfile.TemporaryDirectory() as t:
        with open(t + "/a.kicad_pcb", "w") as f:
            f.write(text)
        return kio.load(t + "/a.kicad_pcb")


class Auto(unittest.TestCase):
    def test_only_ground_is_a_plane(self):
        ps = part("R1", 5, 5, [("1", 0, 0, "GND"), ("2", 2, 0, "VCC")]) + part("R2", 9, 5, [("1", 0, 0, "GND"), ("2", 2, 0, "A")]) + part("R3", 14, 5, [("1", 0, 0, "VCC"), ("2", 2, 0, "GND")])
        both = zone("GND", "In1.Cu", 24, 16) + zone("VCC", "In2.Cu", 24, 16)
        self.assertEqual(kicad_auto.signal_layers(load(board(ps, both))), ["F.Cu", "In2.Cu", "B.Cu"])
        self.assertEqual(kicad_auto.signal_layers(load(board(ps, zone("GND", "In1.Cu", 8, 8)))), ["F.Cu", "In1.Cu", "In2.Cu", "B.Cu"])      # too small

    def test_grid_fits_the_balls(self):
        balls = [(f"{i}_{j}", 0.8 * i, 0.8 * j, f"N{i}_{j % 5}") for i in range(10) for j in range(10)]
        g = kicad_auto.choose_grid(load(board(part("U1", 4, 4, balls, (0.4, 0.4), "circle"), "")))
        self.assertAlmostEqual(0.8 / g, round(0.8 / g), 4)
        self.assertLessEqual(g, 0.4)

    def test_whole_way(self):
        nets = ["GND", "A", "B", "C", "D", "GND"]
        ps = "".join(part(f"R{k}", 4 + 4 * (k % 4), 4 + 5 * (k // 4), [("1", 0, 0, nets[k % 6]), ("2", 2, 0, nets[(k + 1) % 6])]) for k in range(8))
        with tempfile.TemporaryDirectory() as t:
            with open(t + "/a.kicad_pcb", "w") as f:
                f.write(board(ps, zone("GND", "In1.Cu", 24, 16)))
            r = subprocess.run([sys.executable, HERE + "/kicad_auto.py", t + "/a.kicad_pcb", "--out", t + "/b", "--minutes", "5", "--place", "2", "--probe", "10", "--no-drc"], capture_output=True, text=True)
            res = json.loads(r.stdout)
            self.assertEqual((res["result"], res["open"]), ("sat", 0), r.stderr)
            self.assertEqual(sorted(os.listdir(t)), ["a.kicad_pcb", "b.json", "b.kicad_pcb", "b.svg"])       # no candidates left behind
            before, after = kio.load(t + "/a.kicad_pcb"), kio.load(t + "/b.kicad_pcb")
        count = lambda b: sorted((i.name, i.net) for i in b.items if i.kind == "pad")
        self.assertEqual(count(before), count(after))
        self.assertTrue(any(i.kind == "track" for i in after.items))

    def test_open_nets_are_counted(self):
        """A pad that is shut in by foreign copper: the core has to call its net open to the end, also after the rescue phase."""
        def box(net, x, y, w, h):
            return f"{net} 3 0 0 0 0 {x} {y} 0 4 {x - w} {y - h} {x + w} {y - h} {x + w} {y + h} {x - w} {y + h}"
        items = [box(0, 5, 5, .3, .3), box(0, 15, 5, .3, .3), box(1, 5, 9, .3, .3), box(1, 15, 9, .3, .3),
                 box(-1, 5, 4, 1.2, .1), box(-1, 5, 6, 1.2, .1), box(-1, 4, 5, .1, 1.2), box(-1, 6, 5, .1, 1.2)]
        text = "\n".join(["0.1 201 121 2 1 0.25 0.25 20 0 1", "1 1", "0.1 0.15 0.25 0.15", str(len(items)), *items,
                          "2", "0 0 1 1 0 2 1 0 1 1", "1 0 1 1 0 2 1 2 1 3", "0"]) + "\n"
        out = subprocess.run([board_engine.program()], input=text, capture_output=True, text=True, timeout=60, env={**os.environ, "THREADS": "2"}).stdout
        ends = [z.split() for z in out.splitlines() if z[:2] in ("P ", "O ")]
        last = max(i for i, w in enumerate(ends) if w[0] == "P")
        assert ends[last][3] == "1" and ends[last - 1] == ["O", "0"], out
        assert any(z.startswith("T 1 ") for z in out.splitlines()), out


if __name__ == "__main__":
    unittest.main()
