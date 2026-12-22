"""Airbag demo project: pin numbers, routed board, schematic (KiCad if present)."""
import os
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import airbag_board as ab
import kicad_drc
import kicad_io as kio
import kicad_route as kr

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "examples", "kicad", "airbag")


def has_kicad():
    return bool(shutil.which("kicad-cli")) or bool(shutil.which("flatpak")) and \
        subprocess.run(["flatpak", "info", "org.kicad.KiCad"], capture_output=True).returncode == 0


class AirbagTest(unittest.TestCase):
    def test_nets_belong_to_pin_numbers(self):
        # the QFP footprint once listed its pads in another order than the nets
        for name in ("airbag_ungeroutet", "airbag"):
            b = kio.load(f"{DIR}/{name}.kicad_pcb")
            net = {i.name: i.net for i in b.items if i.kind == "pad"}
            for ref, (fp, _, nets, *_) in ab.PARTS.items():
                for k, n in enumerate(nets):
                    if n:
                        self.assertEqual(net[f"{ref}.{k + 1}"], n)
        x = {i.name: i.centre for i in b.items}
        self.assertLess(x["U1.1"][0], x["U1.13"][0])         # counter-clockwise from top left
        self.assertLess(x["U1.1"][1], x["U1.12"][1])
        self.assertLess(x["U1.13"][0], x["U1.24"][0])
        self.assertGreater(x["U1.25"][1], x["U1.36"][1])

    def test_routed_board_passes_own_check(self):
        b = kio.load(f"{DIR}/airbag_ungeroutet.kicad_pcb")
        r = kio.load(f"{DIR}/airbag.kicad_pcb")
        self.assertEqual(kr.check(b, [i for i in r.items if i.kind in ("track", "via")])[0], [])

    @unittest.skipUnless(has_kicad(), "KiCad not installed")
    def test_kicad_drc_erc_parity(self):
        r = kicad_drc.drc(f"{DIR}/airbag.kicad_pcb")
        self.assertEqual((dict(r["errors"]), r["unconnected"], r["parity"], r["erc"]), ({}, 0, 0, 0), r["samples"])


if __name__ == "__main__":
    unittest.main()
