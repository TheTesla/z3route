"""45-degree dual-partition isolation prototype (four triangles per square).

Each unit square is split at its centre into four triangles, so every face
edge is horizontal, vertical or 45-degree diagonal.  All triangles are
assigned to a net (regions abut, no empty gaps); pads fix all four triangles
of their square; connectivity via descending root distance; separator edges
are the shared triangle edges between different net labels (each counted
once).  This is still a small feasibility prototype, not integrated with the
SA9 polygon solver; clearance/width and layers are not modelled yet.
"""
import argparse
import json
import os
import time
from collections import deque

import z3


def make_case(name):
    if name == "two45":
        W, H, T = 6, 4, 2
        pads = {0: [(1, 1)], 1: [(4, 2)]}
    elif name == "shuffle3_45":
        W, H, T = 8, 6, 3
        pads = {0: [(1, 1), (6, 4)], 1: [(1, 3), (6, 1)], 2: [(1, 5), (6, 3)]}
    elif name == "shuffle3_big":
        W, H, T = 10, 8, 3
        pads = {0: [(1, 2), (8, 6)], 1: [(1, 4), (8, 2)], 2: [(1, 6), (8, 4)]}
    elif name == "shuffle4_45":
        W, H, T = 8, 8, 4
        pads = {0: [(1, 1), (6, 5)], 1: [(1, 3), (6, 7)],
                2: [(1, 5), (6, 1)], 3: [(1, 7), (6, 3)]}
    else:
        raise ValueError(name)
    return W, H, T, pads


def build_faces(W, H):
    faces = []  # list of list of (x,y) vertices
    face_square = []
    face_side = []
    for sy in range(H):
        for sx in range(W):
            cx, cy = sx + 0.5, sy + 0.5
            c = (cx, cy)
            tris = [
                [(sx, sy), (sx + 1, sy), c],                 # bottom
                [(sx + 1, sy), (sx + 1, sy + 1), c],         # right
                [(sx + 1, sy + 1), (sx, sy + 1), c],         # top
                [(sx, sy + 1), (sx, sy), c],                 # left
            ]
            for k, tri in enumerate(tris):
                faces.append(tri)
                face_square.append((sx, sy))
                face_side.append(k)
    # canonical edges -> incident faces
    def ekey(a, b):
        return (a, b) if a <= b else (b, a)
    edges = {}
    for fi, tri in enumerate(faces):
        for i in range(3):
            a, b = tri[i], tri[(i + 1) % 3]
            edges.setdefault(ekey(a, b), []).append(fi)
    nbrs = [[] for _ in faces]
    for e, fs in edges.items():
        if len(fs) == 2:
            a, b = fs
            nbrs[a].append(b); nbrs[b].append(a)
    return faces, face_square, face_side, edges, nbrs


class BitwuzlaSolver:
    """Minimal z3.Solver look-alike: z3 only builds the terms, Bitwuzla solves."""

    def __init__(self, timeout):
        self.s, self.timeout = z3.Solver(), timeout

    def add(self, *cons):
        self.s.add(*cons)

    def assertions(self):
        return self.s.assertions()

    def check(self):
        import tempfile
        import bitwuzla
        opts = bitwuzla.Options()
        opts.set(bitwuzla.Option.PRODUCE_MODELS, True)
        parser = bitwuzla.Parser(bitwuzla.TermManager(), opts)
        end = time.perf_counter() + self.timeout
        parser.configure_terminator(lambda: time.perf_counter() > end)
        with tempfile.NamedTemporaryFile("w", suffix=".smt2") as f:
            f.write("(set-logic QF_BV)\n" + self.s.to_smt2().replace("(check-sat)", ""))
            f.flush()
            parser.parse(f.name, parse_only=True, parse_file=True)
        self.bw = parser.bitwuzla()
        self.decls = {str(d.symbol()): d for d in parser.get_declared_funs()}
        return {bitwuzla.Result.SAT: z3.sat, bitwuzla.Result.UNSAT: z3.unsat}.get(
            self.bw.check_sat(), z3.unknown)

    def model(self):
        return self

    def eval(self, v):
        val = int(str(self.bw.get_value(self.decls[str(v)]).value()), 2)
        return z3.BitVecVal(val, v.size())


