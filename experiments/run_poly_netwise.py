"""Net-wise SAT search for the polygon model (SAT side only).

Routes one copper contour at a time with the unchanged polyroute.Problem of
that net, plus exact constraints against the fixed contours and the pads of
all other nets.  Blocked nets rip up placed ones.  The combined result must
pass polyroute.verify() on the full layout; no hit means "unknown".

--box-first M tries the pad bounding box + M grid units before the whole
board.  This is only a search order (the unrestricted query follows).
Supports single-layer nets with fixed pads and no holes.
"""
import argparse
import json
import multiprocessing as mp
import os
import queue
import random
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import polyroute as pr


class OneNet(pr.Problem):
    """Contour of one net around fixed foreign segments and pads."""

    def __init__(self, layout, net, n_seg, fixed, xlim, ylim, min_l=1):
        self.foreign = [p for i, o in enumerate(layout.nets) if i != net for p in o.pads]
        self.fixed = fixed
        super().__init__(pr.Layout([layout.nets[net]], layout.xlim, layout.ylim), n_seg, min_l=min_l)
        self.layout.xlim, self.layout.ylim = xlim, ylim

    def build(self, b):
        cons = super().build(b)
        W = self.W
        # variables are referenced by name; Problem.build declared them
        ref = lambda name, w: pr.Term(b, name, w)
        n = self.n_seg[0]
        pts = [(ref(f"p0_{k}_x", W), ref(f"p0_{k}_y", W)) for k in range(n)]
        drs = [ref(f"d0_{k}", 3) for k in range(n)]
        ls = [ref(f"l0_{k}", W) for k in range(n)]
        labs = [b.ite(x < 0, -x, x) for x in ls]
        cont = {"pts": pts, "dr": drs, "l": ls, "labs": labs, "n": n, "tag": "0"}
        for (x, y, dr, ln) in self.fixed:
            for k in range(n):
                cons.append(pr.seg_collision_free(
                    b, pts[k][0], pts[k][1], drs[k], labs[k],
                    b.const(x, W), b.const(y, W), b.const(dr, 3), b.const(ln, W)))
        for p in self.foreign:
            cons.append(b.NOT(pr.point_in_net(b, b.const(p.x, W), b.const(p.y, W), [cont], W)))
        return cons


def solve_one(layout, net, n_seg, placed, box, tmp, timeout, min_l=1):
    """Returns {var: value} for net-local names, or None (unsat or timeout)."""
    W = pr.Problem(layout, n_seg).W   # width of the full board (8 or 16)
    fixed = [(pr.sgn8(s[f"p0_{k}_x"], W), pr.sgn8(s[f"p0_{k}_y"], W), s[f"d0_{k}"],
              abs(pr.sgn8(s[f"l0_{k}"], W))) for s in placed for k in range(n_seg)]
    xl, yl = layout.xlim, layout.ylim
    if box is not None:
        ps = layout.nets[net].pads
        xl = (max(xl[0], min(p.x for p in ps) - box), min(xl[1], max(p.x for p in ps) + box))
        yl = (max(yl[0], min(p.y for p in ps) - box), min(yl[1], max(p.y for p in ps) + box))
    prob = OneNet(layout, net, n_seg, fixed, xl, yl, min_l)
    assert prob.W == W
    st, _, out = pr.solve_cmd(prob, os.path.join(tmp, "one.smt2"), timeout=timeout, solver=pr.STP)
    if st == "error":
        raise RuntimeError(out[:300])
    return pr.parse_model_text(out, set(prob.varnames())) if st == "sat" else None


def search(layout, n_seg, box, call_timeout, seed, deadline, out, min_l=1):
    rng = random.Random(seed)
    T, calls = len(layout.nets), 0
    with tempfile.TemporaryDirectory() as tmp:
        while time.time() < deadline:
            todo, placed = list(range(T)), {}
            rng.shuffle(todo)
            for _ in range(6 * T):
                if not todo:
                    sol = {k.replace("0_", f"{i}_", 1): v
                           for i, s in placed.items() for k, v in s.items()}
                    out.put({"sol": sol, "seed": seed, "calls": calls})
                    return
                net, rip, s = todo.pop(0), [], None
                while s is None and time.time() < deadline:
                    obs = [q for j, q in placed.items() if j not in rip]
                    for bx in ([box, None] if box is not None else [None]):
                        left = deadline - time.time()
                        if left <= 0:
                            return
                        calls += 1
                        s = solve_one(layout, net, n_seg, obs, bx, tmp, min(call_timeout, left), min_l)
                        if s:
                            break
                    if s is None:
                        rest = [j for j in placed if j not in rip]
                        if not rest:
                            break
                        rip.append(rng.choice(rest))
                if s is None:
                    break
                for j in rip:
                    del placed[j]
                placed[net] = s
                todo += rip


