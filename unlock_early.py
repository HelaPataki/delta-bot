"""Закрывать сделки «по времени» в 01:59, чтобы в 02:00 влезли разблокировки/листинги. Связка, резерв 12 ч, парно по прогонам."""
s_ = open("reserve_check.py").read(); exec(s_[:s_.index("for HRS in")]); HRS = 12; base = Z.copy(); b = {}
cal = set(base["вход"][base["стратегия"] == "разблокировка"])
print(y, "разблокировок", len(base[base["стратегия"] == "разблокировка"]), "дней с ≥2 разом", int((base[base["стратегия"] == "разблокировка"].groupby("вход").size() > 1).sum()))
for nm, S in (("как сейчас: закрытие в 02:00", ()), ("новости в 01:59", ("новости",)), ("все сделки по времени в 01:59", None)):
    Z = base.copy(); i = Z["выход"].isin(cal) & (Z["стратегия"].isin(S) if S is not None else True); Z.loc[i, "выход"] -= 60000; Z.loc[Z["стратегия"] == "разблокировка", "вход"] -= 1; CT = sorted(Z["вход"][Z["стратегия"].isin(CALS)])
    for sl in (.5, 1.):
        R = [sim(Z, i_, .15, sl) for i_ in range(2000)]; e = np.array([r[0] for r in R]); b.setdefault(sl, e); d = e / b[sl]
        print(f"{y} {nm:30s} −{sl}%: средний ${np.median(e):7,.0f} 5% ${np.percentile(e,5):6,.0f} худший ${e.min():6,.0f} | разблокировок {np.mean([sum(p[3]=='разблокировка' for p in r[3]) for r in R]):.1f} | лучше {(d>1.0001).mean():.0%} хуже {(d<.9999).mean():.0%} без разницы {(abs(d-1)<=.0001).mean():.0%}, медиана разницы {(np.median(d)-1)*100:+.1f}% | передвинуто {i.sum()}", flush=True)
