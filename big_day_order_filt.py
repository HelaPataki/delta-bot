"""Правило с условным ордером (дальний край тела, 8 дней, иначе наоборот) + синяя линия VWMA50 (1D) и толпа L/S: значения на закрытии дня пробоя и на закрытии дня перед входом."""
import datetime as dt, os
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd
import history as Hst, pump_life as PL
B = f"{Hst.ARCHIVE}/data/futures/um"; D = 86400000
x = pd.read_csv("results/big_day_order/all.csv.gz", low_memory=False); x = x[(x["ур"] == "дальний край") & (((x["нога"] == "ордер") & (x["дней до касания"] < 8)) | (x["нога"] == "ждали 8")) & (x.x >= 10)].copy()
x["t"] = pd.to_numeric(x.t); x["ti"] = (x.t // D * D).astype("int64"); x["tbi"] = (pd.to_numeric(x.tb) / D).round().astype("int64") * D
def daily(s):
    P = []; g = x[x.s == s]; a = pd.to_datetime(g.tbi.min() - 80 * D, unit="ms").date(); z = pd.to_datetime(g.ti.max(), unit="ms").date()
    for m in Hst.months(a, min(z, dt.date(2026, 12, 22))):
        if (m.year, m.month) == (2026, 12): P += [PL.zip_csv(f"{B}/daily/klines/{s}/1d/{s}-1d-2026-12-{i:02d}.zip") for i in range(1, 23)]
        else: P.append(PL.zip_csv(f"{B}/monthly/klines/{s}/1d/{s}-1d-{m:%Y-%m}.zip"))
    P = [p for p in P if p is not None]
    if not P: return s, None
    k = pd.concat(P); k = k[pd.to_numeric(k.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 4, 5]].astype(float).set_axis(["t", "c", "v"], axis=1).drop_duplicates("t").sort_values("t"); k["w"] = (k.c * k.v).rolling(50).sum() / k.v.rolling(50).sum(); k["w5"] = k.w.shift(5)
    return s, {int(a) + D: (c, w, w5) for a, c, w, w5 in zip(k.t, k.c, k.w, k.w5)}
def met(a):
    s, t = a; d = pd.to_datetime(t - 1, unit="ms")
    try:
        z = PL.zip_csv(f"{B}/daily/metrics/{s}/{s}-metrics-{d:%Y-%m-%d}.zip"); z.columns = z.iloc[0]; z = z[1:].sort_values("create_time"); g = lambda c: float(pd.to_numeric(z[c], errors="coerce").dropna().iloc[-1]); return a, (g("count_long_short_ratio"), g("sum_toptrader_long_short_ratio"), g("sum_open_interest"))
    except Exception: return a, (np.nan,) * 3  # noqa: BLE001
with ThreadPoolExecutor(16) as ex: V = dict(ex.map(daily, sorted(x.s.unique()))); M = dict(ex.map(met, sorted(set(zip(x.s, x.tbi)) | set(zip(x.s, x.ti)))))
N = (np.nan,) * 3
for p, c in (("b", "tbi"), ("e", "ti")):
    q = [(V.get(s) or {}).get(int(t), N) for s, t in zip(x.s, x[c])]; x[f"{p}_c"], x[f"{p}_w"], x[f"{p}_w5"] = zip(*q); q = [M[s, int(t)] for s, t in zip(x.s, x[c])]; x[f"{p}_ls"], x[f"{p}_top"], x[f"{p}_oi"] = zip(*q)
x.to_csv("results/big_day_order/filt.csv.gz", index=False); print(len(x), x[["b_w", "e_w", "b_ls", "e_ls"]].notna().mean())
