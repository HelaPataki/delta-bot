"""
Азиатские праздники и крипторынок (идея 21.12.2026).
ПРАЗДНИКИ 2021–2026 (официальные выходные): Китай — Весенний фестиваль и Золотая неделя 1 октября;
  Корея — Соллаль и Чхусок; Япония — Золотая неделя (29.04–05.05). Даты — в HOL ниже.
ДАННЫЕ: дневные свечи фьючерсов Binance: BTC и 311 монет с капой ≥ $20M (список results/daily_edges/w3_syms.txt).
СМОТРИМ по каждому окну праздника:
  ход BTC и медианной монеты (корзина) от открытия первого дня до закрытия последнего;
  волатильность (средний |дневной ход|) и оборот корзины против контроля — тех же дней за 2 недели до и через 2 недели;
  3 дня ДО праздника и 3 дня ПОСЛЕ (возвращение Азии).
Если где-то знак стабилен по годам — проверяем сделку (лонг/шорт корзины или BTC) с комиссией 0,1%.
"""
import datetime as dt
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import pump_life as PL

OUT = "results/holidays"
D = dt.date
HOL = [
    # Китай: Весенний фестиваль
    ("Китай НГ", D(2021, 2, 11), D(2021, 2, 17)), ("Китай НГ", D(2022, 1, 31), D(2022, 2, 6)), ("Китай НГ", D(2023, 1, 21), D(2023, 1, 27)),
    ("Китай НГ", D(2024, 2, 10), D(2024, 2, 17)), ("Китай НГ", D(2025, 1, 28), D(2025, 2, 4)), ("Китай НГ", D(2026, 2, 15), D(2026, 2, 23)),
    # Китай: Золотая неделя октября
    ("Китай октябрь", D(2021, 10, 1), D(2021, 10, 7)), ("Китай октябрь", D(2022, 10, 1), D(2022, 10, 7)), ("Китай октябрь", D(2023, 9, 29), D(2023, 10, 6)),
    ("Китай октябрь", D(2024, 10, 1), D(2024, 10, 7)), ("Китай октябрь", D(2025, 10, 1), D(2025, 10, 8)), ("Китай октябрь", D(2026, 10, 1), D(2026, 10, 7)),
    # Корея: Соллаль
    ("Корея Соллаль", D(2021, 2, 11), D(2021, 2, 13)), ("Корея Соллаль", D(2022, 1, 31), D(2022, 2, 2)), ("Корея Соллаль", D(2023, 1, 21), D(2023, 1, 24)),
    ("Корея Соллаль", D(2024, 2, 9), D(2024, 2, 12)), ("Корея Соллаль", D(2025, 1, 27), D(2025, 1, 30)), ("Корея Соллаль", D(2026, 2, 16), D(2026, 2, 18)),
    # Корея: Чхусок
    ("Корея Чхусок", D(2021, 9, 20), D(2021, 9, 22)), ("Корея Чхусок", D(2022, 9, 9), D(2022, 9, 12)), ("Корея Чхусок", D(2023, 9, 28), D(2023, 10, 3)),
    ("Корея Чхусок", D(2024, 9, 16), D(2024, 9, 18)), ("Корея Чхусок", D(2025, 10, 3), D(2025, 10, 9)), ("Корея Чхусок", D(2026, 9, 24), D(2026, 9, 26)),
    # Япония: Золотая неделя
    *[("Япония", D(y, 4, 29), D(y, 5, 5)) for y in range(2021, 2027)],
]


def daily(sym):
    parts = []
    for m in Hst.months(D(2020, 12, 1), D(2026, 11, 30)):
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{sym}/1d/{sym}-1d-{m:%Y-%m}.zip")
        if f is not None:
            parts.append(f)
    if not parts:
        return sym, None
    f = pd.concat(parts)
    f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 1, 4, 7]].astype(float)
    f.columns = ["t", "o", "c", "qv"]
    f["d"] = pd.to_datetime(f.t, unit="ms").dt.date
    return sym, f.drop_duplicates("d").set_index("d").sort_index()


