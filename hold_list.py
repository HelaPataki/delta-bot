import io, contextlib
s_ = open("big_day_order_slots.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index('res("бот сейчас')])
L_ = []
for y in (2025, 2026):
    for v, f in (("нов", (TR, TR)), ("стар", ("с10 т20 7д", "с10 т30 7д"))):
        z = now(two(XX[y].copy(), *f), y)[["стратегия", "монета", "вход", "выход", "r"]].assign(y=y, v=v); L_.append(z if v == "нов" else z[z["стратегия"].isin(["L3", "L3f"])])
z = pd.concat(L_); z["дн"] = (z["выход"] - z["вход"]) / 864e5; print(z.groupby(["стратегия", "v"])["дн"].describe()[["count", "mean", "50%", "max"]].round(2)); print(z.groupby("стратегия")["монета"].first(), z["вход"].mod(3600000).value_counts().head(5)); z.drop(columns="дн").to_csv("results/hold/trades.csv", index=False)
