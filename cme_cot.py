"""CME: отчёты COT (как стоят фонды) и базис фьючерса CME — влияют ли на биткоин и эфир (19.12.2026).

1. COT (CFTC, отчёт Traders in Financial Futures, только фьючерсы): каждую неделю — позиции на вторник, публикация
   в пятницу 15:30 по Нью-Йорку. Контракты CME: Bitcoin (133741) и Ether (146021). Признаки:
   чистая позиция фондов с плечом (Leveraged Funds: лонг − шорт) и управляющих активами (Asset Managers)
   в % от открытого интереса и её отклонение от среднего за 52 недели (z); изменение за неделю.
   Что дальше: ход BTC/ETH (фьючерс Binance) от публикации (сб 00:00 по Киеву, ближайший день) за 1 / 2 / 4 недели —
   по пятёркам признака (от «самый шорт» до «самый лонг»).
2. БАЗИС CME: ближайший фьючерс CME (Yahoo Finance BTC=F, ETH=F, дневное закрытие) к цене Binance в тот же момент,
   в % годовых (до экспирации — последней пятницы месяца; дни ближе 7 к экспирации пропускаем).
   Что дальше: ход за 7 / 30 дней по уровням базиса и после резкого падения базиса за неделю.
Живых ботов не трогает.
"""
import os

import numpy as np
import pandas as pd
import requests

os.environ.setdefault("START", "2019-09-01")
import datetime as dt  # noqa: E402
from zoneinfo import ZoneInfo  # noqa: E402

import round_break as RB  # noqa: E402
from round_break import klines  # noqa: E402

RB.START = dt.date(2019, 9, 1)          # round_break сам по себе с 2023 года

OUT = "results/cme_cot"
UA = {"User-Agent": "Mozilla/5.0"}
CODES = {"BTCUSDT": "133741", "ETHUSDT": "146021"}
YH = {"BTCUSDT": "BTC=F", "ETHUSDT": "ETH=F"}


def cot(code):
    r = requests.get("https://publicreporting.cftc.gov/resource/gpe5-46if.json",
                     params={"cftc_contract_market_code": code, "$limit": 5000, "$order": "report_date_as_yyyy_mm_dd"},
                     headers=UA, timeout=60)
    r.raise_for_status()
    d = pd.DataFrame(r.json())
    num = ["open_interest_all", "lev_money_positions_long", "lev_money_positions_short",
           "asset_mgr_positions_long", "asset_mgr_positions_short"]
    for c in num:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d["дата"] = pd.to_datetime(d["report_date_as_yyyy_mm_dd"]).dt.tz_localize(None)
    d["фонды с плечом, нетто % OI"] = (d.lev_money_positions_long - d.lev_money_positions_short) / d.open_interest_all * 100
    d["управляющие, нетто % OI"] = (d.asset_mgr_positions_long - d.asset_mgr_positions_short) / d.open_interest_all * 100
    for c in ("фонды с плечом, нетто % OI", "управляющие, нетто % OI"):
        m, s = d[c].rolling(52, min_periods=26).mean(), d[c].rolling(52, min_periods=26).std()
        d[c.split(",")[0] + " z"] = (d[c] - m) / s
        d[c.split(",")[0] + " за неделю"] = d[c].diff()
    return d


def yahoo(t):
    r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{t}",
                     params={"period1": 1546300800, "period2": 4102444800, "interval": "1d"}, headers=UA, timeout=60)
    r.raise_for_status()
    j = r.json()["chart"]["result"][0]
    return pd.DataFrame({"t": pd.to_datetime(j["timestamp"], unit="s"), "F": j["indicators"]["quote"][0]["close"]}).dropna()


def last_friday(ts):
    nxt = (ts + pd.offsets.MonthBegin(1)).normalize()
    d = nxt - pd.Timedelta(days=1)
    while d.weekday() != 4:
        d -= pd.Timedelta(days=1)
    return d


def cell(x):
    x = x.dropna()
    return f"{x.mean():+.2f} / {x.median():+.2f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"


