"""
L3: от чего считать тейк и стоп, если бот вошёл позже закрытия свечи (11.12.2026, сделка FIGHT).
История L3 считалась со входом РОВНО по закрытию свечи. Вживую бот входит через ~4–5 мин (проверка в +75 с, ~100 с на
все монеты, 90 с сбор сигналов), а если данные Binance опоздали — через ~13 мин (повторная проверка в +10 мин).
Вход — открытие минутной свечи через 0 / 4 / 13 / 30 мин после закрытия свечи сигнала. Два способа уровней:
  «от входа»  — тейк +20% (+30% у ⚡), стоп −10% от цены входа (как сейчас у бота);
  «от свечи»  — те же тейк и стоп от цены закрытия свечи сигнала (как в сигнале и в истории).
Правило бота «цена уже ниже свечи на 3% — не входить» применяется в обоих. 7 дней, стоп и тейк в одной минуте — стоп,
комиссия 0,1%. Отдельно — только сигналы, прошедшие фильтр крупных счетов (как вживую).
"""
import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import l3_late as LL
import vp_break as VB

OUT = "results/l3_anchor"
MIN = 60_000
DELAYS = (0, 4, 13, 30)


def sim(lo, hi, c, j, end, e, tp, sl):
    a = np.nonzero(lo[j:end + 1] <= sl)[0]
    b = np.nonzero(hi[j:end + 1] >= tp)[0]
    a = a[0] if len(a) else 10**9
    b = b[0] if len(b) else 10**9
    if a <= b and a < 10**9:
        return (sl / e - 1) * 100
    if b < 10**9:
        return (tp / e - 1) * 100
    return (c[end] / e - 1) * 100


def coin(args):
    sym, g = args
    months = set()
    for t in g["вход"]:
        d = pd.Timestamp(int(t), unit="ms")
        for k in range(0, 9):
            months.add((d + pd.Timedelta(days=k)).date().replace(day=1))
    k = VB.monthly(sym, "1m", sorted(months))
    if k is None or k.empty:
        return []
    t = k.open_time.to_numpy().astype("int64")
    o, hi, lo, c = (k[x].to_numpy(float) for x in ("open", "high", "low", "close"))
    rows = []
    for idx, r in g.iterrows():
        T = int(r["вход"]) // MIN * MIN
        i0 = int(np.searchsorted(t, T))
        if i0 >= len(t) or t[i0] - T > 5 * MIN:
            continue
        p0, take = o[i0], r["тейк"]
        end = int(np.searchsorted(t, T + LL.HOLD)) - 1
        row = {"монета": sym, "вход": T, "год": pd.Timestamp(T, unit="ms").year, "тейк": take}
        for d in DELAYS:
            j = int(np.searchsorted(t, T + d * MIN))
            if j >= len(t) or j > end:
                continue
            e = o[j]
            row[f"уход {d}м"] = (e / p0 - 1) * 100
            if e <= p0 * 0.97:                       # правило бота
                continue
            row[f"от входа {d}м"] = sim(lo, hi, c, j, end, e, e * (1 + take / 100), e * 0.9) - LL.FEE
            if e < p0 * (1 + take / 100):            # тейк от свечи ещё не пройден
                row[f"от свечи {d}м"] = sim(lo, hi, c, j, end, e, p0 * (1 + take / 100), p0 * 0.9) - LL.FEE
        rows.append(row)
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    S = LL.signals()
    groups = [(s, g) for s, g in S.groupby("монета")][k_::n_]
    R = []
    with ThreadPoolExecutor(4) as ex:
        for r in ex.map(lambda a: coin(a) if True else [], groups):
            R += r
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    tt = pd.read_csv("results/top_traders/top_traders_all.csv.gz")
    tt = tt[tt["стратегия"] == "L3"]
    ok = set(zip(tt["монета"], tt["T"]))
    okp = set(zip(tt[(tt.top_acc < 0.7) | (tt.taker > 1.4)]["монета"], tt[(tt.top_acc < 0.7) | (tt.taker > 1.4)]["T"]))
    A["фильтр"] = [((m, t) in okp) or ((m, t) not in ok) for m, t in zip(A["монета"], A["вход"])]
    out = ["# L3: тейк и стоп от входа или от свечи сигнала", "", __doc__.strip(), ""]
    for name, X in (("Все сигналы L3", A), ("Только прошедшие фильтр крупных счетов (как вживую)", A[A["фильтр"]])):
        rows = []
        for d in DELAYS:
            for how in ("от входа", "от свечи"):
                v = X[f"{how} {d}м"].dropna()
                r = {"вход через": f"{d} мин", "уровни": how, "сделок": len(v), "средний %": round(v.mean(), 2),
                     "в плюсе": f"{(v > 0).mean():.0%}", "сумма %": round(v.sum())}
                for y in (2023, 2024, 2025, 2026):
                    r[str(y)] = round(v[X.loc[v.index, "год"] == y].sum())
                rows.append(r)
        out += [f"## {name}", "", pd.DataFrame(rows).to_markdown(index=False), ""]
        rows = []
        for d in (4, 13):
            u = X[f"уход {d}м"]
            for lo_, hi_, lab in ((-3, 0, "−3…0%"), (0, 3, "0…+3%"), (3, 7, "+3…7%"), (7, 100, "выше +7%")):
                m = (u > lo_) & (u <= hi_)
                rows.append({"вход через": f"{d} мин", "цена ушла": lab, "сделок": int(m.sum()),
                             "от входа %": round(X.loc[m, f"от входа {d}м"].mean(), 2),
                             "от свечи %": round(X.loc[m, f"от свечи {d}м"].mean(), 2)})
        out += [f"### {name}: по тому, куда ушла цена к входу", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    open(f"{OUT}/l3_anchor_summary.md", "w").write("\n".join(out) + "\n")
    print("\n".join(out))


if __name__ == "__main__":
    combine() if os.environ.get("MODE") == "combine" else shard()
