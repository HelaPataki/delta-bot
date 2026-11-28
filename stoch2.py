"""
Двойной стохастик (настройки Анастасии): Stoch 21/9/9 и Stoch 9/3/3 на 4h, границы 20 / 80.
ЛОНГ — обе синие линии (%K) одновременно ниже 20; ШОРТ — обе %K одновременно выше 80.
Сигнал — первая 4h-свеча, на которой условие стало верным (до этого не было). Вход — по открытию следующей свечи.
Все USDT-перпетуалы Binance с делистнутыми, без акций, 2021–2026; средний оборот за 30 дней ≥ $1M в день.

1) «Работает ли вообще» — без стопов и тейков: где цена через 1 / 3 / 5 / 10 / 20 дней (в сторону сделки),
   и сравнение с обычными свечами тех же монет (альты в целом дешевеют, поэтому шорт «в среднем» и так в плюсе);
   плюс выход по обратному сигналу (лонг закрываем, когда обе %K выше 80, шорт — когда обе ниже 20), но не дольше 30 дней.
2) Перебор стопов и тейков (% цены): стоп 5/10/15/20, тейк 5/10/15/20/30, держать до 3/7/14 дней.
   Если в свече задеты оба — считаем стоп. Комиссия 0,1%, фандинг не учтён. Выбираем на 2021–24, проверяем на 2025–26.
MODE=shard (SHARD/NSHARDS) или MODE=combine.
"""

import glob
import itertools
import json
import os
from collections import defaultdict

import numpy as np
import pandas as pd

os.environ["START"] = "2021-01-01"
import history as Hst  # noqa: E402
import tradfi  # noqa: E402

DIR = "results/stoch2"
LO, HI = 20, 80
FEE = 0.1
DAYS = [1, 3, 5, 10, 20]
STOPS, TAKES, HOLDS = [5, 10, 15, 20], [5, 10, 15, 20, 30], [3, 7, 14]


def stoch_k(h, l, c, n, smooth):
    hh = pd.Series(h).rolling(n).max()
    ll = pd.Series(l).rolling(n).min()
    raw = 100 * (pd.Series(c) - ll) / (hh - ll)
    return raw.rolling(smooth).mean().to_numpy()


def trade(side, o, h, l, c, k, stop, take, hold):
    px = o[k]
    end = min(len(c) - 1, k + hold * 6 - 1)
    for j in range(k, end + 1):
        if side == "long":
            if l[j] <= px * (1 - stop / 100):
                return -stop - FEE
            if h[j] >= px * (1 + take / 100):
                return take - FEE
        else:
            if h[j] >= px * (1 + stop / 100):
                return -stop - FEE
            if l[j] <= px * (1 - take / 100):
                return take - FEE
    return (c[end] / px - 1) * 100 * (1 if side == "long" else -1) - FEE


class Acc:
    def __init__(self):
        self.d = defaultdict(lambda: [0, 0.0, 0])          # n, сумма, в плюсе

    def add(self, key, v):
        a = self.d[key]
        a[0] += 1
        a[1] += v
        a[2] += v > 0

    def dump(self):
        return [{"key": [str(x) if not isinstance(x, (int, np.integer)) else int(x) for x in k], "n": int(v[0]), "sum": float(v[1]), "win": int(v[2])} for k, v in self.d.items()]


