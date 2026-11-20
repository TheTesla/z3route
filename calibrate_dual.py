
import json, re
mapping = {}
with open('/home/stefan/testing/z3route/problem_noaig.cnf') as f:
    for ln in f:
        if ln.startswith("c "):
            p = ln.split()
            if len(p) >= 3: mapping[int(p[1])] = p[2]
def load_model(path):
    vals = {}
    for ln in open(path):
        for tok in ln.split():
            lit = int(tok)
            if lit: vals[abs(lit)] = lit > 0
    kval = {}
    for idx, name in mapping.items():
        m = re.match(r'^k!(\d+)$', name)
        if m: kval[int(m.group(1))] = vals.get(idx, False)
    return kval
k1 = load_model('/tmp/kissat_noaig_model.txt')
k2 = load_model('/tmp/kissat_noaig_model2.txt')
N = max(max(k1), max(k2)) + 1
s1 = json.load(open('/tmp/traces_noaig.json'))
s2 = json.load(open('/tmp/traces_noaig_m2.json'))
def bits(val, w): return [(val >> i) & 1 for i in range(w)]
names = ["VCC","SCL","SDA","MFP","GND","RST","ENA","ENB","ENC","END","ENE","ENF","ENG","ENH","ENI","ENJ","ENK","ENL"]
n = 5
# Kandidaten: Position p ist (Var,bit) wenn k1[p]==bit1 und k2[p]==bit2. Gruppen: aufsteigende, lueckenlose
# Bloecke der Breite w, Reihenfolge der Bits LSB-zuerst.
result = {}
for name in names:
    for sidx in range(n):
        for coord, w in [("x",8),("y",8),("dr",3),("l",8)]:
            varname = f"{coord}_{name}_{sidx:02d}"
            b1 = bits(s1[varname], w)
            b2 = bits(s2[varname], w)
            # Positionen, die Bit0 in beiden Modellen repraesentieren koennen:
            cand0 = [p for p in range(N) if k1.get(p) == b1[0] and k2.get(p) == b2[0]]
            groups = []
            for p0 in cand0:
                ok = True
                for i in range(w):
                    p = p0 + i
                    if k1.get(p) != b1[i] or k2.get(p) != b2[i]:
                        ok = False; break
                if ok: groups.append(p0)
            result[varname] = groups
            if len(groups) != 1:
                print(f"{varname}: {len(groups)} Kandidaten: {groups[:5]}")
# Zusammenfassung
unique = sum(1 for v in result.values() if len(v) == 1)
print(f"eindeutig zugeordnet: {unique}/{len(result)}")
json.dump({k: v for k, v in result.items()}, open('/tmp/kmap_candidates.json','w'))