def face_fan(v, fis, faces, W, H):
    """Faces around vertex v in angular order.

    Angles are taken relative to the board centre so that the +-180 degree
    jump of atan2 falls outside the board for border vertices (it used to split
    the fan at the right border and made --no-pinch check the wrong triples).
    """
    import math
    base = math.atan2(H / 2 - v[1], W / 2 - v[0])

    def ang(fi):
        cx = sum(p[0] for p in faces[fi]) / 3.0 - v[0]
        cy = sum(p[1] for p in faces[fi]) / 3.0 - v[1]
        return (math.atan2(cy, cx) - base + math.pi) % (2 * math.pi)
    return sorted(fis, key=ang)


def solve_case(W, H, T, pads, timeout=40.0, clearance=False, no_pinch=False, tactic=False,
               backend="z3"):
    faces, fsq, fside, edges, nbrs = build_faces(W, H)
    N = len(faces)
    iso = T if clearance else None
    max_lab = T if clearance else T - 1
    lab_w = max(1, max_lab.bit_length())
    dist_w = max(1, (N - 1).bit_length())
    lab = [z3.BitVec(f"lab_{i}", lab_w) for i in range(N)]
    dist = [z3.BitVec(f"dist_{i}", dist_w) for i in range(N)]
    if backend == "bitwuzla":
        s = BitwuzlaSolver(timeout)
    elif tactic:
        t = z3.Then("simplify", "propagate-values", "solve-eqs", "bit-blast", "aig", "sat")
        s = t.solver()
    else:
        s = z3.SolverFor("QF_BV")
    for i in range(N):
        s.add(z3.ULE(lab[i], z3.BitVecVal(max_lab, lab_w)))
    if clearance:
        iso_v = z3.BitVecVal(iso, lab_w)
        for e, fs in edges.items():
            if len(fs) == 2:
                a, b = fs
                s.add(z3.Or(lab[a] == lab[b], lab[a] == iso_v, lab[b] == iso_v))
    def faces_of_square(sx, sy):
        return [i for i, q in enumerate(fsq) if q == (sx, sy)]
    roots = {}
    for t, pts in pads.items():
        for (sx, sy) in pts:
            for fi in faces_of_square(sx, sy):
                s.add(lab[fi] == z3.BitVecVal(t, lab_w))
        root = faces_of_square(*pts[0])[0]  # bottom triangle of first pad
        roots[t] = root
        s.add(dist[root] == z3.BitVecVal(0, dist_w))
    for t in range(T):
        root = roots[t]
        for i in range(N):
            if i == root:
                continue
            conds = [z3.And(lab[n] == z3.BitVecVal(t, lab_w),
                            z3.ULT(dist[n], dist[i])) for n in nbrs[i]]
            s.add(z3.Implies(lab[i] == z3.BitVecVal(t, lab_w), z3.Or(conds)))
    if no_pinch:
        from collections import defaultdict
        around = defaultdict(list)
        for fi, tri in enumerate(faces):
            for v in tri:
                around[v].append(fi)
        for v, fis in around.items():
            if len(fis) < 4:
                continue
            fis = face_fan(v, fis, faces, W, H)
            d = len(fis)
            border = (v[0] in (0, W) or v[1] in (0, H))
            for t in range(T):
                tv = z3.BitVecVal(t, lab_w)
                if border:
                    # outside the board there is no face: linear contiguity
                    # (forbid t, not-t, t in the sorted interior fan)
                    for i in range(d):
                        for j in range(i + 1, d):
                            for k in range(j + 1, d):
                                s.add(z3.Not(z3.And(lab[fis[i]] == tv,
                                                    lab[fis[j]] != tv,
                                                    lab[fis[k]] == tv)))
                else:
                    trs = []
                    for k in range(d):
                        a = fis[k]; b = fis[(k + 1) % d]
                        trs.append(z3.And(lab[a] == tv, lab[b] != tv))
                    for i in range(d):
                        for j in range(i + 1, d):
                            s.add(z3.Not(z3.And(trs[i], trs[j])))
    t0 = time.perf_counter()
    r = s.check()
    wall = time.perf_counter() - t0
    meta = {"result": str(r), "wall_s": round(wall, 3), "W": W, "H": H, "T": T,
            "backend": backend,
            "clearance": clearance, "no_pinch": no_pinch, "n_faces": N,
            "n_constraints": len(s.assertions()),
            "pads": {str(k): v for k, v in pads.items()}}
    if r != z3.sat:
        return meta, None, edges, faces
    m = s.model()
    labels = [m.eval(lab[i]).as_long() for i in range(N)]
    return meta, labels, edges, faces


