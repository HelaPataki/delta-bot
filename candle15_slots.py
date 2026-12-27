"""candle15 в связке: лонг через сутки (держит верх, толпа <0.5[, OI≥+10%]) и шорт сразу (толпа ушла ≥20% за свечу). Слот занят весь срок (выход раньше не учтён — занижает)."""
import glob, warnings; warnings.filterwarnings("ignore")
s_ = open("reserve_check.py").read(); exec(s_[:s_.index("for HRS in")]); HRS = 12; K["разблокировка"] = .5
A = pd.concat([pd.read_csv(f) for f in sorted(glob.glob("results/candle15/y*.csv.gz"))]).reset_index(drop=True); A = A[(A.kind == "с") & (A["тело"] > 0) & (pd.to_datetime(A.t, unit="ms").dt.year == y)].copy(); B0 = Z.copy()
us = B0["монета"].str.endswith("USDT").mean() > .5; A["м"] = A.s if us else A.s.str[:-4]
L = (A["24ч доля"] >= .8) & (A["24ч толпа"] < .5); LO = L & (A["24ч OI"] >= 10); SH = A["0 толпаΔ"] <= -20
e = A[L]; te = e.t + 25 * 3600000 - 45 * 60000
for st in B0["стратегия"].unique():
    b = B0[B0["стратегия"] == st]; n = sum(((b["монета"] == m) & (b["вход"] < t + 3 * 864e5) & (b["выход"] > t)).any() for m, t in zip(e["м"], te)); print("пересечение с", st, n, "из", len(e)) if n else None
def go(nm, w=None, c=None, dl=0, days=3, k=.5, mx=2, pr=5.9):
    global Z, CT
    Z = B0
    if w is not None:
        g = A[w].dropna(subset=[c]); t0 = (g.t + 900000 * (1 + dl)).astype("int64"); K["св"], MAXS["св"], PR["св"] = k, mx, pr
        Z = pd.concat([B0, pd.DataFrame({"стратегия": "св", "монета": g["м"], "вход": t0, "выход": t0 + days * 86400000, "r": g[c]})], ignore_index=True)
    CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)]); o = []
    for sl in (.5, 1.):
        R = [sim(Z, i, .15, sl) for i in range(500)]; e_ = np.array([r[0] for r in R]); o.append(f"−{sl}%: ${np.median(e_):7,.0f} / 5% ${np.percentile(e_,5):6,.0f} / худш ${e_.min():6,.0f} / проc {np.median([r[1] for r in R]):.0f}%")
    print(f"{y} {nm:40s} " + " | ".join(o) + f" | сделок {np.mean([sum(p[3]=='св' for p in r[3]) for r in R]):.0f}", flush=True)
go("бот сейчас")
for n_, w in (("лонг", L), ("лонг OI≥10", LO)):
    go(f"+ {n_} с10 т10 3д ½", w, "24ч л с10 т10 3д", 96); go(f"+ {n_} с10 т10 3д целый", w, "24ч л с10 т10 3д", 96, k=1.)
    go(f"+ {n_} с15 т20 3д ½", w, "24ч л с15 т20 3д", 96); go(f"+ {n_} с10 т10 1д ½", w, "24ч л с10 т10 1д", 96, 1)
go("+ шорт сразу с15 1д ½", SH, "0 ш с15 т0 1д", 0, 1); go("+ шорт сразу с15 3д ½", SH, "0 ш с15 т0 3д")