def analyse(df, acc):
    o, h, l, c = (df[x].to_numpy() for x in ("open", "high", "low", "close"))
    qv = df.quote_volume.to_numpy()
    yrs = pd.to_datetime(df.open_time, unit="ms").dt.year.to_numpy()
    k1, k2 = stoch_k(h, l, c, 21, 9), stoch_k(h, l, c, 9, 3)
    long_on = (k1 < LO) & (k2 < LO)
    short_on = (k1 > HI) & (k2 > HI)
    n = len(df)
    for i in range(200, n - 1):
        if qv[i - 180:i].sum() / 30 < 1e6:
            continue
        y = int(yrs[i])
        # обычные свечи для сравнения (каждая 30-я)
        if i % 30 == 0:
            for d in DAYS:
                if i + 1 + d * 6 <= n:
                    r = (c[i + d * 6] / o[i + 1] - 1) * 100
                    acc.add(("обычная", "long", y, f"{d}д"), r)
                    acc.add(("обычная", "short", y, f"{d}д"), -r)
        for side, on, opp in (("long", long_on, short_on), ("short", short_on, long_on)):
            if not on[i] or on[i - 1]:
                continue
            k = i + 1
            sgn = 1 if side == "long" else -1
            for d in DAYS:
                if k + d * 6 <= n:
                    acc.add(("сигнал", side, y, f"{d}д"), sgn * (c[k + d * 6 - 1] / o[k] - 1) * 100 - FEE)
            # выход по обратному сигналу (не дольше 30 дней)
            end = min(n - 1, k + 180)
            j = next((x for x in range(k, end + 1) if opp[x]), end)
            if k + 180 <= n or j < end:
                acc.add(("сигнал", side, y, "до обратного"), sgn * (c[j] / o[k] - 1) * 100 - FEE)
            for stop, take, hold in itertools.product(STOPS, TAKES, HOLDS):
                if k + hold * 6 > n:
                    continue
                acc.add(("сетка", side, y, f"{stop}/{take}/{hold}"), trade(side, o, h, l, c, k, stop, take, hold))


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and not s.startswith(("BTCDOM", "USDC"))][k_::n_]
    acc = Acc()
    for m, s in enumerate(syms):
        try:
            df = Hst.load_klines(s, "4h")
            if df is not None and len(df) > 300:
                analyse(df, acc)
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", repr(e), flush=True)
        if m % 20 == 0:
            print(f"{m}/{len(syms)} {s}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    json.dump(acc.dump(), open(f"{DIR}/parts/p{k_}.json", "w"))


def combine():
    rows = []
    for p in glob.glob(f"{DIR}/parts/*.json"):
        for r in json.load(open(p)):
            kind, side, y, var = r["key"]
            rows.append({"тип": kind, "сторона": side, "год": int(y), "вариант": var, "n": r["n"], "sum": r["sum"], "win": r["win"]})
    d = pd.DataFrame(rows).groupby(["тип", "сторона", "год", "вариант"], as_index=False)[["n", "sum", "win"]].sum()
    d["период"] = np.where(d["год"] <= 2024, "2021–24", "2025–26")
    d.to_csv(f"{DIR}/agg.csv", index=False)

    def per(g):
        n, s, w = g.n.sum(), g["sum"].sum(), g.win.sum()
        return pd.Series({"n": n, "ср": s / n if n else np.nan, "плюс": w / n * 100 if n else np.nan})

    out = ["# Двойной стохастик 21/9/9 + 9/3/3 (4h), границы 20 / 80", "",
           "ЛОНГ — обе %K ниже 20, ШОРТ — обе %K выше 80 (первая свеча, когда условие стало верным); вход по открытию следующей свечи. "
           "Результат — % цены в сторону сделки, комиссия 0,1%, фандинг не учтён. «Обычные свечи» — для сравнения (то же, но без сигнала).", ""]
    for side, name in (("long", "ЛОНГ"), ("short", "ШОРТ")):
        out += [f"## {name}: работает ли вообще (без стопов и тейков)", ""]
        rows = []
        for var in [f"{x}д" for x in DAYS] + ["до обратного"]:
            row = {"держать": var if var != "до обратного" else "до обратного сигнала (≤ 30 дн.)"}
            for p in ("2021–24", "2025–26"):
                s = per(d[(d["тип"] == "сигнал") & (d["сторона"] == side) & (d["вариант"] == var) & (d["период"] == p)])
                b = per(d[(d["тип"] == "обычная") & (d["сторона"] == side) & (d["вариант"] == var) & (d["период"] == p)]) \
                    if var != "до обратного" else None
                row[f"сигналов {p}"] = int(s.n)
                row[f"в среднем {p}"] = f"{s['ср']:+.2f}%"
                row[f"в плюсе {p}"] = f"{s['плюс']:.0f}%"
                row[f"обычные свечи {p}"] = f"{b['ср'] - 0.1:+.2f}% ({b['плюс']:.0f}%)" if b is not None else "—"
            rows.append(row)
        out += [pd.DataFrame(rows).to_markdown(index=False), ""]
        yr = d[(d["тип"] == "сигнал") & (d["сторона"] == side) & (d["вариант"].isin(["5д", "до обратного"]))]
        t = yr.groupby(["вариант", "год"]).apply(lambda g: g["sum"].sum() / g.n.sum()).unstack("год")
        out += ["По годам (в среднем на сделку):", "", t.map(lambda v: f"{v:+.2f}%").to_markdown(), ""]
        g = d[(d["тип"] == "сетка") & (d["сторона"] == side)]
        a = g.groupby(["вариант", "период"]).apply(per).unstack("период")
        a = a[a[("n", "2021–24")] >= 100].sort_values(("ср", "2021–24"), ascending=False).head(10)
        yrs = g.groupby(["вариант", "год"]).apply(lambda x: x["sum"].sum() / x.n.sum()).unstack("год")
        rows = []
        for var, r in a.iterrows():
            row = {"стоп / тейк / дней": var, "сделок 21–24": int(r[("n", "2021–24")]), "в среднем 21–24": f"{r[('ср', '2021–24')]:+.2f}%",
                   "в плюсе 21–24": f"{r[('плюс', '2021–24')]:.0f}%", "сделок 25–26": int(r[("n", "2025–26")]),
                   "в среднем 25–26": f"{r[('ср', '2025–26')]:+.2f}%", "в плюсе 25–26": f"{r[('плюс', '2025–26')]:.0f}%"}
            for y in yrs.columns:
                row[str(y)] = f"{yrs.loc[var, y]:+.1f}%"
            rows.append(row)
        out += [f"## {name}: лучшие 10 вариантов стопа/тейка по 2021–24 и как они прошли 2025–26", "",
                pd.DataFrame(rows).to_markdown(index=False), ""]
    open(f"{DIR}/stoch2_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    combine() if os.environ.get("MODE") == "combine" else shard()
