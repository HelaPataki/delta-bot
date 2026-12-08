"""
Подвижный (трейлинг) стоп вместо фиксированного тейка — по всем стратегиям. 08.12.2026.

СДЕЛКИ: шорт фандинг/OI, дельта-лонг, L3 — сигналы oos2 (2023–2026); листинг (вход в час листинга, стоп 30, тейк 15,
  безубыток после −8%, 14 дней) и разблокировка (вход 00:00 UTC за 5 дней, стоп 15, тейк 10, выход через день после) —
  results/cycle_trades. Вход по открытию минутной свечи (дельта-лонг — по цене условного ордера).
ВАРИАНТЫ (TP = расстояние до родного тейка):
  «как сейчас» — родные тейк/стоп/срок (проверка, что расчёт совпадает с прошлыми тестами);
  «трейлинг A/D» — тейка нет; когда прибыль дошла до A·TP, стоп начинает ползти за ценой на расстоянии D·TP
    (и не ниже первоначального стопа); срок и первоначальный стоп — родные;
  «тейк + безубыток» — родной тейк, стоп переносится на вход после 0,5·TP.
  Минутные свечи; внутри минуты стоп считается от максимума ДО этой минуты (без подглядывания), при одновременном
  касании — стоп. Комиссия 0,1%. Фандинг не учтён (одинаков для всех вариантов).
MODE=shard → MODE=combine.
"""

import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import vp_break as VB

OUT = "results/trail_test"
MIN, H = 60_000, 3_600_000
FEE = 0.1
VARIANTS = [("как сейчас", None, None), ("тейк + безубыток", "be", 0.5)] + \
           [(f"трейлинг {a}/{d}", a, d) for a in (0.5, 0.75, 1.0) for d in (0.25, 0.5, 0.75)]


def trades():
    b = pd.read_csv("results/oos2/oos2_signals.csv.gz")
    rows = []
    for r in b.itertuples(index=False):
        s = r.стратегия
        if s == "шорт":
            rows.append((s, r.монета, int(r.вход), -1, np.nan, 7.74, 4.3, 24 * H, None))
        elif s == "лонг":
            rows.append((s, r.монета, int(r.вход), 1, r._4, 17.2, 4.3, 240 * H, None))
        elif s == "L3":
            rows.append((s, r.монета, int(r.вход), 1, np.nan, 30.0 if r._5 >= 25 else 20.0, 10.0, 168 * H, None))
    T = pd.read_csv("results/cycle_trades/trades.csv.gz")
    li = T[(T["стратегия"] == "листинг") & (T["время"] == "час листинга") & (T["тейк"] == 15) & (T["безубыток"])]
    for r in li.itertuples(index=False):
        rows.append(("листинг", r.symbol, int(r.t), -1, np.nan, 15.0, 30.0, 336 * H, 8.0))
    un = T[(T["стратегия"] == "разблокировка") & (T["время"] == "00 UTC") & (T["тейк"] == 10)]
    for r in un.itertuples(index=False):
        rows.append(("разблокировка", r.symbol, int(r.t), -1, np.nan, 10.0, 15.0, int(r.выход_t) - int(r.t), None))
    return pd.DataFrame(rows, columns=["стратегия", "монета", "вход", "сторона", "цена", "тейк", "стоп", "срок", "бу"])


