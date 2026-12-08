"""
Дельта-лонг на других свечах: 4 ч (как сейчас) против 1 ч и 15 мин. 08.12.2026.

ПРАВИЛА — как у живого бота, на свечах выбранного таймфрейма:
  объём свечи ≥ x5 к медиане 12 прошлых свечей, дельта ≤ −17% объёма (по taker buy Binance: 2·buy − всё),
  оборот свечи ≥ $50k, капитализация $10–400M (текущая капа CoinGecko × цена тогда / цена сейчас),
  POC (минутная свеча с наибольшим объёмом внутри свечи сигнала) в нижних 30% свечи, закрытие не ниже POC.
ВХОД — касание уровня POC + 5 тиков по минутным свечам, ордер действует со 2-й минуты после закрытия свечи
  4 часа (как сейчас) — и вариант «одна свеча своего таймфрейма».
ВЫХОД — стоп −4,3%; тейк +17,2% (как было) и подвижный стоп (после +17,2% — откат 12,9%, как в новом боте); 10 дней.
  Минутные свечи, касание стопа и тейка в одной минуте — стоп. Комиссия 0,1%. Фандинг не учтён.
  По одной монете не больше одной сделки одновременно (сигналы во время открытой сделки пропускаются).
ПЕРИОД 2025-01 — 2026-11. Данные — архив Binance. MODE=prep → shard → combine.
"""

import datetime as dt
import glob
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pandas as pd

import history as Hst
import liq_cap as LC
import pump_life as PL
import tradfi
import vp_break as VB

OUT = os.environ.get("OUT", "results/delta_tf")
D0, D1 = dt.date(2025, 1, 1), dt.date(2026, 11, 30)
MIN, H = 60_000, 3_600_000
TFS = {"4 ч": 4 * H, "1 ч": H, "15 мин": 15 * MIN}
VOLX, DELTA, POCPOS, TURN = 5.0, -17.0, 30.0, 50_000
STOP, TAKE, TRAIL_CB, HOLD = 4.3, 17.2, 12.9, 240 * H
TICKS, DELAY = 5, 2 * MIN
FEE = 0.1
STABLE = ("USDC", "FDUSD", "TUSD", "BUSD", "USDP", "DAI", "BTCDOM", "USDE", "XUSD", "RLUSD")


def prep():
    os.makedirs(OUT, exist_ok=True)
    syms = [s for s in Hst.list_symbols() if s not in tradfi.TRADFI and s not in LC.STOCKS and not s.startswith(STABLE)]
    caps = LC.caps_with_fallback()
    uni = {s: caps.get(Hst.base_asset(s)) for s in syms}
    uni = {s: v for s, v in uni.items() if v}
    json.dump(uni, open(f"{OUT}/universe.json", "w"))
    print("монет с капой:", len(uni))


_day = {}


def day1m(sym, d):
    k = (sym, d)
    if k not in _day:
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{sym}/1m/{sym}-1m-{d:%Y-%m-%d}.zip")
        if f is not None:
            f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :6].astype(float)
            f.columns = ["t", "o", "h", "l", "c", "v"]
            f = f.drop_duplicates("t").sort_values("t")
        _day[k] = f
        if len(_day) > 400:
            _day.pop(next(iter(_day)))
    return _day[k]


def mins(sym, a, b):
    """Минутные свечи [a, b) мс."""
    parts = []
    d = dt.datetime.fromtimestamp(a / 1000, dt.timezone.utc).date()
    while dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp() * 1000 < b:
        f = day1m(sym, d)
        if f is not None:
            parts.append(f)
        d += dt.timedelta(days=1)
    if not parts:
        return None
    m = pd.concat(parts)
    return m[(m.t >= a) & (m.t < b)]


def tick_of(m):
    p = np.unique(np.round(np.r_[m.o, m.h, m.l, m.c], 10))
    dd = np.diff(p)
    dd = dd[dd > 0]
    return float(dd.min()) if len(dd) else None


