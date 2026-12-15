"""Выходные на TradFi-фьючерсах Binance (идея 15.12.2026): добирают ли они понедельничный гэп.

Binance Research: выходной ход фьючерса угадывает направление понедельничного гэпа в 89% случаев, но по золоту к
открытию отыгрывается лишь ~57% движения. Если ход недоотыгран — встаём по направлению выходного хода и забираем остаток.

АКТИВЫ: металлы и сырьё (XAU XAG XPD XPT COPPER CL BZ NATGAS) и акции/фонды США (из tradfi.py). Азию не берём.
ОТСЧЁТ: цена фьючерса Binance в момент закрытия базового рынка в пятницу (акции 16:00 Нью-Йорк, сырьё 17:00 NY).
ВЫХОДНОЙ ХОД W: от пятничной цены до входа.
ВХОД (часовые свечи, время Нью-Йорка, с переходом на летнее): воскресенье 17:00 (за час до открытия CME);
  для акций ещё понедельник 08:00 (за 1,5 ч до открытия биржи).
ВЫХОД: сырьё — вс 19:00 (через час после открытия CME), пн 04:00, пн 10:00; акции — пн 10:00, пн 11:00, пн 16:00.
СДЕЛКА: по направлению W (если |W| ≥ порога), комиссия 0,1%. Отдельно — против W (если рынок перебарщивает).
Праздники не исключены. MODE — один прогон.
"""
import datetime as dt
import os
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

os.environ["START"] = "2025-01-01"
import history as Hst  # noqa: E402
import tradfi  # noqa: E402

DIR = "results/weekend_gap"
NY = ZoneInfo("America/New_York")
COMM = {"XAUUSDT", "XAGUSDT", "XPDUSDT", "XPTUSDT", "COPPERUSDT", "CLUSDT", "BZUSDT", "NATGASUSDT"}
ASIA = ("SAMSUNG", "SKHYNIX", "SKHY", "HYUNDAI", "LGELECTRONICS", "NAVER", "HANMI", "TENCENT", "MEITUAN", "KUAISHOU",
        "HK0", "HK1", "KODEX", "CSOP", "XIAOMI", "EWJ", "EWY", "KORU", "USDBRL")
FEE = 0.1


def ms(d, hh, tz=NY):
    return int(dt.datetime(d.year, d.month, d.day, hh, tzinfo=tz).timestamp() * 1000)


def analyse(sym, df, kind):
    px = dict(zip(df.open_time.astype("int64"), df.open))          # цена = открытие часа
    rows = []
    t0 = pd.to_datetime(df.open_time.min(), unit="ms").date()
    t1 = pd.to_datetime(df.open_time.max(), unit="ms").date()
    d = t0 + dt.timedelta(days=(4 - t0.weekday()) % 7)               # первая пятница
    while d + dt.timedelta(days=3) <= t1:
        sun, mon = d + dt.timedelta(days=2), d + dt.timedelta(days=3)
        ref = px.get(ms(d, 17 if kind == "сырьё" else 16))
        entries = {"вс 17:00": ms(sun, 17)}
        exits = ({"вс 19:00": ms(sun, 19), "пн 04:00": ms(mon, 4), "пн 10:00": ms(mon, 10)} if kind == "сырьё" else
                 {"пн 10:00": ms(mon, 10), "пн 11:00": ms(mon, 11), "пн 16:00": ms(mon, 16)})
        if kind == "акции":
            entries["пн 08:00"] = ms(mon, 8)
        if ref:
            for en, te in entries.items():
                pe = px.get(te)
                if not pe:
                    continue
                r = {"symbol": sym, "тип": kind, "пятница": str(d), "вход": en,
                     "W %": round((pe / ref - 1) * 100, 3)}
                for ex, tx in exits.items():
                    p = px.get(tx)
                    r[f"после {ex} %"] = round((p / pe - 1) * 100, 3) if p and tx > te else np.nan
                rows.append(r)
        d += dt.timedelta(days=7)
    return rows


def main():
    os.makedirs(DIR, exist_ok=True)
    syms = sorted(s for s in tradfi.TRADFI if not s.startswith(ASIA))
    rows = []
    for s in syms:
        kind = "сырьё" if s in COMM else "акции"
        try:
            df = Hst.load_klines(s, "1h")
        except Exception as e:  # noqa: BLE001
            print(s, e)
            continue
        if df is None or len(df) < 24 * 14:
            continue
        rows += analyse(s, df, kind)
        print(s, len(rows), flush=True)
    d = pd.DataFrame(rows)
    d.to_csv(f"{DIR}/weekend_gap_all.csv.gz", index=False)
    d["год"] = d["пятница"].str[:4]
    md = [__doc__, f"\nСобытий (монета × выходные × вход): {len(d)}, активов {d.symbol.nunique()}.\n",
          "Ячейки: средний итог сделки ПО направлению выходного хода, % с комиссией (доля в плюсе, сделок). "
          "Минус — значит выгоднее против.\n"]
    exits = [c for c in d.columns if c.startswith("после")]
    for (kind, en), g in d.groupby(["тип", "вход"]):
        md.append(f"\n## {kind}, вход {en}\n")
        tab = []
        for thr in (0, 0.5, 1, 2, 3):
            for per, gp in (("все", g), ("2025", g[g["год"] == "2025"]), ("2026", g[g["год"] == "2026"])):
                x = gp[gp["W %"].abs() >= thr]
                row = {"|W| ≥ %": thr, "период": per, "событий": len(x)}
                for c in exits:
                    v = (np.sign(x["W %"]) * x[c] - FEE).dropna()
                    row[c.replace("после ", "выход ")] = f"{v.mean():+.2f} ({(v > 0).mean():.0%}, {len(v)})" if len(v) else "—"
                tab.append(row)
        md.append(pd.DataFrame(tab).to_markdown(index=False))
        # по активам — где есть смысл
        top = []
        for s, gs in g.groupby("symbol"):
            x = gs[gs["W %"].abs() >= 1]
            c = exits[-1] if kind == "акции" else exits[1]
            v = (np.sign(x["W %"]) * x[c] - FEE).dropna()
            if len(v) >= 5:
                top.append({"актив": s, "сделок (|W|≥1%)": len(v), f"итог {c}": round(v.mean(), 2), "в плюсе": f"{(v > 0).mean():.0%}"})
        if top:
            md.append(f"\nПо активам (|W| ≥ 1%, от 5 сделок):\n")
            md.append(pd.DataFrame(top).sort_values("сделок (|W|≥1%)", ascending=False).head(25).to_markdown(index=False))
    open(f"{DIR}/weekend_gap_summary.md", "w").write("\n".join(md))
    print("\n".join(md)[:5000])


if __name__ == "__main__":
    main()
