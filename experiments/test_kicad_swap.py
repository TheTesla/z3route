"""Exchange of gates and pins: only what is allowed, nothing lost, best choice found."""
import itertools
import json
import os
import random
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kicad_io as kio
import kicad_swap as ks

HEAD = '(kicad_pcb (version 20260206) (layers (0 "F.Cu" signal) (2 "B.Cu" signal)) (gr_rect (start 0 0) (end 60 40) (layer "Edge.Cuts"))\n'


def part(ref, pads, units=(), at=(0, 0)):
    """pads: {number: (x, y, net, type)}"""
    ps = "".join(f'(pad "{k}" smd rect (at {x} {y}) (size 0.8 0.8) (layers "F.Cu") {f"(net {chr(34)}{n}{chr(34)})" if n else ""} (pintype "{t}"))\n' for k, (x, y, n, t) in pads.items())
    us = "".join(f'(unit (name "{i}") (pins {" ".join(chr(34) + p + chr(34) for p in u)}))' for i, u in enumerate(units))
    return f'(footprint "X" (layer "F.Cu") (at {at[0]} {at[1]}) (property "Reference" "{ref}" (at 0 0) (layer "F.Fab"))\n(units {us})\n{ps})\n'


def gates(rng, n=4):
    """A part with n two-input gates; every signal goes to a random place."""
    pads, units, others = {"98": (30, 1, "GND", "power_in"), "99": (30, 39, "VCC", "power_in")}, [], []
    for g in range(n):
        y, u = 6 + 7 * g, []
        for k, t in enumerate(("input", "input", "output")):
            num, net = str(3 * g + k + 1), f"N{g}_{k}"
            pads[num] = (30 + 2 * k, y, net, t)
            u.append(num)
            others.append(part(f"R{g}{k}", {"1": (rng.uniform(2, 58), rng.uniform(2, 38), net, "passive")}))
        units.append([*u, "98", "99"])
    return HEAD + part("U1", pads, units) + "".join(others) + ")", units


def nets(text):
    with tempfile.TemporaryDirectory() as t:
        with open(t + "/b.kicad_pcb", "w") as f:
            f.write(text)
        b = kio.load(t + "/b.kicad_pcb")
    return b, {i.name: i.net for i in b.items if i.kind == "pad"}


