"""Вторая модель (настоящий/ложный старт): обучение только на прошлом, тест по полугодиям с 2024-01. Отбор — по порогу, посчитанному на прошлых предсказаниях."""
import glob, sys, numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier as GC, HistGradientBoostingRegressor as GR
from sklearn.metrics import roc_auc_score
A = pd.concat([pd.read_csv(f) for f in sorted(glob.glob("results/pump_start2/y*.csv.gz"))], ignore_index=True).replace([np.inf, -np.inf], np.nan); A["dt"] = pd.to_datetime(A.day, unit="ms"); A["год"] = A.dt.dt.year; A["w"] = A.day // (7 * 86400000)
F = [c for c in A.columns if not c.startswith("Y ") and c not in ("s", "day", "l", "t", "dt", "год", "w")]; print("стартов", A.groupby("порог").size().to_dict(), "признаков", len(F), "hit", A.groupby("год")["Y hit"].mean().round(3).to_dict())
LX, SX = ["Y с8 п10/10 3д", "Y с8 п15/15 7д", "Y с5 т30 3д"], ["Y ш с8 т8 1д", "Y ш с12 т12 3д", "Y ш с15 3д"]
P = dict(max_iter=200, learning_rate=.04, max_leaf_nodes=8, min_samples_leaf=150, l2_regularization=20, max_features=.3); cuts = list(pd.date_range("2023-07-01", "2026-07-01", freq="6MS"))
for c in ("pH", "pL", "pS"): A[c] = np.nan
for j, c0 in enumerate(cuts):
    c1 = cuts[j + 1] if j + 1 < len(cuts) else pd.Timestamp("2027-01-01"); tr = A.dt < c0 - pd.Timedelta(days=8); te = (A.dt >= c0) & (A.dt < c1); X, Z = A.loc[tr, F], A.loc[te, F]
    A.loc[te, "pH"] = np.mean([GC(random_state=z, **P).fit(X, A.loc[tr, "Y hit"]).predict_proba(Z)[:, 1] for z in range(4)], axis=0)
    A.loc[te, "pL"] = np.mean([GR(random_state=z, **P).fit(X, A.loc[tr, "Y с8 п15/15 7д"].clip(-10, 40)).predict(Z) for z in range(4)], axis=0)
    A.loc[te, "pS"] = np.mean([GR(random_state=z, **P).fit(X, A.loc[tr, "Y ш с12 т12 3д"]).predict(Z) for z in range(4)], axis=0)
T = A[A.pH.notna()].sort_values("t").copy()
for c in ("pH", "pL", "pS"):                                     # доля ПРОШЛЫХ предсказаний (того же порога) ниже нынешнего
    T["q" + c] = T.groupby("порог")[c].transform(lambda x: x.shift(1).expanding(300).apply(lambda v: 0, raw=True)) if False else np.nan
    for p, g in T.groupby("порог"):
        v = g[c].to_numpy(); q = np.full(len(v), np.nan); import bisect; S = []
        for i, x in enumerate(v):
            if i >= 300: q[i] = bisect.bisect_left(S, x) / len(S)
            bisect.insort(S, x)
        T.loc[g.index, "q" + c] = q
T.to_pickle("/tmp/pump2.pkl"); T = T[T["год"] >= 2024]
print("AUC hit:", {(p, y): round(roc_auc_score(g["Y hit"], g.pH), 3) for (p, y), g in T.groupby(["порог", "год"])}); print("связь pL с итогом (ранг):", {y: round(g[["pL", LX[1]]].corr("spearman").iloc[0, 1], 3) for y, g in T.groupby("год")}, "pS:", {y: round(g[["pS", SX[1]]].corr("spearman").iloc[0, 1], 3) for y, g in T.groupby("год")})
def nodup(z, x):
    k, till = [], {}
    for i, s, t, u in zip(z.index, z.s, z.t, z[x + " до"]):
        if t >= till.get(s, 0): k.append(i); till[s] = u
    return z.loc[k]
def line(nm, z, x):
    z = nodup(z.sort_values("t"), x); g = z.groupby("w")[x].mean()
    if len(z) > 15: print(f"{nm:34s} {x[2:]:15s} {z[x].mean():+.2f}±{g.std()/len(g)**.5:.2f} без1% {z[x].sort_values()[:-max(1,len(z)//100)].mean():+.2f} плюс {(z[x]>0).mean():.0%} | " + " ".join(f"{y%100}:{q[x].mean():+.1f}({len(q)})" for y, q in z.groupby("год")))
if __name__ == "__main__":
    for p in (5, 8, 12):
        Q = T[T["порог"] == p]; print(f"\n=== старт +{p}% (без повторов монеты)")
        for x in LX: line("все", Q, x)
        for c in ("qpH", "qpL"):
            for a in (.7, .9): [line(f"ЛОНГ {c[2:]} верх {1-a:.0%}", Q[Q[c] >= a], x) for x in LX]
        line("топ-3 списка", Q[Q.rk <= 3], LX[1]); line("топ-3 + pL верх 30%", Q[(Q.rk <= 3) & (Q.qpL >= .7)], LX[1])
        for x in SX: line("все", Q, x)
        for a in (.7, .9): [line(f"ШОРТ pS верх {1-a:.0%}", Q[Q.qpS >= a], x) for x in SX]; line(f"ШОРТ hit низ {1-a:.0%}", Q[Q.qpH <= 1 - a], SX[1])
    from sklearn.inspection import permutation_importance
    tr, te = A[A["год"] < 2026], A[A["год"] == 2026]; m = GR(random_state=0, **P).fit(tr[F], tr["Y с8 п15/15 7д"].clip(-10, 40)); im = permutation_importance(GC(random_state=0, **P).fit(tr[F], tr["Y hit"]), te[F], te["Y hit"], scoring="roc_auc", n_repeats=3, random_state=0); print("\nважнее для hit:", [(F[i], round(im.importances_mean[i], 4)) for i in np.argsort(-im.importances_mean)[:12]])
