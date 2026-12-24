"""Точное время стопа у шортов из results/skip_trades/trades.csv (5-минутки Binance), чтобы не считать выплаты после выхода."""
import numpy as np, pandas as pd
from concurrent.futures import ThreadPoolExecutor
import pump_start2 as P
ST = {"upbit": .30, "новости": .40, "делистинг": .25}; X = pd.read_csv("results/skip_trades/trades.csv")
def one(a):
    s, g = a; o = []; M = sorted({(z.year, z.month) for x in g.itertuples() for z in pd.date_range(pd.Timestamp(x.вход, unit="ms").normalize(), pd.Timestamp(x.выход, unit="ms"), freq="D")}); k = P.kl(s, M, "futures/um")
    for x in g.itertuples():
        if k is None: o.append((x.id, np.nan, np.nan, np.nan)); continue
        i = np.searchsorted(k[:, 0], x.вход); j = np.searchsorted(k[:, 0], x.выход)
        if i >= len(k): o.append((x.id, np.nan, np.nan, np.nan)); continue
        e = k[i, 1]; w = {q: (lambda h: k[i + h[0], 0] if len(h) else np.nan)(np.flatnonzero(k[i:j, 2] >= e * (1 + q))) for q in (ST[x.стратегия], .30)}; o.append((x.id, e, w[ST[x.стратегия]], w[.30]))
    return o
with ThreadPoolExecutor(6) as ex: R = pd.DataFrame([r for l in ex.map(one, list(X.groupby("монета"))) for r in l], columns=["id", "вход5м", "стоп t", "стоп30 t"])
R.to_csv("results/skip_trades/stops.csv", index=False); print(len(R), R["стоп t"].notna().sum(), R["вход5м"].isna().sum())
