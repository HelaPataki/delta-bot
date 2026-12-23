"""Дневная панель всех фьючерсов Binance 2020-12 … 21.12.2026 (без metrics): цена, оборот, доля агрессивных покупок, фандинг за день. Для сигнала «вниз идут все альты». 23.12.2026"""
import datetime as dt, glob, os
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd
import slide26_fetch as S
S.A0 = dt.date(2020, 12, 1); Hst, PL, D = S.Hst, S.PL, S.D; OUT = "results/alts_down"


def coin(s):
    try:
        k = S.kl(s)
        if k is None or len(k) < 10: return None
        X = pd.DataFrame({"s": s, "t": k.open_time.astype("int64"), "o": k.open, "h": k.high, "l": k.low, "c": k.close, "q": k.quote_volume, "tb": k.taker_buy_volume / k.volume.replace(0, np.nan)})
        a = pd.to_datetime(k.open_time.iloc[0], unit="ms").date(); b = pd.to_datetime(k.open_time.iloc[-1], unit="ms").date()
        F = [PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/fundingRate/{s}/{s}-fundingRate-{m:%Y-%m}.zip") for m in Hst.months(a, b)]; F = [f for f in F if f is not None]
        if F: f = pd.concat(F); f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 2]].astype(float).set_axis(["t", "r"], axis=1); X["f"] = X.t.map((f.r * 100).groupby((f.t // D * D).astype("int64")).sum())
        return X[X.q > 0]
    except Exception as e: print(s, repr(e)); return None  # noqa: BLE001


if os.environ.get("MODE") == "shard":
    k, n = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); U = [s for s in Hst.list_symbols() if s not in S.LC.STOCKS and s not in S.L3.TRADFI and s != "SNDKUSDT"]
    with ThreadPoolExecutor(8) as ex: R = [x for x in ex.map(coin, sorted(U)[k::n]) if x is not None]
    os.makedirs(f"{OUT}/parts", exist_ok=True); pd.concat(R).to_csv(f"{OUT}/parts/p{k}.csv", index=False, float_format="%.5g"); print(len(R))
elif os.environ.get("MODE") == "combine":
    A = pd.concat([pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv")]); A.to_csv(f"{OUT}/daily.csv.gz", index=False); print(len(A), A.s.nunique())
