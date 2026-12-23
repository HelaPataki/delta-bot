"""Можно ли узнать сползание заранее. Подбор 2025, проверка 2026. Шорт с открытия следующего дня, 17 дней, стоп 20% (по хаю дня), фандинг, −0,3% издержек.
Фон — такой же шорт всех альтов (капа ≤ 400M) в тот же день. Одна монета — не чаще раза в 17 дней."""
import numpy as np, pandas as pd
from slide26_rep_f import F
P = pd.read_pickle("/tmp/slide.pkl"); P["y"] = P.d.dt.year; W = 17; R = []
A = pd.read_csv("results/slide26/all.csv.gz", usecols=["s", "t", "o", "h", "c", "f"]).sort_values(["s", "t"])
for s, g in A.groupby("s"):
    o, h, c, f = (g[x].to_numpy() for x in "ohcf"); f = np.nan_to_num(f); n = len(g)
    for st in (15, 20, 30):
        r = np.full(n, np.nan)
        for i in range(n - W - 1):
            e = o[i + 1]; w = np.flatnonzero(h[i + 1:i + 1 + W] >= e * (1 + st / 100))
            if len(w): j = i + 1 + w[0]; px = max(e * (1 + st / 100), o[j]); r[i] = (1 - px / e) * 100 + f[i + 1:j + 1].sum() - .3
            else: r[i] = (1 - c[i + W] / e) * 100 + f[i + 1:i + 1 + W].sum() - .3
        g[f"ш{st}"] = r
    R.append(g[["s", "t", "ш15", "ш20", "ш30"]])
P = P.merge(pd.concat(R), on=["s", "t"]); P = P[P["ш20"].notna()].reset_index(drop=True); P["фон"] = P.groupby("t")["ш20"].transform("mean"); P["сполз"] = P["вид"] == "сползание"
P["альты30"] = P.groupby("t")["ход30"].transform("median"); P["рынок"] = np.where(P["альты30"] >= 0, "растёт", "падает")
def one(M):
    x = P[M].sort_values(["s", "t"]); last = {}; k = []
    for i, s, t in zip(x.index, x.s, x.t):
        if t - last.get(s, 0) >= W * 86400000: k.append(i); last[s] = t
    return P.loc[k]
def rep(nm, M):
    o = []
    for lab, m in (("2025", P.y == 2025), ("2026", P.y == 2026), ("2026 рынок растёт", (P.y == 2026) & (P["рынок"] == "растёт"))):
        x = one(M & m)
        if len(x) < 5: o.append(f"{lab}: n{len(x)}"); continue
        wk = (x["ш20"] - x["фон"]).groupby(x.t // (7 * 86400000)).mean()
        o.append(f"{lab}: n{len(x)} сполз {x['сполз'].mean():.0%} шорт {x['ш20'].mean():+.1f} (ст15 {x['ш15'].mean():+.1f}, ст30 {x['ш30'].mean():+.1f}) +{(x['ш20'] > 0).mean():.0%} сверх фона {wk.mean():+.1f}±{wk.std() / len(wk) ** .5:.1f}")
    print(f"{nm:42s} | " + " | ".join(o))
q = lambda c: P[c]; pump = q("дней с пампа20").between(4, 30); off = q("от хая30") <= -15; fade = q("об7/об30 до") <= .8
print("доля сползаний в среднем", P.groupby("y")["сполз"].mean().round(3).to_dict()); T = pd.Series(True, P.index)
rep("все альты", T); rep("после пампа 4–30 дн", pump); rep("+ ниже хая на 15%+", pump & off); rep("+ объём затухает", pump & off & fade); rep("+ молодая (<1 г.)", pump & off & fade & (q("возраст") < 365)); rep("+ OI/капа ≥ 8%", pump & off & fade & (q("OI/капа %") >= 8)); rep("+ фандинг ≥ 0", pump & off & fade & (q("фанд7 %/день") >= 0)); rep("молодая (<1 г.)", q("возраст") < 365); rep("тихая: об ≤5% пика, без пампа 30+", (q("об к пику90") <= 5) & (q("дней с пампа20") > 30)); rep("низкий объём (об/капа ≤2%)", q("об/капа %") <= 2)
# уже сползает: прошлые 17 дней были сползанием
pr = P[["s", "t", "сполз", "fr"]].copy(); pr["t"] += W * 86400000; Z = P.merge(pr.rename(columns={"сполз": "прош", "fr": "прош_fr"}), on=["s", "t"], how="left"); a = Z["прош"].fillna(False).astype(bool).set_axis(P.index)
rep("уже сползает 17 дней", a); rep("уже сползает + объём затухает", a & fade); rep("уже сползает, альты растут", a & (P["рынок"] == "растёт"))
r = P["ход30"] - P["альты30"]; rep("слабее альтов на 20%+ за 30 д", r <= -20); rep("слабее на 20%+, альты растут", (r <= -20) & (P["рынок"] == "растёт")); rep("сильнее альтов на 50%+", r >= 50)
from sklearn.ensemble import HistGradientBoostingClassifier as G, HistGradientBoostingRegressor as GR
from sklearn.metrics import roc_auc_score as auc
tr, te = (P.y == 2025) & (P.d <= "2025-12-10"), P.y == 2026; X = P[F].groupby(P.t).rank(pct=True)
m = G(max_depth=4, max_iter=150, learning_rate=.05, min_samples_leaf=300, l2_regularization=5).fit(X[tr], P["сполз"][tr]); s = pd.Series(m.predict_proba(X)[:, 1], P.index)
print("МОДЕЛЬ сползание: AUC 2025", round(auc(P["сполз"][tr], s[tr]), 3), "2026", round(auc(P["сполз"][te], s[te]), 3)); rk = s.groupby(P.t).rank(pct=True); rep("верхние 5% модели", rk >= .95)
m2 = GR(max_depth=4, max_iter=150, learning_rate=.03, min_samples_leaf=400, l2_regularization=5).fit(X[tr], (P["ш20"] - P["фон"])[tr]); s2 = pd.Series(m2.predict(X), P.index); rep("верхние 5% модели прибыли", s2.groupby(P.t).rank(pct=True) >= .95)
