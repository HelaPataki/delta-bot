"""
Шорт по новостям (2026, 157 сделок): что было ДАЛЬШЕ, когда цена уже ушла в нашу сторону на 30% / 35% (вопрос 21.12, OUSDT).
Момент «уже упала»: первый час, когда минимум часа ≤ вход × (1 − X), в первые 72 ч, стоп ещё не задет.
Дальше сравниваем, считая от закрытия этого часа (цена p):
  «держать» — до правила (5 дней, стоп 40% от входа), ход цены от p + фандинг с этого часа (выплаты ≤ −0,3% пропускаем, −0,1% за перезаход);
  «стоп на +20%» — то же, но стоп переносим на вход × 0,8;  «закрыть сразу» — 0.
Всё в % от p (то есть от позиции в этот момент), для шорта (+ — заработали). Комиссия выхода одинакова — не учитываем.
"""
import numpy as np
import pandas as pd
from concurrent.futures import ThreadPoolExecutor

import levtier as LT
from spot_listing2 import funding

D = 86400_000
n = pd.read_csv("results/news_hist/news_short_trades.csv")


def one(r):
    k = LT.hours(r["монета"], pd.Timestamp(r["вход"], unit="ms"), pd.Timestamp(r["выход_день"] + D, unit="ms"))
    f = funding(r["монета"], int(r["вход"]), int(r["выход_день"] + D))
    return k, f


with ThreadPoolExecutor(10) as ex:
    data = list(ex.map(one, n.to_dict("records")))
rows = []
for r, (k, f) in zip(n.to_dict("records"), data):
    if k is None:
        continue
    e, end = r["вход"], r["выход_день"] + D
    k = k[(k.t >= e) & (k.t < end)].reset_index(drop=True)
    if len(k) < 10:
        continue
    en = k.o[0]; stop = en * 1.4
    for X in (0.30, 0.35):
        hit = np.nonzero(k.l.to_numpy() <= en * (1 - X))[0]
        if not len(hit) or k.t[hit[0]] - e > 72 * 3600_000:
            continue
        i = hit[0]
        if (k.h[:i + 1] >= stop).any():
            continue
        p = k.c[i]; rest = k.iloc[i + 1:]
        def run(st):
            s = np.nonzero(rest.h.to_numpy() >= st)[0]
            if len(s):
                return (p - st) / p * 100, rest.t.iloc[s[0]] + 3600_000
            return (p - (rest.c.iloc[-1] if len(rest) else p)) / p * 100, end
        hold, t_h = run(stop); lock, t_l = run(en * 0.8)
        def fund(t1):
            if f is None:
                return np.nan
            ff = f[(f.t > k.t[i] + 3600_000) & (f.t < t1)].r * 100 * (en / p)   # ставка от позиции в монетах
            return ff[ff > -0.3].sum() - 0.1 * (ff <= -0.3).sum()
        rows.append({"X": X, "монета": r["монета"], "вход": pd.Timestamp(e, unit="ms").date(), "через ч": i,
                     "держать цена %": hold, "держать фандинг %": fund(t_h), "стоп+20 цена %": lock, "стоп+20 фандинг %": fund(t_l),
                     "мин дальше %": (p - rest.l.min()) / p * 100 if len(rest) else 0, "макс отскок %": (rest.h.max() - p) / p * 100 if len(rest) else 0})
R = pd.DataFrame(rows)
R["держать итог %"] = R["держать цена %"] + R["держать фандинг %"].fillna(0)
R["стоп+20 итог %"] = R["стоп+20 цена %"] + R["стоп+20 фандинг %"].fillna(0)
L = ["# Шорт по новостям: держать или закрыть после −30/−35%", "", __doc__.strip(), ""]
for X, g in R.groupby("X"):
    L += [f"## Уже −{int(X * 100)}% (случаев {len(g)})", "",
          f"держать: средний {g['держать итог %'].mean():+.2f}%, медиана {g['держать итог %'].median():+.2f}%, лучше закрытия в {(g['держать итог %'] > 0).mean() * 100:.0f}% случаев; "
          f"из этого фандинг {g['держать фандинг %'].mean():+.2f}%",
          f"стоп на +20%: средний {g['стоп+20 итог %'].mean():+.2f}%, медиана {g['стоп+20 итог %'].median():+.2f}%, лучше закрытия в {(g['стоп+20 итог %'] > 0).mean() * 100:.0f}%",
          f"дальше падала ещё (медиана) {g['мин дальше %'].median():.1f}%, отскок до (медиана) {g['макс отскок %'].median():.1f}%", "",
          g.round(1).to_markdown(index=False), ""]
open("results/news_hist/deep35.md", "w").write("\n".join(L))
print("\n".join(L))
