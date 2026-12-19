"""Корейская премия по отдельной монете: Upbit (KRW) против фьючерса Binance (идея 19.12.2026).

ДАННЫЕ: часовые свечи Upbit KRW-<монета> (открытое API; только монеты, что торгуются сейчас) и часовые свечи
  USDT-фьючерса Binance, с 2023 года.
ПРЕМИЯ монеты в час t = (цена Upbit в вонах / курс) / цена Binance − 1, где «курс» — медиана того же отношения
  по всем монетам в этот час (то есть премия ОТНОСИТЕЛЬНО общего корейского курса; общий «кимчи» вычитается).
СИГНАЛ: премия ≥ +5 / +10 / +20% (или ≤ −5 / −10%), а за предыдущие 24 ч она хоть раз была в пределах ±2%
  («свежий» разрыв), оборот на Upbit за этот час ≥ 300 млн вон. Одна монета — не чаще раза в 3 дня.
ЧТО ДАЛЬШЕ (вход — открытие следующего часа): ход Binance и Upbit (в долларах) за 4 / 24 / 72 ч, премия через
  4 / 24 / 72 ч; шорт Binance при премии (лонг — при скидке) на 24 / 72 ч, стопы без / 25%, комиссия 0,1%.
Режимы: шарды SHARD/NSHARDS (скачать данные), MODE=combine (сводка). Живых ботов не трогает.
"""
import os
import time

import numpy as np
import pandas as pd
import requests

os.environ.setdefault("START", "2023-01-01")
import history as Hst  # noqa: E402
from round_break import klines  # noqa: E402

DIR = "results/kimchi"
UP = "https://api.upbit.com/v1"
H = 3600_000
SINCE = pd.Timestamp("2023-01-01", tz="UTC")
FEE = 0.1


