"""
Пятница (11.12.2026, идея Анастасии): правда ли, что с 10:00 пятницы (Киев) альткоин начинает сползать?
Монета: ONEUSDT (Harmony; фьючерс Binance с 2019 г., капитализация < $500M). Для проверки — то же по всем альтам
(капа сейчас $10–500M, фьючерс есть с 01.2022), чтобы не судить по одной монете.
От 10:00 по Киеву каждого дня недели (2022–2026, часовые свечи) — изменение цены до 22:00 того же дня, через 24 ч, 48 ч
и 72 ч (для пятницы 72 ч = понедельник 10:00). «Сползла» — цена ниже на 3% и больше. Сравниваем пятницу с другими днями.
"""
import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst

OUT = "results/friday"
DAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
HZ = {"до 22:00": 12, "24 ч": 24, "48 ч": 48, "72 ч": 72}


def table(sym):
    k = Hst.load_klines(sym, "1h")
    if k is None or len(k) < 5000:
        return None
    t = pd.to_datetime(k.open_time, unit="ms", utc=True).dt.tz_convert("Europe/Kyiv")
    o = k.open.to_numpy()
    idx = np.nonzero(((t.dt.hour == 10) & (t >= pd.Timestamp("2022-01-01", tz="Europe/Kyiv"))).to_numpy())[0]
    rows = []
    for i in idx:
        r = {"монета": sym, "день": DAYS[t.iloc[i].weekday()], "год": t.iloc[i].year}
        for name, h in HZ.items():
            if i + h < len(o):
                r[name] = (o[i + h] / o[i] - 1) * 100
        rows.append(r)
    return pd.DataFrame(rows)


def summ(d, title):
    rows = []
    for day in DAYS:
        x = d[d["день"] == day]
        r = {"день": day, "случаев": len(x)}
        for name in HZ:
            v = x[name].dropna()
            r[f"{name}: средн %"] = round(v.mean(), 2)
            r[f"{name}: вниз"] = f"{(v < 0).mean():.0%}"
        v = x["72 ч"].dropna()
        r["72 ч: сползла ≥3%"] = f"{(v <= -3).mean():.0%}"
        rows.append(r)
    out = [f"## {title}", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    f = d[d["день"] == "пт"]
    g = f.groupby("год")["72 ч"].agg(["size", "mean", lambda v: (v < 0).mean(), lambda v: (v <= -3).mean()]).round(2)
    g.columns = ["пятниц", "до пн 10:00 средн %", "доля вниз", "доля ≥ −3%"]
    out += [f"### {title}: пятница по годам", "", g.to_markdown(), ""]
    return out


def main():
    os.makedirs(OUT, exist_ok=True)
    one = table("ONEUSDT")
    L = ["# Сползают ли альты с 10:00 пятницы", "", __doc__.strip(), ""] + summ(one, "ONEUSDT")
    caps = Hst.coingecko_mcaps()
    syms = [s for s in Hst.list_symbols() if Hst.base_asset(s) in caps and 10e6 <= caps[Hst.base_asset(s)] <= 500e6]
    with ThreadPoolExecutor(6) as ex:
        parts = [p for p in ex.map(lambda s: (lambda x: x if x is not None and len(x) and x["год"].min() <= 2022 else None)(table(s)), syms) if p is not None]
    allc = pd.concat(parts)
    L += summ(allc, f"Все альты (капа $10–500M, с 2022), монет: {allc['монета'].nunique()}")
    open(f"{OUT}/friday_summary.md", "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
