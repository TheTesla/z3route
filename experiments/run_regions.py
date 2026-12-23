"""Isolation routing with region_route.cpp (exact, any number of pads per net).

Same question as isolation_paths.py; every solution is filled up to a complete
partition (without --clearance) and checked by isolation_paths.verify().
"""
import argparse
import json
import os
import random
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import isolation_45_proto as iso


def binary():
    src, out = HERE + "/region_route.cpp", os.path.expanduser("~/.cache/z3route/region_route")
    if not os.path.exists(out) or os.path.getmtime(out) < os.path.getmtime(src):
        os.makedirs(os.path.dirname(out), exist_ok=True)
        subprocess.run(["g++", "-O3", "-march=native", "-std=c++20", "-static", src, "-o", f"{out}.{os.getpid()}"], check=True)
        os.replace(f"{out}.{os.getpid()}", out)
    return out


def text(W, H, T, pads, clearance):
    """Input of the solver; also square and neighbours of its nodes."""
    faces, fsq, _, _, nbrs = iso.build_faces(W, H)
    if W > H:                                             # squares in the order of the shorter side: shorter front in the solver
        order = [4 * (y * W + x) + k for x in range(W) for y in range(H) for k in range(4)]
        new = {f: k for k, f in enumerate(order)}
        faces, fsq, nbrs = [faces[f] for f in order], [fsq[f] for f in order], [[new[g] for g in nbrs[f]] for f in order]
    pid = {}
    res = [[pid.setdefault(v, len(pid)) for v in tri] for tri in faces] if clearance else [[f] for f in range(len(faces))]
    of = {}
    for f, s in enumerate(fsq):
        of.setdefault(tuple(s), []).append(f)
    w, h = W - 1, H - 1
    rim = lambda x, y: y if x == 0 else h + x if y == h else 2 * h + w - y if x == w else 2 * h + 2 * w - x if y == 0 else -1
    row = lambda v: f"{len(v)} " + " ".join(map(str, v))
    lines = [f"{len(faces)} {len(pid) if clearance else len(faces)} {T}"] + [row(r) + " " + row(n) for r, n in zip(res, nbrs)]
    for t in range(T):
        sq = [of[tuple(q)] for q in pads[t]]
        lines += [row(sum(sq, [])), row([s[0] for s in sq]) + " " + " ".join(str(rim(*q)) for q in pads[t])]
    return "\n".join(lines) + "\n", fsq, nbrs


def solve(W, H, T, pads, clearance=False, timeout=60.0, seed=0, only=0):
    """Returns (result dict of the solver, labels or None)."""
    inp, fsq, nbrs = text(W, H, T, pads, clearance)
    r = subprocess.run([binary(), str(timeout), str(seed), str(only)], input=inp, capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    if d["result"] != "sat":
        return d, None
    labels = [None] * len(fsq)
    for t, fs in enumerate(d["nets"]):
        for f in fs:
            labels[f] = t
    for f, s in enumerate(fsq):       # whole pad squares
        for t in range(T):
            if tuple(s) in map(tuple, pads[t]):
                labels[f] = t
    where = {}                                            # back to the order of build_faces
    for f in range(len(fsq)):
        x, y = fsq[f]
        where[f] = 4 * (y * W + x) + f % 4
    done = lambda lab: [x for _, x in sorted(zip(where.values(), lab))]
    if clearance:
        return d, done([T if x is None else x for x in labels])
    rng, front = random.Random(0), [f for f, x in enumerate(labels) if x is not None]
    while front:                                          # the rest goes to neighbours
        f = front.pop(rng.randrange(len(front)))
        for g in nbrs[f]:
            if labels[g] is None:
                labels[g] = labels[f]
                front.append(g)
    return d, done(labels)


if __name__ == "__main__":
    from isolation_paths import make_case, verify
    ap = argparse.ArgumentParser()
    ap.add_argument("cases", nargs="+")
    ap.add_argument("--clearance", action="store_true")
    ap.add_argument("--timeout", type=float, default=60)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--only", type=int, default=0, help="1: clause learning alone, 2: sweep alone")
    a = ap.parse_args()
    for c in a.cases:
        W, H, T, pads = make_case(c)
        d, lab = solve(W, H, T, pads, a.clearance, a.timeout, a.seed, a.only)
        d.pop("nets")
        print(json.dumps({"case": c, "clearance": a.clearance, "verify_ok": not verify(W, H, T, pads, lab, a.clearance) if lab else None, **d}), flush=True)
