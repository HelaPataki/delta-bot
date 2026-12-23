"""Признаки монеты НА МОМЕНТ входа (L3 и дельта-лонг, все монеты) — можно ли отсеять «сомнительные». 23.12.2026.
По дневным свечам, закрытым до входа: возраст фьючерса, просадка от максимума (всего / 90 д), ход за 7/30/90 д, оборот 7 д и к капе, оборот 7 д к 30 д,
доля красных дней за 30 д, место цены к MA20/50, волатильность, фандинг за 7 д, BTC за 30 д и к MA50."""
import datetime as dt, os
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd
import history as Hst, pump_life as PL
D = 86_400_000


def days(s, a, b):
    P = [PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/klines/{s}/1d/{s}-1d-{m:%Y-%m}.zip") for m in Hst.months(a, b)]
    if b >= dt.date(2026, 12, 1): P += [PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/daily/klines/{s}/1d/{s}-1d-2026-12-{q:02d}.zip") for q in range(1, 21)]
    P = [p for p in P if p is not None]; f = pd.concat(P); f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :12].astype(float); f.columns = Hst.COLS
    return f.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)


def fund(s, t):
    b = dt.datetime.fromtimestamp(t / 1000, dt.timezone.utc).date(); P = []
    for m in Hst.months(b - dt.timedelta(days=8), b):
        f = PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/fundingRate/{s}/{s}-fundingRate-{m:%Y-%m}.zip")
        if f is not None: P.append(f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 2]].astype(float).set_axis(["t", "r"], axis=1))
    if not P: return np.nan
    f = pd.concat(P); return f[(f.t > t - 7 * D) & (f.t <= t)].r.sum() * 100


def feat(k, t):
    i = int(np.searchsorted(k.open_time, t - D, side="right"))            # закрытые к моменту t дни
    x = k.iloc[:i]
    if len(x) < 5: return {}
    c, h, q = x.close.to_numpy(), x.high.to_numpy(), x.quote_volume.to_numpy(); L = c[-1]; g = lambda n: (L / c[-1 - n] - 1) * 100 if len(c) > n else np.nan
    return {"возраст": len(x), "от макс": (L / h.max() - 1) * 100, "от макс90": (L / h[-90:].max() - 1) * 100, "ход7": g(7), "ход30": g(30), "ход90": g(90),
            "оборот7 $M": np.median(q[-7:]) / 1e6, "об7/30": np.median(q[-7:]) / np.median(q[-30:]), "красных30": (np.diff(c[-31:]) < 0).mean(), "к MA20": (L / c[-20:].mean() - 1) * 100,
            "к MA50": (L / c[-50:].mean() - 1) * 100 if len(c) >= 50 else np.nan, "вол30": np.std(np.diff(np.log(c[-31:]))) * 100}


def one(a):
    s, g = a
    try: k = days(s, dt.date(2019, 9, 1), dt.date(2026, 12, 20))
    except Exception as e: print(s, repr(e)); return []  # noqa: BLE001
    return [{**r, **feat(k, r["t"]), "фанд7": fund(s, r["t"])} for r in g.to_dict("records")]


A = pd.read_csv("results/l3_pit/events_feat_in.csv"); b = days("BTCUSDT", dt.date(2022, 1, 1), dt.date(2026, 12, 20))
with ThreadPoolExecutor(8) as ex: R = pd.DataFrame([x for y in ex.map(one, A.groupby("монета")) for x in y])
B = [feat(b, t) for t in R.t]; R["BTC30"] = [x["ход30"] for x in B]; R["BTC к MA50"] = [x["к MA50"] for x in B]; R["об/капа %"] = R["оборот7 $M"] / R["капа $M"] * 100
R.to_csv("results/l3_pit/events_feat.csv", index=False); print(len(R), R.isna().mean().round(2).to_dict())
