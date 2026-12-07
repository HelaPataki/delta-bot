"""
Шорт сразу после выплаты минусового фандинга — ПОСЕКУНДНО (по всем сделкам aggTrades), 07.12.2026.
Вопрос: сколько секунд есть на вход, пока цена ещё не упала.

СОБЫТИЯ (из funding_time): интервал выплат 4 или 8 ч, оборот за сутки ≥ $20M, 2023 – ноябрь 2026.
  Выборка (архив сделок тяжёлый): фандинг ≤ −1% на 8 ч — до 150 случайных выплат в год;
  от −1% до −0,5% — до 60 в год (для сравнения).
ВХОД (шорт по рынку) по цене ПЕРВОЙ СДЕЛКИ не раньше чем через 0 / 1 / 2 / 3 / 5 / 10 / 20 / 30 / 60 секунд после выплаты.
ВЫХОД через 5 минут после выплаты (последняя сделка до этого момента). Комиссия 0,1%. Без стопа.
ДОПОЛНИТЕЛЬНО: цена за 1 мин и за 1 с до выплаты; сколько $ проторговано в первые 5 и 60 секунд (хватит ли ликвидности).
MODE=shard → MODE=combine. Живых ботов не трогает.
"""

import datetime as dt
import glob
import io
import os
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst

OUT = "results/funding_sec"
SEC = 1000
DELAYS = (0, 1, 2, 3, 5, 10, 20, 30, 60)
EXIT = 300
FEE = 0.1


def events():
    A = pd.read_csv("results/funding_time/funding_time_all.csv.gz",
                    usecols=["symbol", "t", "фандинг на 8ч %", "интервал ч", "оборот 24ч $"])
    A = A[(A["фандинг на 8ч %"] <= -0.5) & (A["интервал ч"] >= 4) & (A["оборот 24ч $"] >= 20e6)].copy()
    A["год"] = pd.to_datetime(A.t, unit="ms").dt.year
    A["сила"] = np.where(A["фандинг на 8ч %"] <= -1, "≤ −1%", "−1…−0,5%")
    parts = []
    for (yr, s), g in A.groupby(["год", "сила"]):
        n = 150 if s == "≤ −1%" else 60
        parts.append(g.sample(min(n, len(g)), random_state=7))
    E = pd.concat(parts).reset_index(drop=True)
    E["день"] = pd.to_datetime(E.t, unit="ms").dt.date
    return E


def trades_window(sym, day, wins):
    url = f"{Hst.ARCHIVE}/data/futures/um/daily/aggTrades/{sym}/{sym}-aggTrades-{day:%Y-%m-%d}.zip"
    r = Hst.get(url)
    if r is None or r.status_code != 200:
        return None
    keep = []
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        with z.open(z.namelist()[0]) as f:
            for ch in pd.read_csv(f, header=None, usecols=[1, 2, 5], names=["p", "q", "t"], dtype=str,
                                  chunksize=1_000_000):
                ch = ch[pd.to_numeric(ch.p, errors="coerce").notna()]
                t = ch.t.astype("int64").to_numpy()
                if len(t) and t.max() > 10**14:
                    t = t // 1000
                m = np.zeros(len(t), bool)
                for a, b in wins:
                    m |= (t >= a) & (t < b)
                if m.any():
                    keep.append(pd.DataFrame({"t": t[m], "p": ch.p.astype(float).to_numpy()[m],
                                              "q": ch.q.astype(float).to_numpy()[m]}))
    if not keep:
        return None
    return pd.concat(keep).sort_values("t", kind="stable").reset_index(drop=True)


