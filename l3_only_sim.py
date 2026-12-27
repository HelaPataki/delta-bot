"""Только L3 против всего бота: 2025 и 2026, сложный процент, $100, −0,5% и −1%, 15% пропусков, потолок $1000."""
s_ = open("reserve_check.py").read(); exec(s_[:s_.index("for HRS in")]); HRS = 12; K["разблокировка"] = .5; B0 = Z.copy(); KL = K.get("L3")
print("K", K, "MAXS", MAXS, "PR", PR); print(B0.groupby("стратегия").r.agg(["count", "mean", "sum"]).round(2).to_string())
def go(nm, st=None, drop=(), l3=None):
    global Z, CT
    K["L3"] = KL if l3 is None else l3; Z = B0 if st is None else B0[B0["стратегия"].isin(st)]; Z = Z[~Z["стратегия"].isin(drop)].reset_index(drop=True); CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)]); o = []
    for sl in (.5, 1.):
        R = [sim(Z, i, .15, sl) for i in range(1000)]; e = np.array([r[0] for r in R]); o.append(f"−{sl}%: ср ${np.median(e):7,.0f} 5% ${np.percentile(e,5):6,.0f} худш ${e.min():6,.0f} проc {np.median([r[1] for r in R]):.0f}%")
    print(f"{y} {nm:32s} " + " | ".join(o) + f" | сделок {np.mean([len(r[3]) for r in R]):.0f}", flush=True)
go("весь бот"); go("только L3 (½ + ⚡ целый)", ["L3", "L3f"]); go("только L3, всё на целый слот", ["L3", "L3f"], l3=1.); go("весь бот, L3 на целый", l3=1.); go("весь бот без L3", drop=("L3", "L3f"))
for s in sorted(set(B0["стратегия"]) - {"L3", "L3f"}): go(f"без «{s}»", drop=(s,))
