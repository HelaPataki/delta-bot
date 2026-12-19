"""ФРС: сделка по первому часу после решения — доводка до стратегии (19.12.2026).

СОБЫТИЯ: 32 решения ФРС 2023–2026 (14:00 по Нью-Йорку; список в macro_events.py).
МОНЕТЫ: все USDT-фьючерсы Binance (без акций), часовые свечи; «топ-N» — место по обороту за 30 дней до решения.
СИГНАЛ: первый час после решения (свеча T…T+1ч) у монеты ушёл ≥ 0,5 / 1 / 2%. Варианты направления:
  «своё» — по ходу самой монеты; «как BTC» — по ходу BTC за первый час (если |BTC| ≥ 0,3%), монета — в ту же сторону.
ВХОД: открытие T+1ч. ВЫХОД: 24 / 48 / 72 ч; стопы 3 / 5 / 8% и без; тейки 5 / 10% и без (стоп первым).
  Комиссия 0,1%, фандинг из архива.
ОТБОР ДЛЯ БОТА: на каждом решении — 1 / 2 / 3 монеты из топ-50 с самым сильным первым часом (по сигналу).
Режимы: MODE=prep, шарды SHARD/NSHARDS, MODE=combine. Живых ботов не трогает.
"""
import json
import os
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

os.environ.setdefault("START", "2023-01-01")
import history as Hst  # noqa: E402
import tradfi  # noqa: E402
from macro_events import FOMC  # noqa: E402
from round_break import klines  # noqa: E402
from spot_listing2 import funding  # noqa: E402

DIR = "results/fomc_follow"
NY = ZoneInfo("America/New_York")
H, D, FEE = 3600_000, 86_400_000, 0.1
EXITS = [(s, t, h) for h in (24, 48, 72) for s in (None, 3, 5, 8) for t in (None, 5, 10)]
EV = [int(pd.Timestamp(f"{d} 14:00", tz=NY).timestamp() * 1000) for d in FOMC]


def en(s, t, h):
    return f"с{s or 0} т{t or 0} {h}ч"


def prep():
    os.makedirs(DIR, exist_ok=True)
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and s != "BTCDOMUSDT"]
    json.dump(syms, open(f"{DIR}/universe.json", "w"))
    b = klines("BTCUSDT", "1h").set_index("open_time")
    btc = {T: (b.close[T] / b.open[T] - 1) * 100 for T in EV if T in b.index}
    json.dump({str(k): v for k, v in btc.items()}, open(f"{DIR}/btc_first_hour.json", "w"))
    print(len(syms), "монет;", len(btc), "решений с BTC")


def shard():
    k_, n = int(os.environ["SHARD"]), int(os.environ["NSHARDS"])
    syms = json.load(open(f"{DIR}/universe.json"))[k_::n]
    btc = {int(k): v for k, v in json.load(open(f"{DIR}/btc_first_hour.json")).items()}
    rows = []
    for s in syms:
        try:
            rows += coin(s, btc)
        except Exception as e:  # noqa: BLE001
            print(s, "ошибка", e, flush=True)
    os.makedirs(f"{DIR}/parts", exist_ok=True)
    pd.DataFrame(rows).to_csv(f"{DIR}/parts/rows{k_}.csv.gz", index=False)


def coin(sym, btc):
    k = klines(sym, "1h")
    if k is None or len(k) < 24 * 40:
        return []
    k = k.set_index("open_time")
    o, h, l, c, qv = k.open, k.high, k.low, k.close, k.quote_volume
    f = funding(sym, EV[0] - D, EV[-1] + 4 * D)
    out = []
    for T in EV:
        if T not in o.index or T + H not in o.index or T - 30 * D not in o.index:
            continue
        m = (c[T] / o[T] - 1) * 100
        r = {"монета": sym, "T": T, "дата": pd.to_datetime(T, unit="ms").strftime("%Y-%m-%d"),
             "год": pd.to_datetime(T, unit="ms").year, "первый час %": m, "BTC первый час %": btc.get(T),
             "оборот 30д": float(qv.loc[T - 30 * D:T - H].sum())}
        p0 = o[T + H]
        for mode in ("своё", "как BTC"):
            mv = m if mode == "своё" else btc.get(T)
            if mv is None or mv == 0:
                continue
            sg = 1 if mv > 0 else -1
            for s, t, hh in EXITS:
                j = [T + H + i * H for i in range(hh)]
                if j[-1] not in o.index:
                    continue
                res, tx = sg * (c[j[-1]] / p0 - 1) * 100, j[-1] + H
                for x in j:
                    lo, hi = l[x], h[x]
                    adverse = (lo <= p0 * (1 - s / 100)) if (s and sg > 0) else (hi >= p0 * (1 + s / 100)) if s else False
                    fav = (hi >= p0 * (1 + t / 100)) if (t and sg > 0) else (lo <= p0 * (1 - t / 100)) if t else False
                    if adverse:
                        res, tx = -s, x + H
                        break
                    if fav:
                        res, tx = t, x + H
                        break
                if f is not None:
                    res -= sg * f[(f.t >= T + H) & (f.t < tx)].r.sum() * 100
                r[f"{mode} {en(s, t, hh)}"] = round(res - FEE, 3)
        out.append(r)
    return out


