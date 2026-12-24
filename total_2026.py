import io, contextlib
s_ = open("big_day_order_slots.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index('res("бот сейчас')])
RSV = 0; O7, O3 = "с10 т20 7д", "с10 т30 7д"; b0 = XX[2026].copy(); old = lambda: two(b0.copy(), O7, O3); C5 = ["стратегия", "монета", "вход", "выход", "r"]
def go(nm, Z, sl=.5, drop=.15, n=1000, show=False):
    Z = Z[C5].reset_index(drop=True); R = [sim(Z, i, drop, sl) for i in range(n)]; e = np.array([r[0] for r in R]); d = np.array([r[1] for r in R]); mn = np.array([r[2] for r in R]); o = np.argsort(e)
    print(f"{nm:46s} сред {np.median(e):7,.0f} | 5% {np.percentile(e,5):6,.0f} | 1% {np.percentile(e,1):6,.0f} | худш {e.min():6,.0f} | просадка {np.median(d):.0f}/{d.max():.0f}% | мин.депозит {np.percentile(mn,5):.0f}/{mn.min():.0f} | сделок {np.median([len(r[3]) for r in R]):.0f}", flush=True)
    if show:
        for w, i in (("ХУДШИЙ", o[0]), ("СРЕДНИЙ", o[n // 2])):
            p = pd.DataFrame(R[i][3], columns=["t", "eq", "g", "s"]); p["m"] = pd.to_datetime(p.t, unit="ms").dt.month.where(pd.to_datetime(p.t, unit="ms").dt.year == 2026, 12); q = p.groupby("m").eq.last().reindex(range(1, 13)).ffill(); print("  ", w, {k: round(v) for k, v in q.items()}, p.groupby("s").g.sum().round().to_dict(), f"просадка {d[i]:.0f}% мин {mn[i]:.0f}")
    return R
print("ШАГИ"); go("23.12: без корейского пампа", old()[lambda z: z["стратегия"] != "кп"]); go("+ корейский памп", old()); go("+ подвижный стоп L3", two(b0.copy(), TR, TR)); F = now(two(b0.copy(), TR, TR), 2026); go("+ сквиз = бот сейчас", F, show=True)
print("ХУЖЕ, ЧЕМ В ИСТОРИИ"); go("бот сейчас, −1% на сделку", F, 1.); go("−1%, пропущено 30%", F, 1., .3); go("−1,5% на сделку", F, 1.5); go("−2% на сделку", F, 2.); go("−2,5% на сделку", F, 2.5); go("−3% на сделку", F, 3.)
H = F.copy(); mu = H.groupby("стратегия").r.transform("mean"); H["r"] = H.r - mu / 2; go("у каждой стратегии прибыль вдвое меньше, −0,5%", H, .5, show=True); go("вдвое меньше и −1%", H, 1.)
G = F.copy(); G.loc[G.r.nlargest(20).index, "r"] = 20; go("20 лучших сделок срезаны до +20%", G)
print("средняя сделка (−0,5%)", round(F.r.mean() - .5, 2), "сделок", len(F), "без сложного %:"); Q = F.copy()
def flat(Z, seed):
    g = np.random.default_rng(seed); r = sim(Z, seed, .15, .5); eq = 100.; tot = 0; prev = 100.
    for t, e, q, s in r[3]: tot += q / (e - q) * 100
    return tot
print("  сумма приростов, % от депозита:", round(np.median([flat(F[C5].reset_index(drop=True), i) for i in range(200)])))
