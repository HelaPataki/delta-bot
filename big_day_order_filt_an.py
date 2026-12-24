import io, contextlib, itertools, numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
src = open("big_day_order_an.py").read(); i = src.index("def se("); j = src.index('C = x[x["ур"]')
W = ["ход 1д", "ход 3д", "ход 7д", "ход 14д"]; exec(src[i:j])
x = pd.read_csv("results/big_day_order/filt.csv.gz", low_memory=False); x["dt"] = pd.to_datetime(x.t, unit="ms"); x["y"] = x["dt"].dt.year; x["d"] = (x.t // 86400000).astype(int); x["up"] = x.e_c > x.e_w; x["upb"] = x.b_c > x.b_w; x["ris"] = x.e_w > x.e_w5; x["has"] = x.e_w.notna(); x["dls"] = x.e_ls / x.b_ls - 1
print(len(x), x[["has"]].mean().iloc[0], x.e_ls.notna().mean())
for s, a in (("PHAUSDT", "2026-09-12"), ("SKLUSDT", "2025-12-10"), ("USUALUSDT", "2025-07-26"), ("TLMUSDT", "2026-12-08"), ("FHEUSDT", "2026-01-31"), ("SAFEUSDT", "2025-12-06"), ("FLUIDUSDT", "2025-12-03"), ("AINUSDT", "2025-12-18"), ("STABLEUSDT", "2026-04-12"), ("UMAUSDT", "2025-08-06"), ("CETUSUSDT", "2026-04-10"), ("ELSAUSDT", "2026-11-23")):
    z = x[(x.s == s) & (x["dt"].dt.strftime("%Y-%m-%d") == a)]
    for r in z.head(1).itertuples(): print(f"  {s} {'лонг' if r.напр > 0 else 'шорт'} линия: {'выше' if r.up else 'ниже'} {(r.e_c/r.e_w-1)*100:+.0f}%, растёт {r.ris}; L/S {r.e_ls:.2f} (на пробое {r.b_ls:.2f}) → {getattr(r, '_'+str(list(z.columns).index('ход 14д')+1)):+.0f}")
for X, T in ((17, 3), (10, 3), (10, 4), (17, 1e9)):
    print(f"\n######## ×{X}, объём пробоя <{T:g}")
    q = x[(x.x >= X) & (x["об"] < T)]
    for leg, z in (("ВНИЗ→ордер ЛОНГ", q[(q["край"] == 1) & (q["нога"] == "ордер")]), ("ВНИЗ→8дн ШОРТ", q[(q["край"] == 1) & (q["нога"] != "ордер")]), ("ВВЕРХ→ордер ШОРТ", q[(q["край"] == -1) & (q["нога"] == "ордер")]), ("ВВЕРХ→8дн ЛОНГ", q[(q["край"] == -1) & (q["нога"] != "ордер")])):
        print("--", leg)
        for n, v in {"все": z.x > 0, "выше линии": z.has & z.up, "ниже линии": z.has & ~z.up, "линия растёт": z.has & z.ris, "линия падает": z.has & ~z.ris, "L/S<0,7": z.e_ls < .7, "L/S<1": z.e_ls < 1, "L/S 1–2": z.e_ls.between(1, 2), "L/S>2": z.e_ls > 2, "выше + L/S<1": z.has & z.up & (z.e_ls < 1), "ниже + L/S>1": z.has & ~z.up & (z.e_ls > 1), "ниже + L/S>2": z.has & ~z.up & (z.e_ls > 2)}.items():
            if v.sum() >= 25: L("  " + n, z[v])
print("\n######## ПРАВИЛО С ФИЛЬТРАМИ целиком")
def rule(q, f): return q[f(q)]
F = {"линия: лонг выше, шорт ниже": lambda q: q.has & (q.up == (q["напр"] > 0)), "толпа: лонг L/S<1, шорт L/S>1": lambda q: (q.e_ls < 1) == (q["напр"] > 0), "оба": lambda q: q.has & (q.up == (q["напр"] > 0)) & ((q.e_ls < 1) == (q["напр"] > 0)), "наоборот линии": lambda q: q.has & (q.up != (q["напр"] > 0)), "наоборот толпе": lambda q: (q.e_ls < 1) != (q["напр"] > 0)}
for X, T in ((17, 3), (10, 3), (10, 4), (17, 1e9)):
    q = x[(x.x >= X) & (x["об"] < T) & x.e_ls.notna()]
    for n, f in F.items(): L(f"×{X} <{T:g} {n}", rule(q, f))
E = [c for c in x if c.startswith("с") and c[1].isdigit()]
print("\nвыходы для лучших фильтров")
for n, q in (("×10<4 лонг L/S<1", x[(x["об"] < 4) & (x["напр"] == 1) & (x["нога"] == "ордер") & (x.e_ls < 1)]), ("×10<4 шорт 8дн L/S>1", x[(x["об"] < 4) & (x["напр"] == -1) & (x["нога"] != "ордер") & (x.e_ls > 1)]), ("×10<4 шорт 8дн L/S>2", x[(x["об"] < 4) & (x["напр"] == -1) & (x["нога"] != "ордер") & (x.e_ls > 2)]), ("×10<4 шорт ниже линии, L/S>1", x[(x["об"] < 4) & (x["напр"] == -1) & (x["нога"] != "ордер") & (x.e_ls > 1) & x.has & ~x.up])):
    r = pd.DataFrame({c: [q[q.y <= 2024][c].mean(), q[q.y >= 2025][c].mean()] for c in E}).T; k = r[0].idxmax(); print(f"{n}: {len(q)} сделок; лучший 21–24 {k} {r[0][k]:+.1f} → {r[1][k]:+.1f}; в плюсе оба {((r > 0).all(axis=1)).sum()}/{len(r)}; " + " ".join(f"[{c} {r[0][c]:+.1f}/{r[1][c]:+.1f}]" for c in ("с10 т10 14д", "с10 т20 7д", "с15 тп 14д", "с20 т30 14д")))
