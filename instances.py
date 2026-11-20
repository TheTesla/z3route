"""Reproducible demo and benchmark instances for polyroute.

    python instances.py OUTDIR      # write every instance as JSON

Each instance is a plain JSON spec consumed by polyroute.py / bench_polyroute.py
/ plot_poly.py. Feature cases are small on purpose - they exist to prove that a
model class works and to produce plots, not to be fast.
"""

import json
import os
import sys

from polyroute import Layout, Net, Pad, PinRef, layout_to_json, ported_layout


def I(name, lay, seg, hole_seg=None, groups=None):
    return layout_to_json(lay, seg, hole_seg=hole_seg, groups=groups, name=name)


def build_all():
    out = []

    # ported board problem of routehvd.ipynb (comparison instance)
    for n in (1, 2, 3, 5, 10, 18):
        out.append(I("ported%d" % n, ported_layout(n), 10))

    # branch: one net, three pads, neck required
    lay = Layout([Net("BR", [(6, 6, 1), (30, 6, 1), (18, 28, 1)])],
                 xlim=(-3, 40), ylim=(-3, 40))
    out.append(I("branch", lay, 18))

    # pour: five pads inside one copper area
    lay = Layout([Net("GND", [(6, 6, 1), (30, 6, 1), (6, 26, 1), (30, 26, 1), (18, 16, 1)])],
                 xlim=(-3, 40), ylim=(-3, 40))
    out.append(I("pour", lay, 20))

    # pour with island: the island is cut out of the pour, the signal net lives
    # strictly inside it (pads do not touch pour copper)
    lay = Layout([Net("GND", [(5, 5, 1), (33, 5, 1), (5, 27, 1), (33, 27, 1)],
                      holes=1, n_hole_seg=12),
                  Net("SIG", [(16, 16, 1), (24, 16, 1)], layers=(0,))],
                 xlim=(-3, 42), ylim=(-3, 34))
    out.append(I("pour_island", lay, 20, hole_seg=12))

    # pour with a pour pad in the middle: the signal has to route around it
    lay = Layout([Net("GND", [(5, 5, 1), (33, 5, 1), (5, 27, 1), (33, 27, 1), (19, 16, 1)],
                      layers=(0,)),
                  Net("SIG", [(14, 16, 1), (25, 16, 1)], layers=(0,))],
                 xlim=(-3, 42), ylim=(-3, 34))
    out.append(I("pour_cutout", lay, 20))

    # ground plane under a signal on another layer, joined by two vias
    lay = Layout([Net("GND", [(4, 4, 2), (40, 4, 2), (4, 26, 2), (40, 26, 2)], layers=(0,)),
                  Net("SIG", [(8, 15, 2), (36, 15, 2)], layers=(1,)),
                  Net("V1", [(20, 5, 2), (20, 25, 2)], layers=(0, 1))],
                 xlim=(-3, 50), ylim=(-3, 34))
    out.append(I("layers_via", lay, 16))

    # pin swap: two nets share a class of two exchangeable gate outputs
    lay = Layout([Net("N1", [PinRef("G"), (34, 6, 1)], layers=(0,)),
                  Net("N2", [PinRef("G"), (34, 20, 1)], layers=(0,))],
                 xlim=(-3, 44), ylim=(-3, 30),
                 classes={"G": [Pad(6, 8, 1), Pad(6, 18, 1)]})
    out.append(I("pin_swap", lay, 14))

    # two nets crossing on one layer (needs a detour) vs two layers
    a = [(4, 12, 1), (44, 12, 1)]
    b = [(24, 3, 1), (24, 28, 1)]
    lay1 = Layout([Net("A", a, layers=(0,)), Net("B", b, layers=(0,))],
                  xlim=(-3, 50), ylim=(-3, 34))
    out.append(I("cross_1layer", lay1, 14))
    lay2 = Layout([Net("A", a, layers=(0,)), Net("B", b, layers=(1,))],
                  xlim=(-3, 50), ylim=(-3, 34))
    out.append(I("cross_2layer", lay2, 14))

    # grouped variant of the ported 18 net board
    lay = ported_layout(18)
    out.append(I("ported18_grp", lay, 10, groups=[i // 6 for i in range(18)]))
    return out


if __name__ == "__main__":
    d = sys.argv[1]
    os.makedirs(d, exist_ok=True)
    for inst in build_all():
        with open(os.path.join(d, inst["name"] + ".json"), "w") as f:
            json.dump(inst, f, indent=1)
    print("wrote %d instances to %s" % (len(build_all()), d))
