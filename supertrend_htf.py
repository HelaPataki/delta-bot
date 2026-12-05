"""
Supertrend как ФИЛЬТР НАПРАВЛЕНИЯ на старшем таймфрейме (4h и 1d), ATR 10 × 3. Идея Анастасии 05.12.2026, 2026 год.

Направление старшего ТФ берём по последней ЗАКРЫТОЙ 4h / дневной свече на момент сигнала (без подглядывания).
Свечи 4h и 1d собираем из 30m (границы по UTC, как на Binance).

A) Входы по 30m-Supertrend (как в supertrend.py: смена цвета, вход по закрытию, тейк 1,5 / стопы 1–3%
   или выход по развороту), но только если 30m-сигнал совпадает с цветом 4h / 1d / обоих.
B) Сигналы наших 4 стратегий 2026 (шорт, дельта-лонг, L3, листинг — как в combo2026, родные выходы):
   по тренду старшего ТФ против — против тренда. Если «по тренду» заметно лучше — это готовый фильтр для ботов.
Комиссия 0,1%. MODE=shard (SHARD/NSHARDS) → MODE=combine. Живых ботов не трогает.
"""

import glob
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import quick2 as Q2
import supertrend as ST
import tradfi

OUT = "results/supertrend_htf"
M30 = 30 * 60 * 1000
TFS = {"4h": 4 * 3600 * 1000, "1d": 24 * 3600 * 1000}