def one(side, e, hi, lo, c, tp, sl, be_native, var):
    """Итог % (без комиссии) по минутным массивам от входа до конца срока."""
    name, a, d = var
    n = len(c)
    if side < 0:                                   # шорт: зеркалим в «лонг»
        hi, lo, c, e = -lo, -hi, -c, -e
    fav = (hi - e) / abs(e) * 100                  # % в нашу сторону по максимуму минуты
    adv = (lo - e) / abs(e) * 100                  # по минимуму
    run = np.maximum.accumulate(fav)
    prev = np.concatenate([[-1e9], run[:-1]])      # максимум ДО этой минуты
    stop = np.full(n, -sl)
    if be_native is not None:
        stop = np.where(prev >= be_native, np.maximum(stop, 0.0), stop)
    take = tp
    if name == "тейк + безубыток":
        stop = np.where(prev >= d * tp, np.maximum(stop, 0.0), stop)
    elif a is not None:
        take = None
        act = prev >= a * tp
        stop = np.where(act, np.maximum(stop, prev - d * tp), stop)
    hit_s = np.nonzero(adv <= stop)[0]
    i_s = hit_s[0] if len(hit_s) else n
    i_t = n
    if take is not None:
        hit_t = np.nonzero(fav >= take)[0]
        i_t = hit_t[0] if len(hit_t) else n
    if i_s < n and i_s <= i_t:
        return float(stop[i_s])
    if i_t < n:
        return float(take)
    return float((c[-1] - e) / abs(e) * 100)


def coin(args):
    sym, g = args
    months = set()
    for t, srok in zip(g["вход"], g["срок"]):
        d0 = pd.Timestamp(int(t), unit="ms")
        for k in range(0, int(srok / (24 * H)) + 3):
            months.add((d0 + pd.Timedelta(days=k)).date().replace(day=1))
    k = VB.monthly(sym, "1m", sorted(months))
    if k is None or k.empty:
        return []
    t = k.open_time.to_numpy().astype("int64")
    o, hi, lo, c = (k[x].to_numpy(float) for x in ("open", "high", "low", "close"))
    rows = []
    for idx, r in g.iterrows():
        T = int(r["вход"]) // MIN * MIN
        i = int(np.searchsorted(t, T))
        if i >= len(t) or t[i] - T > 5 * MIN:
            continue
        j = int(np.searchsorted(t, T + int(r["срок"])))
        if j - i < 2:
            continue
        e = r["цена"] if r["стратегия"] == "лонг" and r["цена"] == r["цена"] else o[i]
        row = {"стратегия": r["стратегия"], "монета": sym, "вход": T, "год": pd.Timestamp(T, unit="ms").year}
        be = None if pd.isna(r["бу"]) else float(r["бу"])
        for v in VARIANTS:
            row[v[0]] = one(int(r["сторона"]), e, hi[i:j], lo[i:j], c[i:j], float(r["тейк"]), float(r["стоп"]), be, v) - FEE
        rows.append(row)
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    S = trades()
    groups = [(s, g) for s, g in S.groupby("монета")][k_::n_]
    R = []

    def work(a):
        try:
            return coin(a)
        except Exception as e:  # noqa: BLE001
            print(a[0], repr(e), file=sys.stderr, flush=True)
            return []

    with ThreadPoolExecutor(4) as ex:
        for n, r in enumerate(ex.map(work, groups)):
            R += r
            if n % 20 == 0:
                print(f"{n}/{len(groups)}: {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    names = [v[0] for v in VARIANTS]
    out = ["# Подвижный стоп вместо тейка — по стратегиям", "", __doc__.strip(), "",
           "Ячейка: средний итог сделки % цены (без плеча), в скобках — доля в плюсе.", ""]
    rows = []
    for s, g in A.groupby("стратегия"):
        r = {"стратегия": s, "сделок": len(g)}
        for n in names:
            r[n] = f"{g[n].mean():+.2f} ({(g[n] > 0).mean() * 100:.0f}%)"
        rows.append(r)
    out += ["## Все годы", "", pd.DataFrame(rows).set_index("стратегия").T.to_markdown(), ""]
    for yr in (2025, 2026):
        rows = []
        for s, g in A[A["год"] == yr].groupby("стратегия"):
            r = {"стратегия": s, "сделок": len(g)}
            for n in names:
                r[n] = f"{g[n].mean():+.2f}"
            rows.append(r)
        out += [f"## {yr}", "", pd.DataFrame(rows).set_index("стратегия").T.to_markdown(), ""]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/trail_test_all.csv.gz", index=False)
    with open(f"{OUT}/trail_test_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
