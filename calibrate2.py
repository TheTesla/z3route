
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
seq = [kval.get(i, None) for i in range(N)]
sol = json.load(open('/tmp/traces_noaig.json'))
def bits(val, w): return [(val >> i) & 1 for i in range(w)]

def find_pattern(pat):
    hits = []
    plen = len(pat)
    for i in range(N - plen + 1):
        window = seq[i:i+plen]
        if None in window: continue
        if window == pat: hits.append(i)
    return hits

# x_VCC_00 == 1 -> nur bit0 gesetzt: Muster [1,0,0,0,0,0,0,0]
h_x = find_pattern(bits(sol['x_VCC_00'], 8))
print("x_VCC_00 Muster-Hits:", h_x[:20], f"({len(h_x)} total)")
# dr_VCC_00 == 1 -> [1,0,0]
h_dr = find_pattern(bits(sol['dr_VCC_00'], 3))
print("dr_VCC_00 Muster-Hits:", h_dr[:20], f"({len(h_dr)} total)")
# l_VCC_00 == 15 -> [1,1,1,1,0,0,0,0]
h_l = find_pattern(bits(sol['l_VCC_00'], 8))
print("l_VCC_00 Muster-Hits:", h_l[:20], f"({len(h_l)} total)")
# y_VCC_00 == 36 -> [0,0,1,0,0,1,0,0]
h_y = find_pattern(bits(sol['y_VCC_00'], 8))
print("y_VCC_00 Muster-Hits:", h_y[:20], f"({len(h_y)} total)")
