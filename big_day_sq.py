"""Выход вверх из тела огромной дневной свечи на объёме, когда толпа в шортах → лонг (сквиз): годы, соседние настройки, пересечение с L3, место в слотах."""
import numpy as np, pandas as pd, sys
m = pd.read_csv("results/big_day/body_events.csv.gz"); m["m"] = pd.to_datetime(m.t, unit="ms").dt.strftime("%Y-%m"); m["d"] = m.t // 86400000
def st(v, d=None):
    v = v.dropna(); 
    if len(v) < 8: return f"n={len(v)}"
    g = (v - v.mean()).groupby(d.loc[v.index]).sum(); se = (g ** 2).sum() ** .5 / len(v); return f"{v.mean():+5.2f}±{se:.2f} (n={len(v)}, +{(v>0).mean():.0%}, без 5% лучших {v.sort_values()[:-max(1,len(v)//20)].mean():+.2f})"
def pick(kr, w, X, T, lo, hi): return m[(m["край"] == kr) & (m["вход"] == w) & (m.x >= X) & (m["об день"] >= T) & (m.ls >= lo) & (m.ls < hi)]
A = lambda X=10, T=3, hi=.8: pick(-1, "по", X, T, 0, hi); B = lambda X=10, T=3, lo=1.5: pick(1, "по", X, T, lo, 99)
for nm, z, ex in (("A лонг", A(), ["с10 тп 14д", "с15 тп 14д", "с20 тп 14д", "с30 тп 14д", "с10 т20 7д", "с15 т30 14д", "с20 т30 14д", "с10 т0 7д", "с15 т0 14д"]), ("B шорт", B(), ["с10 тп 14д", "с15 тп 14д", "с20 тп 14д", "с30 тп 14д", "с10 т20 7д", "с20 т20 14д", "с20 т30 14д", "с30 т30 14д", "с30 т0 14д"])):
    print("==", nm); 
    for c in ex: print(f"  {c:12s} 21–24 {st(z[z.y<=2024][c], z.d)} | 25–26 {st(z[z.y>=2025][c], z.d)}")
    c = "с15 тп 14д"; print("  по годам", {y: st(g[c], g.d) for y, g in z.groupby("y")}); print("  2025–26 по месяцам", z[z.y >= 2025].groupby("m")[c].agg(["mean", "size"]).round(1).T.to_string())
c = "с15 тп 14д"
print("== A: настройки"); 
for X in (8, 10, 13, 17, 25, 40):
    for T in (0, 2, 3, 5, 8, 15): z = A(X, T); print(f"  ×{X} объём≥{T}: {st(z[z.y<=2024][c], z.d)} | {st(z[z.y>=2025][c], z.d)}")
for lo, hi in ((0, .5), (.5, .6), (.6, .7), (.7, .8), (.8, .9), (.9, 1), (1, 1.2), (1.2, 1.5), (1.5, 2), (2, 99)): z = pick(-1, "по", 10, 3, lo, hi); print(f"  L/S {lo}–{hi}: {st(z[z.y<=2024][c], z.d)} | {st(z[z.y>=2025][c], z.d)}")
z = A()
for n, v in {"день 1": z["день"] == 1, "день 2–3": z["день"].between(2, 3), "день 4+": z["день"] >= 4, "зелёная": z["зел"], "красная": ~z["зел"], "сиг <$20M": z["сиг$M"] < 20, "сиг $20–100M": z["сиг$M"].between(20, 100), "сиг >$100M": z["сиг$M"] > 100, "OI+": z.doi > 0, "OI−": z.doi <= 0, "топ L/S<1": z.top < 1, "топ ≥1": z.top >= 1, "первый всплеск": ~z["повтор"]}.items(): y = z[v]; print(f"  {n:14s} {st(y[y.y<=2024][c], y.d)} | {st(y[y.y>=2025][c], y.d)}")
L = pd.read_csv("results/l3_why/all.csv.gz", usecols=["монета", "t", "фильтр"]); L = L[L["фильтр"]]; by = {k: np.sort(g.t.to_numpy()) for k, g in L.groupby("монета")}
z = A().copy(); z["l3"] = [any(abs(q - t) <= 3 * 86400000 for q in by.get(s, [])) for s, t in zip(z.s, z.t)]
for k, g in z[z.t >= L.t.min()].groupby("l3"): print("  рядом сигнал L3 ±3 дня:", k, st(g[g.y>=2025][c], g.d))
