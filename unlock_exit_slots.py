"""Выходы разблокировок во всём боте (нынешний: сквиз +50%, разблокировка полслота, резерв 12 ч), парные прогоны, $100."""
import sys, io, contextlib
s_ = open("reserve_check.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index("for HRS in")])
HRS = 12; K["разблокировка"] = .5; W_ = pd.read_csv("results/hold/wide_trail.csv.gz"); W_ = W_[(W_["стратегия"] == "кс") & W_["пик30"].notna() & (W_.y == y)]
Z = pd.concat([Z[Z["стратегия"] != "кс"], pd.DataFrame({"стратегия": "кс", "монета": W_["монета"], "вход": W_["вход"], "выход": W_["вход"] + (W_["ч вкл50 откат10 14д"] * 3600000).astype("int64"), "r": W_["вкл50 откат10 14д"]})], ignore_index=True)
X = pd.read_csv("results/unlock_exit/all.csv.gz"); X = X[X["п"] == str(y)]; O = Z[Z["стратегия"] != "разблокировка"]; e0 = {}; N = 800
for v in ("т10 6д", "т5 6д", "т7 6д", "т8 6д", "т9 6д", "т12 6д", "т15 6д", "т10 3д", "т10 4д", "т10 5д", "бу5 т10 6д", "бу7 т10 6д", "т10, с 4-го дня т7", "т10, с 5-го дня т5", "подв5/3 т10 6д", "подв7/3 т10 6д"):
    Z = pd.concat([O, pd.DataFrame({"стратегия": "разблокировка", "монета": X["монета"], "вход": X["вход"], "выход": X["вход"] + (X["ч " + v] * 3600000).astype("int64"), "r": X[v]})], ignore_index=True); CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)]); a = []
    for sl in (.5, 1.):
        R = [sim(Z, i, .15, sl) for i in range(N)]; e = np.array([r[0] for r in R]); e0.setdefault(sl, e); a.append(f"−{sl}%: ср {np.median(e):7,.0f} 5% {np.percentile(e,5):6,.0f} худ {e.min():6,.0f} просадка {np.median([r[1] for r in R]):.0f}% лучше {np.mean(e>e0[sl]):.0%}")
    print(y, f"{v:20s}", " | ".join(a), flush=True)
