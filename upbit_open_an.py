import pandas as pd, numpy as np, sys
x = pd.read_csv("results/upbit_open/events.csv.gz"); x["d"] = pd.to_datetime(x.t, unit="ms"); x["y"] = x.d.dt.year; print(len(x), x.d.min(), x.d.max(), x.groupby("y").size().to_dict())
f = lambda v: f"{v.mean():+5.1f}±{v.std()/max(len(v),1)**.5:.1f}" if len(v) > 2 else "   —   "
L = [c for c in x if c[:2] in ("Л ", "Ш ")]
for P in ("открытие", "другой", "контроль"):
    for s, z in x[x["сигнал"].str.startswith(P)].groupby("сигнал"):
        if len(z) < 15: continue
        print(f"\n{s} n={len(z)} (25: {(z.y==2025).sum()}, 26: {(z.y==2026).sum()}) макс24 {z['макс 24ч'].median():.0f}%"); print("  " + " | ".join(f"{c} {f(z[c].dropna())}" for c in L if c not in ("Л с10 1ч","Л с10 2ч","Л с15 1ч","Л с15 2ч")))
