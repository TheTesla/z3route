"""Scalable heuristic grid router prototype (not the exact SAT model).

This is a new scalability track for large boards (hundreds/thousands of nets):
sequential 8-neighbour A* on a raster grid with optional layers/vias, node and
diagonal-edge occupancy.  It is explicitly heuristic (order-dependent) and is
verified geometrically for endpoints, legal 45-degree grid steps, no shared
vertices and no crossing diagonal edges on the same layer.

CLI examples:
  python experiments/grid_router.py --mode crossing --nets 2 --layers 1
  python experiments/grid_router.py --mode crossing --nets 2 --layers 2
  python experiments/grid_router.py --mode bus --nets 1000 --layers 1 \
      --out results/runs/grid_bus1000.json
"""
import argparse
import heapq
import json
import math
import os
import random
import time

DIRS8 = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]


def octile(a, b):
    dx = abs(a[0] - b[0])
    dy = abs(a[1] - b[1])
    return 10 * (max(dx, dy) + 0.41421356 * min(dx, dy))


def diag_key(layer, p, q):
    x1, y1 = p
    x2, y2 = q
    x0 = min(x1, x2)
    y0 = min(y1, y2)
    orient = "\\" if (x2 - x1) * (y2 - y1) > 0 else "/"
    return (layer, x0, y0, orient)


class Router:
    def __init__(self, width, height, layers=1, via_cost=40, weight=1.0,
                 conflict_penalty=200):
        self.width = width
        self.height = height
        self.layers = layers
        self.via_cost = via_cost
        self.weight = weight
        self.conflict_penalty = conflict_penalty
        self.node_occ = {}          # (layer,x,y) -> net id
        self.diag_occ = {}          # (layer,x0,y0) -> '/' or '\\'
        self.net_terms = {}         # (layer,x,y) -> net id (terminals only)
        self.paths = {}

    def inside(self, x, y, layer):
        return 0 <= layer < self.layers and 0 <= x < self.width and 0 <= y < self.height

    def route_net(self, nid, start, goal, soft=False, conflict_penalty=None):
        """start/goal = (layer,x,y). Returns list of points or None.

        soft=True permits occupied nodes at a high penalty (rip-up search).
        """
        if start == goal:
            return [start]
        if conflict_penalty is None:
            conflict_penalty = self.conflict_penalty
        blocked = set(self.node_occ)
        # terminals of other nets are obstacles
        for term, owner in self.net_terms.items():
            if owner != nid:
                blocked.add(term)
        if not soft and (start in blocked or goal in blocked):
            return None

        def h(node):
            l, x, y = node
            return (octile((x, y), (goal[1], goal[2])) +
                    abs(l - goal[0]) * self.via_cost) * self.weight

        frontier = [(h(start), 0.0, start)]
        gscore = {start: 0.0}
        parent = {start: None}
        found = False
        while frontier:
            f, g, cur = heapq.heappop(frontier)
            if g > gscore.get(cur, math.inf) + 1e-9:
                continue
            if cur == goal:
                found = True
                break
            l, x, y = cur
            for dx, dy in DIRS8:
                nx, ny = x + dx, y + dy
                if not self.inside(nx, ny, l):
                    continue
                nxt = (l, nx, ny)
                if not soft and nxt in blocked:
                    continue
                cost = 10 if dx == 0 or dy == 0 else 14
                if soft and (nxt in self.node_occ or nxt in self.net_terms):
                    cost += conflict_penalty
                if dx and dy:
                    sq = (l, min(x, nx), min(y, ny))
                    orient = "\\" if dx * dy > 0 else "/"
                    prev = self.diag_occ.get(sq)
                    if prev is not None and prev != orient:
                        continue
                ng = g + cost
                if ng < gscore.get(nxt, math.inf) - 1e-9:
                    gscore[nxt] = ng
                    parent[nxt] = cur
                    heapq.heappush(frontier, (ng + h(nxt), ng, nxt))
            if self.layers > 1:
                for dl in (-1, 1):
                    nl = l + dl
                    if not (0 <= nl < self.layers):
                        continue
                    nxt = (nl, x, y)
                    if not soft and nxt in blocked:
                        continue
                    ng = g + self.via_cost
                    if soft and (nxt in self.node_occ or nxt in self.net_terms):
                        ng += conflict_penalty
                    if ng < gscore.get(nxt, math.inf) - 1e-9:
                        gscore[nxt] = ng
                        parent[nxt] = cur
                        heapq.heappush(frontier, (ng + h(nxt), ng, nxt))
        if not found:
            return None
        path = []
        cur = goal
        while cur is not None:
            path.append(cur)
            cur = parent[cur]
        path.reverse()
        return path

    def commit(self, nid, path):
        if path is None:
            return False
        for node in path:
            if node in self.node_occ and self.node_occ[node] != nid:
                raise RuntimeError("node conflict")
            self.node_occ[node] = nid
        for p, q in zip(path, path[1:]):
            if p[0] == q[0] and p[1] != q[1] and p[2] != q[2]:
                key = diag_key(p[0], (p[1], p[2]), (q[1], q[2]))
                self.diag_occ[key[:3]] = key[3]
        self.paths[nid] = path
        self.net_terms[path[0]] = nid
        self.net_terms[path[-1]] = nid
        return True

    def remove_path(self, nid):
        path = self.paths.pop(nid, None)
        if path is None:
            return
        for node in path:
            if self.node_occ.get(node) == nid:
                del self.node_occ[node]
        for p, q in zip(path, path[1:]):
            if p[0] == q[0] and p[1] != q[1] and p[2] != q[2]:
                key = diag_key(p[0], (p[1], p[2]), (q[1], q[2]))
                if self.diag_occ.get(key[:3]) == key[3]:
                    del self.diag_occ[key[:3]]
        for node in (path[0], path[-1]):
            if self.net_terms.get(node) == nid:
                del self.net_terms[node]


