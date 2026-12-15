"""Шорт после спот-листинга монеты с фьючерсом — когда входить (15.12.2026).

spot_listing2: шорт с +24 ч работает (7 д: +9.4% с фандингом), но до падения цена в среднем успевает подняться
на 28% против нас — стопы выбивает. Здесь ищем вход после рывка:
  А) просто позже: +24 / +48 / +72 / +96 ч после объявления;
  Б) лимит-продажа на рывке: ордер выше цены объявления на +10 / +20 / +30%, ждёт до 72 ч; не сработал — сделки нет.
Выход через 7 дней после входа. Стопы: без / 25 / 40%. Фандинг за время сделки — из архива. Комиссия 0,1%.
События — те же 64, без дублей (spot_listing2). Живых ботов не трогает.
"""
import os

import numpy as np
import pandas as pd

os.environ.setdefault("START", "2021-01-01")
from spot_listing import load_window  # noqa: E402
from spot_listing2 import funding, D, H, FEE  # noqa: E402

OUT = "results/spot_listing"


def sim(k, f, te, p0, days, stop):
    w = k.loc[te:te + days * D - H]
    if len(w) < days * 24 * 0.9:
        return None
    if stop and (w.high.max() / p0 - 1) * 100 >= stop:
        r = -stop - FEE
    else:
        p1 = k.open.get(te + days * D, w.close.iloc[-1])
        r = (1 - p1 / p0) * 100 - FEE
    if f is not None:
        r += f[(f.t >= te) & (f.t < te + days * D)].r.sum() * 100
    return round(r, 2)


def main():
    ev = pd.read_csv(f"{OUT}/spot_listing2_trades.csv")[["монета", "вид", "дата (UTC)", "год"]]
    ev["t"] = pd.to_datetime(ev["дата (UTC)"], utc=True).map(lambda x: int(x.timestamp() * 1000))
    from concurrent.futures import ThreadPoolExecutor

    def fetch(e):
        try:
            return load_window(e["монета"], e["t"] - 2 * D, e["t"] + 15 * D), funding(e["монета"], e["t"], e["t"] + 15 * D)
        except Exception as ex:  # noqa: BLE001
            print(e["монета"], ex)
            return None, None
    recs = ev.to_dict("records")
    with ThreadPoolExecutor(8) as ex:
        data = list(ex.map(fetch, recs))
    rows = []
    for e, (k, f) in zip(recs, data):
        if k is None or k.empty:
            continue
        k = k.set_index("open_time")
        h0 = e["t"] // H * H
        if h0 not in k.index:
            continue
        pa = k.open[h0]
        r = {"монета": e["монета"], "вид": e["вид"], "год": e["год"]}
        for lag in (24, 48, 72, 96):
            te = h0 + lag * H
            if te in k.index:
                for st in (0, 25, 40):
                    r[f"А +{lag}ч, {'без стопа' if not st else f'стоп {st}%'}"] = sim(k, f, te, k.open[te], 7, st)
        for up in (10, 20, 30):
            lvl = pa * (1 + up / 100)
            w = k.loc[h0 + H:h0 + 72 * H]
            hit = w[w.high >= lvl]
            if len(hit):
                te = int(hit.index[0]) + H                 # вход в следующем часе по уровню (консервативно — по открытию,
                p0 = max(lvl, k.open.get(te, lvl))         # но не хуже уровня лимитки)
                for st in (0, 25, 40):
                    r[f"Б лимит +{up}%, {'без стопа' if not st else f'стоп {st}%'}"] = sim(k, f, te, p0, 7, st)
            r[f"Б лимит +{up}%: сработал"] = int(len(hit) > 0)
        rows.append(r)
    d = pd.DataFrame(rows)
    d.to_csv(f"{OUT}/spot_listing3_trades.csv", index=False)
    md = [__doc__, f"\nСобытий: {len(d)}; по годам {d.groupby('год').size().to_dict()}\n",
          "Ячейки: среднее / медиана (доля в плюсе, сделок), % с фандингом и комиссией, держим 7 дней.\n"]
    tab = []
    for c in [c for c in d.columns if c.startswith(("А", "Б")) and "сработал" not in c]:
        row = {"вариант": c}
        for p, gp in [("2025", d[d["год"] == 2025]), ("2026", d[d["год"] == 2026]), ("все", d)]:
            x = gp[c].dropna()
            row[p] = f"{x.mean():+.1f} / {x.median():+.1f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"
        tab.append(row)
    md.append(pd.DataFrame(tab).to_markdown(index=False))
    for up in (10, 20, 30):
        md.append(f"\nЛимит +{up}% сработал в {d[f'Б лимит +{up}%: сработал'].mean():.0%} событий")
    open(f"{OUT}/spot_listing3_summary.md", "w").write("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
