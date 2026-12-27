"""Кандидат «плавный рост + толпа в шортах»: соседи, L/S по группам, поимка +200%, слоты."""
import sys, io, contextlib
src = open("smooth_pump.py").read(); src = src[:src.index("T = []\nfor k, g") if "T = []\nfor k, g" in src else src.index("; T = []")]
src = src.replace("(5, 7, 10, 14):", "(7, 10, 14, 20, 30):").replace("if m >= .25 and", "if m >= .1 and").replace("EX = [(a, c, n) for a, c in ((20, 10), (20, 20), (50, 10), (50, 20)) for n in (14, 30)]", "EX = [(20, 10, 14), (20, 20, 30), (50, 10, 30), (50, 20, 30), (50, 20, 14)]").replace("range(30, N - 2)", "range(31, N - 2)")
src = src.replace('A, O_ = build("results/slide26/all.csv.gz"), build("results/alts_down/daily.csv.gz"); O_ = O_[O_.y.between(2021, 2024)];', 'A = build("results/slide26/all.csv.gz");')
exec(src); E1, E2 = (50, 20, 30), (20, 10, 14); Y = {2025: A[A.y == 2025], 2026: A[A.y == 2026]}
if len(sys.argv) == 1:
    print("соседи (без ×10, L/S<1), выход 50/20/30 | 20/10/14")
    for k in (7, 10, 14, 20, 30):
        for g in (.1, .15, .2, .25, .3, .35, .4): print(f"{k}д ≥{g:.0%}", " | ".join(f"{y}: {f(A, pick(X, (X[f'г{k}'] >= g) & (X.big < 10) & (X.ls < 1), e))}" for e in (E1, E2) for y, X in Y.items()))
    print("L/S по группам, 14д ≥25%"); 
    for a, b in ((0, .5), (.5, .7), (.7, .85), (.85, 1), (1, 1.2), (1.2, 1.6), (1.6, 2.5), (2.5, 99)): print(a, b, " | ".join(f"{y}: {f(A, pick(X, (X['г14'] >= .25) & (X.big < 10) & X.ls.between(a, b), E1))}" for y, X in Y.items()))
    print("всплеск", *(f"{a}–{b}: " + " / ".join(f(A, pick(X, (X['г14'] >= .25) & X.big.between(a, b) & (X.ls < 1), E1)) for X in Y.values()) for a, b in ((0, 3), (3, 5), (5, 10), (10, 20), (20, 9999))), sep="\n")
    v = pd.concat([pick(X, (X["г14"] >= .25) & (X.big < 10) & (X.ls < 1), E1) for X in Y.values()]); z = A.loc[v.index, ["s", "t", "г14", "ls"]].assign(r=v); print(z.sort_values("r", ascending=False).head(14).assign(t=lambda x: pd.to_datetime(x.t, unit="ms").dt.date).round(2).to_string(index=False)); print("BTW", A[A.s == "BTWUSDT"][["t", "г14", "big", "ls"]].tail(20).assign(t=lambda x: pd.to_datetime(x.t, unit="ms").dt.date).round(2).to_string()); sys.exit()
y = int(sys.argv[1]); X0, f0, pick0 = A, f, pick; s_ = open("reserve_check.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index("for HRS in")])
HRS = 12; K["разблокировка"] = .5; B0 = Z.copy(); D_ = 86400000; U = X0[X0.y == y]
def go(nm, w=None, e=None, k=.5, mx=2, pr=5.9):
    global Z, CT
    Z = B0; tt = None
    if w is not None:
        g = U[w].sort_values(["s", "t"]); last, R = {}, []
        for a in g.index:
            s, t = U.at[a, "s"], U.at[a, "t"]; v, j = U.at[a, str(e)]
            if t < last.get(s, 0): continue
            days = j; R.append((s, int(t) + D_, v, a)); last[s] = t + 3 * D_
        q = pd.DataFrame(R, columns=["монета", "вход", "r", "a"]); q["стратегия"] = "пл"; ix = {s: pd.Series(g_.t.to_numpy()) for s, g_ in DD.groupby("s")}; q["выход"] = [int(ix[s].iat[U.at[a, str(e)][1]]) + D_ for s, a in zip(q["монета"], q.a)]
        K["пл"], MAXS["пл"], PR["пл"] = k, mx, pr; Z = pd.concat([B0, q[["стратегия", "монета", "вход", "выход", "r"]]], ignore_index=True)
    CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)]); R = [sim(Z, i, .15, .5) for i in range(500)]; e_ = np.array([r[0] for r in R]); print(f"{y} {nm:46s} ср ${np.median(e_):7,.0f} 5% ${np.percentile(e_,5):6,.0f} худш ${e_.min():6,.0f} проc {np.median([r[1] for r in R]):.0f}% | сделок {np.mean([sum(p[3]=='пл' for p in r[3]) for r in R]):.0f}", flush=True)
DD = pd.read_csv("results/slide26/all.csv.gz", usecols=["s", "t"]); DD = DD[~DD.s.isin(NC)].sort_values(["s", "t"]); w = (U["г14"] >= .25) & (U.big < 10) & (U.ls < 1)
go("бот сейчас")
for e in ((50, 20, 30), (50, 20, 14), (50, 10, 30), (20, 10, 14)): go(f"+ 14д≥25% L/S<1 вых{e} ½ макс2", w, e)
go("+ то же 50/20/30 четверть макс 2", w, (50, 20, 30), .25, 2); go("+ то же 50/20/30 ½ макс 1", w, (50, 20, 30), .5, 1); go("+ 14д≥25% L/S<0.7 вых 50/20/30", (U["г14"] >= .25) & (U.big < 10) & (U.ls < .7), (50, 20, 30)); go("+ 14д≥40% L/S<1 50/20/30", (U["г14"] >= .4) & (U.big < 10) & (U.ls < 1), (50, 20, 30))
