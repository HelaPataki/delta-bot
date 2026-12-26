"""Разблокировки: размер, резерв, очередь — связка 2025/2026 и последние полгода."""
"""Нужны ли разблокировки: связка с ними и без них; ноябрь–декабрь 2026 добавлены из живого журнала календаря."""
s_ = open("reserve_check.py").read().replace("bisect_right(CT, v.вход + HRS * 3600000) - bisect_right(CT, v.вход))","bisect_right(CT, v.вход + HRS * 3600000) - bisect_right(CT, v.вход) + RW * (bisect_right(CU, v.вход + HRS * 3600000) - bisect_right(CU, v.вход)))"); assert "RW *" in s_; RW = 1.; CU = []; exec(s_[:s_.index("for HRS in")]); HRS = 12
ts = lambda s: int(pd.Timestamp(s, tz="Europe/Kyiv").timestamp() * 1000)
if y == 2026:
    A = [("HUSDT","2026-11-19 02:00","2026-11-20 09:51",9.9),("MONUSDT","2026-11-20 02:00","2026-11-23 12:39",9.9),("RESOLVUSDT","2026-11-22 02:00","2026-11-28 02:00",-1.26),("GUNUSDT","2026-11-25 02:00","2026-12-01 02:00",-11.4),("EIGENUSDT","2026-11-26 02:00","2026-11-30 02:23",9.9),("LISTAUSDT","2026-12-16 02:00","2026-12-17 18:40",-15.1),("ZROUSDT","2026-12-16 02:00","2026-12-17 20:00",-15.1),("HUSDT","2026-12-19 02:00","2026-12-20 13:40",9.9)]
    Z = pd.concat([Z, pd.DataFrame([("разблокировка", a, ts(b), ts(c), r) for a, b, c, r in A], columns=Z.columns)], ignore_index=True)
v = Z[Z["стратегия"] == "разблокировка"].sort_values("вход").r.reset_index(drop=True); w = v.rolling(9).mean(); print(y, "разблокировок", len(v), "средняя", round(v.mean(), 2), "| худшие 9 подряд в среднем", round(w.min(), 2), "| доля отрезков по 9 сделок в минусе", f"{(w.dropna() < 0).mean():.0%}", "| последние 9:", round(v.tail(9).mean(), 2))
B0 = Z.copy(); print([l for l in q2.splitlines() if 'кс' in l]); K0, P0 = dict(K), dict(PR); c = ts("2026-06-26")
def run(nm, k=1., rw=1., half=None, shift=0):
    global Z, CT, CU, RW
    drop = 0; pr = mx = None; RW = rw
    Z = B0[B0["стратегия"] != "разблокировка"].reset_index(drop=True) if drop else B0; K.clear(); K.update(K0); K["разблокировка"] = k; PR.clear(); PR.update(P0); MAXS.pop("разблокировка", None)
    if pr is not None: PR["разблокировка"] = pr
    if mx: MAXS["разблокировка"] = mx
    CT = sorted(Z["вход"][Z["стратегия"] == "листинг"]); CU = sorted(Z["вход"][Z["стратегия"] == "разблокировка"]); o = []
    if shift: Z = Z.copy(); Z.loc[Z["стратегия"] == "разблокировка", "r"] -= shift
    for sl in (.5, 1.):
        R = [sim(Z, i, .15, sl) for i in range(1000)]; e = np.array([r[0] for r in R]); o.append(f"−{sl}%: ${np.median(e):7,.0f} / 5% ${np.percentile(e,5):6,.0f} / худш ${e.min():6,.0f} / проc {np.median([r[1] for r in R]):.0f}%")
    if y == 2026:
        Z = Z[Z["вход"] >= c].reset_index(drop=True); e = np.array([sim(Z, i, .15, .5)[0] for i in range(1000)]); o.append(f"полгода ${np.median(e):,.0f} / 5% ${np.percentile(e,5):,.0f}")
    print(f"{y} {nm:34s} " + " | ".join(o), flush=True)
run("сейчас: слот, резерв 1"); run("полслота, резерв 1", .5, 1.); run("полслота, резерв 0.5", .5, .5); run("0.75 слота, резерв 1", .75, 1.); run("0.35 слота, резерв 0.5", .35, .5)
run("хуже на 2%: слот, резерв 1", 1., 1., None, 2); run("хуже на 2%: полслота, резерв 0.5", .5, .5, None, 2)
