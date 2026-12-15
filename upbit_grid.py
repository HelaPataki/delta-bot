"""Upbit-шорт: сетка стоп × тейк × срок × безубыток (15.12.2026).

Шорт фьючерса Binance с открытия часа T+1 ч (T — старт KRW-торгов на Upbit). Часовые свечи; если стоп и тейк
задеты в одной свече — считаем стоп. Безубыток: после хода −8% в нашу сторону стоп переносится на вход (со следующей
свечи). Фандинг из архива за фактическое время сделки, комиссия 0,1%. Для каждого варианта сохраняем итог и время
выхода (нужно для общей симуляции слотов). Живых ботов не трогает.
"""
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

os.environ.setdefault("START", "2022-06-01")
from spot_listing import load_window  # noqa: E402
from spot_listing2 import funding  # noqa: E402

OUT = "results/upbit_listing"
H, D, FEE = 3600_000, 86_400_000, 0.1
STOPS, TAKES, HOLDS, BES = (15, 20, 25, 30, 40), (0, 10, 15, 20, 30), (3, 7, 14), (0, 8)


def trade(k, te, stop, take, hold, be):
    w = k.loc[te:te + hold * D - H]
    if len(w) < hold * 24 * 0.9:
        return None, None
    p0 = k.open[te]
    sl = p0 * (1 + stop / 100)
    moved = False
    for t, row in w.iterrows():
        if row.high >= sl:
            return (1 - sl / p0) * 100 - FEE, t + H
        if take and row.low <= p0 * (1 - take / 100):
            return take - FEE, t + H
        if be and not moved and row.low <= p0 * (1 - be / 100):
            sl, moved = p0, True
    ex = k.open.get(te + hold * D, w.close.iloc[-1])
    return (1 - ex / p0) * 100 - FEE, te + hold * D


def main():
    ev = pd.read_csv(f"{OUT}/upbit_starts.csv").to_dict("records")

    def fetch(e):
        try:
            return load_window(e["монета"], e["T"] - D, e["T"] + 16 * D), funding(e["монета"], e["T"], e["T"] + 16 * D)
        except Exception as ex:  # noqa: BLE001
            print(e["монета"], ex)
            return None, None
    with ThreadPoolExecutor(8) as ex:
        data = list(ex.map(fetch, ev))
    rows = []
    for e, (k, f) in zip(ev, data):
        if k is None or k.empty or k.open_time.min() > e["T"] - D:
            continue
        k = k.set_index("open_time")
        te = e["T"] + H
        if te not in k.index:
            continue
        r = {"монета": e["монета"], "год": pd.to_datetime(e["T"], unit="ms").year, "вход": te}
        for s in STOPS:
            for tk in TAKES:
                for h in HOLDS:
                    for be in BES:
                        v, tx = trade(k, te, s, tk, h, be)
                        if v is None:
                            continue
                        if f is not None:
                            v += f[(f.t >= te) & (f.t < tx)].r.sum() * 100
                        name = f"с{s} т{tk} {h}д{' бу8' if be else ''}"
                        r[name] = round(v, 2)
                        r[name + " выход"] = int(tx)
        rows.append(r)
    d = pd.DataFrame(rows)
    d.to_csv(f"{OUT}/upbit_grid.csv.gz", index=False)
    var = [c for c in d.columns if c.startswith("с") and not c.endswith("выход")]
    tab = []
    for c in var:
        a, b = d[c].dropna(), d[d["год"] == 2026][c].dropna()
        held = ((d[c + " выход"] - d["вход"]) / D).mean()
        tab.append({"вариант": c, "все: среднее": round(a.mean(), 2), "все: медиана": round(a.median(), 2),
                    "все: в плюсе": round((a > 0).mean(), 2), "2026: среднее": round(b.mean(), 2),
                    "2026: в плюсе": round((b > 0).mean(), 2), "дней в сделке": round(held, 1),
                    "% в день (2026)": round(b.mean() / held, 2)})
    t = pd.DataFrame(tab).sort_values("2026: среднее", ascending=False)
    md = [__doc__, f"\nСобытий: {len(d)} (2026: {(d['год'] == 2026).sum()})\n",
          "## Топ-25 по 2026 году\n", t.head(25).to_markdown(index=False),
          "\n## Топ-15 по «% в день» в 2026 (быстрее освобождает слот)\n",
          t.sort_values("% в день (2026)", ascending=False).head(15).to_markdown(index=False)]
    open(f"{OUT}/upbit_grid_summary.md", "w").write("\n".join(md))
    print("\n".join(md)[:6000])


if __name__ == "__main__":
    main()
