import io, contextlib
s_ = open("big_day_order_slots.py").read()
with contextlib.redirect_stdout(io.StringIO()): exec(s_[:s_.index('res("бот сейчас')])
RSV = 0; Z_ = {y: now(two(XX[y].copy(), TR, TR), y) for y in (2025, 2026)}
t = pd.concat([z.assign(y=y) for y, z in Z_.items()]); t["дн"] = (t["выход"] - t["вход"]) / 864e5; r = t.groupby(["стратегия", "y"]).agg(n=("r", "size"), ср=("r", "mean"), дней=("дн", "mean"), плюс=("r", lambda v: (v > 0).mean())).round(2); r["за день"] = (r["ср"] / r["дней"]).round(2); print(r.unstack().to_string()); print({k: v for k, v in PR.items()})
kc = t[t["стратегия"] == "кс"]; print("в ту же минуту с другими:", sum(((t["вход"] - v).abs() < 90000).sum() > 1 for v in kc["вход"]), "из", len(kc))
def add_pr(x, y, p): z = now(x, y); PR["кс"] = p; return z
for sl in (.5, 1.):
    for p, nm in ((5.6, "последний (сейчас)"), (3.4, "перед обычным L3"), (2.75, "перед новостями"), (.5, "вторым, после L3 ⚡")): res(nm, lambda x, y: add_pr(x, y, p), sl, 1000)
