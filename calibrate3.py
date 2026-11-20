
import json, re
mapping = {}
with open('/home/stefan/testing/z3route/problem_noaig.cnf') as f:
    for ln in f:
        if ln.startswith("c "):
            p = ln.split()
            if len(p) >= 3: mapping[int(p[1])] = p[2]
vals = {}
for ln in open('/tmp/kissat_noaig_model.txt'):
    for tok in ln.split():
        lit = int(tok)
        if lit: vals[abs(lit)] = lit > 0
kval = {}
for idx, name in mapping.items():
    m = re.match(r'^k!(\d+)$', name)
    if m: kval[int(m.group(1))] = vals.get(idx, False)
N = max(kval) + 1
seq = [kval.get(i) for i in range(N)]
sol = json.load(open('/tmp/traces_noaig.json'))
def bits(val, w): return [(val >> i) & 1 for i in range(w)]
def find_pattern(pat):
    plen = len(pat); hits = []
    for i in range(N - plen + 1):
        w = seq[i:i+plen]
        if None not in w and list(w) == pat: hits.append(i)
    return hits
h_x = find_pattern(bits(sol['x_VCC_00'], 8))
h_y = find_pattern(bits(sol['y_VCC_00'], 8))
# Alle Paare (x,y) mit y = x+8:
pairs8 = [(a,b) for a in h_x for b in h_y if b == a+8]
print("x,y-Paare mit Abstand 8:", pairs8[:20], len(pairs8))
# dr_VCC_00 (3 bits) : pruefe Abstand 3 zu x oder l
h_dr = find_pattern(bits(sol['dr_VCC_00'], 3))
h_l = find_pattern(bits(sol['l_VCC_00'], 8))
# Hypothese xydl: x@40 -> y@48? aber 48 nicht in pairs8 wenn h_y kein 48... check direkt:
print("seq[48:56] =", seq[48:56], "erwartet y:", bits(sol['y_VCC_00'],8))
print("seq[40:48] =", seq[40:48], "erwartet x:", bits(sol['x_VCC_00'],8))
print("seq[56:59] =", seq[56:59], "erwartet dr:", bits(sol['dr_VCC_00'],3))
print("seq[59:67] =", seq[59:67], "erwartet l:", bits(sol['l_VCC_00'],8))
# andere Gruppe: 87/103 als x-Kandidaten: pruefe deren Nachbarn
for xhit in [87, 103, 147, 169]:
    print(f"x@{xhit}: y@{xhit+8}={seq[xhit+8:xhit+16]} dr@{xhit+16}={seq[xhit+16:xhit+19]} l@{xhit+19}={seq[xhit+19:xhit+27]}")
