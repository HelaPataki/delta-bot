import numpy as np, pandas as pd, warnings; warnings.filterwarnings("ignore")
from sklearn.ensemble import HistGradientBoostingRegressor as G
P = pd.read_pickle("/tmp/deep.pkl"); F = [c for c in P.columns if c not in ("t", "s", "y", "альты30") and not c.startswith(("ш7", "ш14", "фон"))]; D = 86400000
P = P[P.y >= 2021].reset_index(drop=True); RK = P[F].groupby(P.t).rank(pct=True).astype("float32"); day = P.t // D
print("ПРИЗНАКИ: шорт верхних 10% минус фон / нижних 10% минус фон, 14 дней, по годам")
ex = (P["ш14"] - P["фон14"]); wk = (day // 14); out = []
for k in F:
    row = {"признак": k}
    for side, m in (("верх", RK[k] >= .9), ("низ", RK[k] <= .1)):
        g = ex[m].groupby([P.y[m], wk[m]]).mean(); yy = g.groupby(level=0).mean(); row[side] = " ".join(f"{v:+.1f}" for v in yy); row["мин " + side] = yy.min(); row["t " + side] = g.mean() / (g.std() / len(g) ** .5)
    out.append(row)
T = pd.DataFrame(out); T["лучше"] = T[["мин верх", "мин низ"]].max(axis=1); print(T.sort_values("лучше", ascending=False).head(22).round(1).to_string(index=False))
def trades(S, top, hd):                                           # каждый день top монет с лучшей оценкой, монета раз в hd дней
    x = P[S.notna()].assign(z=S[S.notna()]).sort_values(["t", "z"], ascending=[True, False]); x["n"] = x.groupby("t").cumcount(); x = x[x.n < top]; last = {}; K = []
    for i, s, t in zip(x.index, x.s, x.t):
        if t - last.get(s, 0) >= hd * D: K.append(i); last[s] = t
    return P.loc[K]
def rep(nm, X, hd):
    o = []
    for a, z in X.groupby("y"): e = (z[f"ш{hd}"] - z[f"фон{hd}"]).groupby(z.t // (hd * D)).mean(); o.append(f"{a}: {z[f'ш{hd}'].mean():+.1f} фон {z[f'фон{hd}'].mean():+.1f} сверх {e.mean():+.1f}±{e.std() / len(e) ** .5:.1f} +{(z[f'ш{hd}'] > 0).mean():.0%} n{len(z)}")
    u = X[X["альты30"] > 0]; o.append(f"| альты росли: {u[f'ш{hd}'].mean():+.1f}, сверх {(u[f'ш{hd}'] - u[f'фон{hd}']).mean():+.1f} n{len(u)}"); print(f"{nm}: " + " ; ".join(o))
S = {}
for hd in (7, 14):
    s = pd.Series(np.nan, P.index); tgt = (P[f"ш{hd}"] - P[f"фон{hd}"]).clip(-25, 25)
    for yr in (2023, 2024, 2025, 2026):
        cut = pd.Timestamp(f"{yr}-01-01").value // 10**6 - (hd + 1) * D; tr = (P.t < cut) & tgt.notna(); te = P.y == yr; p = np.zeros(te.sum())
        for sd in range(3): p += G(max_depth=5, max_iter=250, learning_rate=.03, min_samples_leaf=500, l2_regularization=10, max_features=.4, random_state=sd).fit(RK[tr], tgt[tr]).predict(RK[te])
        s[te] = p / 3
    S[hd] = s
    for top in (1, 3, 10): rep(f"МОДЕЛЬ {hd}д, топ-{top} в день", trades(s, top, hd), hd)
P["мод7"], P["мод14"] = S[7], S[14]; P.to_pickle("/tmp/deep2.pkl")