def main():
    os.makedirs(OUT, exist_ok=True)
    L = ["# CME: COT и базис", "", __doc__.strip(), "", "Ячейки: среднее / медиана (доля > 0, n), ход цены в %.", ""]
    for sym in ("BTCUSDT", "ETHUSDT"):
        k = klines(sym, "1h")
        k["t"] = pd.to_datetime(k.open_time, unit="ms")
        px = k.set_index("t").open
        # ---------- COT ----------
        try:
            d = cot(CODES[sym])
            pub = d["дата"] + pd.Timedelta(days=3, hours=22)        # вт → пт 22:00 UTC (≈ после 15:30 Нью-Йорка)
            p0 = px.reindex(pub, method="bfill").to_numpy()
            for w in (1, 2, 4):
                pw = px.reindex(pub + pd.Timedelta(weeks=w), method="bfill").to_numpy()
                d[f"{w} нед %"] = (pw / p0 - 1) * 100
            d.to_csv(f"{OUT}/cot_{sym}.csv", index=False)
            L += [f"## COT · {sym}: недель {len(d)} ({d['дата'].min():%Y-%m} — {d['дата'].max():%Y-%m})", ""]
            for c in ("фонды с плечом z", "управляющие z", "фонды с плечом за неделю"):
                g = d.dropna(subset=[c])
                q = pd.qcut(g[c], 5, labels=["1 (самый шорт / минус)", "2", "3", "4", "5 (самый лонг / плюс)"])
                t = pd.DataFrame({str(b): {f"{w} нед %": cell(x[f"{w} нед %"]) for w in (1, 2, 4)}
                                  for b, x in g.groupby(q, observed=True)})
                L += [f"### {c}", "", t.to_markdown(), ""]
            g = d.dropna(subset=["фонды с плечом z"])
            g = g.assign(год=g["дата"].dt.year)
            L += ["Фонды с плечом: экстремумы z (≤ −1,5 / ≥ +1,5), ход за 2 недели по годам", "",
                  pd.DataFrame({"z ≤ −1,5": g[g["фонды с плечом z"] <= -1.5].groupby("год")["2 нед %"].apply(cell),
                                "z ≥ +1,5": g[g["фонды с плечом z"] >= 1.5].groupby("год")["2 нед %"].apply(cell)}).to_markdown(), ""]
        except Exception as e:  # noqa: BLE001
            L += [f"## COT · {sym}: не удалось получить ({e})", ""]
        # ---------- базис ----------
        try:
            y = yahoo(YH[sym])
            # Yahoo ставит дневной бар на начало торгового дня; цена закрытия — расчёт CME в 16:00 по Чикаго
            ct = ZoneInfo("America/Chicago")
            y["t"] = [pd.Timestamp(t.date(), tz=ct).replace(hour=16).tz_convert("UTC").tz_localize(None) for t in y.t]
            y["S"] = px.reindex(y.t, method="ffill").to_numpy()
            y = y.dropna()
            y["дней до экспирации"] = [(last_friday(t) - t.normalize()).days for t in y.t]
            y = y[y["дней до экспирации"] >= 7].copy()
            y["базис % годовых"] = (y.F / y.S - 1) * 365 / y["дней до экспирации"] * 100
            y = y.set_index("t")
            for w in (7, 30):
                y[f"{w}д %"] = (px.reindex(y.index + pd.Timedelta(days=w), method="bfill").to_numpy() / y.S - 1) * 100
            y["базис за неделю"] = y["базис % годовых"] - y["базис % годовых"].shift(5)
            y.to_csv(f"{OUT}/basis_{sym}.csv")
            L += [f"## Базис CME · {sym}: дней {len(y)} ({y.index.min():%Y-%m} — {y.index.max():%Y-%m}), "
                  f"медиана {y['базис % годовых'].median():.1f}% годовых", ""]
            b = pd.cut(y["базис % годовых"], [-100, 0, 5, 10, 15, 20, 1000])
            L += ["### По уровню базиса", "", pd.DataFrame({str(k_): {c: cell(x[c]) for c in ("7д %", "30д %")} | {"дней": len(x)}
                                                           for k_, x in y.groupby(b, observed=True)}).to_markdown(), ""]
            b2 = pd.cut(y["базис за неделю"], [-1000, -5, -2, 2, 5, 1000])
            L += ["### По изменению базиса за неделю (п.п. годовых)", "",
                  pd.DataFrame({str(k_): {c: cell(x[c]) for c in ("7д %", "30д %")} | {"дней": len(x)}
                                for k_, x in y.groupby(b2, observed=True)}).to_markdown(), ""]
            yy = y.assign(год=y.index.year)
            L += ["### Базис ≥ 15% годовых: ход за 30 дней по годам", "",
                  yy[yy["базис % годовых"] >= 15].groupby("год")["30д %"].apply(cell).to_markdown(), ""]
        except Exception as e:  # noqa: BLE001
            L += [f"## Базис · {sym}: не удалось получить ({e})", ""]
    open(f"{OUT}/cme_cot_summary.md", "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
