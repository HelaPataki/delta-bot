"""Новостной шорт: весь нынешний бот с ним и без него, $100 (31.12.2026)."""
import sys, io, contextlib
s_ = open("reserve_check.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index("for HRS in")])
HRS = 12; K["разблокировка"] = .5; W_ = pd.read_csv("results/hold/wide_trail.csv.gz"); W_ = W_[(W_["стратегия"] == "кс") & W_["пик30"].notna() & (W_.y == y)]
B0 = pd.concat([Z[Z["стратегия"] != "кс"], pd.DataFrame({"стратегия": "кс", "монета": W_["монета"], "вход": W_["вход"], "выход": W_["вход"] + (W_["ч вкл50 откат10 14д"] * 3600000).astype("int64"), "r": W_["вкл50 откат10 14д"]})], ignore_index=True); e0 = {}
for q_, nm in ((1, "с новостями"), (0, "без новостей")):
    Z = B0 if q_ else B0[B0["стратегия"] != "новости"].reset_index(drop=True); CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)])
    for sl in (.5, 1.):
        R = [sim(Z, i, .15, sl) for i in range(1500)]; e = np.array([r[0] for r in R]); e0.setdefault(sl, e); print(y, nm, f"−{sl}%: ср {np.median(e):,.0f} 5% {np.percentile(e,5):,.0f} худ {e.min():,.0f} прос {np.median([r[1] for r in R]):.0f}% лучше {np.mean(e>e0[sl]):.0%}")
