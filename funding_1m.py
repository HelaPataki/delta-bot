"""
Шорт сразу после выплаты сильно минусового фандинга — проверка на МИНУТНЫХ свечах (07.12.2026).

СОБЫТИЯ (из funding_time): фандинг ≤ −0,3% в пересчёте на 8 ч (платят шорты), интервал выплат 4 или 8 ч,
  оборот за сутки ≥ $5M; 2023 – ноябрь 2026.
ВХОД (шорт по рынку): по цене открытия минуты выплаты (это первая сделка после выплаты, т. е. «в первые секунды»),
  либо через 1 / 2 / 3 / 5 минут (открытие соответствующей минутной свечи).
ВЫХОД: по часам — через 5 / 15 / 30 / 60 минут ПОСЛЕ ВЫПЛАТЫ (закрытие минутной свечи).
СТОП: нет / 2% / 3% / 5% от цены входа, по хаям минуток (свеча входа тоже считается — порядок внутри неизвестен,
  считаем худший случай). Стоп исполняется по цене стопа (проскальзывание стопа не учтено).
Комиссия 0,1% на круг. Проскальзывание входа — отдельной колонкой (−0,2%). Фандинг внутри сделки не платим:
  следующая выплата — через 4 ч или позже.
MODE=shard → MODE=combine. Живых ботов не трогает.
"""

import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import vp_break as VB

OUT = "results/funding_1m"
MIN = 60_000
DELAYS = (0, 1, 2, 3, 5)
EXITS = (5, 15, 30, 60)
STOPS = (None, 2, 3, 5)
FEE, TH = 0.1, -0.3


def events():
    A = pd.read_csv("results/funding_time/funding_time_all.csv.gz",
                    usecols=["symbol", "t", "фандинг за выплату %", "фандинг на 8ч %", "интервал ч", "оборот 24ч $"])
    return A[(A["фандинг на 8ч %"] <= TH) & (A["интервал ч"] >= 4)].reset_index(drop=True)


def coin(args):
    sym, g = args
    months = sorted({pd.Timestamp(t, unit="ms").date().replace(day=1) for t in g.t})
    k = VB.monthly(sym, "1m", months)
    if k is None or k.empty:
        return []
    t = k.open_time.to_numpy().astype("int64")
    o, h, c = (k[x].to_numpy(float) for x in ("open", "high", "close"))
    rows = []
    for r in g.itertuples(index=False):
        T = int(r.t)
        i = int(np.searchsorted(t, T))
        if i + max(EXITS) >= len(t) or t[i] != T or t[i + max(EXITS)] != T + max(EXITS) * MIN:
            continue
        row = {"symbol": sym, "t": T, "фандинг 8ч": r._3, "интервал ч": r._4, "оборот 24ч $": r._5}
        for d in DELAYS:
            e = o[i + d]
            for x in EXITS:
                if x <= d:
                    continue
                seg_h = h[i + d:i + x]                       # минутки от входа до выхода
                for s in STOPS:
                    res = (1 - c[i + x - 1] / e) * 100
                    if s is not None:
                        hit = seg_h >= e * (1 + s / 100)
                        if hit.any():
                            res = -s
                    row[f"вход +{d}м / выход {x}м / стоп {s or 'нет'}"] = res - FEE
        rows.append(row)
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    E = events()
    syms = sorted(E.symbol.unique())[k_::n_]
    groups = [(s, E[E.symbol == s]) for s in syms]
    R = []

    def work(a):
        try:
            return coin(a)
        except Exception as ex:  # noqa: BLE001
            print(a[0], repr(ex), file=sys.stderr, flush=True)
            return []

    with ThreadPoolExecutor(4) as ex:
        for n, r in enumerate(ex.map(work, groups)):
            R += r
            if n % 20 == 0:
                print(f"{n}/{len(groups)}: событий {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def cell(v):
    return f"{v.mean():+.2f} ({(v > 0).mean() * 100:.0f}%)" if len(v) else ""


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = pd.to_datetime(A.t, unit="ms").dt.year.astype(str)
    years = sorted(A["год"].unique())
    col = lambda d, x, s: f"вход +{d}м / выход {x}м / стоп {s or 'нет'}"
    out = ["# Шорт сразу после выплаты минусового фандинга — минутные свечи", "", __doc__.strip(), "",
           f"Событий: {len(A)}, монет: {A.symbol.nunique()}.", "",
           "Ячейка: средний итог % цены (без плеча, с комиссией 0,1%) и доля сделок в плюсе.", ""]
    rows = []
    for d in DELAYS:
        r = {"вход через": f"{d} мин"}
        for x in EXITS:
            if x > d:
                r[f"выход {x}м"] = cell(A[col(d, x, None)])
        rows.append(r)
    out += ["## 1. Насколько быстро надо войти (без стопа, все годы)", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    rows = []
    for yr in years:
        y = A[A["год"] == yr]
        r = {"год": yr, "событий": len(y)}
        for d in (0, 1, 2):
            for x in (5, 15):
                r[f"+{d}м → {x}м"] = cell(y[col(d, x, None)])
        rows.append(r)
    out += ["## 2. По годам (без стопа)", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    rows = []
    for d in (0, 1):
        for x in EXITS:
            r = {"вход": f"+{d} мин", "выход": f"{x} мин"}
            for s in STOPS:
                r[f"стоп {s or 'нет'}"] = cell(A[col(d, x, s)])
            v = A[col(d, x, None)]
            r["худшая 1% (без стопа)"] = round(v.quantile(0.01), 2)
            rows.append(r)
    out += ["## 3. Стопы", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    rows = []
    for yr in years:
        y = A[A["год"] == yr]
        for d in (0, 1):
            for x in (5, 15):
                for s in (None, 3):
                    v = y[col(d, x, s)]
                    rows.append({"год": yr, "вход": f"+{d}м", "выход": f"{x}м", "стоп": s or "нет", "сделок": len(v),
                                 "ср. %": round(v.mean(), 2), "с проскальзыванием 0,2%": round(v.mean() - 0.2, 2),
                                 "в плюсе": f"{(v > 0).mean() * 100:.0f}%"})
    out += ["## 4. Основные варианты по годам", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    A["оборот"] = pd.cut(A["оборот 24ч $"], [0, 20e6, 100e6, 1e15], labels=["< $20M", "$20–100M", "≥ $100M"])
    A["сила"] = pd.cut(A["фандинг 8ч"], [-1e9, -1, -0.5, 0], labels=["≤ −1%", "−1…−0,5%", "−0,5…−0,3%"])
    rows = []
    for name in ("оборот", "сила", "интервал ч"):
        for v, y in A.groupby(name, observed=True):
            r = {"разрез": name, "группа": v, "событий": len(y)}
            for d, x in ((0, 5), (0, 15), (1, 5), (1, 15)):
                r[f"+{d}м → {x}м, стоп 3"] = cell(y[col(d, x, 3)])
            for yr in years:
                r[f"{yr}: +0м→5м"] = round(y[y["год"] == yr][col(0, 5, 3)].mean(), 2)
            rows.append(r)
    out += ["## 5. По обороту, силе фандинга и интервалу (стоп 3%)", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    A.drop(columns=["оборот", "сила"]).to_csv(f"{OUT}/funding_1m_all.csv.gz", index=False)
    with open(f"{OUT}/funding_1m_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