def sim(sym, T, lvl, life):
    """Вход по касанию уровня [T+2 мин, T+life), выход: стоп/тейк/подвижный стоп/10 дней. → dict или None."""
    m = mins(sym, T - MIN, T + life + HOLD + 2 * MIN)
    if m is None or m.empty:
        return None
    t, o, h, l, c = (m[x].to_numpy() for x in ("t", "o", "h", "l", "c"))
    i0 = int(np.searchsorted(t, T + DELAY))
    i1 = int(np.searchsorted(t, T + life))
    prev = c[i0 - 1] if i0 > 0 else o[i0] if i0 < len(t) else None
    fill = None
    for i in range(i0, min(i1, len(t))):
        if (l[i] <= lvl <= h[i]) or (prev is not None and (prev < lvl < l[i] or h[i] < lvl < prev)):
            fill = i
            break
        prev = c[i]
    if fill is None:
        return None
    end = int(np.searchsorted(t, t[fill] + HOLD))
    hh, ll, cc = h[fill:end], l[fill:end], c[fill:end]
    if len(cc) < 2:
        return None
    sl, tp = lvl * (1 - STOP / 100), lvl * (1 + TAKE / 100)
    hs = np.nonzero(ll <= sl)[0]
    ht = np.nonzero(hh >= tp)[0]
    a_, b_ = (hs[0] if len(hs) else 10**9), (ht[0] if len(ht) else 10**9)
    if a_ <= b_ and a_ < 10**9:
        fixed, k_fixed = -STOP, a_
    elif b_ < 10**9:
        fixed, k_fixed = TAKE, b_
    else:
        fixed, k_fixed = (cc[-1] / lvl - 1) * 100, len(cc) - 1
    # подвижный стоп: максимум ДО минуты
    fav = (hh / lvl - 1) * 100
    prevmax = np.concatenate([[-1e9], np.maximum.accumulate(fav)[:-1]])
    stop = np.where(prevmax >= TAKE, np.maximum(-STOP, ((1 + prevmax / 100) * (1 - TRAIL_CB / 100) - 1) * 100), -STOP)
    adv = (ll / lvl - 1) * 100
    hit = np.nonzero(adv <= stop)[0]
    trail = float(stop[hit[0]]) if len(hit) else (cc[-1] / lvl - 1) * 100
    k_trail = hit[0] if len(hit) else len(cc) - 1
    return {"вход": int(t[fill]), "тейк 17,2": fixed - FEE, "подвижный": trail - FEE,
            "выход тейк": int(t[fill] + k_fixed * MIN), "выход подв": int(t[fill] + k_trail * MIN)}


