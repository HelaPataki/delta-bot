"""Шорт после корейского открытия — в связке (полслота, макс 2, последним; занимает слот весь срок, стоп раньше не учтён)."""
s_ = open("reserve_check.py").read(); exec(s_[:s_.index("for HRS in")]); HRS = 12; K["разблокировка"] = .5
E = pd.read_csv("results/upbit_open/events.csv.gz"); E = E[pd.to_datetime(E.t, unit="ms").dt.year == y]; B0 = Z.copy()
def go(nm, sig=None, c=None, days=3, k=.5, mx=2):
    global Z, CT
    Z = B0
    if sig:
        e = E[E["сигнал"] == sig].dropna(subset=[c]); K["ко"], MAXS["ко"], PR["ко"] = k, mx, 5.8
        Z = pd.concat([B0, pd.DataFrame({"стратегия": "ко", "монета": e["монета"], "вход": e.t.astype("int64"), "выход": (e.t + days * 86400000).astype("int64"), "r": e[c]})], ignore_index=True)
    CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)]); o = []
    for sl in (.5, 1.):
        R = [sim(Z, i, .15, sl) for i in range(500)]; e_ = np.array([r[0] for r in R]); o.append(f"−{sl}%: ${np.median(e_):7,.0f} / 5% ${np.percentile(e_,5):6,.0f} / проc {np.median([r[1] for r in R]):.0f}%")
    print(f"{y} {nm:38s} " + " | ".join(o) + f" | сделок {np.mean([sum(p[3]=='ко' for p in r[3]) for r in R]):.0f}", flush=True)
go("бот сейчас")
for s in ("×20 p3 v1", "×100 p3 v1", "×100 p6 v1"): go(f"+ {s} 3д", "открытие " + s, "Ш +0ч 3д")
go("+ ×100 p3 v1 7д", "открытие ×100 p3 v1", "Ш +0ч 7д", 7); go("+ ×100 p3 v1 3д, четверть", "открытие ×100 p3 v1", "Ш +0ч 3д", 3, .25, 4)
