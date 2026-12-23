"""Предсказать памп моделью сразу по всем признакам (23.12.2026). Дневные свечи всех фьючерсов (и делистнутых), вход — открытие следующего дня.
Обучение только на прошлом: тест-год Y учится на всём до Y (с зазором 10 дней). Цель: максимум ≥ +25% раньше, чем −12%, за 3 дня (стоп и цель в один день — стоп).
Сделки (−0,3%, фандинг; в одном дне стоп раньше тейка): X1 стоп 12 / тейк 25 / 3 дня; X2 стоп 15 / тейк 40 / 7 дней; X3 стоп 20 / без тейка / 7 дней; X4 стоп 12, после +15% подвижный 12% / 7 дней."""
import json, sys
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier as GB
RICH = len(sys.argv) > 1 and sys.argv[1] == "rich"; D = 86400000
d = pd.read_csv("results/slide26/all.csv.gz" if RICH else "results/alts_down/daily.csv.gz").sort_values(["s", "t"]).reset_index(drop=True)
we = pd.to_datetime(d.t, unit="ms").dt.dayofweek >= 5; r = d.assign(we=we).groupby(["s", "we"]).q.median().unstack(); d = d[~d.s.isin(r.index[(r[True] / r[False]) <= .25])].reset_index(drop=True)
P = []
for s, g in d.groupby("s", sort=False):
    if len(g) < 40: continue
    o, h, l, c, q = (g[x].to_numpy(float) for x in "ohlcq"); C, Q = pd.Series(c), pd.Series(q); n = len(g); f = pd.DataFrame({"s": s, "t": g.t.to_numpy()}); pc = C.shift(1).to_numpy(); up = h / pc - 1
    for k in (1, 3, 7, 14, 30, 60): f[f"ход{k}"] = (C / C.shift(k) - 1).to_numpy()
    H_, L_ = pd.Series(h), pd.Series(l)
    for k in (7, 30, 90): hi, lo = H_.rolling(k, min_periods=k // 2).max(), L_.rolling(k, min_periods=k // 2).min(); f[f"от макс{k}"] = c / hi - 1; f[f"от мин{k}"] = c / lo - 1; f[f"ширина{k}"] = hi / lo - 1
    rg = pd.Series((h - l) / c); f["размах1/30"] = rg / rg.rolling(30, min_periods=15).mean(); f["размах30"] = rg.rolling(30, min_periods=15).mean(); f["размах7/30"] = rg.rolling(7).mean() / f["размах30"]; f["закр в свече"] = (c - l) / np.maximum(h - l, 1e-12); f["верхняя тень"] = (h - np.maximum(o, c)) / c
    f["об1/30"] = Q / Q.rolling(30, min_periods=15).median(); f["об3/30"] = Q.rolling(3).mean() / Q.rolling(30, min_periods=15).median(); f["об7/90"] = Q.rolling(7).mean() / Q.rolling(90, min_periods=30).median(); f["оборот"] = np.log10(Q.rolling(7).median() + 1)
    pm = pd.Series((up >= .25).astype(float)); f["пампов30"], f["пампов90"], f["пампов365"] = (pm.rolling(k, min_periods=1).sum() for k in (30, 90, 365)); w = np.where(pm > 0, np.arange(n), np.nan); f["дней с пампа"] = np.arange(n) - pd.Series(w).ffill().to_numpy(); f["макс рывок90"] = pd.Series(up).rolling(90, min_periods=20).max().to_numpy(); f["возраст"] = np.arange(n)
    tb = g.tb.to_numpy(float); tb = tb if np.nanmedian(tb) < 1.01 else tb / np.maximum(q, 1); f["покупки"] = tb; f["покупки7"] = pd.Series(tb).rolling(7).mean(); fd = g.f.fillna(0).to_numpy(float); f["фандинг1"] = fd; f["фандинг7"] = pd.Series(fd).rolling(7).sum()
    if RICH:
        oi, cap = pd.Series(g.oi.to_numpy(float)), g.cap.to_numpy(float)
        for k in (1, 3, 7, 30): f[f"OI{k}"] = oi / oi.shift(k) - 1
        f["OI/капа"] = oi / cap; f["капа"] = np.log10(np.where(cap > 0, cap, np.nan)); f["оборот/капа"] = Q / cap; f["OI/оборот"] = oi / Q; f["спот доля"] = g.sq.to_numpy(float) / np.maximum(q, 1); f["сделка $"] = q / np.maximum(g.n.to_numpy(float), 1) / (Q / np.maximum(g.n.to_numpy(float), 1)).rolling(30, min_periods=10).median()
        for x in ("ta", "tp", "ls", "tk"): z = pd.Series(g[x].to_numpy(float)); f[x] = z; f[x + "д7"] = z / z.shift(7)
    y = np.zeros(n); X = np.full((n, 4), np.nan)
    for i in range(30, n - 1):
        e = o[i + 1]; hh, ll = h[i + 1:i + 8] / e - 1, l[i + 1:i + 8] / e - 1; m = len(hh); cc = c[i + 1:i + 8] / e - 1; fs = np.cumsum(fd[i + 1:i + 8])
        a = np.flatnonzero(ll[:3] <= -.12); b = np.flatnonzero(hh[:3] >= .25); y[i] = len(b) and (not len(a) or b[0] < a[0])
        for j, (st, tp, mx) in enumerate(((.12, .25, 3), (.15, .4, 7), (.2, 9e9, 7))):
            k = min(mx, m); a = np.flatnonzero(ll[:k] <= -st); b = np.flatnonzero(hh[:k] >= tp); ia, ib = (a[0] if len(a) else 99), (b[0] if len(b) else 99); z = min(ia, ib, k - 1); X[i, j] = ((-st if ia <= ib and ia < 99 else tp if ib < 99 else cc[k - 1]) * 100 - fs[z] - .3)
        pk, res, z = 0., None, m - 1                                          # осторожно: в одном дне сначала стоп −12; откат 12% от нового максимума дня считаем случившимся
        for z in range(m):
            S = -.12 if pk < .15 else (1 + pk) * .88 - 1
            if ll[z] <= S: res = min(S, o[i + 1 + z] / e - 1); break
            pk = max(pk, hh[z])
            if pk >= .15 and ll[z] <= (1 + pk) * .88 - 1: res = (1 + pk) * .88 - 1; break
        X[i, 3] = (cc[z] if res is None else res) * 100 - fs[z] - .3
    f["y"] = y; f[["X1", "X2", "X3", "X4"]] = np.minimum(X, 200); f["q7"] = Q.rolling(7).median(); f["i"] = np.arange(n); P.append(f.iloc[30:n - 1])
A = pd.concat(P, ignore_index=True); g = A.groupby("t"); A["рын1"], A["рын7"], A["рын30"] = (g[x].transform("median") for x in ("ход1", "ход7", "ход30")); A["ширина рынка"] = (A["ход7"] > 0).groupby(A.t).transform("mean"); A["пампов в рынке"] = g["макс рывок90"].transform("median"); A["сильнее рынка7"] = A["ход7"] - A["рын7"]; A["день"] = pd.to_datetime(A.t, unit="ms").dt.dayofweek
A = A[A.q7 >= 1e6].replace([np.inf, -np.inf], np.nan).reset_index(drop=True); dt = pd.to_datetime(A.t, unit="ms"); A["год"] = dt.dt.year; F = [x for x in A.columns if x not in ("s", "t", "y", "X1", "X2", "X3", "X4", "q7", "год", "i")]
print("строк", len(A), "монет", A.s.nunique(), "признаков", len(F), "база y", A.groupby("год").y.mean().round(4).to_dict())
cuts = [pd.Timestamp(f"{y}-01-01") for y in (2022, 2023, 2024, 2025, 2026)] if not RICH else list(pd.date_range("2025-07-01", "2026-12-01", freq="2MS")); A["p"] = np.nan
for j, c0 in enumerate(cuts):
    c1 = cuts[j + 1] if j + 1 < len(cuts) else pd.Timestamp("2027-01-01"); tr = dt < c0 - pd.Timedelta(days=10); te = (dt >= c0) & (dt < c1)
    p = np.mean([GB(max_iter=250, learning_rate=.04, max_leaf_nodes=15, min_samples_leaf=400, l2_regularization=5, max_features=.4, random_state=z).fit(A.loc[tr, F], A.loc[tr, "y"]).predict_proba(A.loc[te, F])[:, 1] for z in range(3)], axis=0); A.loc[te, "p"] = p
T = A[A.p.notna()].copy(); T["ранг"] = T.groupby("t").p.rank(ascending=False, method="first"); T["дец"] = T.groupby("год").p.rank(pct=True); print("просадка модели: доля дампов −12% раньше", {k: round((T[m].X1 <= -11).mean(), 3) for k, m in (("все", T.p > 0), ("верх 2%", T["дец"] > .98))})
from sklearn.metrics import roc_auc_score
print("AUC по годам", {y: round(roc_auc_score(z.y, z.p), 3) for y, z in T.groupby("год")})
def show(nm, z): print(f"{nm:26s}", " | ".join(f"{y}: памп {g.y.mean():.1%} " + " ".join(f"{g[x].mean():+.2f}" for x in ("X1", "X2", "X3", "X4")) + f" (n{len(g)})" for y, g in z.groupby("год")))
show("все монеты", T); show("верхние 10%", T[T["дец"] > .9]); show("верхние 2%", T[T["дец"] > .98]); show("верхние 0,5%", T[T["дец"] > .995]); show("топ-1 дня", T[T["ранг"] == 1]); show("топ-3 дня", T[T["ранг"] <= 3]); show("нижние 50%", T[T["дец"] <= .5])
from sklearn.inspection import permutation_importance
z = T[T["год"] == 2026].sample(min(30000, (T["год"] == 2026).sum()), random_state=1); m = GB(max_iter=250, learning_rate=.04, max_leaf_nodes=15, min_samples_leaf=400, l2_regularization=5, max_features=.4, random_state=0).fit(A.loc[A["год"] < 2026, F], A.loc[A["год"] < 2026, "y"]); im = permutation_importance(m, z[F], z.y, scoring="roc_auc", n_repeats=2, random_state=0); print("важнее всего:", [(F[i], round(im.importances_mean[i], 4)) for i in np.argsort(-im.importances_mean)[:14]])
print("\nСЕРИЙНЫЕ: дней с рывком ≥25% за прошлые 90 дней"); 
for a, b in ((0, 0), (1, 1), (2, 3), (4, 6), (7, 99)): show(f"{a}–{b}", T[T["пампов90"].between(a, b)])
T[["s", "t", "y", "p", "X1", "X2", "X3", "X4", "год", "ранг", "пампов90"]].to_csv(f"/tmp/pump_ml_{'rich' if RICH else 'base'}.csv", index=False)

print("\nСВЕРХ РЫНКА (минус среднее всех монет в тот же день), по неделям ± ошибка")
for x in ("X1", "X2", "X3", "X4"): T[x + "+"] = T[x] - T.groupby("t")[x].transform("mean")
T["w"] = T.t // (7 * D)
for nm, z in (("топ-1 дня", T[T["ранг"] == 1]), ("топ-3 дня", T[T["ранг"] <= 3]), ("топ-10 дня", T[T["ранг"] <= 10])):
    for x in ("X2", "X3", "X4"): g = z.groupby("w")[[x, x + "+"]].mean(); print(f"{nm:12s} {x} {g[x].mean():+.2f}±{g[x].std() / len(g) ** .5:.2f} сверх {g[x + '+'].mean():+.2f}±{g[x + '+'].std() / len(g) ** .5:.2f} без 1% лучших {z[x].sort_values()[:-max(1, len(z) // 100)].mean():+.2f}")