def htf_dir(k, step):
    """Свечи старшего ТФ из 30m и направление Supertrend. Возвращает (время закрытия свечи, направление)."""
    g = (k.open_time.astype("int64") // step) * step
    a = k.groupby(g).agg(high=("high", "max"), low=("low", "min"), close=("close", "last"), n=("close", "size"))
    a = a[a.n >= step // M30 * 0.75]                     # неполные свечи (дыры в архиве) выкидываем
    d = ST.supertrend(a.high.to_numpy(float), a.low.to_numpy(float), a.close.to_numpy(float))
    return a.index.to_numpy().astype("int64") + step, d


def dir_at(close_t, d, t):
    """Направление по последней свече старшего ТФ, закрытой не позже t."""
    j = np.searchsorted(close_t, t, side="right") - 1
    out = np.where(j >= 0, d[np.clip(j, 0, None)], 0)
    return out


SIG = None


def coin(sym):
    k = ST.k30(sym)
    if k is None or len(k) < 500:
        return [], []
    t = k.open_time.to_numpy().astype("int64")
    h, l, c = (k[x].to_numpy(float) for x in ("high", "low", "close"))
    turn = pd.Series(k["quote_volume"].to_numpy(float)).rolling(48, min_periods=48).sum().to_numpy()
    d = ST.supertrend(h, l, c)
    H = {tf: htf_dir(k, step) for tf, step in TFS.items()}
    rows = []
    for i in range(ST.ATR_N + 2, len(c) - 1):
        if t[i] < ST.T0 or d[i] == 0 or d[i - 1] == 0 or d[i] == d[i - 1]:
            continue
        side = int(d[i])
        ts = int(t[i]) + M30
        r = {"symbol": sym, "t": ts, "сторона": side, "оборот 24ч $": turn[i]}
        for tf, (ct, dd) in H.items():
            r[f"ST {tf}"] = int(dir_at(ct, dd, np.array([ts]))[0])
        for st in ST.STOPS:
            r[f"т1.5/с{st}"] = ST.exit_fixed(h, l, c, i, side, st)[0]
            r[f"разворот/с{st}"] = ST.exit_flip(h, l, c, d, i, side, st)[0]
        rows.append(r)
    sig = []
    g = SIG[SIG["монета"] == sym]
    if len(g):
        tt = g["вход"].to_numpy().astype("int64")
        x = g[["стратегия", "монета", "вход", "сторона", "родной итог %"]].copy()
        for tf, (ct, dd) in H.items():
            x[f"ST {tf}"] = dir_at(ct, dd, tt)
        sig = x.to_dict("records")
    return rows, sig


def shard():
    global SIG
    SIG = Q2.signals()
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s.endswith("USDT") and s not in tradfi.TRADFI
            and not s.startswith(ST.STABLE)][k_::n_]
    R, S = [], []

    def work(s):
        try:
            return coin(s)
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
            return [], []

    with ThreadPoolExecutor(4) as ex:
        for n, (r, s) in enumerate(ex.map(work, syms)):
            R += r
            S += s
            if n % 20 == 0:
                print(f"{n}/{len(syms)}: 30m-сигналов {len(R)}, сигналов стратегий {len(S)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)
    pd.DataFrame(S).to_csv(f"{OUT}/parts/s{k_}.csv.gz", index=False)


def st(v):
    v = v.dropna()
    return (len(v), round(v.mean(), 3) if len(v) else np.nan, round((v > 0).mean() * 100) if len(v) else np.nan)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    S = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/s*.csv.gz")
                  if os.path.getsize(f) > 30).reset_index(drop=True)
    cols = [f"т1.5/с{s}" for s in ST.STOPS] + [f"разворот/с{s}" for s in ST.STOPS]
    A["4h"] = A["ST 4h"] == A["сторона"]
    A["1d"] = A["ST 1d"] == A["сторона"]
    filt = {"без фильтра": A.index == A.index, "по 4h": A["4h"], "по 1d": A["1d"],
            "по 4h и 1d": A["4h"] & A["1d"], "против 4h и 1d": ~A["4h"] & ~A["1d"]}
    out = ["# Supertrend старшего ТФ как фильтр (2026)", "", __doc__.strip(), "",
           f"30m-сигналов: {len(A)}, монет: {A.symbol.nunique()}. Сигналов стратегий: {len(S)}.", ""]

    for title, base in (("все монеты", A.index == A.index), ("оборот 24ч ≥ $50M", A["оборот 24ч $"] >= 50e6),
                        ("оборот 24ч ≥ $200M", A["оборот 24ч $"] >= 200e6)):
        rows = []
        for col in cols:
            r = {"выход": col}
            for name, m in filt.items():
                n, mean, pos = st(A[base & m][col])
                r[f"{name}: ср. %"] = mean
                r[f"{name}: +%"] = pos
            rows.append(r)
        out += [f"## A. 30m-Supertrend с фильтром старшего ТФ — {title}", "",
                "«ср. %» — средний итог сделки в % цены после комиссии, «+%» — доля сделок в плюсе.", "",
                pd.DataFrame(rows).to_markdown(index=False), ""]
    n = {name: int((m & (A["оборот 24ч $"] >= 50e6)).sum()) for name, m in filt.items()}
    out += ["Сделок (оборот ≥ $50M): " + ", ".join(f"{k}: {v}" for k, v in n.items()), ""]

    # помесячно лучший вариант с фильтром «по 4h и 1d» на ≥ $50M
    big = A[(A["оборот 24ч $"] >= 50e6) & filt["по 4h и 1d"]].copy()
    big["месяц"] = pd.to_datetime(big.t, unit="ms").dt.to_period("M").astype(str)
    out += ["### По месяцам: фильтр «по 4h и 1d», оборот ≥ $50M, ср. итог сделки %", "",
            big.groupby("месяц")[cols].mean().round(3).to_markdown(), ""]

    rows = []
    for s_, g in list(S.groupby("стратегия")) + [("ВСЕ", S)]:
        for tf in ("4h", "1d"):
            al = g[f"ST {tf}"] == g["сторона"]
            ag = (g[f"ST {tf}"] == -g["сторона"])
            a1, a2, a3 = st(g[al]["родной итог %"])
            b1, b2, b3 = st(g[ag]["родной итог %"])
            rows.append({"стратегия": s_, "ТФ": tf, "по тренду: n": a1, "по тренду: ср. %": a2, "по тренду: +%": a3,
                         "против: n": b1, "против: ср. %": b2, "против: +%": b3})
    out += ["## B. Наши стратегии: сигнал по тренду старшего ТФ против — против тренда (родные выходы)", "",
            "Для лонгов «по тренду» = Supertrend зелёный, для шортов — красный. Ср. % — итог сделки в % цены.", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]

    os.makedirs(OUT, exist_ok=True)
    A.to_csv(f"{OUT}/st_htf_30m.csv.gz", index=False)
    S.to_csv(f"{OUT}/st_htf_strategies.csv.gz", index=False)
    with open(f"{OUT}/st_htf_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