def day_events(args):
    (sym, day), g = args
    wins = [(int(T) - 70 * SEC, int(T) + (EXIT + 5) * SEC) for T in g.t]
    try:
        D = trades_window(sym, day, wins)
    except Exception as ex:  # noqa: BLE001
        print(sym, day, repr(ex), file=sys.stderr, flush=True)
        return []
    if D is None:
        return []
    t, p, q = D.t.to_numpy(), D.p.to_numpy(), D.q.to_numpy()
    rows = []
    for r in g.itertuples(index=False):
        T = int(r.t)
        i_pre = int(np.searchsorted(t, T)) - 1
        i_ex = int(np.searchsorted(t, T + EXIT * SEC)) - 1
        if i_pre < 0 or i_ex <= i_pre or T - t[i_pre] > 60 * SEC:
            continue
        i_m1 = max(0, int(np.searchsorted(t, T - 60 * SEC)) - 1)
        ex = p[i_ex]
        row = {"symbol": sym, "t": T, "год": r.год, "сила": r.сила, "фандинг 8ч": r._2,
               "цена −1с": p[i_pre], "цена −60с": p[i_m1], "выход 5м": ex,
               "$ первые 5с": float((p * q)[(t >= T) & (t < T + 5 * SEC)].sum()),
               "$ первые 60с": float((p * q)[(t >= T) & (t < T + 60 * SEC)].sum())}
        for d in DELAYS:
            j = int(np.searchsorted(t, T + d * SEC))
            if j >= len(t) or j > i_ex:
                row[f"вход +{d}с"] = np.nan
                continue
            e = p[j]
            row[f"цена +{d}с"] = e
            row[f"вход +{d}с"] = (1 - ex / e) * 100 - FEE
        rows.append(row)
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    E = events()
    groups = sorted(E.groupby(["symbol", "день"]), key=lambda kv: (kv[0][0], kv[0][1]))[k_::n_]
    print("событий всего", len(E), "файлов в этом шарде", len(groups), flush=True)
    R = []
    with ThreadPoolExecutor(3) as ex:
        for n, r in enumerate(ex.map(day_events, groups)):
            R += r
            if n % 20 == 0:
                print(f"{n}/{len(groups)}: событий {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def cell(v):
    v = v.dropna()
    return f"{v.mean():+.2f} ({(v > 0).mean() * 100:.0f}%)" if len(v) else ""


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = A["год"].astype(str)
    out = ["# Шорт после выплаты минусового фандинга — посекундно", "", __doc__.strip(), "",
           f"Событий: {len(A)}, монет: {A.symbol.nunique()}.", "",
           "Ячейка: средний итог % цены (без плеча, с комиссией 0,1%, выход через 5 мин) и доля сделок в плюсе.", ""]
    rows = []
    for s in ("≤ −1%", "−1…−0,5%"):
        for yr in sorted(A["год"].unique()) + ["все"]:
            x = A[(A["сила"] == s) & ((A["год"] == yr) if yr != "все" else True)]
            if not len(x):
                continue
            r = {"фандинг": s, "год": yr, "событий": len(x)}
            for d in DELAYS:
                r[f"+{d}с"] = cell(x[f"вход +{d}с"])
            rows.append(r)
    out += ["## 1. Через сколько секунд после выплаты войти", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    rows = []
    for s in ("≤ −1%", "−1…−0,5%"):
        x = A[A["сила"] == s]
        base = x["цена −1с"]
        r = {"фандинг": s, "−60с": round(((1 - x["цена −60с"] / base) * 100).median(), 2)}
        for d in DELAYS:
            r[f"+{d}с"] = round(((1 - x[f"цена +{d}с"] / base) * 100).median(), 2)
        r["+5 мин"] = round(((1 - x["выход 5м"] / base) * 100).median(), 2)
        rows.append(r)
    out += ["## 2. Путь цены (медиана, % ниже цены последней сделки перед выплатой; плюс = цена упала)", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]
    rows = []
    for s in ("≤ −1%", "−1…−0,5%"):
        x = A[A["сила"] == s]
        rows.append({"фандинг": s, "$ за первые 5 с, медиана": round(x["$ первые 5с"].median()),
                     "$ за первые 5 с, 25-й процентиль": round(x["$ первые 5с"].quantile(0.25)),
                     "$ за первую минуту, медиана": round(x["$ первые 60с"].median())})
    out += ["## 3. Ликвидность в момент входа", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/funding_sec_all.csv.gz", index=False)
    with open(f"{OUT}/funding_sec_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
