"""Дневная панель по всем монетам фьючерсов Binance (в т.ч. делистнутым), 01.10.2024–21.12.2026, для изучения «сползания». 23.12.2026.
o h l c, оборот q, сделок n, агрессивные покупки tb, оборот спота sq, OI в $ и монетах, L/S толпы/топ-счетов/топ-позиций/тейкеров (среднее за день), фандинг за день."""
import datetime as dt, glob, json, os
import numpy as np, pandas as pd
import cg_supply as CG, history as Hst, liq_cap as LC, live_l3 as L3, pump_life as PL
OUT = "results/slide26"; A0, A1, M0 = dt.date(2024, 10, 1), dt.date(2026, 12, 21), dt.date(2025, 1, 1); D = 86_400_000


def prep():
    os.makedirs(OUT, exist_ok=True); c = CG.fetch(); u = {}
    for s in Hst.list_symbols():
        if s in LC.STOCKS or s in L3.TRADFI or s == "SNDKUSDT": continue
        u[s] = c.get(Hst.base_asset(s))
    json.dump(u, open(f"{OUT}/u.json", "w")); print("монет", len(u))


def kl(s, spot=False):
    b = f"{Hst.ARCHIVE}/data/{'spot' if spot else 'futures/um'}"; P = []
    for m in Hst.months(A0, A1):
        if (m.year, m.month) == (A1.year, A1.month): P += [PL.zip_csv(f"{b}/daily/klines/{s}/1d/{s}-1d-{m.replace(day=d):%Y-%m-%d}.zip") for d in range(1, A1.day + 1)]
        else: P.append(PL.zip_csv(f"{b}/monthly/klines/{s}/1d/{s}-1d-{m:%Y-%m}.zip"))
    P = [p for p in P if p is not None]
    if not P: return None
    f = pd.concat(P); f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, :12].astype(float); f.columns = Hst.COLS
    f["open_time"] = np.where(f.open_time > 1e14, f.open_time // 1000, f.open_time); return f.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)


def coin(s, rec):
    k = kl(s)
    if k is None or len(k) < 15: return None
    sup, st = CG.unit_supply(s, rec); X = pd.DataFrame({"s": s, "t": k.open_time.astype("int64"), "o": k.open, "h": k.high, "l": k.low, "c": k.close, "q": k.quote_volume, "n": k.iloc[:, 8], "tb": k.taker_buy_volume / k.volume.replace(0, np.nan)})
    X["cap"] = sup * X.c / 1e6 if sup else np.nan; X["st"] = st
    sp = None
    for q in (s, s.replace("1000", "", 1) if s.startswith("1000") else None):
        if q and sp is None: sp = kl(q, True)
    X["sq"] = X.t.map(dict(zip(sp.open_time.astype("int64"), sp.quote_volume))) if sp is not None else np.nan
    F = [PL.zip_csv(f"{Hst.ARCHIVE}/data/futures/um/monthly/fundingRate/{s}/{s}-fundingRate-{m:%Y-%m}.zip") for m in Hst.months(A0, A1)]; F = [f for f in F if f is not None]
    if F:
        f = pd.concat(F); f = f[pd.to_numeric(f.iloc[:, 0], errors="coerce").notna()].iloc[:, [0, 2]].astype(float).set_axis(["t", "r"], axis=1); X["f"] = X.t.map((f.r * 100).groupby((f.t // D * D).astype("int64")).sum())
    days = [dt.datetime.fromtimestamp(t / 1000, dt.timezone.utc).date() for t in X.t]; m = PL.metrics(s, [d for d in days if d >= M0])
    if m is not None:
        g = m.groupby(((m.t - 1) // D * D).astype("int64")); cs = PL.MCOLS
        for i, nm in enumerate(("oi", "oiv", "ta", "tp", "ls", "tk")): X[nm] = X.t.map(g[cs[i]].last() if i < 2 else g[cs[i]].mean())
    return X


def shard():
    k, n = int(os.environ["SHARD"]), int(os.environ["NSHARDS"]); u = json.load(open(os.environ["UNI"])); R = []
    for s in sorted(u)[k::n]:
        try: x = coin(s, u[s]); R += [] if x is None else [x]; print(s, 0 if x is None else len(x), flush=True)
        except Exception as e: print(s, "ОШИБКА", repr(e), flush=True)  # noqa: BLE001
    os.makedirs(f"{OUT}/parts", exist_ok=True); pd.concat(R).to_csv(f"{OUT}/parts/p{k}.csv", index=False, float_format="%.6g")


def combine():
    A = pd.concat([pd.read_csv(f) for f in glob.glob(f"{OUT}/parts/p*.csv")]); A.to_csv(f"{OUT}/all.csv.gz", index=False); print(len(A), A.s.nunique())


if __name__ == "__main__": {"prep": prep, "shard": shard, "combine": combine}[os.environ.get("MODE", "shard")]()
