"""Широкий откат: средние по сделкам, срезанные, по следам; потом слоты со сложным процентом."""
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd, sys, io, contextlib, wide_trail as W
X = pd.read_csv("results/hold/wide_trail.csv.gz"); N = list(W.TR) + list(W.HV); BD = {"L3": 14, "L3f": 5, "кс": 14}
b = np.array([x[f"вкл20 откат10 {BD[s]}д"] for s, x in zip(X["стратегия"], X.to_dict("records"))]); print("сверка базы с симуляцией: разница", pd.Series(b - X.r).groupby(X["стратегия"]).describe()[["count", "mean", "50%", "std"]].round(2).to_string()); ok = X["пик30"].notna()
print("пик за 30 дней ≥+50/100/200/500%:", {s: [round((g["пик30"] >= k).mean(), 2) for k in (50, 100, 200, 500)] for s, g in X[ok].groupby("стратегия")})
if len(sys.argv) == 1:
    for s in ("L3", "L3f", "кс"):
        print(f"\n== {s}: средний % (срез до +60) по годам | лучше базы на сделку ± | ср. часов")
        for dy in ((5, 14, 30) if s == "L3f" else (14, 30)):
            for n in N:
                g = X[(X["стратегия"] == s) & ok]; c = f"{n} {dy}д"; base = g[f"вкл20 откат10 {BD[s]}д"]; o = []
                for y in (2025, 2026): z = g[g.y == y]; df = z[c] - base[z.index]; o.append(f"{z[c].mean():+.2f} ({z[c].clip(upper=60).mean():+.2f}) Δ{df.mean():+.2f}±{df.std()/len(z)**.5:.2f}")
                print(f"{c:36}", " | ".join(o), f"| {g['ч '+c].mean():.0f} ч")
    sys.exit()
y = int(sys.argv[1]); X_, ok_, BD_ = X, ok, BD; sys.argv = ["x", str(y)]; s_ = open("reserve_check.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index("for HRS in")])
X, ok, BD = X_, ok_, BD_; HRS = 12; K["разблокировка"] = .5; B0 = Z.copy(); w = X[ok & (X.y == y)]; key = {(a, m, int(t)): i for a, m, t, i in zip(w["стратегия"], w["монета"], w["вход"], w.index)}; ix = [key.get((a, m, int(t))) for a, m, t in zip(B0["стратегия"], B0["монета"], B0["вход"])]
def go(nm, ru):
    global Z, CT
    Z = B0.copy(); r, v = Z.r.to_numpy(float).copy(), Z["выход"].to_numpy().copy()
    for q, i in enumerate(ix):
        s = B0["стратегия"].iat[q]
        if i is None or s not in ru: continue
        c = ru[s]; r[q] = X.at[i, c]; v[q] = B0["вход"].iat[q] + int(X.at[i, "ч " + c] * 3600000)
    Z["r"], Z["выход"] = r, v; CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)]); R = [sim(Z, i, .15, .5) for i in range(600)]; e = np.array([x[0] for x in R]); print(f"{y} {nm:46s} ср ${np.median(e):7,.0f} 5% ${np.percentile(e,5):6,.0f} худш ${e.min():6,.0f} проc {np.median([x[1] for x in R]):.0f}%", flush=True)
print("нет пары", sum(i is None for i, s in zip(ix, B0["стратегия"]) if s in BD)); go("база (симуляция)", {}); go("база (5м заново)", {s: f"вкл20 откат10 {BD[s]}д" for s in BD})
for n in ("вкл20 откат15", "вкл20 откат20", "вкл20 откат25", "вкл20 откат30", "вкл30 откат10", "вкл30 откат15", "вкл30 откат20", "вкл50 откат20", "вкл50 откат30", "ступени 20:10 50:20 100:30", "ступени 20:10 50:15 100:25", "ступени 20:10 100:20", "½ откат10 + ½ вкл20 откат30", "вкл50 откат10", "вкл50 откат15"):
    go(f"все: {n}", {s: f"{n} {BD[s]}д" for s in BD}); go(f"только сквиз: {n}", {**{s: f"вкл20 откат10 {BD[s]}д" for s in BD}, "кс": f"{n} 14д"}); go(f"только L3+⚡: {n}", {"L3": f"{n} 14д", "L3f": f"{n} 5д", "кс": "вкл20 откат10 14д"})
