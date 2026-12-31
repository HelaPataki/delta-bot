"""Upbit: закрыть, как только накопленный фандинг ≤ −X (проверка каждые 12 ч) — на сделку и во всём нынешнем боте, парные прогоны, $100."""
import sys, io, contextlib, pandas as pd
u = pd.read_pickle("/tmp/ub.pkl"); g_ = pd.read_csv("results/upbit_listing/upbit_grid.csv.gz")[["монета", "вход", "с30 т0 7д"]]; BON = float(sys.argv[2]) if len(sys.argv) > 2 else 0; u = u.merge(g_, on=["монета", "вход"], how="left"); f_ = pd.read_csv("results/upbit_listing/upbit_funding_payments.csv.gz"); f_ = f_[f_["ставка %"] <= -1].groupby(["монета", "вход"]).size().rename("n1").reset_index(); u = u.merge(f_, on=["монета", "вход"], how="left"); u["r"] = u["с30 т0 7д"] + BON * u["n1"].fillna(0); HQ_ = [12 * i for i in range(1, 14) if f"h{12*i}" in u]; h_ = 3600000
def rule(X):
    o = u[["монета", "вход", "выход", "r", "y"]].copy(); o["ранг"] = 0; done = pd.Series(False, u.index)
    for q in HQ_:
        w = ~done & u[f"h{q}"].notna() & (u[f"ф{q}"] <= -X) & (u["выход"] > u["вход"] + q * h_); o.loc[w, "r"] = u.loc[w, f"h{q}"]; o.loc[w, "выход"] = u.loc[w, "вход"] + q * h_; o.loc[w, "ранг"] = q; done |= w
    return o
XS = (3, 5, 7, 8, 10, 12, 15); yr = int(sys.argv[1])
for X in XS:
    o = rule(X); k = (o["ранг"] > 0) & (u.y == yr); dl = (o.r - u.r)[k]; print(yr, f"≤−{X}%: закрыли {k.sum()}, на сделку в целом {o.r[u.y==yr].mean():+.2f} (сейчас {u.r[u.y==yr].mean():+.2f}), на закрытую {dl.mean():+.1f}, лучше в {(dl>0).sum()}, медиана {dl.median():+.1f}")
s_ = open("reserve_check.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index("for HRS in")])
HRS = 12; K["разблокировка"] = .5; W_ = pd.read_csv("results/hold/wide_trail.csv.gz"); W_ = W_[(W_["стратегия"] == "кс") & W_["пик30"].notna() & (W_.y == y)]
O_ = pd.concat([Z[~Z["стратегия"].isin(["кс", "upbit"])], pd.DataFrame({"стратегия": "кс", "монета": W_["монета"], "вход": W_["вход"], "выход": W_["вход"] + (W_["ч вкл50 откат10 14д"] * 3600000).astype("int64"), "r": W_["вкл50 откат10 14д"]})], ignore_index=True); e0 = {}
for X in (999, 10, 12):
    o = rule(X); o = o[o.y == yr]; Z = pd.concat([O_, o[["монета", "вход", "выход", "r"]].assign(стратегия="upbit")], ignore_index=True); CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)]); a = []
    for sl in (.5, 1.):
        R = [sim(Z, i, .15, sl) for i in range(1000)]; e = np.array([r[0] for r in R]); e0.setdefault(sl, e); a.append(f"−{sl}%: ср {np.median(e):7,.0f} 5% {np.percentile(e,5):6,.0f} худ {e.min():6,.0f} прос {np.median([r[1] for r in R]):.0f}% лучше {np.mean(e>e0[sl]):.0%}")
    print(yr, "сейчас " if X == 999 else f"≤−{X}%", " | ".join(a), flush=True)
