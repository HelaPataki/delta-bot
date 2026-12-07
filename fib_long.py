"""
Лонг от Фибоначчи (идеи Анастасии 07.12.2026). Все USDT-фьючерсы Binance, 2022–2026, 4h-сетка, сделки по 1h-свечам.

СЕТАП «ТРЕНД» (зеркало шорта fib_short): на 4h подтвердился фрактал-максимум (5 свечей слева и справа).
  Сетка: 0 = последний подтверждённый фрактал-минимум перед ним, 1 = этот максимум (между ними выше 1 не было).
  Тренд вверх за 30 дней: максимумы повышаются — хай последних 10 дней > хая 10–20 дней назад > хая 20–30 дней назад.
  Размах импульса (1 к 0) — смотрим группы: < 10%, 10–20%, ≥ 20%.
СЕТАП «ПАМП»: подтверждённый фрактал-максимум — самый высокий хай за 30 дней, и за ≤ 3 суток (18 свечей) до него
  цена выросла на ≥ 30% (0 = минимум этих 3 суток). Тренд не нужен. Группы роста: 30–50%, 50–100%, ≥ 100%.
ВХОД: лимитный лонг на откате к уровню 0,5 / 0,618 / 0,705 (середина «золотого кармана» OTE), считая от 1 вниз:
  цена уровня = 1 − L × (1 − 0). Ордер снимаем, если цена до входа обновила максимум (выше 1) или прошло 10 дней.
СТОП: «за 0» — ниже начала импульса (−0,05%); «за 0,786» — ниже уровня 0,786 (−0,05%).
ТЕЙК: «1» — повтор максимума; «1,272» — расширение (0 + 1,272 × размах).
  Держим не дольше 14 дней. Стоп и тейк в одной свече — стоп. Комиссия 0,1%. Фандинг не учтён.
MODE=shard → MODE=combine. Живых ботов не трогает.
"""

import datetime as dt
import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import poc_long as PLG
import supertrend as ST
import tradfi
import vp_break as VB

OUT = os.environ.get("OUT_DIR", "results/fib_long")
FROM, TO = os.environ.get("FROM", "2022-01-01"), os.environ.get("TO", "2027-01-01")
D0 = (pd.Timestamp(FROM) - pd.Timedelta(days=45)).date().replace(day=1)
T0, T1 = pd.Timestamp(FROM).value // 10**6, pd.Timestamp(TO).value // 10**6
H, H4, DAY = 3_600_000, 14_400_000, 86_400_000
N = 5
LEVELS = (0.5, 0.618, 0.705)
STOPS = ("за 0", "за 0,786")
TAKES = ("1", "1,272")
WAIT, HOLD = 10 * 24, 14 * 24
FEE, MIN_TURN = 0.1, 5e6
PUMP, PUMP_BARS = 30.0, 18
first = PLG.first


def trade(h, l, c, i0, entry, stop, take, hi):
    """Лимитный лонг на entry с бара i0. → (итог %, бар входа, бар выхода) или None."""
    fill = None
    for k in range(i0, min(len(c), i0 + WAIT)):
        if l[k] <= entry:
            fill = k
            break
        if h[k] > hi:                             # обновила максимум, не откатив, — сетка устарела
            return None
    if fill is None:
        return None
    if l[fill] <= stop:
        return (stop / entry - 1) * 100 - FEE, fill, fill
    end = min(len(c), fill + 1 + HOLD)
    js = first(l[fill + 1:end] <= stop)
    jt = first(h[fill + 1:end] >= take)
    if js >= 0 and (jt < 0 or js <= jt):
        return (stop / entry - 1) * 100 - FEE, fill, fill + 1 + js
    if jt >= 0:
        return (take / entry - 1) * 100 - FEE, fill, fill + 1 + jt
    return (c[end - 1] / entry - 1) * 100 - FEE, fill, end - 1


