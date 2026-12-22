"""Direct custom CNF pipeline without z3: encode -> Kissat/CaDiCaL -> verify."""
import argparse
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cnf_encoder import encode_board

SOLVERS = {
    "kissat": "/home/stefan/tools/kissat/kissat",
    "cadical": "/home/stefan/testing/cadical/build/cadical",
    "gimsatul": "/home/stefan/tools/gimsatul",
}
# elsewhere (e.g. CI) the installed programs
SOLVERS = {k: p if os.path.exists(p) else k for k, p in SOLVERS.items()}
DIRS = [(0, 1), (1, 1), (1, 0), (1, -1), (0, -1), (-1, -1), (-1, 0), (-1, 1)]


class Board:
    pass


BASE_NAMES = ["VCC", "SCL", "SDA", "MFP", "GND", "RST", "ENA", "ENB", "ENC",
              "END", "ENE", "ENF", "ENG", "ENH", "ENI", "ENJ", "ENK", "ENL"] + \
             [f"N{k:02d}" for k in range(18, 30)]

STM32_NAMES = [
    "3V3", "GND", "NRST", "VREF", "XTAL1", "XTAL2", "TXD", "RXD", "SDA",
    "SCL", "MOSI", "MISO", "SCK", "CS", "SWDIO",
    "SWCLK", "LED1", "LED2", "LED3", "LED4", "BTN1", "BTN2", "BTN3",
    "BTN4", "A0", "A1", "A2", "A3", "A4", "A5",
]