def compress_path(path):
    if len(path) <= 2:
        return path
    out = [path[0]]
    for i in range(1, len(path) - 1):
        a, b, c = out[-1], path[i], path[i + 1]
        same = (b[0] == a[0] == c[0] and
                (b[1] - a[1], b[2] - a[2]) == (c[1] - b[1], c[2] - b[2]))
        if not same:
            out.append(b)
    out.append(path[-1])
    return out


def verify_board(width, height, layers, nets, paths):
    problems = []
    used_nodes = {}
    used_diag = {}
    for nid, path in paths.items():
        if not path:
            problems.append(f"net {nid}: empty")
            continue
        s, g = nets[nid]
        if path[0] != s or path[-1] != g:
            problems.append(f"net {nid}: wrong endpoints")
        for node in path:
            l, x, y = node
            if not (0 <= l < layers and 0 <= x < width and 0 <= y < height):
                problems.append(f"net {nid}: off board {node}")
            if node in used_nodes and used_nodes[node] != nid:
                problems.append(f"net {nid}: shares node {node} with {used_nodes[node]}")
            used_nodes[node] = nid
        for p, q in zip(path, path[1:]):
            dl, dx, dy = q[0] - p[0], q[1] - p[1], q[2] - p[2]
            if not ((dl == 0 and max(abs(dx), abs(dy)) == 1) or
                    (dl in (-1, 1) and dx == 0 and dy == 0)):
                problems.append(f"net {nid}: illegal step {p}->{q}")
                continue
            if dl == 0 and dx and dy:
                key = diag_key(p[0], (p[1], p[2]), (q[1], q[2]))
                prev = used_diag.get(key[:3])
                if prev is not None and prev[1] != nid and prev[0] != key[3]:
                    problems.append(f"net {nid}: crossing diagonal at {key[:3]} with net {prev[1]}")
                used_diag[key[:3]] = (key[3], nid)
    return problems


