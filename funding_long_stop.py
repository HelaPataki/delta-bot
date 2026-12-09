"""
Лонг после плюсового фандинга: какой СТОП и сколько ДЕРЖАТЬ. 08.12.2026.
События — те же, что в results/funding_sec_long (фандинг ≥ +0,3% на 8 ч, оборот ≥ $20M, 2023–2026).
Вход по первой сделке через 2 и 3 с после выплаты. Выход через 5 / 10 / 15 / 30 мин.
Стопы: 1 / 1,5 / 2 / 3 / 5% ниже входа и без стопа (по сделкам aggTrades, т.е. с учётом шпилек).
Комиссия 0,1% на круг; при срабатывании стопа ещё проскальзывание 0,1%. Списание фандинга не учтено (вход после окна).
MODE=shard → MODE=combine.
"""

import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import funding_sec as FS

SHORT = os.environ.get("FLS_SIDE") == "short"     # шорт после сильного минусового фандинга (≤ −3% на 8 ч), 2026 с ночью
OUT = "results/funding_short_stop" if SHORT else "results/funding_long_stop"
SEC = 1000
ENTRIES = (2, 3)
EXITS = (5, 10, 15, 30)
STOPS = (1, 1.5, 2, 3, 5, None)
FEE, SLIP = 0.1, 0.1


def events():
    if SHORT:
        A = pd.concat(pd.read_csv(f, usecols=["symbol", "t", "год", "фандинг 8ч"])
                      for f in sorted(glob.glob("results/funding_sec_20*_night/funding_sec_all.csv.gz")))
        A = A[A["фандинг 8ч"] <= -3].copy()
        A["сила"] = "≤ −3%"
        hk = pd.to_datetime(A.t, unit="ms", utc=True).dt.tz_convert("Europe/Kyiv").dt.hour
        A["ночь"] = (hk >= 23) | (hk < 7)
        A["день"] = pd.to_datetime(A.t, unit="ms").dt.date
        return A
    A = pd.read_csv("results/funding_sec_long/funding_sec_all.csv.gz", usecols=["symbol", "t", "год", "сила", "фандинг 8ч", "ночь"])
    A["день"] = pd.to_datetime(A.t, unit="ms").dt.date
    return A


def day_events(args):
    (sym, day), g = args
    wins = [(int(T) - 5 * SEC, int(T) + (max(EXITS) * 60 + 5) * SEC) for T in g.t]
    try:
        D = FS.trades_window(sym, day, wins)
    except Exception as ex:  # noqa: BLE001
        print(sym, day, repr(ex), file=sys.stderr, flush=True)
        return []
    if D is None:
        return []
    t, p = D.t.to_numpy(), D.p.to_numpy()
    rows = []
    for r in g.itertuples(index=False):
        T = int(r.t)
        row = {"symbol": sym, "t": T, "год": r.год, "сила": r.сила, "ночь": r.ночь}
        for e in ENTRIES:
            j = int(np.searchsorted(t, T + e * SEC))
            if j >= len(t):
                continue
            ep = p[j]
            pp = (2 * ep - p) if SHORT else p             # шорт: зеркалим цену относительно входа
            run_min = np.minimum.accumulate(pp[j:])
            tt = t[j:]
            for x in EXITS:
                k = int(np.searchsorted(tt, T + x * 60 * SEC)) - 1
                if k < 0:
                    continue
                fin = (pp[j + k] / ep - 1) * 100
                worst = (run_min[k] / ep - 1) * 100
                for s in STOPS:
                    key = f"вход {e}с, {x} мин, " + ("без стопа" if s is None else f"стоп {s}%")
                    row[key] = (-s - FEE - SLIP) if (s is not None and worst <= -s) else fin - FEE
                row[f"вход {e}с, {x} мин: худшая просадка %"] = worst
        rows.append(row)
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    E = events()
    groups = sorted(E.groupby(["symbol", "день"]), key=lambda kv: (kv[0][0], kv[0][1]))[k_::n_]
    print("событий", len(E), "файлов в шарде", len(groups), flush=True)
    R = []
    with ThreadPoolExecutor(3) as ex:
        for n, r in enumerate(ex.map(day_events, groups)):
            R += r
            if n % 20 == 0:
                print(f"{n}/{len(groups)}: {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    out = ["# " + ("Шорт после фандинга ≤ −3%" if SHORT else "Лонг после плюсового фандинга") + ": стоп и время удержания", "", __doc__.strip(), "",
           f"Выплат: {len(A)}.", "Ячейка: средний итог % цены на сделку (без плеча), в скобках — доля в плюсе.", ""]
    groups = [("+0,3…0,5%", A[A["сила"] == "+0,3…0,5%"]), ("+0,5…1%", A[A["сила"] == "+0,5…1%"]),
              ("≥ +1%", A[A["сила"] == "≥ +1%"]), ("все ≥ +0,5%", A[A["сила"] != "+0,3…0,5%"]), ("все", A)]
    if SHORT:
        groups = [("≤ −3% (шорт)", A), ("≤ −3%, только день 07–23", A[~A["ночь"].astype(bool)])]
    for e in ENTRIES:
        for name, x in groups:
            rows = []
            for s in STOPS:
                r = {"стоп": "без стопа" if s is None else f"{s}%"}
                for ex_ in EXITS:
                    v = x[f"вход {e}с, {ex_} мин, " + ("без стопа" if s is None else f"стоп {s}%")].dropna()
                    r[f"держать {ex_} мин"] = f"{v.mean():+.2f} ({(v > 0).mean() * 100:.0f}%)" if len(v) else "—"
                rows.append(r)
            out += [f"## Вход через {e} с · фандинг {name} · {len(x)} сделок", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    for name, x in groups[:3]:
        w = x["вход 3с, 5 мин: худшая просадка %"].dropna()
        out += [f"Просадка до выхода через 5 мин ({name}, вход 3 с): медиана {w.median():.2f}%, 75% сделок не глубже "
                f"{w.quantile(0.25):.2f}%, 90% не глубже {w.quantile(0.1):.2f}%, худшая {w.min():.2f}%.", ""]
    for yr in sorted(A["год"].unique()):
        y = A[(A["год"] == yr) & (A["сила"] != "+0,3…0,5%")]
        if len(y):
            out += [f"{yr}, фандинг ≥ +0,5%, вход 3 с, 5 мин: без стопа {y['вход 3с, 5 мин, без стопа'].mean():+.2f}%, "
                    f"стоп 2% {y['вход 3с, 5 мин, стоп 2%'].mean():+.2f}%, стоп 3% {y['вход 3с, 5 мин, стоп 3%'].mean():+.2f}% "
                    f"({len(y)} сделок)."]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/{os.path.basename(OUT)}_all.csv.gz", index=False)
    with open(f"{OUT}/{os.path.basename(OUT)}_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