def verify_labels(W, H, T, pads, faces, fsq, edges, nbrs, labels, clearance=False):
    problems = []
    N = len(faces)
    max_lab = T if clearance else T - 1
    if len(labels) != N or any(l < 0 or l > max_lab for l in labels):
        return ["label range"]
    if clearance:
        for e, fs in edges.items():
            if len(fs) == 2:
                a, b = fs
                la, lb = labels[a], labels[b]
                if la != lb and la != T and lb != T:
                    problems.append(f"net-net contact {e} {la}/{lb}")
    def faces_of_square(sx, sy):
        return [i for i, q in enumerate(fsq) if q == (sx, sy)]
    for t, pts in pads.items():
        for (sx, sy) in pts:
            for fi in faces_of_square(sx, sy):
                if labels[fi] != t:
                    problems.append(f"pad square ({sx},{sy}) face {fi} not net {t}")
        root = faces_of_square(*pts[0])[0]
        if labels[root] != t:
            problems.append(f"net {t} root wrong")
            continue
        seen = {root}; q = deque([root])
        while q:
            i = q.popleft()
            for j in nbrs[i]:
                if j not in seen and labels[j] == t:
                    seen.add(j); q.append(j)
        others = [i for i, l in enumerate(labels) if l == t]
        if len(seen) != len(others):
            problems.append(f"net {t} disconnected {len(seen)}/{len(others)}")
    return problems



def extract_region_boundaries(faces, edges, labels, T):
    """Extract directed boundary loops (copper contours) for each net.
    Returns {t: {"loops": [...], "problems": [...], "all_45": bool}}.
    Coordinates are scaled by 2 to the integer lattice."""
    from collections import defaultdict
    out = {}
    for t in range(T):
        dir_edges = []
        for e, fs in edges.items():
            for fi in fs:
                if labels[fi] != t:
                    continue
                tri = faces[fi]
                for k in range(3):
                    a, b = tri[k], tri[(k + 1) % 3]
                    if (a, b) == e or (b, a) == e:
                        others = [g for g in fs if g != fi]
                        if not others or labels[others[0]] != t:
                            dir_edges.append((a, b))
                        break
        import math
        out_edges = defaultdict(list)
        for a, b in dir_edges:
            out_edges[a].append(b)
        loops, problems = [], []
        remaining = set(dir_edges)
        while remaining:
            a, b = next(iter(remaining))
            remaining.remove((a, b))
            start_v = a
            cur = b
            prev = a
            loop = [a]
            while True:
                if cur == start_v:
                    break
                loop.append(cur)
                cands = [nb for nb in out_edges.get(cur, []) if (cur, nb) in remaining]
                if not cands:
                    problems.append(["open", cur])
                    break
                # choose the first outgoing edge clockwise from the reverse edge
                # (keeps the net region on the left and resolves pinches into
                # simple loops instead of arbitrary zig-zags)
                vx, vy = cur[0] - prev[0], cur[1] - prev[1]
                rev_ang = math.atan2(-vy, -vx)
                def cw_delta(nb):
                    ang = math.atan2(nb[1] - cur[1], nb[0] - cur[0])
                    d = (rev_ang - ang) % (2 * math.pi)
                    return 2 * math.pi if d == 0 else d
                nb = min(cands, key=cw_delta)
                remaining.remove((cur, nb))
                if len(out_edges[cur]) > 1:
                    problems.append(["pinch", cur, len(out_edges[cur])])
                prev, cur = cur, nb
                if len(loop) > 10000:
                    problems.append(["too_long"])
                    break
            loops.append(loop)
        all45 = True
        unique_vertices = True
        scaled_loops = []
        area_signed = 0.0
        seen_vertices = set()
        for loop in loops:
            if len(set(loop)) != len(loop):
                unique_vertices = False
                problems.append(["repeat_vertex"])
            for v in loop:
                if v in seen_vertices:
                    unique_vertices = False
                    problems.append(["loops_share_vertex", v])
                seen_vertices.add(v)
            pts2 = [(int(2 * x), int(2 * y)) for x, y in loop]
            scaled_loops.append(pts2)
            for p, q in zip(pts2, pts2[1:] + pts2[:1]):
                dx, dy = q[0] - p[0], q[1] - p[1]
                if not (dx == 0 or dy == 0 or abs(dx) == abs(dy)):
                    all45 = False
            # shoelace on the x2-scaled lattice; divide by 4 to get unit-grid area
            poly = pts2
            a = 0.0
            for i in range(len(poly)):
                x1, y1 = poly[i]
                x2, y2 = poly[(i + 1) % len(poly)]
                a += x1 * y2 - x2 * y1
            area_signed += a / 8.0
        out[t] = {"loops": scaled_loops, "problems": problems,
                  "all_45": all45, "unique_vertices": unique_vertices,
                  "area": round(area_signed, 3)}
    return out

