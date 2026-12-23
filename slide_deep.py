"""Сползание, второй заход: поведенческие признаки монеты, обучение на прошлых годах → торговля следующего (2023, 2024, 2025, 2026). 23.12.2026.
Шорт с открытия следующего дня, стоп 20%, 7 и 14 дней, фандинг, −0,3%. Альты: без BTC/ETH и 30 самых торгуемых, оборот ≥ $1M."""
import numpy as np, pandas as pd, warnings; warnings.filterwarnings("ignore")
D = 86400000
A = pd.read_csv("results/alts_down/daily.csv.gz").sort_values(["s", "t"])
from tradfi import TRADFI
st = pd.read_csv("results/stocks/days.csv.gz"); wk = pd.to_datetime(A.t, unit="ms").dt.dayofweek >= 5; rt = A.assign(w=wk).groupby(["s", "w"]).q.median().unstack(); stock = set(TRADFI) | set(rt.index[(rt[True] / rt[False]) <= .25])
A = A[~A.s.isin(stock)]; print("акции исключены", len(stock & set(st.s)))
W = {k: A.pivot(index="t", columns="s", values=k) for k in ("o", "h", "l", "c", "q", "tb", "f")}; ix = pd.RangeIndex(int(W["c"].index[0]), int(W["c"].index[-1]) + 1, D); W = {k: v.reindex(ix).astype("float64") for k, v in W.items()}
o, h, l, c, q, tb, f = (W[k] for k in ("o", "h", "l", "c", "q", "tb", "f")); f = f.fillna(0); q30 = q.rolling(30, min_periods=10).median(); alt = (q30 >= 1e6) & ~(q30.rank(axis=1, ascending=False) <= 30) & c.notna(); alt[["BTCUSDT", "ETHUSDT"]] = False
lr = np.log(c / c.shift(1)).clip(-.7, .7); b = lr["BTCUSDT"]; ar = lr.where(alt.shift(1).fillna(False).astype(bool)).mean(axis=1); R = lambda x, n: x.rolling(n, min_periods=n // 2); X = {}
for n in (3, 7, 14, 30, 60, 90): X[f"ход{n}"] = np.log(c / c.shift(n)); X[f"против альтов{n}"] = X[f"ход{n}"].sub(ar.rolling(n).sum(), axis=0)
for n in (30, 60):
    up, dn = (ar > .005), (ar < -.005); X[f"в дни роста альтов{n}"] = R(lr.sub(ar, axis=0).where(up, axis=0), n).mean() if False else lr.sub(ar, axis=0).where(np.broadcast_to(up.to_numpy()[:, None], lr.shape)).rolling(n, min_periods=5).mean(); X[f"в дни падения альтов{n}"] = lr.sub(ar, axis=0).where(np.broadcast_to(dn.to_numpy()[:, None], lr.shape)).rolling(n, min_periods=5).mean()
    va = ar.rolling(n).var(); X[f"бета{n}"] = lr.mul(ar, axis=0).rolling(n, min_periods=n // 2).mean().sub(R(lr, n).mean().mul(ar.rolling(n).mean(), axis=0)).div(va, axis=0); X[f"своя вол{n}"] = R(lr.sub(ar, axis=0), n).std()
mh = [R(h.shift(7 * k), 7).max() for k in range(5)]; ml = [R(l.shift(7 * k), 7).min() for k in range(5)]; X["ниже максимумы (нед)"] = sum((mh[k] < mh[k + 1]).astype(float) for k in range(4)); X["ниже минимумы (нед)"] = sum((ml[k] < ml[k + 1]).astype(float) for k in range(4))
X["отскок слабеет"] = np.log(mh[0] / mh[1]) - np.log(mh[1] / mh[2])
for n in (20, 50): ma = R(c, n).mean(); X[f"дней ниже MA{n}"] = R((c < ma).astype(float), 30).mean(); X[f"к MA{n}"] = c / ma - 1
for n in (30, 90, 180): vw = R(c * (q / c), n).sum() / R(q / c, n).sum(); X[f"к средней цене покупки{n}"] = c / vw - 1
for n in (7, 30): X[f"перевес продаж{n}"] = R((tb - .5) * q, n).sum() / R(q, n).sum()
X["продажи без падения"] = X["перевес продаж7"].rank(axis=1, pct=True) - X["ход7"].rank(axis=1, pct=True); X["закрытие в свече7"] = R((c - l) / (h - l).replace(0, np.nan), 7).mean(); X["верхние тени7"] = R((h - np.maximum(c, o)) / c, 7).mean()
for a, d_ in ((7, 30), (7, 90), (3, 14)): X[f"объём{a}/{d_}"] = np.log(R(q, a).median() / R(q, d_).median())
X["объём красных/зелёных30"] = np.log(R(q.where(c < o), 30).mean() / R(q.where(c >= o), 30).mean()); X["объём к пику90"] = np.log(R(q, 7).median() / R(q, 90).max()); X["оборот"] = np.log(q30)
X["от хая90"] = c / R(h, 90).max() - 1; X["от лоу90"] = c / R(l, 90).min() - 1; X["от хая всего"] = c / h.cummax() - 1; X["возраст"] = c.notna().cumsum(); big = (h / c.shift(1) - 1); X["макс день30"] = R(big, 30).max(); X["пампов90"] = R((big > .2).astype(float), 90).sum()
for n in (3, 14, 30): X[f"фандинг{n}"] = f.rolling(n).mean()
X["фандинг<0 дней30"] = R((f < 0).astype(float), 30).mean(); X["сжатие диапазона"] = np.log(R((h - l) / c, 7).mean() / R((h - l) / c, 30).mean()); X["красных30"] = R((c < o).astype(float), 30).mean(); X["плавность30"] = X["ход30"] / (R(lr.abs(), 30).sum())
N = len(ix); O, HH, C, Fc = o.to_numpy(), h.to_numpy(), c.ffill(limit=3).to_numpy(), f.cumsum().to_numpy(); Y = {}
for hd in (7, 14):
    r = np.full(O.shape, np.nan); E = O[1:N - hd]; alive = np.isfinite(E); done = ~alive; m = N - hd - 1; rr = np.full(E.shape, np.nan)
    for j in range(1, hd + 1):
        s_ = np.arange(E.shape[0]); hit = (~done) & (HH[s_ + j] >= E * 1.2); px = np.maximum(E * 1.2, O[s_ + j]); rr = np.where(hit, (1 - np.minimum(px / E, 3)) * 100 + Fc[s_ + j] - Fc[s_], rr); done |= hit
    s_ = np.arange(E.shape[0]); rr = np.where(~done, (1 - C[s_ + hd] / E) * 100 + Fc[s_ + hd] - Fc[s_], rr); r[:N - hd - 1] = rr - .3; Y[hd] = pd.DataFrame(r, ix, c.columns)
mask = alt & (X["возраст"] >= 30) & Y[7].notna(); I = mask.to_numpy().nonzero(); P = pd.DataFrame({"t": np.asarray(ix)[I[0]], "s": np.asarray(c.columns)[I[1]]}); F = list(X)
for k in F: P[k] = X[k].to_numpy()[I].astype("float32")
for hd in Y: P[f"ш{hd}"] = Y[hd].to_numpy()[I]; P[f"фон{hd}"] = P.groupby("t")[f"ш{hd}"].transform("mean")
P["y"] = pd.to_datetime(P.t, unit="ms").dt.year; P["альты30"] = P.t.map(pd.Series(ar.rolling(30).sum().to_numpy(), ix)); P.to_pickle("/tmp/deep.pkl"); print(len(P), P.s.nunique(), P.groupby("y").s.nunique().to_dict(), len(F), "признаков")
