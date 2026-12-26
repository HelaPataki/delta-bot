"""Нужны ли разблокировки: связка с ними и без них; ноябрь–декабрь 2026 добавлены из живого журнала календаря."""
s_ = open("reserve_check.py").read(); exec(s_[:s_.index("for HRS in")]); HRS = 12
ts = lambda s: int(pd.Timestamp(s, tz="Europe/Kyiv").timestamp() * 1000)
if y == 2026:
    A = [("HUSDT","2026-11-19 02:00","2026-11-20 09:51",9.9),("MONUSDT","2026-11-20 02:00","2026-11-23 12:39",9.9),("RESOLVUSDT","2026-11-22 02:00","2026-11-28 02:00",-1.26),("GUNUSDT","2026-11-25 02:00","2026-12-01 02:00",-11.4),("EIGENUSDT","2026-11-26 02:00","2026-11-30 02:23",9.9),("LISTAUSDT","2026-12-16 02:00","2026-12-17 18:40",-15.1),("ZROUSDT","2026-12-16 02:00","2026-12-17 20:00",-15.1),("HUSDT","2026-12-19 02:00","2026-12-20 13:40",9.9)]
    Z = pd.concat([Z, pd.DataFrame([("разблокировка", a, ts(b), ts(c), r) for a, b, c, r in A], columns=Z.columns)], ignore_index=True)
v = Z[Z["стратегия"] == "разблокировка"].sort_values("вход").r.reset_index(drop=True); w = v.rolling(9).mean(); print(y, "разблокировок", len(v), "средняя", round(v.mean(), 2), "| худшие 9 подряд в среднем", round(w.min(), 2), "| доля отрезков по 9 сделок в минусе", f"{(w.dropna() < 0).mean():.0%}", "| последние 9:", round(v.tail(9).mean(), 2))
B0 = Z.copy(); b = {}
for nm, q_ in (("с разблокировками", 1), ("без разблокировок", 0)):
    Z = B0 if q_ else B0[B0["стратегия"] != "разблокировка"].reset_index(drop=True); CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)])
    for sl in (.5, 1.):
        R = [sim(Z, i, .15, sl) for i in range(1500)]; e = np.array([r[0] for r in R]); print(f"{y} {nm:18s} −{sl}%: средний ${np.median(e):7,.0f} 5% ${np.percentile(e,5):6,.0f} худший ${e.min():6,.0f} просадка {np.median([r[1] for r in R]):.0f}%", flush=True)
    if y == 2026:
        c = ts("2026-06-26"); Z = Z[Z["вход"] >= c].reset_index(drop=True); R = [sim(Z, i, .15, .5) for i in range(1500)]; e = np.array([r[0] for r in R]); print(f"   с 26.06.2026 ($100): средний ${np.median(e):,.0f} 5% ${np.percentile(e,5):,.0f} худший ${e.min():,.0f} просадка {np.median([r[1] for r in R]):.0f}%")
