import time

import z3
z3.set_param("verbose", 0)

def Min(x, y):
    return z3.If(x <= y, x, y)

def Max(x, y):
    return z3.If(x >= y, x, y)

# --- collision checks (True = no intersection) ---

def coll_HV(xa1, xa2, ya, xb, yb1, yb2):
    return z3.Or(xb < Min(xa1, xa2), xb > Max(xa1, xa2),
                 ya < Min(yb1, yb2), ya > Max(yb1, yb2))

def coll_HH(xa1, xa2, ya, xb1, xb2, yb):
    xalo, xahi = Min(xa1, xa2), Max(xa1, xa2)
    xblo, xbhi = Min(xb1, xb2), Max(xb1, xb2)
    return z3.Or(ya != yb, xahi < xblo, xalo > xbhi)

def coll_VV(xa, ya1, ya2, xb, yb1, yb2):
    yalo, yahi = Min(ya1, ya2), Max(ya1, ya2)
    yblo, ybhi = Min(yb1, yb2), Max(yb1, yb2)
    return z3.Or(xa != xb, yahi < yblo, yalo > ybhi)

def coll_HD(x1, x2, yh, x0, y0, dx, dy):
    same = z3.Or(z3.And(dx >= 0, dy >= 0), z3.And(dx < 0, dy < 0))
    x_at_yh = x0 + z3.If(same, yh - y0, y0 - yh)
    xhlo, xhhi = Min(x1, x2), Max(x1, x2)
    ylo, yhi = Min(y0, y0 + dy), Max(y0, y0 + dy)
    return z3.Or(yh < ylo, yh > yhi, x_at_yh < xhlo, x_at_yh > xhhi)

def coll_VD(xv, y1, y2, x0, y0, dx, dy):
    same = z3.Or(z3.And(dx >= 0, dy >= 0), z3.And(dx < 0, dy < 0))
    y_at_xv = y0 + z3.If(same, xv - x0, x0 - xv)
    xlo, xhi = Min(x0, x0 + dx), Max(x0, x0 + dx)
    yvlo, yvhi = Min(y1, y2), Max(y1, y2)
    return z3.Or(xv < xlo, xv > xhi, y_at_xv < yvlo, y_at_xv > yvhi)

def coll_DD(x1, y1, dx1, dy1, x2, y2, dx2, dy2):
    s1_same = z3.Or(z3.And(dx1 >= 0, dy1 >= 0), z3.And(dx1 < 0, dy1 < 0))
    s2_same = z3.Or(z3.And(dx2 >= 0, dy2 >= 0), z3.And(dx2 < 0, dy2 < 0))
    both_same = z3.And(s1_same, s2_same)
    both_opp = z3.And(z3.Not(s1_same), z3.Not(s2_same))
    parallel = z3.Or(both_same, both_opp)
    diff_line = z3.Or(
        z3.And(both_same, y1 - x1 != y2 - x2),
        z3.And(both_opp, y1 + x1 != y2 + x2))
    x1lo, x1hi = Min(x1, x1 + dx1), Max(x1, x1 + dx1)
    x2lo, x2hi = Min(x2, x2 + dx2), Max(x2, x2 + dx2)
    x_empty = z3.Or(x1hi < x2lo, x2hi < x1lo)
    x_int = z3.If(s1_same, x1 + x2 + y2 - y1, x1 + x2 + y1 - y2)
    in1 = z3.And(2 * x1lo <= x_int, x_int <= 2 * x1hi)
    in2 = z3.And(2 * x2lo <= x_int, x_int <= 2 * x2hi)
    same_safe = z3.Or(z3.Not(parallel), diff_line, x_empty)
    opp_safe = z3.Or(parallel, x_empty, z3.Not(z3.And(in1, in2)))
    return z3.And(same_safe, opp_safe)

# --- segment type ---

