"""Что общего у удачных сделок (ордер над верхом 15м-свечи): признак → доля удачных (+20% раньше −10% за 3 дня), отдельно 2022–24 и 2025–26."""
import glob, sys, warnings, numpy as np, pandas as pd
warnings.filterwarnings("ignore")
from sklearn.metrics import roc_auc_score as auc
from sklearn.ensemble import HistGradientBoostingClassifier as H
A = pd.concat([pd.read_csv(f) for f in sorted(glob.glob("results/candle15_win/y*.csv.gz"))]).reset_index(drop=True).copy(); d = pd.to_datetime(A.t, unit="ms"); A["y"] = d.dt.year; A["d"] = d.dt.date; Y = "л с10 т20 3д"
print("свечей", A.groupby(["порог", "y"]).size().unstack().to_string()); A = A.dropna(subset=[Y]); A["w"] = (A[Y] > 15).astype(int); a, b = A.y <= 2024, A.y > 2024
for th in (20, 30, 50, 100):
    q = A["порог"] == th
    for c in (Y, "л с10 т30 3д", "л с15 т20 3д", "л с5 т20 3д", "л скрай т20 3д", "л с10 т0 1д"): print(th, f"{c:16}", *(f"{A[q&z][c].mean():+.2f} (n{(q&z).sum()}, удач {A[q&z].w.mean():.0%})" for z in (a, b)))
A = A.replace([np.inf, -np.inf], np.nan); F = [c for c in A if c not in ("s", "t", "порог", "y", "d", "w", "л t", "макс3д") and not c.startswith("л с") and not c.startswith("л ч")]
for th in (20, 30, 100):
    Q = A[A["порог"] == th]; print(f"\n=== порог ×{th}: признаки по силе (AUC 0.5 = бесполезен)"); R = []
    for f in F:
        z = [Q[(Q.y <= 2024) & Q[f].notna()], Q[(Q.y > 2024) & Q[f].notna()]]
        if min(len(v) for v in z) < 300: continue
        u = [auc(v.w, v[f]) for v in z]; R.append((min(abs(u[0] - .5), abs(u[1] - .5)) if (u[0] - .5) * (u[1] - .5) > 0 else -1, f, u))
    for s_, f, u in sorted(R, reverse=True)[:14]:
        e = Q[Q.y <= 2024][f].quantile([.2, .4, .6, .8]).to_numpy(); k = np.searchsorted(e, Q[f]); o = [f"{Q[(Q.y<=2024)&(k==i)&Q[f].notna()].w.mean():.0%}/{Q[(Q.y>2024)&(k==i)&Q[f].notna()].w.mean():.0%} ({Q[(Q.y<=2024)&(k==i)&Q[f].notna()][Y].mean():+.1f}/{Q[(Q.y>2024)&(k==i)&Q[f].notna()][Y].mean():+.1f})" for i in range(5)]
        print(f"{f:18} AUC {u[0]:.3f}/{u[1]:.3f}", np.round(e, 2), " | ".join(o))
    print("удачные против неудачных, медианы 25–26:"); V = Q[Q.y > 2024]; print(" ; ".join(f"{f}: {V[V.w==1][f].median():.3g}/{V[V.w==0][f].median():.3g}" for f in F))
    tr, te = Q[Q.y <= 2024], Q[Q.y > 2024]; m = H(max_depth=3, learning_rate=.04, max_iter=150, min_samples_leaf=60, l2_regularization=5, random_state=0).fit(tr[F], tr.w); p = m.predict_proba(te[F])[:, 1]; cut = np.quantile(m.predict_proba(tr[F])[:, 1], .9); s = te[p >= cut]
    print(f"МОДЕЛЬ ×{th}: AUC 25–26 {auc(te.w, p):.3f}; верхние по порогу 22–24: {len(s)} сделок, удач {s.w.mean():.0%} (все {te.w.mean():.0%}), {Y} {s[Y].mean():+.2f}, т30 {s['л с10 т30 3д'].mean():+.2f}; по годам", s.groupby("y")[Y].mean().round(2).to_dict(), "топ-5%:", te[p >= np.quantile(p, .95)][Y].mean().round(2))
    # обучение внутри 2025, проверка 2026
    tr, te = Q[Q.y <= 2025], Q[Q.y == 2026]; m.fit(tr[F], tr.w); p = m.predict_proba(te[F])[:, 1]; cut = np.quantile(m.predict_proba(tr[F])[:, 1], .9); s = te[p >= cut]; print(f"  обучение 22–25 → 2026: AUC {auc(te.w, p):.3f}, {len(s)} сделок, удач {s.w.mean():.0%} (все {te.w.mean():.0%}), {s[Y].mean():+.2f}")
