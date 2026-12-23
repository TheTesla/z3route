"""Does the CI check notice broken boards?  Needs KiCad."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kicad_check
SRC = os.path.join(HERE, "..", "examples", "kicad", "airbag", "airbag")
SEG = re.compile(r"^\t\(segment\n\t\t\(start ([\d.]+) ([\d.]+)\)\n\t\t\(end ([\d.]+) ([\d.]+)\)\n.*?^\t\)\n", re.M | re.S)


class Check(unittest.TestCase):
    def run_on(self, change=None, sch=None):
        # below the home folder: the flatpak has its own /tmp
        with tempfile.TemporaryDirectory(dir=os.environ.get("KICAD_CHECK_TMP") or os.path.expanduser("~")) as d:
            for f in os.listdir(os.path.dirname(SRC)):
                p = os.path.join(os.path.dirname(SRC), f)
                if f.startswith("airbag.") or f.endswith("lib-table"):
                    (shutil.copytree if os.path.isdir(p) else shutil.copy)(p, os.path.join(d, f))
            for ext, fn in ((".kicad_pcb", change), (".kicad_sch", sch)):
                if fn:
                    with open(d + "/airbag" + ext, encoding="utf-8") as f:
                        old = f.read()
                    new = fn(old)
                    self.assertNotEqual(old, new)
                    with open(d + "/airbag" + ext, "w", encoding="utf-8") as f:
                        f.write(new)
            r = subprocess.run([sys.executable, HERE + "/kicad_check.py", d + "/airbag.kicad_pcb", "--junit", d + "/j.xml", "--summary", d + "/s.md"], capture_output=True, text=True)
            with open(d + "/j.xml", encoding="utf-8") as f:
                self.assertEqual("<failure>" in f.read(), r.returncode != 0)
            return r.returncode, r.stdout + r.stderr

    def test_good_board(self):
        code, text = self.run_on()
        self.assertEqual(code, 0, text)

    def test_missing_track(self):
        longest = lambda t: max(SEG.finditer(t), key=lambda m: abs(float(m[1]) - float(m[3])) + abs(float(m[2]) - float(m[4])))
        code, text = self.run_on(lambda t: t.replace(longest(t)[0], "", 1))
        self.assertEqual(code, 1)
        self.assertIn("open connections", text)

    def test_short_circuit(self):
        # one track straight across the board on the top layer
        code, text = self.run_on(lambda t: t.rstrip()[:-1] + '  (segment (start 102 125) (end 168 125) (width 0.2) (layer "F.Cu") (net 1))\n)\n')
        self.assertEqual(code, 1)
        self.assertIn("DRC errors", text)

    def test_schematic_differs(self):
        code, text = self.run_on(sch=lambda t: t.replace('(global_label "CAN_TX"', '(global_label "CAN_XX"', 1))
        self.assertEqual(code, 1, text)

    def test_unreadable_board(self):
        code, text = self.run_on(lambda t: t[:len(t) // 2])
        self.assertEqual(code, 1)
        self.assertIn("check failed", text)


class SilkTest(unittest.TestCase):
    def test_only_lettering_is_excused(self):
        r = {"errors": {"silk_overlap": 3, "silk_over_copper": 1}, "samples": [], "unconnected": 0, "parity": None, "erc": None}
        self.assertTrue(kicad_check.judge({}, r))
        self.assertFalse(kicad_check.judge({"silk": True}, r))
        r["errors"]["clearance"] = 1
        self.assertTrue(kicad_check.judge({"silk": True}, r))


if __name__ == "__main__":
    unittest.main()
