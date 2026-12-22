"""Write the placed op-amp demo board as an unrouted KiCad 7 project."""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import opamp_board as ob

U, OX, OY = 0.25, 100, 100


def write(place, base, plane=True, power=0.5):
    H = ob.BOARD[1]
    xy = lambda x, y: (OX + U * x, OY + U * (H - y))          # KiCad has y down
    no = {n: k + 1 for k, n in enumerate(ob.NETS)}
    o = ['(kicad_pcb (version 20221018) (generator z3route)', '  (general (thickness 1.6))', '  (paper "A4")',
         '  (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (36 "B.SilkS" user) (37 "F.SilkS" user) '
         '(38 "B.Mask" user) (39 "F.Mask" user) (44 "Edge.Cuts" user) (46 "B.CrtYd" user) (47 "F.CrtYd" user) (49 "F.Fab" user))',
         '  (setup (pad_to_mask_clearance 0))', '  (net 0 "")'] + [f'  (net {k} "{n}")' for n, k in no.items()]
    for ref, (fp, val, _, _) in ob.PARTS.items():
        cx, cy, r = place[ref]
        nets, (x, y) = ob.nets_of(ref, r), xy(cx, cy)
        o.append(f'  (footprint "z3route:{ref}" (layer "F.Cu") (at {x:g} {y:g} {90 * (r % 4)})')
        o.append(f'    (property "Reference" "{ref}") (property "Value" "{val}")')
        o.append(f'    (fp_text reference "{ref}" (at 0 0) (layer "F.SilkS") (effects (font (size 0.8 0.8) (thickness 0.12))))')
        for pin, (dx, dy, hw, hh) in fp.items():
            th = ref[0] == "J"
            o.append(f'    (pad "{pin}" {"thru_hole circle" if th else "smd rect"} (at {U * dx:g} {-U * dy:g} {90 * (r % 4)}) '
                     f'(size {2 * U * hw:g} {2 * U * hh:g}) ' + ('(drill 0.9) (layers "*.Cu" "*.Mask")' if th else '(layers "F.Cu" "F.Mask")')
                     + f' (net {no[nets[pin]]} "{nets[pin]}"))')
        o.append('  )')
    (x0, y1), (x1, y0) = xy(0, 0), xy(*ob.BOARD)
    o.append(f'  (gr_rect (start {x0:g} {y0:g}) (end {x1:g} {y1:g}) (stroke (width 0.1) (type solid)) (fill none) (layer "Edge.Cuts"))')
    if plane:
        c = [(x0 + .5, y0 + .5), (x1 - .5, y0 + .5), (x1 - .5, y1 - .5), (x0 + .5, y1 - .5)]
        o.append(f'  (zone (net {no["GND"]}) (net_name "GND") (layer "B.Cu") (hatch edge 0.5) (connect_pads (clearance 0.25)) '
                 '(min_thickness 0.25) (fill yes (thermal_gap 0.3) (thermal_bridge_width 0.4)) (polygon (pts '
                 + " ".join(f"(xy {x:g} {y:g})" for x, y in c) + ')))')
    with open(base + ".kicad_pcb", "w") as f:
        f.write("\n".join(o) + "\n)\n")
    cls = lambda n, w, prio: {"name": n, "clearance": 0.25, "track_width": w, "via_diameter": 0.6, "via_drill": 0.3, "priority": prio}
    pro = {"board": {"design_settings": {"rules": {
               "min_clearance": 0.2, "min_track_width": 0.2, "min_via_diameter": 0.5, "min_through_hole_diameter": 0.3,
               "min_copper_edge_clearance": 0.3, "min_hole_to_hole": 0.25, "min_hole_clearance": 0.25}}},
           "meta": {"filename": os.path.basename(base) + ".kicad_pro", "version": 1},
           "net_settings": {"classes": [cls("Default", 0.25, 2147483647), cls("Power", power, 0)],
                            "netclass_patterns": [{"netclass": "Power", "pattern": p} for p in ("VCC", "GND")]}}
    with open(base + ".kicad_pro", "w") as f:
        json.dump(pro, f, indent=2)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("result", help="JSON of opamp_board.py")
    ap.add_argument("--no-plane", action="store_true", help="GND must be routed as tracks")
    ap.add_argument("--out", required=True, help="path without extension")
    a = ap.parse_args()
    write(json.load(open(a.result))["place"], a.out, not a.no_plane)
