"""Шорт акции после взлёта за день (закрытие Нью-Йорка к закрытию): вход через час после закрытия, стопы, срок 3/5/10 торговых дней. 23.12.2026.
Часовые свечи, стоп по хаю (исполнение — хуже из стопа и открытия часа), фандинг (декабрь по среднему ноября), комиссия 0,1% + проскальзывание 0,1%.
Фон — тот же шорт по всем акциям с оборотом ≥ $5M в тот же день (насколько это просто падение рынка)."""
import os
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo
import numpy as np, pandas as pd
import stocks as Q
H = 3_600_000; NY = ZoneInfo("America/New_York"); D0 = pd.read_csv("results/stocks/days.csv.gz")
from tradfi import TRADFI
f0 = D0.groupby("s").date.min(); U = [s for s in f0.index if s in TRADFI or f0[s] >= "2026-01-20"]


def one(s):
    try: k, f = Q.load(s)
    except Exception as e: print(s, repr(e)); return []  # noqa: BLE001
    d = pd.to_datetime(k.t, unit="ms", utc=True).dt.tz_convert(NY); m = ((d.dt.hour == 15) & (d.dt.dayofweek < 5)).to_numpy(); t, o, h, l, c, q = (k[x].to_numpy() for x in ("t", "o", "h", "l", "c", "q")); I = np.flatnonzero(m); R = []
    nov = f[f.t >= 1793491200000].r.sum() / 30 * 100 if len(f) else 0
    for n in range(1, len(I)):
        i, p = I[n], I[n - 1]; mv = (c[i] / c[p] - 1) * 100; a = i + 2
        liq = np.median([q[max(0, i - 24 * j - 23):i - 24 * j + 1].sum() for j in range(1, 6)]) / 1e6
        if abs(mv) > 60 or liq < 5 or a >= len(o) or t[a] - t[i] != 2 * H: continue
        r = {"s": s, "t": int(t[a]), "ход1": mv, "оборот": liq, "дней": n}; e = o[a]
        for hd in (3, 5, 10):
            if n + hd >= len(I): continue
            z = min(I[n + hd] + 2, len(o) - 1)
            for st in ((15, 20, 25, 30, 40, 0) if mv >= 5 else (25,)):
                px, te = o[z], t[z]
                if st:
                    w = np.flatnonzero(h[a:z] >= e * (1 + st / 100))
                    if len(w): j = a + w[0]; px = max(e * (1 + st / 100), o[j]); te = t[j]
                if px / e > 2.5 or px / e < .3: continue
                fd = f[(f.t > t[a]) & (f.t <= te)].r.sum() * 100 + (nov * max(0, te - max(t[a], 1796083200000)) / 86400000)
                r[f"{hd}д с{st}"] = (1 - px / e) * 100 + fd - .2; r[f"{hd}д с{st} выход"] = int(te)
        R.append(r)
    return R


with ThreadPoolExecutor(8) as ex: A = pd.DataFrame([x for y in ex.map(one, U) for x in y])
A.to_csv("results/stocks/short_all.csv.gz", index=False); print("строк", len(A), "акций", A.s.nunique(), "взлётов ≥12", (A["ход1"] >= 12).sum())