def make_instance(mode, n_nets, layers, width, height):
    nets = []
    if mode == "crossing":
        nets = [((0, 4, 10), (0, width - 10, height - 10)),
                ((0, 4, height - 10), (0, width - 10, 10))]
        if n_nets > 2:
            raise SystemExit("crossing supports --nets 2")
    elif mode == "bus":
        pitch = max(2, int(min(4, (height - 10) // max(1, n_nets))))
        y0 = 4
        for i in range(n_nets):
            y = y0 + i * pitch
            if y >= height - 4:
                raise SystemExit(f"bus needs more height (nets={n_nets}, height={height})")
            nets.append(((0, 4, y), (0, width - 4, y)))
    elif mode == "random":
        # deterministic pseudo-random endpoints on the first layer;
        # terminals are unique cells (no duplicate pads)
        cells = [(x, y) for x in range(2, width - 2) for y in range(2, height - 2)]
        if 2 * n_nets > len(cells):
            raise SystemExit("random: not enough grid cells for unique terminals")
        rng = random.Random(12345 + 1000 * n_nets + 31 * width + 17 * height)
        chosen = rng.sample(cells, 2 * n_nets)
        for i in range(n_nets):
            (x0, y0), (x1, y1) = chosen[2 * i], chosen[2 * i + 1]
            nets.append(((0, x0, y0), (0, x1, y1)))
    else:
        raise SystemExit("unknown mode")
    return nets


def run(mode, n_nets, layers, width, height, timeout=None, weight=1.0, via_cost=40, conflict_penalty=200, max_passes=5):
    nets = make_instance(mode, n_nets, layers, width, height)
    r = Router(width, height, layers, via_cost=via_cost, weight=weight,
               conflict_penalty=conflict_penalty)
    t0 = time.perf_counter()
    # route shorter nets first; deterministic tie-break by id
    order = sorted(range(len(nets)),
                   key=lambda i: (abs(nets[i][0][1] - nets[i][1][1]) + abs(nets[i][0][2] - nets[i][1][2]), i))
    failed = []
    for nid in order:
        s, g = nets[nid]
        path = r.route_net(nid, s, g)
        if path is not None and r.commit(nid, path):
            pass
        else:
            failed.append(nid)
    passes = 0
    while failed and passes < max_passes:
        passes += 1
        new_failed = []
        ripped_queue = []
        for nid in failed:
            s, g = nets[nid]
            path = r.route_net(nid, s, g, soft=True)
            if path is None:
                new_failed.append(nid)
                continue
            owners = sorted({r.node_occ[node] for node in path
                             if node in r.node_occ and r.node_occ[node] != nid})
            for own in owners:
                r.remove_path(own)
            if not r.commit(nid, path):
                new_failed.append(nid)
                continue
            ripped_queue.extend(owners)
        for nid in sorted(set(ripped_queue)):
            if nid in r.paths:
                continue
            s, g = nets[nid]
            path = r.route_net(nid, s, g)
            if path is not None and r.commit(nid, path):
                pass
            else:
                new_failed.append(nid)
        failed = sorted(set(new_failed))
    routed = len(r.paths)
    wall = time.perf_counter() - t0
    full_paths = {i: list(p) for i, p in r.paths.items()}
    paths = {i: compress_path(p) for i, p in r.paths.items()}
    total_length = 0.0
    vias = 0
    for path in full_paths.values():
        for p, q in zip(path, path[1:]):
            if p[0] != q[0]:
                vias += 1
            else:
                total_length += math.hypot(q[1] - p[1], q[2] - p[2])
    # verify exact unit-step paths before compression (same geometry)
    probs = verify_board(width, height, layers, nets, full_paths)
    return {
        "mode": mode, "nets": len(nets), "routed": routed, "layers": layers,
        "width": width, "height": height, "wall_s": round(wall, 3),
        "ripup_passes": passes, "failed": failed[:8],
        "verify_ok": not probs, "problems": probs[:8],
        "total_length": round(total_length, 2), "vias": vias,
        "paths": paths,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["crossing", "bus", "random"], default="bus")
    ap.add_argument("--nets", type=int, default=10)
    ap.add_argument("--layers", type=int, default=1)
    ap.add_argument("--width", type=int, default=80)
    ap.add_argument("--height", type=int, default=80)
    ap.add_argument("--weight", type=float, default=1.0)
    ap.add_argument("--via-cost", type=float, default=40)
    ap.add_argument("--conflict-penalty", type=float, default=200)
    ap.add_argument("--max-passes", type=int, default=5)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    res = run(args.mode, args.nets, args.layers, args.width, args.height,
              weight=args.weight, via_cost=args.via_cost,
              conflict_penalty=args.conflict_penalty,
              max_passes=args.max_passes)
    meta = {k: v for k, v in res.items() if k != "paths"}
    print(json.dumps(meta), flush=True)
    if args.out:
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
        json.dump(res, open(args.out, "w"), indent=1)


if __name__ == "__main__":
    main()
