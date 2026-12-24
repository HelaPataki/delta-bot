import io, contextlib, numpy as np, pandas as pd, warnings
warnings.filterwarnings("ignore")
src = open("big_day_order_an.py").read(); W = ["ход 1д", "ход 3д", "ход 7д", "ход 14д"]; exec(src[src.index("def se("):src.index('C = x[x["ур"]')])
x = pd.read_csv("results/big_day_close/all.csv.gz"); x["y"] = pd.to_datetime(x.t, unit="ms").dt.year; x["d"] = (x.t // 86400000).astype(int); print(len(x), x.s.nunique())
E = [c for c in x if c.startswith("с") and c[1].isdigit()]; mk = lambda ms: pd.to_datetime(ms, unit="ms").dt.strftime("%Y-%m-%d")
for s, a in (("PHAUSDT", "2026-09-09"), ("FHEUSDT", "2026-01-22"), ("FHEUSDT", "2026-01-15"), ("SAFEUSDT", "2025-11-28"), ("FLUIDUSDT", "2025-11-22"), ("AINUSDT", "2025-12-12"), ("USUALUSDT", "2025-07-14"), ("TLMUSDT", "2026-11-28"), ("SKLUSDT", "2025-11-29"), ("ORDIUSDT", "2025-11-08"), ("LEVERUSDT", "2025-08-29"), ("INXUSDT", "2026-04-14")):
    z = x[(x.s == s) & (mk(x.t0) == a)]; print("  ", s, a, z.assign(вход=mk(z.t))[["вход", "напр", "x", "рек20", "об", "ждали", "об возвр", "ход 14д", "макс плюс 14д", "с15 тп 14д"]].round(1).values.tolist() or "входа нет")
def nd(z, days=14):
    k = []; last = {}; z = z.sort_values("t")
    for i, s, t in zip(z.index, z.s, z.t):
        if t >= last.get(s, 0): k.append(i); last[s] = t + days * 86400000
    return z.loc[k]
for X in (10, 17):
    for T, tn in ((3, "<×3"), (1e9, "любой")):
        for sd, sn in ((1, "ЛОНГ"), (-1, "ШОРТ")):
            q = x[(x.x >= X) & (x["об"] < T) & (x["напр"] == sd)]; print(f"\n### ×{X}, объём пробоя {tn}, {sn}")
            for n, v in {"ждать ≤8 дн": q["ждали"] <= 8, "ждать ≤20 дн": q["ждали"] <= 20, "≤8 + рекорд 10 дн": (q["ждали"] <= 8) & (q["рек10"] > 1), "≤8 + рекорд 20 дн": (q["ждали"] <= 8) & (q["рек20"] > 1), "≤8 + рекорд 30 дн": (q["ждали"] <= 8) & (q["рек30"] > 1), "≤8 + рекорд 20 в 2+ раза": (q["ждали"] <= 8) & (q["рек20"] > 2), "≤8, НЕ рекорд 20": (q["ждали"] <= 8) & (q["рек20"] <= 1), "≤8 рек20, возврат на ≥×3": (q["ждали"] <= 8) & (q["рек20"] > 1) & (q["об возвр"] >= 3), "≤8 рек20, возврат на <×3": (q["ждали"] <= 8) & (q["рек20"] > 1) & (q["об возвр"] < 3), "≤8 рек20, толпа против": (q["ждали"] <= 8) & (q["рек20"] > 1) & ((q.ls < 1) if sd > 0 else (q.ls > 1)), "≤8 рек20, L/S<0,7 (лонг) / >2 (шорт)": (q["ждали"] <= 8) & (q["рек20"] > 1) & ((q.ls < .7) if sd > 0 else (q.ls > 2)), "≤8 рек20, по линии": (q["ждали"] <= 8) & (q["рек20"] > 1) & (q["выше линии"] == (sd > 0))}.items():
                z = nd(q[v]); 
                if len(z) >= 25: L("  " + n, z)
print("\nВЫХОДЫ (без повторов)")
for n, q in (("×17 <3 ЛОНГ ≤8 рек20", x[(x.x >= 17) & (x["об"] < 3) & (x["напр"] > 0) & (x["ждали"] <= 8) & (x["рек20"] > 1)]), ("×10 <3 ЛОНГ ≤8 рек20", x[(x.x >= 10) & (x["об"] < 3) & (x["напр"] > 0) & (x["ждали"] <= 8) & (x["рек20"] > 1)]), ("×10 любой ЛОНГ ≤8 рек20", x[(x.x >= 10) & (x["напр"] > 0) & (x["ждали"] <= 8) & (x["рек20"] > 1)]), ("×10 любой ЛОНГ ≤8 рек20 L/S<1", x[(x.x >= 10) & (x["напр"] > 0) & (x["ждали"] <= 8) & (x["рек20"] > 1) & (x.ls < 1)]), ("×10 любой ЛОНГ ≤8 L/S<0,7", x[(x.x >= 10) & (x["напр"] > 0) & (x["ждали"] <= 8) & (x.ls < .7)]), ("×10 любой ШОРТ ≤8 рек20", x[(x.x >= 10) & (x["напр"] < 0) & (x["ждали"] <= 8) & (x["рек20"] > 1)])):
    g = nd(q); r = []
    for c in E: a, b = g[g.y <= 2024][c].dropna(), g[g.y >= 2025][c].dropna(); r.append((c, a.mean(), se(a, g.d), b.mean(), se(b, g.d), b.sort_values()[:-max(1, len(b) // 20)].mean()))
    r = pd.DataFrame(r, columns=["выход", "24", "±", "26", "±.", "26 без5%"]).round(1); print(f"\n{n}: {(g.y<=2024).sum()}/{(g.y>=2025).sum()}, в плюсе оба {((r['24'] > 0) & (r['26'] > 0)).sum()}/{len(r)}; лучший по 21–24:", r.sort_values("24").iloc[-1].tolist()); print(r.assign(m=r[["24", "26"]].min(axis=1)).sort_values("m", ascending=False).head(4).to_string(index=False)); print("  15/подв по годам", {k: f"{h['с15 тп 14д'].mean():+.1f} ({len(h)})" for k, h in g.groupby("y")})
