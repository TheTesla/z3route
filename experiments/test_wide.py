"""Tracks with width (exact_route.cpp with an octagon) against brute force.

The reference lists every centre line, builds the covered areas with shapely
and tries all combinations; it shares no code with the solver.
"""
import os
import random
import sys
import unittest

from shapely.geometry import MultiPoint
from shapely.ops import unary_union

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_wide as rw
from run_wide import pr

D = [(0,1),(1,1),(1,0),(1,-1),(0,-1),(-1,-1),(-1,0),(-1,1)]
def octagon(x,y,a,b):
    c=b-a; return [(x+i*u,y+j*v) for u,v in ((a,c),(c,a)) for i in (1,-1) for j in (1,-1)]
def area(p,a,b):
    return unary_union([MultiPoint(octagon(*u,a,b)+octagon(*v,a,b)).convex_hull for u,v in zip(p,p[1:])])
def paths(s,e,K,w,h,a):
    out=[]
    ok=lambda x,y: a<=x<=w-a and a<=y<=h-a
    def rec(p,d,k):
        x,y=p[-1]
        for q in range(8):
            if d is not None and q not in((d+1)&7,(d-1)&7): continue
            u,v=x,y
            while True:
                u+=D[q][0]; v+=D[q][1]
                if not ok(u,v): break
                if (u,v)==e: out.append(p+[(u,v)])
                if k>1: rec(p+[(u,v)],q,k-1)
    if ok(*s) and ok(*e): rec([s],None,K)
    return out
def brute(T,n,w,h,S,E,a,b):
    A=[]
    for s,e in zip(S,E):
        seen={}
        for p in paths(s,e,n-1,w,h,a):
            g=area(p,a,b); seen.setdefault(g.normalize().wkb,g)
        if not seen: return 'unsat'
        A.append(list(seen.values()))
    order=sorted(range(T),key=lambda i:len(A[i]))
    def rec(k,used):
        if k==T: return True
        return any(not any(g.intersects(u) for u in used) and rec(k+1,used+[g]) for g in A[order[k]])
    return 'sat' if rec(0,[]) else 'unsat'
def check(r,T,n,w,h,S,E,a,b):
    P=[[tuple(q) for q in p] for p in r['paths']]
    for p,s,e in zip(P,S,E):
        if p[0]!=s or p[-1]!=e or len(p)>n: return 'ends'
        ds=[]
        for (x,y),(u,v) in zip(p,p[1:]):
            m=max(abs(u-x),abs(v-y)); ds.append(D.index(((u-x)//m,(v-y)//m))); assert (u-x)%m==0 and (v-y)%m==0
        if any((c-q)%8 not in(1,7) for q,c in zip(ds,ds[1:])): return 'bend'
        if any(not(a<=x<=w-a and a<=y<=h-a) for x,y in p): return 'board'
    G=[area(p,a,b) for p in P]
    return 'touch' if any(G[i].intersects(G[j]) for i in range(T) for j in range(i)) else None


class WideTest(unittest.TestCase):
    def test_same_answer_as_brute_force(self):
        seen = {"sat": 0, "unsat": 0}
        for k in range(40):
            g = random.Random(5000 + k)
            a, b = g.choice([(1, 1), (1, 2), (2, 2), (2, 3), (2, 4), (3, 4)])
            T, n, w, h = g.randint(2, 3), g.randint(4, 5), g.randint(8 + a, 10 + 2 * a), g.randint(8 + a, 10 + 2 * a)
            pads = [(g.randint(a, w - a), g.randint(a, h - a)) for _ in range(2 * T)]
            if len(set(pads)) < 2 * T:
                continue
            S, E = pads[:T], pads[T:]
            r = rw.solve(list(zip(S, E)), n, w, h, a, b, 30, k)
            self.assertEqual(r["result"], brute(T, n, w, h, S, E, a, b), (k, a, b))
            if r["result"] == "sat":
                self.assertIsNone(check(r, T, n, w, h, S, E, a, b), (k, a, b))
            seen[r["result"]] += 1
        self.assertGreater(min(seen.values()), 4, seen)

    def test_polygons_pass_the_polygon_verifier(self):
        for name, edges in (("bus8", 8), ("staggered6", 10), ("reversed3", 16)):
            r = rw.polygons(rw.layout(name), edges)
            self.assertEqual((r["result"], r.get("verify_ok")), ("sat", True), (name, r))

    def test_contour_equals_the_covered_area(self):
        from shapely.geometry import Polygon
        rng, n = random.Random(1), 0
        for _ in range(300):
            d, p = rng.randrange(8), [(0, 0)]
            for _ in range(rng.randint(1, 5)):
                m = rng.randint(1, 9)
                p.append((p[-1][0] + m * D[d][0], p[-1][1] + m * D[d][1]))
                d = (d + rng.choice((1, -1))) % 8
            for a, b in ((2, 3), (3, 4)):
                c = rw.contour(p, a, b)
                if c:
                    n += 1
                    self.assertEqual(Polygon(c).symmetric_difference(area(p, a, b)).area, 0, (p, a, b))
        self.assertGreater(n, 200)


if __name__ == "__main__":
    unittest.main()
