"""Upbit-шорт: закрыть, если фандинг съел слишком много (31.12.2026, после DIA и ICNT). Сетка задана до запуска: час H × порог накопленного фандинга X; и темп за последние 12 ч."""
import pandas as pd, numpy as np
d = pd.read_csv("results/hold/paths.csv.gz"); u = d[(d.v == "нов") & (d["стратегия"] == "upbit")].copy().reset_index(drop=True); HC = [int(c[1:]) for c in u if c[0] == "h" and c[1:].isdigit()]; print("часы", HC, "сделок", len(u))
f = pd.read_csv("results/upbit_listing/upbit_funding_payments.csv.gz"); h = 3600000; G = {k: z for k, z in f.groupby("монета")}
def fu(r, a, b):
    z = G.get(r["монета"]); 
    if z is None: return np.nan
    z = z[abs(z["вход"] - r["вход"]) < 2 * h]; return z[(z["выплата"] > r["вход"] + a * h) & (z["выплата"] <= r["вход"] + b * h)]["ставка %"].sum() if len(z) else np.nan
for H in HC: u[f"ф{H}"] = u.apply(lambda r: fu(r, 0, H), axis=1); u[f"т{H}"] = u.apply(lambda r: fu(r, max(0, H - 12), H) / min(12, H), axis=1)
print("без данных о фандинге", u[f"ф{HC[0]}"].isna().sum()); S = lambda v: f"{v.mean():+5.1f}"
print("как сейчас", {y: (S(z.r), len(z)) for y, z in u.groupby("y")})
O = []
for H in [x for x in HC if x <= 96]:
    for k, X in [("ф", x) for x in (2, 3, 5, 8, 10)] + [("т", x) for x in (.05, .1, .2)]:
        w = u[f"h{H}"].notna() & (u[f"{k}{H}"] <= -X); n = u.r.where(~w, u[f"h{H}"]); O.append((H, ("накоплено ≤−" if k == "ф" else "темп/ч ≤−") + str(X), *(x for y in (2025, 2026) for x in ((w & (u.y == y)).sum(), n[u.y == y].mean() - u.r[u.y == y].mean(), (n - u.r)[w & (u.y == y)].mean())), (n - u.r)[w].median()))
O = pd.DataFrame(O, columns=["час", "правило", "закрыли25", "разн25", "на закр25", "закрыли26", "разн26", "на закр26", "медиана"]).round(2); pd.set_option("display.width", 200); print(O.to_string(index=False)); print("лучше в оба года:"); print(O[(O["разн25"] > 0) & (O["разн26"] > 0)].to_string(index=False)); u.to_pickle("/tmp/ub.pkl")
