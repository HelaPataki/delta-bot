"""
Время суток и дни недели (идея 07.12.2026). Все USDT-фьючерсы Binance, 2023 – ноябрь 2026, 1h-свечи.

ВОПРОС: есть ли часы (по Киеву) или дни недели, когда альты устойчиво растут или падают?
«РЫНОК» = средняя монета: среднее изменение цены за час по всем монетам с оборотом за прошлые сутки ≥ $5M
  (каждая монета с равным весом). Отдельно — BTC.
ЧТО ПОКАЗЫВАЕМ:
  1) средний ход за каждый час суток (Киев) по годам — устойчивость по годам важнее величины;
  2) средний ход за день недели (сутки по Киеву 00:00–24:00), по годам;
  3) «окна»: держать среднюю монету от часа X N часов (N = 1…12), лонг или шорт. Лучшие окна ВЫБИРАЕМ на 2023–2024,
     ПРОВЕРЯЕМ на 2025–2026 (вне выборки). Комиссия 0,1% на сделку.
Это проверка «календарного» эффекта: каждое окно — одна сделка в день на средней монете.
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
import supertrend as ST
import tradfi
import vp_break as VB

OUT = "results/timeofday"
D0 = dt.date(2023, 1, 1)
FEE = 0.1
IS_YEARS, OOS_YEARS = (2023, 2024), (2025, 2026)


def coin(sym):
    months = list(Hst.months(D0, dt.datetime.now(dt.timezone.utc).date()))
    k = VB.monthly(sym, "1h", months)
    if k is None or len(k) < 48:
        return None
    t = k.open_time.to_numpy().astype("int64")
    o, c, qv = (k[x].to_numpy(float) for x in ("open", "close", "quote_volume"))
    turn = pd.Series(qv).rolling(24).sum().shift(1).to_numpy()
    r = (c / o - 1) * 100
    ok = (turn >= 5e6) & np.isfinite(r) & (np.abs(r) < 50)
    return pd.DataFrame({"t": t[ok], "r": r[ok]})


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and not s.startswith(ST.STABLE)][k_::n_]
    acc, btc = None, None

    def work(s):
        try:
            return s, coin(s)
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
            return s, None

    with ThreadPoolExecutor(4) as ex:
        for n, (s, d) in enumerate(ex.map(work, syms)):
            if d is None or d.empty:
                continue
            if s == "BTCUSDT":
                btc = d
            g = d.groupby("t").r.agg(["sum", "count"])
            acc = g if acc is None else acc.add(g, fill_value=0)
            if n % 20 == 0:
                print(f"{n}/{len(syms)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    if acc is None:
        acc = pd.DataFrame(columns=["sum", "count"], index=pd.Index([], name="t"))
    acc.reset_index().to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)
    if btc is not None:
        btc.to_csv(f"{OUT}/parts/btc.csv.gz", index=False)


def combine():
    acc = None
    for f in glob.glob(f"{OUT}/parts/p*.csv.gz"):
        g = pd.read_csv(f).set_index("t")
        acc = g if acc is None else acc.add(g, fill_value=0)
    M = (acc["sum"] / acc["count"]).rename("alt").to_frame()
    M["монет"] = acc["count"]
    b = pd.read_csv(f"{OUT}/parts/btc.csv.gz").set_index("t").r.rename("btc")
    M = M.join(b, how="left").sort_index()
    M = M[M["монет"] >= 20]
    ts = pd.to_datetime(M.index, unit="ms", utc=True).tz_convert(Hst.KYIV)
    M["час"], M["день"], M["год"] = ts.hour, ts.dayofweek, ts.year
    M["дата"] = ts.date
    out = ["# Время суток и дни недели", "", __doc__.strip(), "", f"Часов в данных: {len(M)}, в среднем монет в часе: {M['монет'].mean():.0f}.", ""]
    years = sorted(M["год"].unique())
    rows = []
    for hr in range(24):
        x = M[M["час"] == hr]
        r = {"час (Киев)": f"{hr:02d}:00"}
        for y in years:
            r[f"альты {y}"] = round(x[x["год"] == y]["alt"].mean(), 3)
        r["альты все"] = round(x["alt"].mean(), 3)
        se = x["alt"].std() / np.sqrt(len(x))
        r["t-стат"] = round(x["alt"].mean() / se, 1) if se > 0 else np.nan
        r["одного знака все годы"] = "да" if (np.sign([x[x["год"] == y]["alt"].mean() for y in years]) ==
                                             np.sign(x["alt"].mean())).all() else ""
        r["BTC все"] = round(x["btc"].mean(), 3)
        rows.append(r)
    out += ["## 1. Средний ход за час, % (средняя монета)", "", "t-стат по модулю ≥ 3 — эффект вряд ли случаен.", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]
    D = M.groupby("дата").agg(alt=("alt", "sum"), btc=("btc", "sum"), день=("день", "first"), год=("год", "first"))
    names = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
    rows = []
    for d in range(7):
        x = D[D["день"] == d]
        r = {"день": names[d]}
        for y in years:
            r[f"альты {y}"] = round(x[x["год"] == y]["alt"].mean(), 2)
        r["альты все"] = round(x["alt"].mean(), 2)
        se = x["alt"].std() / np.sqrt(len(x))
        r["t-стат"] = round(x["alt"].mean() / se, 1) if se > 0 else np.nan
        r["BTC все"] = round(x["btc"].mean(), 2)
        rows.append(r)
    out += ["## 2. Средний ход за день (сутки по Киеву), %", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    # окна: сумма часовых ходов средней монеты с часа h0 по h0+N-1 в один день
    M = M.reset_index()
    W = []
    for h0 in range(24):
        for N in range(1, 13):
            hours = [(h0 + i) % 24 for i in range(N)]
            x = M[M["час"].isin(hours)].copy()
            # день окна = дата старта; окна через полночь относим к дате старта
            start = pd.to_datetime(x["t"], unit="ms", utc=True).dt.tz_convert(Hst.KYIV)
            shift = (x["час"] < h0).astype(int)
            x["d0"] = (start - pd.to_timedelta(shift, unit="D")).dt.date
            s = x.groupby("d0").agg(r=("alt", "sum"), n=("alt", "size"), год=("год", "first"))
            s = s[s.n == N]
            for side in (1, -1):
                v = side * s.r - FEE
                rec = {"старт": f"{h0:02d}:00", "часов": N, "сторона": "лонг" if side > 0 else "шорт"}
                for y in years:
                    rec[str(y)] = v[s["год"] == y].mean()
                rec["IS"] = v[s["год"].isin(IS_YEARS)].mean()
                rec["OOS"] = v[s["год"].isin(OOS_YEARS)].mean()
                rec["IS в плюсе"] = (v[s["год"].isin(IS_YEARS)] > 0).mean() * 100
                rec["OOS в плюсе"] = (v[s["год"].isin(OOS_YEARS)] > 0).mean() * 100
                W.append(rec)
    W = pd.DataFrame(W)
    top = W.sort_values("IS", ascending=False).head(15).round(2)
    out += ["## 3. Лучшие окна по 2023–2024 и как они прошли 2025–2026", "",
            "Итог — средний % на сделку (1 сделка в день, средняя монета, комиссия 0,1%).", "",
            top.to_markdown(index=False), "",
            f"Окон с плюсом и в IS, и в OOS: {int(((W.IS > 0) & (W.OOS > 0)).sum())} из {len(W)}; "
            f"с плюсом во всех 4 годах: {int((W[[str(y) for y in years]] > 0).all(axis=1).sum())}.", ""]
    allp = W[(W[[str(y) for y in years]] > 0).all(axis=1)].sort_values("OOS", ascending=False).head(15).round(2)
    if len(allp):
        out += ["## 4. Окна с плюсом в каждом году", "", allp.to_markdown(index=False), ""]
    os.makedirs(OUT, exist_ok=True)
    M.to_csv(f"{OUT}/timeofday_market.csv.gz", index=False)
    W.to_csv(f"{OUT}/timeofday_windows.csv.gz", index=False)
    with open(f"{OUT}/timeofday_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"combine": combine}.get(os.environ.get("MODE"), shard)()
