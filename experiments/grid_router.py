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
    def __init__(self, width, height, layers=1, via_cost=40):
        self.width = width
        self.height = height
        self.layers = layers
        self.via_cost = via_cost
        self.node_occ = {}          # (layer,x,y) -> net id
        self.diag_occ = {}          # (layer,x0,y0) -> '/' or '\\'
        self.net_terms = {}         # (layer,x,y) -> net id (terminals only)
        self.paths = {}

    def inside(self, x, y, layer):
        return 0 <= layer < self.layers and 0 <= x < self.width and 0 <= y < self.height

    def route_net(self, nid, start, goal):
        """start/goal = (layer,x,y). Returns list of points or None."""
        if start == goal:
            return [start]
        blocked = set(self.node_occ)
        # terminals of other nets are obstacles
        for term, owner in self.net_terms.items():
            if owner != nid:
                blocked.add(term)
        if start in blocked or goal in blocked:
            return None

        def h(node):
            l, x, y = node
            return octile((x, y), (goal[1], goal[2])) + abs(l - goal[0]) * self.via_cost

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
                if nxt in blocked:
                    continue
                cost = 10 if dx == 0 or dy == 0 else 14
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
                    if nxt in blocked:
                        continue
                    ng = g + self.via_cost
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
        # deterministic pseudo-random endpoints on the first layer
        for i in range(n_nets):
            x0 = 2 + (i * 37) % max(1, width - 8)
            y0 = 2 + (i * 53) % max(1, height - 8)
            x1 = 2 + (i * 97 + 11) % max(1, width - 8)
            y1 = 2 + (i * 71 + 7) % max(1, height - 8)
            if (x0, y0) == (x1, y1):
                x1 = (x1 + 1) % (width - 4) + 2
            nets.append(((0, x0, y0), (0, x1, y1)))
    else:
        raise SystemExit("unknown mode")
    return nets


def run(mode, n_nets, layers, width, height, timeout=None):
    nets = make_instance(mode, n_nets, layers, width, height)
    r = Router(width, height, layers)
    t0 = time.perf_counter()
    # route shorter nets first; deterministic tie-break by id
    order = sorted(range(len(nets)),
                   key=lambda i: (abs(nets[i][0][1] - nets[i][1][1]) + abs(nets[i][0][2] - nets[i][1][2]), i))
    routed = 0
    for nid in order:
        s, g = nets[nid]
        path = r.route_net(nid, s, g)
        if path is not None and r.commit(nid, path):
            routed += 1
    wall = time.perf_counter() - t0
    full_paths = {i: list(p) for i, p in r.paths.items()}
    paths = {i: compress_path(p) for i, p in r.paths.items()}
    # verify exact unit-step paths before compression (same geometry)
    probs = verify_board(width, height, layers, nets, full_paths)
    return {
        "mode": mode, "nets": len(nets), "routed": routed, "layers": layers,
        "width": width, "height": height, "wall_s": round(wall, 3),
        "verify_ok": not probs, "problems": probs[:8],
        "paths": paths,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["crossing", "bus", "random"], default="bus")
    ap.add_argument("--nets", type=int, default=10)
    ap.add_argument("--layers", type=int, default=1)
    ap.add_argument("--width", type=int, default=80)
    ap.add_argument("--height", type=int, default=80)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    res = run(args.mode, args.nets, args.layers, args.width, args.height)
    meta = {k: v for k, v in res.items() if k != "paths"}
    print(json.dumps(meta), flush=True)
    if args.out:
        os.makedirs(os.path.dirname(args.out), exist_ok=True)
        json.dump(res, open(args.out, "w"), indent=1)


if __name__ == "__main__":
    main()
