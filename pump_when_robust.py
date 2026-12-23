"""Согласие двух моделей (топ-3 и топ-3): без повторов монеты, без капы, концентрация, месяцы, опоздание не меряем, слоты."""
s_ = open("pump_when_slots.py").read(); exec(s_[:s_.index('for s in ("Р12"')])
nc = pd.read_csv("/tmp/pump_ml_nocap.csv", usecols=["s", "t", "ранг"]); nc["day"] = nc.t + D_; N3 = nc[nc["ранг"] <= 3][["s", "day"]]
def nodup(m, x):
    keep = []; till = {}
    for i, v in m.sort_values("t").iterrows():
        if v["t"] >= till.get(v["s"], 0): keep.append(i); till[v["s"]] = v[x + " до"]
    return m.loc[keep]
X7, X3 = "с8 п15/15 7д", "с8 п10/10 3д"; J = {}
for s in ("Р5О3", "Р8", "Р8О3", "Р12", "Р12О3"):
    q = b[(b["сигнал"] == s) & (b.rk <= 3)]; m = q.merge(r[(r["сигнал"] == s) & (r.rk <= 3)][["s", "day"]], on=["s", "day"]); n = q.merge(N3, on=["s", "day"])
    for nm, z in (("с капой", m), ("БЕЗ капы", n)):
        for x in (X7, X3): line(f"{s} {nm}, без повторов", nodup(z, x), x)
    J[s] = n
z = nodup(J["Р8О3"], X7); t = z.s.value_counts(); print("монет", z.s.nunique(), "топ", t.head(6).to_dict()); print("без 3 самых частых монет", round(z[~z.s.isin(t.index[:3])][X7].mean(), 2), "| среднее по монетам", round(z.groupby("s")[X7].mean().mean(), 2)); p = z.groupby("s")[X7].sum().sort_values(); print("лучшие монеты", p.tail(5).round().to_dict(), "без 5 лучших монет", round(z[~z.s.isin(p.index[-5:])][X7].mean(), 2))
print("по месяцам", z.groupby(pd.to_datetime(z.t, unit="ms").dt.strftime("%y-%m"))[X7].agg(["mean", "size"]).round(1).T.to_string())
XX = {y: pd.read_csv(f"results/combo_final{y}_trades.csv") for y in (2025, 2026)}
for s, x, w, mx in [(None, None, 1, 1)] + [(s, x, w, mx) for s in ("Р8О3", "Р12") for x in (X3, X7) for w, mx in ((.25, 2), (.5, 2), (1, 1))]:
    for pr in ((9,) if s is None else (9, 3.2)):
        o = []; K["pw"] = w; MAXS["pw"] = mx; PR["pw"] = pr
        for y in XX:
            Z = XX[y]
            if s: q = J[s]; q = q[q["год"] == y]; Z = pd.concat([Z, pd.DataFrame({"стратегия": "pw", "монета": q.s, "вход": q.t, "выход": q[x + " до"], "r": q[x]})]).reset_index(drop=True)
            e = np.array([sim(Z, i, .15)[:2] for i in range(200)]); o.append(f"{y}: {np.median(e[:,0]):6,.0f} 5% {np.percentile(e[:,0],5):6,.0f} пр {np.median(e[:,1]):.0f}%")
        print(s, x, "вес", w, "до", mx, "приор", pr, " | ".join(o), flush=True)
