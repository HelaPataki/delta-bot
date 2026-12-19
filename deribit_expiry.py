"""Экспирация опционов Deribit и цена BTC / ETH / SOL (идея 19.12.2026).

Опционы Deribit (крупнейший рынок опционов на BTC и ETH) экспирируются каждую пятницу в 08:00 UTC (11:00 / 10:00
по Киеву). Месячные — последняя пятница месяца, квартальные — последняя пятница марта, июня, сентября, декабря
(самые крупные). Истории открытого интереса по страйкам в открытом доступе нет («макс. боль» на истории не
посчитать), поэтому смотрим на поведение цены (фьючерсы Binance, 5-мин свечи, с 2023 года):
  «ПРИЖИМАНИЕ»: волатильность за 4 ч до 08:00 (сумма |5-мин ходов|) и размах — против того же окна в четверг
    и в другие дни (контроль);
  «ВЫСВОБОЖДЕНИЕ»: размах и |ход| за 4 ч и 24 ч после 08:00 — против контроля;
  НАПРАВЛЕНИЕ: ход 00→08 и 08→16, есть ли разворот после экспирации;
  СДЕЛКА «по первому часу после экспирации»: если 08:00→09:00 ушло больше чем на 0,5% — вход по ходу на 09:00,
    выход 16:00 / через 24 ч; и «против». Комиссия 0,1%.
Разбивка: недельная / месячная / квартальная. Контроль — четверги (то же время). Живых ботов не трогает.
"""
import os
from datetime import date

import numpy as np
import pandas as pd

os.environ.setdefault("START", "2023-01-01")
from round_break import klines  # noqa: E402

OUT = "results/deribit_expiry"
M5, H = 300_000, 3600_000
FEE = 0.1


def kind(d):
    if d.weekday() != 4:
        return "четверг (контроль)"
    nxt = d + pd.Timedelta(days=7)
    if nxt.month != d.month:
        return "квартальная" if d.month in (3, 6, 9, 12) else "месячная"
    return "недельная"


def day_rows(k, sym):
    k = k.set_index("open_time")
    o, h, l, c = k.open, k.high, k.low, k.close
    rows = []
    d = pd.Timestamp("2023-01-05")
    end = pd.Timestamp(k.index.max(), unit="ms") - pd.Timedelta(days=2)
    while d < end:
        for day in (d, d + pd.Timedelta(days=1)):            # четверг и пятница
            T = int((day + pd.Timedelta(hours=8)).timestamp() * 1000)
            need = [T - 8 * H, T - 4 * H, T, T + H, T + 4 * H, T + 8 * H, T + 24 * H]
            if any(x not in o.index for x in need):
                continue
            pre = k.loc[T - 4 * H:T - M5]
            post4 = k.loc[T:T + 4 * H - M5]
            post24 = k.loc[T:T + 24 * H - M5]
            r = {"монета": sym, "дата": day.strftime("%Y-%m-%d"), "год": day.year, "тип": kind(day),
                 "вол 4ч до %": (pre.close.pct_change().abs().sum()) * 100,
                 "размах 4ч до %": (pre.high.max() / pre.low.min() - 1) * 100,
                 "размах 4ч после %": (post4.high.max() / post4.low.min() - 1) * 100,
                 "размах 24ч после %": (post24.high.max() / post24.low.min() - 1) * 100,
                 "ход 00→08 %": (o[T] / o[T - 8 * H] - 1) * 100, "ход 08→16 %": (o[T + 8 * H] / o[T] - 1) * 100,
                 "ход 08→09 %": (o[T + H] / o[T] - 1) * 100}
            m = r["ход 08→09 %"]
            if abs(m) >= 0.5:
                sg = 1 if m > 0 else -1
                r["по первому часу до 16 %"] = sg * (o[T + 8 * H] / o[T + H] - 1) * 100 - FEE
                r["по первому часу 24ч %"] = sg * (o[T + 24 * H] / o[T + H] - 1) * 100 - FEE
                r["против первого часа до 16 %"] = -sg * (o[T + 8 * H] / o[T + H] - 1) * 100 - FEE
            rows.append(r)
        d += pd.Timedelta(days=7)
    return pd.DataFrame(rows)


def cell(x):
    x = x.dropna()
    return f"{x.mean():+.2f} / {x.median():+.2f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"


def main():
    os.makedirs(OUT, exist_ok=True)
    d = pd.concat([day_rows(klines(s, "5m"), s) for s in ("BTCUSDT", "ETHUSDT", "SOLUSDT")])
    d.to_csv(f"{OUT}/rows.csv", index=False)
    order = ["четверг (контроль)", "недельная", "месячная", "квартальная"]
    L = ["# Экспирация опционов Deribit", "", __doc__.strip(), "",
         "Волатильность и размах — медиана; ходы и сделки — среднее / медиана (доля > 0, n), %.", ""]
    for sym, g in d.groupby("монета"):
        vol = g.groupby("тип")[["вол 4ч до %", "размах 4ч до %", "размах 4ч после %", "размах 24ч после %"]].median().reindex(order)
        vol["дней"] = g.groupby("тип").size().reindex(order)
        L += [f"## {sym}: волатильность (медиана)", "", vol.round(2).to_markdown(), ""]
        cols = ["ход 00→08 %", "ход 08→16 %", "по первому часу до 16 %", "по первому часу 24ч %", "против первого часа до 16 %"]
        t = pd.DataFrame({tp: {c: cell(x[c]) for c in cols} for tp, x in g.groupby("тип")}).reindex(columns=order)
        L += [f"### {sym}: направление и сделки", "", t.to_markdown(), ""]
        # разворот: корреляция хода до и после экспирации
        cr = {tp: round(x["ход 00→08 %"].corr(x["ход 08→16 %"]), 2) for tp, x in g.groupby("тип")}
        L += [f"Связь хода до и после 08:00 (корреляция; минус = разворот): {cr}", ""]
    big = d[d["тип"].isin(["месячная", "квартальная"])]
    L += ["## Месячные+квартальные: «по первому часу до 16» по годам", "",
          big.groupby(["год", "монета"])["по первому часу до 16 %"].apply(cell).unstack().to_markdown(), ""]
    open(f"{OUT}/deribit_summary.md", "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
