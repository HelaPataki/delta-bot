"""
Сделки после огромного всплеска объёма (всплески из vol_spike: ×10 к 30 дням), вход через сутки по подсказкам первых 24 часов.

ЛОНГ (варианты фильтров):
  L-база     — OI за сутки после всплеска > +12% и толпа (L/S всех) за сутки снизилась;
  L-выше     — L-база + за сутки 4h-свеча закрылась выше максимума свечи всплеска;
  L-плоская  — L-база + до всплеска база 30 дней уже 50% (цена ходила в узком коридоре);
  L-OI       — только OI > +12%;
  L-выше-все — только «закрылась выше максимума» за сутки.
ШОРТ:
  S-база     — OI за сутки упал больше чем на 10% и толпа (L/S) выросла больше чем на 0,08;
  S-разгон   — S-база + за 7 дней до всплеска цена выросла больше +15%;
  S-ниже     — S-база + за сутки 4h-свеча закрылась ниже минимума свечи всплеска;
  S-OI       — только OI < −10%.
Вход: по открытию 4h-свечи ровно через 24 часа после закрытия свечи всплеска.
Выход: стоп / тейк (% цены) / по времени; если в одной свече задеты оба — считаем стоп. Комиссия 0,1%, фандинг не учтён.
Правила выбираем на 2022–24, проверяем на 2025–26.
MODE=shard (SHARD/NSHARDS) или MODE=combine.
"""

import glob
import itertools
import os

import numpy as np
import pandas as pd

os.environ["START"] = "2022-01-01"
import history as Hst  # noqa: E402

SRC = "results/vol_spike/spikes.csv.gz"
DIR = "results/vol_spike_trade"
FEE = 0.1
STOPS, TAKES, HOLDS = [10, 15, 20, 30], [15, 20, 30, 50], [7, 14, 30]


