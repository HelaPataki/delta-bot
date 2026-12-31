"""Сквиз: шире стоп (20/25/30/40) и повторный вход — весь нынешний бот, парные прогоны, $100."""
import sys, io, contextlib
s_ = open("reserve_check.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index("for HRS in")])
HRS = 12; K["разблокировка"] = .5; O = Z[Z["стратегия"] != "кс"]; X = pd.read_csv("results/hold/sq_re.csv.gz"); X = X[X.y == y].drop_duplicates(["монета", "вход"]); W_ = pd.read_csv("results/hold/wide_trail.csv.gz"); W_ = W_[(W_["стратегия"] == "кс") & W_["пик30"].notna() & (W_.y == y)]; X = X.merge(W_[["монета", "вход"]].drop_duplicates(), on=["монета", "вход"]); print(y, "сделок", len(X), "из", len(W_)); e0 = {}; N = 1000
mk_ = lambda a, b, c, i: pd.DataFrame({"стратегия": "кс", "монета": X["монета"][i], "вход": a[i].astype("int64"), "выход": (b[i] + 300000).astype("int64"), "r": c[i]})
al = X.r.notna(); q = X["1.00 п1 ч"] <= 168
V = {"стоп 15 (сейчас)": (.5, [mk_(X["вход"], X.x, X.r, al)])}
for st in (20, 25, 30, 40): V[f"стоп {st}, полслота"] = (.5, [mk_(X["вход"], X[f"ст{st} x"], X[f"ст{st} r"], al)])
for st in (25, 30): V[f"стоп {st}, размер {.5*15/st:.2f} (тот же риск)"] = (.5 * 15 / st, [mk_(X["вход"], X[f"ст{st} x"], X[f"ст{st} r"], al)])
V["стоп 15 + повтор 1.00 до 7д"] = (.5, [mk_(X["вход"], X.x, X.r, al), mk_(X["1.00 п1 t"], X["1.00 п1 x"], X["1.00 п1 r"], q)])
for nm, (k_, L_) in V.items():
    K["кс"] = k_; Z = pd.concat([O, *L_], ignore_index=True); CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)]); a = []
    for sl in (.5, 1.):
        R = [sim(Z, i, .15, sl) for i in range(N)]; e = np.array([r[0] for r in R]); e0.setdefault(sl, e); a.append(f"−{sl}%: ср {np.median(e):7,.0f} 5% {np.percentile(e,5):6,.0f} худ {e.min():6,.0f} просадка {np.median([r[1] for r in R]):.0f}% лучше {np.mean(e>e0[sl]):.0%}")
    print(y, f"{nm:36}", " | ".join(a), flush=True)
