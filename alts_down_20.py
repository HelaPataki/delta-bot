import io, contextlib
with contextlib.redirect_stdout(io.StringIO()): exec(open("alts_down_rule.py").read())
for th in (14, 18, 20, 22, 25): 
    for h in (10, 14, 21): show(f"≥{th}%, {h}д", trades(R3 >= th, h))
T = trades(R3 >= 20, 14); print(T.assign(d=T.d.dt.date, r=T.r.round(1))[["d", "r"]].to_string(index=False)); show("ХЕДЖ ≥20%, 14д", trades(R3 >= 20, 14, hedge=True))
v = [trades(R3 >= 20, 14, pick=4, seed=k) for k in range(100)]; z = [t.r.mean() for t in v]; print("4 случайные монеты, стоп 25%: среднее", np.mean(z).round(1), "5–95%", np.percentile(z, [5, 95]).round(1), "сделка хуже −15%:", np.mean([(t.r < -15).mean() for t in v]).round(2))
print("дней с ≥20% по годам", (R3 >= 20)[ok].groupby(y[ok]).sum().to_dict())