def cell(x):
    x = x.dropna()
    return f"{x.mean():+.2f} / {x.median():+.2f} ({(x > 0).mean():.0%}, {len(x)})" if len(x) else "—"


def combine():
    d = pd.concat([pd.read_csv(os.path.join(f"{DIR}/parts", x)) for x in os.listdir(f"{DIR}/parts")], ignore_index=True)
    d["место"] = d.groupby("T")["оборот 30д"].rank(ascending=False)
    d.to_csv(f"{DIR}/rows.csv.gz", index=False)
    cols = [c for c in d.columns if c.startswith(("своё", "как BTC"))]
    L = ["# ФРС: сделка по первому часу", "", __doc__.strip(), "", "Ячейки: среднее / медиана (доля > 0, n), %.", ""]
    grid = []
    for top in (10, 20, 50, 100):
        for thr in (0.5, 1, 2):
            g = d[(d["место"] <= top) & (d["первый час %"].abs() >= thr)]
            for c in cols:
                x = g[c].dropna()
                if len(x) < 30:
                    continue
                by = g.groupby("год")[c].mean()
                grid.append({"топ": top, "порог %": thr, "вариант": c, "сделок": len(x), "среднее": x.mean(),
                             "медиана": x.median(), "в плюсе": (x > 0).mean(), "худший год": by.min(),
                             **{str(y): v for y, v in by.items()}})
    G = pd.DataFrame(grid).sort_values("худший год", ascending=False)
    L += ["## Лучшие варианты (по худшему году)", "", G.head(30).round(2).to_markdown(index=False), ""]
    # отбор для бота: N сильнейших первых часов из топ-50 на каждом решении
    best = G.iloc[0]
    L += [f"## Отбор для бота на решение (топ-50, порог 1%, сильнейшие по первому часу)", ""]
    sel_rows = []
    for c in [best["вариант"], "своё с0 т0 24ч", "своё с0 т0 72ч", "своё с5 т0 72ч", "своё с8 т0 72ч"]:
        if c not in d:
            continue
        for nmax in (1, 2, 3):
            g = d[(d["место"] <= 50) & (d["первый час %"].abs() >= 1)].copy()
            g["сила"] = g["первый час %"].abs()
            g = g.sort_values("сила", ascending=False).groupby("T").head(nmax)
            by = g.groupby("год")[c].mean()
            sel_rows.append({"вариант": c, "монет на решение": nmax, "сделок": g[c].notna().sum(),
                             "среднее": g[c].mean(), "медиана": g[c].median(), "в плюсе": (g[c] > 0).mean(),
                             **{str(y): v for y, v in by.items()}})
    L += [pd.DataFrame(sel_rows).round(2).to_markdown(index=False), ""]
    g = d[(d["место"] <= 50) & (d["первый час %"].abs() >= 1)]
    L += ["## По решениям (топ-50, порог 1%, «своё с0 т0 72ч», среднее по монетам)", "",
          g.groupby("дата").agg(монет=("монета", "size"), BTC_1ч=("BTC первый час %", "first"),
                                среднее=("своё с0 т0 72ч", "mean")).round(2).to_markdown(), ""]
    open(f"{DIR}/fomc_summary.md", "w").write("\n".join(L))
    print("\n".join(L)[:12000])


if __name__ == "__main__":
    {"prep": prep, "combine": combine}.get(os.environ.get("MODE", ""), shard)()