def main():
    os.makedirs(OUT, exist_ok=True)
    syms = ["BTCUSDT"] + [s for s in open("results/daily_edges/w3_syms.txt").read().split() if s != "BTCUSDT"]
    with ThreadPoolExecutor(16) as ex:
        data = dict(ex.map(daily, syms))
    O = pd.DataFrame({s: k.o for s, k in data.items() if k is not None})
    C = pd.DataFrame({s: k.c for s, k in data.items() if k is not None})
    V = pd.DataFrame({s: k.qv for s, k in data.items() if k is not None})
    R = C / O - 1
    alts = [s for s in C.columns if s != "BTCUSDT"]
    idx = list(C.index)

    def win(a, b):
        if a not in C.index or b not in C.index:
            return None
        ia, ib = idx.index(a), idx.index(b)
        btc = C.BTCUSDT.iloc[ib] / O.BTCUSDT.iloc[ia] - 1
        alt = (C[alts].iloc[ib] / O[alts].iloc[ia] - 1).dropna()
        vol = R[alts].iloc[ia:ib + 1].abs().median(axis=1).mean()
        turn = V[alts].iloc[ia:ib + 1].sum(axis=1).mean()
        return btc * 100, alt.median() * 100, (alt - btc).median() * 100, vol * 100, turn, len(alt)

    rows = []
    for name, a, b in HOL:
        n = (b - a).days
        h = win(a, b)
        if h is None:
            continue
        c1 = win(a - dt.timedelta(days=14), b - dt.timedelta(days=14))
        c2 = win(a + dt.timedelta(days=14), b + dt.timedelta(days=14))
        pre = win(a - dt.timedelta(days=3), a - dt.timedelta(days=1))
        post = win(b + dt.timedelta(days=1), b + dt.timedelta(days=3))
        rows.append({"праздник": name, "год": a.year, "с": a, "по": b, "дней": n + 1,
                     "BTC %": h[0], "альты (медиана) %": h[1], "альты − BTC %": h[2],
                     "волат. праздник / контроль": h[3] / np.nanmean([c1[3], c2[3]]) if c1 and c2 else np.nan,
                     "оборот праздник / контроль": h[4] / np.nanmean([c1[4], c2[4]]) if c1 and c2 else np.nan,
                     "контроль BTC %": np.nanmean([c1[0], c2[0]]) if c1 and c2 else np.nan,
                     "3д до: BTC %": pre[0] if pre else np.nan, "3д до: альты %": pre[1] if pre else np.nan,
                     "3д после: BTC %": post[0] if post else np.nan, "3д после: альты %": post[1] if post else np.nan, "монет": h[5]})
    T = pd.DataFrame(rows)
    T.to_csv(f"{OUT}/windows.csv", index=False)
    num = [c for c in T.columns if c.endswith("%") or "/" in c]
    g = T.groupby("праздник")[num].mean().round(2)
    g["окон"] = T.groupby("праздник").size()
    pos = T.groupby("праздник")[["BTC %", "альты (медиана) %", "альты − BTC %", "3д после: альты %"]].apply(lambda x: (x > 0).mean() * 100).round(0)
    pos.columns = [f"{c} >0, % окон" for c in pos.columns]
    # базовый уровень: случайные окна той же длины (7 дней) за 2021–2026
    base = []
    for i in range(0, len(idx) - 8, 3):
        w = win(idx[i], idx[i + 6])
        if w:
            base.append(w)
    B = pd.DataFrame(base, columns=["BTC", "alt", "alt-btc", "vol", "turn", "n"])
    L = ["# Азиатские праздники", "", __doc__.strip(), "",
         f"Базовый уровень — любые 7 дней 2021–2026: BTC {B.BTC.mean():+.2f}% (в плюсе {(B.BTC > 0).mean() * 100:.0f}%), "
         f"альты {B.alt.mean():+.2f}% (в плюсе {(B.alt > 0).mean() * 100:.0f}%), альты − BTC {B['alt-btc'].mean():+.2f}%.", "",
         "## Средние по праздникам", "", g.to_markdown(), "", pos.to_markdown(), "",
         "## Все окна", "", T.drop(columns=["монет"]).round(2).to_markdown(index=False)]
    open(f"{OUT}/summary.md", "w").write("\n".join(L))
    print("\n".join(L[:30]))


if __name__ == "__main__":
    main()