class Swap(unittest.TestCase):
    def test_gates_move_as_a_whole_and_the_best_arrangement_is_found(self):
        rng, gained = random.Random(5), 0
        for _ in range(12):
            text, units = gates(rng)
            b, old = nets(text)
            new, before, after = ks.choose(b, ks.groups_of(text, {"U1": "Gatter"}), lambda n: 1.0)
            b2, now = nets(ks.rewrite(text, new))
            of = lambda d: sorted(tuple(d["U1." + p] for p in u) for u in units)
            self.assertEqual(of(old), of(now))
            self.assertEqual({k: v for k, v in old.items() if k[:2] != "U1"}, {k: v for k, v in now.items() if k[:2] != "U1"})
            self.assertAlmostEqual(ks.choose(b2, [], lambda n: 1.0)[1], after, 6)       # estimate agrees with the written file
            best = 1e9
            for perm in itertools.permutations(units):
                p = {("U1", q): old["U1." + s] for u, v in zip(units, perm) for q, s in zip(u, v)}
                best = min(best, ks.choose(nets(ks.rewrite(text, p))[0], [], lambda n: 1.0)[1])
            self.assertAlmostEqual(best, after, 6)
            gained += after < before - 1e-6
        self.assertGreater(gained, 6)

    def test_pins_only_within_their_group_and_not_under_tracks(self):
        rng = random.Random(2)
        text, _ = gates(rng)
        b, old = nets(text)
        new, _, _ = ks.choose(b, ks.groups_of(text, {"U1": "1,2; 4,5,7"}), lambda n: 1.0)
        self.assertLessEqual({p for _, p in new}, {"1", "2", "4", "5", "7"})
        now = {**old, **{f"{r}.{p}": n for (r, p), n in new.items()}}
        for g in (("1", "2"), ("4", "5", "7")):
            self.assertEqual(sorted(old["U1." + p] for p in g), sorted(now["U1." + p] for p in g))
        tracks = "".join(f'(segment (start 1 1) (end 2 1) (width 0.2) (layer "B.Cu") (net "{n}"))' for n in sorted(set(old.values())))
        b, _ = nets(text[:-1] + tracks + ")")
        self.assertEqual(ks.choose(b, ks.groups_of(text, {"U1": "Gatter;1,2;4,5,7"}), lambda n: 1.0)[0], {})
        b, _ = nets(text)
        self.assertEqual(ks.choose(b, ks.groups_of(text, {"U1": "Gatter"}), lambda n: 1.0, keep_nets=set(old.values()))[0], {})

    def test_small_gains_change_nothing(self):
        rng, seen = random.Random(3), set()
        for _ in range(10):
            text, _ = gates(rng)
            b, _ = nets(text)
            g = ks.groups_of(text, {"U1": "Gatter"})
            new, x, y = ks.choose(b, g, lambda n: 1.0)
            share = (x - y) / max(1e-9, sum(ks.tree([i.centre for i in b.items if i.net == n]) for n in set(new.values())))
            self.assertEqual(ks.choose(b, g, lambda n: 1.0, least=share + 0.001), ({}, x, x))
            if new:
                self.assertEqual(ks.choose(b, g, lambda n: 1.0, least=share - 0.001)[0], new)
            seen.add(bool(new))
        self.assertIn(True, seen)

    def test_unequal_units_and_wrong_names_are_refused(self):
        text = HEAD + part("U1", {"1": (5, 5, "A", "input"), "2": (9, 5, "B", "output"), "3": (5, 9, "C", "output"), "4": (9, 9, "D", "input")}, [["1", "2"], ["3", "4"]]) + ")"
        notes = []
        self.assertEqual(ks.groups_of(text, {"U1": "Gatter; 1,77", "U9": "Gatter"}, notes), [])
        self.assertEqual(len(notes), 3)

    def test_old_file_format_with_net_numbers_and_unconnected_pads(self):
        text = HEAD + '(net 0 "") (net 1 "A \\"x\\"")\n(footprint "X" (layer "F.Cu") (at 9 9) (fp_text reference "U1" (at 0 0) (layer "F.Fab"))' \
            '(pad 1 smd rect (at 0 0) (size 1 1) (layers "F.Cu") (net 1 "A \\"x\\"")) (pad 2 smd rect (at 3 0) (size 1 1) (layers "F.Cu"))))'
        _, now = nets(ks.rewrite(text, {("U1", "1"): "", ("U1", "2"): 'A "x"'}))
        self.assertEqual(now, {"U1.1": "", "U1.2": 'A "x"'})

    def test_router_uses_the_allowed_exchange(self):
        """Both gates of the board are crossed; the routed board has them exchanged, KiCad's nets included."""
        us = [["1", "2"], ["3", "4"]]
        text = HEAD + part("U1", {"1": (30, 10, "A", "input"), "2": (34, 10, "B", "output"), "3": (30, 30, "C", "input"), "4": (34, 30, "D", "output")}, us) + \
            part("J1", {"1": (5, 30, "A", "passive"), "2": (55, 30, "B", "passive"), "3": (5, 10, "C", "passive"), "4": (55, 10, "D", "passive")}) + ")"
        with tempfile.TemporaryDirectory() as t:
            with open(t + "/b.kicad_pcb", "w") as f:
                f.write(text)
            with open(t + "/b.z3route.json", "w") as f:
                json.dump({"swap": {"U1": "Gatter"}}, f)
            r = {}
            for k, more in (("with", []), ("without", ["--no-swap"])):
                subprocess.run([sys.executable, HERE + "/board_engine.py", t + "/b.kicad_pcb", "--jobs", "1", "--timeout", "20", "--optimize", "1", "--out", t + "/" + k, *more], check=True, stdout=subprocess.DEVNULL)
                with open(t + f"/{k}.json") as f:
                    r[k] = json.load(f)
                self.assertTrue(r[k]["verify_ok"])
            self.assertEqual({p: n for _, p, n in r["with"]["swap"]["pads"]}, {"1": "C", "2": "D", "3": "A", "4": "B"})
            self.assertLess(r["with"]["cost"], 0.8 * r["without"]["cost"])
            self.assertEqual({i.name: i.net for i in kio.load(t + "/with.kicad_pcb").items if i.kind == "pad"}["U1.1"], "C")


if __name__ == "__main__":
    unittest.main()
