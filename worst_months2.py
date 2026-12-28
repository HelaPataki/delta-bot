"""2026 по месяцам для НЫНЕШНЕГО бота (28.12.2026: разблокировка полслота, резерв 12 ч, сквиз +50%): худший и средний прогоны, $100."""
import sys, io, contextlib; sys.argv = ["x", "2026"]
s_ = open("reserve_check.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index("for HRS in")])
HRS = 12; K["разблокировка"] = .5; W_ = pd.read_csv("results/hold/wide_trail.csv.gz"); W_ = W_[(W_["стратегия"] == "кс") & W_["пик30"].notna() & (W_.y == 2026)]
Z = pd.concat([Z[Z["стратегия"] != "кс"], pd.DataFrame({"стратегия": "кс", "монета": W_["монета"], "вход": W_["вход"], "выход": W_["вход"] + (W_["ч вкл50 откат10 14д"] * 3600000).astype("int64"), "r": W_["вкл50 откат10 14д"]})], ignore_index=True)
CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)]); print("входы до", pd.to_datetime(Z["вход"].max(), unit="ms")); N = 2000
def bym(p):
    d = pd.DataFrame([q[:2] for q in p], columns=["t", "eq"]); t = pd.to_datetime(d.t, unit="ms"); d["m"] = t.dt.month.where(t.dt.year == 2026, 12); return d.groupby("m").eq.last().reindex(range(1, 13)).ffill().fillna(100.).values
for sl in (.5, 1.):
    R = [sim(Z, i, .15, sl) for i in range(N)]; E = np.array([bym(r[3]) for r in R]); e = E[:, -1]; o = np.argsort(e); G = (E / np.column_stack([np.full(N, 100.), E[:, :-1]]) - 1) * 100; w, m = o[0], o[N // 2]
    print(f"\n−{sl}%: средний {np.median(e):,.0f} 5% {np.percentile(e,5):,.0f} худший {e.min():,.0f} просадка худшего {R[w][1]:.0f}% минусовых лет {(e<100).mean():.1%}")
    for k in range(12): print(f"{k+1:2d} | худший {E[w,k]:6,.0f} {G[w,k]:+5.0f}% | средний {E[m,k]:6,.0f} {G[m,k]:+5.0f}% | медиана месяца {np.median(G[:,k]):+5.0f}% минусовых {(G[:,k]<0).mean():.0%}")
    print("среднее геом. в месяц: худший", round(((E[w,-1]/100)**(1/12)-1)*100,1), "средний", round(((E[m,-1]/100)**(1/12)-1)*100,1))
