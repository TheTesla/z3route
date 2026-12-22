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

    def __init__(self, layout, net, n_seg, fixed, xlim, ylim):
        self.foreign = [p for i, o in enumerate(layout.nets) if i != net for p in o.pads]
        self.fixed = fixed
        super().__init__(pr.Layout([layout.nets[net]], layout.xlim, layout.ylim), n_seg)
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


def solve_one(layout, net, n_seg, placed, box, tmp, timeout):
    """Returns {var: value} for net-local names, or None (unsat or timeout)."""
    W = pr.Problem(layout, n_seg).W   # width of the full board (8 or 16)
    fixed = [(pr.sgn8(s[f"p0_{k}_x"], W), pr.sgn8(s[f"p0_{k}_y"], W), s[f"d0_{k}"],
              abs(pr.sgn8(s[f"l0_{k}"], W))) for s in placed for k in range(n_seg)]
    xl, yl = layout.xlim, layout.ylim
    if box is not None:
        ps = layout.nets[net].pads
        xl = (max(xl[0], min(p.x for p in ps) - box), min(xl[1], max(p.x for p in ps) + box))
        yl = (max(yl[0], min(p.y for p in ps) - box), min(yl[1], max(p.y for p in ps) + box))
    prob = OneNet(layout, net, n_seg, fixed, xl, yl)
    assert prob.W == W
    st, _, out = pr.solve_cmd(prob, os.path.join(tmp, "one.smt2"), timeout=timeout, solver=pr.STP)
    if st == "error":
        raise RuntimeError(out[:300])
    return pr.parse_model_text(out, set(prob.varnames())) if st == "sat" else None


def search(layout, n_seg, box, call_timeout, seed, deadline, out):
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
                        s = solve_one(layout, net, n_seg, obs, bx, tmp, min(call_timeout, left))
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--layout", choices=["bus", "staggered"], default="bus")
    ap.add_argument("--nets", type=int, default=2)
    ap.add_argument("--n-seg", type=int, default=24)
    ap.add_argument("--box-first", type=int, default=None)
    ap.add_argument("--call-timeout", type=float, default=15.0)
    ap.add_argument("--jobs", type=int, default=1)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    lay = (pr.bus_layout if args.layout == "bus" else pr.staggered_layout)(args.nets)
    t0 = time.perf_counter()
    q = mp.Queue()
    ps = [mp.Process(target=search, args=(lay, args.n_seg, args.box_first, args.call_timeout,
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
           "nets": args.nets, "n_seg": args.n_seg, "box_first": args.box_first,
           "jobs": args.jobs, "result": "sat" if ok else ("error" if hit else "unknown"),
           "verify_ok": ok, "problems": problems, "t_total_s": round(dt, 3),
           "metrics": metrics, **(hit or {"seed": args.seed})}
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k not in ("sol", "metrics")}), flush=True)


if __name__ == "__main__":
    main()
