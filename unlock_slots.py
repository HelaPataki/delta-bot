"""Разблокировка в 02:00 (места закрытых в 02:00 ещё не видны), после закрытий (+1 мин) и в 02:07 — в связке, резерв 12 ч."""
import sys
s_ = open("reserve_check.py").read(); exec(s_[:s_.index("for HRS in")].replace('int(sys.argv[1])', 'int(sys.argv[1])')); HRS = 12
U = pd.read_csv("results/hold/unlock_delay.csv").set_index(["монета", "вход"]); base = Z.copy(); b = {}
def mkz(d, sh):
    z = base.copy(); i = z["стратегия"] == "разблокировка"; adj = [U.loc[(m, w), f"d{d}"] - U.loc[(m, w), "d0"] for m, w in zip(z["монета"][i], z["вход"][i])]; z.loc[i, "r"] = z.loc[i, "r"] + np.array(adj); z.loc[i, "вход"] = z.loc[i, "вход"] + sh; return z
for nm, d, sh in (("02:00, не ждём закрытий", 0, -1), ("сразу после закрытий (~02:01)", 1, 60000), ("02:07", 7, 420000)):
    Z = mkz(d, sh); CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)])
    for sl in (.5, 1.):
        R = [sim(Z, i, .15, sl) for i in range(1500)]; e = np.array([r[0] for r in R]); b.setdefault(sl, e); print(f"{y} {nm:32s} −{sl}%: средний ${np.median(e):7,.0f} 5% ${np.percentile(e,5):6,.0f} худший ${e.min():6,.0f} | разблокировок {np.mean([sum(p[3]=='разблокировка' for p in r[3]) for r in R]):.1f} | лучше {(e>b[sl]).mean():.0%}", flush=True)
