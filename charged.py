"""«Заряженные» монеты (фандинг дня повышен + толпа в шортах накануне) — как на них работают наши стратегии. Признак за последний закрытый день до входа."""
import numpy as np, pandas as pd
import whale_long as W
d = pd.read_csv("results/slide26/all.csv.gz", usecols=["s", "t", "o", "h", "l", "c", "f", "ls"]).sort_values(["s", "t"]); d["m1"] = d.groupby("s").c.pct_change()
X = pd.read_csv("results/hold/paths.csv.gz"); X = X[X.v == "нов"][["стратегия", "монета", "вход", "r", "y"]]; X["t"] = X["вход"] // 86400000 * 86400000 - 86400000; X = X.merge(d.rename(columns={"s": "монета"})[["монета", "t", "f", "ls", "m1"]], on=["монета", "t"], how="left"); X = X[X.ls.notna()]
C = {"заряжена (ф≥0.1, L/S<0.8)": (X.f >= .1) & (X.ls < .8), "ф≥0.1, L/S<1": (X.f >= .1) & (X.ls < 1), "ф≥0.05, L/S<1": (X.f >= .05) & (X.ls < 1), "ф<0.05, L/S<1": (X.f < .05) & (X.ls < 1), "L/S≥1": X.ls >= 1, "ф≥0.1, L/S≥1": (X.f >= .1) & (X.ls >= 1)}
f = lambda z: f"{z.r.mean():+5.1f}±{z.r.std()/len(z)**.5:3.1f} ({len(z)}, {(z.r>0).mean():.0%})" if len(z) > 3 else f"— ({len(z)}{'' if not len(z) else ': '+', '.join(f'{v:+.0f}' for v in z.r)})"
for n, st in {"L3": ["L3"], "L3 ⚡": ["L3f"], "сквиз": ["кс"], "дельта-лонг": ["лонг"], "новости": ["новости"], "разблокировка": ["разблокировка"], "листинг": ["листинг"], "корейский памп": ["кп"], "upbit": ["upbit"], "делистинг": ["делистинг"], "ВСЕ ШОРТЫ": ["новости", "разблокировка", "листинг", "кп", "upbit", "делистинг"], "ВСЕ ЛОНГИ": ["L3", "L3f", "кс", "лонг"]}.items():
    print(f"\n{n}"); [print(f"  {k:28}", " | ".join(f"{y}: {f(X[w & X['стратегия'].isin(st) & (X.y == y)])}" for y in (2025, 2026))) for k, w in C.items()]
A = W.load("results/slide26/all.csv.gz", 2025, 2026); B = A[(A.f >= .1) & (A.m1.abs() < .05) & (A.ls < .7)].sort_values("t"); last, k = {}, []
for i, s, t in zip(B.index, B.s, B.t):
    if t - last.get(s, 0) >= 14 * 864e5: k.append(i)
    last[s] = t
B = B.loc[k]; print("\nэпизодов", len(B), {y: (round((g.up7 >= .5).mean(), 2), round((g.dn7 <= -.2).mean(), 2), round((g.up7 >= .2).mean(), 2)) for y, g in B.groupby("y")}); z = B[B.t < d.t.max() - 7 * 864e5].drop_duplicates("s", keep="last").tail(14)
for r in z.itertuples(): g = d[(d.s == r.s) & (d.t > r.t)].head(7); o = g.o.iat[0]; print(r.s, pd.to_datetime(g.t.iat[0], unit="ms").strftime("%d.%m.%y"), f"L/S {r.ls:.2f} фанд {r.f:.2f} открытие {o:g} макс {(g.h.max()/o-1)*100:+.0f}% ({pd.to_datetime(g.t[g.h.idxmax()],unit='ms'):%d.%m}) мин {(g.l.min()/o-1)*100:+.0f}% ({pd.to_datetime(g.t[g.l.idxmin()],unit='ms'):%d.%m}) закр {(g.c.iat[-1]/o-1)*100:+.0f}%")