def coin(sym, cap):
    months = Hst.months(D0, D1)
    k = VB.monthly(sym, "15m", months)
    if k is None or len(k) < 500:
        return []
    k = k[(k.open_time >= pd.Timestamp(D0).value // 10**6)]
    c_now = float(k.close.iloc[-1])
    rows = []
    for name, tf in TFS.items():
        g = k.assign(b=(k.open_time // tf) * tf).groupby("b").agg(
            o=("open", "first"), h=("high", "max"), l=("low", "min"), c=("close", "last"),
            qv=("quote_volume", "sum"), tbq=("taker_buy_quote_volume", "sum"), n=("open_time", "size"))
        g = g[g.n == tf // (15 * MIN)]
        if len(g) < 20:
            continue
        med = g.qv.shift(1).rolling(12).median()
        delta = (2 * g.tbq - g.qv) / g.qv * 100
        cand = g[(g.qv >= VOLX * med) & (delta <= DELTA) & (g.qv >= TURN)]
        for b, r in cand.iterrows():
            mcap = cap * r.c / c_now
            if not (10e6 <= mcap <= 400e6):
                continue
            T = int(b) + tf
            m = mins(sym, int(b), T)
            if m is None or len(m) < max(10, tf // MIN * 0.8):
                continue
            top = m.loc[m.v.idxmax()]
            poc = (top.h + top.l) / 2
            hi, lo = m.h.max(), m.l.min()
            pos = (poc - lo) / (hi - lo) * 100 if hi > lo else 50
            if pos > POCPOS or r.c < poc:
                continue
            tick = tick_of(m)
            if not tick:
                continue
            lvl = poc + TICKS * tick
            for life_name, life in (("4 ч", 4 * H), ("1 свеча", tf)):
                if life_name == "1 свеча" and tf == 4 * H:
                    continue
                s = sim(sym, T, lvl, life)
                rows.append({"tf": name, "ордер": life_name, "symbol": sym, "T": T, "год": pd.Timestamp(T, unit="ms").year,
                             "месяц": pd.Timestamp(T, unit="ms").strftime("%Y-%m"), "дельта": round(delta[b], 1),
                             "объём x": round(r.qv / med[b], 1), "капа $M": round(mcap / 1e6), **(s or {"вход": None})})
    return rows


def shard():
    k_, n_ = int(os.environ.get("SHARD", 0)), int(os.environ.get("NSHARDS", 1))
    uni = json.load(open(f"{OUT}/universe.json"))
    mine = sorted(uni)[k_::n_]
    R = []

    def work(s):
        try:
            return coin(s, uni[s])
        except Exception as e:  # noqa: BLE001
            print(s, repr(e), file=sys.stderr, flush=True)
            return []

    with ThreadPoolExecutor(3) as ex:
        for n, r in enumerate(ex.map(work, mine)):
            R += r
            if n % 20 == 0:
                print(f"{n}/{len(mine)}: {len(R)}", flush=True)
    os.makedirs(f"{OUT}/parts", exist_ok=True)
    pd.DataFrame(R).to_csv(f"{OUT}/parts/p{k_}.csv.gz", index=False)


def dedupe(g, exit_col):
    """По монете — одна сделка за раз."""
    keep, busy = [], {}
    for r in g.sort_values("вход").itertuples(index=False):
        if r.symbol in busy and r.вход < busy[r.symbol]:
            continue
        keep.append(r)
        busy[r.symbol] = getattr(r, exit_col)
    return pd.DataFrame(keep, columns=g.columns)


def combine():
    A = pd.concat(pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv.gz")).reset_index(drop=True)
    out = ["# Дельта-лонг: 4 ч против 1 ч и 15 мин", "", __doc__.strip(), ""]
    rows = []
    for (tf, life), g in A.groupby(["tf", "ордер"], sort=False):
        sig = len(g)
        f = g.dropna(subset=["вход"])
        for col, ex_col in (("тейк 17,2", "выход_тейк"), ("подвижный", "выход_подв")):
            ff = dedupe(f.rename(columns={"выход тейк": "выход_тейк", "выход подв": "выход_подв"}), ex_col)
            r = {"свечи": tf, "ордер живёт": life, "выход": col, "сигналов": sig, "сделок": len(ff),
                 "в месяц": round(len(ff) / 23, 1), "средний %": round(ff[col].mean(), 2),
                 "в плюсе": f"{(ff[col] > 0).mean() * 100:.0f}%", "сумма %": round(ff[col].sum())}
            for y in (2025, 2026):
                v = ff[ff["год"] == y][col]
                r[f"{y}: сделок / средний"] = f"{len(v)} / {v.mean():+.2f}" if len(v) else "—"
            rows.append(r)
    out += ["## Итог", "", "«Сумма %» — сколько всего % цены за все сделки (грубо: больше сделок × средний итог).", "",
            pd.DataFrame(rows).to_markdown(index=False), ""]
    A.to_csv(f"{OUT}/delta_tf_all.csv.gz", index=False)
    with open(f"{OUT}/delta_tf_summary.md", "w") as f:
        f.write("\n".join(out))
    print("\n".join(out))


if __name__ == "__main__":
    {"prep": prep, "combine": combine}.get(os.environ.get("MODE"), shard)()
