"""Свой сбор стакана (wide, все монеты, раз в 15 мин, 9.12–31.12.2026): что в стакане ДО роста. ЗАДАНО ДО ЗАПУСКА.
Час × монета. Признаки: уровень к своей медиане за прошлые 3 дня (≥24 ч истории) и перекосы. Исход: максимум за 24 ч ≥ +30% от цены сейчас; и просто изменение цены за 24 ч минус медиана всех монет (деньги).
Отбор: 1-я половина (до 20.12) — смотрим, 2-я (с 21.12) — проверка. Только часы, когда монета ещё не выросла (от минимума 24 ч < +15%)."""
import numpy as np, pandas as pd, sys
d = pd.read_pickle("/tmp/wide.pkl"); H = 3600000; d["h"] = d.t // H * H
L = {"продажи +1%": "ask1", "продажи +2%": "ask2", "продажи +5%": "ask5", "продажи +10%": "ask10", "покупки −1%": "bid1", "покупки −2%": "bid2", "покупки −5%": "bid5", "покупки −10%": "bid10", "спред": "spread_bp", "стена продавца": "ask_wall", "стена покупателя": "bid_wall", "до стены продавца": "ask_wall_pct", "до стены покупателя": "bid_wall_pct"}
g = d.groupby(["sym", "h"]).agg(**{k: (v, "median") for k, v in L.items()}, mid=("mid", "last"), hi=("mid", "max"), lo=("mid", "min")).reset_index()
ix = pd.MultiIndex.from_product([g.sym.unique(), np.arange(g.h.min(), g.h.max() + H, H)], names=["sym", "h"]); g = g.set_index(["sym", "h"]).reindex(ix).reset_index(); G = g.groupby("sym", sort=False)
F = pd.DataFrame(index=g.index)
for k in L: v = g[k]; F[k + " к обычному"] = v / G[k].transform(lambda z: z.rolling(72, min_periods=24).median().shift(1))
F["перекос 1%"] = g["покупки −1%"] / g["продажи +1%"]; F["перекос 2%"] = g["покупки −2%"] / g["продажи +2%"]; F["перекос 5%"] = g["покупки −5%"] / g["продажи +5%"]; F["перекос 10%"] = g["покупки −10%"] / g["продажи +10%"]
F["дальний перекос 5–10%"] = (g["покупки −10%"] - g["покупки −5%"]).clip(lower=1) / (g["продажи +10%"] - g["продажи +5%"]).clip(lower=1); F["оба: весь стакан ±5% к обычному"] = F[["продажи +5% к обычному", "покупки −5% к обычному"]].min(axis=1)
F["стена покуп / стакан"] = g["стена покупателя"] / g["покупки −5%"]; F["стена прод / стакан"] = g["стена продавца"] / g["продажи +5%"]; F["стакан ±2% в $"] = g["покупки −2%"] + g["продажи +2%"]
for k in ("перекос 2%", "перекос 5%", "перекос 10%"): F[k + " к обычному"] = F[k] / F[k].groupby(g.sym).transform(lambda z: z.rolling(72, min_periods=24).median().shift(1))
g["mx"] = G.hi.transform(lambda v: v[::-1].rolling(24, min_periods=1).max()[::-1].shift(-1)) / g.mid - 1; g["r"] = (G.mid.shift(-24) / g.mid - 1) * 100; g["up"] = g.mid / G.lo.transform(lambda v: v.rolling(24, min_periods=12).min()) - 1
ok = (g.up < .15) & g.r.notna() & F["продажи +5% к обычному"].notna(); print("часов", ok.sum(), "монет", g.sym[ok].nunique()); g, F = g[ok], F[ok]; g["xr"] = g.r - g.groupby("h").r.transform("median"); g["P"] = g.mx >= .3; cut = pd.Timestamp("2026-12-21").value // 10**6; A = g.h < cut
ev = lambda w: g[w & g.P].groupby("sym").size().shape[0]; print("база", {n: (f"{g.P[w].mean():.2%}", "монет с рывком", ev(w)) for n, w in (("до 21.12", A), ("после", ~A))})
R = []
for k in F:
    f = F[k]; q = f[A].quantile([.02, .1, .9, .98])
    for nm, w in (("нижн 2%", f <= q[.02]), ("нижн 10%", f <= q[.1]), ("верх 10%", f >= q[.9]), ("верх 2%", f >= q[.98])):
        z = [k, nm, round(q[{"нижн 2%": .02, "нижн 10%": .1, "верх 10%": .9, "верх 2%": .98}[nm]], 2)]
        for p in (A, ~A): z += [round(g.P[w & p].mean() / g.P[p].mean(), 2), round(g.xr[w & p].mean(), 2), round(g.r[w & p].mean(), 2), ev(w & p)]
        R.append(z)
R = pd.DataFrame(R, columns=["признак", "край", "порог", "×1", "сверх1", "r1", "мон1", "×2", "сверх2", "r2", "мон2"]); pd.set_option("display.width", 220, "display.max_rows", 300); R["м"] = R[["×1", "×2"]].min(axis=1); R["мд"] = R[["сверх1", "сверх2"]].min(axis=1); R["мш"] = -R[["сверх1", "сверх2"]].max(axis=1)
print("\nчаще всего рывок (хуже из двух половин)"); print(R.sort_values("м", ascending=False).head(18).drop(columns=["мд", "мш"]).to_string(index=False)); print("\nденьги: лонг"); print(R.sort_values("мд", ascending=False).head(10).drop(columns=["м", "мш"]).to_string(index=False)); print("\nденьги: шорт"); print(R.sort_values("мш", ascending=False).head(10).drop(columns=["м", "мд"]).to_string(index=False))
pd.to_pickle((g, F, A), "/tmp/bk.pkl")