def trade(side, o, h, l, c, k, stop, take, hold):
    px = o[k]
    sl = px * (1 - stop / 100) if side == "long" else px * (1 + stop / 100)
    tp = px * (1 + take / 100) if side == "long" else px * (1 - take / 100)
    end = min(len(c) - 1, k + hold * 6 - 1)
    for j in range(k, end + 1):
        if side == "long":
            if l[j] <= sl:
                return -stop - FEE, "стоп"
            if h[j] >= tp:
                return take - FEE, "тейк"
        else:
            if h[j] >= sl:
                return -stop - FEE, "стоп"
            if l[j] <= tp:
                return take - FEE, "тейк"
    r = (c[end] / px - 1) * 100 * (1 if side == "long" else -1) - FEE
    return r, "время"


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    sp = pd.read_csv(SRC)
    syms = sorted(sp.symbol.unique())[k_::n_]
    rows = []
    for m, s in enumerate(syms):
        df = Hst.load_klines(s, "4h")
        if df is None:
            continue
        o, h, l, c = (df[x].to_numpy() for x in ("open", "high", "low", "close"))
        idx = {int(t): i for i, t in enumerate(df.open_time.astype("int64"))}
        for r in sp[sp.symbol == s].itertuples():
            i = idx.get(int(r.t))
            if i is None or i + 7 >= len(df):
                continue
            k = i + 7                                   # открытие свечи через 24 ч после закрытия всплеска
            for side in ("long", "short"):
                for stop, take, hold in itertools.product(STOPS, TAKES, HOLDS):
                    if k + hold * 6 > len(df):
                        continue
                    pnl, res = trade(side, o, h, l, c, k, stop, take, hold)
                    rows.append({"symbol": s, "t": int(r.t), "сторона": side, "стоп": stop, "тейк": take,
                                 "держать дн": hold, "pnl %": round(pnl, 3), "итог сделки": res})
        if m % 20 == 0:
            print(f"{m}/{len(syms)} {s}: строк {len(rows)}", flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/p{k_}.csv.gz", index=False)


def filters(f):
    oi, ls = f["первые сутки: OI %"], f["первые сутки: L/S толпа изм."]
    above = f["первые сутки: закрылась выше макс всплеска"] == True  # noqa: E712
    below = f["первые сутки: закрылась ниже мин всплеска"] == True  # noqa: E712
    lb = (oi > 12) & (ls < 0)
    sb = (oi < -10) & (ls > 0.08)
    return {
        ("long", "L-база: OI > +12% и толпа ↓"): lb,
        ("long", "L-выше: L-база + закрылась выше макс"): lb & above,
        ("long", "L-плоская: L-база + база 30д ≤ 50%"): lb & (f["ширина базы 30д %"] <= 50),
        ("long", "L-OI: только OI > +12%"): oi > 12,
        ("long", "L-выше-все: только закрылась выше макс"): above,
        ("long", "все всплески (для сравнения)"): oi == oi,
        ("short", "S-база: OI < −10% и толпа ↑"): sb,
        ("short", "S-разгон: S-база + рост 7д до > 15%"): sb & (f["цена 7д до %"] > 15),
        ("short", "S-ниже: S-база + закрылась ниже мин"): sb & below,
        ("short", "S-OI: только OI < −10%"): oi < -10,
        ("short", "все всплески (для сравнения)"): oi == oi,
    }


def combine():
    tr = pd.concat([pd.read_csv(p) for p in glob.glob(f"{DIR}/parts/*.csv.gz")], ignore_index=True)
    os.makedirs(DIR, exist_ok=True)
    tr.to_csv(f"{DIR}/trades.csv.gz", index=False)
    sp = pd.read_csv(SRC)
    sp["период"] = np.where(sp["год"] <= 2024, "2022–24", "2025–26")
    out = ["# Сделки после огромного всплеска объёма: вход через сутки по подсказкам первых 24 часов", "",
           "Всплески из vol_spike (×10 к 30 дням, с 2022). Вход по открытию 4h-свечи через 24 ч после закрытия всплеска. "
           "Стоп/тейк в % цены, комиссия 0,1%, фандинг не учтён. Варианты выбираем на **2022–24**, проверяем на **2025–26**.", ""]
    summary = []
    for (side, name), mask in filters(sp).items():
        keys = sp.loc[mask, ["symbol", "t", "период", "год"]]
        g = tr[tr["сторона"] == side].merge(keys, on=["symbol", "t"])
        if not len(g):
            continue
        agg = g.groupby(["стоп", "тейк", "держать дн", "период"])["pnl %"].agg(
            n="size", mean="mean", win=lambda x: (x > 0).mean() * 100).unstack("период")
        if ("mean", "2022–24") not in agg:
            continue
        agg = agg[agg[("n", "2022–24")] >= 30]
        if not len(agg):
            continue
        best = agg.sort_values(("mean", "2022–24"), ascending=False).head(5)
        yrs = g.groupby(["стоп", "тейк", "держать дн", "год"])["pnl %"].mean().unstack("год")
        rows = []
        for idx, r in best.iterrows():
            row = {"стоп / тейк / дней": f"{idx[0]} / {idx[1]} / {idx[2]}",
                   "сделок 22–24": int(r[("n", "2022–24")]), "в плюсе 22–24": f"{r[('win', '2022–24')]:.0f}%",
                   "в среднем 22–24": f"{r[('mean', '2022–24')]:+.2f}%",
                   "сделок 25–26": int(r[("n", "2025–26")]) if r[("n", "2025–26")] == r[("n", "2025–26")] else 0,
                   "в плюсе 25–26": f"{r[('win', '2025–26')]:.0f}%" if r[("win", "2025–26")] == r[("win", "2025–26")] else "—",
                   "в среднем 25–26": f"{r[('mean', '2025–26')]:+.2f}%" if r[("mean", "2025–26")] == r[("mean", "2025–26")] else "—"}
            for y in yrs.columns:
                v = yrs.loc[idx, y] if idx in yrs.index else np.nan
                row[str(y)] = f"{v:+.1f}%" if v == v else "—"
            rows.append(row)
        b0 = best.iloc[0]
        summary.append({"сторона": "ЛОНГ" if side == "long" else "ШОРТ", "фильтр": name, "лучший вариант": rows[0]["стоп / тейк / дней"],
                        "сделок 22–24": rows[0]["сделок 22–24"], "в среднем 22–24": rows[0]["в среднем 22–24"],
                        "сделок 25–26": rows[0]["сделок 25–26"], "в среднем 25–26": rows[0]["в среднем 25–26"],
                        "в плюсе 25–26": rows[0]["в плюсе 25–26"]})
        out += [f"## {'ЛОНГ' if side == 'long' else 'ШОРТ'} — {name}", "", pd.DataFrame(rows).to_markdown(index=False), ""]
    out[4:4] = ["## Коротко: лучший вариант каждого фильтра (выбран по 2022–24)", "", pd.DataFrame(summary).to_markdown(index=False), ""]
    os.makedirs(DIR, exist_ok=True)
    open(f"{DIR}/vol_spike_trade_summary.md", "w").write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    combine() if os.environ.get("MODE") == "combine" else shard()