def render(W, H, T, faces, edges, labels, pads, out_prefix, clearance=False):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import PolyCollection, LineCollection
    cmap = plt.get_cmap("tab10")
    fig, ax = plt.subplots(figsize=(max(4, W / 1.5), max(3, H / 1.5)), dpi=160)
    polys = [faces[i] for i in range(len(faces))]
    cols = [("0.82" if clearance and labels[i] == T else cmap(labels[i] % 10))
            for i in range(len(faces))]
    ax.add_collection(PolyCollection(polys, facecolors=cols, edgecolors="none", alpha=0.45))
    cuts = []
    for e, fs in edges.items():
        if len(fs) == 2:
            la, lb = labels[fs[0]], labels[fs[1]]
            if clearance:
                if (la == T) != (lb == T) and la != lb:
                    cuts.append([e[0], e[1]])
            elif la != lb:
                cuts.append([e[0], e[1]])
    if cuts:
        ax.add_collection(LineCollection(cuts, colors="black", linewidths=1.8))
    for t, pts in pads.items():
        ax.scatter([x + 0.5 for x, y in pts], [y + 0.5 for x, y in pts],
                   s=55, c=[cmap(t % 10)], edgecolor="black", zorder=5,
                   label=f"net {t}")
    ax.set_xlim(0, W); ax.set_ylim(0, H); ax.set_aspect("equal")
    ax.invert_yaxis(); ax.set_xticks(range(W + 1)); ax.set_yticks(range(H + 1))
    ax.grid(True, lw=0.2, alpha=0.3)
    ax.set_title(f"45-deg isolation partition {W}x{H} squares, {T} nets, cuts={len(cuts)}")
    ax.legend(loc="upper right", fontsize=8)
    os.makedirs(os.path.dirname(out_prefix), exist_ok=True)
    fig.savefig(out_prefix + ".png", bbox_inches="tight")
    fig.savefig(out_prefix + ".svg", bbox_inches="tight")
    plt.close(fig)
    return len(cuts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", default="shuffle3_45", choices=["two45", "shuffle3_45", "shuffle3_big", "shuffle4_45"])
    ap.add_argument("--out", default="results/isolation45_shuffle3_demo_20261222")
    ap.add_argument("--clearance", action="store_true")
    ap.add_argument("--no-pinch", action="store_true")
    ap.add_argument("--tactic", action="store_true")
    ap.add_argument("--backend", choices=["z3", "bitwuzla"], default="z3")
    ap.add_argument("--timeout", type=float, default=60.0, help="Bitwuzla solve limit")
    args = ap.parse_args()
    W, H, T, pads = make_case(args.case)
    meta, labels, edges, faces = solve_case(W, H, T, pads, clearance=args.clearance,
                                            no_pinch=args.no_pinch,
                                            tactic=args.tactic, backend=args.backend,
                                            timeout=args.timeout)
    if meta["result"] == "sat":
        _, fsq, _, _, nbrs = build_faces(W, H)
        probs = verify_labels(W, H, T, pads, faces, fsq, edges, nbrs, labels,
                              clearance=args.clearance)
        meta["verify_ok"] = not probs
        meta["problems"] = probs[:8]
        meta["separator_edges"] = render(W, H, T, faces, edges, labels, pads,
                                         args.out, clearance=args.clearance)
        bnd = extract_region_boundaries(faces, edges, labels, T)
        meta["region_boundaries"] = bnd
        meta["region_boundary_edges"] = sum(
            len(loop) for v in bnd.values() for loop in v["loops"])
        with open(args.out + ".json", "w") as f:
            json.dump(meta, f, indent=2)
    print(json.dumps(meta, indent=2), flush=True)


if __name__ == "__main__":
    main()
