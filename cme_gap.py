"""Гэп CME по биткоину (идея 19.12.2026): «гэпы закрываются».

CME (фьючерс BTC) закрывается в пятницу 16:00 по Чикаго и открывается в воскресенье 17:00 по Чикаго; биткоин торгуется
всё время. Цены CME нет в открытом архиве, поэтому берём цену фьючерса Binance BTCUSDT в эти моменты (разница
CME—Binance почти постоянна внутри недели, гэп от неё не зависит). С 2023 года, часовые свечи.
ГЭП = цена в воскресенье 17:00 / цена в пятницу 16:00 − 1. «ЗАКРЫЛСЯ» — цена до следующей пятницы 16:00 коснулась
пятничной цены. Сколько закрывается в зависимости от размера гэпа и как быстро.
КОНТРОЛЬ: тот же расчёт для «ложного гэпа» — среда 16:00 → четверг 17:00 (такой же разрыв во времени, но CME
торгуется): как часто цена возвращается к уровню суточной давности за то же время. Если доли одинаковые —
никакой «магии гэпа» нет, это обычная болтанка.
СДЕЛКА: в воскресенье 17:00 входим в сторону закрытия гэпа (гэп вверх — шорт), тейк — на пятничной цене,
стоп 2 / 3 / 5%, иначе выход в пятницу 16:00. Комиссия 0,1%. Живых ботов не трогает.
"""
import os
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

os.environ.setdefault("START", "2023-01-01")
from round_break import klines  # noqa: E402

OUT = "results/cme_gap"
CT = ZoneInfo("America/Chicago")
H = 3600_000
FEE = 0.1


def at(k, ts):
    t = int(ts.timestamp() * 1000)
    return k.open.get(t)


def run(k, close_dow, close_h, open_dow, open_h):
    rows = []
    start = pd.Timestamp("2023-01-06", tz=CT)
    end = pd.Timestamp(k.index.max(), unit="ms", tz="UTC").tz_convert(CT)
    d = start
    while d < end - pd.Timedelta(days=8):
        c_ts = (d + pd.Timedelta(days=(close_dow - d.weekday()) % 7)).normalize().replace(hour=close_h)
        o_ts = (c_ts + pd.Timedelta(days=(open_dow - close_dow) % 7)).normalize().replace(hour=open_h)
        e_ts = (o_ts + pd.Timedelta(days=(close_dow - open_dow) % 7 or 7)).normalize().replace(hour=close_h)
        d += pd.Timedelta(days=7)
        pc, po = at(k, c_ts), at(k, o_ts)
        if pc is None or po is None:
            continue
        gap = (po / pc - 1) * 100
        t0, t1 = int(o_ts.timestamp() * 1000), int(e_ts.timestamp() * 1000)
        w = k.loc[t0:t1 - H]
        if len(w) < 24:
            continue
        hit = w[w.low <= pc] if gap > 0 else w[w.high >= pc]
        r = {"пятница": c_ts.strftime("%Y-%m-%d"), "год": c_ts.year, "гэп %": round(gap, 2),
             "закрылся": len(hit) > 0, "часов до закрытия": round((hit.index[0] - t0) / H) if len(hit) else None}
        sgn = -1 if gap > 0 else 1
        for st in (2, 3, 5):
            res = None
            for t, row in w.iterrows():
                bad = row.high >= po * (1 + st / 100) if sgn < 0 else row.low <= po * (1 - st / 100)
                good = row.low <= pc if sgn < 0 else row.high >= pc
                if bad:
                    res = -st
                    break
                if good:
                    res = abs(gap) / (1 + gap / 100) if sgn < 0 else (pc / po - 1) * 100
                    break
            if res is None:
                res = sgn * (w.close.iloc[-1] / po - 1) * 100
            r[f"сделка стоп {st}"] = round(res - FEE, 3)
        rows.append(r)
    return pd.DataFrame(rows)


def main():
    os.makedirs(OUT, exist_ok=True)
    k = klines("BTCUSDT", "1h").set_index("open_time")
    g = run(k, 4, 16, 6, 17)        # пятница 16:00 → воскресенье 17:00
    c = run(k, 2, 16, 3, 17)        # контроль: среда 16:00 → четверг 17:00
    g.to_csv(f"{OUT}/gaps.csv", index=False)
    c.to_csv(f"{OUT}/control.csv", index=False)
    bins = [0, 0.5, 1, 2, 4, 100]

    def tab(d):
        d = d.assign(размер=pd.cut(d["гэп %"].abs(), bins))
        cols = [x for x in d.columns if x.startswith("сделка")]
        return d.groupby("размер", observed=True).agg(
            недель=("гэп %", "size"), закрылось=("закрылся", "mean"),
            часов_медиана=("часов до закрытия", "median"), **{x: (x, "mean") for x in cols}).round(2)
    L = ["# Гэп CME по биткоину", "", __doc__.strip(), "",
         f"Недель: {len(g)}; закрылось {g['закрылся'].mean():.0%} (контроль: {c['закрылся'].mean():.0%})", "",
         "## Гэп (пятница → воскресенье)", "", tab(g).to_markdown(), "",
         "## Контроль (среда → четверг, CME торгуется)", "", tab(c).to_markdown(), "",
         "## Сделка по годам (средний % на сделку)", "",
         g.groupby("год")[[x for x in g.columns if x.startswith("сделка")]].agg(["mean", "count"]).round(2).to_markdown(), "",
         "## Только гэпы ≥ 1%: сделка по годам", "",
         g[g["гэп %"].abs() >= 1].groupby("год")[[x for x in g.columns if x.startswith("сделка")]].mean().round(2).to_markdown()]
    open(f"{OUT}/cme_gap_summary.md", "w").write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
