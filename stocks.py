"""Акции на фьючерсах Binance: есть ли что взять? 23.12.2026 (вопрос Анастасии после делистинга FLEX).
Монеты: tradfi.py + авто-список + всё, у чего объём в выходные в 4+ раза ниже будней (без металлов, сырья, валют). Часовые свечи, 2026.
День = закрытие Нью-Йорка (16:00 NY) → закрытие, только будни. Вход через час после закрытия. Комиссия 0,1% + проскальзывание 0,1%, фандинг учтён.
1) после сильного дня (±5/8/12%) лонг и шорт на 1/3/5/10 торговых дней; 2) имульс: ход за 5/20 дней, верхние/нижние 20%, держим 5 дней;
3) шорт/лонг после листинга фьючерса (через 1/7/30 дней, держим 14/30); 4) ночь (16:00→10:00) против дня (10:00→16:00). Фон — любой день."""
import datetime as dt, os
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo
import numpy as np, pandas as pd
import history as Hst, pump_life as PL, tradfi
OUT = "results/stocks"; os.makedirs(OUT, exist_ok=True); NY = ZoneInfo("America/New_York"); COST = .2; H = 3_600_000
NOT = {x + "USDT" for x in "XAU XAG XPD XPT NATGAS COPPER CL BZ USDBRL".split()}


def load(s):
    P = [PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{s}/1h/{s}-1h-2026-{m:02d}.zip") for m in range(1, 12)]
    P += [PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{s}/1h/{s}-1h-2026-12-{d:02d}.zip") for d in range(1, 22)]
    P = [p for p in P if p is not None]
    if not P: return None
    k = pd.concat(P); k = k[pd.to_numeric(k.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 1, 2, 3, 4, 7]].astype(float).set_axis(["t", "o", "h", "l", "c", "q"], axis=1).drop_duplicates("t").sort_values("t").reset_index(drop=True)
    F = [PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/fundingRate/{s}/{s}-fundingRate-2026-{m:02d}.zip") for m in range(1, 12)]; F = [f for f in F if f is not None]
    f = pd.concat(F).iloc[:, [0, 2]].set_axis(["t", "r"], axis=1).apply(pd.to_numeric, errors="coerce").dropna() if F else pd.DataFrame({"t": [], "r": []})
    return k, f


def one(s):
    try: x = load(s)
    except Exception as e: print(s, repr(e)); return None  # noqa: BLE001
    if x is None or len(x[0]) < 24 * 10: return None
    k, f = x; d = pd.to_datetime(k.t, unit="ms", utc=True); we = d.dt.dayofweek >= 5; dq = k.q.groupby(d.dt.date).sum(); w = pd.to_datetime(dq.index).dayofweek
    ratio = dq[w >= 5].median() / max(1, dq[w < 5].median())
    if s in NOT or not (s in tradfi.TRADFI or ratio <= .25): return None
    n = d.dt.tz_convert(NY); k["hr"], k["wd"], k["date"] = n.dt.hour, n.dt.dayofweek, n.dt.date
    c = k[(k.hr == 15) & (k.wd < 5)].reset_index(drop=True)                    # свеча 15:00–16:00 NY: закрытие = закрытие биржи
    cum = lambda a, b: f[(f.t > a) & (f.t <= b)].r.sum() * 100
    ix = {t: i for i, t in enumerate(k.t)}; op = lambda t: k.o.iloc[ix[t]] if t in ix else np.nan; R = []
    for i in range(1, len(c)):
        T = c.t[i] + 2 * H; e = op(T); q = c.q.iloc[max(0, i - 5):i + 1]; r = {"s": s, "date": c.date[i], "t": int(T), "ход1": (c.c[i] / c.c[i - 1] - 1) * 100, "ход5": (c.c[i] / c.c[i - 5] - 1) * 100 if i >= 5 else np.nan,
             "ход20": (c.c[i] / c.c[i - 20] - 1) * 100 if i >= 20 else np.nan, "дней": i, "оборот $M": dq.iloc[max(0, dq.index.searchsorted(c.date[i]) - 5):dq.index.searchsorted(c.date[i])].median() / 1e6}
        for h in (1, 3, 5, 10, 20):
            if i + h < len(c) and e == e: x_ = op(c.t[i + h] + 2 * H); r[f"л{h}"] = (x_ / e - 1) * 100 - cum(T, c.t[i + h] + 2 * H)
        m = k[(k.date == c.date[i]) & (k.hr == 10)]
        if len(m): r["ночь"] = (m.o.iloc[0] / c.c[i - 1] - 1) * 100; r["день"] = (c.c[i] / m.o.iloc[0] - 1) * 100
        R.append(r)
    return R


if __name__ == "__main__":
    with ThreadPoolExecutor(10) as ex: P = [x for x in ex.map(one, [s for s in Hst.list_symbols()]) if x]
    A = pd.DataFrame([r for x in P for r in x]); A.to_csv(f"{OUT}/days.csv.gz", index=False); print("акций", A.s.nunique(), "дней", len(A), A.date.min(), A.date.max())