def seg_type(i):
    if i % 2 == 1:
        return 'D'
    return 'H' if (i // 2) % 2 == 0 else 'V'

# --- main ---

N_SIGS = 5
M_SEGS = 3

solver = z3.Solver()

pts = [[[z3.Int(f"x_{k}_{i}"), z3.Int(f"y_{k}_{i}")]
        for i in range(M_SEGS + 1)] for k in range(N_SIGS)]

for k in range(N_SIGS):
    solver.add(pts[k][0][0] == 0)
    solver.add(pts[k][0][1] == k)
    solver.add(pts[k][M_SEGS][0] == 50 + k)
    solver.add(pts[k][M_SEGS][1] == 50)
    for i in range(M_SEGS):
        t = seg_type(i)
        dx = pts[k][i+1][0] - pts[k][i][0]
        dy = pts[k][i+1][1] - pts[k][i][1]
        if t == 'H':
            solver.add(dy == 0)
            solver.add(dx > 0)
        elif t == 'V':
            solver.add(dx == 0)
        else:
            solver.add(z3.Or(dx == dy, dx == -dy))
            solver.add(dx >= 0)

    # angle constraints: 135° (obtuse) at H→D bends only; D→V is flexible
    for i in range(M_SEGS - 1):
        ti, tj = seg_type(i), seg_type(i + 1)
        dx_i = pts[k][i+1][0] - pts[k][i][0]
        dx_j = pts[k][i+2][0] - pts[k][i+1][0]
        if ti == 'H' and tj == 'D':
            solver.add(dx_j >= 0)
        elif ti == 'D' and tj == 'H':
            solver.add(dx_i >= 0)

for k in range(N_SIGS):
    for i in range(M_SEGS + 1):
        solver.add(pts[k][i][0] > -50)
        solver.add(pts[k][i][0] < 150)
        solver.add(pts[k][i][1] > -50)
        solver.add(pts[k][i][1] < 150)

for i in range(N_SIGS):
    for j in range(i + 1, N_SIGS):
        for si in range(M_SEGS):
            ti = seg_type(si)
            pix0 = pts[i][si][0]; pix1 = pts[i][si+1][0]
            piy0 = pts[i][si][1]; piy1 = pts[i][si+1][1]
            pidxx = pix1 - pix0; piy = piy1 - piy0
            for sj in range(M_SEGS):
                tj = seg_type(sj)
                pjx0 = pts[j][sj][0]; pjx1 = pts[j][sj+1][0]
                pjy0 = pts[j][sj][1]; pjy1 = pts[j][sj+1][1]
                pjdxx = pjx1 - pjx0; pjy = pjy1 - pjy0
                if ti == 'H' and tj == 'H':
                    solver.add(coll_HH(pix0, pix1, piy0,
                                       pjx0, pjx1, pjy0))
                elif ti == 'V' and tj == 'V':
                    solver.add(coll_VV(pix0, piy0, piy1,
                                       pjx0, pjy0, pjy1))
                elif ti == 'H' and tj == 'V':
                    solver.add(coll_HV(pix0, pix1, piy0,
                                       pjx0, pjy0, pjy1))
                elif ti == 'V' and tj == 'H':
                    solver.add(coll_HV(pjx0, pjx1, pjy0,
                                       pix0, piy0, piy1))
                elif ti == 'H' and tj == 'D':
                    solver.add(coll_HD(pix0, pix1, piy0,
                                       pjx0, pjy0, pjdxx, pjy))
                elif ti == 'D' and tj == 'H':
                    solver.add(coll_HD(pjx0, pjx1, pjy0,
                                       pix0, piy0, pidxx, piy))
                elif ti == 'V' and tj == 'D':
                    solver.add(coll_VD(pix0, piy0, piy1,
                                       pjx0, pjy0, pjdxx, pjy))
                elif ti == 'D' and tj == 'V':
                    solver.add(coll_VD(pjx0, pjy0, pjy1,
                                       pix0, piy0, pidxx, piy))
                elif ti == 'D' and tj == 'D':
                    solver.add(coll_DD(pix0, piy0, pidxx, piy,
                                       pjx0, pjy0, pjdxx, pjy))

print(f"started solver ({N_SIGS} signals, {M_SEGS} segments)")
t0 = time.perf_counter()
print(solver.check())
print(f"time: {time.perf_counter() - t0}")
m = solver.model()

from matplotlib import pyplot as plt
for k in range(N_SIGS):
    xv = [int(str(m.eval(pts[k][i][0]))) for i in range(M_SEGS + 1)]
    yv = [int(str(m.eval(pts[k][i][1]))) for i in range(M_SEGS + 1)]
    print(f"  sig{k}: {list(zip(xv, yv))}")
    plt.plot(xv, yv)

plt.show()
