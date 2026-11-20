
import json, re

# 1) Mapping dimacs-idx -> k!-Name aus dem gecachten CNF
mapping = {}
with open('/home/stefan/testing/z3route/problem_noaig.cnf') as f:
    for ln in f:
        if ln.startswith("c "):
            p = ln.split()
            if len(p) >= 3:
                mapping[int(p[1])] = p[2]
print("mapping entries:", len(mapping))

# 2) Kissat-Modell 1 (Default-Seed) auf DEMSELBEN CNF
vals = {}
for ln in open('/tmp/kissat_noaig_model.txt'):
    for tok in ln.split():
        lit = int(tok)
        if lit: vals[abs(lit)] = lit > 0
print("model1 lits:", len(vals))

# k!N -> bool-Wert in Modell1 (ueber dimacs-idx)
kval = {}
for idx, name in mapping.items():
    m = re.match(r'^k!(\d+)$', name)
    if m:
        kval[int(m.group(1))] = vals.get(idx, False)
print("k! vars with values:", len(kval))

# 3) Verifizierte Traces derselben Loesung
sol = json.load(open('/tmp/traces_noaig.json'))
names = ["VCC","SCL","SDA","MFP","GND","RST","ENA","ENB","ENC","END","ENE","ENF","ENG","ENH","ENI","ENJ","ENK","ENL"]
n = 5

def bits(val, w):
    return [(val >> i) & 1 for i in range(w)]

# Hypothesen: Reihenfolge der BitVecs (27 Bits pro Segment: x8,y8,dr3,l8 bzw. Variationen)
def make_order(seg_order, trace_order, bit_order="lsb"):
    order = []  # list of (varname, width)
    for name in (names if trace_order == "fwd" else reversed(names)):
        for s in range(n):
            for coord, w in seg_order:
                order.append((f"{coord}_{name}_{s:02d}", w))
    return order

def check(order):
    # k!0..k!2915 sollen genau diese Bits sein (LSB zuerst innerhalb eines Vars)
    pos = 0
    mism = 0
    total = 0
    for varname, w in order:
        if varname not in sol:
            return None
        bv = bits(sol[varname], w)
        for i in range(w):
            expected = bool(bv[i])
            got = kval.get(pos)
            if got is None:
                return None
            total += 1
            if got != expected:
                mism += 1
                if mism > 5: return None
            pos += 1
    return mism, total

segs = {
    "xydl": [("x",8),("y",8),("dr",3),("l",8)],
    "dlxy": [("l",8),("dr",3),("x",8),("y",8)],
    "xyl d": [("x",8),("y",8),("l",8),("dr",3)],
}
results = {}
for sname, sorder in segs.items():
    for tname in ("fwd","rev"):
        for bo in ("lsb","msb"):
            order = make_order(sorder, tname)
            if bo == "msb":
                # within-var MSB first: transform by reversing bits per var
                flat = []
                for varname, w in order:
                    bv = bits(sol[varname], w)[::-1]
                    flat.append((varname, w, bv))
                pos = 0; mism = 0; total = 0
                ok = True
                for varname, w, bv in flat:
                    for i in range(w):
                        got = kval.get(pos)
                        if got is None: ok=False; break
                        total += 1
                        if got != bool(bv[i]): mism += 1
                        pos += 1
                    if not ok: break
                if ok and mism <= 5:
                    results[f"{sname}/{tname}/{bo}"] = (mism, total)
            else:
                r = check(order)
                if r: results[f"{sname}/{tname}/{bo}"] = r
for k, v in results.items():
    print("MATCH-CANDIDATE:", k, "mismatches:", v[0], "of", v[1])
if not results:
    print("keine Hypothese passt - zuerst naechsten 50 k!-Werte ansehen")
    print([1 if kval.get(i) else 0 for i in range(50)])
