"""Размер Upbit-шорта: 1 / 0,75 / 0,5 / 0,25 слота / без него. Нынешний бот (сквиз +50%, разблокировка ½, резерв 12 ч), парные прогоны, $100. 31.12.2026"""
import sys, io, contextlib
s_ = open("reserve_check.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index("for HRS in")])
HRS = 12; K["разблокировка"] = .5; W_ = pd.read_csv("results/hold/wide_trail.csv.gz"); W_ = W_[(W_["стратегия"] == "кс") & W_["пик30"].notna() & (W_.y == y)]
Z = pd.concat([Z[Z["стратегия"] != "кс"], pd.DataFrame({"стратегия": "кс", "монета": W_["монета"], "вход": W_["вход"], "выход": W_["вход"] + (W_["ч вкл50 откат10 14д"] * 3600000).astype("int64"), "r": W_["вкл50 откат10 14д"]})], ignore_index=True)
B0 = Z.copy(); u = Z[Z["стратегия"] == "upbit"]; print(y, "K", {k: v for k, v in K.items()}, "upbit сделок", len(u), "средняя", round(u.r.mean(), 2), "стопов", (u.r < -29).sum()); e0 = {}; N = 1500
for k in (1., .75, .5, .25, 0):
    Z = B0 if k else B0[B0["стратегия"] != "upbit"].reset_index(drop=True); K["upbit"] = k or 1.; CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)]); a = []
    for sl in (.5, 1.):
        R = [sim(Z, i, .15, sl) for i in range(N)]; e = np.array([r[0] for r in R]); e0.setdefault(sl, e); a.append(f"−{sl}%: ср {np.median(e):7,.0f} 5% {np.percentile(e,5):6,.0f} худ {e.min():6,.0f} просадка {np.median([r[1] for r in R]):.0f}% лучше {np.mean(e>e0[sl]):.0%}")
    print(y, f"слот {k:4}", " | ".join(a), flush=True)
