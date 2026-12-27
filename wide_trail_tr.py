import re
s_ = open("mm_trace4.py").read(); exec(s_[:s_.index("f = lambda z")])
w = pd.read_csv("results/hold/wide_trail.csv.gz"); w["t"] = w["вход"] // 86400000 * 86400000 - 86400000; w = w.merge(F_, on=["монета", "t"], how="left"); w["след"] = (w[B] >= hb) & (w[O] >= ho); L = w[w["стратегия"].isin(["L3", "L3f"]) & w["пик30"].notna()]
for tr in (True, False):
    for y in (2025, 2026):
        g = L[(L["след"] == tr) & (L.y == y)]; print("следы" if tr else "без следов", y, len(g), " | ".join(f"{n} {g[n+' 14д'].mean():+.1f} (срез {g[n+' 14д'].clip(upper=60).mean():+.1f})" for n in ("вкл20 откат10", "вкл20 откат20", "вкл20 откат30", "вкл50 откат10", "½ откат10 + ½ вкл20 откат30")))
