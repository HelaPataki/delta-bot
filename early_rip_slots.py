import sys, pickle, io, contextlib, numpy as np, pandas as pd
PP_ = pickle.load(open(f"/tmp/pp{sys.argv[1]}.pkl", "rb"))
s_ = open("reserve_check.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index("for HRS in")])
HRS = 12; K["разблокировка"] = .5; B0 = Z.copy()
def go(nm, P=None, e=None, k=.5, mx=2, pr=5.9):
    global Z, CT
    Z = B0
    if P is not None: K["тн"], MAXS["тн"], PR["тн"] = k, mx, pr; Z = pd.concat([B0, pd.DataFrame({"стратегия": "тн", "монета": P.s, "вход": P.t + 86400000, "выход": P[f"j{e}"] + 86400000, "r": P[f"r{e}"]})], ignore_index=True)
    CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)]); R = [sim(Z, i, .15, .5) for i in range(500)]; q = np.array([r[0] for r in R]); print(f"{y} {nm:44s} ср ${np.median(q):7,.0f} 5% ${np.percentile(q,5):6,.0f} худш ${q.min():6,.0f} проc {np.median([r[1] for r in R]):.0f}% | сделок {np.mean([sum(p[3]=='тн' for p in r[3]) for r in R]):.0f}", flush=True)

y = int(sys.argv[1]); go("бот сейчас")
for (n, e), P in PP_.items():
    print(y, n, e, "на сделку", round(P[f"r{e}"].mean(), 1), len(P)); go(f"{n} {e[:3]} ½ макс2", P, e); go(f"{n} {e[:3]} четверть", P, e, .25, 2); go(f"{n} {e[:3]} ½ макс1", P, e, .5, 1); go(f"{n} {e[:3]} целый макс1", P, e, 1., 1); go(f"{n} {e[:3]} ½ макс2 перед сквизом", P, e, .5, 2, 5.55)
