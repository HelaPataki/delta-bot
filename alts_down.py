"""Когда вниз пойдут все альты? Подбор 2021–2024, проверка 2025–2026. 23.12.2026.
Альты — все фьючерсы, кроме BTC/ETH, 30 самых торгуемых (оборот 30 д) и акций; оборот ≥ $0,5M. Корзина равными долями, вход — открытие следующего дня.
Шорт корзины на 3/7/14 дней: −средний ход + фандинг − 0,3%. Признаки — только закрытые дни."""
import numpy as np, pandas as pd
A = pd.read_csv("results/alts_down/daily.csv.gz").sort_values(["s", "t"]); st = pd.read_csv("results/stocks/days.csv.gz").groupby("s").date.min()
from tradfi import TRADFI
A = A[~A.s.isin(set(TRADFI) | set(st[st >= "2026-01-20"].index) - set())] if False else A[~A.s.isin(set(TRADFI))]; D = 86400000
W = {k: A.pivot(index="t", columns="s", values=k) for k in "ohlcqf"}; ix = pd.RangeIndex(int(W["c"].index[0]), int(W["c"].index[-1]) + 1, D); W = {k: v.reindex(ix) for k, v in W.items()}
c, o, q, f = W["c"], W["o"], W["q"], W["f"].fillna(0); q30 = q.rolling(30, min_periods=10).median(); top = q30.rank(axis=1, ascending=False) <= 30
alt = (q30 >= 5e5) & ~top & c.notna(); alt["BTCUSDT"] = alt["ETHUSDT"] = False
r = (c / c.shift(1) - 1).clip(-.6, 1.); ar = r.where(alt.shift(1).fillna(False)).mean(axis=1); I = (1 + ar.fillna(0)).cumprod(); b = c["BTCUSDT"]; br = b.pct_change()
fw = {}
for h in (3, 7, 14):
    x = (c.shift(-h) / o.shift(-1) - 1).clip(-.9, 2.); fw[h] = -(x.where(alt).mean(axis=1) * 100) + f.rolling(h).sum().shift(-h).where(alt).mean(axis=1) - .3
Y = pd.DataFrame(fw).add_prefix("ш"); Y["btcш7"] = -(b.shift(-7) / o["BTCUSDT"].shift(-1) - 1) * 100
m = lambda s, n: s.rolling(n).mean(); X = pd.DataFrame(index=ix)
for n in (3, 7, 14, 30, 90): X[f"альты {n}д %"] = (I / I.shift(n) - 1) * 100; X[f"BTC {n}д %"] = (b / b.shift(n) - 1) * 100
X["альты−BTC 14д"] = X["альты 14д %"] - X["BTC 14д %"]; X["альты−BTC 30д"] = X["альты 30д %"] - X["BTC 30д %"]
for n in (20, 50, 200): X[f"BTC к MA{n} %"] = (b / m(b, n) - 1) * 100
X["альты к MA20 %"] = (I / m(I, 20) - 1) * 100; X["альты к MA50 %"] = (I / m(I, 50) - 1) * 100
for n in (20, 50): X[f"доля альтов > MA{n} %"] = (c > c.rolling(n, min_periods=n // 2).mean()).where(alt).mean(axis=1) * 100
X["Δ доли>MA20 7д"] = X["доля альтов > MA20 %"].diff(7); X["фандинг альтов 3д"] = m(f.where(alt).mean(axis=1), 3); X["фандинг альтов 14д"] = m(f.where(alt).mean(axis=1), 14); X["доля фандинга<0 %"] = (f < 0).where(alt).mean(axis=1) * 100; X["фандинг BTC 7д"] = m(f["BTCUSDT"], 7)
qa = q.where(alt).sum(axis=1); X["оборот альтов 7/30"] = m(qa, 7) / m(qa, 30); X["альты/BTC оборот"] = m(qa, 7) / m(q["BTCUSDT"], 7); X["вол BTC 14"] = br.rolling(14).std() * 100; X["вол альтов 14"] = ar.rolling(14).std() * 100
X["пампов ≥20% за 7д, %"] = m(((W["h"] / c.shift(1) - 1) >= .2).where(alt).mean(axis=1) * 100, 7); X["BTC от хая90 %"] = (b / b.rolling(90).max() - 1) * 100; X["альты от хая90 %"] = (I / I.rolling(90).max() - 1) * 100; X["расхождение"] = X["BTC от хая90 %"] - X["альты от хая90 %"]; X["худший день BTC 3д"] = br.rolling(3).min() * 100
X = X.apply(pd.to_numeric, errors="coerce").astype(float); dt = pd.to_datetime(ix, unit="ms"); y = dt.year; ok = (y >= 2021) & (dt >= "2021-04-01"); TR, TE = ok & (y <= 2024), ok & (y >= 2025)
def bse(s, w=14): g = s.groupby((np.asarray(s.index) // (w * D))).mean(); return g.std() / max(1, len(g)) ** .5
if __name__ == "__main__":
    print("альтов в день", alt.sum(axis=1).groupby(y).mean().round().to_dict()); print("шорт корзины каждый день по годам\n", Y[ok].groupby(y[ok]).mean().round(2).to_string())
    rows = []
    for x in X:
        v = X[x]; e = v[TR].quantile([.2, .4, .6, .8]).to_numpy(); g = np.digitize(v, e); rr = {"признак": x, "20/80%": f"{e[0]:.3g}/{e[3]:.3g}"}
        for nm, M in (("21-24", TR), ("25-26", TE)):
            for k, lab in ((0, "низ"), (4, "верх")):
                z = Y["ш7"][M & (g == k) & v.notna().to_numpy()].dropna(); rr[f"{nm} {lab}"] = f"{z.mean():+.1f}±{bse(z):.1f} ({len(z)})" if len(z) > 10 else "—"
        rows.append(rr)
    print(pd.DataFrame(rows).to_string(index=False)); print("фон ш7", Y["ш7"][TR].mean().round(2), Y["ш7"][TE].mean().round(2))