def refine(layout, n_from, n_to, sol):
    """Raise the edge count from n_from to n_to without another SAT call.

    An edge of direction d is replaced by five edges d, d+s, d, d-s, d (s=+-1):
    a flat bump of one grid step.  Both end points and end directions stay, so
    each bump adds exactly four edges to a legal 45-degree contour.  Every bump
    is accepted only if the contour stays clear of all others and of itself.
    Returns the new solution or None.
    """
    W = pr.Problem(layout, n_from).W
    dirs = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]
    T = len(layout.nets)
    # contour = [(x, y, dr, length, turn)] ; turn = +-1 at the end of the edge
    conts = [[(pr.sgn8(sol[f"p{i}_{k}_x"], W), pr.sgn8(sol[f"p{i}_{k}_y"], W), sol[f"d{i}_{k}"] & 7,
               abs(pr.sgn8(sol[f"l{i}_{k}"], W)), 1 if pr.sgn8(sol[f"l{i}_{k}"], W) > 0 else -1)
              for k in range(n_from)] for i in range(T)]
    ends = lambda e: ((e[0], e[1]), (e[0] + dirs[e[2]][0] * e[3], e[1] + dirs[e[2]][1] * e[3]))

    def bump(i, k, a, s):
        x, y, d, ln, turn = conts[i][k]
        rest = ln - (2 if d % 2 == 0 else 1) - a      # advance of the two slopes
        if rest < 2:
            return None
        out = []
        for dr, l, t in ((d, a, s), ((d + s) & 7, 1, -s), (d, rest - 1, -s), ((d - s) & 7, 1, s), (d, 1, turn)):
            out.append((x, y, dr, l, t))
            x, y = x + dirs[dr][0] * l, y + dirs[dr][1] * l
        new = conts[i][:k] + out + conts[i][k + 1:]
        segs = [ends(e) for e in new]
        n = len(new)
        for m in range(k, k + 5):
            for v in segs[m]:
                if not (layout.xlim[0] <= v[0] <= layout.xlim[1] and layout.ylim[0] <= v[1] <= layout.ylim[1]):
                    return None
            for q in range(n):
                if q not in (m, (m + 1) % n, (m - 1) % n) and pr.seg_touch(*segs[m], *segs[q]):
                    return None
            for j in range(T):
                if j != i and any(pr.seg_touch(*segs[m], *ends(e)) for e in conts[j]):
                    return None
        # pads must stay on their side: inside their own, outside foreign contours
        pts = [(e[0], e[1]) for e in new]
        for j, net in enumerate(layout.nets):
            for p in net.pads:
                if any(pr.seg_touch((p.x, p.y), (p.x, p.y), *g) for g in segs) or \
                        bool(pr.point_in_poly_f(p.x, p.y, pts)) != (i == j):
                    return None
        return new
    if (n_to - n_from) % 4:
        return None
    for i in range(T):
        while len(conts[i]) < n_to:
            new = None
            for k in sorted(range(len(conts[i])), key=lambda k: -conts[i][k][3]):
                ln = conts[i][k][3]
                for a, s in ((a, s) for a in (max(1, ln // 3), 1, 2) for s in (1, -1)):
                    new = bump(i, k, a, s)
                    if new:
                        break
                if new:
                    break
            if not new:
                return None
            conts[i] = new
    m, out = (1 << W) - 1, {}
    for i, c in enumerate(conts):
        for k, (x, y, d, ln, t) in enumerate(c):
            out.update({f"p{i}_{k}_x": x & m, f"p{i}_{k}_y": y & m, f"d{i}_{k}": d, f"l{i}_{k}": (ln * t) & m})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--layout", choices=["bus", "staggered"], default="bus")
    ap.add_argument("--nets", type=int, default=2)
    ap.add_argument("--n-seg", type=int, default=24)
    ap.add_argument("--solve-seg", type=int, default=None,
                    help="solve with fewer edges, then refine() to --n-seg")
    ap.add_argument("--box-first", type=int, default=None)
    ap.add_argument("--call-timeout", type=float, default=15.0)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    lay = (pr.bus_layout if args.layout == "bus" else pr.staggered_layout)(args.nets)
    n_solve = args.solve_seg or args.n_seg
    t0 = time.perf_counter()
    q = mp.Queue()
    ps = [mp.Process(target=search, args=(lay, n_solve, args.box_first, args.call_timeout,
                                          args.seed * 1000 + k, time.time() + args.timeout, q))
          for k in range(args.jobs)]
    for p in ps:
        p.start()
    hit = None
    while hit is None:
        alive = any(p.is_alive() for p in ps)
        try:
            hit = q.get(timeout=0.1)
        except queue.Empty:
            if not alive:
                break
    if hit and n_solve != args.n_seg:
        sol = refine(lay, n_solve, args.n_seg, hit.pop("sol"))
        hit = {**hit, "sol": sol} if sol else None
    dt = time.perf_counter() - t0
    for p in ps:   # stop our own workers together with their STP child
        if p.is_alive():
            subprocess.run(["pkill", "-P", str(p.pid)])
            p.terminate()
    ok, metrics, problems = None, None, []
    if hit:
        rep = pr.verify(lay, args.n_seg, hit["sol"], W=pr.Problem(lay, args.n_seg).W)
        ok, metrics, problems = rep.ok, rep.metrics, rep.problems[:5]
    res = {"board": f"{args.layout}{args.nets}_s{args.n_seg}", "mode": "poly_netwise",
           "nets": args.nets, "n_seg": args.n_seg, "box_first": args.box_first, "solve_seg": n_solve,
           "jobs": args.jobs, "result": "sat" if ok else ("error" if hit else "unknown"),
           "verify_ok": ok, "problems": problems, "t_total_s": round(dt, 3),
           "metrics": metrics, **(hit or {"seed": args.seed})}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k not in ("sol", "metrics")}), flush=True)


if __name__ == "__main__":
    main()
