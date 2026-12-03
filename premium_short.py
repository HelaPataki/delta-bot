"""
Шорт по премии фьючерса к споту (продолжение premium_spot, 03.12.2026).
Наблюдение: когда фьючерс заметно ДЕШЕВЛЕ спота (премия ≤ −1…−3%), продавцы давят, и цена за 3 дня
в среднем падает на 6–9%, но первые часы фьючерс «догоняет» спот. Когда фьючерс заметно ДОРОЖЕ (≥ +1…2%),
цена тоже обычно падает.

СОБЫТИЕ: закрытие часа с премией ≤ −P (P = 1 / 2 / 3%) или ≥ +P (P = 1 / 2%); по монете не чаще раза в 24 ч на пороге.
  Монеты с оборотом ≥ $5M в сутки; без монет у делистинга (данные кончаются раньше чем через 10 дней) и без
  «замёрзших» часов (нулевой оборот).
ВХОД (шорт фьючерса по открытию часа):
  «сразу» — следующий час после события;
  «после схождения» — первый час, когда премия вернулась к ≥ −P/4 (для отрицательной) — ждём до 12 ч,
  не дождались — сделки нет.
ВЫХОД: держим 24 / 72 / 120 ч; стоп 10 / 15 / 20%; тейк 10 / 20% / без тейка. Комиссия 0,1%, фандинг учтён
  (при отрицательной премии фандинг обычно отрицательный — шорт его ПЛАТИТ).
Одна сделка на монету одновременно. Проверка по годам 2024 / 2025 / 2026.
MODE=shard (SHARD/NSHARDS) → MODE=combine. Живых ботов не трогает.
"""

import glob
import itertools
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import premium_spot as PS
import short_struct as SS
import tradfi

OUT = "results/premium_short"
H = 3600 * 1000
EVENTS = [(-1.0, "дешевле"), (-2.0, "дешевле"), (-3.0, "дешевле"), (1.0, "дороже"), (2.0, "дороже")]
ENTRY = ("сразу", "после схождения")
HOLDS, STOPS, TAKES = (24, 72, 120), (10, 15, 20), (10, 20, None)


def coin(sym):
    fut = PS.series("data/futures/um", sym, "klines")
    prem = PS.series("data/futures/um", sym, "premiumIndexKlines")
    if fut is None or prem is None or len(fut) < 24 * 60:
        return []
    t = fut.index.to_numpy().astype("int64")
    P = prem["c"].reindex(fut.index).to_numpy() * 100
    o, h, l, c, qv = (fut[x].to_numpy() for x in ("o", "h", "l", "c", "qv"))
    turn = pd.Series(qv).rolling(24 * 7, min_periods=24).sum().to_numpy() / 7
    alive = pd.Series(qv > 0).rolling(24, min_periods=24).min().to_numpy()
    fund = SS.Fund(*SS.funding_raw(sym))
    n, end_ok = len(t), len(t) - 24 * 10
    rows = []
    for p, kind in EVENTS:
        hit = np.where(((P <= p) if p < 0 else (P >= p)) & (t >= PS.T0))[0]
        last = -10**9
        for i in hit:
            if i - last < 24 or i >= end_ok or not (turn[i] >= 5e6) or alive[i] != 1:
                continue
            last = i
            for en in ENTRY:
                if en == "сразу":
                    j = i + 1
                else:
                    w = P[i + 1:i + 13]
                    ok = np.where((w >= p / 4) if p < 0 else (w <= p / 4))[0]
                    if not len(ok):
                        continue
                    j = i + 1 + int(ok[0]) + 1
                r = {"symbol": sym, "t": int(t[i]), "вход t": int(t[j]), "событие": f"{kind} {abs(p):g}%", "вход": en,
                     "премия %": P[i], "ждали ч": j - i - 1}
                for hold, st, tk in itertools.product(HOLDS, STOPS, TAKES):
                    res, k = SS.short_trade(o, h, l, c, t, j, hold, st, tk, fund)
                    r[f"{hold}ч стоп{st} тейк{tk or 'нет'}"] = res
                    r[f"{hold}ч стоп{st} тейк{tk or 'нет'} ч"] = k
                rows.append(r)
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI
            and not s.startswith(PS.STABLE)][k_::n_]
    R = []

    def work(s):
        try:
            return coin(s)
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
            return []

    with ThreadPoolExecutor(4) as ex:
        for n, r in enumerate(ex.map(work, syms)):
            R += r
            if n % 20 == 0:
                print(f"{n}/{len(syms)}: событий {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def live_like(x, col):
    keep = []
    for s, g in x.sort_values("вход t").groupby("symbol"):
        free = -1
        for idx, r in g.iterrows():
            if r["вход t"] < free or not np.isfinite(r[col]):
                continue
            keep.append(idx)
            free = r["вход t"] + r[col + " ч"] * H
    return x.loc[keep]


def streak(v):
    m = c = 0
    for p in v:
        c = c + 1 if p < 0 else 0
        m = max(m, c)
    return m


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = pd.to_datetime(A["вход t"], unit="ms").dt.year
    cols = [c for c in A.columns if c.endswith(("тейк10", "тейк20", "тейкнет"))]
    rows = []
    for (ev, en), x in A.groupby(["событие", "вход"]):
        for c in cols:
            y = live_like(x, c)
            v = y[c]
            if len(v) < 30:
                continue
            r = {"событие": ev, "вход": en, "сделка": c, "сделок": len(v), "средний %": round(v.mean(), 2),
                 "медиана %": round(v.median(), 2), "в плюсе %": round((v > 0).mean() * 100),
                 "серия минусов": streak(y.sort_values("вход t")[c])}
            for yy in (2024, 2025, 2026):
                r[str(yy)] = round(y[y["год"] == yy][c].mean(), 2)
            r["худший год"] = min(r["2024"], r["2025"], r["2026"])
            rows.append(r)
    T = pd.DataFrame(rows).sort_values("худший год", ascending=False)
    out = ["# Шорт по премии фьючерса к споту", "", __doc__.strip(), "",
           f"Событий × входов: {len(A)}, монет: {A.symbol.nunique()}.", "",
           "## Лучшие 30 (по худшему году)", "", T.head(30).to_markdown(index=False), ""]
    for ev in sorted(A["событие"].unique()):
        x = T[T["событие"] == ev]
        out += [f"## {ev}: лучшие 6", "", x.head(6).to_markdown(index=False), ""]
    best = T.iloc[0]
    x = live_like(A[(A["событие"] == best["событие"]) & (A["вход"] == best["вход"])], best["сделка"])
    x["м"] = pd.to_datetime(x["вход t"], unit="ms").dt.to_period("M")
    mon = x.groupby("м")[best["сделка"]].agg(сделок="size", сумма="sum", средний="mean")
    per_day = x.groupby(pd.to_datetime(x["вход t"], unit="ms").dt.date).size()
    out += [f"## Лучший вариант по месяцам: {best['событие']}, {best['вход']}, {best['сделка']}", "",
            f"В день сигналов: медиана {per_day.median():.0f}, максимум {per_day.max()} "
            f"({per_day.idxmax()}) — сигналы идут пачками в обвалы.", "", mon.round(2).to_markdown(), ""]
    os.makedirs(OUT, exist_ok=True)
    T.to_csv(f"{OUT}/premium_short_variants.csv", index=False)
    with open(f"{OUT}/premium_short_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out[:40]))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
