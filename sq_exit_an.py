import numpy as np, pandas as pd, warnings; warnings.filterwarnings("ignore")
X = pd.read_csv("results/hold/sq_exit.csv.gz"); X = X[X["пик30"].notna()].sort_values(["монета", "вход"]); X["п"] = np.where(X.y <= 2024, "21–24", X.y.astype(str)); print(X.groupby("y").size().to_dict())
def take(c):                                     # одна позиция на монету: следующий сигнал — после закрытия прошлой
    k, e = [], {}
    for m, w, h in zip(X["монета"], X["вход"], X["ч " + c]):
        ok = w >= e.get(m, 0); k.append(ok)
        if ok: e[m] = w + h * 3600000
    return X[k]
def f(z, c): 
    v = z[c]; u = (v - v.mean()).groupby(z["вход"] // (7 * 864 * 10**5)).sum(); return f"{v.mean():+5.1f}±{(u**2).sum()**.5/len(v):3.1f} срез {v.clip(upper=50).mean():+4.1f} без3 {v.drop(v.nlargest(3).index).mean():+4.1f} ({len(v)},{(v>0).mean():.0%})"
for d in (14, 30):
    print(f"\nдержим {d} дней, по одной позиции на монету")
    for a in (15, 20, 25, 30, 40, 50, 60, 70, 80, 100):
        for c in (10, 15, 20) if a != 50 else (8, 10, 12, 15, 20, 25, 30): n = f"вкл{a} откат{c} {d}д"; z = take(n); print(f"{n:22}", " | ".join(f"{p}: {f(z[z['п'] == p], n)}" for p in ("21–24", "2025", "2026")))
print("\nпо годам вкл20/10 и вкл50/10:"); 
for n in ("вкл20 откат10 14д", "вкл50 откат10 14д"): z = take(n); print(n, z.groupby("y")[n].agg(["count", "mean", lambda v: (v < -14).mean(), "max"]).round(2).to_string())