def make_board(family, T, n):
    b = Board()
    b.family, b.T, b.n = family, T, n
    b.name = f"{family}{T}_n{n}"
    if family == "fanout":
        if T <= 18:
            b.starts = [(1, 2 * (18 - i)) for i in range(T)]
            b.ends = [(2 * (10 + i), 40) for i in range(T)]
            b.xlim, b.ylim = (0, 70), (0, 80)
        else:
            b.starts = [(1, 4 + 4 * (T - 1 - i)) for i in range(T)]
            b.ends = [(20 + 3 * i, 124) for i in range(T)]
            b.xlim, b.ylim = (0, 126), (0, 126)
        b.names = BASE_NAMES[:T]
    elif family == "bus":
        if T <= 6:
            y0, pitch, deltas, x1, x2, lim = 8, 9, (3, -3, 2, -2, 1, -1), 1, 58, 60
        elif T <= 8:
            y0, pitch, deltas, x1, x2, lim = 5, 7, (2, -2, 1, -1, 2, -2, 1, -1), 1, 58, 60
        else:
            y0, pitch, deltas, x1, x2, lim = 4, 4, (1, -1, 0, 2, -2), 1, 126, 126
        b.starts = [(x1, y0 + pitch * i) for i in range(T)]
        b.ends = [(x2, y0 + pitch * i + deltas[i % len(deltas)]) for i in range(T)]
        b.xlim, b.ylim = (0, lim), (0, 124 if T > 8 else lim)
        b.names = BASE_NAMES[:T]
    elif family == "diagbus":
        if T <= 6:
            cs = tuple(4 + 8 * i for i in range(T))
            x1, x2, lim = 4, 56, 60
        elif T <= 8:
            cs = tuple(4 + 6 * i for i in range(T))
            x1, x2, lim = 4, 56, 60
        else:
            cs = tuple(4 + 3 * i for i in range(T))
            x1, x2, lim = 4, 120, 124
        b.starts = [(4 + c, 4) for c in cs]
        if T > 8:
            # starts (4+c,4), ends (120,120-c) => 45-degree diagonal endpoints
            b.ends = [(120, 120 - c) for c in cs]
            b.xlim, b.ylim = (0, lim), (0, lim)
        else:
            b.ends = [(56, 56 - c) for c in cs]
            b.xlim, b.ylim = (0, 60), (0, 60)
        b.names = BASE_NAMES[:T]
    elif family == "shuffle":
        # Cross-ordered connector ("entflechtung"): pads are ordered on the
        # left but permuted on the right, so nets must swap past each other
        # using the board margins rather than trivial parallel bands.
        if T == 3:
            perm, y0, pitch, lim, ymax = (1, 0, 2), 10, 12, 60, 44
        elif T == 4:
            perm, y0, pitch, lim, ymax = (2, 0, 3, 1), 10, 12, 70, 56
        elif T == 5:
            perm, y0, pitch, lim, ymax = (2, 4, 0, 3, 1), 10, 10, 80, 58
        else:
            perm = tuple(reversed(range(T)))
            y0, pitch, lim, ymax = 10, 10, max(70, 20 + 12 * T), 10 + 10 * (T - 1) + 10
        b.starts = [(6, y0 + pitch * i) for i in range(T)]
        b.ends = [(lim - 6, y0 + pitch * perm[i]) for i in range(T)]
        b.xlim, b.ylim = (0, lim), (0, ymax)
        b.names = BASE_NAMES[:T]
    elif family == "tangle":
        # Four-side tangle ("kreuz und quer"): horizontal crossing pair plus
        # vertical nets from bottom to top; all nets must weave around margins.
        if T == 3:
            b.starts = [(6, 18), (6, 58), (40, 6)]
            b.ends = [(74, 58), (74, 18), (40, 74)]
        elif T == 4:
            b.starts = [(6, 18), (6, 58), (40, 6), (74, 40)]
            b.ends = [(74, 58), (74, 18), (40, 74), (6, 40)]
        else:
            raise ValueError("tangle supports T=3 or T=4")
        b.xlim, b.ylim = (0, 80), (0, 80)
        b.names = BASE_NAMES[:T]
    elif family == "crossing":
        # Minimal crossing pairs: direct X connections would intersect, so
        # traces must detour around opposite board margins.
        if T == 2:
            b.starts = [(6, 10), (6, 70)]
            b.ends = [(74, 70), (74, 10)]
        elif T == 4:
            b.starts = [(6, 10), (6, 70), (10, 6), (70, 6)]
            b.ends = [(74, 70), (74, 10), (70, 74), (10, 74)]
        else:
            raise ValueError("crossing supports T=2 or T=4")
        b.xlim, b.ylim = (0, 80), (0, 80)
        b.names = BASE_NAMES[:T]
    elif family == "stm32":
        # Small STM32F103C8 breakout/sensor board (2x15 MCU pads + peripherals)
        deltas = (2, -2, 0, 1, -1, 2, -2, 0, 1, -1, 2, -2, 0, 1, -1)
        starts, ends = [], []
        for i in range(T):
            if i < 15:
                j = i
                y = 10 + 5 * j
                starts.append((52, y))
                ends.append((12, y + deltas[j]))
            else:
                j = i - 15
                y = 10 + 5 * j
                starts.append((68, y))
                ends.append((108, y + deltas[j]))
        b.starts, b.ends = starts, ends
        b.xlim, b.ylim = (0, 120), (0, 100)
        b.names = STM32_NAMES[:T]
    else:
        raise ValueError(family)
    return b


