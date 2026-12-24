"""Пропуск выплат фандинга на целых сделках (24.12.2026): Upbit, новости, делистинг 2025–26 (combo_final*_trades). Тики Binance: выход за 8 с, вход через 2 с, комиссия 0,1%.
Для каждой сделки — сумма чистой пользы (|ставка| + ход цены − 0,1) по порогам. >0 — пропуск лучше, чем держать и платить."""
import io, zipfile, os, numpy as np, pandas as pd, requests
from concurrent.futures import ThreadPoolExecutor
import history as Hst
from spot_listing2 import funding
X = pd.concat([pd.read_csv(f"results/combo_final{y}_trades.csv").assign(год=y) for y in (2025, 2026)]); X = X[X["стратегия"].isin(["upbit", "новости", "делистинг"])].reset_index(drop=True); X["id"] = X.index


def day(a):
    s, d = a
    for _ in range(4):
        try:
            r = requests.get(f"{Hst.ARCHIVE}/data/futures/um/daily/aggTrades/{s}/{s}-aggTrades-{d}.zip", timeout=120)
            if r.status_code == 404: return None
            if r.status_code == 200:
                z = zipfile.ZipFile(io.BytesIO(r.content)); f = pd.read_csv(z.open(z.namelist()[0]), header=None, usecols=[1, 5], low_memory=False).apply(pd.to_numeric, errors="coerce").dropna(); return f[5].to_numpy(), f[1].to_numpy()
        except Exception as e: print(a, repr(e), flush=True)  # noqa: BLE001
    return None


def one(a):
    s, g = a; f = funding(s, int(g["вход"].min()) - 3600000, int(g["выход"].max()) + 3600000); R = []
    if f is None: return R
    P = [(x.id, x.стратегия, x.год, round(t / 60000) * 60000, r * 100) for x in g.itertuples() for t, r in zip(f.t, f.r) if x.вход + 30000 < t < x.выход]; need = sorted({pd.Timestamp(t + o, unit="ms").strftime("%Y-%m-%d") for _, _, _, t, r in P if r <= -.3 for o in (-130000, 3000)}); C = {}
    for d in need:
        v = day((s, d))
        if v is None: continue
        for _, _, _, t, r in P:
            if r > -.3: continue
            for nm, m in (("a", t - 8000), ("b", t + 2000), ("b1", t + 1200)):
                i = np.searchsorted(v[0], m, side="right") - 1
                if i >= 0 and m - v[0][i] < 60000: C[t, nm] = (v[0][i], v[1][i])
    for i, st, y, t, r in P: a, b, b1 = (C.get((t, k), (0, np.nan))[1] for k in ("a", "b", "b1")); R.append({"id": i, "монета": s, "стратегия": st, "год": y, "t": t, "ставка": r, "ход": (b / a - 1) * 100, "ход1": (b1 / a - 1) * 100, "цена": a})
    return R


with ThreadPoolExecutor(6) as ex: R = pd.DataFrame([r for l in ex.map(one, list(X.groupby("монета"))) for r in l])
os.makedirs("results/skip_trades", exist_ok=True); R.to_csv("results/skip_trades/payments.csv.gz", index=False); 
def ent(x):
    v = day((x.монета, pd.Timestamp(x.вход, unit="ms").strftime("%Y-%m-%d")))
    if v is None: return np.nan
    i = np.searchsorted(v[0], x.вход); return v[1][min(i, len(v[1]) - 1)]


H_ = set(R[R["ставка"] <= -.3]["id"])
with ThreadPoolExecutor(6) as ex: X["цена входа"] = list(ex.map(lambda x: ent(x) if x.id in H_ else np.nan, list(X.itertuples())))
X.to_csv("results/skip_trades/trades.csv", index=False); print(len(X), len(R), (R["ставка"] <= -.3).sum(), R[R["ставка"] <= -.3]["ход"].isna().sum())