def up(path, **p):
    for i in range(8):
        try:
            r = requests.get(UP + path, params=p, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
            if r.status_code == 200:
                time.sleep(0.12)
                return r.json()
            if r.status_code == 429:
                time.sleep(1 + 2 * i)
                continue
            return None
        except requests.RequestException:
            time.sleep(2 + 2 * i)
    return None


def upbit_hours(market):
    out, to = [], None
    while True:
        p = {"market": market, "count": 200}
        if to:
            p["to"] = to
        j = up("/candles/minutes/60", **p)
        if not j:
            break
        out += [(int(pd.Timestamp(x["candle_date_time_utc"], tz="UTC").timestamp() * 1000), x["trade_price"],
                 x["candle_acc_trade_price"]) for x in j]
        first = pd.Timestamp(j[-1]["candle_date_time_utc"], tz="UTC")
        if len(j) < 200 or first <= SINCE:
            break
        to = j[-1]["candle_date_time_utc"].replace("T", " ")
    if not out:
        return None
    d = pd.DataFrame(out, columns=["t", "up", "upv"]).drop_duplicates("t").sort_values("t")
    return d[d.t >= SINCE.timestamp() * 1000]


def shard():
    k, n = int(os.environ["SHARD"]), int(os.environ["NSHARDS"])
    perps = set(Hst.list_symbols())
    mk = [m["market"] for m in up("/market/all") or [] if m["market"].startswith("KRW-")]
    pairs = []
    for m in sorted(mk):
        b = m[4:]
        for s, mult in ((b + "USDT", 1), ("1000" + b + "USDT", 1000)):
            if s in perps:
                pairs.append((m, s, mult))
                break
    pairs = pairs[k::n]
    print("пар в шарде:", len(pairs), flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    fr = []
    for m, s, mult in pairs:
        u = upbit_hours(m)
        b = klines(s, "1h")
        if u is None or b is None:
            continue
        b = b[["open_time", "open", "high", "low", "close"]].rename(columns={"open_time": "t"})
        b[["open", "high", "low", "close"]] /= mult
        x = u.merge(b, on="t", how="inner")
        x["монета"] = s
        fr.append(x)
        print(m, s, len(x), flush=True)
    if fr:
        pd.concat(fr).to_csv(f"{DIR}/parts/data{k}.csv.gz", index=False)


def combine():
    d = pd.concat([pd.read_csv(os.path.join(f"{DIR}/parts", f)) for f in os.listdir(f"{DIR}/parts")], ignore_index=True)
    d["ratio"] = d.up / d.close
    fx = d.groupby("t").ratio.median().rename("fx")
    cnt = d.groupby("t").size()
    fx = fx[cnt >= 20]
    d = d.join(fx, on="t").dropna(subset=["fx"])
    d["prem"] = (d.ratio / d.fx - 1) * 100
    d["upusd"] = d.up / d.fx
    out = []
    for s, g in d.groupby("монета"):
        g = g.sort_values("t").set_index("t")
        idx = g.index.to_numpy()
        prem, upv = g.prem.to_numpy(), g.upv.to_numpy()
        last_ev = -10**15
        for i in range(24, len(g) - 1):
            p = prem[i]
            if abs(p) < 5 or upv[i] < 3e8 or idx[i] - last_ev < 72 * H:
                continue
            if idx[i] - idx[i - 24] > 30 * H or not (np.abs(prem[i - 24:i]) <= 2).any():
                continue
            last_ev = idx[i]
            te = idx[i] + H
            if te not in g.index:
                continue
            p0, u0 = g.open[te] if "open" in g else g.close[te], g.upusd[idx[i]]
            r = {"монета": s, "t": int(idx[i]), "год": pd.to_datetime(idx[i], unit="ms").year, "премия %": round(p, 2),
                 "оборот Upbit, млн вон": round(upv[i] / 1e6)}
            for hh in (4, 24, 72):
                tt = idx[i] + hh * H
                if tt in g.index:
                    r[f"Binance {hh}ч %"] = round((g.close[tt] / g.close[idx[i]] - 1) * 100, 2)
                    r[f"Upbit {hh}ч %"] = round((g.upusd[tt] / u0 - 1) * 100, 2)
                    r[f"премия через {hh}ч"] = round(g.prem[tt], 2)
            sgn = -1 if p > 0 else 1                       # премия → шорт Binance; скидка → лонг
            for hh in (24, 72):
                w = g.loc[te:te + (hh - 1) * H]
                if len(w) < hh * 0.9:
                    continue
                for st in (0, 25):
                    res = None
                    if st:
                        bad = (w.high >= p0 * (1 + st / 100)) if sgn < 0 else (w.low <= p0 * (1 - st / 100))
                        if bad.any():
                            res = -st
                    if res is None:
                        res = sgn * (w.close.iloc[-1] / p0 - 1) * 100
                    r[f"сделка {hh}ч {'стоп 25' if st else 'без стопа'}"] = round(res - FEE, 2)
            out.append(r)
    e = pd.DataFrame(out)
    e.to_csv(f"{DIR}/events.csv.gz", index=False)

    def cell(x):
        x = x.dropna()
        return f"{x.mean():+.1f} / {x.median():+.1f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"
    L = ["# Корейская премия по монете", "", __doc__.strip(), "",
         f"Монет: {d['монета'].nunique()}, часов: {d.t.nunique()}; событий: {len(e)}", "",
         "Ячейки: среднее / медиана (доля в плюсе, n). «сделка» — шорт Binance при премии, лонг при скидке, в %.", ""]
    bins = [("скидка ≤ −10%", e["премия %"] <= -10), ("скидка −10…−5%", (e["премия %"] > -10) & (e["премия %"] <= -5)),
            ("премия +5…+10%", (e["премия %"] >= 5) & (e["премия %"] < 10)),
            ("премия +10…+20%", (e["премия %"] >= 10) & (e["премия %"] < 20)), ("премия ≥ +20%", e["премия %"] >= 20)]
    cols = [c for c in e.columns if c.startswith(("Binance", "Upbit", "премия через", "сделка"))]
    tab = []
    for name, m in bins:
        row = {"группа": name}
        for c in cols:
            row[c] = cell(e[m][c])
        tab.append(row)
    L += ["## Все годы", "", pd.DataFrame(tab).set_index("группа").T.to_markdown(), ""]
    for c in ("сделка 24ч без стопа", "сделка 72ч стоп 25"):
        t = []
        for name, m in bins:
            row = {"группа": name}
            for y, g in e[m].groupby("год"):
                row[str(y)] = cell(g[c])
            t.append(row)
        L += [f"## По годам: {c}", "", pd.DataFrame(t).to_markdown(index=False), ""]
    open(f"{DIR}/kimchi_summary.md", "w").write("\n".join(L))
    print("\n".join(L)[:9000])


if __name__ == "__main__":
    combine() if os.environ.get("MODE") == "combine" else shard()