def coin(sym):
    end = min(dt.datetime.now(dt.timezone.utc).date(), (pd.Timestamp(TO) + pd.Timedelta(days=30)).date())
    months = list(Hst.months(D0, end))
    k4 = VB.monthly(sym, "4h", months)
    if k4 is None or len(k4) < 300 or k4["quote_volume"].max() * 6 < MIN_TURN:
        return []
    k1 = VB.monthly(sym, "1h", months)
    if k1 is None:
        return []
    t4 = k4.open_time.to_numpy().astype("int64")
    h4, l4, c4, q4 = (k4[x].to_numpy(float) for x in ("high", "low", "close", "quote_volume"))
    t1 = k1.open_time.to_numpy().astype("int64")
    h1, l1, c1 = (k1[x].to_numpy(float) for x in ("high", "low", "close"))
    turn24 = pd.Series(q4).rolling(6).sum().to_numpy()
    fh, fl = [], []
    for j in range(N, len(t4) - N):
        w = slice(j - N, j + N + 1)
        if h4[j] == h4[w].max() and (h4[j - N:j] < h4[j]).all():
            fh.append(j)
        if l4[j] == l4[w].min() and (l4[j - N:j] > l4[j]).all():
            fl.append(j)
    fl = np.array(fl)
    rows = []
    for j in fh:
        ic = j + N
        tc = int(t4[ic] + H4)
        if tc < T0 or tc >= T1 or not (turn24[ic] >= MIN_TURN):
            continue
        hi = h4[j]
        setups = []
        # тренд
        cand = fl[fl < j]
        if len(cand):
            i = int(cand[-1])
            lo = l4[i]
            highs = lambda a, b: h4[(t4 >= tc - b * DAY) & (t4 < tc - a * DAY)]
            w1, w2, w3 = highs(0, 10), highs(10, 20), highs(20, 30)
            if (hi > lo and h4[i:j].max() <= hi and min(len(w1), len(w2), len(w3)) >= 30
                    and w1.max() > w2.max() > w3.max()):
                setups.append(("тренд", lo))
        # памп
        if j >= 180 and hi >= h4[j - 180:j].max():
            lo = l4[j - PUMP_BARS:j].min()
            if (hi / lo - 1) * 100 >= PUMP:
                setups.append(("памп", lo))
        i1 = int(np.searchsorted(t1, tc))
        for name, lo in setups:
            rng = hi - lo
            base = {"symbol": sym, "сетап": name, "t_сетка": tc, "1": hi, "0": lo,
                    "размах %": round((hi / lo - 1) * 100, 2), "оборот 24ч $": turn24[ic],
                    "год": pd.Timestamp(tc, unit="ms").year}
            for L in LEVELS:
                entry = hi - L * rng
                if c4[ic] <= entry:                # уже ниже уровня на момент подтверждения — пропуск
                    continue
                for sn in STOPS:
                    stop = (lo if sn == "за 0" else hi - 0.786 * rng) * 0.9995
                    if stop >= entry:
                        continue
                    for tn in TAKES:
                        take = hi if tn == "1" else lo + 1.272 * rng
                        r = trade(h1, l1, c1, i1, entry, stop, take, hi)
                        row = {**base, "уровень": L, "стоп": sn, "тейк": tn, "сработал": r is not None,
                               "стоп %": round((1 - stop / entry) * 100, 2),
                               "тейк %": round((take / entry - 1) * 100, 2)}
                        if r:
                            p, kf, kx = r
                            row.update({"t": int(t1[kf]), "итог %": p, "итог % выход": int(t1[kx]) + H})
                        rows.append(row)
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI
            and not s.startswith(ST.STABLE)][k_::n_]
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
                print(f"{n}/{len(syms)}: строк {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def cell(y):
    return f"{y['итог %'].mean():+.2f} / {len(y)} / {(y['итог %'] > 0).mean() * 100:.0f}%" if len(y) else ""


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    A["год"] = A["год"].astype(str)
    years = sorted(A["год"].unique())
    rz = A["размах %"]
    A["группа"] = np.where(A["сетап"] == "тренд",
                           np.select([rz < 10, rz < 20], ["размах < 10%", "размах 10–20%"], "размах ≥ 20%"),
                           np.select([rz < 50, rz < 100], ["рост 30–50%", "рост 50–100%"], "рост ≥ 100%"))
    out = [f"# Лонг от Фибоначчи: откат в тренде и откат после пампа ({FROM} … {TO})", "", __doc__.strip(), "",
           "Ячейка: средний итог сделки в % цены после комиссии (без плеча) / сделок / доля в плюсе.", ""]
    for setup in ("тренд", "памп"):
        S = A[A["сетап"] == setup]
        out += [f"# Сетап «{setup}»: сеток {S.t_сетка.groupby(S.symbol).nunique().sum()}, монет {S.symbol.nunique()}", ""]
        rows = []
        for L in LEVELS:
            for sn in STOPS:
                for tn in TAKES:
                    m = (S["уровень"] == L) & (S["стоп"] == sn) & (S["тейк"] == tn)
                    x = S[m & S["сработал"]]
                    if not m.any():
                        continue
                    r = {"вход": L, "стоп": sn, "тейк": tn, "ср. стоп %": round(S[m]["стоп %"].median(), 1),
                         "ср. тейк %": round(S[m]["тейк %"].median(), 1), "ордеров": int(m.sum()), "сработало": len(x)}
                    for yr in years + ["все"]:
                        r[yr] = cell(x if yr == "все" else x[x["год"] == yr])
                    rows.append(r)
        out += ["## Все варианты по годам", "", pd.DataFrame(rows).to_markdown(index=False), ""]
        rows = []
        for g in sorted(S["группа"].unique()):
            for L in LEVELS:
                for sn in STOPS:
                    for tn in TAKES:
                        x = S[(S["группа"] == g) & (S["уровень"] == L) & (S["стоп"] == sn) & (S["тейк"] == tn)
                              & S["сработал"]]
                        if len(x):
                            rows.append({"группа": g, "вход": L, "стоп": sn, "тейк": tn, "все годы": cell(x),
                                         **{yr: cell(x[x["год"] == yr]) for yr in years}})
        out += ["## По силе импульса", "", pd.DataFrame(rows).to_markdown(index=False), ""]
        rows = []
        for L in LEVELS:
            for sn in STOPS:
                for tn in TAKES:
                    x = S[(S["уровень"] == L) & (S["стоп"] == sn) & (S["тейк"] == tn) & S["сработал"]]
                    for yr in years:
                        y = x[x["год"] == yr]
                        if len(y):
                            rows.append({"вход": L, "стоп": sn, "тейк": tn, "год": yr,
                                         **PLG.deposit(y, "итог %", f"{yr}-01-01")})
        out += ["## Депозит $100, 4 слота, x2 (каждый год с нуля)", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/fib_long_all.csv.gz", index=False)
    with open(f"{OUT}/fib_long_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
