"""
Запаздывание альтов за BTC (идея 21.12.2026).

СОБЫТИЕ: минутная свеча BTCUSDT (фьючерс) с ходом |close/open − 1| ≥ 0,4%; между событиями ≥ 5 мин.
ДЛЯ КАЖДОЙ монеты (все USDT-перпы с капой ≥ $20M, список из daily_edges.w3_prep) в ту же минуту:
  ход монеты a, ход BTC b, доля «догнала» = a / b; оборот монеты за 24 ч.
ВХОД по закрытию минуты события в сторону BTC (лонг, если BTC рос). Это оптимистично: живому боту
  нужны секунды, чтобы увидеть закрытие минуты и отправить ордер.
ДАЛЕЕ: ход монеты за 1 / 2 / 3 / 5 / 10 / 30 мин в сторону BTC (%). Комиссия рыночными ордерами 0,1% за круг.
Подбор порогов — 2025, проверка — 2026 (январь — ноябрь). MODE=shard → MODE=combine.
"""

import datetime as dt
import glob
import os
import sys

import numpy as np
import pandas as pd

import daily_edges as DE
import history as Hst

OUT = "results/leadlag"
H = (1, 2, 3, 5, 10, 30)
START, END = dt.date(2025, 1, 1), dt.date(2026, 11, 30)


def load(sym):
    parts = [x for x in (DE.mins_month_v(sym, m) for m in Hst.months(START, END)) if x is not None]
    if not parts:
        return None
    return pd.concat(parts).drop_duplicates("t").sort_values("t").reset_index(drop=True)


def events(btc):
    r = (btc.c / btc.o - 1).to_numpy() * 100
    idx, last = [], -10**9
    for i in np.nonzero(np.abs(r) >= 0.4)[0]:
        if i - last >= 5:
            idx.append(i); last = i
    return btc.t.to_numpy()[idx], r[idx], btc.c.to_numpy()


def shard():
    k, n = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = open(os.environ["W3SYMS"]).read().split()
    btc = load("BTCUSDT")
    et, eb, _ = events(btc)
    bt = btc.t.to_numpy(); bc = btc.c.to_numpy()
    rows = []
    for s in syms[k::n]:
        try:
            f = load(s)
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr); continue
        if f is None or len(f) < 2000:
            continue
        t, o, c, qv = (f[x].to_numpy() for x in ("t", "o", "c", "qv"))
        turn = pd.Series(qv).rolling(1440, min_periods=600).sum().shift(1).to_numpy() / 1e6
        pos = np.searchsorted(t, et)
        cnt = 0
        for j, (tt, b) in enumerate(zip(et, eb)):
            i = pos[j]
            if i >= len(t) - 31 or t[i] != tt or o[i] <= 0:
                continue
            d = 1 if b > 0 else -1
            a = (c[i] / o[i] - 1) * 100
            bi = np.searchsorted(bt, tt)
            row = {"symbol": s, "t": int(tt), "btc %": b, "монета %": a, "оборот 24ч $M": turn[i]}
            for h in H:
                if t[i + h] != tt + h * 60_000:
                    row[f"f{h}"] = np.nan
                else:
                    row[f"f{h}"] = d * (c[i + h] / c[i] - 1) * 100
                row[f"btc f{h}"] = d * (bc[bi + h] / bc[bi] - 1) * 100 if bi + h < len(bc) else np.nan
            rows.append(row); cnt += 1
        print(s, cnt, flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{OUT}/parts/p{k}.csv.gz", index=False)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz"))
    A = A[A["оборот 24ч $M"] > 0]
    A["год"] = pd.to_datetime(A.t, unit="ms").dt.year
    A["догнала"] = A["монета %"] / A["btc %"]
    A["доля"] = pd.cut(A["догнала"], [-1e9, 0, 0.3, 0.7, 1.0, 1e9], labels=["против BTC", "0–30%", "30–70%", "70–100%", ">100%"])
    A["порог BTC"] = pd.cut(A["btc %"].abs(), [0.4, 0.6, 1.0, 100], labels=["0.4–0.6%", "0.6–1%", "≥1%"], right=False)
    A["оборот"] = pd.cut(A["оборот 24ч $M"], [0, 10, 50, 200, 1e9], labels=["<10M", "10–50M", "50–200M", ">200M"])
    L = ["# Запаздывание альтов за BTC", "", __doc__.strip(), "",
         f"Событий BTC: {A.t.nunique()} (2025: {A[A['год'] == 2025].t.nunique()}, 2026: {A[A['год'] == 2026].t.nunique()}); пар событие×монета: {len(A)}.", "",
         "Числа — средний ход монеты в сторону BTC после закрытия минуты, % (ДО комиссии 0,1%).", ""]
    for g in ["доля", "порог BTC", "оборот"]:
        t = A.groupby([g, "год"], observed=True)[[f"f{h}" for h in H] + ["btc f5"]].mean().round(3)
        t["n"] = A.groupby([g, "год"], observed=True).size()
        L += [f"## По «{g}»", "", t.to_markdown(), ""]
    lag = A[A["доля"].isin(["против BTC", "0–30%"])]
    t = lag.groupby(["порог BTC", "оборот", "год"], observed=True)[[f"f{h}" for h in H]].mean().round(3)
    t["n"] = lag.groupby(["порог BTC", "оборот", "год"], observed=True).size()
    L += ["## Отстающие (догнали < 30%): порог BTC × оборот", "", t.to_markdown(), ""]
    # одна сделка на событие: самая отстающая монета с оборотом ≥ $10M
    B = A[A["оборот 24ч $M"] >= 10].sort_values("догнала").groupby("t").head(1)
    t = B.groupby(["порог BTC", "год"], observed=True)[[f"f{h}" for h in H]].mean().round(3)
    t["n"] = B.groupby(["порог BTC", "год"], observed=True).size()
    L += ["## Одна сделка на событие: самая отстающая монета (оборот ≥ $10M)", "", t.to_markdown(), ""]
    os.makedirs(OUT, exist_ok=True)
    open(f"{OUT}/leadlag_summary.md", "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    {"shard": shard, "combine": combine}[os.environ.get("MODE", "shard")]()
