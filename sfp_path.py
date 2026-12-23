"""Часовые пути после ложного пробоя (вход = t, 14 дней + 12 ч до): o h l c и накопленный фандинг. → results/ta_short/sfp_path.npz"""
import datetime as dt
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd
import history as Hst, pump_life as PL
H = 3_600_000; N0, N1 = 12, 337; S = pd.read_csv("results/ta_short/sfp_in.csv"); B = f"{Hst.ARCHIVE}/data/futures/um"
P = np.full((len(S), N0 + N1, 4), np.nan, "float32"); F = np.zeros((len(S), N0 + N1), "float32")


def one(a):
    s, g = a; K = {}; FF = {}
    for i, t in zip(g.index, g.t):
        d0, d1 = (dt.datetime.fromtimestamp((t + x * H) / 1000, dt.timezone.utc).date() for x in (-N0, N1)); k = []; f = []
        for m in Hst.months(d0, d1):
            if m not in K:
                K[m] = [PL.zip_csv(f"{B}/monthly/klines/{s}/1h/{s}-1h-{m:%Y-%m}.zip")] if m != dt.date(2026, 12, 1) else [PL.zip_csv(f"{B}/daily/klines/{s}/1h/{s}-1h-2026-12-{q:02d}.zip") for q in range(1, 23)]
                FF[m] = PL.zip_csv(f"{B}/monthly/fundingRate/{s}/{s}-fundingRate-{m:%Y-%m}.zip")
            k += [x for x in K[m] if x is not None]; f += [FF[m]] if FF[m] is not None else []
        if not k: continue
        x = pd.concat(k); x = x[pd.to_numeric(x.iloc[:, 0], errors="coerce").notna()].iloc[:, :5].astype(float).to_numpy(); j = ((x[:, 0] - (t - N0 * H)) // H).astype(int); ok = (j >= 0) & (j < N0 + N1); P[i, j[ok]] = x[ok, 1:]
        if f: y = pd.concat(f); y = y[pd.to_numeric(y.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 2]].astype(float).to_numpy(); j = ((y[:, 0] + 60000 - (t - N0 * H)) // H).astype(int); ok = (j > N0) & (j < N0 + N1); np.add.at(F[i], j[ok], y[ok, 1] * 100)


with ThreadPoolExecutor(10) as ex: list(ex.map(one, S.groupby("s")))
np.savez_compressed("results/ta_short/sfp_path.npz", p=P, f=np.cumsum(F, axis=1)); print("ok", np.isfinite(P[:, N0, 0]).mean())
