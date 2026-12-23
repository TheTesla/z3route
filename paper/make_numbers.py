"""Numbers and tables of paper.tex from the result files (writes numbers.tex, table_real.tex)."""
import json
import os
import statistics as st

HERE = os.path.dirname(os.path.abspath(__file__))
RUNS = os.path.join(HERE, "..", "results", "runs")


def runs(name):
    with open(os.path.join(RUNS, name)) as f:
        return json.load(f)["runs"]


def n(x, d=0):
    return f"{x:,.{d}f}".replace(",", "{,}")


out = {}
ref = [r for r in runs("exact1000_exact.json") if r["original_result"] != "unknown"]
f = sorted(r["factor_median"] for r in ref)
out.update(RefBoards=n(len(f)), RefMedian=n(st.median(f)), RefMin=n(f[0]), RefAbove=n(sum(x >= 1000 for x in f)),
           RefOldSum=n(sum(r["original_s"] for r in ref)), RefNewSum=n(sum(r["median_ms"] for r in ref)))
fresh = [r for r in runs("exact1000_fresh.json") if r["original_result"] != "unknown"]
f = sorted(r["factor_median"] for r in fresh)
out.update(FreshBoards=n(len(f)), FreshMedian=n(st.median(f)), FreshMin=n(f[0]))
B = {k: {r["board"]: r for r in runs(f"dense_fresh_{k}.json")} for k in ("before", "own", "cnf", "kissat")}
known = {}
for k, d in B.items():
    for b, r in d.items():
        if r["result"] != "unknown":
            assert known.setdefault(b, r["result"]) == r["result"], b
        assert r["verify_ok"] is not False, b
    t = [r["t_s"] for r in d.values()]
    K = {"before": "Before", "own": "Own", "cnf": "Cad", "kissat": "Kis"}[k]
    out.update({K + "Solved": n(sum(r["result"] != "unknown" for r in d.values())), K + "Sum": n(sum(t)), K + "Median": n(1000 * st.median(t), 1), K + "Max": n(max(t), 1)})
out.update(DenseBoards=n(len(B["own"])), DenseUnsat=n(sum(v == "unsat" for v in known.values())),
           SumFactor=n(sum(r["t_s"] for r in B["before"].values()) / sum(r["t_s"] for r in B["own"].values())),
           CadFactor=n(sum(r["t_s"] for r in B["cnf"].values()) / sum(r["t_s"] for r in B["own"].values())),
           KisFactor=n(sum(r["t_s"] for r in B["kissat"].values()) / sum(r["t_s"] for r in B["own"].values())))
out.update(OpenNow=n(st.median(B["own"][b]["t_s"] for b, r in B["before"].items() if r["result"] == "unknown"), 2))
F = runs("exact_ab_fresh.json")
out.update(LaterBoards=n(len(F)), LaterSolved=n(sum(r["new"]["result"] != "unknown" for r in F)), LaterFactor=n(st.median(r["old"]["t_s"] / r["new"]["t_s"] for r in F if r["old"]["t_s"] >= 0.1), 1),
           LaterHard=n(sum(r["old"]["t_s"] >= 0.1 for r in F)))
hard = [b for b, r in B["before"].items() if r["t_s"] >= 1]
out.update(HardBoards=n(len(hard)), HardMedian=n(st.median(B["before"][b]["t_s"] / B["own"][b]["t_s"] for b in hard)),
           AllMedian=n(st.median(r["t_s"] / B["own"][b]["t_s"] for b, r in B["before"].items()), 1))

iso = runs("isolation_fresh.json")
for K, c in (("IsoFull", False), ("IsoGap", True)):
    R = [r for r in iso if r["clearance"] == c]
    assert all(r["verify_ok"] is not False and ("unknown" in (r["old"], r["new"]) or r["old"] == r["new"]) for r in R)
    out.update({K + "Old": n(sum(r["old"] != "unknown" for r in R)), K + "New": n(sum(r["new"] != "unknown" for r in R)), K + "N": n(len(R)),
                K + "Median": n(st.median(r["old_ms"] / r["new_ms"] for r in R)), K + "Sum": n(sum(r["old_ms"] for r in R) / sum(r["new_ms"] for r in R))})
poly = runs("polygon_wide.json")
both = [r["old_ms"] / r["new_ms"] for r in poly if r["old"] == r["new"] == "sat"]
assert not any(r["old"] == "sat" and r["new"] != "sat" for r in poly)
out.update(PolyN=n(len(poly)), PolyOld=n(sum(r["old"] == "sat" for r in poly)), PolyNew=n(sum(r["new"] == "sat" for r in poly)), PolyMin=n(min(both)))
rows, clean = [], {"human": 0, "freerouting": 0, "ours": 0}
real = runs("real_boards.json")
for r in real:
    def cell(k):
        d = r[k]
        if "mm" not in d:
            return "--- & --- & ---"
        e = sum(d["copper_errors"].values())
        clean[k] += not e and not d["open"]
        return f"{n(d['mm'])} & {d['vias']} & {e}/{d['open']}"
    fr, us = r["freerouting"], r["ours"]
    t = f"{us['first_s']:.1f}" if us.get("first_s") else "---"
    name = {"kit-dev-coldfire-xilinx_5213": "ColdFire kit"}.get(r["board"], r["board"].replace("_", "\\_"))
    rows.append(f"{name} & {r['nets']} & {r['layers']} & {cell('human')} & {cell('freerouting')} & {fr['wall_s']:.0f} & {cell('ours')} & {t} & {us['wall_s']:.0f} \\\\")
out.update(RealBoards=n(len(real)), RealHuman=n(clean["human"]), RealFree=n(clean["freerouting"]), RealOurs=n(clean["ours"]))
both = [r for r in real if all("mm" in r[k] and not r[k]["open"] and not sum(r[k]["copper_errors"].values()) for k in ("human", "ours"))]
out.update(BothBoards=n(len(both)), LengthChange=n(100 * (1 - sum(r["ours"]["mm"] for r in both) / sum(r["human"]["mm"] for r in both))))
with open(os.path.join(HERE, "numbers.tex"), "w") as f:
    f.writelines(f"\\newcommand{{\\{k}}}{{{v}}}\n" for k, v in out.items())
with open(os.path.join(HERE, "table_real.tex"), "w") as f:
    f.write("\n".join(rows) + "\\bottomrule\n")
print(json.dumps(out, indent=1))
print("\n".join(rows))