def _orient(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_seg(a, b, p):
    return (min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and
            min(a[1], b[1]) <= p[1] <= max(a[1], b[1]) and
            _orient(a, b, p) == 0)


def inter(a1, a2, b1, b2):
    o1, o2 = _orient(a1, a2, b1), _orient(a1, a2, b2)
    o3, o4 = _orient(b1, b2, a1), _orient(b1, b2, a2)
    if ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and \
       ((o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0)):
        return True
    return ((o1 == 0 and _on_seg(a1, a2, b1)) or
            (o2 == 0 and _on_seg(a1, a2, b2)) or
            (o3 == 0 and _on_seg(b1, b2, a1)) or
            (o4 == 0 and _on_seg(b1, b2, a2)))


def value_vec(cnf, model, bits):
    val = 0
    for i, lit in enumerate(bits):
        if cnf.value(model, lit):
            val |= 1 << i
    return val


def signed(v, w):
    return v - (1 << w) if v >= (1 << (w - 1)) else v


def verify(board, polys, drls):
    problems = []
    for i, pts in enumerate(polys):
        if pts[0] != board.starts[i]:
            problems.append(f"trace{i} start")
        if pts[-1] != board.ends[i]:
            problems.append(f"trace{i} end")
        for p in pts:
            if not (board.xlim[0] <= p[0] <= board.xlim[1] and
                    board.ylim[0] <= p[1] <= board.ylim[1]):
                problems.append(f"trace{i} bounds {p}")
        drs, ls = drls[i]
        for k in range(len(pts) - 1):
            labs = abs(ls[k])
            dx, dy = DIRS[drs[k] & 7]
            if (pts[k][0] + dx * labs, pts[k][1] + dy * labs) != pts[k + 1]:
                problems.append(f"trace{i} seg{k}")
        for k in range(len(drs) - 1):
            l = ls[k]
            exp = (drs[k] + (1 if l > 0 else (-1 if l < 0 else 0))) & 7
            if drs[k + 1] != exp:
                problems.append(f"trace{i} bend{k}")
    cross = 0
    for i in range(len(polys)):
        for j in range(i + 1, len(polys)):
            A, B = polys[i], polys[j]
            for sa in range(len(A) - 1):
                for sb in range(len(B) - 1):
                    if inter(A[sa], A[sa + 1], B[sb], B[sb + 1]):
                        cross += 1
    if cross:
        problems.append(f"cross_trace_collisions={cross}")
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--family", default="fanout")
    ap.add_argument("--T", type=int, default=3)
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--collision", default="sa9", choices=["sa9", "none"])
    ap.add_argument("--solver", default="kissat", choices=sorted(SOLVERS))
    ap.add_argument("--timeout", type=int, default=120)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    board = make_board(args.family, args.T, args.n)
    t0 = time.perf_counter()
    cnf, traces, meta = encode_board(board, collision=args.collision)
    t_encode = time.perf_counter() - t0

    cnf_path = os.path.join("/home/stefan/.hermes/cache/scratch",
                            f"hermes-custom-{os.getpid()}.cnf")
    t0 = time.perf_counter()
    with open(cnf_path, "w") as f:
        f.write(cnf.dimacs())
    t_write = time.perf_counter() - t0

    t0 = time.perf_counter()
    status = "unknown"
    out = ""
    try:
        p = subprocess.run([SOLVERS[args.solver], cnf_path],
                           capture_output=True, text=True, timeout=args.timeout)
        out = p.stdout
        if "SATISFIABLE" in out and "UNSATISFIABLE" not in out:
            status = "sat"
        elif "UNSATISFIABLE" in out:
            status = "unsat"
    except subprocess.TimeoutExpired:
        status = "timeout"
    t_solve = time.perf_counter() - t0

    verify_ok = None
    problems = []
    if status == "sat":
        model = {}
        for ln in out.splitlines():
            if ln.startswith("v"):
                for tok in ln[1:].split():
                    lit = int(tok)
                    if lit:
                        model[abs(lit)] = lit > 0
        polys, drls = [], []
        for tr in traces:
            pts, drs, ls = [], [], []
            for pt in tr:
                x = signed(value_vec(cnf, model, pt[0]), 8)
                y = signed(value_vec(cnf, model, pt[1]), 8)
                dr = value_vec(cnf, model, pt[2])
                l = signed(value_vec(cnf, model, pt[3]), 8)
                pts.append((x, y)); drs.append(dr); ls.append(l)
            polys.append(pts); drls.append((drs, ls))
        problems = verify(board, polys, drls)
        verify_ok = (len(problems) == 0)

    try:
        os.unlink(cnf_path)
    except OSError:
        pass

    res = {
        "board": board.name, "family": args.family, "T": args.T, "n": args.n,
        "mode": f"custom_cnf_{args.solver}_{args.collision}",
        "t_encode_s": round(t_encode, 3), "t_write_s": round(t_write, 3),
        "t_solve_s": round(t_solve, 3),
        "cnf_vars": cnf.nvars, "cnf_clauses": len(cnf.clauses),
        "result": status, "verify_ok": verify_ok,
        "verify_problems": problems[:5],
        "n_collision_pairs": meta.get("n_collision_pairs", 0),
    }
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w") as f:
        json.dump(res, f, indent=2)
    print(json.dumps(res), flush=True)


if __name__ == "__main__":
    main()
